"""Every outgoing figure is rendered here from the context. Plain text, no model-written facts."""

import re
from collections.abc import Sequence

from app.domain.agent.classification import Classification
from app.domain.agent.context import AgentContext
from app.domain.agent.validator import COMMITMENT_RE
from app.domain.dates import format_long_date
from app.domain.models import Invoice
from app.domain.money import ZERO, format_money

STOCK_OPENING = "Thank you for your email."
_UNSAFE_OPENING_RE = re.compile(r"\d|[₹$€£@]|\b(?:Rs|INR|USD|EUR|GBP|INV)\b|https?:|www\.", re.I)
# The answer follows in the same email, so an opening that promises it "shortly" contradicts it.
_LATER_RE = re.compile(
    r"\b(?:will|we'll|shall|shortly|soon|get back|follow up|in due course)\b", re.I
)
_TITLES = {"dr", "mr", "mrs", "ms", "prof"}
_COUNT_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
# Rails offered per currency, in the brief's wording; anything else falls back to SWIFT.
_RAILS = {"INR": ("NEFT", "RTGS", "IMPS"), "EUR": ("SEPA", "SWIFT")}


def is_safe_opening(opening: str) -> bool:
    """The LLM's sentence is used only if it cannot carry a fact, a link or a promise."""
    text = opening.strip()
    return (
        0 < len(text) <= 300
        and "\n" not in text
        and not _UNSAFE_OPENING_RE.search(text)
        and not COMMITMENT_RE.search(text)
        and not _LATER_RE.search(text)
    )


def _greeting(ctx: AgentContext) -> str:
    """'Neha Kulkarni' -> 'Dear Neha,'; 'Dr. Anil Menon' -> 'Dear Dr. Menon,'."""
    parts = ctx.customer.contact_name.split()
    if not parts:
        return "Hello,"
    if parts[0].rstrip(".").lower() in _TITLES and len(parts) > 1:
        return f"Dear {parts[0]} {parts[-1]},"
    return f"Dear {parts[0]},"


def _sign_off(ctx: AgentContext) -> str:
    return f"Regards,\n{ctx.organization.accounts_contact_name}\n{ctx.organization.name}"


def _join(items: Sequence[str], last_word: str = "and") -> str:
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])}{',' if last_word == 'and' else ''} {last_word} {items[-1]}"


def _total(invoices: Sequence[Invoice], currency: str) -> str:
    return format_money(sum((inv.balance_due for inv in invoices), ZERO), currency)


def _balance_block(ctx: AgentContext) -> str:
    invoices = ctx.open_invoices
    as_of = f"As of {format_long_date(ctx.today)},"
    if not invoices:
        return f"{as_of} no invoices are outstanding on your account."
    items = [
        f"{inv.invoice_number} for {format_money(inv.balance_due, inv.currency)}, "
        f"due {format_long_date(inv.due_date)}"
        f"{'' if inv.is_overdue(ctx.today) else ' (not yet due)'}"
        for inv in invoices
    ]
    count = _COUNT_WORDS[len(items)] if len(items) < len(_COUNT_WORDS) else str(len(items))
    noun = "invoice is" if len(items) == 1 else "invoices are"
    text = (
        f"{as_of} {count} {noun} outstanding: {_join(items)}. "
        f"The total is {_total(invoices, ctx.currency)}."
    )
    if ctx.claimed:
        told = _join(sorted(ctx.claimed))
        text += (
            f" You told us that you have paid {told}. It stays on this list until the payment "
            "appears in our bank statement."
        )
    return text


def _payment_block(ctx: AgentContext) -> str:
    org, bank = ctx.organization, ctx.organization.bank_details
    rails = [r for r in _RAILS.get(ctx.currency, ("SWIFT",)) if r in org.payment_methods]
    bank_name = bank.bank.split(",")[0]
    to = f"to {bank.account_name}, account {bank.account_number}, {bank_name}"
    if ctx.currency == "INR":
        return f"You can pay by {_join(rails, 'or')} {to}, IFSC {bank.ifsc}."
    charges = org.policies.get("bank_charges", "")
    return (
        f"You can pay by {_join(rails or ['SWIFT'], 'or')} transfer {to}, "
        f"SWIFT code {bank.swift_code}. {charges}".strip()
    )


