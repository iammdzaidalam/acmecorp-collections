"""The collections agent: reminders out, replies in, and the Needs attention queue.

The order of work for an inbound email follows Figure 3 of the brief:
pre-filter -> resolve customer and thread -> context -> classify (LLM) -> route (code)
-> draft (templates) -> validate -> send, or hand to a person.
"""

import asyncio
import logging
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError, RuleViolation, ServiceUnavailable
from app.domain.agent import mail_filter, templates
from app.domain.agent.classification import Classification
from app.domain.agent.context import AgentContext, build_context
from app.domain.agent.prompts import SYSTEM_PROMPT, build_user_prompt
from app.domain.agent.routing import REASON_LABELS, decide
from app.domain.agent.validator import validate_draft
from app.domain.dates import utc_now
from app.domain.matching.narration import LEGAL
from app.domain.matching.types import PaymentClaim
from app.domain.models import PLACEHOLDER_EMAIL_DOMAIN, Customer, Invoice, Organization
from app.integrations import llm
from app.integrations.email import imap, smtp
from app.repositories import audit
from app.repositories import claims as claims_repo
from app.repositories import conversations as repo
from app.repositories import customers as customers_repo
from app.repositories import invoices as invoices_repo
from app.repositories.database import Database, Doc
from app.schemas.collections import (
    CollectionsStatusOut,
    ConversationOut,
    ConversationSummaryOut,
    InboundOut,
    InboxCheckOut,
    MessageOut,
    ReminderInvoiceOut,
    ReminderPreviewOut,
    ReminderSent,
    ReminderSkipped,
    ReviewItemOut,
    SendRemindersResponse,
)
from app.services import organization_service

logger = logging.getLogger(__name__)

MAILBOX = "INBOX"
EXCERPT_CHARS = 280
# Reasons that stop reminders to a customer until a person has dealt with them.
HOLD_REMINDER_REASONS = ("dispute", "legal_threat")
SERVICE_REASON_LABELS = {**REASON_LABELS, "send_failed": "Reply could not be sent"}

_inbox_lock = asyncio.Lock()
# shortcut: in-process lock, claim invoices in the database if there is ever a second worker.
_reminder_lock = asyncio.Lock()


# --- Shared helpers ------------------------------------------------------------------


def _forbidden_terms(customers: Sequence[Customer], current: Customer | None) -> list[str]:
    """Other customers' names and addresses: none may appear in an email to this one."""
    terms: list[str] = []
    for other in customers:
        if current is None or other.customer_id != current.customer_id:
            terms += [other.name, _short_name(other.name), other.contact_email]
    return terms


def _short_name(name: str) -> str:
    """'Brightline Logistics Pvt Ltd' -> 'Brightline Logistics', as people write it."""
    words = name.split()
    while len(words) > 1 and words[-1].upper().strip(".") in LEGAL:
        words.pop()
    return " ".join(words)


def _may_email(settings: Settings, address: str) -> str | None:
    """None if this address may be emailed, otherwise the reason it may not."""
    if not settings.mail_configured:
        return "Email is not configured (set the SMTP and IMAP values in .env)"
    if address.endswith("@" + PLACEHOLDER_EMAIL_DOMAIN):
        return "Placeholder address: set a real inbox for this customer first"
    allowlist = settings.csv(settings.outbound_allowlist)
    if allowlist and address.lower() not in allowlist:
        return "Address is not on OUTBOUND_ALLOWLIST"
    return None


