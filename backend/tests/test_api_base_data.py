from fastapi.testclient import TestClient

from app.core.security import token_is_valid

API = "/api/v1"


def test_routes_need_a_token(client: TestClient) -> None:
    assert client.get(f"{API}/invoices", headers={"Authorization": ""}).status_code == 401
    assert (
        client.get(f"{API}/invoices", headers={"Authorization": "Bearer 99.x"}).status_code == 401
    )
    assert client.get(f"{API}/health", headers={"Authorization": ""}).status_code == 200


def test_malformed_tokens_are_refused_not_crashed_on() -> None:
    for token in ("².abc", "9999999999.é", "", ".", "9999999999"):
        assert not token_is_valid(token)


def test_wrong_password_is_rejected(client: TestClient) -> None:
    assert client.post(f"{API}/auth/login", json={"password": "nope"}).status_code == 401


def test_organization(client: TestClient) -> None:
    body = client.get(f"{API}/organization").json()
    assert body["name"] == "AcmeCorp"
    assert body["bank_details"]["ifsc"] == "EXMP0000142"
    assert "tds" in body["policies"]


def test_customers_carry_balances(client: TestClient) -> None:
    customers = {c["customer_id"]: c for c in client.get(f"{API}/customers").json()}
    assert len(customers) == 9
    kestrel = customers["C002"]
    assert kestrel["open_balance"] == "118000.00"  # the draft INV-1006 is not owed
    assert kestrel["open_invoice_count"] == 2
    assert kestrel["overdue_count"] == 2
    assert kestrel["email_is_placeholder"] is True
    assert customers["C007"]["open_balance"] == "21300.00"  # INV-1023 counts at its balance


def test_overdue_is_computed(client: TestClient) -> None:
    invoices = client.get(f"{API}/invoices").json()
    assert len(invoices) == 27
    assert sum(i["is_overdue"] for i in invoices) == 17
    assert len(client.get(f"{API}/invoices", params={"overdue": True}).json()) == 17
    by_number = {i["invoice_number"]: i for i in invoices}
    assert by_number["INV-1006"]["is_overdue"] is False  # draft
    assert by_number["INV-1001"]["is_overdue"] is False  # paid
    assert by_number["INV-1003"]["is_overdue"] is False  # not yet due
    assert by_number["INV-1023"]["balance_due"] == "4000.00"
    assert by_number["INV-1004"]["days_overdue"] == 73


def test_invoice_filters_and_validation(client: TestClient) -> None:
    assert len(client.get(f"{API}/invoices", params={"customer_id": "C002"}).json()) == 4
    assert len(client.get(f"{API}/invoices", params={"status": "draft"}).json()) == 2
    assert client.get(f"{API}/invoices", params={"status": "bogus"}).status_code == 422
    assert client.get(f"{API}/invoices", params={"customer_id": "{'$ne': 1}"}).status_code == 422
    assert client.get(f"{API}/invoices/INV-9999").status_code == 404
    assert client.get(f"{API}/invoices/nope").status_code == 422


def test_email_edit(client: TestClient) -> None:
    url = f"{API}/customers/C002"
    updated = client.patch(url, json={"contact_email": "Arjun.Test@Gmail.com"}).json()
    assert updated["contact_email"] == "arjun.test@gmail.com"
    assert updated["email_is_placeholder"] is False

    assert client.patch(url, json={"contact_email": "not-an-email"}).status_code == 422
    assert client.patch(url, json={"contact_email": "a@b.co", "name": "x"}).status_code == 422
    assert client.patch(url, json={"contact_email": {"$ne": ""}}).status_code == 422
    assert client.patch(url, json={"contact_email": "customer1@example.com"}).status_code == 409
    assert (
        client.patch(f"{API}/customers/C999", json={"contact_email": "a@b.co"}).status_code == 404
    )


def test_reset_can_keep_or_restore_emails(client: TestClient) -> None:
    client.patch(f"{API}/customers/C003", json={"contact_email": "farah@gmail.com"})

    client.post(f"{API}/admin/reset", json={"keep_emails": True})
    assert client.get(f"{API}/customers/C003").json()["contact_email"] == "farah@gmail.com"

    # A kept address that equals another customer's seed address must not break the reset.
    client.patch(f"{API}/customers/C004", json={"contact_email": "moved@gmail.com"})
    client.patch(f"{API}/customers/C003", json={"contact_email": "customer4@example.com"})
    assert client.post(f"{API}/admin/reset", json={"keep_emails": True}).status_code == 200
    assert client.get(f"{API}/customers/C003").json()["contact_email"] == "customer4@example.com"
    assert client.get(f"{API}/customers/C004").json()["contact_email"] == "moved@gmail.com"

    client.post(f"{API}/admin/reset", json={"keep_emails": False})
    assert client.get(f"{API}/customers/C003").json()["contact_email"] == "customer3@example.com"
