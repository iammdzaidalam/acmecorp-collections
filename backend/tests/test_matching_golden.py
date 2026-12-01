"""The 14 sample rows against the seed invoices: the answers in docs/UNDERSTANDING.md section 2."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.domain.matching import RowResult, match_statement
from app.domain.matching.statement_csv import parse_statement_csv
from app.domain.models import Customer, Invoice

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "bank_statement_sample.csv"


@pytest.fixture(scope="module")
def rows(invoices: list[Invoice], customers: list[Customer]) -> dict[int, RowResult]:
    results = match_statement(parse_statement_csv(SAMPLE.read_bytes()), invoices, customers)
    print()
    for r in results:
        score = r.suggestion.score if r.suggestion else "-"
        print(f"{r.line_no:>2} {r.kind:<12} {score!s:>3}  {r.reason}")
    return {r.line_no: r for r in results}


def _numbers(row: RowResult) -> list[str]:
    assert row.suggestion is not None
    return [a.invoice_number for a in row.suggestion.allocations]


@pytest.mark.parametrize(
    ("line_no", "invoice"), [(1, "INV-1004"), (4, "INV-1024"), (5, "INV-1021")]
)
def test_referenced_rows_are_strong_full_matches(
    rows: dict[int, RowResult], line_no: int, invoice: str
) -> None:
    row = rows[line_no]
    assert (row.kind, _numbers(row)) == ("full", [invoice])
    assert row.suggestion is not None and row.suggestion.band == "strong"


def test_row_2_orbis_part_payment(rows: dict[int, RowResult]) -> None:
    row = rows[2]
    assert (row.kind, _numbers(row)) == ("partial", ["INV-1013"])
    assert row.suggestion is not None and row.suggestion.score <= 75
    allocation = row.suggestion.allocations[0]
    assert allocation.amount == Decimal("200000")
    assert allocation.shortfall == Decimal("272000")
    assert allocation.shortfall_action == "leave_open"


def test_row_3_quillon_tds(rows: dict[int, RowResult]) -> None:
    row = rows[3]
    assert (row.kind, _numbers(row)) == ("tds", ["INV-1007"])
    assert row.suggestion is not None and row.suggestion.score >= 60
    allocation = row.suggestion.allocations[0]
    assert allocation.shortfall == Decimal("30000")
    assert allocation.shortfall_action == "close_tds"


def test_row_6_brightline_matches_the_brief(rows: dict[int, RowResult]) -> None:
    row = rows[6]
    assert (row.kind, _numbers(row)) == ("full", ["INV-1002"])
    assert row.suggestion is not None and 95 <= row.suggestion.score <= 99
    assert "INV-1002" in row.reason and "exact amount" in row.reason.lower()
    assert "Brightline Logistics" in row.reason


@pytest.mark.parametrize(("line_no", "invoice"), [(7, "INV-1016"), (9, "INV-1026")])
def test_unreferenced_exact_rows(rows: dict[int, RowResult], line_no: int, invoice: str) -> None:
    row = rows[line_no]
    assert (row.kind, _numbers(row)) == ("full", [invoice])
    assert row.suggestion is not None and row.suggestion.score >= 85


@pytest.mark.parametrize("line_no", [8, 11])
def test_debits_are_ignored(rows: dict[int, RowResult], line_no: int) -> None:
    assert rows[line_no].kind == "debit" and rows[line_no].suggestion is None


def test_row_10_saffron_pays_three_invoices(
    rows: dict[int, RowResult], invoices: list[Invoice]
) -> None:
    row = rows[10]
    assert row.kind == "multi"
    assert sorted(_numbers(row)) == ["INV-1010", "INV-1011", "INV-1012"]
    assert row.suggestion is not None and row.suggestion.score <= 88
    balances = {i.invoice_number: i.balance_due for i in invoices}
    for allocation in row.suggestion.allocations:
        assert allocation.amount == balances[allocation.invoice_number]
        assert allocation.shortfall == 0 and allocation.shortfall_action is None


def test_row_12_unknown_payer_names_the_exact_amount_candidate(
    rows: dict[int, RowResult],
) -> None:
    row = rows[12]
    assert row.kind == "none" and row.suggestion is None
    assert "payer not recognised" in row.reason.lower() and "INV-1017" in row.reason


def test_row_13_maple_retail_is_not_nordlys(rows: dict[int, RowResult]) -> None:
    row = rows[13]
    assert row.kind == "none" and row.suggestion is None
    assert row.reason.startswith("Payer not recognised")


def test_row_14_bank_interest(rows: dict[int, RowResult]) -> None:
    row = rows[14]
    assert row.kind == "non_customer" and row.suggestion is None
    assert "bank interest" in row.reason.lower()


def test_every_row_is_answered_in_order_with_a_one_line_reason(
    rows: dict[int, RowResult],
) -> None:
    assert list(rows) == list(range(1, 15))
    for row in rows.values():
        assert row.reason and "\n" not in row.reason
        if row.suggestion:
            assert 50 <= row.suggestion.score <= 99
