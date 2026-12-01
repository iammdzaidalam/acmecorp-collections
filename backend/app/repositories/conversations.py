"""Conversations, their messages, the Needs attention queue and the mailbox position."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.repositories.database import Database, Doc


async def create(
    db: Database, customer_id: str | None, subject: str, token: str, at: datetime
) -> Doc:
    doc: Doc = {
        "customer_id": customer_id,
        "subject": subject,
        "thread_token": token,
        "created_at": at,
        "last_message_at": at,
    }
    result = await db.conversations.insert_one(doc)
    return {**doc, "_id": result.inserted_id}


async def get(db: Database, conversation_id: str) -> Doc | None:
    return await db.conversations.find_one({"_id": ObjectId(conversation_id)})


async def list_all(db: Database) -> list[Doc]:
    return [doc async for doc in db.conversations.find().sort("last_message_at", -1)]


async def find_by_token(db: Database, token: str) -> Doc | None:
    return await db.conversations.find_one({"thread_token": token.upper()})


async def latest_for_customer(db: Database, customer_id: str) -> Doc | None:
    return await db.conversations.find_one(
        {"customer_id": customer_id}, sort=[("last_message_at", -1)]
    )


async def add_message(db: Database, message: Doc) -> str | None:
    """Store a message and bump its conversation. None means this Message-ID was already stored."""
    try:
        result = await db.messages.insert_one(message)
    except DuplicateKeyError:
        return None
    await db.conversations.update_one(
        {"_id": ObjectId(message["conversation_id"])},
        {"$set": {"last_message_at": message["sent_at"]}},
    )
    return str(result.inserted_id)


async def message_exists(db: Database, message_id: str) -> bool:
    return await db.messages.find_one({"message_id": message_id}, {"_id": 1}) is not None


async def find_outbound(db: Database, message_ids: Sequence[str]) -> Doc | None:
    """The message we sent that an inbound email's In-Reply-To / References points at."""
    if not message_ids:
        return None
    return await db.messages.find_one(
        {"message_id": {"$in": list(message_ids)}, "direction": "out"}
    )


async def get_message(db: Database, message_doc_id: str) -> Doc | None:
    return await db.messages.find_one({"_id": ObjectId(message_doc_id)})


async def list_messages(db: Database, conversation_id: str) -> list[Doc]:
    cursor = db.messages.find({"conversation_id": conversation_id}).sort("sent_at")
    return [doc async for doc in cursor]


async def message_counts(db: Database) -> dict[str, int]:
    pipeline: list[dict[str, Any]] = [{"$group": {"_id": "$conversation_id", "n": {"$sum": 1}}}]
    cursor = await db.messages.aggregate(pipeline)
    return {doc["_id"]: doc["n"] async for doc in cursor}


async def count_auto_replies_since(db: Database, conversation_id: str, since: datetime) -> int:
    return await db.messages.count_documents(
        {"conversation_id": conversation_id, "kind": "agent_reply", "sent_at": {"$gte": since}}
    )


# --- Needs attention -----------------------------------------------------------------


async def add_review_item(db: Database, item: Doc) -> str:
    result = await db.review_items.insert_one(item)
    return str(result.inserted_id)


async def list_review_items(db: Database, status: str | None) -> list[Doc]:
    query: Doc = {} if status is None else {"status": status}
    return [doc async for doc in db.review_items.find(query).sort("created_at", -1)]


async def get_review_item(db: Database, item_id: str) -> Doc | None:
    return await db.review_items.find_one({"_id": ObjectId(item_id)})


async def update_open_review_item(db: Database, item_id: str, fields: Doc) -> bool:
    """Change an item only while it is still open, so it cannot be sent or dismissed twice."""
    result = await db.review_items.update_one(
        {"_id": ObjectId(item_id), "status": "open"}, {"$set": fields}
    )
    return result.modified_count == 1


async def reopen_review_item(db: Database, item_id: str) -> None:
    """Undo a claim made by update_open_review_item when the send did not go out."""
    await db.review_items.update_one(
        {"_id": ObjectId(item_id)}, {"$set": {"status": "open"}, "$unset": {"closed_at": ""}}
    )


async def set_message_classification(
    db: Database, message_id: str, intent: str, provider: str
) -> None:
    await db.messages.update_one(
        {"message_id": message_id}, {"$set": {"intent": intent, "classified_by": provider}}
    )


async def open_review_counts(db: Database) -> dict[str, int]:
    pipeline: list[dict[str, Any]] = [
        {"$match": {"status": "open"}},
        {"$group": {"_id": "$conversation_id", "n": {"$sum": 1}}},
    ]
    cursor = await db.review_items.aggregate(pipeline)
    return {doc["_id"]: doc["n"] async for doc in cursor}


async def customers_with_open_items(db: Database, reasons: Sequence[str]) -> set[str]:
    cursor = db.review_items.find(
        {"status": "open", "reason": {"$in": list(reasons)}}, {"customer_id": 1}
    )
    return {doc["customer_id"] async for doc in cursor if doc.get("customer_id")}


# --- Mailbox position ----------------------------------------------------------------


async def get_mail_state(db: Database, mailbox: str) -> Doc:
    return await db.mail_state.find_one({"_id": mailbox}) or {}


async def set_mail_state(db: Database, mailbox: str, fields: Doc) -> None:
    await db.mail_state.update_one({"_id": mailbox}, {"$set": fields}, upsert=True)