async def _send_in_conversation(
    db: Database,
    settings: Settings,
    organization: Organization,
    conversation: Doc,
    to_addr: str,
    subject: str,
    body: str,
    kind: str,
) -> None:
    """Send one email on a conversation's thread and store it."""
    blocked = _may_email(settings, to_addr)
    if blocked:
        raise RuleViolation(blocked)
    conversation_id = str(conversation["_id"])
    earlier = [m["message_id"] for m in await repo.list_messages(db, conversation_id)]
    if kind == "reminder":  # a thread we start carries the token; a reply keeps the subject as is
        subject = mail_filter.subject_with_token(subject, conversation["thread_token"])
    email = smtp.OutgoingEmail(
        to_addr=to_addr,
        subject=subject,
        body=body,
        in_reply_to=earlier[-1] if earlier else None,
        references=tuple(earlier[-10:]),
    )
    try:
        message_id = await asyncio.to_thread(
            smtp.send, settings, organization.accounts_contact_name, email
        )
    except (OSError, ValueError) as exc:  # smtplib errors are OSErrors; bad headers ValueError
        logger.warning("smtp send failed: %s", type(exc).__name__)
        raise ServiceUnavailable(
            "The mail server refused the message. Check SMTP settings."
        ) from exc
    await repo.add_message(
        db,
        {
            "conversation_id": conversation_id,
            "direction": "out",
            "kind": kind,
            "message_id": message_id,
            "in_reply_to": email.in_reply_to,
            "references": list(email.references),
            "from_addr": settings.org_email.lower(),
            "to_addr": to_addr,
            "subject": email.subject,
            "body_text": body,
            "sent_at": utc_now(),
            "intent": None,
        },
    )


async def _conversation_for(db: Database, customer_id: str | None, subject: str) -> Doc:
    """One thread per customer: reuse theirs, or start one. Unknown senders always get a new one."""
    if customer_id is not None:
        existing = await repo.latest_for_customer(db, customer_id)
        if existing is not None:
            return existing
    return await repo.create(db, customer_id, subject, mail_filter.make_thread_token(), utc_now())


# --- Reminders -----------------------------------------------------------------------


def _due_for_reminder(invoice: Invoice, settings: Settings) -> bool:
    today = settings.today()
    if not invoice.is_overdue(today):
        return False
    if invoice.promised_date and invoice.promised_date >= today:
        return False  # the customer gave a date; wait for it
    if invoice.last_reminder_at is None:
        return True
    cooldown = timedelta(days=settings.reminder_cooldown_days)
    return utc_now() - invoice.last_reminder_at >= cooldown


async def _reminder_previews(db: Database, settings: Settings) -> list[ReminderPreviewOut]:
    organization = await organization_service.get_organization(db, settings)
    invoices = await invoices_repo.list_all(db, status="sent")
    on_hold = await repo.customers_with_open_items(db, HOLD_REMINDER_REASONS)
    today = settings.today()
    previews: list[ReminderPreviewOut] = []
    for customer in await customers_repo.list_all(db):
        ctx = build_context(organization, customer, invoices, today)
        if not ctx.overdue_invoices:
            continue
        due = [i for i in ctx.overdue_invoices if _due_for_reminder(i, settings)]
        skip_reason = _may_email(settings, customer.contact_email)
        if customer.email_status == "bouncing":
            skip_reason = "Mail to this address bounced: correct the address first"
        elif customer.customer_id in on_hold:
            skip_reason = "Open dispute or legal item in Needs attention"
        elif not due:
            skip_reason = (
                f"Already reminded in the last {settings.reminder_cooldown_days} days, "
                "or the customer has promised a payment date"
            )
        listed = due or list(ctx.overdue_invoices)
        subject, body = templates.render_reminder(ctx, listed)
        previews.append(
            ReminderPreviewOut(
                customer_id=customer.customer_id,
                customer_name=customer.name,
                contact_email=customer.contact_email,
                currency=customer.currency,
                sendable=skip_reason is None,
                skip_reason=skip_reason,
                invoices=[
                    ReminderInvoiceOut(
                        invoice_number=i.invoice_number,
                        balance_due=i.balance_due,
                        due_date=i.due_date,
                        days_overdue=i.days_overdue(today),
                    )
                    for i in listed
                ],
                total=sum((i.balance_due for i in listed), Decimal("0.00")),
                subject=subject,
                body=body,
            )
        )
    return previews


async def preview_reminders(db: Database, settings: Settings) -> list[ReminderPreviewOut]:
    return await _reminder_previews(db, settings)


