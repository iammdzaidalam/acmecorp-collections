"""Customers' 'we paid' emails, kept as evidence for reconciliation."""

from app.domain.matching.types import PaymentClaim
from app.repositories.database import Database


async def add(db: Database, claim: PaymentClaim, message_id: str) -> None:
    await db.payment_claims.insert_one(
        {
            "customer_id": claim.customer_id,
            "invoice_numbers": list(claim.invoice_numbers),
            "reference": claim.reference,
            "conversation_id": claim.conversation_id,
            "excerpt": claim.excerpt,
            "received_at": claim.received_at,
            "message_id": message_id,
        }
    )


async def list_all(db: Database) -> list[PaymentClaim]:
    return [
        PaymentClaim(
            customer_id=doc["customer_id"],
            invoice_numbers=tuple(doc["invoice_numbers"]),
            reference=doc["reference"],
            conversation_id=doc["conversation_id"],
            excerpt=doc["excerpt"],
            received_at=doc["received_at"],
        )
        async for doc in db.payment_claims.find().sort("received_at")
    ]
