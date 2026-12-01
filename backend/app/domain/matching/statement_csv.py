"""Strict parser for the bank statement CSV. Anything unexpected is an error, never a guess."""

import csv
import io
import re
from datetime import date
from decimal import Decimal

from app.domain.matching.types import StatementLine

HEADER = ["txn_date", "narration", "reference", "credit", "debit", "currency"]
CURRENCIES = frozenset({"INR", "USD", "EUR", "GBP"})
MAX_ROWS = 2000
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_AMOUNT = re.compile(r"\d[\d,]*(\.\d{1,2})?")


class StatementFormatError(ValueError):
    """The uploaded file is not a statement in the expected format."""


def _amount(text: str, column: str, row: int) -> Decimal | None:
    if not text:
        return None
    if not _AMOUNT.fullmatch(text):
        raise StatementFormatError(f"Row {row}: {column} '{text}' is not an amount")
    value = Decimal(text.replace(",", ""))
    if value <= 0:
        raise StatementFormatError(f"Row {row}: {column} must be greater than zero")
    return value


def parse_statement_csv(content: bytes) -> list[StatementLine]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise StatementFormatError("The file is not UTF-8 text") from exc
    rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text, newline=""))]
    rows = [row for row in rows if any(row)]
    if not rows or rows[0] != HEADER:
        raise StatementFormatError(f"The header row must be exactly: {','.join(HEADER)}")
    if len(rows) == 1:
        raise StatementFormatError("The statement has no rows")
    if len(rows) - 1 > MAX_ROWS:
        raise StatementFormatError(f"The statement has more than {MAX_ROWS} rows")

    lines: list[StatementLine] = []
    for n, row in enumerate(rows[1:], start=1):
        if len(row) != len(HEADER):
            raise StatementFormatError(f"Row {n}: expected {len(HEADER)} columns, got {len(row)}")
        txn_date, narration, reference, credit_text, debit_text, currency = row
        try:
            if not _DATE.fullmatch(txn_date):
                raise ValueError
            when = date.fromisoformat(txn_date)
        except ValueError:
            raise StatementFormatError(
                f"Row {n}: txn_date '{txn_date}' is not a YYYY-MM-DD date"
            ) from None
        if not narration:
            raise StatementFormatError(f"Row {n}: narration is empty")
        if currency not in CURRENCIES:
            raise StatementFormatError(
                f"Row {n}: currency '{currency}' is not one of {', '.join(sorted(CURRENCIES))}"
            )
        credit = _amount(credit_text, "credit", n)
        debit = _amount(debit_text, "debit", n)
        if (credit is None) == (debit is None):
            raise StatementFormatError(f"Row {n}: exactly one of credit and debit must be set")
        if credit is not None:
            lines.append(StatementLine(n, when, narration, reference, credit, "credit", currency))
        elif debit is not None:
            lines.append(StatementLine(n, when, narration, reference, debit, "debit", currency))
    return lines
