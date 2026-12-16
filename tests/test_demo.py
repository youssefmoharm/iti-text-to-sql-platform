"""Public demo mode: one-click sessions for a restricted, read-only viewer."""
import pytest

import app.api.demo as demo
import app.api.routes as routes

DISCOVERED = {
    "columns": [
        ("business", "invoices", "BASE TABLE", "id", "bigint", 1, "NO"),
        ("business", "invoices", "BASE TABLE", "tenant_code", "text", 2, "NO"),
        ("business", "invoices", "BASE TABLE", "invoice_value", "numeric", 3, "NO"),
        ("business", "customers", "BASE TABLE", "id", "bigint", 1, "NO"),
        ("business", "customers", "BASE TABLE", "tenant_code", "text", 2, "NO"),
        ("business", "customers", "BASE TABLE", "email", "text", 3, "NO"),
    ],
    "keys": [],
}


@pytest.fixture
def demo_enabled(monkeypatch):
    for key, value in {"demo_mode": True, "demo_source_host": "business-db", "demo_source_password": "pw",
                       "demo_source_schemas": ["business"]}.items():
        monkeypatch.setattr(demo.cfg, key, value)
    monkeypatch.setattr(demo, "_bootstrapped", None)
    monkeypatch.setattr(demo, "limiter", demo.RateLimiter(100))
    monkeypatch.setattr(routes, "discover", lambda connection: DISCOVERED)
    yield


def start(client):
    response = client.post("/api/demo/session")
    assert response.status_code == 200, response.text
    data = response.json()
    return data, {"Authorization": f"Bearer {data['access_token']}"}


def test_demo_is_hidden_when_disabled(client):
    assert client.post("/api/demo/session").status_code == 404
    assert client.get("/api/demo/info").json()["demo_mode"] is False


def test_demo_session_bootstraps_once_and_answers_with_row_filters(client, demo_enabled, monkeypatch):
    data, headers = start(client)
    again, _ = start(client)
    assert again["database_connection_ids"] == data["database_connection_ids"]
    assert again["conversation_id"] != data["conversation_id"]
    assert data["suggestions"]

    files = client.get("/api/files", headers=headers).json()
    assert {f["original_name"] for f in files} >= {"contract.txt", "credit-policy.txt"}
    assert all(f["processing_status"] == "completed" for f in files)

    seen = {}
    def fake_execute(connection, sql):
        seen["sql"] = sql
        return [{"email": "finance@example.com"}], 3
    monkeypatch.setattr(routes, "execute", fake_execute)
    answer = client.post("/api/chat", headers=headers,
                         json={"conversation_id": data["conversation_id"], "message": "Show customers"})
    assert answer.status_code == 200, answer.text
    payload = answer.json()
    assert "customers.tenant_code = 'demo'" in seen["sql"]
    assert payload["sql"]["rows"][0]["email"] == "fi***om"  # partial masking for the viewer
    assert payload["sql"]["row_filters"] == {"customers": {"tenant_code": "demo"}}


def test_demo_viewer_cannot_change_anything(client, demo_enabled):
    data, headers = start(client)
    assert client.post("/api/knowledge-bases", headers=headers, json={"name": "mine"}).status_code == 403
    assert client.post("/api/database-connections", headers=headers, json={
        "name": "x", "host": "internal", "database_name": "d", "username": "u", "password": "p"}).status_code == 403
    assert client.get("/api/users", headers=headers).status_code == 403
    assert client.get("/api/conversations", headers=headers).json() == []
    file_id = client.get("/api/files", headers=headers).json()[0]["id"]
    assert client.delete(f"/api/files/{file_id}", headers=headers).status_code == 403


def test_demo_chat_is_rate_limited(client, demo_enabled, monkeypatch):
    data, headers = start(client)
    monkeypatch.setattr(demo, "limiter", demo.RateLimiter(2))
    monkeypatch.setattr(routes, "execute", lambda connection, sql: ([{"count": 1}], 1))
    body = {"conversation_id": data["conversation_id"], "message": "How many invoices?"}
    codes = [client.post("/api/chat", headers=headers, json=body).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
