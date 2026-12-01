from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.matching.statement_csv import StatementFormatError, parse_statement_csv

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "bank_statement_sample.csv"
HEADER = "txn_date,narration,reference,credit,debit,currency\n"


def test_sample_parses() -> None:
    lines = parse_statement_csv(SAMPLE.read_bytes())
    assert [line.line_no for line in lines] == list(range(1, 15))
    assert lines[0].txn_date == date(2026, 9, 5)
    assert lines[0].narration == "IMPS/KESTREL FOODS/INV 1004"
    assert (lines[0].amount, lines[0].direction, lines[0].currency) == (
        Decimal("59000"),
        "credit",
        "INR",
    )
    assert (lines[7].amount, lines[7].direction) == (Decimal("185000"), "debit")
    assert lines[8].amount == Decimal("7350.50")
    assert lines[13].reference == ""


def test_tolerates_bom_whitespace_and_thousands_commas() -> None:
    content = (
        "﻿ txn_date , narration,reference,credit,debit,currency\r\n"
        ' 2026-09-30 , NEFT CR-X , N1 ,"2,36,000.00",, INR \r\n\r\n'
    ).encode()
    (line,) = parse_statement_csv(content)
    assert line.amount == Decimal("236000.00") and line.narration == "NEFT CR-X"
    assert line.reference == "N1" and line.currency == "INR"


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ("30/09/2026,X,R,10,,INR\n", "Row 1"),
        ("2026-09-30,X,R,10,,INR\n2026-13-01,X,R,10,,INR\n", "Row 2"),
        ("2026-09-30,X,R,,,INR\n", "exactly one"),
        ("2026-09-30,X,R,10,10,INR\n", "exactly one"),
        ("2026-09-30,X,R,-10,,INR\n", "Row 1"),
        ("2026-09-30,X,R,0,,INR\n", "Row 1"),
        ("2026-09-30,X,R,ten,,INR\n", "Row 1"),
        ("2026-09-30,X,R,10,,JPY\n", "currency"),
        ("2026-09-30,X,R,10,,INR,extra\n", "Row 1"),
        ("2026-09-30,,R,10,,INR\n", "narration"),
        ("", "no rows"),
    ],
)
def test_rejects_bad_rows_with_a_row_number(body: str, fragment: str) -> None:
    with pytest.raises(StatementFormatError, match=fragment):
        parse_statement_csv((HEADER + body).encode())


def test_rejects_wrong_header_non_utf8_and_too_many_rows() -> None:
    with pytest.raises(StatementFormatError, match="header"):
        parse_statement_csv(b"date,narration,reference,credit,debit,currency\n")
    with pytest.raises(StatementFormatError, match="UTF-8"):
        parse_statement_csv(HEADER.encode() + b"2026-09-30,caf\xe9,R,10,,INR\n")
    row = "2026-09-30,X,R,10,,INR\n"
    assert len(parse_statement_csv((HEADER + row * 2000).encode())) == 2000
    with pytest.raises(StatementFormatError, match="2000"):
        parse_statement_csv((HEADER + row * 2001).encode())
