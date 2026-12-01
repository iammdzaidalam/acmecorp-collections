"""The matcher's hard rules, one test each. Seed invoices; lines built by hand."""

import random
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from app.domain.matching import PaymentClaim, RowResult, StatementLine, match_statement
from app.domain.matching.statement_csv import parse_statement_csv
from app.domain.models import Customer, Invoice

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "bank_statement_sample.csv"


def mk(
    narration: str,
    amount: str,
    on: str = "2026-10-25",
    currency: str = "INR",
    reference: str = "",
    line_no: int = 1,
) -> StatementLine:
    return StatementLine(
        line_no, date.fromisoformat(on), narration, reference, Decimal(amount), "credit", currency
    )


def claim(
    customer_id: str, invoices: tuple[str, ...] = (), reference: str | None = None
) -> PaymentClaim:
    return PaymentClaim(
        customer_id, invoices, reference, "conv-1", "We paid.", datetime(2026, 10, 26, tzinfo=UTC)
    )


def numbers(row: RowResult) -> list[str]:
    assert row.suggestion is not None, row.reason
    return [a.invoice_number for a in row.suggestion.allocations]


def score(row: RowResult) -> int:
    assert row.suggestion is not None, row.reason
    return row.suggestion.score


# --- hard filters -----------------------------------------------------------------------------


