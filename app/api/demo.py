"""Public demo support.

When ``DEMO_MODE=true`` the API exposes ``POST /api/demo/session``. The first call
bootstraps a demo tenant idempotently: it registers the configured read-only business
database, synchronizes its schema, grants a viewer account column-level permissions with a
mandatory ``tenant_code`` row filter and e-mail masking, and indexes the sample documents.
Visitors receive short-lived tokens for that viewer, so they exercise exactly the same
authentication, permission, SQL-validation and citation paths as a real tenant user.

The viewer cannot reach administrator endpoints, so a public visitor can never register a
database connection (no SSRF) or change permissions. Write endpoints that a normal user may
call (uploads, knowledge bases) are blocked for the viewer by :func:`block_demo_viewer`.
"""
import hashlib
import secrets
import threading
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import (
    ColumnPermission, Conversation, DatabaseColumn, DatabaseConnection, DatabaseTable, File,
    KnowledgeBase, RefreshToken, TablePermission, Tenant, User,
)
from app.security import access_token, current_user, encrypt, hash_password, refresh_token

cfg = get_settings()
router = APIRouter(prefix="/api/demo", tags=["demo"])

CONNECTION_NAME = "Demo business database"
KNOWLEDGE_BASE_NAME = "Demo documents"
MASKED_COLUMNS = {"email": "partial"}
SUGGESTIONS = [
    {"mode": "database", "text": "total invoice value"},
    {"mode": "database", "text": "top 3 customers by invoice value"},
    {"mode": "database", "text": "total invoice value by country"},
    {"mode": "database", "text": "how many paid invoices"},
    {"mode": "database", "text": "average order amount by status"},
    {"mode": "database", "text": "show customers"},
    {"mode": "document", "text": "approved contract value in the uploaded contract"},
    {"mode": "document", "text": "standard payment terms in the credit policy"},
    {"mode": "hybrid", "text": "which invoices are overdue and what does the credit policy document say about overdue invoices"},
    {"mode": "hybrid", "text": "compare total invoice value with the approved value in the contract"},
]

_bootstrapped: dict | None = None
_lock = threading.Lock()


def is_demo_viewer(user: User) -> bool:
    return cfg.demo_mode and user.email == cfg.demo_viewer_email


def block_demo_viewer(user: User = Depends(current_user)) -> User:
    """Dependency for write endpoints that the public demo viewer must not use."""
    if is_demo_viewer(user):
        raise HTTPException(403, "This action is disabled in the public demo")
    return user


class RateLimiter:
    """Small in-process sliding-window limiter, keyed by client IP."""

    def __init__(self, limit: int, window_seconds: int = 60):
        self.limit, self.window, self.hits = limit, window_seconds, defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self.hits[key]
            while hits and now - hits[0] > self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                raise HTTPException(429, "Too many requests. Please wait a minute and try again.")
            hits.append(now)


limiter = RateLimiter(cfg.demo_chat_limit_per_minute)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    return forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")


def demo_rate_limit(request: Request) -> None:
    if cfg.demo_mode:
        limiter.check(client_ip(request))


def _get_or_create_tenant(db: Session) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.code == cfg.demo_tenant_code))
    if not tenant:
        tenant = Tenant(name="Demo Company", code=cfg.demo_tenant_code)
        db.add(tenant)
        db.flush()
    return tenant


def _get_or_create_viewer(db: Session, tenant: Tenant) -> User:
    user = db.scalar(select(User).where(User.tenant_id == tenant.id, User.email == cfg.demo_viewer_email))
    if not user:
        # The password is random and never shown: the viewer is only reachable via demo tokens.
        user = User(tenant_id=tenant.id, email=cfg.demo_viewer_email, full_name="Demo Visitor",
                    password_hash=hash_password(secrets.token_urlsafe(32)), is_tenant_admin=False)
        db.add(user)
        db.flush()
    return user


def _get_or_create_connection(db: Session, tenant: Tenant, viewer: User) -> DatabaseConnection:
    from app.api.routes import sync_connection_schema

    conn = db.scalar(select(DatabaseConnection).where(DatabaseConnection.tenant_id == tenant.id,
                                                      DatabaseConnection.name == CONNECTION_NAME))
    if conn and conn.schema_sync_status == "completed":
        return conn
    if not cfg.demo_source_host or not cfg.demo_source_password:
        raise HTTPException(503, "The demo database is not configured")
    if not conn:
        conn = DatabaseConnection(
            tenant_id=tenant.id, created_by=viewer.id, name=CONNECTION_NAME, database_type="postgresql",
            host=cfg.demo_source_host, port=cfg.demo_source_port, database_name=cfg.demo_source_database,
            username=cfg.demo_source_username, encrypted_password=encrypt(cfg.demo_source_password),
            ssl_enabled=cfg.demo_source_ssl, connection_options={"schemas": cfg.demo_source_schemas},
        )
        db.add(conn)
        db.flush()
    sync_connection_schema(db, conn)
    conn.status = "active"
    return conn