async def send_reminders(
    db: Database, settings: Settings, customer_ids: Sequence[str]
) -> SendRemindersResponse:
    """Send what the preview shows, for the chosen customers. Figures come from the database."""
    async with _reminder_lock:  # a double click waits, then finds the cooldown already started
        return await _send_reminders(db, settings, customer_ids)


async def _send_reminders(
    db: Database, settings: Settings, customer_ids: Sequence[str]
) -> SendRemindersResponse:
    organization = await organization_service.get_organization(db, settings)
    customers = await customers_repo.list_all(db)
    by_id = {c.customer_id: c for c in customers}
    previews = {p.customer_id: p for p in await _reminder_previews(db, settings)}
    invoices = await invoices_repo.list_all(db, status="sent")
    result = SendRemindersResponse(sent=[], skipped=[])
    for customer_id in dict.fromkeys(customer_ids):
        preview = previews.get(customer_id)
        if preview is None:
            result.skipped.append(
                ReminderSkipped(customer_id=customer_id, reason="Nothing overdue")
            )
            continue
        if not preview.sendable:
            result.skipped.append(
                ReminderSkipped(customer_id=customer_id, reason=preview.skip_reason or "")
            )
            continue
        customer = by_id[customer_id]
        ctx = build_context(organization, customer, invoices, settings.today())
        errors = validate_draft(
            f"{preview.subject}\n{preview.body}",
            ctx,
            forbidden_terms=_forbidden_terms(customers, customer),
        )
        if errors:  # a template bug, not a user error: refuse rather than send a wrong figure
            logger.error("reminder for %s failed validation: %s", customer_id, errors)
            result.skipped.append(
                ReminderSkipped(customer_id=customer_id, reason="Reminder failed validation")
            )
            continue
        conversation = await _conversation_for(db, customer_id, preview.subject)
        try:
            await _send_in_conversation(
                db,
                settings,
                organization,
                conversation,
                customer.contact_email,
                preview.subject,
                preview.body,
                "reminder",
            )
        except ServiceUnavailable as exc:
            result.skipped.append(ReminderSkipped(customer_id=customer_id, reason=exc.detail))
            continue
        numbers = [i.invoice_number for i in preview.invoices]
        await invoices_repo.set_last_reminder(db, numbers, utc_now())
        await audit.record(
            db, "admin", "reminder.sent", "customer", customer_id, {"invoices": numbers}
        )
        result.sent.append(
            ReminderSent(customer_id=customer_id, conversation_id=str(conversation["_id"]))
        )
    return result


# --- Inbound mail --------------------------------------------------------------------


async def _add_review_item(
    db: Database,
    conversation_id: str,
    customer_id: str | None,
    inbound_doc_id: str | None,
    reason: str,
    detail: str,
    draft: str,
    errors: Sequence[str] = (),
) -> None:
    await repo.add_review_item(
        db,
        {
            "conversation_id": conversation_id,
            "customer_id": customer_id,
            "inbound_message_id": inbound_doc_id,
            "reason": reason,
            "reason_detail": detail,
            "draft_text": draft,
            "validation_errors": list(errors),
            "status": "open",
            "created_at": utc_now(),
        },
    )


async def _resolve_conversation(
    db: Database, email: imap.IncomingEmail, customer: Customer | None
) -> tuple[Doc, bool]:
    """Find the thread: reply headers, then the subject token, then the customer's own thread.

    Returns the conversation and whether the sender does not belong on the thread the email
    pointed at. In that case a fresh conversation is used, so nothing lands on (or leaks from)
    another customer's thread.
    """
    sender_id = customer.customer_id if customer else None
    pointed_at: Doc | None = None
    referenced = [*email.references, *([email.in_reply_to] if email.in_reply_to else [])]
    outbound = await repo.find_outbound(db, referenced)
    if outbound is not None:
        pointed_at = await repo.get(db, outbound["conversation_id"])
    if pointed_at is None:
        token = mail_filter.find_thread_token(email.subject)
        if token:
            pointed_at = await repo.find_by_token(db, token)
    if pointed_at is not None:
        if pointed_at["customer_id"] == sender_id:
            return pointed_at, False
        fresh = await repo.create(
            db, sender_id, email.subject, mail_filter.make_thread_token(), utc_now()
        )
        return fresh, True
    return await _conversation_for(db, sender_id, email.subject), False