def test_payment_dated_before_the_invoice_is_not_matched(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement(
        [mk("SWIFT CR THORNFIELD MEDIA LTD", "22800", "2026-10-05", "GBP")], invoices, customers
    )
    assert row.suggestion is None and "Thornfield Media" in row.reason


def test_recognised_payer_in_the_wrong_currency(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    rows = match_statement(
        [
            mk("NEFT CR-KESTREL FOODS", "59000", currency="USD", line_no=1),
            mk("NEFT CR-HARBOUR ANALYTICS INC INV1021", "12500", currency="INR", line_no=2),
        ],
        invoices,
        customers,
    )
    for row, name in zip(rows, ("Kestrel Foods", "Harbour Analytics"), strict=True):
        assert row.suggestion is None and row.kind == "none"
        assert "currency mismatch" in row.reason.lower() and name in row.reason


def test_paid_and_draft_invoices_are_never_candidates(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    rows = match_statement(
        [
            mk("NEFT CR-KESTREL FOODS-INV-1006", "147500", line_no=1),  # draft
            mk("NEFT CR-BRIGHTLINE LOGISTICS INV-1001", "118000", line_no=2),  # paid
        ],
        invoices,
        customers,
    )
    assert rows[0].suggestion is None and "INV-1006" in rows[0].reason
    if rows[1].suggestion:  # may only be offered as a weak part payment of an open invoice
        assert numbers(rows[1]) == ["INV-1002"] and score(rows[1]) <= 59


# --- one signal is never enough ---------------------------------------------------------------


def test_amount_alone_never_suggests(invoices: list[Invoice], customers: list[Customer]) -> None:
    rows = match_statement(
        [
            mk("NEFT CR-ACME SUPPLIES", "59000", line_no=1),
            mk("SEPA CR NORDIC RETAIL SERVICES", "9200", currency="EUR", line_no=2),
            mk("NEFT CR", "7350.50", currency="GBP", line_no=3),
        ],
        invoices,
        customers,
    )
    assert all(r.suggestion is None and r.kind == "none" for r in rows)
    assert "INV-1004" in rows[0].reason


def test_recognised_payer_with_no_exact_relation_is_a_capped_partial(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([mk("NEFT CR-REDWOOD CLINICS", "20000")], invoices, customers)
    assert row.kind == "partial" and numbers(row) == ["INV-1016"]  # oldest due date
    assert score(row) <= 75
    assert row.suggestion is not None
    assert row.suggestion.allocations[0].shortfall_action == "leave_open"


def test_recognised_payer_paying_more_than_anything_explains(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([mk("NEFT CR-KESTREL FOODS", "147500")], invoices, customers)
    assert row.suggestion is None and "Kestrel Foods" in row.reason


# --- invoice and PO references ----------------------------------------------------------------


def test_invoice_ref_is_strong_evidence_with_weak_payer_text(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    rows = match_statement(
        [
            mk("NEFT CR-INV-1002", "236000", line_no=1),
            mk("NEFT CR-BL LOG INVOICE NO 1003", "94400", "2026-11-10", line_no=2),
        ],
        invoices,
        customers,
    )
    assert numbers(rows[0]) == ["INV-1002"] and score(rows[0]) >= 60
    assert numbers(rows[1]) == ["INV-1003"] and score(rows[1]) >= 60


def test_ref_of_another_customer_is_a_conflict(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([mk("NEFT CR-KESTREL FOODS-INV-1002", "236000")], invoices, customers)
    assert row.suggestion is None or score(row) <= 59


def test_po_number_identifies_the_invoice(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([mk("RTGS/QUILLON TECH/QT-0107", "162000")], invoices, customers)
    assert row.kind == "tds" and numbers(row) == ["INV-1008"]
    assert "QT-0107" in row.reason


def test_digits_inside_dates_are_not_invoice_numbers(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement(
        [mk("NEFT CR-BRIGHTLINE LOGISTICS 10-10-1004", "236000")], invoices, customers
    )
    assert numbers(row) == ["INV-1002"]


# --- TDS and short payments -------------------------------------------------------------------


def test_tds_reason_says_which_base(invoices: list[Invoice], customers: list[Customer]) -> None:
    rows = match_statement(
        [
            mk("IMPS/REDWOOD CLINICS/INV-1017", "81000", line_no=1),  # 88500 - 10% of 75000
            mk("NEFT CR-SAFFRON PEAK HOSP INV 1012", "64300", line_no=2),  # 70800 - 10% of 65000
        ],
        invoices,
        customers,
    )
    assert rows[0].kind == "tds" and "10% of subtotal less discount" in rows[0].reason
    assert rows[1].kind == "tds" and "10% of subtotal" in rows[1].reason
    assert "less discount" not in rows[1].reason
    assert rows[0].suggestion is not None
    assert rows[0].suggestion.allocations[0].shortfall == Decimal("7500")


def test_tds_only_for_customers_in_india(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement(
        [mk("SWIFT CR HARBOUR ANALYTICS INC INV1021", "11250", currency="USD")],
        invoices,
        customers,
    )
    assert row.kind == "partial" and numbers(row) == ["INV-1021"]
    assert row.suggestion is not None
    assert row.suggestion.allocations[0].shortfall_action == "leave_open"
    assert "bank charges" in row.reason.lower()


# --- across rows ------------------------------------------------------------------------------


def test_two_identical_payments_take_two_invoices_oldest_first(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    rows = match_statement(
        [
            mk("NEFT CR-KESTREL FOODS", "59000", "2026-10-25", reference="A", line_no=1),
            mk("NEFT CR-KESTREL FOODS", "59000", "2026-10-28", reference="B", line_no=2),
        ],
        invoices,
        customers,
    )
    assert numbers(rows[0]) == ["INV-1004"] and numbers(rows[1]) == ["INV-1005"]


def test_single_ambiguous_payment_is_capped_and_names_the_alternative(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([mk("NEFT CR-KESTREL FOODS", "59000")], invoices, customers)
    assert numbers(row) == ["INV-1004"] and score(row) <= 55
    assert "INV-1005" in row.reason


def test_instalments_never_exceed_the_balance(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    rows = match_statement(
        [
            mk("UPI/ORBIS PKG/PART PAYMENT", "300000", "2026-09-10", reference="A", line_no=1),
            mk("UPI/ORBIS PKG/PART PAYMENT", "300000", "2026-09-20", reference="B", line_no=2),
        ],
        invoices,
        customers,
    )
    assert numbers(rows[0]) == ["INV-1013"]
    assert rows[1].suggestion is None

    rows = match_statement(
        [
            mk("UPI/ORBIS PKG/PART PAYMENT", "200000", "2026-09-10", reference="A", line_no=1),
            mk("UPI/ORBIS PKG/BALANCE", "272000", "2026-09-20", reference="B", line_no=2),
        ],
        invoices,
        customers,
    )
    assert numbers(rows[0]) == numbers(rows[1]) == ["INV-1013"]
    assert (rows[0].kind, rows[1].kind) == ("partial", "full")
    total = sum(a.amount for r in rows if r.suggestion for a in r.suggestion.allocations)
    assert total == Decimal("472000")


# --- "we paid" emails -------------------------------------------------------------------------


def test_claim_naming_an_invoice_breaks_the_tie(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    c = claim("C002", ("INV-1005",))
    (row,) = match_statement([mk("NEFT CR-KESTREL FOODS", "59000")], invoices, customers, [c])
    assert numbers(row) == ["INV-1005"] and score(row) >= 85
    assert row.claim == c and "email" in row.reason.lower()


def test_claim_from_another_customer_adds_nothing(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    line = mk("NEFT CR-KESTREL FOODS", "59000")
    (plain,) = match_statement([line], invoices, customers)
    (row,) = match_statement([line], invoices, customers, [claim("C006", ("INV-1005",))])
    assert row == plain and row.claim is None


def test_claim_quoting_the_bank_reference(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    line = mk("IMPS/R K SHARMA/CLINIC DUES", "88500", reference="629315881020")
    # naming an invoice is not enough for an unrecognised payer
    (row,) = match_statement([line], invoices, customers, [claim("C006", ("INV-1017",))])
    assert row.suggestion is None and row.claim is None
    # quoting the exact bank reference is, but never as a strong match
    c = claim("C006", ("INV-1017",), "629315881020 ")
    (row,) = match_statement([line], invoices, customers, [c])
    assert numbers(row) == ["INV-1017"] and 60 <= score(row) <= 84
    assert row.claim == c and "email" in row.reason.lower()
    # an empty reference never matches an empty reference
    blank = mk("IMPS/R K SHARMA/CLINIC DUES", "88500", reference="")
    (row,) = match_statement([blank], invoices, customers, [claim("C006", (), "")])
    assert row.suggestion is None


# --- determinism ------------------------------------------------------------------------------


def test_results_do_not_depend_on_row_order(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    lines = parse_statement_csv(SAMPLE.read_bytes())
    extra = [
        mk("NEFT CR-KESTREL FOODS", "59000", "2026-10-25", reference="K1"),
        mk("NEFT CR-KESTREL FOODS", "59000", "2026-10-28", reference="K2"),
        mk("UPI/ORBIS PKG/PART PAYMENT", "150000", "2026-10-01", reference="O1"),
        mk("UPI/ORBIS PKG/PART PAYMENT", "150000", "2026-10-03", reference="O2"),
        mk("SEPA CR NORDLYS RETAIL", "9200", "2026-10-28", "EUR", reference="N1"),
        mk("NEFT CR-REDWOOD CLINICS", "20000", "2026-10-26", reference="R1"),
    ]
    lines += [
        StatementLine(15 + i, e.txn_date, e.narration, e.reference, e.amount, "credit", e.currency)
        for i, e in enumerate(extra)
    ]
    baseline = {r.line_no: r for r in match_statement(lines, invoices, customers)}
    assert baseline == {r.line_no: r for r in match_statement(lines, invoices, customers)}
    rng = random.Random(7)
    for _ in range(10):
        shuffled = lines[:]
        rng.shuffle(shuffled)
        results = match_statement(shuffled, invoices, customers)
        assert [r.line_no for r in results] == [line.line_no for line in shuffled]
        assert {r.line_no: r for r in results} == baseline
    used: dict[str, Decimal] = {}
    for r in baseline.values():
        for a in r.suggestion.allocations if r.suggestion else ():
            closing = a.shortfall if a.shortfall_action == "close_tds" else Decimal(0)
            used[a.invoice_number] = used.get(a.invoice_number, Decimal(0)) + a.amount + closing
    balances = {i.invoice_number: i.balance_due for i in invoices}
    assert all(amount <= balances[number] for number, amount in used.items())


def test_reasons_are_single_line_and_use_format_money(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    rows = match_statement(
        [
            mk("NEFT CR-BRIGHTLINE LOGISTICS PVT LTD-INV-1002", "236000", line_no=1),
            mk("NEFT CR-CHARGES REVERSAL", "118", line_no=2),
        ],
        invoices,
        customers,
    )
    assert "₹2,36,000.00" in rows[0].reason and "\n" not in rows[0].reason
    assert rows[1].kind == "non_customer" and rows[1].suggestion is None
