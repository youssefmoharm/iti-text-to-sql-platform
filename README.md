# Multi-Tenant Text-to-SQL and Document Chat Platform

[![CI](https://github.com/youssefmoharm/iti-text-to-sql-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/youssefmoharm/iti-text-to-sql-platform/actions/workflows/ci.yml)

A secure FastAPI backend that connects to tenant-owned PostgreSQL databases at runtime, discovers schemas, generates and validates read-only SQL, indexes uploaded documents, and answers database, document, or hybrid questions with traceable citations.

## Architecture

```mermaid
flowchart TD
  Client --> API[FastAPI API]
  API --> Auth[JWT + tenant context]
  API --> Orchestrator[Chat orchestrator]
  Orchestrator --> DB[Permission-filtered DB agent]
  DB --> Generator[SQL generator]
  Generator --> Validator[SQLGlot validator + row filters]
  Validator --> Customer[(Live customer PostgreSQL)]
  Orchestrator --> RAG[Document RAG]
  RAG --> Vector[(pgvector chunks)]
  RAG --> Files[(Upload storage)]
  Orchestrator --> Platform[(Platform PostgreSQL)]
  Platform --> Audit[Messages, citations, SQL traces, audits]
```

The platform database stores identities, encrypted connection metadata, cached schemas, permissions, document chunks, conversations, citations, executions, and audits. Customer business rows remain in customer databases.

## Implemented capabilities

- Tenant-scoped JWT authentication, rotating refresh tokens, Argon2 password hashes, and tenant-admin checks.
- Runtime PostgreSQL connection CRUD, Fernet credential encryption, safe response schemas, connection testing, and metadata synchronization.
- User/role table permissions, column permissions, sensitive-column exclusion, masking metadata, and backend-owned row filters.
- SQL generation through an OpenAI-compatible endpoint or a deterministic development fallback.
- Strict JSON LLM output for SQL, malformed-output rejection, and provider-token SSE streaming.
- SQLGlot AST validation: one statement, SELECT-only, no comments, no system schemas, permission checks, enforced row filters and limits.
- Read-only source transactions, statement timeouts, result limits, execution records, and database citations.
- PDF, DOCX, XLSX, CSV, and TXT upload, safe random paths, size/type checks, checksums, parsing, overlapping chunks, and processing states.
- pgvector cosine retrieval in PostgreSQL and deterministic local hash embeddings for development/testing.
- OpenAI-compatible embedding endpoints with dimension validation, plus local deterministic embeddings for offline tests.
- Optional Celery/Redis ingestion, MinIO/S3 object storage, Prometheus metrics, Grafana, readiness checks, and JSON logs.
- General, database, document, hybrid, and clarification-ready routing; grounded answers, conversations, citations, audit logs, and SSE streaming.
- OpenAPI at `/docs` and ReDoc at `/redoc`.

## Quick start with Docker

1. Copy `.env.example` to `.env`.
2. Generate secrets. A Fernet key can be generated with:

   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

3. Set `JWT_SECRET` and `ENCRYPTION_KEY` in `.env`.
4. Start the stack:

   ```bash
   docker compose up --build
   ```

5. Seed an administrator:

   ```bash
   docker compose exec api python -m scripts.seed --tenant demo --email admin@example.com --password 'ChangeMe123!'
   ```

6. Open `http://localhost:8000/docs`.

## Complete demonstration

The repository includes a second PostgreSQL container with customers, invoices, orders, an unrelated tenant row, and a database-level read-only login. It also includes a contract and forecast under `demo/documents/`.

On Windows, the complete deterministic demonstration is:

```powershell
python scripts/setup_env.py
.\scripts\bootstrap_demo.ps1
```

This starts both databases and the API, seeds the platform administrator, synchronizes the business schema, creates column permissions and a mandatory `tenant_code = 'demo'` row filter, uploads the contract, and runs database, document, and hybrid questions. Machine-readable evidence is written to `demo/results.json`.

To use a local LLM instead of the deterministic fallback:

```powershell
python scripts/setup_env.py --force --ollama
.\scripts\bootstrap_demo.ps1 -LocalAI
```

The `local-ai` Compose profile starts Ollama and pulls `llama3.2:3b`. The first download can take several minutes. No paid API key is needed. For a hosted OpenAI-compatible provider, place its base URL, model, and key in `.env` instead.

Docker Desktop must be installed and running. If it is unavailable, `python -m pytest` still executes an end-to-end API test using a controlled source-database adapter, including real authentication, schema caching, document processing, all three chat modes, and citations.

## Local development

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
copy .env.example .env
python -m alembic upgrade head
python -m scripts.seed
python -m uvicorn app.main:app --reload
```

The default code configuration uses SQLite only as a convenient local/test fallback. Use the PostgreSQL URL from `.env.example` for the required production behavior and pgvector search.

## Optional LLM configuration

The service accepts any OpenAI-compatible Chat Completions endpoint:

```dotenv
LLM_BASE_URL=https://provider.example/v1
LLM_API_KEY=...
LLM_MODEL=...
```

Without these values, a deterministic fallback supports demonstrations and tests. It is intentionally basic and should not be treated as a production natural-language model.

Real semantic embeddings use an OpenAI-compatible embeddings endpoint:

```dotenv
EMBEDDING_BASE_URL=https://provider.example/v1
EMBEDDING_API_KEY=...
EMBEDDING_MODEL=...
EMBEDDING_DIMENSION=1024
```

The configured model must return exactly `EMBEDDING_DIMENSION` values. Reprocess documents after changing models.

## Production service profiles

Worker and object-storage infrastructure can be started with:

```bash
docker compose --profile production up --build -d
```

Set `PROCESS_UPLOADS_ASYNC=true` to enqueue ingestion. Set `STORAGE_BACKEND=s3`, `S3_ENDPOINT_URL=http://minio:9000`, and the S3 credentials to store originals in MinIO. Change the demonstration MinIO credentials before any non-local deployment.

Metrics and dashboards can be started with:

```bash
docker compose --profile observability up -d
```

- Readiness: `GET /ready`
- Prometheus metrics: `GET /metrics`
- Prometheus UI: `http://localhost:9090`
- Grafana UI: `http://localhost:3001`

## API workflow

### 1. Log in

```bash
curl -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" -d '{"tenant_code":"demo","email":"admin@example.com","password":"ChangeMe123!"}'
```

Use the returned access token as `Authorization: Bearer TOKEN`.

### 2. Register and test a source database

```json
POST /api/database-connections
{
  "name": "Business DB",
  "database_type": "postgresql",
  "host": "business-db",
  "port": 5432,
  "database_name": "business",
  "username": "chat_readonly",
  "password": "readonly_demo_password",
  "ssl_enabled": false
}
```

Then call:

```text
POST /api/database-connections/{id}/test
POST /api/database-connections/{id}/sync-schema
GET  /api/database-connections/{id}/tables
```

Normal chat credentials must be read-only at the PostgreSQL level. Application validation is defense in depth, not a replacement for database privileges.

### 3. Create permissions

`POST /api/permissions` accepts one `user_id` or `role_id`, a table ID, row filters, and column rules keyed by column ID. Non-admin users receive no schema unless an explicit readable permission exists.

### 4. Create a knowledge base and upload

```text
POST /api/knowledge-bases
POST /api/files/upload   (multipart: knowledge_base_id, file)
```

Uploads are processed immediately by default. When `PROCESS_UPLOADS_ASYNC=true` and the production profile is running, ingestion is queued through Celery and Redis without changing the API contract.

### 5. Create a conversation and chat

```json
POST /api/conversations
{
  "title": "Invoice and contract analysis",
  "database_connection_ids": ["connection-uuid"],
  "knowledge_base_ids": ["knowledge-base-uuid"]
}
```

```json
POST /api/chat
{
  "conversation_id": "conversation-uuid",
  "message": "Compare total invoice value with the uploaded contract value.",
  "database_connection_ids": ["connection-uuid"],
  "knowledge_base_ids": ["knowledge-base-uuid"]
}
```

Use `POST /api/chat/stream` for Server-Sent Events. Traceability endpoints are:

```text
GET /api/messages/{id}/citations
GET /api/messages/{id}/sql
```

## Migrations and tests

```bash
python -m alembic upgrade head
python -m pytest
```

The test suite covers login/refresh, tenant isolation, encryption, classification, retrieval, row-filter injection, limiting, and unsafe/unauthorized SQL rejection.

## Security design

1. Tenant identity comes only from the signed access token.
2. Resource lookups include the authenticated tenant.
3. Only permission-filtered schemas are sent to SQL generation.
4. SQL is parsed as an AST; keyword matching is not the security boundary.
5. The backend adds row filters after generation and before execution.
6. Source transactions are read-only and time/row limited.
7. Credentials are encrypted at rest and omitted from response models, logs, prompts, and errors.
8. Random stored filenames prevent traversal and unsafe filename reuse.
9. Answers are traced to query executions and/or document chunks.
10. Generic errors include request IDs without leaking stack traces.

## Production hardening

- Put TLS and a reverse proxy in front of the API.
- Use a managed secrets service instead of `.env` for encryption and API keys.
- Give every source connection a dedicated read-only database role.
- Move file processing to a worker queue and original objects to S3/MinIO.
- Add malware scanning, rate limiting, OpenTelemetry, Prometheus, retention policies, and backup/restore procedures.
- Replace local hash embeddings with a configured embedding provider while keeping dimensions consistent with `EMBEDDING_DIMENSION`.
- Add dialect adapters before enabling MySQL, SQL Server, or Oracle.

## Project layout

```text
app/
  api/routes.py       API endpoints and tenant-scoped workflows
  services/core.py    DB adapter, SQL security, parsing, retrieval, LLM adapter
  models.py           platform data model
  schemas.py          request/response contracts
  security.py         JWT, password hashing, encryption, auth dependencies
  database.py         SQLAlchemy engine and sessions
  main.py             FastAPI application and request safety
migrations/           Alembic migration environment and initial schema
scripts/seed.py       initial tenant/admin command
tests/                unit, integration, and security tests
```

## Known scope decisions

PostgreSQL is the fully implemented runtime database adapter. The interface and stored `database_type` allow more adapters later, but silently pretending that unimplemented dialects work would be unsafe. The SSE endpoint emits status events and answer deltas; configured providers can stream tokens through the same public event contract, while the deterministic fallback emits the completed grounded result as deltas.

## References

This implementation follows the supplied assignment specification and uses the public documentation of FastAPI, SQLAlchemy, Alembic, SQLGlot, PostgreSQL, pgvector, Pydantic, and the listed parser libraries. No third-party project implementation was copied.

## SQL guard hardening

The validator in `app/services/core.py` was tightened after a review (each case has a regression test in `tests/test_sql_security.py`):

- **Row filters are injected into every SELECT that reads a filtered table**, using that SELECT's alias. Previously the filter was appended to the outermost query only, so the first branch of a `UNION` returned other tenants' rows, and aliased joins or filtered subqueries produced invalid SQL.
- **Functions that execute SQL strings are blocked.** `query_to_xml('select ...')` and similar functions would run arbitrary SQL inside the database, bypassing table, column and row checks. Known-dangerous functions are denied and any function sqlglot does not recognise must be on a short allowlist.
- **Unqualified columns are resolved against the tables in the query**, not every permitted table, so `SELECT name FROM customers WHERE tenant_code = 'demo'` is no longer rejected as ambiguous just because another table also has `tenant_code`.
- **The default JWT secret is refused outside development.** It also derives the key that encrypts stored database passwords when `ENCRYPTION_KEY` is unset.

The database-level read-only login used by the demo remains the second line of defence.

