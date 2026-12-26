import io

from sqlalchemy import select

from app.models import DatabaseColumn, DatabaseTable, User
from app.security import decrypt


def create_connection(client, headers, monkeypatch):
    import app.api.routes as routes

    monkeypatch.setattr(routes, "test_connection", lambda connection: ("business", "chat_readonly"))
    monkeypatch.setattr(
        routes,
        "discover",
        lambda connection: {
            "columns": [
                ("public", "invoices", "BASE TABLE", "id", "bigint", 1, "NO"),
                ("public", "invoices", "BASE TABLE", "tenant_code", "text", 2, "NO"),
                ("public", "invoices", "BASE TABLE", "invoice_value", "numeric", 3, "NO"),
                ("public", "invoices", "BASE TABLE", "status", "text", 4, "NO"),
            ],
            "keys": [("public", "invoices", "id", "PRIMARY KEY", None, None, None)],
        },
    )
    response = client.post(
        "/api/database-connections",
        headers=headers,
        json={
            "name": "Business DB",
            "database_type": "postgresql",
            "host": "business-db",
            "port": 5432,
            "database_name": "business",
            "username": "chat_readonly",
            "password": "readonly_demo_password",
            "ssl_enabled": False,
        },
    )
    assert response.status_code == 200
    cid = response.json()["id"]
    assert client.post(f"/api/database-connections/{cid}/test", headers=headers).json()["ok"] is True
    sync = client.post(f"/api/database-connections/{cid}/sync-schema", headers=headers)
    assert sync.status_code == 200
    assert sync.json()["tables"] == 1
    return cid


def create_permission_for_current_user(client, headers, db, cid, aggregate=True, filter_=True):
    user_id = client.get("/api/auth/me", headers=headers).json()["id"]
    table = db.scalar(select(DatabaseTable).where(DatabaseTable.connection_id == cid))
    columns = list(db.scalars(select(DatabaseColumn).where(DatabaseColumn.table_id == table.id)))
    rules = {
        column.id: {
            "can_read": True,
            "can_filter": filter_,
            "can_aggregate": aggregate,
            "mask_type": "full" if column.column_name == "tenant_code" else None,
        }
        for column in columns
    }
    response = client.post(
        "/api/permissions",
        headers=headers,
        json={
            "user_id": user_id,
            "table_id": table.id,
            "can_read": True,
            "row_filter": {"tenant_code": "demo"},
            "columns": rules,
        },
    )
    assert response.status_code == 200


def test_health_login_me_refresh_and_encryption(client, auth_headers, db):
    assert client.get("/health").json()["status"] == "ok"
    me = client.get("/api/auth/me", headers=auth_headers)
    assert me.status_code == 200
    assert me.json()["tenant_id"]

    login = client.post(
        "/api/auth/login",
        json={"tenant_code": "demo", "email": "admin@example.com", "password": "ChangeMe123!"},
    )
    refresh = client.post("/api/auth/refresh", json={"refresh_token": login.json()["refresh_token"]})
    assert refresh.status_code == 200


