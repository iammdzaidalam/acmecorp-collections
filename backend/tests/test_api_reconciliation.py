"""Upload -> suggestions -> approve, against the real app and database."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

API = "/api/v1"
SAMPLE = Path(__file__).resolve().parents[2] / "data" / "bank_statement_sample.csv"
Row = dict[str, Any]


def upload(client: TestClient, content: bytes, name: str = "statement.csv") -> Any:
    return client.post(
        f"{API}/reconciliation/statements", files={"file": (name, content, "text/csv")}
    )


@pytest.fixture(scope="module")
def statement_id(client: TestClient) -> str:
    response = upload(client, SAMPLE.read_bytes())
    assert response.status_code == 200
    statement_id: str = response.json()["id"]
    return statement_id


def rows(client: TestClient, statement_id: str) -> dict[int, Row]:
    body = client.get(f"{API}/reconciliation/statements/{statement_id}").json()
    return {row["line_no"]: row for row in body["rows"]}


def approve(client: TestClient, row: Row, allocations: list[dict[str, Any]] | None = None) -> Any:
    if allocations is None:
        allocations = [
            {k: a[k] for k in ("invoice_number", "amount", "shortfall_action")}
            for a in row["suggestion"]["allocations"]
        ]
    return client.post(
        f"{API}/reconciliation/rows/{row['id']}/approve", json={"allocations": allocations}
    )


def invoice(client: TestClient, number: str) -> Row:
    body: Row = client.get(f"{API}/invoices/{number}").json()
    return body


def test_upload_rejects_bad_files(client: TestClient) -> None:
    assert upload(client, b"a,b,c\n1,2,3\n").status_code == 422
    assert upload(client, SAMPLE.read_bytes(), "statement.exe").status_code == 422
    assert upload(client, b"x" * 1_000_001).status_code == 422
    bad_amount = b"txn_date,narration,reference,credit,debit,currency\n2026-09-05,X,1,abc,,INR\n"
    response = upload(client, bad_amount)
    assert response.status_code == 422 and "row 1" in response.json()["detail"].lower()


def test_suggestions_on_the_sample(client: TestClient, statement_id: str) -> None:
    by_line = rows(client, statement_id)
    assert len(by_line) == 14

    brightline = by_line[6]
    assert brightline["state"] == "pending" and brightline["kind"] == "full"
    assert brightline["suggestion"]["allocations"][0]["invoice_number"] == "INV-1002"
    assert brightline["suggestion"]["score"] >= 95 and brightline["suggestion"]["band"] == "strong"

    assert by_line[13]["suggestion"] is None and "not recognised" in by_line[13]["reason"]
    assert by_line[12]["suggestion"] is None and "INV-1017" in by_line[12]["reason"]
    assert by_line[8]["state"] == "ignored" and by_line[8]["kind"] == "debit"
    assert by_line[14]["kind"] == "non_customer" and by_line[14]["suggestion"] is None


def test_nothing_is_applied_before_approval(client: TestClient, statement_id: str) -> None:
    assert invoice(client, "INV-1002")["balance_due"] == "236000.00"
    assert client.get(f"{API}/reconciliation/statements").json()[0]["pending_count"] == 12


def test_approval_pays_the_invoice_and_stops_the_chasing(
    client: TestClient, statement_id: str
) -> None:
    def chased() -> set[str]:
        previews = client.post(f"{API}/collections/reminders/preview").json()["customers"]
        return {i["invoice_number"] for p in previews for i in p["invoices"]}

    assert "INV-1002" in chased()
    row = rows(client, statement_id)[6]
    approved = approve(client, row)
    assert approved.status_code == 200 and approved.json()["state"] == "approved"

    paid = invoice(client, "INV-1002")
    assert paid["status"] == "paid" and paid["balance_due"] == "0.00"
    assert paid["amount_paid"] == "236000.00" and paid["is_overdue"] is False
    assert "INV-1002" not in chased()
    assert client.get(f"{API}/customers/C001").json()["overdue_count"] == 0

    assert approve(client, row).status_code == 409  # a row is applied once


def test_tds_close(client: TestClient, statement_id: str) -> None:
    row = rows(client, statement_id)[3]
    allocation = row["suggestion"]["allocations"][0]
    assert row["kind"] == "tds" and allocation["shortfall_action"] == "close_tds"
    assert allocation["shortfall"] == "30000.00"
    assert approve(client, row).status_code == 200

    closed = invoice(client, "INV-1007")
    assert closed["status"] == "paid" and closed["balance_due"] == "0.00"
    assert closed["amount_paid"] == "324000.00"  # cash only
    assert closed["tds_deducted"] == "30000.00"


def test_partial_payment_leaves_the_balance_open(client: TestClient, statement_id: str) -> None:
    row = rows(client, statement_id)[2]
    allocation = row["suggestion"]["allocations"][0]
    assert row["kind"] == "partial" and allocation["shortfall_action"] == "leave_open"

    no_choice = [{"invoice_number": "INV-1013", "amount": "200000.00"}]
    assert approve(client, row, no_choice).status_code == 422  # the person must choose
    assert approve(client, row).status_code == 200

    still_open = invoice(client, "INV-1013")
    assert still_open["status"] == "sent" and still_open["balance_due"] == "272000.00"
    assert still_open["is_overdue"] is True


def test_one_payment_split_across_three_invoices(client: TestClient, statement_id: str) -> None:
    row = rows(client, statement_id)[10]
    numbers = [a["invoice_number"] for a in row["suggestion"]["allocations"]]
    assert row["kind"] == "multi" and numbers == ["INV-1010", "INV-1011", "INV-1012"]
    approved = approve(client, row).json()
    assert len(approved["applied"]) == 3
    for number in numbers:
        assert invoice(client, number)["status"] == "paid"


def test_manual_choice_is_checked(client: TestClient, statement_id: str) -> None:
    sharma = rows(client, statement_id)[12]
    url = f"{API}/reconciliation/rows/{sharma['id']}"
    candidates = client.get(f"{url}/candidates").json()
    assert candidates[0]["invoice_number"] == "INV-1017"  # the exact-amount invoice comes first
    assert all(c["invoice_number"] not in ("INV-1006", "INV-1019") for c in candidates)  # drafts

    def refused(allocations: list[dict[str, Any]]) -> bool:
        return bool(approve(client, sharma, allocations).status_code == 422)

    full = {"invoice_number": "INV-1017", "amount": "88500.00"}
    assert refused([{**full, "amount": "88500.01"}])  # more than the receipt
    assert refused([{"invoice_number": "INV-1021", "amount": "100.00"}])  # USD invoice, INR receipt
    assert refused([{"invoice_number": "INV-1006", "amount": "100.00"}])  # draft
    assert refused([{"invoice_number": "INV-1018", "amount": "88500.00"}])  # above its balance
    assert refused([full, full])  # same invoice twice
    # Far more than the TDS on the invoice cannot be written off as TDS.
    assert refused(
        [{"invoice_number": "INV-1017", "amount": "1.00", "shortfall_action": "close_tds"}]
    )
    assert invoice(client, "INV-1017")["balance_due"] == "88500.00"  # nothing leaked through

    assert approve(client, sharma, [full]).status_code == 200
    assert invoice(client, "INV-1017")["status"] == "paid"


def test_reject(client: TestClient, statement_id: str) -> None:
    maple = rows(client, statement_id)[13]
    url = f"{API}/reconciliation/rows/{maple['id']}/reject"
    assert client.post(url).json()["state"] == "rejected"
    assert client.post(url).status_code == 409


def test_reupload_does_not_apply_twice(client: TestClient, statement_id: str) -> None:
    again = upload(client, SAMPLE.read_bytes()).json()
    by_line = {row["line_no"]: row for row in again["rows"]}
    assert by_line[6]["kind"] == "duplicate" and by_line[6]["state"] == "ignored"
    assert (
        approve(
            client,
            by_line[6],
            [{"invoice_number": "INV-1003", "amount": "1.00", "shortfall_action": "leave_open"}],
        ).status_code
        == 409
    )
    assert by_line[1]["state"] == "pending"  # not yet applied, so still reviewable

    # Pending in both uploads: whichever is approved first wins, the other is refused.
    assert approve(client, by_line[1]).status_code == 200
    other = [{"invoice_number": "INV-1005", "amount": "1.00", "shortfall_action": "leave_open"}]
    assert approve(client, rows(client, statement_id)[1], other).status_code == 409
    assert invoice(client, "INV-1005")["balance_due"] == "59000.00"


def test_rows_that_cannot_be_receipts_are_kept_and_explained(client: TestClient) -> None:
    content = (
        b"Txn_Date,Narration,Reference,Credit,Debit,Currency,Balance\n"
        b"2026-09-01,OPENING BALANCE,,,,INR,100.00\n"
        b"2026-09-03,SWIFT CR GULF TRADING,N2,500.00,,AED,600.00\n"
        b"2026-10-15,NEFT CR-BRIGHTLINE LOGISTICS PVT LTD INV-1002,N3,236000.00,,inr,236600.00\n"
    )
    response = upload(client, content)
    assert response.status_code == 200, response.text
    opening, foreign, receipt = response.json()["rows"]
    assert (opening["state"], opening["reason"]) == ("ignored", "No amount on this line")
    assert (foreign["state"], foreign["reason"]) == ("ignored", "AcmeCorp does not bill in AED")
    assert (receipt["state"], receipt["currency"]) == ("pending", "INR")
