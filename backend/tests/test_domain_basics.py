from datetime import date
from decimal import Decimal

from app.domain.dates import format_long_date
from app.domain.models import Invoice
from app.domain.money import format_money, to_money


def test_inr_uses_lakh_grouping() -> None:
    assert format_money(Decimal("118000"), "INR") == "₹1,18,000.00"
    assert format_money(Decimal("59000"), "INR") == "₹59,000.00"
    assert format_money(Decimal("12345678.5"), "INR") == "₹1,23,45,678.50"
    assert format_money(Decimal("431.22"), "INR") == "₹431.22"


def test_other_currencies_use_thousands_grouping() -> None:
    assert format_money(Decimal("12500"), "USD") == "$12,500.00"
    assert format_money(Decimal("7350.5"), "GBP") == "£7,350.50"
    assert format_money(Decimal("9200"), "EUR") == "€9,200.00"


def test_to_money_avoids_float_error() -> None:
    assert to_money(7350.5) == Decimal("7350.50")
    assert to_money(0.1) + to_money(0.2) == Decimal("0.30")


def test_long_date() -> None:
    assert format_long_date(date(2026, 9, 19)) == "19 September 2026"
    assert format_long_date(date(2027, 3, 2)) == "2 March 2027"


def test_seventeen_invoices_overdue_on_1_dec_2026(invoices: list[Invoice]) -> None:
    today = date(2026, 12, 1)
    overdue = {i.invoice_number for i in invoices if i.is_overdue(today)}
    not_due = {"INV-1003", "INV-1014", "INV-1018", "INV-1027"}
    drafts_and_paid = {"INV-1006", "INV-1019", "INV-1001", "INV-1009", "INV-1015", "INV-1020"}
    assert len(overdue) == 17
    assert overdue.isdisjoint(not_due | drafts_and_paid)


def test_invoice_due_today_is_not_overdue(invoices: list[Invoice]) -> None:
    inv = next(i for i in invoices if i.invoice_number == "INV-1002")
    assert not inv.is_overdue(inv.due_date)
    assert inv.days_overdue(date(2026, 10, 15)) == 3


def test_tds_bases_differ_only_with_discount(invoices: list[Invoice]) -> None:
    by_number = {i.invoice_number: i for i in invoices}
    assert by_number["INV-1007"].tds_on_subtotal() == Decimal("30000.00")
    assert by_number["INV-1007"].tds_on_taxable_value() == Decimal("30000.00")
    assert by_number["INV-1017"].tds_on_subtotal() == Decimal("8000.00")
    assert by_number["INV-1017"].tds_on_taxable_value() == Decimal("7500.00")
