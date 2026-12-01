"""Read a bank narration: classify it, pull out invoice and PO references, clean the payer text."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


LEGAL = _words("PVT PRIVATE LTD LIMITED LLP LLC GMBH INC PLC CO CORP AG SA BV THE")
PART_HINTS = _words("PART PARTIAL ADV ADVANCE INSTALMENT INSTALLMENT")
# Transfer methods, CR/DR, payment words, currencies and months: never part of a payer's name.
NOISE = PART_HINTS | _words(
    """
    NEFT RTGS IMPS UPI SWIFT SEPA ACH WIRE FT TRF TRANSFER CR DR
    PAYMENT PAYMENTS PYMT PMT PAID PAY DUES DUE INV INVOICE INVOICES RE REF BILL BILLS NO PO
    FROM BY TO FOR OF AND ON AGAINST TOWARDS BAL BALANCE FINAL FULL SETTLEMENT ACCOUNT AC
    TDS LESS NET INR USD EUR GBP
    JAN FEB MAR APR MAY JUN JUL AUG SEP SEPT OCT NOV DEC JANUARY FEBRUARY MARCH APRIL JUNE JULY
    AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER
    """
)

_NON_CUSTOMER = (
    (re.compile(r"\bINT\.?\s*PD\b|\bINTEREST\b|\bINT\s+CR\b"), "Bank interest"),
    (re.compile(r"\bCHGS?\b|\bCHARGES?\b|\bREVERSAL\b"), "Bank charges or a reversal"),
)
_DATE = re.compile(r"\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b")
_PREFIXED = re.compile(r"\b(INVOICE|INV|REF|RE|BILL)\s*(?:NO\b\.?)?[\s#:/.\-]*(\d{3,6})\b")
_BARE = re.compile(r"(?<![A-Z0-9])\d{4,6}(?![A-Z0-9])")


@dataclass(frozen=True, slots=True)
class Narration:
    invoice_refs: tuple[str, ...]  # invoice numbers named in the text; may name unknown invoices
    po_refs: tuple[str, ...]  # known PO numbers found in the text
    tokens: tuple[str, ...]  # what is left: the payer's name, upper-cased words
    part_hint: bool


def non_customer_reason(narration: str) -> str | None:
    """Why this credit is not a customer payment (interest, charges), or None if it may be."""
    text = narration.upper()
    return next((label for pattern, label in _NON_CUSTOMER if pattern.search(text)), None)


def clean_tokens(text: str) -> tuple[str, ...]:
    """Upper-case words with the transfer method, legal suffixes and noise words removed."""
    words = re.sub(r"[^A-Z]+", " ", text.upper()).split()
    return tuple(w for w in words if len(w) > 1 and w not in LEGAL and w not in NOISE)


@cache
def _po_pattern(po_number: str) -> re.Pattern[str]:
    parts = re.findall(r"[A-Z]+|\d+", po_number.upper())
    return re.compile(r"(?<![A-Z0-9])" + r"[\s\-/]?".join(parts) + r"(?![A-Z0-9])")


def parse_narration(
    narration: str, invoice_numbers: Mapping[str, str], po_numbers: Iterable[str]
) -> Narration:
    """`invoice_numbers` maps the digits of every known invoice to its number (1004 -> INV-1004).

    References are taken out before cleaning. An INV-prefixed number is always a reference, even
    to an invoice that does not exist; `RE 1024` and a bare number count only for a known invoice.
    """
    text = _DATE.sub(" ", narration.upper())
    pos: list[str] = []
    for po_number in po_numbers:
        text, found = _po_pattern(po_number).subn(" ", text)
        if found:
            pos.append(po_number)
    refs: list[str] = []

    def take_prefixed(match: re.Match[str]) -> str:
        digits = match.group(2)
        if digits in invoice_numbers:
            refs.append(invoice_numbers[digits])
        elif match.group(1).startswith("INV"):
            refs.append(f"INV-{digits}")
        else:
            return match.group(0)
        return " "

    def take_bare(match: re.Match[str]) -> str:
        if match.group(0) not in invoice_numbers:
            return match.group(0)
        refs.append(invoice_numbers[match.group(0)])
        return " "

    text = _BARE.sub(take_bare, _PREFIXED.sub(take_prefixed, text))
    words = re.sub(r"[^A-Z]+", " ", text).split()
    return Narration(
        invoice_refs=tuple(dict.fromkeys(refs)),
        po_refs=tuple(pos),
        tokens=clean_tokens(text),
        part_hint=any(w in PART_HINTS for w in words),
    )