def _grant_viewer(db: Session, tenant: Tenant, viewer: User, conn: DatabaseConnection) -> None:
    for table in db.scalars(select(DatabaseTable).where(DatabaseTable.connection_id == conn.id)):
        if db.scalar(select(TablePermission).where(TablePermission.table_id == table.id,
                                                   TablePermission.user_id == viewer.id)):
            continue
        columns = list(db.scalars(select(DatabaseColumn).where(DatabaseColumn.table_id == table.id)))
        names = {c.column_name for c in columns}
        permission = TablePermission(
            tenant_id=tenant.id, user_id=viewer.id, connection_id=conn.id, table_id=table.id, can_read=True,
            row_filter={"tenant_code": cfg.demo_tenant_code} if "tenant_code" in names else {},
        )
        db.add(permission)
        db.flush()
        for column in columns:
            db.add(ColumnPermission(table_permission_id=permission.id, column_id=column.id, can_read=True,
                                    can_filter=True, can_aggregate=True,
                                    mask_type=MASKED_COLUMNS.get(column.column_name)))


def _get_or_create_documents(db: Session, tenant: Tenant, viewer: User) -> KnowledgeBase:
    from app.api.routes import process_file
    from app.services.storage import save_bytes

    kb = db.scalar(select(KnowledgeBase).where(KnowledgeBase.tenant_id == tenant.id,
                                               KnowledgeBase.name == KNOWLEDGE_BASE_NAME))
    if not kb:
        kb = KnowledgeBase(tenant_id=tenant.id, created_by=viewer.id, name=KNOWLEDGE_BASE_NAME,
                           description="Sample contract, credit policy and revenue forecast",
                           embedding_model=cfg.embedding_model or "local-hash",
                           chunking_config={"size": 120, "overlap": 30})
        db.add(kb)
        db.flush()
    directory = Path(cfg.demo_documents_directory)
    if not directory.is_absolute():
        directory = Path(__file__).resolve().parents[2] / directory
    mime = {".txt": "text/plain", ".csv": "text/csv"}
    for path in sorted(directory.glob("*")):
        if path.suffix.lower() not in mime:
            continue
        data = path.read_bytes()
        checksum = hashlib.sha256(data).hexdigest()
        existing = db.scalar(select(File).where(File.knowledge_base_id == kb.id, File.checksum == checksum))
        if existing and existing.processing_status == "completed":
            continue
        if not existing:
            name = f"{checksum[:16]}{path.suffix.lower()}"
            existing = File(tenant_id=tenant.id, knowledge_base_id=kb.id, uploaded_by=viewer.id,
                            original_name=path.name, stored_name=name, storage_path=save_bytes(tenant.id, name, data),
                            mime_type=mime[path.suffix.lower()], extension=path.suffix.lower(),
                            file_size_bytes=len(data), checksum=checksum)
            db.add(existing)
            db.flush()
        process_file(db, existing)
    return kb


def ensure_demo(db: Session) -> dict:
    """Create (once) everything the public demo needs and return the ids it uses."""
    global _bootstrapped
    if _bootstrapped:
        return _bootstrapped
    with _lock:
        if _bootstrapped:
            return _bootstrapped
        if db.bind.dialect.name == "postgresql":
            # Serialize concurrent cold starts across serverless instances.
            db.execute(text("SELECT pg_advisory_xact_lock(724113)"))
        tenant = _get_or_create_tenant(db)
        viewer = _get_or_create_viewer(db, tenant)
        conn = _get_or_create_connection(db, tenant, viewer)
        _grant_viewer(db, tenant, viewer, conn)
        kb = _get_or_create_documents(db, tenant, viewer)
        db.commit()
        _bootstrapped = {"tenant_id": tenant.id, "viewer_id": viewer.id, "connection_id": conn.id,
                         "knowledge_base_id": kb.id}
        return _bootstrapped


@router.post("/session")
def demo_session(request: Request, db: Session = Depends(get_db)):
    """Sign the visitor in as the demo viewer and open a fresh conversation."""
    if not cfg.demo_mode:
        raise HTTPException(404, "Not found")
    demo_rate_limit(request)
    ids = ensure_demo(db)
    viewer = db.get(User, ids["viewer_id"])
    access, refresh = access_token(viewer), refresh_token(viewer)
    db.add(RefreshToken(user_id=viewer.id, token_hash=hashlib.sha256(refresh.encode()).hexdigest()))
    conversation = Conversation(tenant_id=viewer.tenant_id, user_id=viewer.id, title="Public demo",
                                active_connection_ids=[ids["connection_id"]],
                                active_knowledge_base_ids=[ids["knowledge_base_id"]])
    db.add(conversation)
    db.commit()
    return {"access_token": access, "refresh_token": refresh, "token_type": "bearer",
            "conversation_id": conversation.id, "database_connection_ids": [ids["connection_id"]],
            "knowledge_base_ids": [ids["knowledge_base_id"]], "suggestions": SUGGESTIONS,
            **engine_info()}


def engine_info():
    configured = bool(cfg.llm_base_url and cfg.llm_model)
    return {"llm": "configured" if configured else "rule-based", "llm_model": cfg.llm_model if configured else None}


@router.get("/info")
def demo_info():
    """Lets the frontend decide whether to show the one-click demo button."""
    return {"demo_mode": cfg.demo_mode, "suggestions": SUGGESTIONS if cfg.demo_mode else [], **engine_info()}
