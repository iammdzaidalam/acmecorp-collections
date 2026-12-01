"""Bank reconciliation matcher: pure, deterministic, no LLM. See docs/DESIGN.md section 7."""

from app.domain.matching.matcher import match_statement
from app.domain.matching.statement_csv import StatementFormatError, parse_statement_csv
from app.domain.matching.types import (
    Allocation,
    PaymentClaim,
    RowResult,
    StatementLine,
    Suggestion,
)

__all__ = [
    "Allocation",
    "PaymentClaim",
    "RowResult",
    "StatementFormatError",
    "StatementLine",
    "Suggestion",
    "match_statement",
    "parse_statement_csv",
]