async def _bounced_customer(
    db: Database, email: imap.IncomingEmail
) -> tuple[Doc | None, str | None, bool]:
    """A bounce comes from the mail system, so find the customer through the thread it refers to.

    The last value says whether the bounce quotes one of our own Message-IDs. Anyone can send
    mail that looks like a bounce, so only that proof may mark an address undeliverable.
    """
    referenced = [*email.references, *([email.in_reply_to] if email.in_reply_to else [])]
    outbound = await repo.find_outbound(db, referenced)
    if outbound is None:
        for customer in await customers_repo.list_all(db):
            if mail_filter.mentions_address(email.body_text, customer.contact_email):
                conversation = await repo.latest_for_customer(db, customer.customer_id)
                return conversation, customer.customer_id, False
        return None, None, False
    conversation = await repo.get(db, outbound["conversation_id"])
    return conversation, conversation["customer_id"] if conversation else None, True


def _inbound_doc(email: imap.IncomingEmail, conversation_id: str, kind: str) -> Doc:
    return {
        "conversation_id": conversation_id,
        "direction": "in",
        "kind": kind,
        "message_id": email.message_id,
        "in_reply_to": email.in_reply_to,
        "references": list(email.references),
        "from_addr": email.from_addr,
        "to_addr": email.to_addr,
        "subject": email.subject,
        "body_text": email.body_text,
        "sent_at": email.received_at,
        "intent": None,
    }


