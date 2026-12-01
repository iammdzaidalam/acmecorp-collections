from dataclasses import asdict

from app.domain.models import BankDetails, Organization
from app.repositories.database import Database

_ID = "organization"


async def get(db: Database) -> Organization:
    doc = await db.organization.find_one({"_id": _ID})
    if doc is None:
        raise RuntimeError("organization is not seeded")
    doc.pop("_id")
    return Organization(
        **{
            **doc,
            "accepted_currencies": tuple(doc["accepted_currencies"]),
            "payment_methods": tuple(doc["payment_methods"]),
            "bank_details": BankDetails(**doc["bank_details"]),
        }
    )


async def replace(db: Database, organization: Organization) -> None:
    await db.organization.replace_one({"_id": _ID}, asdict(organization), upsert=True)
