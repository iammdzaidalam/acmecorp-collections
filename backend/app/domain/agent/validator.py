"""The last gate before SMTP. Checks the final text, whoever wrote it, against the records."""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal, InvalidOperation

from app.domain.agent.context import AgentContext
from app.domain.agent.mail_filter import extract_invoice_numbers
from app.domain.dates import format_long_date
from app.domain.money import ZERO, format_money

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_AMOUNT_RES = (
    re.compile(
        rf"(?P<cur>[₹$€£]|\b(?:Rs\.?|INR|USD|EUR|GBP)(?![A-Za-z]))\s*(?P<num>{_NUMBER})", re.I
    ),
    re.compile(
        rf"(?P<num>{_NUMBER})\s*(?P<cur>INR|USD|EUR|GBP|rupees|dollars|euros|pounds)\b", re.I
    ),
)
_CURRENCY_OF = {
    "₹": "INR", "RS": "INR", "INR": "INR", "RUPEES": "INR",
    "$": "USD", "USD": "USD", "DOLLARS": "USD",
    "€": "EUR", "EUR": "EUR", "EUROS": "EUR",
    "£": "GBP", "GBP": "GBP", "POUNDS": "GBP",
}  # fmt: skip

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_TEXT_DATE_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({'|'.join(_MONTHS)})[a-z]*\.?,?\s+(\d{{4}})\b", re.I
)
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_SLASH_DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")  # dd/mm/yyyy

_LONG_NUMBER_RE = re.compile(r"\b\d{9,18}\b")
_IFSC_SHAPE_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_AFTER_IFSC_RE = re.compile(r"\bIFSC\b(?:\s+code)?[\s:#-]*(?:is\s+)?([A-Z0-9]{6,})\b")
_AFTER_SWIFT_RE = re.compile(
    r"\bSWIFT\b(?:\s*/\s*BIC)?(?:\s+code)?[\s:#-]*(?:is\s+)?([A-Z0-9]{8,11})\b"
)

# Things only a person at AcmeCorp may say. Shared with templates.is_safe_opening.
COMMITMENT_RE = re.compile(
    r"\b(?:extension (?:is |has been )?granted|we agree|agreed to|we (?:can|will|could) offer"
    r"|waive[ds]?|waiving|waiver|discount of|write[\s-]?off|written off"
    r"|marked (?:it |this |them )?as paid|(?:has|have) been paid in full|(?:is|are) now paid"
    r"|will not charge|won't charge|we (?:will|can|shall) extend|we accept your"
    r"|no (?:late fees?|interest|penalty) will)\b",
    re.IGNORECASE,
)


def _allowed_amounts(ctx: AgentContext, text_invoices: Iterable[str]) -> set[Decimal]:
    allowed: set[Decimal] = set()
    for inv in ctx.open_invoices:
        tds = (inv.tds_on_subtotal(), inv.tds_on_taxable_value())
        allowed |= {inv.balance_due, inv.total, inv.subtotal, *tds}
        allowed |= {inv.balance_due - t for t in tds}
    listed = [inv for inv in ctx.open_invoices if inv.invoice_number in set(text_invoices)]
    for group in (ctx.open_invoices, ctx.overdue_invoices, listed):
        allowed.add(sum((inv.balance_due for inv in group), ZERO))
    return allowed


def _dates_in(text: str) -> list[tuple[str, date | None]]:
    """(text as written, parsed date or None when it is not a real calendar date)."""
    found: list[tuple[str, tuple[int, int, int]]] = []
    for m in _TEXT_DATE_RE.finditer(text):
        month = _MONTHS.index(m.group(2).lower()[:3]) + 1
        found.append((m.group(0), (int(m.group(3)), month, int(m.group(1)))))
    for m in _ISO_DATE_RE.finditer(text):
        found.append((m.group(0), (int(m.group(1)), int(m.group(2)), int(m.group(3)))))
    for m in _SLASH_DATE_RE.finditer(text):
        found.append((m.group(0), (int(m.group(3)), int(m.group(2)), int(m.group(1)))))
    result: list[tuple[str, date | None]] = []
    for written, (year, month, day) in found:
        try:
            result.append((written, date(year, month, day)))
        except ValueError:
            result.append((written, None))
    return result


def validate_draft(
    text: str,
    ctx: AgentContext,
    *,
    extra_invoice_numbers: Iterable[str] = (),
    extra_dates: Iterable[date] = (),
    forbidden_terms: Iterable[str] = (),
) -> list[str]:
    """Human-readable problems with an outgoing email; an empty list means it may be sent.

    extra_invoice_numbers: invoices the customer named in a paid claim.
    extra_dates: dates the customer stated (a promised payment date).
    forbidden_terms: other customers' names and emails, supplied by the service.
    """
    errors: list[str] = []
    org, currency = ctx.organization, ctx.currency

    in_text = extract_invoice_numbers(text)
    known = ctx.invoice_numbers | set(extract_invoice_numbers(" ".join(extra_invoice_numbers)))
    for number in in_text:
        if number not in known:
            errors.append(f"{number} is not an open invoice of {ctx.customer.name}.")

    allowed_amounts = _allowed_amounts(ctx, in_text)
    seen: set[tuple[int, int]] = set()
    for pattern in _AMOUNT_RES:
        for m in pattern.finditer(text):
            if m.span("num") in seen:
                continue
            seen.add(m.span("num"))
            written = m.group(0).strip().rstrip(",")
            used = _CURRENCY_OF[m.group("cur").upper().rstrip(".")]
            if used != currency:
                errors.append(f"{written} is in {used}; this customer is billed in {currency}.")
                continue
            try:
                amount = Decimal(m.group("num").replace(",", ""))
            except InvalidOperation:
                errors.append(f"{written} is not a readable amount.")
                continue
            if amount not in allowed_amounts:
                shown = format_money(amount, currency)
                errors.append(f"{shown} does not match any figure on this customer's invoices.")

    allowed_dates = {ctx.today, *extra_dates}
    for inv in ctx.open_invoices:
        allowed_dates |= {inv.invoice_date, inv.due_date}
    for written, parsed in _dates_in(text):
        if parsed is None:
            errors.append(f"{written} is not a valid date.")
        elif parsed not in allowed_dates:
            errors.append(
                f"{format_long_date(parsed)} is not an invoice date, a due date, today "
                "or a date the customer gave."
            )

    bank = org.bank_details
    own_numbers = {bank.account_number, re.sub(r"\D", "", org.phone)}
    for number in _LONG_NUMBER_RE.findall(text):
        if number not in own_numbers:
            errors.append(f"{number} is not {org.name}'s account number.")
    ifsc_like = {*_IFSC_SHAPE_RE.findall(text), *_AFTER_IFSC_RE.findall(text)}
    for code in sorted(ifsc_like - {bank.ifsc}):
        errors.append(f"{code} is not {org.name}'s IFSC.")
    for code in sorted({*_AFTER_SWIFT_RE.findall(text)} - {bank.swift_code}):
        errors.append(f"{code} is not {org.name}'s SWIFT code.")

    lowered = text.lower()
    for term in forbidden_terms:
        if term.strip() and term.strip().lower() in lowered:
            errors.append(f'Mentions "{term.strip()}", which belongs to another customer.')

    for m in COMMITMENT_RE.finditer(text):
        errors.append(f'"{m.group(0)}" commits {org.name} to something only a person can agree.')

    return list(dict.fromkeys(errors))