async def process_inbound(db: Database, settings: Settings, email: imap.IncomingEmail) -> str:
    """Handle one inbound email. Returns 'ignored', 'auto_replied' or 'needs_attention'."""
    own_addresses = {settings.org_email.lower(), settings.smtp_user.lower()}
    if email.from_addr in own_addresses or await repo.message_exists(db, email.message_id):
        return "ignored"

    mail_kind = mail_filter.classify_mail(
        email.headers, email.from_addr, email.subject, email.content_type
    )
    if mail_kind == "bounce":
        return await _handle_bounce(db, email)

    customer = await customers_repo.get_by_email(db, email.from_addr)
    if customer is not None and not mail_filter.sender_is_authentic(email.headers):
        return await _handle_unverified(db, email, customer)
    conversation, mismatch = await _resolve_conversation(db, email, customer)
    conversation_id = str(conversation["_id"])
    stored_kind = "auto_reply" if mail_kind == "auto_reply" else "customer"
    inbound_id = await repo.add_message(db, _inbound_doc(email, conversation_id, stored_kind))
    if inbound_id is None or mail_kind == "auto_reply":
        return "ignored"  # a duplicate, or an out-of-office reply: stored, never answered

    if customer is None:
        await _add_review_item(
            db,
            conversation_id,
            None,
            inbound_id,
            "unknown_sender",
            "The sender's address does not match any customer. Nothing was shared.",
            templates.render_holding_draft(None, "unknown_sender"),
        )
        return "needs_attention"

    organization = await organization_service.get_organization(db, settings)
    customers = await customers_repo.list_all(db)
    claimed = [
        number
        for claim in await claims_repo.list_all(db)
        if claim.customer_id == customer.customer_id
        for number in claim.invoice_numbers
    ]
    ctx = build_context(
        organization,
        customer,
        await invoices_repo.list_all(db, customer.customer_id),
        settings.today(),
        claimed,
    )
    if mismatch:
        await _add_review_item(
            db,
            conversation_id,
            customer.customer_id,
            inbound_id,
            "thread_mismatch",
            "This customer replied on a thread that belongs to a different customer.",
            templates.render_holding_draft(ctx, "thread_mismatch"),
        )
        return "needs_attention"

    # Only the new text is classified: quoted history contains our own earlier wording.
    text = mail_filter.strip_quoted_reply(email.body_text) or email.body_text
    try:
        classification, provider = await llm.classify(
            llm.build_classifiers(settings),
            llm.ClassifyRequest(
                system=SYSTEM_PROMPT,
                user=build_user_prompt(ctx, email.subject, text),
                subject=email.subject,
                body=text,
                today=settings.today(),
            ),
        )
    except llm.LLMError:
        await _add_review_item(
            db,
            conversation_id,
            customer.customer_id,
            inbound_id,
            "llm_unavailable",
            "No LLM provider answered, so the email was not classified.",
            templates.render_holding_draft(ctx, "llm_unavailable"),
        )
        return "needs_attention"

    classification = _with_extracted_details(classification, text)
    await repo.set_message_classification(
        db, email.message_id, ", ".join(classification.intents), provider
    )
    if "paid_claim" in classification.intents:
        await _record_claim(db, ctx, classification, conversation_id, text, email)

    since = utc_now() - timedelta(hours=24)
    recent = await repo.count_auto_replies_since(db, conversation_id, since)
    decision = decide(classification, text, ctx, recent)
    if not decision.auto_reply:
        await _add_review_item(
            db,
            conversation_id,
            customer.customer_id,
            inbound_id,
            decision.reason,
            decision.reason_detail,
            templates.render_holding_draft(ctx, decision.reason),
        )
        return "needs_attention"

    draft = templates.render_reply(ctx, classification, classification.opening)
    errors = validate_draft(
        draft,
        ctx,
        extra_dates=[classification.promised_date] if classification.promised_date else [],
        forbidden_terms=_forbidden_terms(customers, customer),
    )
    if errors:
        await _add_review_item(
            db,
            conversation_id,
            customer.customer_id,
            inbound_id,
            "validation_failed",
            "The automatic answer contained a figure that could not be verified.",
            draft,
            errors,
        )
        return "needs_attention"

    try:
        await _send_in_conversation(
            db,
            settings,
            organization,
            conversation,
            customer.contact_email,
            _reply_subject(email.subject),
            draft,
            "agent_reply",
        )
    except (RuleViolation, ServiceUnavailable) as exc:
        await _add_review_item(
            db, conversation_id, customer.customer_id, inbound_id, "send_failed", exc.detail, draft
        )
        return "needs_attention"

    if "promise_to_pay" in classification.intents and classification.promised_date:
        promised_for = [
            n for n in classification.mentioned_invoice_numbers if n in ctx.invoice_numbers
        ] or sorted(ctx.invoice_numbers)
        await invoices_repo.set_promised_date(db, promised_for, classification.promised_date)
    await audit.record(
        db,
        "agent",
        "reply.sent",
        "conversation",
        conversation_id,
        {"intents": list(classification.intents), "provider": provider},
    )
    return "auto_replied"


def _reply_subject(subject: str) -> str:
    """The customer's subject, unchanged. Gmail splits the thread if a reply's subject differs."""
    subject = subject.strip()
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


def _with_extracted_details(classification: Classification, text: str) -> Classification:
    """Invoice numbers and payment references are also read by regex, so they do not depend
    on the model noticing them."""
    numbers = dict.fromkeys(
        [*classification.mentioned_invoice_numbers, *mail_filter.extract_invoice_numbers(text)]
    )
    reference = classification.payment_reference or mail_filter.extract_payment_reference(text)
    return classification.model_copy(
        update={"mentioned_invoice_numbers": list(numbers), "payment_reference": reference}
    )


