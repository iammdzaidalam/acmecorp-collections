"""Part A: organization, customers, invoices, reset."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.api.deps import DbDep, SettingsDep, TodayDep, rate_limit
from app.domain.models import InvoiceStatus
from app.repositories import audit
from app.schemas.base_data import (
    CustomerOut,
    EmailUpdate,
    InvoiceOut,
    OrganizationOut,
    ResetRequest,
    ResetResponse,
)
from app.services import customer_service, invoice_service, organization_service, seed_service

router = APIRouter()

CustomerIdPath = Annotated[str, Path(pattern=r"^C\d{3}$")]
InvoiceNumberPath = Annotated[str, Path(pattern=r"^INV-\d{4}$")]


@router.get("/organization", tags=["organization"])
async def get_organization(db: DbDep, settings: SettingsDep) -> OrganizationOut:
    organization = await organization_service.get_organization(db, settings)
    return OrganizationOut.model_validate(organization)


@router.get("/customers", tags=["customers"])
async def list_customers(db: DbDep, today: TodayDep) -> list[CustomerOut]:
    return await customer_service.list_customers(db, today)


@router.get("/customers/{customer_id}", tags=["customers"])
async def get_customer(customer_id: CustomerIdPath, db: DbDep, today: TodayDep) -> CustomerOut:
    return await customer_service.get_customer(db, customer_id, today)


@router.patch("/customers/{customer_id}", tags=["customers"])
async def update_customer_email(
    customer_id: CustomerIdPath, body: EmailUpdate, db: DbDep, today: TodayDep
) -> CustomerOut:
    return await customer_service.update_email(db, customer_id, body.contact_email, today)


@router.get("/invoices", tags=["invoices"])
async def list_invoices(
    db: DbDep,
    today: TodayDep,
    customer_id: Annotated[str | None, Query(pattern=r"^C\d{3}$")] = None,
    status: InvoiceStatus | None = None,
    overdue: bool | None = None,
) -> list[InvoiceOut]:
    return await invoice_service.list_invoices(db, today, customer_id, status, overdue)


@router.get("/invoices/{invoice_number}", tags=["invoices"])
async def get_invoice(invoice_number: InvoiceNumberPath, db: DbDep, today: TodayDep) -> InvoiceOut:
    return await invoice_service.get_invoice(db, invoice_number, today)


@router.post("/admin/reset", tags=["admin"], dependencies=[Depends(rate_limit("reset", limit=5))])
async def reset_demo_data(body: ResetRequest, db: DbDep, settings: SettingsDep) -> ResetResponse:
    customers, invoices = await seed_service.reset(db, settings.data_dir, body.keep_emails)
    await audit.record(db, "admin", "demo.reset", "database", "all")
    return ResetResponse(customers=customers, invoices=invoices)
