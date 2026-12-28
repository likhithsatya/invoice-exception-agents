import pytest
from fastapi.testclient import TestClient

from desk.api import create_app
from desk.brains import RuleBrain


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, RuleBrain())) as client:
        yield client


def test_full_case(client):
    invoice = next(i for i in client.get("/invoices").json() if i["status"] == "open")["id"]
    assert client.post(f"/invoices/{invoice}/investigate").json()["waiting"] is True
    body = {"action": "approve", "person": "Likhith", "reason": ""}
    assert client.post(f"/invoices/{invoice}/decision", json=body).status_code == 200
    detail = client.get(f"/invoices/{invoice}").json()
    assert detail["decision"]["person"] == "Likhith" and detail["events"]
    assert detail["invoice"]["bank_account"].startswith("ends ")
    assert client.post(f"/invoices/{invoice}/decision", json=body).status_code == 409


def test_errors(client, monkeypatch):
    assert client.get("/invoices/NOPE").status_code == 404
    assert client.post("/invoices/NOPE/investigate").status_code == 404
    assert client.post("/invoices/INV-0001/decision", json={"action": "approve"}).status_code == 422
    monkeypatch.setenv("DESK_API_KEY", "k")
    assert client.get("/invoices").status_code == 401
    assert client.get("/invoices", headers={"X-API-Key": "k"}).status_code == 200


def test_page_loads(client):
    assert "Invoice Exception Desk" in client.get("/").text