async def _record_claim(
    db: Database,
    ctx: AgentContext,
    classification: Classification,
    conversation_id: str,
    text: str,
    email: imap.IncomingEmail,
) -> None:
    """Note a 'we paid' email as evidence for reconciliation. No invoice field changes."""
    claim = PaymentClaim(
        customer_id=ctx.customer.customer_id,
        invoice_numbers=tuple(
            n for n in classification.mentioned_invoice_numbers if n in ctx.invoice_numbers
        ),
        reference=classification.payment_reference,
        conversation_id=conversation_id,
        excerpt=text.strip()[:EXCERPT_CHARS],
        received_at=email.received_at,
    )
    await claims_repo.add(db, claim, email.message_id)


async def _handle_unverified(db: Database, email: imap.IncomingEmail, customer: Customer) -> str:
    """The From address is a customer's but failed SPF/DKIM/DMARC: store it, act on nothing."""
    conversation = await repo.create(
        db, customer.customer_id, email.subject, mail_filter.make_thread_token(), utc_now()
    )
    conversation_id = str(conversation["_id"])
    inbound_id = await repo.add_message(db, _inbound_doc(email, conversation_id, "customer"))
    if inbound_id is None:
        return "ignored"
    await _add_review_item(
        db,
        conversation_id,
        customer.customer_id,
        inbound_id,
        "unverified_sender",
        "The receiving mail server could not verify that this email came from the customer's "
        "address. It was not classified and nothing was recorded from it.",
        "",
    )
    return "needs_attention"


async def _handle_bounce(db: Database, email: imap.IncomingEmail) -> str:
    conversation, customer_id, proven = await _bounced_customer(db, email)
    if conversation is None:
        conversation = await _conversation_for(db, None, email.subject)
    conversation_id = str(conversation["_id"])
    inbound_id = await repo.add_message(db, _inbound_doc(email, conversation_id, "bounce"))
    if inbound_id is None:
        return "ignored"
    if customer_id and proven:
        await customers_repo.mark_bouncing(db, customer_id)
    detail = (
        "An email could not be delivered. Correct the customer's address, then dismiss this."
        if proven
        else "This looks like a delivery failure but does not refer to an email we sent, so "
        "reminders to the customer continue. Check the address, then dismiss this."
    )
    await _add_review_item(db, conversation_id, customer_id, inbound_id, "bounce", detail, "")
    return "needs_attention"


async def check_inbox(db: Database, settings: Settings) -> InboxCheckOut:
    """Fetch and process new mail. The poller and the button share one lock."""
    if not settings.mail_configured:
        raise ServiceUnavailable("Email is not configured. Set the SMTP and IMAP values in .env.")
    async with _inbox_lock:
        counts = InboxCheckOut()
        for folder in (MAILBOX, imap.JUNK):
            await _read_folder(db, settings, folder, counts)
        return counts


def _is_bounce(email: imap.IncomingEmail) -> bool:
    kind = mail_filter.classify_mail(
        email.headers, email.from_addr, email.subject, email.content_type
    )
    return kind == "bounce"


async def _read_folder(
    db: Database, settings: Settings, folder: str, counts: InboxCheckOut
) -> None:
    state = await repo.get_mail_state(db, folder)
    try:
        fetched = await asyncio.to_thread(
            imap.fetch_new, settings, folder, state.get("uidvalidity"), state.get("last_uid")
        )
    except Exception as exc:  # any IMAP failure is reported, never raised into the poller
        if folder == imap.JUNK:  # the inbox was already read; its results must stand
            logger.warning("could not read the spam folder: %s", type(exc).__name__)
            return
        error = f"{type(exc).__name__}: could not read the inbox"
        await repo.set_mail_state(db, MAILBOX, {"last_poll_at": utc_now(), "last_error": error})
        raise ServiceUnavailable("Could not read the inbox. Check IMAP settings.") from exc

    emails = fetched.emails
    if folder == imap.JUNK:
        # A new mailbox often files a customer's first reply as spam. Real spam stays unread.
        # A delivery failure filed as spam still has to stop reminders to a dead address.
        known = {c.contact_email for c in await customers_repo.list_all(db)}
        emails = tuple(e for e in emails if e.from_addr in known or _is_bounce(e))
    counts.fetched += len(emails)
    for email in emails:
        outcome = await process_inbound(db, settings, email)
        setattr(counts, outcome, getattr(counts, outcome) + 1)
        # Saved per message, so a crash never re-reads mail that was already handled.
        await repo.set_mail_state(db, folder, {"last_uid": email.uid})
    await repo.set_mail_state(
        db,
        folder,
        {
            "uidvalidity": fetched.uidvalidity,
            "last_uid": fetched.last_uid,
            "last_poll_at": utc_now(),
            "last_error": None,
        },
    )


