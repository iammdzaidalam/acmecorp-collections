"""Shapes for Part A: auth, organization, customers, invoices, reset."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import EmailStr, Field

from app.domain.models import InvoiceStatus
from app.schemas.common import RequestModel, ResponseModel


class LoginRequest(RequestModel):
    password: str = Field(max_length=200)


class TokenResponse(ResponseModel):
    token: str
    expires_at: datetime


class ResetRequest(RequestModel):
    keep_emails: bool = True


class ResetResponse(ResponseModel):
    customers: int
    invoices: int


class BankDetailsOut(ResponseModel):
    account_name: str
    account_number: str
    bank: str
    ifsc: str
    swift_code: str


class OrganizationOut(ResponseModel):
    name: str
    address: str
    accounts_contact_name: str
    accounts_email: str
    phone: str
    default_currency: str
    accepted_currencies: list[str]
    payment_terms: str
    payment_methods: list[str]
    bank_details: BankDetailsOut
    policies: dict[str, str]


class EmailUpdate(RequestModel):
    contact_email: EmailStr


class CustomerOut(ResponseModel):
    customer_id: str
    name: str
    contact_name: str
    contact_email: str
    phone: str
    city: str
    country: str
    currency: str
    email_is_placeholder: bool
    email_status: Literal["ok", "bouncing"]
    open_balance: Decimal
    open_invoice_count: int
    overdue_count: int


class LineItemOut(ResponseModel):
    description: str
    quantity: float  # a count, not money
    unit_price: Decimal
    amount: Decimal


class InvoiceOut(ResponseModel):
    invoice_number: str
    customer_id: str
    customer_name: str
    po_number: str | None
    invoice_date: date
    due_date: date
    payment_terms: str
    currency: str
    line_items: list[LineItemOut]
    subtotal: Decimal
    discount: Decimal
    tax_name: str
    tax: Decimal
    total: Decimal
    amount_paid: Decimal
    tds_deducted: Decimal
    balance_due: Decimal
    status: InvoiceStatus
    is_overdue: bool
    days_overdue: int
    promised_date: date | None
    last_reminder_at: datetime | None
