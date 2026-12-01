from collections.abc import Sequence
from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal

from app.domain.models import Invoice, InvoiceStatus, LineItem
from app.repositories.database import Database, Doc, Session, from_db, to_db

_MONEY_FIELDS = (
    "subtotal",
    "discount",
    "tax",
    "total",
    "amount_paid",
    "balance_due",
    "tds_deducted",
)
_LINE_MONEY_FIELDS = ("quantity", "unit_price", "amount")


def _from_doc(doc: Doc) -> Invoice:
    doc = dict(doc)
    doc["invoice_number"] = doc.pop("_id")
    for field in _MONEY_FIELDS:
        doc[field] = from_db(doc[field])
    doc["line_items"] = tuple(
        LineItem(**{**item, **{f: from_db(item[f]) for f in _LINE_MONEY_FIELDS}})
        for item in doc["line_items"]
    )
    doc["invoice_date"] = date.fromisoformat(doc["invoice_date"])
    doc["due_date"] = date.fromisoformat(doc["due_date"])
    if doc.get("promised_date"):
        doc["promised_date"] = date.fromisoformat(doc["promised_date"])
    return Invoice(**doc)


def _to_doc(invoice: Invoice) -> Doc:
    doc = asdict(invoice)
    doc["_id"] = doc.pop("invoice_number")
    for field in _MONEY_FIELDS:
        doc[field] = to_db(doc[field])
    doc["line_items"] = [
        {**item, **{f: to_db(item[f]) for f in _LINE_MONEY_FIELDS}} for item in doc["line_items"]
    ]
    doc["invoice_date"] = invoice.invoice_date.isoformat()
    doc["due_date"] = invoice.due_date.isoformat()
    doc["promised_date"] = invoice.promised_date.isoformat() if invoice.promised_date else None
    return doc


async def list_all(
    db: Database,
    customer_id: str | None = None,
    status: InvoiceStatus | None = None,
    session: Session | None = None,
) -> list[Invoice]:
    query: Doc = {}
    if customer_id is not None:
        query["customer_id"] = customer_id
    if status is not None:
        query["status"] = status
    return [_from_doc(doc) async for doc in db.invoices.find(query, session=session).sort("_id")]


async def get(db: Database, invoice_number: str, session: Session | None = None) -> Invoice | None:
    doc = await db.invoices.find_one({"_id": invoice_number}, session=session)
    return _from_doc(doc) if doc else None


async def apply_payment(
    db: Database,
    invoice_number: str,
    cash: Decimal,
    tds: Decimal,
    session: Session,
) -> bool:
    """Reduce the balance by cash + tds, guarded so it can never go below zero.

    Returns False when the invoice is not open or the balance is too small.
    """
    reduction = cash + tds
    result = await db.invoices.update_one(
        {"_id": invoice_number, "status": "sent", "balance_due": {"$gte": to_db(reduction)}},
        {
            "$inc": {
                "amount_paid": to_db(cash),
                "tds_deducted": to_db(tds),
                "balance_due": to_db(-reduction),
            }
        },
        session=session,
    )
    if result.modified_count != 1:
        return False
    await db.invoices.update_one(
        {"_id": invoice_number, "balance_due": to_db(Decimal("0.00"))},
        {"$set": {"status": "paid"}},
        session=session,
    )
    return True


async def set_last_reminder(db: Database, invoice_numbers: Sequence[str], at: datetime) -> None:
    await db.invoices.update_many(
        {"_id": {"$in": list(invoice_numbers)}}, {"$set": {"last_reminder_at": at}}
    )


async def set_promised_date(db: Database, invoice_numbers: Sequence[str], promised: date) -> None:
    await db.invoices.update_many(
        {"_id": {"$in": list(invoice_numbers)}, "status": "sent"},
        {"$set": {"promised_date": promised.isoformat()}},
    )


async def replace_all(db: Database, invoices: Sequence[Invoice]) -> None:
    await db.invoices.delete_many({})
    await db.invoices.insert_many([_to_doc(i) for i in invoices])