async def get_status(db: Database, settings: Settings) -> CollectionsStatusOut:
    state = await repo.get_mail_state(db, MAILBOX)
    return CollectionsStatusOut(
        mail_configured=settings.mail_configured,
        llm_provider=" → ".join(c.name for c in llm.build_classifiers(settings)) or "none",
        poll_seconds=settings.imap_poll_seconds,
        last_poll_at=state.get("last_poll_at"),
        last_error=state.get("last_error"),
        today=settings.today(),
    )


# --- Conversations and Needs attention -----------------------------------------------


def _message_out(doc: Doc) -> MessageOut:
    return MessageOut(
        id=str(doc["_id"]), **{k: doc[k] for k in MessageOut.model_fields if k != "id"}
    )


async def list_conversations(db: Database) -> list[ConversationSummaryOut]:
    names = {c.customer_id: c.name for c in await customers_repo.list_all(db)}
    counts = await repo.message_counts(db)
    open_items = await repo.open_review_counts(db)
    return [
        _summary(doc, names, counts.get(str(doc["_id"]), 0), open_items.get(str(doc["_id"]), 0))
        for doc in await repo.list_all(db)
    ]


def _summary(
    doc: Doc, names: dict[str, str], messages: int, open_items: int
) -> ConversationSummaryOut:
    return ConversationSummaryOut(
        id=str(doc["_id"]),
        customer_id=doc["customer_id"],
        customer_name=names.get(doc["customer_id"] or ""),
        subject=doc["subject"],
        status="needs_attention" if open_items else "open",
        last_message_at=doc["last_message_at"],
        message_count=messages,
        open_review_items=open_items,
    )


async def get_conversation(db: Database, conversation_id: str) -> ConversationOut:
    doc = await repo.get(db, conversation_id)
    if doc is None:
        raise NotFoundError("Conversation not found.")
    names = {c.customer_id: c.name for c in await customers_repo.list_all(db)}
    messages = await repo.list_messages(db, conversation_id)
    open_items = (await repo.open_review_counts(db)).get(conversation_id, 0)
    summary = _summary(doc, names, len(messages), open_items)
    return ConversationOut(**summary.model_dump(), messages=[_message_out(m) for m in messages])


async def _review_out(db: Database, doc: Doc, names: dict[str, str]) -> ReviewItemOut:
    inbound = (
        await repo.get_message(db, doc["inbound_message_id"]) if doc["inbound_message_id"] else None
    )
    return ReviewItemOut(
        id=str(doc["_id"]),
        conversation_id=doc["conversation_id"],
        customer_id=doc["customer_id"],
        customer_name=names.get(doc["customer_id"] or ""),
        reason=SERVICE_REASON_LABELS.get(doc["reason"], doc["reason"]),
        reason_detail=doc["reason_detail"],
        inbound=InboundOut(
            from_addr=inbound["from_addr"],
            subject=inbound["subject"],
            body_text=inbound["body_text"],
            received_at=inbound["sent_at"],
        )
        if inbound
        else None,
        draft_text=doc["draft_text"],
        validation_errors=doc["validation_errors"],
        status=doc["status"],
        created_at=doc["created_at"],
    )


async def list_review_items(db: Database, status: str | None) -> list[ReviewItemOut]:
    names = {c.customer_id: c.name for c in await customers_repo.list_all(db)}
    docs = await repo.list_review_items(db, status)
    return list(await asyncio.gather(*(_review_out(db, doc, names) for doc in docs)))


