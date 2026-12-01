"""Hypotheses for one statement line, the evidence points each earns, and the 0-99 score.

Fellegi-Sunter style: every piece of evidence adds or removes points, the total goes through a
logistic curve, and caps keep weaker kinds of match out of the top band. The weights are set by
hand, so scores rank suggestions; they are not probabilities.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

from app.domain.matching.narration import Narration
from app.domain.matching.payer import PayerMatch, display_name
from app.domain.matching.types import (
    Allocation,
    Band,
    PaymentClaim,
    RowKind,
    StatementLine,
    Suggestion,
)
from app.domain.models import Customer, Invoice
from app.domain.money import ZERO, format_money

P_INVOICE_REF = 8.0
P_PO_REF = 7.0
P_OTHER_REF = -3.0
P_EXACT = 5.0
P_EXACT_UNIQUE = 1.5
P_OVERPAID = 4.0  # a hair above the balance: almost as good as exact, never strong
OVERPAID_TOLERANCE = Decimal("0.001")  # of the balance: Rs 59 on Rs 59,000
P_TDS = 4.0
P_MULTI = 4.0
P_MULTI_PER_EXTRA = -0.5
P_PARTIAL = 1.0
P_PART_HINT = 1.0
P_CLAIM = 3.0
MIDPOINT, SLOPE = 6.0, 2.5

CAP_AMBIGUOUS = 55  # another hypothesis is within AMBIGUITY_MARGIN points
CAP_CONFLICT = 55  # the invoice named belongs to one customer, the payer looks like another
CAP_PARTIAL = 75
CAP_OTHER_NAME = 75  # the invoice is named, but a word of the payer contradicts the customer
CAP_OVERPAID = 75
CAP_NOT_STRONG = 84  # payer not recognised, or the narration has words the name does not
CAP_MULTI = 88
AMBIGUITY_MARGIN = 1.5
MIN_SCORE = 50
MAX_COMBINATION = 4
MAX_INVOICES_FOR_COMBINATIONS = 12


@dataclass(frozen=True, slots=True)
class Book:
    """Everything the lines are matched against. Invoices are open ones, oldest due first."""

    invoices: tuple[Invoice, ...]
    customers: Mapping[str, Customer]
    claims: tuple[PaymentClaim, ...]


@dataclass(frozen=True, slots=True)
class LineFacts:
    """What one line says, worked out once: it does not change as invoices get used up."""

    line: StatementLine
    narration: Narration
    payers: Mapping[str, PayerMatch]
    reference_claims: Mapping[str, PaymentClaim]  # customer_id -> email quoting this bank ref
    depends_on: tuple[str, ...]  # customers whose invoices this line could be matched to


@dataclass(frozen=True, slots=True)
class Hypothesis:
    customer_id: str
    kind: RowKind
    invoices: tuple[Invoice, ...]
    allocations: tuple[Allocation, ...]
    points: float
    cap: int
    evidence: tuple[str, ...]
    claim: PaymentClaim | None


@dataclass(frozen=True, slots=True)
class Outcome:
    hypothesis: Hypothesis
    score: int
    alternatives: tuple[str, ...]


def band_for(score: int) -> Band:
    return "strong" if score >= 85 else "likely" if score >= 60 else "weak"


def payer_points(score: float) -> float:
    if score >= 90:
        return 6.0
    if score >= 75:
        return 4.0
    if score >= 60:
        return 1.5
    return -2.0 if score >= 34 else -4.0


def to_score(points: float) -> int:
    return int(99 / (1 + math.exp(-(points - MIDPOINT) / SLOPE)))


def candidates(line: StatementLine, book: Book) -> list[Invoice]:
    """The hard filters: open, same currency, issued on or before the payment."""
    return [
        inv
        for inv in book.invoices
        if inv.currency == line.currency and inv.invoice_date <= line.txn_date
    ]


def _single(
    line: StatementLine, inv: Invoice, customer: Customer, balance: Decimal, facts: LineFacts
) -> tuple[RowKind, float, str, Allocation] | None:
    """How the amount relates to one invoice's balance, or None if it does not fit."""
    number, amount, cur = inv.invoice_number, line.amount, line.currency
    if amount == balance:
        text = f"exact amount {format_money(amount, cur)}"
        return "full", P_EXACT, text, Allocation(number, amount, balance, ZERO, None)
    shortfall = balance - amount
    if ZERO < -shortfall <= balance * OVERPAID_TOLERANCE:
        # Without this the line would fall through to a part payment of a larger invoice.
        text = (
            f"{format_money(-shortfall, cur)} more than the balance of "
            f"{format_money(balance, cur)}; the excess stays unallocated"
        )
        return "full", P_OVERPAID, text, Allocation(number, balance, balance, ZERO, None)
    if shortfall < 0:
        return None
    if customer.is_in_india and shortfall > 0:
        bases = (
            (inv.tds_on_subtotal(), "10% of subtotal"),
            (inv.tds_on_taxable_value(), "10% of subtotal less discount"),
        )
        for tds, base in bases:
            if shortfall == tds:
                text = f"amount is the balance less TDS of {format_money(tds, cur)} ({base})"
                return "tds", P_TDS, text, Allocation(number, amount, balance, tds, "close_tds")
    text = (
        f"part payment against a balance of {format_money(balance, cur)}, "
        f"{format_money(shortfall, cur)} left open"
    )
    if facts.narration.part_hint:
        text += " (narration says part payment)"
    elif not customer.is_in_india:
        text += " (possibly bank charges deducted)"
    points = P_PARTIAL + (P_PART_HINT if facts.narration.part_hint else 0.0)
    return "partial", points, text, Allocation(number, amount, balance, shortfall, "leave_open")


