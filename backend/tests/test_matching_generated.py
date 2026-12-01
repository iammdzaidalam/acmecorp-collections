"""An "unseen statement" built from the seed invoices, plus traps.

Every open invoice is paid in many spellings: payer form x reference form x amount kind, each
line matched on its own. The bar: no wrong match in the strong band, ever. Accuracy and coverage
are printed (run with -s) and held above a floor.
"""

import dataclasses
import random
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.domain.matching import RowResult, StatementLine, match_statement
from app.domain.models import Customer, Invoice

LEGAL = {"PVT", "PRIVATE", "LTD", "LIMITED", "LLP", "GMBH", "INC"}
METHODS = {"INR": ("NEFT", "RTGS", "IMPS", "UPI"), "USD": ("SWIFT",), "EUR": ("SEPA", "SWIFT")}
TEMPLATES = ("{m} CR-{p}-{r}", "{m}/{p}/{r}", "{m} CR {p} {r}")


def _payer_forms(name: str, rng: random.Random) -> dict[str, str]:
    full = name.upper()
    words = [w for w in full.split() if w not in LEGAL]
    core = " ".join(words)
    at = rng.randrange(len(core))
    while not core[at].isalpha():
        at = rng.randrange(len(core))
    swapped = "X" if core[at] != "X" else "Z"
    return {
        "full": full,
        "two_words": " ".join(words[:2]),
        "abbreviated": " ".join(w[0] + re.sub(r"[AEIOU]", "", w[1:]) for w in words),
        "typo": core[:at] + swapped + core[at + 1 :],
    }


def _ref_forms(inv: Invoice) -> dict[str, str]:
    n = inv.invoice_number.removeprefix("INV-")
    forms = {"INV-n": f"INV-{n}", "INVn": f"INV{n}", "INV n": f"INV {n}", "RE n": f"RE {n}"}
    if inv.po_number:
        forms["PO"] = inv.po_number
    return forms | {"none": ""}


def _amounts(inv: Invoice, customer: Customer) -> dict[str, tuple[Decimal, str]]:
    kinds = {
        "full": (inv.balance_due, "full"),
        # 37%, not 40%: 40% of INV-1017 is exactly INV-1018's balance, which is a full payment.
        "partial": ((inv.balance_due * Decimal("0.37")).quantize(Decimal("0.01")), "partial"),
    }
    if customer.is_in_india:
        kinds["tds_subtotal"] = (inv.balance_due - inv.tds_on_subtotal(), "tds")
        if inv.discount:
            kinds["tds_taxable"] = (inv.balance_due - inv.tds_on_taxable_value(), "tds")
    return kinds


def _generate(
    invoices: list[Invoice], customers: list[Customer]
) -> list[tuple[StatementLine, str, str, str]]:
    rng = random.Random(20261201)
    by_id = {c.customer_id: c for c in customers}
    cases: list[tuple[StatementLine, str, str, str]] = []
    for inv in invoices:
        if not inv.is_open:
            continue
        customer = by_id[inv.customer_id]
        for payer_form, payer in _payer_forms(customer.name, rng).items():
            for ref_form, ref in _ref_forms(inv).items():
                for amount, kind in _amounts(inv, customer).values():
                    template = rng.choice(TEMPLATES)
                    method = rng.choice(METHODS.get(inv.currency, ("SWIFT",)))
                    narration = template.format(m=method, p=payer, r=ref).rstrip(" -/")
                    when = inv.invoice_date + timedelta(days=rng.randint(0, 45))
                    line = StatementLine(
                        1, when, narration, f"REF{len(cases)}", amount, "credit", inv.currency
                    )
                    cases.append((line, inv.invoice_number, kind, f"{payer_form}|{ref_form}"))
    return cases


