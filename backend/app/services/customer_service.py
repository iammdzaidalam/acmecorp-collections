from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from decimal import Decimal

from app.core.errors import NotFoundError
from app.domain.models import Customer, Invoice
from app.repositories import audit
from app.repositories import customers as customers_repo
from app.repositories import invoices as invoices_repo
from app.repositories.database import Database
from app.schemas.base_data import CustomerOut


def _to_out(customer: Customer, invoices: Sequence[Invoice], today: date) -> CustomerOut:
    open_invoices = [i for i in invoices if i.customer_id == customer.customer_id and i.is_open]
    return CustomerOut(
        **asdict(customer),
        email_is_placeholder=customer.email_is_placeholder,
        open_balance=sum((i.balance_due for i in open_invoices), Decimal("0.00")),
        open_invoice_count=len(open_invoices),
        overdue_count=sum(1 for i in open_invoices if i.is_overdue(today)),
    )


async def list_customers(db: Database, today: date) -> list[CustomerOut]:
    invoices = await invoices_repo.list_all(db)
    return [_to_out(c, invoices, today) for c in await customers_repo.list_all(db)]


async def get_customer(db: Database, customer_id: str, today: date) -> CustomerOut:
    customer = await customers_repo.get(db, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer {customer_id} not found.")
    return _to_out(customer, await invoices_repo.list_all(db, customer_id), today)


async def update_email(db: Database, customer_id: str, email: str, today: date) -> CustomerOut:
    if not await customers_repo.set_email(db, customer_id, email):
        raise NotFoundError(f"Customer {customer_id} not found.")
    await audit.record(db, "admin", "customer.email_changed", "customer", customer_id)
    return await get_customer(db, customer_id, today)
