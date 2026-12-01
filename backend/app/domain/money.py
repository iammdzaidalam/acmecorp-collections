"""Money as Decimal: parsing, rounding and display. One formatter for templates and UI strings."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


def to_money(value: object) -> Decimal:
    """Convert a JSON number or string to a 2-dp Decimal without passing through binary float."""
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _group_indian(digits: str) -> str:
    """12345678 -> 1,23,45,678 (last three digits, then groups of two)."""
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.append(head[-2:])
        head = head[:-2]
    groups.append(head)
    return ",".join(reversed(groups)) + "," + tail


def format_money(amount: Decimal, currency: str) -> str:
    """₹1,18,000.00 for INR (lakh grouping); $12,500.00 style for the rest."""
    quantized = amount.quantize(CENT, rounding=ROUND_HALF_UP)
    sign = "-" if quantized < 0 else ""
    whole, _, fraction = f"{abs(quantized):.2f}".partition(".")
    grouped = _group_indian(whole) if currency == "INR" else f"{int(whole):,}"
    return f"{sign}{SYMBOLS.get(currency, currency + ' ')}{grouped}.{fraction}"
