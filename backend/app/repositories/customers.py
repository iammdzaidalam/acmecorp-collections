from collections.abc import Sequence
from dataclasses import asdict

from pymongo.errors import DuplicateKeyError

from app.core.errors import ConflictError
from app.domain.models import Customer
from app.repositories.database import Database, Doc


def _from_doc(doc: Doc) -> Customer:
    doc = dict(doc)
    doc["customer_id"] = doc.pop("_id")
    return Customer(**doc)


def _to_doc(customer: Customer) -> Doc:
    doc = asdict(customer)
    doc["_id"] = doc.pop("customer_id")
    return doc


async def list_all(db: Database) -> list[Customer]:
    return [_from_doc(doc) async for doc in db.customers.find().sort("_id")]


async def get(db: Database, customer_id: str) -> Customer | None:
    doc = await db.customers.find_one({"_id": customer_id})
    return _from_doc(doc) if doc else None


async def get_by_email(db: Database, email: str) -> Customer | None:
    doc = await db.customers.find_one({"contact_email": email.lower()})
    return _from_doc(doc) if doc else None


async def set_email(db: Database, customer_id: str, email: str) -> bool:
    """Returns False if the customer does not exist. A new address starts with a clean status."""
    try:
        result = await db.customers.update_one(
            {"_id": customer_id}, {"$set": {"contact_email": email.lower(), "email_status": "ok"}}
        )
    except DuplicateKeyError as exc:
        raise ConflictError("Another customer already uses that email address.") from exc
    return result.matched_count == 1


async def mark_bouncing(db: Database, customer_id: str) -> None:
    await db.customers.update_one({"_id": customer_id}, {"$set": {"email_status": "bouncing"}})


async def replace_all(db: Database, customers: Sequence[Customer]) -> None:
    await db.customers.delete_many({})
    await db.customers.insert_many([_to_doc(c) for c in customers])
