from typing import Any

from app.domain.dates import utc_now
from app.repositories.database import Database, Session


async def record(
    db: Database,
    actor: str,
    action: str,
    entity: str,
    entity_id: str,
    details: dict[str, Any] | None = None,
    session: Session | None = None,
) -> None:
    """Who did what to which record. Never pass email bodies or addresses in details."""
    await db.audit_log.insert_one(
        {
            "at": utc_now(),
            "actor": actor,
            "action": action,
            "entity": entity,
            "entity_id": entity_id,
            "details": details or {},
        },
        session=session,
    )
