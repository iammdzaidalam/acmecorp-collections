"""Bank statements and their rows. Suggestions are not stored: they are computed on read."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from bson import ObjectId

from app.repositories.database import Database, Doc, Session


async def insert_statement(db: Database, filename: str, uploaded_at: datetime, rows: int) -> str:
    result = await db.bank_statements.insert_one(
        {"filename": filename, "uploaded_at": uploaded_at, "row_count": rows}
    )
    return str(result.inserted_id)


async def insert_rows(db: Database, rows: Sequence[Doc]) -> None:
    await db.statement_rows.insert_many(list(rows))


async def list_statements(db: Database) -> list[Doc]:
    return [doc async for doc in db.bank_statements.find().sort("uploaded_at", -1)]


async def get_statement(db: Database, statement_id: str) -> Doc | None:
    return await db.bank_statements.find_one({"_id": ObjectId(statement_id)})


async def list_rows(db: Database, statement_id: str) -> list[Doc]:
    cursor = db.statement_rows.find({"statement_id": statement_id}).sort("line_no")
    return [doc async for doc in cursor]


async def get_row(db: Database, row_id: str) -> Doc | None:
    return await db.statement_rows.find_one({"_id": ObjectId(row_id)})


async def pending_counts(db: Database) -> dict[str, int]:
    pipeline: list[dict[str, Any]] = [
        {"$match": {"state": "pending"}},
        {"$group": {"_id": "$statement_id", "count": {"$sum": 1}}},
    ]
    cursor = await db.statement_rows.aggregate(pipeline)
    return {doc["_id"]: doc["count"] async for doc in cursor}


async def approved_fingerprints(db: Database, fingerprints: Sequence[str]) -> set[str]:
    cursor = db.statement_rows.find(
        {"fingerprint": {"$in": list(fingerprints)}, "state": "approved"}, {"fingerprint": 1}
    )
    return {doc["fingerprint"] async for doc in cursor}


async def approved_elsewhere(
    db: Database, fingerprint: str, statement_id: str, session: Session
) -> bool:
    """The same bank line, already applied from a different upload."""
    query = {"fingerprint": fingerprint, "state": "approved", "statement_id": {"$ne": statement_id}}
    return await db.statement_rows.find_one(query, {"_id": 1}, session=session) is not None


async def decide(
    db: Database, row_id: str, state: str, fields: Doc, session: Session | None = None
) -> bool:
    """Move a row out of 'pending' exactly once. False means someone else already decided it."""
    result = await db.statement_rows.update_one(
        {"_id": ObjectId(row_id), "state": "pending"},
        {"$set": {"state": state, **fields}},
        session=session,
    )
    return result.modified_count == 1


async def insert_payments(db: Database, payments: Sequence[Doc], session: Session) -> None:
    await db.payments.insert_many(list(payments), session=session)
