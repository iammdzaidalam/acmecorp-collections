from dataclasses import asdict
from datetime import date

from app.core.errors import NotFoundError
from app.domain.models import Invoice, InvoiceStatus
from app.repositories import invoices as invoices_repo
from app.repositories.database import Database
from app.schemas.base_data import InvoiceOut


def to_out(invoice: Invoice, today: date) -> InvoiceOut:
    return InvoiceOut(
        **asdict(invoice),
        is_overdue=invoice.is_overdue(today),
        days_overdue=invoice.days_overdue(today),
    )


async def list_invoices(
    db: Database,
    today: date,
    customer_id: str | None = None,
    status: InvoiceStatus | None = None,
    overdue: bool | None = None,
) -> list[InvoiceOut]:
    invoices = await invoices_repo.list_all(db, customer_id, status)
    if overdue is not None:
        invoices = [i for i in invoices if i.is_overdue(today) == overdue]
    return [to_out(i, today) for i in invoices]


async def get_invoice(db: Database, invoice_number: str, today: date) -> InvoiceOut:
    invoice = await invoices_repo.get(db, invoice_number)
    if invoice is None:
        raise NotFoundError(f"Invoice {invoice_number} not found.")
    return to_out(invoice, today)
