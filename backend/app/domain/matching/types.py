"""Inputs and outputs of the reconciliation matcher. The matcher itself is pure."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

Direction = Literal["credit", "debit"]
RowKind = Literal["full", "tds", "partial", "multi", "none", "non_customer", "debit"]
Band = Literal["strong", "likely", "weak"]
ShortfallAction = Literal["close_tds", "leave_open"]


@dataclass(frozen=True, slots=True)
class StatementLine:
    line_no: int
    txn_date: date
    narration: str
    reference: str
    amount: Decimal
    direction: Direction
    currency: str


@dataclass(frozen=True, slots=True)
class PaymentClaim:
    """A customer's 'we paid' email, used as extra evidence for a statement line."""

    customer_id: str
    invoice_numbers: tuple[str, ...]
    reference: str | None
    conversation_id: str
    excerpt: str
    received_at: datetime


@dataclass(frozen=True, slots=True)
class Allocation:
    invoice_number: str
    amount: Decimal
    balance_due: Decimal
    shortfall: Decimal
    shortfall_action: ShortfallAction | None  # suggested default; None when there is no shortfall


@dataclass(frozen=True, slots=True)
class Suggestion:
    customer_id: str
    customer_name: str
    score: int  # 0-99, ordinal
    band: Band
    allocations: tuple[Allocation, ...]


@dataclass(frozen=True, slots=True)
class RowResult:
    line_no: int
    kind: RowKind
    suggestion: Suggestion | None
    reason: str
    claim: PaymentClaim | None = None
