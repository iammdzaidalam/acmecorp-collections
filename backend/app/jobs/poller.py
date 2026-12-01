"""Reads the inbox on a timer. The 'Check inbox now' button calls the same service function."""

import asyncio
import logging

from app.core.config import Settings
from app.core.errors import AppError
from app.repositories.database import Database
from app.services import collections_service

logger = logging.getLogger(__name__)


async def run(db: Database, settings: Settings) -> None:
    if not settings.mail_configured:
        logger.info("email is not configured; inbox polling is off")
        return
    while True:
        try:
            counts = await collections_service.check_inbox(db, settings)
            if counts.fetched:
                logger.info("inbox: %s", counts.model_dump())
        except AppError as exc:
            logger.warning("inbox poll failed: %s", exc.detail)
        except Exception:  # the loop must survive anything a single poll throws
            logger.exception("inbox poll crashed")
        await asyncio.sleep(settings.imap_poll_seconds)
