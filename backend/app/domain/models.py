"""Domain objects. Pure data plus the rules that belong to them; no I/O."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from app.domain.money import CENT, ZERO

InvoiceStatus = Literal["draft", "sent", "paid"]
TDS_RATE = Decimal("0.10")
PLACEHOLDER_EMAIL_DOMAIN = "example.com"


@dataclass(frozen=True, slots=True)
class BankDetails:
    account_name: str
    account_number: str
    bank: str
    ifsc: str
    swift_code: str


@dataclass(frozen=True, slots=True)
class Organization:
    name: str
    address: str
    accounts_contact_name: str
    accounts_email: str
    phone: str
    default_currency: str
    accepted_currencies: tuple[str, ...]
    payment_terms: str
    payment_methods: tuple[str, ...]
    bank_details: BankDetails
    policies: dict[str, str]


@dataclass(frozen=True, slots=True)
class Customer:
    customer_id: str
    name: str
    contact_name: str
    contact_email: str
    phone: str
    city: str
    country: str
    currency: str
    email_status: Literal["ok", "bouncing"] = "ok"

    @property
    def is_in_india(self) -> bool:
        return self.country == "India"

    @property
    def email_is_placeholder(self) -> bool:
        return self.contact_email.endswith("@" + PLACEHOLDER_EMAIL_DOMAIN)


@dataclass(frozen=True, slots=True)
class LineItem:
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


@dataclass(frozen=True, slots=True)
class Invoice:
    invoice_number: str
    customer_id: str
    customer_name: str
    po_number: str | None
    invoice_date: date
    due_date: date
    payment_terms: str
    currency: str
    line_items: tuple[LineItem, ...]
    subtotal: Decimal
    discount: Decimal
    tax_name: str
    tax: Decimal
    total: Decimal
    amount_paid: Decimal
    balance_due: Decimal
    status: InvoiceStatus
    tds_deducted: Decimal = ZERO
    last_reminder_at: datetime | None = None
    promised_date: date | None = None

    @property
    def is_open(self) -> bool:
        """Sent and still owed. The only invoices a customer may be told about or matched to."""
        return self.status == "sent" and self.balance_due > 0

    def is_overdue(self, today: date) -> bool:
        return self.is_open and self.due_date < today

    def days_overdue(self, today: date) -> int:
        return (today - self.due_date).days if self.is_overdue(today) else 0

    def tds_on_subtotal(self) -> Decimal:
        """The brief's definition: 10% of the subtotal."""
        return (self.subtotal * TDS_RATE).quantize(CENT)

    def tds_on_taxable_value(self) -> Decimal:
        """Indian practice: 10% of subtotal less discount. Differs only on discounted invoices."""
        return ((self.subtotal - self.discount) * TDS_RATE).quantize(CENT)
