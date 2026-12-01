"""The cross-row pass: accept suggestions best-first against remaining balances; write reasons."""

import heapq
import re
from collections.abc import Sequence
from decimal import Decimal

from app.domain.dates import format_long_date
from app.domain.matching.narration import non_customer_reason, parse_narration
from app.domain.matching.payer import PayerIndex, display_name
from app.domain.matching.scoring import (
    Book,
    LineFacts,
    Outcome,
    candidates,
    evaluate,
    suggestion_for,
)
from app.domain.matching.types import PaymentClaim, RowResult, StatementLine
from app.domain.models import Customer, Invoice
from app.domain.money import ZERO, format_money

MAX_CANDIDATES_NAMED = 5


def _facts(
    line: StatementLine, book: Book, index: PayerIndex, all_invoices: Sequence[Invoice]
) -> LineFacts:
    digits = {re.sub(r"\D", "", inv.invoice_number): inv.invoice_number for inv in all_invoices}
    narration = parse_narration(
        line.narration, digits, sorted({inv.po_number for inv in all_invoices if inv.po_number})
    )
    payers = index.match(narration.tokens)
    reference = line.reference.strip().casefold()
    reference_claims: dict[str, PaymentClaim] = {}
    for claim in book.claims:
        if reference and claim.reference and claim.reference.strip().casefold() == reference:
            reference_claims.setdefault(claim.customer_id, claim)
    named = {
        inv.customer_id
        for inv in book.invoices
        if inv.invoice_number in narration.invoice_refs or inv.po_number in narration.po_refs
    }
    recognised = {cid for cid, payer in payers.items() if payer.recognised}
    depends_on = tuple(sorted(named | recognised | set(reference_claims)))
    return LineFacts(line, narration, payers, reference_claims, depends_on)


def _sentence(parts: Sequence[str]) -> str:
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]


def _matched_reason(outcome: Outcome) -> str:
    text = _sentence(outcome.hypothesis.evidence)
    if outcome.alternatives:
        text += f"; could also be {' or '.join(outcome.alternatives)}"
    return text


def _unmatched_reason(
    facts: LineFacts, book: Book, remaining: dict[str, Decimal], everything: dict[str, Invoice]
) -> str:
    line, narration = facts.line, facts.narration
    money = format_money(line.amount, line.currency)
    pool = [inv for inv in candidates(line, book) if remaining[inv.invoice_number] > 0]
    notes: list[str] = []
    for number in narration.invoice_refs:
        inv = next((i for i in pool if i.invoice_number == number), None)
        if inv is None:
            named = everything.get(number)
            if any(i.invoice_number == number for i in candidates(line, book)):
                why = "is already matched to another line of this statement"
            elif named is not None and named.status == "draft":
                why = "is a draft and is not owed"
            elif named is not None and named.status == "paid":
                why = "is already paid"
            else:
                why = "is not an open invoice for this date and currency"
            notes.append(f"{number} is named but {why}")
        elif line.amount > remaining[number]:
            balance = format_money(remaining[number], line.currency)
            notes.append(f"{number} is named but {money} is more than its balance of {balance}")

    recognised = sorted(
        (cid for cid, payer in facts.payers.items() if payer.recognised),
        key=lambda cid: (-facts.payers[cid].score, cid),
    )
    if recognised and facts.payers[recognised[0]].substituted:
        name = display_name(book.customers[recognised[0]])
        written = " ".join(narration.tokens).upper()
        head = f"Payer {written} is not the same name as {name}, so no invoice is suggested"
    elif recognised:
        customer = book.customers[recognised[0]]
        name = display_name(customer)
        theirs = [inv for inv in book.invoices if inv.customer_id == customer.customer_id]
        same_currency = [inv for inv in theirs if inv.currency == line.currency]
        dated = [inv for inv in same_currency if inv.invoice_date <= line.txn_date]
        available = [inv for inv in dated if remaining[inv.invoice_number] > 0]
        if not theirs:
            why = f"{name} has no open invoices"
        elif not same_currency:
            why = (
                f"currency mismatch: {name} is billed in {theirs[0].currency}, "
                f"this credit is in {line.currency}"
            )
        elif not dated:
            why = f"no open invoice is dated on or before {format_long_date(line.txn_date)}"
        elif not available:
            why = "its open invoices are already matched to other lines of this statement"
        elif line.amount > max(remaining[inv.invoice_number] for inv in available):
            why = f"{money} is more than its open invoices explain"
        else:
            why = "the evidence is too weak to suggest an invoice"
        return "; ".join([f"Payer matches {name}, but {why}", *notes])

    else:
        head = "Payer not recognised" if narration.tokens else "No payer name in the narration"
    exact = sorted(
        (inv for inv in pool if remaining[inv.invoice_number] == line.amount),
        key=lambda inv: inv.invoice_number,
    )
    if exact:
        names = ", ".join(
            f"{inv.invoice_number} ({display_name(book.customers[inv.customer_id])})"
            for inv in exact[:MAX_CANDIDATES_NAMED]
            if inv.customer_id in book.customers
        )
        more = len(exact) - MAX_CANDIDATES_NAMED
        names += f" and {more} more" if more > 0 else ""
        label = "candidate" if len(exact) == 1 else "candidates"
        notes.append(f"possible {label} by exact amount {money}: {names}")
    return "; ".join([head, *notes])


