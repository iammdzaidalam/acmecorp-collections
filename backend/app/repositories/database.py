"""Mongo connection, indexes and the two conversions every repository needs."""

from decimal import Decimal
from typing import Any

from bson.decimal128 import Decimal128
from pymongo import ASCENDING, AsyncMongoClient
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

Doc = dict[str, Any]
Database = AsyncDatabase[Doc]
Session = AsyncClientSession

# Everything Reset clears. Organization, customers and invoices are re-seeded instead.
ACTIVITY_COLLECTIONS = (
    "conversations",
    "messages",
    "review_items",
    "payment_claims",
    "bank_statements",
    "statement_rows",
    "payments",
    "audit_log",
    "mail_state",
)


def to_db(amount: Decimal) -> Decimal128:
    return Decimal128(amount)


def from_db(value: Decimal128) -> Decimal:
    return value.to_decimal()


async def connect(uri: str, db_name: str) -> tuple[AsyncMongoClient[Doc], Database]:
    client: AsyncMongoClient[Doc] = AsyncMongoClient(
        uri, serverSelectionTimeoutMS=5000, tz_aware=True
    )
    hello = await client.admin.command("hello")
    if not hello.get("setName"):
        raise RuntimeError(
            "MongoDB must run as a replica set (payments are applied in a transaction). "
            "Start it with `docker compose up -d` and use the MONGODB_URI from .env.example."
        )
    return client, client[db_name]


async def ensure_indexes(db: Database) -> None:
    await db.customers.create_index("contact_email", unique=True)
    await db.invoices.create_index([("customer_id", ASCENDING), ("status", ASCENDING)])
    await db.conversations.create_index("thread_token", unique=True)
    await db.conversations.create_index("customer_id")
    await db.messages.create_index("message_id", unique=True)
    await db.messages.create_index([("conversation_id", ASCENDING), ("sent_at", ASCENDING)])
    await db.review_items.create_index("status")
    await db.payment_claims.create_index("reference")
    await db.statement_rows.create_index("statement_id")
    await db.statement_rows.create_index("fingerprint")
    await db.payments.create_index(
        [("statement_row_id", ASCENDING), ("invoice_number", ASCENDING)], unique=True
    )
    await db.payments.create_index("invoice_number")
    await db.audit_log.create_index("at")
