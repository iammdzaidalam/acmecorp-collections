"""Shared fixtures: the seed data as domain objects, loaded straight from /data."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.domain.models import Customer, Invoice, Organization
from app.services import seed_service

DATA_DIR = Path(__file__).resolve().parents[2] / "data"

# API tests run against a throwaway database with no mail and no LLM key.
os.environ.update(
    MONGODB_DB="acme_test",
    ADMIN_PASSWORD="test-password",
    LLM_PROVIDERS="fake",
    APP_TODAY="2026-12-01",
    ORG_EMAIL="",
    SMTP_USER="",
    IMAP_USER="",
)


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    """Signed in, with freshly reset data. One app (and event loop) per test module."""
    from app.main import create_app

    with TestClient(create_app()) as test_client:
        token = test_client.post("/api/v1/auth/login", json={"password": "test-password"})
        test_client.headers["Authorization"] = f"Bearer {token.json()['token']}"
        test_client.post("/api/v1/admin/reset", json={"keep_emails": False})
        yield test_client


@pytest.fixture(scope="session")
def invoices() -> list[Invoice]:
    return seed_service.load_invoices(DATA_DIR)


@pytest.fixture(scope="session")
def customers() -> list[Customer]:
    return seed_service.load_customers(DATA_DIR)


@pytest.fixture(scope="session")
def organization() -> Organization:
    return seed_service.load_organization(DATA_DIR)
