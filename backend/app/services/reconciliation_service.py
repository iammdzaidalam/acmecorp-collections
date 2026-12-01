"""Statement upload, live suggestions, and applying an approved payment."""

import hashlib
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import date
from decimal import Decimal

from app.core.errors import ConflictError, NotFoundError, RuleViolation
from app.domain.dates import utc_now
from app.domain.matching import match_statement
from app.domain.matching.statement_csv import (
    CURRENCIES,
    StatementFormatError,
    parse_statement_csv,
)
from app.domain.matching.types import RowResult, StatementLine
from app.domain.models import Customer, Invoice
from app.domain.money import ZERO, to_money
from app.repositories import audit, statements
from app.repositories import claims as claims_repo
from app.repositories import customers as customers_repo
from app.repositories import invoices as invoices_repo
from app.repositories.database import Database, Doc, from_db, to_db
from app.schemas.reconciliation import (
    AllocationIn,
    AppliedOut,
    CandidateOut,
    LinkedClaimOut,
    RowOut,
    StatementOut,
    StatementSummaryOut,
    SuggestionOut,
)

MAX_UPLOAD_BYTES = 1_000_000
TDS_TOLERANCE = Decimal("1.00")  # payers round TDS to the rupee


def _fingerprint(line: StatementLine) -> str:
    raw = "|".join(
        (line.txn_date.isoformat(), line.narration, line.reference, str(line.amount), line.currency)
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def _line(doc: Doc) -> StatementLine:
    return StatementLine(
        line_no=doc["line_no"],
        txn_date=date.fromisoformat(doc["txn_date"]),
        narration=doc["narration"],
        reference=doc["reference"],
        amount=from_db(doc["amount"]),
        direction=doc["direction"],
        currency=doc["currency"],
    )


def _row_out(doc: Doc, live: RowResult | None) -> RowOut:
    """Pending rows show the matcher's current view; decided rows show what was recorded."""
    kind, reason, suggestion, claim = doc["kind"], doc["reason"], doc.get("suggestion"), None
    if live is not None:
        kind, reason = live.kind, live.reason
        suggestion = asdict(live.suggestion) if live.suggestion else None
        claim = live.claim
    return RowOut(
        id=str(doc["_id"]),
        line_no=doc["line_no"],
        txn_date=date.fromisoformat(doc["txn_date"]),
        narration=doc["narration"],
        reference=doc["reference"],
        amount=from_db(doc["amount"]),
        direction=doc["direction"],
        currency=doc["currency"],
        state=doc["state"],
        kind=kind,
        suggestion=SuggestionOut.model_validate(suggestion) if suggestion else None,
        reason=reason,
        linked_claim=LinkedClaimOut.model_validate(claim) if claim else None,
        applied=[
            AppliedOut(
                invoice_number=a["invoice_number"],
                amount=from_db(a["amount"]),
                tds_amount=from_db(a["tds_amount"]),
            )
            for a in doc.get("applied", [])
        ],
    )


async def _live_results(db: Database, row_docs: Sequence[Doc]) -> dict[int, RowResult]:
    """Match the still-pending rows against today's balances.

    shortcut: recomputed on every read, cache per statement if statements grow past ~1,000 rows.
    """
    pending = [_line(doc) for doc in row_docs if doc["state"] == "pending"]
    if not pending:
        return {}
    results = match_statement(
        pending,
        await invoices_repo.list_all(db),
        await customers_repo.list_all(db),
        await claims_repo.list_all(db),
    )
    return {result.line_no: result for result in results}


async def upload_statement(db: Database, filename: str, content: bytes) -> StatementOut:
    if len(content) > MAX_UPLOAD_BYTES:
        raise RuleViolation("The file is larger than 1 MB.")
    try:
        lines = parse_statement_csv(content)
    except StatementFormatError as exc:
        raise RuleViolation(str(exc)) from exc
    if not lines:
        raise RuleViolation("The statement has no rows.")
    lines = [replace(line, amount=to_money(line.amount)) for line in lines]

    fingerprints = [_fingerprint(line) for line in lines]
    already_applied = await statements.approved_fingerprints(db, fingerprints)
    statement_id = await statements.insert_statement(db, filename[:200], utc_now(), len(lines))
    rows: list[Doc] = []
    for line, fingerprint in zip(lines, fingerprints, strict=True):
        state, kind, reason = "pending", "none", ""
        if line.direction == "debit":
            state, kind, reason = "ignored", "debit", "Money out: not a receipt"
        elif line.amount == ZERO:
            state, reason = "ignored", "No amount on this line"
        elif line.currency not in CURRENCIES:
            state, reason = "ignored", f"AcmeCorp does not bill in {line.currency}"
        elif fingerprint in already_applied:
            state, kind = "ignored", "duplicate"
            reason = "Already applied from an earlier upload of this statement"
        rows.append(
            {
                "statement_id": statement_id,
                "line_no": line.line_no,
                "txn_date": line.txn_date.isoformat(),
                "narration": line.narration,
                "reference": line.reference,
                "amount": to_db(line.amount),
                "direction": line.direction,
                "currency": line.currency,
                "fingerprint": fingerprint,
                "state": state,
                "kind": kind,
                "reason": reason,
                "suggestion": None,
                "applied": [],
            }
        )
    await statements.insert_rows(db, rows)
    await audit.record(db, "admin", "statement.uploaded", "statement", statement_id)
    return await get_statement(db, statement_id)


async def list_statements(db: Database) -> list[StatementSummaryOut]:
    pending = await statements.pending_counts(db)
    return [
        StatementSummaryOut(
            id=str(doc["_id"]),
            filename=doc["filename"],
            uploaded_at=doc["uploaded_at"],
            row_count=doc["row_count"],
            pending_count=pending.get(str(doc["_id"]), 0),
        )
        for doc in await statements.list_statements(db)
    ]


async def get_statement(db: Database, statement_id: str) -> StatementOut:
    statement = await statements.get_statement(db, statement_id)
    if statement is None:
        raise NotFoundError("Statement not found.")
    row_docs = await statements.list_rows(db, statement_id)
    live = await _live_results(db, row_docs)
    return StatementOut(
        id=statement_id,
        filename=statement["filename"],
        uploaded_at=statement["uploaded_at"],
        rows=[
            _row_out(doc, live.get(doc["line_no"]) if doc["state"] == "pending" else None)
            for doc in row_docs
        ],
    )


async def _get_row_out(db: Database, row_id: str) -> RowOut:
    doc = await _require_row(db, row_id)
    if doc["state"] != "pending":
        return _row_out(doc, None)
    live = await _live_results(db, await statements.list_rows(db, doc["statement_id"]))
    return _row_out(doc, live.get(doc["line_no"]))


async def _require_row(db: Database, row_id: str) -> Doc:
    doc = await statements.get_row(db, row_id)
    if doc is None:
        raise NotFoundError("Statement row not found.")
    return doc


async def list_candidates(db: Database, row_id: str) -> list[CandidateOut]:
    """Every open invoice in the row's currency; exact-amount ones first."""
    row = await _require_row(db, row_id)
    amount = from_db(row["amount"])
    customers = {c.customer_id: c for c in await customers_repo.list_all(db)}
    open_invoices = [
        i
        for i in await invoices_repo.list_all(db, status="sent")
        if i.is_open and i.currency == row["currency"]
    ]
    open_invoices.sort(key=lambda i: (i.balance_due != amount, i.customer_name, i.due_date))
    return [
        CandidateOut(
            invoice_number=i.invoice_number,
            customer_id=i.customer_id,
            customer_name=i.customer_name,
            invoice_date=i.invoice_date,
            due_date=i.due_date,
            balance_due=i.balance_due,
            tds_amount=i.tds_on_subtotal() if customers[i.customer_id].is_in_india else None,
        )
        for i in open_invoices
    ]


async def reject_row(db: Database, row_id: str) -> RowOut:
    await _require_row(db, row_id)
    if not await statements.decide(db, row_id, "rejected", {"decided_at": utc_now()}):
        raise ConflictError("This row has already been decided.")
    await audit.record(db, "admin", "row.rejected", "statement_row", row_id)
    return await _get_row_out(db, row_id)


async def approve_row(db: Database, row_id: str, allocations: Sequence[AllocationIn]) -> RowOut:
    """Apply a receipt to one or more invoices, all or nothing."""
    row = await _require_row(db, row_id)
    if row["state"] != "pending":
        raise ConflictError("This row has already been decided.")
    receipt = from_db(row["amount"])
    numbers = [a.invoice_number for a in allocations]
    if len(set(numbers)) != len(numbers):
        raise RuleViolation("Each invoice can appear only once.")
    if sum((a.amount for a in allocations), ZERO) > receipt:
        raise RuleViolation("The allocations add up to more than the receipt.")

    # What the matcher thought at the moment of approval, kept for the audit trail.
    snapshot = await _get_row_out(db, row_id)

    customers = {c.customer_id: c for c in await customers_repo.list_all(db)}
    async with db.client.start_session() as session, await session.start_transaction():
        if await statements.approved_elsewhere(
            db, row["fingerprint"], row["statement_id"], session
        ):
            raise ConflictError(
                "This receipt was already applied from another upload of the statement."
            )
        applied: list[Doc] = []
        for allocation in allocations:
            invoice = await invoices_repo.get(db, allocation.invoice_number, session)
            if invoice is None or not invoice.is_open:
                raise RuleViolation(f"{allocation.invoice_number} is not an open invoice.")
            if invoice.currency != row["currency"]:
                raise RuleViolation(
                    f"{invoice.invoice_number} is in {invoice.currency}; "
                    f"the receipt is in {row['currency']}."
                )
            shortfall = invoice.balance_due - allocation.amount
            if shortfall < 0:
                raise RuleViolation(
                    f"{allocation.amount} is more than the balance of {invoice.invoice_number}."
                )
            if shortfall > 0 and allocation.shortfall_action is None:
                raise RuleViolation(
                    f"Choose how to treat the shortfall on {invoice.invoice_number}."
                )
            tds = shortfall if allocation.shortfall_action == "close_tds" else ZERO
            if tds > 0:
                _check_tds_write_off(invoice, customers[invoice.customer_id], tds)
            if not await invoices_repo.apply_payment(
                db, invoice.invoice_number, allocation.amount, tds, session
            ):
                raise ConflictError(f"{invoice.invoice_number} changed; reload and try again.")
            applied.append(
                {
                    "invoice_number": invoice.invoice_number,
                    "customer_id": invoice.customer_id,
                    "amount": to_db(allocation.amount),
                    "tds_amount": to_db(tds),
                }
            )

        decided = {
            "applied": applied,
            "decided_at": utc_now(),
            "kind": snapshot.kind,
            "reason": snapshot.reason,
            "suggestion": _suggestion_doc(snapshot),
        }
        if not await statements.decide(db, row_id, "approved", decided, session):
            raise ConflictError("This row has already been decided.")
        await statements.insert_payments(
            db,
            [
                {
                    **payment,
                    "statement_row_id": row_id,
                    "currency": row["currency"],
                    "txn_date": row["txn_date"],
                    "applied_at": utc_now(),
                }
                for payment in applied
            ],
            session,
        )
        await audit.record(
            db, "admin", "payment.applied", "statement_row", row_id, {"invoices": numbers}, session
        )
    return await _get_row_out(db, row_id)


def _check_tds_write_off(invoice: Invoice, customer: Customer, shortfall: Decimal) -> None:
    """Closing as TDS writes the shortfall off, so it must be a plausible TDS amount."""
    if not customer.is_in_india:
        raise RuleViolation(
            f"{invoice.invoice_number}: TDS applies only to customers in India. "
            "Leave the balance open."
        )
    limit = max(invoice.tds_on_subtotal(), invoice.tds_on_taxable_value()) + TDS_TOLERANCE
    if shortfall > limit:
        raise RuleViolation(
            f"{invoice.invoice_number}: the shortfall of {shortfall} is more than the TDS on "
            "this invoice. Leave the balance open."
        )


def _suggestion_doc(row: RowOut) -> Doc | None:
    """The suggestion as shown at approval time, kept as a read-only record (money as text)."""
    return row.suggestion.model_dump(mode="json") if row.suggestion else None