def match_statement(
    lines: Sequence[StatementLine],
    invoices: Sequence[Invoice],
    customers: Sequence[Customer],
    claims: Sequence[PaymentClaim] = (),
) -> list[RowResult]:
    """One result per line, in input order. Pure: the same inputs always give the same output,
    and the result for a line does not depend on where it sits in `lines`."""
    book = Book(
        invoices=tuple(
            sorted((i for i in invoices if i.is_open), key=lambda i: (i.due_date, i.invoice_number))
        ),
        customers={c.customer_id: c for c in customers},
        claims=tuple(sorted(claims, key=lambda c: (c.received_at, c.conversation_id))),
    )
    everything = {inv.invoice_number: inv for inv in invoices}
    index = PayerIndex(customers)
    remaining = {inv.invoice_number: inv.balance_due for inv in book.invoices}
    version = dict.fromkeys(book.customers, 0)

    results: dict[int, RowResult] = {}
    facts: dict[int, LineFacts] = {}
    for i, line in enumerate(lines):
        if line.direction == "debit":
            results[i] = RowResult(line.line_no, "debit", None, "Money out: not a receipt")
        elif label := non_customer_reason(line.narration):
            reason = f"{label}, not a customer payment"
            results[i] = RowResult(line.line_no, "non_customer", None, reason)
        else:
            facts[i] = _facts(line, book, index, invoices)

    # Best score first; ties by the line's own content so input order never matters.
    Entry = tuple[int, tuple[object, ...], int, tuple[int, ...], Outcome | None]
    heap: list[Entry] = []

    def seen(i: int) -> tuple[int, ...]:
        return tuple(version[cid] for cid in facts[i].depends_on)

    def push(i: int) -> None:
        line = facts[i].line
        outcome = evaluate(facts[i], book, remaining)
        order = (line.txn_date, line.narration, line.reference, line.amount, line.currency)
        heapq.heappush(heap, (-(outcome.score if outcome else 0), order, i, seen(i), outcome))

    for i in facts:
        push(i)
    unmatched: set[int] = set()
    while heap:
        _, _, i, snapshot, outcome = heapq.heappop(heap)
        if snapshot != seen(i):  # an invoice it could use has changed since it was scored
            push(i)
            continue
        if outcome is None:
            unmatched.add(i)
            continue
        best = outcome.hypothesis
        results[i] = RowResult(
            facts[i].line.line_no,
            best.kind,
            suggestion_for(outcome, book),
            _matched_reason(outcome),
            best.claim,
        )
        for a in best.allocations:
            closed = a.shortfall if a.shortfall_action == "close_tds" else ZERO
            remaining[a.invoice_number] -= a.amount + closed
        version[best.customer_id] += 1
        for j in sorted(unmatched):
            if best.customer_id in facts[j].depends_on:
                unmatched.discard(j)
                push(j)

    def content(i: int) -> tuple[object, ...]:
        line = facts[i].line
        return (line.txn_date, line.reference.strip().casefold(), line.amount, line.currency)

    matched_by_content = {
        content(i): facts[i].line.line_no
        for i in sorted(facts, reverse=True)
        if i not in unmatched and facts[i].line.reference.strip()
    }
    for i in unmatched:
        twin = matched_by_content.get(content(i))
        reason = (
            f"Duplicate of line {twin} (same date, reference and amount)"
            if twin is not None
            else _unmatched_reason(facts[i], book, remaining, everything)
        )
        results[i] = RowResult(facts[i].line.line_no, "none", None, reason)
    return [results[i] for i in range(len(lines))]
