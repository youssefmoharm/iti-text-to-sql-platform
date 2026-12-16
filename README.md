# Multi-Tenant Text-to-SQL and Document Chat Platform

[![CI](https://github.com/youssefmoharm/iti-text-to-sql-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/youssefmoharm/iti-text-to-sql-platform/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live%20demo-online-2563eb)](https://iti-text-to-sql-platform.vercel.app)

Ask a company's data questions in plain English. The platform connects to a tenant's own PostgreSQL database at runtime, writes a read-only SQL query, validates it against that user's permissions, runs it, searches the tenant's uploaded documents, and answers with the exact query, result rows and document passages it used.

**Live demo: [iti-text-to-sql-platform.vercel.app](https://iti-text-to-sql-platform.vercel.app)**. Click "Try the live demo" to sign in as a read-only visitor of a sample company. No account needed.

![Answer with validated SQL, injected row filters and result table](docs/screenshots/answer.png)

## What to try in the demo

| Question | What it shows |
| --- | --- |
| Top 3 customers by invoice value | A join and ranking, with the tenant row filter added to both tables |
| Total invoice value by country | Grouping that follows the `customer_id` foreign key |
| Show customers | Column masking: e-mail addresses are partially hidden for the visitor role |
| What are the standard payment terms in the credit policy? | Document search with a cited passage |
| Compare the total invoice value with the approved value in the uploaded contract | A hybrid answer that combines a SQL result with a contract clause |

The sample database also contains rows that belong to a different company. They never appear in any answer: the total invoice value is 15,295,000, not the 114,295,000 a query without the mandatory row filter would return.

<p align="center"><img src="docs/screenshots/welcome.png" width="68%" alt="Landing page with the question pipeline"> <img src="docs/screenshots/mobile.png" width="20%" alt="Mobile layout"></p>

## Tech stack

| Layer | Technology |
| --- | --- |
| API | Python 3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic |
| SQL safety | SQLGlot AST validation, row-filter injection, read-only transactions with timeouts |
| Retrieval | pgvector cosine search, PDF/DOCX/XLSX/CSV/TXT parsing |
| AI | Any OpenAI-compatible chat and embeddings endpoint, or a local Ollama model; a deterministic offline engine when none is configured |
| Security | JWT access and rotating refresh tokens, Argon2 passwords, Fernet-encrypted connection credentials, per-IP rate limits for the public demo |
| Frontend | Dependency-free HTML, CSS and JavaScript module, responsive and dark-mode aware |
| Infrastructure | Docker Compose (API, PostgreSQL + pgvector, Redis/Celery, MinIO, Prometheus, Grafana, Ollama), Vercel (live demo), Supabase PostgreSQL (live demo), GitHub Actions |

## Architecture

```mermaid
flowchart TD
  Client[Web frontend / API client] --> API[FastAPI API]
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

```bash
python scripts/setup_env.py        # writes .env with unique secrets and demo settings
docker compose up --build
```

Open `http://localhost:8000` and click "Try the live demo". The stack starts the API, the platform PostgreSQL with pgvector, and a sample business database with a read-only login. The interactive API reference is at `http://localhost:8000/docs`.

To manage connections and permissions yourself, seed a tenant administrator and sign in with the "Sign in to a workspace" form or through the API:

```bash
docker compose exec api python -m scripts.seed --tenant acme --email admin@example.com --password 'ChangeMe123!'
```

## Complete demonstration

The repository includes a second PostgreSQL container with customers, invoices, orders, an unrelated tenant row, and a database-level read-only login. It also includes a contract, a credit policy and a forecast under `demo/documents/`.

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

Without these values, a deterministic offline engine handles counts, totals, averages, minimum and maximum values, "by <column>" grouping that follows foreign keys, top-N rankings and status filters. It is what the public demo uses. Free-form questions need a configured model.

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
python -m pytest                                   # 42 unit, API and security tests
python scripts/smoke_demo.py http://localhost:8000 # end-to-end check of a running server
```

The test suite covers login/refresh, tenant isolation, encryption, classification, retrieval, row-filter injection through aliases, joins, subqueries and UNION branches, limiting, unsafe/unauthorized SQL rejection, the offline SQL engine, and the public demo's restrictions and rate limits.

GitHub Actions runs the suite on every push and pull request, and a second job migrates a real PostgreSQL + pgvector database laid out like the hosted demo and runs the smoke test against it.

## Deployment (live demo)

The public demo runs on Vercel's Python runtime with a free Supabase PostgreSQL database in Frankfurt:

- `app/main.py` is the Vercel entrypoint; `public/` is served from the CDN.
- One database holds two schemas: `platform` for the application's tables, owned by a `platform_app` role, and `business` for the sample company data, readable only by a `chat_readonly` role whose transactions are read-only. [`deploy/supabase-setup.sql`](deploy/supabase-setup.sql) creates both.
- `DEMO_MODE=true` exposes `POST /api/demo/session`. The first call creates the demo tenant, registers the business database, synchronizes its schema, grants the visitor role column permissions, a `tenant_code` row filter and e-mail masking, and indexes the sample documents. Visitors cannot reach administrator endpoints, so they cannot register a database (no SSRF) or change permissions, and uploads are disabled for them.
- `DATABASE_POOL=null` avoids holding idle connections between serverless invocations; prepared statements are disabled so the Supabase connection pooler works.

Environment variables used by the deployment (values are stored as encrypted Vercel settings, never in the repository):

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Platform database, `postgresql+psycopg://platform_app.<project>:<password>@<pooler-host>:5432/postgres?sslmode=require` |
| `JWT_SECRET`, `ENCRYPTION_KEY` | Token signing and credential encryption |
| `DEMO_MODE`, `DEMO_SOURCE_HOST`, `DEMO_SOURCE_PORT`, `DEMO_SOURCE_DATABASE`, `DEMO_SOURCE_USERNAME`, `DEMO_SOURCE_PASSWORD`, `DEMO_SOURCE_SSL`, `DEMO_SOURCE_SCHEMAS` | The read-only business database the demo queries |
| `DATABASE_POOL=null`, `UPLOAD_DIRECTORY=/tmp/uploads`, `ENVIRONMENT=production` | Serverless runtime settings |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` (optional) | Switch from the offline engine to a hosted model |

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
  api/demo.py         public demo bootstrap, visitor restrictions, rate limiting
  services/core.py    DB adapter, SQL security, offline SQL engine, parsing, retrieval, LLM adapter
  services/storage.py local or S3/MinIO file storage
  models.py           platform data model
  schemas.py          request/response contracts
  security.py         JWT, password hashing, encryption, auth dependencies
  database.py         SQLAlchemy engine and sessions
  main.py             FastAPI application, request safety, frontend serving
public/               web frontend (index.html, assets/)
migrations/           Alembic migration environment and initial schema
demo/                 sample business database and documents
deploy/               managed PostgreSQL setup for the hosted demo
scripts/              seeding, environment setup, demo and smoke tests
tests/                unit, integration, and security tests
docs/                 five-minute demo guide and screenshots
```

## Known scope decisions

PostgreSQL is the fully implemented runtime database adapter. The interface and stored `database_type` allow more adapters later, but silently pretending that unimplemented dialects work would be unsafe. The SSE endpoint emits status events and answer deltas; configured providers can stream tokens through the same public event contract, while the deterministic fallback emits the completed grounded result as deltas.

## References

This implementation follows the supplied assignment specification and uses the public documentation of FastAPI, SQLAlchemy, Alembic, SQLGlot, PostgreSQL, pgvector, Pydantic, and the listed parser libraries. No third-party project implementation was copied.
