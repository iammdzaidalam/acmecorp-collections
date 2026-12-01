"""Restore the seed data: `uv run python -m scripts.seed`. Clears conversations and payments."""

import asyncio

from app.core.config import get_settings
from app.repositories import database
from app.services import seed_service


async def main() -> None:
    settings = get_settings()
    client, db = await database.connect(settings.mongodb_uri, settings.mongodb_db)
    await database.ensure_indexes(db)
    customers, invoices = await seed_service.reset(db, settings.data_dir, keep_emails=False)
    await client.close()
    print(f"Seeded {customers} customers and {invoices} invoices into '{settings.mongodb_db}'.")


if __name__ == "__main__":
    asyncio.run(main())
