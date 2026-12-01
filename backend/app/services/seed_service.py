"""Load the files in /data into domain objects, and (re)seed the database from them."""

import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from app.domain.models import BankDetails, Customer, Invoice, LineItem, Organization
from app.domain.money import to_money
from app.repositories import customers as customers_repo
from app.repositories import invoices as invoices_repo
from app.repositories import organization as organization_repo
from app.repositories.database import ACTIVITY_COLLECTIONS, Database


def _read(data_dir: Path, name: str) -> Any:
    return json.loads((data_dir / name).read_text(encoding="utf-8"))


def load_organization(data_dir: Path) -> Organization:
    raw = _read(data_dir, "organization.json")
    return Organization(
        name=raw["name"],
        address=raw["address"],
        accounts_contact_name=raw["accounts_contact_name"],
        accounts_email=raw["accounts_email"],
        phone=raw["phone"],
        default_currency=raw["default_currency"],
        accepted_currencies=tuple(raw["accepted_currencies"]),
        payment_terms=raw["payment_terms"],
        payment_methods=tuple(raw["payment_methods"]),
        bank_details=BankDetails(**raw["bank_details"]),
        policies=raw["policies"],
    )


def load_customers(data_dir: Path) -> list[Customer]:
    return [Customer(**raw) for raw in _read(data_dir, "customers.json")]


def _invoice(raw: dict[str, Any]) -> Invoice:
    return Invoice(
        invoice_number=raw["invoice_number"],
        customer_id=raw["customer_id"],
        customer_name=raw["customer_name"],
        po_number=raw["po_number"],
        invoice_date=date.fromisoformat(raw["invoice_date"]),
        due_date=date.fromisoformat(raw["due_date"]),
        payment_terms=raw["payment_terms"],
        currency=raw["currency"],
        line_items=tuple(
            LineItem(
                description=item["description"],
                quantity=to_money(item["quantity"]),
                unit_price=to_money(item["unit_price"]),
                amount=to_money(item["amount"]),
            )
            for item in raw["line_items"]
        ),
        subtotal=to_money(raw["subtotal"]),
        discount=to_money(raw["discount"]),
        tax_name=raw["tax_name"],
        tax=to_money(raw["tax"]),
        total=to_money(raw["total"]),
        amount_paid=to_money(raw["amount_paid"]),
        balance_due=to_money(raw["balance_due"]),
        status=raw["status"],
    )


def load_invoices(data_dir: Path) -> list[Invoice]:
    return [_invoice(raw) for raw in _read(data_dir, "invoices.json")]


async def reset(db: Database, data_dir: Path, keep_emails: bool) -> tuple[int, int]:
    """Restore the seed data and clear all activity. Returns (customers, invoices) loaded."""
    edited = (
        {c.customer_id: c.contact_email for c in await customers_repo.list_all(db)}
        if keep_emails
        else {}
    )
    for name in ACTIVITY_COLLECTIONS:
        await db[name].delete_many({})

    customers = [
        replace(c, contact_email=edited.get(c.customer_id, c.contact_email))
        for c in load_customers(data_dir)
    ]
    invoices = load_invoices(data_dir)
    await organization_repo.replace(db, load_organization(data_dir))
    await customers_repo.replace_all(db, customers)
    await invoices_repo.replace_all(db, invoices)
    return len(customers), len(invoices)


async def seed_if_empty(db: Database, data_dir: Path) -> None:
    if await db.invoices.estimated_document_count() == 0:
        await reset(db, data_dir, keep_emails=False)