def _reference_points(invoices: tuple[Invoice, ...], narration: Narration) -> tuple[float, str]:
    numbers = {inv.invoice_number for inv in invoices}
    pos = {inv.po_number for inv in invoices if inv.po_number}
    named = [n for n in narration.invoice_refs if n in numbers]
    named_pos = [p for p in narration.po_refs if p in pos]
    others = [n for n in narration.invoice_refs if n not in numbers]
    others += [p for p in narration.po_refs if p not in pos]
    points, parts = 0.0, []
    if named:
        points += P_INVOICE_REF
        parts.append(f"invoice number{'s' * (len(named) > 1)} {', '.join(named)} found")
    if named_pos:
        points += P_PO_REF
        parts.append(f"PO number {', '.join(named_pos)} found")
    if others:
        points += P_OTHER_REF
        parts.append(
            f"narration names {', '.join(others)} instead"
            if not parts
            else f"narration also names {', '.join(others)}"
        )
    return points, ", ".join(parts)


def _hypothesis(
    facts: LineFacts,
    book: Book,
    customer: Customer,
    kind: RowKind,
    invoices: tuple[Invoice, ...],
    allocations: tuple[Allocation, ...],
    amount_points: float,
    amount_text: str,
) -> Hypothesis:
    payer = facts.payers[customer.customer_id]
    name = display_name(customer)
    ref_points, ref_text = _reference_points(invoices, facts.narration)
    referenced = ref_points > 0
    cap = {"partial": CAP_PARTIAL, "multi": CAP_MULTI}.get(kind, 99)
    if sum((a.amount for a in allocations), ZERO) < facts.line.amount:
        cap = min(cap, CAP_OVERPAID)

    numbers = {inv.invoice_number for inv in invoices}
    claim = facts.reference_claims.get(customer.customer_id)
    claim_text = "customer's email quotes this bank reference"
    if claim is None:
        claim = next(
            (
                c
                for c in book.claims
                if c.customer_id == customer.customer_id and numbers & set(c.invoice_numbers)
            ),
            None,
        )
        claim_text = "customer's email says this invoice was paid"
    quoted = customer.customer_id in facts.reference_claims

    if not facts.narration.tokens:
        name_points, payer_text = 0.0, "no payer name in the narration"
    elif payer.recognised:
        name_points = payer_points(payer.score)
        payer_text = f"payer matches {name}" if name_points >= 4 else f"payer partly matches {name}"
        if payer.extra_words and not referenced and not quoted:
            cap = min(cap, CAP_NOT_STRONG)
        if payer.substituted and not quoted:  # here only because the invoice or PO is named
            cap = min(cap, CAP_OTHER_NAME)
            payer_text = f"but the payer name differs from {name}"
    else:
        name_points = 0.0 if quoted else payer_points(payer.score)
        payer_text = f"payer not recognised as {name}"
    if not payer.recognised:
        looks_like = [
            display_name(book.customers[cid])
            for cid, other in facts.payers.items()
            if other.recognised
        ]
        if looks_like:
            cap = min(cap, CAP_CONFLICT)
            payer_text = f"but the payer looks like {looks_like[0]}, not {name}"
        else:
            cap = min(cap, CAP_NOT_STRONG)

    evidence = [ref_text, amount_text, payer_text, claim_text if claim else ""]
    return Hypothesis(
        customer_id=customer.customer_id,
        kind=kind,
        invoices=invoices,
        allocations=allocations,
        points=ref_points + amount_points + name_points + (P_CLAIM if claim else 0.0),
        cap=cap,
        evidence=tuple(e for e in evidence if e),
        claim=claim,
    )