async def _require_open_item(db: Database, item_id: str) -> Doc:
    doc = await repo.get_review_item(db, item_id)
    if doc is None:
        raise NotFoundError("Item not found.")
    if doc["status"] != "open":
        raise ConflictError("This item has already been handled.")
    return doc


async def _one_review_out(db: Database, item_id: str) -> ReviewItemOut:
    doc = await repo.get_review_item(db, item_id)
    assert doc is not None  # callers have just read or written it
    names = {c.customer_id: c.name for c in await customers_repo.list_all(db)}
    return await _review_out(db, doc, names)


async def update_draft(db: Database, item_id: str, draft_text: str) -> ReviewItemOut:
    await _require_open_item(db, item_id)
    await repo.update_open_review_item(db, item_id, {"draft_text": draft_text})
    return await _one_review_out(db, item_id)


async def dismiss_item(db: Database, item_id: str) -> ReviewItemOut:
    await _require_open_item(db, item_id)
    await repo.update_open_review_item(db, item_id, {"status": "dismissed", "closed_at": utc_now()})
    await audit.record(db, "admin", "review.dismissed", "review_item", item_id)
    return await _one_review_out(db, item_id)


async def _validate_human_draft(
    db: Database, settings: Settings, item: Doc, draft_text: str, organization: Organization
) -> list[str]:
    """A person's edit goes through the same validator as the agent's own drafts."""
    customers = await customers_repo.list_all(db)
    customer = next((c for c in customers if c.customer_id == item["customer_id"]), None)
    if customer is None:
        # Unknown sender: there is no account, so the reply may not carry any account data.
        errors = [
            f"{number} must not be shared with an unknown sender"
            for number in mail_filter.extract_invoice_numbers(draft_text)
        ]
        lowered = draft_text.lower()
        errors += [
            f"Mentions a customer ({term}) to an unknown sender"
            for term in _forbidden_terms(customers, None)
            if term.lower() in lowered
        ]
        return errors
    invoices = await invoices_repo.list_all(db, customer.customer_id)
    ctx = build_context(organization, customer, invoices, settings.today())
    promised = [i.promised_date for i in invoices if i.promised_date]
    return validate_draft(
        draft_text, ctx, extra_dates=promised, forbidden_terms=_forbidden_terms(customers, customer)
    )


async def send_item(
    db: Database, settings: Settings, item_id: str, draft_text: str, override_validation: bool
) -> ReviewItemOut:
    item = await _require_open_item(db, item_id)
    inbound = (
        await repo.get_message(db, item["inbound_message_id"])
        if item["inbound_message_id"]
        else None
    )
    if item["reason"] == "bounce" or inbound is None:
        raise RuleViolation("There is nobody to reply to here. Fix the address, then dismiss.")
    organization = await organization_service.get_organization(db, settings)
    errors = await _validate_human_draft(db, settings, item, draft_text, organization)
    if errors and not override_validation:
        await repo.update_open_review_item(
            db, item_id, {"draft_text": draft_text, "validation_errors": errors}
        )
        raise RuleViolation(
            "The draft has figures that do not match the records.", validation_errors=errors
        )

    conversation = await repo.get(db, item["conversation_id"])
    assert conversation is not None  # review items are only created on a stored conversation
    # Claim the item before sending, so a double click cannot send the reply twice.
    if not await repo.update_open_review_item(
        db, item_id, {"status": "sent", "draft_text": draft_text, "closed_at": utc_now()}
    ):
        raise ConflictError("This item has already been handled.")
    try:
        await _send_in_conversation(
            db,
            settings,
            organization,
            conversation,
            inbound["from_addr"],
            _reply_subject(inbound["subject"]),
            draft_text,
            "human_reply",
        )
    except (RuleViolation, ServiceUnavailable):
        await repo.reopen_review_item(db, item_id)
        raise
    await audit.record(
        db,
        "admin",
        "review.sent",
        "review_item",
        item_id,
        {"validation_overridden": bool(errors), "error_count": len(errors)},
    )
    return await _one_review_out(db, item_id)
