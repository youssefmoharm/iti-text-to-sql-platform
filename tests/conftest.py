import os

os.environ["DATABASE_URL"] = "sqlite:///./test_platform.db"
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-with-at-least-32-characters"
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_MODEL"] = ""
os.environ["EMBEDDING_BASE_URL"] = ""
os.environ["EMBEDDING_MODEL"] = ""
os.environ["DEMO_MODE"] = "false"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Tenant, User
from app.security import hash_password


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def admin_user(db):
    tenant = Tenant(name="Demo Tenant", code="demo")
    other = Tenant(name="Other Tenant", code="other")
    db.add_all([tenant, other])
    db.flush()
    user = User(
        tenant_id=tenant.id,
        email="admin@example.com",
        full_name="Tenant Admin",
        password_hash=hash_password("ChangeMe123!"),
        is_tenant_admin=True,
    )
    other_user = User(
        tenant_id=other.id,
        email="other@example.com",
        full_name="Other Admin",
        password_hash=hash_password("ChangeMe123!"),
        is_tenant_admin=True,
    )
    db.add_all([user, other_user])
    db.commit()
    return user


@pytest.fixture
def auth_headers(client, admin_user):
    response = client.post(
        "/api/auth/login",
        json={"tenant_code": "demo", "email": "admin@example.com", "password": "ChangeMe123!"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def other_headers(client, admin_user):
    response = client.post(
        "/api/auth/login",
        json={"tenant_code": "other", "email": "other@example.com", "password": "ChangeMe123!"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def user_id_by_email(db, email):
    return db.scalar(select(User.id).where(User.email == email))
