from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field

from app.domain.matching.types import Band, Direction, ShortfallAction
from app.schemas.common import InvoiceNumber, RequestModel, ResponseModel

RowState = Literal["pending", "approved", "rejected", "ignored"]
RowKindOut = Literal[
    "full", "tds", "partial", "multi", "none", "non_customer", "debit", "duplicate"
]


class AllocationIn(RequestModel):
    invoice_number: InvoiceNumber
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    shortfall_action: ShortfallAction | None = None


class ApproveRequest(RequestModel):
    allocations: list[AllocationIn] = Field(min_length=1, max_length=10)


class AllocationOut(ResponseModel):
    invoice_number: str
    amount: Decimal
    balance_due: Decimal
    shortfall: Decimal
    shortfall_action: ShortfallAction | None


class SuggestionOut(ResponseModel):
    customer_id: str
    customer_name: str
    score: int
    band: Band
    allocations: list[AllocationOut]


class LinkedClaimOut(ResponseModel):
    conversation_id: str
    excerpt: str
    received_at: datetime


class AppliedOut(ResponseModel):
    invoice_number: str
    amount: Decimal
    tds_amount: Decimal


class RowOut(ResponseModel):
    id: str
    line_no: int
    txn_date: date
    narration: str
    reference: str
    amount: Decimal
    direction: Direction
    currency: str
    state: RowState
    kind: RowKindOut
    suggestion: SuggestionOut | None
    reason: str
    linked_claim: LinkedClaimOut | None
    applied: list[AppliedOut]


class StatementOut(ResponseModel):
    id: str
    filename: str
    uploaded_at: datetime
    rows: list[RowOut]


class StatementSummaryOut(ResponseModel):
    id: str
    filename: str
    uploaded_at: datetime
    row_count: int
    pending_count: int


class CandidateOut(ResponseModel):
    invoice_number: str
    customer_id: str
    customer_name: str
    invoice_date: date
    due_date: date
    balance_due: Decimal
    tds_amount: Decimal | None