def test_invalid_login_is_rejected(client, admin_user):
    response = client.post(
        "/api/auth/login",
        json={"tenant_code": "demo", "email": "admin@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_tenant_isolation_for_knowledge_bases(client, auth_headers, other_headers):
    response = client.post("/api/knowledge-bases", headers=auth_headers, json={"name": "Contracts"})
    assert response.status_code == 200
    assert len(client.get("/api/knowledge-bases", headers=auth_headers).json()) == 1
    assert client.get("/api/knowledge-bases", headers=other_headers).json() == []
    assert client.get(f"/api/knowledge-bases/{response.json()['id']}/files", headers=other_headers).status_code == 405


def test_unsupported_database_type_is_rejected(client, auth_headers):
    response = client.post(
        "/api/database-connections",
        headers=auth_headers,
        json={
            "name": "MySQL DB",
            "database_type": "mysql",
            "host": "db",
            "port": 3306,
            "database_name": "business",
            "username": "readonly",
            "password": "secret",
            "ssl_enabled": False,
        },
    )
    assert response.status_code == 422


def test_connection_testing_schema_discovery_and_secret_encryption(client, auth_headers, db, monkeypatch):
    cid = create_connection(client, auth_headers, monkeypatch)
    tables = client.get(f"/api/database-connections/{cid}/tables", headers=auth_headers)
    assert tables.status_code == 200
    assert tables.json()[0]["name"] == "invoices"

    from app.models import DatabaseConnection

    connection = db.get(DatabaseConnection, cid)
    assert connection.encrypted_password != "readonly_demo_password"
    assert decrypt(connection.encrypted_password) == "readonly_demo_password"


def test_unsupported_file_type_is_rejected(client, auth_headers):
    kb = client.post("/api/knowledge-bases", headers=auth_headers, json={"name": "Contracts"}).json()
    response = client.post(
        "/api/files/upload",
        headers=auth_headers,
        data={"knowledge_base_id": kb["id"]},
        files={"file": ("script.exe", io.BytesIO(b"bad"), "application/octet-stream")},
    )
    assert response.status_code == 415


def test_file_upload_document_chat_and_traceability(client, auth_headers):
    kb = client.post("/api/knowledge-bases", headers=auth_headers, json={"name": "Contracts"}).json()
    upload = client.post(
        "/api/files/upload",
        headers=auth_headers,
        data={"knowledge_base_id": kb["id"]},
        files={"file": ("contract.txt", io.BytesIO(b"Approved contract value is 9,000,000 EGP."), "text/plain")},
    )
    assert upload.status_code == 200
    assert upload.json()["chunks"] == 1

    conversation = client.post(
        "/api/conversations",
        headers=auth_headers,
        json={"title": "Doc chat", "knowledge_base_ids": [kb["id"]]},
    ).json()
    answer = client.post(
        "/api/chat",
        headers=auth_headers,
        json={
            "conversation_id": conversation["id"],
            "message": "What does the uploaded contract say?",
            "knowledge_base_ids": [kb["id"]],
        },
    )
    assert answer.status_code == 200
    payload = answer.json()
    assert payload["intent"] == "document"
    assert payload["citations"][0]["type"] == "document"
    assert client.get(f"/api/messages/{payload['message_id']}/citations", headers=auth_headers).json()


def test_database_and_hybrid_chat_with_permissions(client, auth_headers, db, monkeypatch):
    import app.api.routes as routes

    cid = create_connection(client, auth_headers, monkeypatch)
    create_permission_for_current_user(client, auth_headers, db, cid)
    kb = client.post("/api/knowledge-bases", headers=auth_headers, json={"name": "Contracts"}).json()
    client.post(
        "/api/files/upload",
        headers=auth_headers,
        data={"knowledge_base_id": kb["id"]},
        files={"file": ("contract.txt", io.BytesIO(b"Approved contract value is 9,000,000 EGP."), "text/plain")},
    )
    monkeypatch.setattr(routes, "execute", lambda connection, sql: ([{"total": 8400000.0}], 4))
    monkeypatch.setattr(
        routes,
        "generate_sql",
        lambda question, schema, description=None: ('SELECT SUM("invoice_value") AS total FROM invoices', "model"),
    )

    conversation = client.post(
        "/api/conversations",
        headers=auth_headers,
        json={"title": "Hybrid", "database_connection_ids": [cid], "knowledge_base_ids": [kb["id"]]},
    ).json()
    database = client.post(
        "/api/chat",
        headers=auth_headers,
        json={"conversation_id": conversation["id"], "message": "What is the total invoice value?", "database_connection_ids": [cid]},
    ).json()
    assert database["intent"] == "database"
    assert "tenant_code = 'demo'" in database["sql"]["query"]

    hybrid = client.post(
        "/api/chat",
        headers=auth_headers,
        json={
            "conversation_id": conversation["id"],
            "message": "Compare the total invoice value with the uploaded contract.",
            "database_connection_ids": [cid],
            "knowledge_base_ids": [kb["id"]],
        },
    ).json()
    assert hybrid["intent"] == "hybrid"
    assert {citation["type"] for citation in hybrid["citations"]} == {"database", "document"}
    assert client.get(f"/api/messages/{hybrid['message_id']}/sql", headers=auth_headers).json()


def test_chat_rejects_column_filter_permission_violation(client, auth_headers, db, monkeypatch):
    import app.api.routes as routes

    cid = create_connection(client, auth_headers, monkeypatch)
    create_permission_for_current_user(client, auth_headers, db, cid, filter_=False)
    monkeypatch.setattr(
        routes,
        "generate_sql",
        lambda question, schema, description=None: ('SELECT "status" FROM invoices WHERE "invoice_value" > 100', "model"),
    )
    conversation = client.post(
        "/api/conversations",
        headers=auth_headers,
        json={"title": "Denied", "database_connection_ids": [cid]},
    ).json()
    response = client.post(
        "/api/chat",
        headers=auth_headers,
        json={"conversation_id": conversation["id"], "message": "Filter by invoice value", "database_connection_ids": [cid]},
    )
    assert response.status_code == 400


def test_chat_survives_a_failing_model(client, auth_headers, db, monkeypatch):
    import httpx

    import app.api.routes as routes
    import app.services.core as core

    cid = create_connection(client, auth_headers, monkeypatch)
    create_permission_for_current_user(client, auth_headers, db, cid)
    monkeypatch.setattr(routes, "execute", lambda connection, sql: ([{"total": 8400000.0}], 4))
    monkeypatch.setattr(core.settings, "llm_base_url", "https://llm.invalid/v1")
    monkeypatch.setattr(core.settings, "llm_model", "test/model")

    def out_of_credit(*args, **kwargs):
        request = httpx.Request("POST", "https://llm.invalid/v1/chat/completions")
        return httpx.Response(402, request=request)

    monkeypatch.setattr(core.httpx, "post", out_of_credit)
    conversation = client.post(
        "/api/conversations",
        headers=auth_headers,
        json={"title": "No credit", "database_connection_ids": [cid]},
    ).json()
    response = client.post(
        "/api/chat",
        headers=auth_headers,
        json={"conversation_id": conversation["id"], "message": "What is the total invoice value?", "database_connection_ids": [cid]},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["model"] == "rule-based"
    assert payload["engine"] == {"sql": "rules", "answer": "rules"}
    assert "tenant_code = 'demo'" in payload["sql"]["query"]
    assert "8,400,000" in payload["answer"] or "8400000" in payload["answer"]