def test_generated_statement_has_no_wrong_strong_match(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    cases = _generate(invoices, customers)
    suggested = correct = 0
    wrong: list[tuple[int, str, RowResult]] = []
    by_form: dict[str, list[int]] = {}
    for line, number, kind, form in cases:
        (row,) = match_statement([line], invoices, customers)
        tally = by_form.setdefault(form.split("|")[0], [0, 0])
        tally[1] += 1
        if row.suggestion is None:
            continue
        suggested += 1
        tally[0] += 1
        got = [a.invoice_number for a in row.suggestion.allocations]
        if got == [number] and row.kind == kind:
            correct += 1
        else:
            wrong.append((row.suggestion.score, number, row))

    coverage, accuracy = suggested / len(cases), correct / suggested
    worst = max((w[0] for w in wrong), default=0)
    print(
        f"\ngenerated lines: {len(cases)}  coverage: {coverage:.1%}  "
        f"top-1 accuracy among suggested: {accuracy:.1%}  wrong: {len(wrong)} "
        f"(highest score {worst}; wrong at >=85: {sum(w[0] >= 85 for w in wrong)}, "
        f"at 60-84: {sum(60 <= w[0] < 85 for w in wrong)})"
    )
    print("coverage by payer form:", {k: f"{a}/{b}" for k, (a, b) in by_form.items()})
    assert not [w for w in wrong if w[0] >= 85]
    # Every miss is an unreferenced payment that fits two invoices of the same customer: it must
    # carry the ambiguity cap and name the right invoice as the alternative.
    assert all(score <= 55 and number in row.reason for score, number, row in wrong)
    assert accuracy >= 0.95
    assert coverage >= 0.80


def _trap(narration: str, amount: str, on: str, currency: str = "INR") -> StatementLine:
    return StatementLine(
        1, date.fromisoformat(on), narration, "T1", Decimal(amount), "credit", currency
    )


NO_SUGGESTION = [
    # a generic word shared with a customer is not the customer
    _trap("SEPA CR MAPLE RETAIL", "9200", "2026-10-28", "EUR"),
    _trap("SEPA CR NORDIC RETAIL SERVICES", "9200", "2026-10-28", "EUR"),
    _trap("SWIFT CR NORDIC MEDIA LTD", "7350.50", "2026-10-28", "GBP"),
    _trap("NEFT CR-PEAK HOSPITALITY GROUP", "82600", "2026-10-28"),
    _trap("NEFT CR-CITY CLINICS", "88500", "2026-10-28"),
    # exact amount of an open invoice from an unknown payer
    _trap("NEFT CR-ACME SUPPLIES", "59000", "2026-10-28"),
    # paid before the invoice existed
    _trap("SWIFT CR THORNFIELD MEDIA LTD", "22800", "2026-10-05", "GBP"),
    _trap("NEFT CR-ORBIS PACKAGING LTD", "472000", "2026-08-01"),
    # right payer, wrong currency
    _trap("NEFT CR-KESTREL FOODS", "59000", "2026-10-28", "USD"),
    _trap("NEFT CR-HARBOUR ANALYTICS INC", "12500", "2026-10-28"),
    # the amount of a draft, more than anything open explains
    _trap("NEFT CR-KESTREL FOODS", "147500", "2026-11-05"),
    # not customers at all
    _trap("INTEREST CREDIT Q2", "59000", "2026-10-28"),
    _trap("NEFT CR-BANK CHGS REVERSAL", "9200", "2026-10-28", "EUR"),
]

# Shares a customer's first word, but another word contradicts the name: a different company.
# The amount equals one of that customer's invoices in every case.
LOOK_ALIKES = [
    _trap("NEFT CR-KESTREL TRAVELS", "59000", "2026-09-10"),
    _trap("NEFT CR-KESTREL TRAVELS", "59000", "2026-10-28"),
    _trap("IMPS/KESTREL LOGISTICS LLP", "59000", "2026-11-15"),
    _trap("NEFT CR-BRIGHT LINE TRAVELS", "94400", "2026-11-15"),
    _trap("NEFT CR-QUILLON BUILDERS", "177000", "2026-11-15"),
    _trap("NEFT CR-REDWOOD FURNITURE", "35400", "2026-11-15"),
    _trap("NEFT CR-SAFFRON HOTELS PVT LTD", "41300", "2026-11-15"),
]

# The same customers written short, misspelt or with a town added: still recognised.
SHORT_FORMS = [
    (_trap("NEFT CR-SAFFRON PEAK HOSP", "41300", "2026-11-15"), "INV-1011"),
    (_trap("NEFT CR-SAFRON PEAK HOSPITALITY", "41300", "2026-11-15"), "INV-1011"),
    (_trap("RTGS CR-QUILLON TECH PVT LTD", "177000", "2026-11-15"), "INV-1008"),
    (_trap("UPI/ORBIS PKG", "472000", "2026-11-15"), "INV-1013"),
    (_trap("NEFT CR-REDWOOD CLINIC", "35400", "2026-11-15"), "INV-1018"),
    (_trap("NEFT CR-BRIGHT LINE LOGISTICS", "94400", "2026-11-15"), "INV-1003"),
    (_trap("NEFT CR-BRIGHTLINE LOGISTICS KOCHI", "94400", "2026-11-15"), "INV-1003"),
    # a look-alike name that quotes the invoice number is matched on the number
    (_trap("NEFT CR-KESTREL LOGISTICS INV-1005", "59000", "2026-11-15"), "INV-1005"),
]

AT_MOST_WEAK = [
    # amounts of paid invoices and drafts from the right payer: at best a weak part payment
    _trap("NEFT CR-BRIGHTLINE LOGISTICS PVT LTD", "118000", "2026-10-01"),
    _trap("RTGS CR-QUILLON TECH PVT LTD", "206500", "2026-10-30"),
    _trap("NEFT CR-ORBIS PACKAGING LTD", "64900", "2026-10-01"),
    _trap("NEFT CR-KESTREL FOODS", "29500", "2026-10-28"),
    _trap("NEFT CR-SAFFRON PEAK HOSP", "23600", "2026-11-05"),
]

NEVER_STRONG = [
    _trap("SWIFT CR THORNFIELD FOODS LTD", "7350.50", "2026-10-08", "GBP"),
    _trap("NEFT CR-BRIGHT STAR LOGISTICS", "236000", "2026-10-01"),
    _trap("NEFT CR-ORBIS TRADING CO", "472000", "2026-10-01"),
    _trap("SEPA CR NORDLYS MEDIA", "9200", "2026-09-25", "EUR"),
    # invoice of one customer, name of another
    _trap("NEFT CR-KESTREL FOODS-INV-1016", "59000", "2026-10-28"),
    _trap("NEFT CR-MAPLE RETAIL INV-1002", "236000", "2026-10-01"),
]


@pytest.mark.parametrize("line", NO_SUGGESTION, ids=lambda t: f"{t.narration} {t.amount}")
def test_trap_gets_no_suggestion(
    line: StatementLine, invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([line], invoices, customers)
    assert row.suggestion is None, row.reason


@pytest.mark.parametrize("line", LOOK_ALIKES, ids=lambda t: f"{t.narration} {t.amount}")
def test_look_alike_payer_gets_no_suggestion_but_names_the_candidate(
    line: StatementLine, invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([line], invoices, customers)
    assert row.suggestion is None, row.reason
    assert "is not the same name as" in row.reason
    assert "by exact amount" in row.reason


@pytest.mark.parametrize(
    ("line", "expected"), SHORT_FORMS, ids=lambda t: getattr(t, "narration", t)
)
def test_short_form_of_a_customer_name_still_matches(
    line: StatementLine, expected: str, invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([line], invoices, customers)
    assert row.suggestion is not None, row.reason
    assert [a.invoice_number for a in row.suggestion.allocations] == [expected]


def test_unmatched_reasons_say_what_happened(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    first = _trap("NEFT CR-BRIGHTLINE LOGISTICS PVT LTD INV-1002", "236000", "2026-11-15")
    first = dataclasses.replace(first, line_no=1, reference="N306260001101")
    twin = dataclasses.replace(first, line_no=2)
    other = dataclasses.replace(
        _trap("NEFT CR-ORBIS PACKAGING LTD INV-1002", "236000", "2026-11-15"), line_no=3
    )
    rows = match_statement([first, twin, other], invoices, customers)
    assert rows[0].suggestion is not None
    assert rows[1].reason == "Duplicate of line 1 (same date, reference and amount)"
    assert "INV-1002 is named but is already matched to another line" in rows[2].reason

    draft = _trap("NEFT CR-KESTREL FOODS INV-1006", "147500", "2026-11-15")
    (row,) = match_statement([draft], invoices, customers)
    assert row.suggestion is None and "INV-1006 is named but is a draft" in row.reason
    paid = _trap("RTGS CR-QUILLON TECH PVT LTD INV-1009", "206500", "2026-11-15")
    (row,) = match_statement([paid], invoices, customers)
    assert row.suggestion is None and "INV-1009 is named but is already paid" in row.reason

    # a look-alike payer that names the invoice is suggested, but a person should look twice
    named = _trap("NEFT CR-KESTREL LOGISTICS INV-1005", "59000", "2026-11-15")
    (row,) = match_statement([named], invoices, customers)
    assert row.suggestion is not None and 60 <= row.suggestion.score <= 75
    assert "payer name differs from Kestrel Foods" in row.reason

    # every invoice with that exact balance is named, not just the first
    (row,) = match_statement([_trap("IMPS/K FOODS", "59000", "2026-11-15")], invoices, customers)
    assert row.suggestion is None
    for number in ("INV-1004", "INV-1005", "INV-1016"):
        assert number in row.reason


@pytest.mark.parametrize("line", AT_MOST_WEAK, ids=lambda t: f"{t.narration} {t.amount}")
def test_trap_is_at_most_weak(
    line: StatementLine, invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([line], invoices, customers)
    assert row.suggestion is None or row.suggestion.score <= 59, row.reason


@pytest.mark.parametrize("line", NEVER_STRONG, ids=lambda t: f"{t.narration} {t.amount}")
def test_trap_is_never_strong(
    line: StatementLine, invoices: list[Invoice], customers: list[Customer]
) -> None:
    (row,) = match_statement([line], invoices, customers)
    assert row.suggestion is None or row.suggestion.score < 85, row.reason


def test_small_overpayment_goes_to_the_invoice_it_nearly_equals(
    invoices: list[Invoice], customers: list[Customer]
) -> None:
    # Redwood has INV-1016 at 59,000.00 and INV-1017 at 88,500.00.
    line = _trap("NEFT CR-REDWOOD CLINIC", "59000.50", "2026-11-02")
    (row,) = match_statement([line], invoices, customers)
    assert row.suggestion is not None, row.reason
    (allocation,) = row.suggestion.allocations
    assert (allocation.invoice_number, allocation.amount) == ("INV-1016", Decimal("59000.00"))
    assert 60 <= row.suggestion.score <= 75  # likely, never strong
    assert "₹0.50 more than the balance" in row.reason

    # well above any one balance is still not a part payment of something else
    far = _trap("NEFT CR-REDWOOD CLINIC", "59500", "2026-11-02")
    (row,) = match_statement([far], invoices, customers)
    if row.suggestion is not None:
        assert row.suggestion.allocations[0].invoice_number != "INV-1016"
