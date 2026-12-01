"""Parser for the bank statement CSV.

The file is rejected only when it cannot be read as a statement: wrong columns, a date or an
amount that does not parse. A row that parses but cannot be a receipt (no amount, a currency
AcmeCorp does not bill in) is kept, so the reviewer sees it with a reason."""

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
_CURRENCY = re.compile(r"[A-Z]{3}")


class StatementFormatError(ValueError):
    """The uploaded file is not a statement in the expected format."""


def _amount(text: str, column: str, row: int) -> Decimal | None:
    if not text:
        return None
    if not _AMOUNT.fullmatch(text):
        raise StatementFormatError(f"Row {row}: {column} '{text}' is not an amount")
    return Decimal(text.replace(",", "")) or None  # 0.00 means the column is not used


def parse_statement_csv(content: bytes) -> list[StatementLine]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise StatementFormatError("The file is not UTF-8 text") from exc
    rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text, newline=""))]
    rows = [row for row in rows if any(row)]
    header = [cell.lower() for cell in rows[0]] if rows else []
    if any(header.count(name) != 1 for name in HEADER):
        raise StatementFormatError(f"The header row must have the columns: {','.join(HEADER)}")
    at = [header.index(name) for name in HEADER]  # other columns, such as a balance, are ignored
    if len(rows) == 1:
        raise StatementFormatError("The statement has no rows")
    if len(rows) - 1 > MAX_ROWS:
        raise StatementFormatError(f"The statement has more than {MAX_ROWS} rows")

    lines: list[StatementLine] = []
    for n, row in enumerate(rows[1:], start=1):
        if len(row) != len(header):
            raise StatementFormatError(f"Row {n}: expected {len(header)} columns, got {len(row)}")
        txn_date, narration, reference, credit_text, debit_text, currency = (row[i] for i in at)
        currency = currency.upper()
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
        if not _CURRENCY.fullmatch(currency):
            raise StatementFormatError(f"Row {n}: currency '{currency}' is not a currency code")
        credit = _amount(credit_text, "credit", n)
        debit = _amount(debit_text, "debit", n)
        if credit is not None and debit is not None:
            raise StatementFormatError(f"Row {n}: credit and debit are both set")
        if debit is not None:
            lines.append(StatementLine(n, when, narration, reference, debit, "debit", currency))
        else:  # a line with no amount (an opening balance) is kept with amount zero
            amount = credit or Decimal(0)
            lines.append(StatementLine(n, when, narration, reference, amount, "credit", currency))
    return lines