def hypotheses(facts: LineFacts, book: Book, remaining: Mapping[str, Decimal]) -> list[Hypothesis]:
    """Every explanation of the line that is allowed to become a suggestion.

    A customer's invoices are considered only if the payer is recognised (and no word of the
    narration contradicts the name), the customer's email
    quotes this bank reference, or the narration names the invoice or its PO. Combinations of
    2-4 invoices are tried for the first two cases only.
    """
    line, narration = facts.line, facts.narration
    pool = candidates(line, book)
    found: list[Hypothesis] = []
    for customer_id in dict.fromkeys(inv.customer_id for inv in pool):
        customer = book.customers.get(customer_id)
        if customer is None:
            continue
        group = [
            inv
            for inv in pool
            if inv.customer_id == customer_id and remaining[inv.invoice_number] > 0
        ]
        payer = facts.payers[customer_id]
        # KESTREL LOGISTICS is not Kestrel Foods: sharing the first word is not enough when
        # another word contradicts the name. Only a named invoice or a quoted reference counts.
        known = (payer.recognised and not payer.substituted) or (
            customer_id in facts.reference_claims
        )
        for inv in group:
            named = (
                inv.invoice_number in narration.invoice_refs or inv.po_number in narration.po_refs
            )
            relation = (
                _single(line, inv, customer, remaining[inv.invoice_number], facts)
                if known or named
                else None
            )
            if relation is None:
                continue
            kind, points, text, allocation = relation
            unique = not any(o is not inv and o.balance_due == line.amount for o in pool)
            if kind == "full" and allocation.amount == line.amount and unique:
                points += P_EXACT_UNIQUE
            found.append(
                _hypothesis(facts, book, customer, kind, (inv,), (allocation,), points, text)
            )
        if not known or len(group) > MAX_INVOICES_FOR_COMBINATIONS:
            continue
        for size in range(2, min(MAX_COMBINATION, len(group)) + 1):
            for combo in combinations(group, size):
                balances = [remaining[inv.invoice_number] for inv in combo]
                if sum(balances, ZERO) != line.amount:
                    continue
                allocations = tuple(
                    Allocation(inv.invoice_number, bal, bal, ZERO, None)
                    for inv, bal in zip(combo, balances, strict=True)
                )
                listed = " + ".join(inv.invoice_number for inv in combo)
                text = f"amount equals the sum of {size} open invoices ({listed})"
                points = P_MULTI + P_MULTI_PER_EXTRA * (size - 2)
                found.append(
                    _hypothesis(facts, book, customer, "multi", combo, allocations, points, text)
                )
    return found


def evaluate(facts: LineFacts, book: Book, remaining: Mapping[str, Decimal]) -> Outcome | None:
    """The best hypothesis and its capped score, or None when nothing reaches MIN_SCORE."""
    ranked = sorted(
        hypotheses(facts, book, remaining),
        key=lambda h: (-h.points, h.invoices[0].due_date, [i.invoice_number for i in h.invoices]),
    )
    if not ranked:
        return None
    best = ranked[0]
    rivals = [h for h in ranked[1:] if best.points - h.points <= AMBIGUITY_MARGIN]
    cap = min(best.cap, CAP_AMBIGUOUS) if rivals else best.cap
    score = min(cap, to_score(best.points))
    if score < MIN_SCORE:
        return None
    alternatives = tuple(" + ".join(i.invoice_number for i in h.invoices) for h in rivals[:3])
    return Outcome(best, score, alternatives)


def suggestion_for(outcome: Outcome, book: Book) -> Suggestion:
    best = outcome.hypothesis
    return Suggestion(
        customer_id=best.customer_id,
        customer_name=book.customers[best.customer_id].name,
        score=outcome.score,
        band=band_for(outcome.score),
        allocations=best.allocations,
    )
