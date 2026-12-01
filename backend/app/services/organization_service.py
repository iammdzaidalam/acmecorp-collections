from dataclasses import replace

from app.core.config import Settings
from app.domain.models import Organization
from app.repositories import organization as organization_repo
from app.repositories.database import Database


async def get_organization(db: Database, settings: Settings) -> Organization:
    """The seeded organization, with the accounts email taken from ORG_EMAIL when it is set."""
    organization = await organization_repo.get(db)
    if settings.org_email:
        return replace(organization, accounts_email=settings.org_email)
    return organization