def _tds_block(ctx: AgentContext, classification: Classification) -> str:
    if not ctx.customer.is_in_india:
        return "TDS deduction applies only to customers in India."
    asked = [
        inv
        for inv in ctx.open_invoices
        if inv.invoice_number in classification.mentioned_invoice_numbers
    ]
    lines = [ctx.organization.policies.get("tds", "")]
    for inv in asked or ctx.open_invoices:
        tds = inv.tds_on_subtotal()
        lines.append(
            f"For {inv.invoice_number} (subtotal {format_money(inv.subtotal, inv.currency)}) "
            f"TDS is {format_money(tds, inv.currency)}, so "
            f"{format_money(inv.balance_due - tds, inv.currency)} settles the invoice, "
            "provided the TDS certificate is shared."
        )
    return "\n".join(line for line in lines if line)


def _paid_block(ctx: AgentContext, classification: Classification) -> str:
    own = [n for n in classification.mentioned_invoice_numbers if n in ctx.invoice_numbers]
    about = f" for {_join(own)}" if own else ""
    return (
        f"Thank you for letting us know about your payment{about}. We will confirm it once it "
        "appears in our bank statement; until then the invoice remains open in our records."
    )


def _promise_block(classification: Classification) -> str:
    when = classification.promised_date
    noted = f"that you plan to pay on {format_long_date(when)}" if when else "your payment plan"
    return f"We have noted {noted}. The due dates on your invoices remain unchanged."


def render_reply(ctx: AgentContext, classification: Classification, opening: str) -> str:
    """The automatic answer: greeting, opening, one block per routine intent, sign-off."""
    intents = set(classification.intents)
    blocks: list[str] = []
    if "balance_query" in intents:
        blocks.append(_balance_block(ctx))
    if "payment_method_query" in intents or ("balance_query" in intents and ctx.open_invoices):
        blocks.append(_payment_block(ctx))
    if "tds_query" in intents:
        blocks.append(_tds_block(ctx, classification))
    if "paid_claim" in intents:
        blocks.append(_paid_block(ctx, classification))
    if "promise_to_pay" in intents:
        blocks.append(_promise_block(classification))
    if not blocks:  # thanks only
        blocks.append("Please let us know if you need anything else.")
    first = opening.strip() if is_safe_opening(opening) else STOCK_OPENING
    return "\n\n".join([_greeting(ctx), first, *blocks, _sign_off(ctx)])


def render_reminder(ctx: AgentContext, invoices: Sequence[Invoice]) -> tuple[str, str]:
    """(subject without the thread token, body) for one email covering every invoice given."""
    plural = len(invoices) != 1
    subject = f"Payment reminder: {len(invoices)} overdue invoice{'s' if plural else ''}"
    lines = []
    for inv in invoices:
        days = inv.days_overdue(ctx.today)
        lines.append(
            f"- {inv.invoice_number}: {format_money(inv.balance_due, inv.currency)}, due "
            f"{format_long_date(inv.due_date)} ({days} day{'' if days == 1 else 's'} overdue)"
        )
    body = "\n\n".join(
        [
            _greeting(ctx),
            f"This is a reminder that the following invoice{'s are' if plural else ' is'} "
            f"overdue as of {format_long_date(ctx.today)}:",
            "\n".join(lines),
            f"Total overdue: {_total(invoices, ctx.currency)}",
            _payment_block(ctx),
            "If you have already paid, please reply with the payment reference and we will "
            "confirm once the payment appears in our bank statement.",
            _sign_off(ctx),
        ]
    )
    return subject, body


def render_holding_draft(ctx: AgentContext | None, reason: str) -> str:
    """A starting point for the person handling a Needs-attention item. It commits to nothing."""
    if ctx is None:  # unknown sender: no customer or organization data is loaded
        return (
            "Hello,\n\nThank you for your email. We could not match this email address to an "
            "account in our records, so we are unable to share any account information. Please "
            "write to us from the email address registered on your account.\n\n"
            "Regards,\nAccounts Team"
        )
    policies = ctx.organization.policies
    team = ctx.organization.accounts_contact_name
    passed = f"We have passed your message to our {team}"
    if reason == "dispute":
        body = f"{passed}. {policies.get('disputes', '')}".strip()
    elif reason == "extension_request":
        body = (
            f"{passed}. {policies.get('extensions', '')} They will reply to you directly.".strip()
        )
    elif reason in {"other_company", "foreign_invoice"}:
        body = (
            "We can only discuss invoices on your own account, with the contact registered for "
            f"that account. Our {team} will review your message and reply to you."
        )
    else:
        hours = policies.get("working_hours")
        body = f"{passed}, who will review it and reply to you" + (
            f" during working hours ({hours})." if hours else "."
        )
    return "\n\n".join([_greeting(ctx), STOCK_OPENING, body, _sign_off(ctx)])
