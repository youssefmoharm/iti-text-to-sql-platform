# text2sql

[![CI](https://github.com/youssefmoharm/iti-text-to-sql-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/youssefmoharm/iti-text-to-sql-platform/actions/workflows/ci.yml)

A FastAPI service that answers plain-English questions over a company's own PostgreSQL database and its uploaded documents. It is multi-tenant: each tenant registers its databases, decides which users can read which tables and columns, and every generated query is checked and rewritten on the server before it runs.

The original brief is in [Text_to_SQL_and_Document_Chat_Assignment.pdf](Text_to_SQL_and_Document_Chat_Assignment.pdf).

Demo: https://iti-text-to-sql-platform.vercel.app (opens as a read-only viewer of a sample tenant, no sign-up)

![workbench](docs/screenshots/workbench.png)

## How a question is handled

1. A keyword router decides whether the question needs the database, the documents, or both.
2. The user's permissions are applied to the cached schema. Only tables and columns they can read are passed to the SQL generator. The model also sees each column's type and, for text columns that hold a short list of repeating values such as a status, the values themselves. They are read with the user's row filters, never from masked or restricted columns, and `LLM_VALUE_HINTS=false` turns this off.
3. SQL comes from an OpenAI-compatible model if one is configured. If the model is rate limited or down, the models in `LLM_FALLBACK_MODELS` are tried next. Without a model, or when every call fails (timeout, no credit, output that isn't JSON), a rule-based generator in `app/services/core.py` handles aggregates, `by <column>` grouping (it follows `*_id` foreign keys for joins), top N and status filters. The response's `model` and `engine` fields say which one ran. SQL from either path goes through the same validator.
4. The SQL is parsed with SQLGlot. Anything that isn't a single SELECT is rejected, as are comments, system schemas, `*` projections, unknown columns and functions like `pg_read_file`. Mandatory row filters (for example `tenant_code = 'demo'`) are added to every SELECT scope that reads a filtered table, using that table's alias, so joins, subqueries, CTEs and UNION branches are covered; next to an outer join the table is filtered before it is joined, so rows without a match are kept. A `LIMIT` is enforced.
5. The query runs in a read-only transaction with a statement timeout, using credentials that are Fernet-encrypted at rest. Masked columns are redacted in the result.
6. For documents, chunks are ranked by pgvector cosine distance and the best passage is quoted.
7. The answer is stored with its query execution and citations, so `GET /api/messages/{id}/sql` and `/citations` show exactly what it was built from.

The sample database deliberately mixes two tenants in the same tables. In the demo, "total invoice value" returns 15,295,000. Without the row filter it would be 114,295,000.

## Running it

With Docker:

```bash
python scripts/setup_env.py    # writes .env with random secrets
docker compose up --build
```

Then open http://localhost:8000. Compose starts the API, the platform database (PostgreSQL 17 + pgvector) and a sample business database with a read-only role. The OpenAPI docs are at `/docs`.

Without Docker you need PostgreSQL with pgvector:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # set DATABASE_URL, JWT_SECRET, ENCRYPTION_KEY
alembic upgrade head
python -m scripts.seed --tenant acme --email admin@example.com --password 'ChangeMe123!'
uvicorn app.main:app --reload
```

SQLite works as a fallback for the test suite but has no vector search.

Optional profiles: `docker compose --profile local-ai up` adds Ollama with `llama3.2:3b`; `--profile production` adds Redis/Celery for async ingestion and MinIO for file storage; `--profile observability` adds Prometheus and Grafana (`/metrics` is exposed by the API).

### LLM and embeddings

Any OpenAI-compatible endpoint:

```dotenv
LLM_BASE_URL=https://provider.example/v1
LLM_API_KEY=...
LLM_MODEL=...
LLM_FALLBACK_MODELS=...        # optional, comma-separated, same endpoint and key
EMBEDDING_BASE_URL=https://provider.example/v1
EMBEDDING_MODEL=...
EMBEDDING_DIMENSION=1024
```

Without embedding settings a local hashing embedder is used. It is fine for keyword-like retrieval in tests and the demo, not for real semantic search. Reprocess documents after changing the embedding model.

## API

Everything is under `/api` and needs a bearer token except login and the demo session.

| | |
| --- | --- |
| `POST /auth/login`, `/auth/refresh`, `GET /auth/me` | JWT access token + rotating refresh token |
| `POST /users`, `/roles`, `/roles/{id}/users/{uid}` | tenant admin only |
| `POST /database-connections`, `/{id}/test`, `/{id}/sync-schema` | register a PostgreSQL source and cache its schema |
| `GET /database-connections/{id}/tables` | admins see everything, other users only what they can read |
| `POST /permissions` | table permission for a user or role, with row filters and per-column read/filter/aggregate/mask rules |
| `POST /knowledge-bases`, `/files/upload` | PDF, DOCX, XLSX, CSV, TXT |
| `POST /conversations`, `/chat`, `/chat/stream` | ask; the stream endpoint is SSE |
| `GET /messages/{id}/sql`, `/messages/{id}/citations` | what an answer was built from |
| `POST /demo/session` | only when `DEMO_MODE=true` |

Example:

```bash
curl -s localhost:8000/api/auth/login -H 'content-type: application/json' \
  -d '{"tenant_code":"acme","email":"admin@example.com","password":"ChangeMe123!"}'
```

Connections used for chat should log in as a database role that only has `SELECT`. The validator is a second line of defence, not a replacement for database privileges.

## Tests

```bash
pytest                                        # 138 tests, SQLite, no network
python scripts/smoke_demo.py http://localhost:8000
```

The tests cover auth and refresh, tenant isolation, credential encryption, document parsing and retrieval, the SQL validator (unsafe statements, unauthorized columns, row filters through aliases/joins/subqueries/UNION, CTE shadowing), the rule-based generator, and the demo restrictions. CI runs them on every push, then migrates a real PostgreSQL + pgvector database laid out like the hosted demo and runs the smoke script against it.

## Accuracy

[`evals/`](evals/README.md) asks fixed questions over sample databases and compares the returned data with known correct answers.

**Held-out questions: 82% before, 93% after showing the model the stored values.** These 60 questions, about a database the platform had not been tested on, were written and committed before that change, and nothing was adjusted because of them. Each version answered them once, with `openai/gpt-oss-120b`, on 26 and 27 December 2026:

| Version | Correct of 60 | 95% interval |
| --- | ---: | ---: |
| [Column names only](evals/results/openai-gpt-oss-120b-heldout-before.md) (commit `d72eb89`) | 49 (82%) | 70% to 89% |
| [Column types and stored values](evals/results/openai-gpt-oss-120b-heldout.md) (commit `f96024c`) | **56 (93%)** | 84% to 97% |

Nine questions went from wrong to right and two from right to wrong. With 60 questions the exact size of the gain is uncertain. Of the four remaining failures, two return the wrong data and two are refused by the SQL validator.

**Original 100 questions.** The first two columns were measured on 25 December 2026. Their failures guided the stored-values change, so the last column, run on 28 December 2026, shows that those mistakes are fixed. It is not a fair estimate for new questions; use the held-out score for that:

| SQL written by | First run | After fixing the bugs it found | With stored values |
| --- | ---: | ---: | ---: |
| `openai/gpt-oss-120b` (main model) | [82](evals/results/openai-gpt-oss-120b.md) | [87](evals/results/openai-gpt-oss-120b-replay.md) | [98](evals/results/openai-gpt-oss-120b-values.md) |
| `openai/gpt-oss-20b` (backup model) | [79](evals/results/openai-gpt-oss-20b.md) | [84](evals/results/openai-gpt-oss-20b-replay.md) | not run |
| Rule-based generator (last resort) | | [16](evals/results/rule-based.md) | |

The first run used commit `1e8d397`. The second column replays the same model-written SQL through the fixed code, so it shows the effect of the platform changes, not a second attempt by the model. The third is a new run of the model at commit `f96024c`. The 95% interval for 87 is 79 to 92.

All questions are this project's own, not a public benchmark, and don't cover documents, follow-up questions or relative dates.

## Hosted demo

- Vercel Python runtime, entrypoint `app/main.py`; `public/` is the frontend (plain HTML/CSS/JS, no build).
- One free Supabase database in Frankfurt with two schemas: `platform` (owned by `platform_app`) and `business` (sample data, readable only by `chat_readonly`, whose sessions default to read-only). See [`deploy/supabase-setup.sql`](deploy/supabase-setup.sql).
- `DEMO_MODE=true` enables `POST /api/demo/session`. The first call creates the tenant, registers the business database, syncs the schema, grants a viewer user permissions with a `tenant_code` filter and e-mail masking, and indexes `demo/documents/`. Visitors get tokens for that viewer. It is not an admin, so it can't add connections or change permissions, and uploads are disabled for it. Chat is rate limited per IP.
- `DATABASE_POOL=null` and disabled prepared statements so it works behind the Supabase pooler from serverless functions.
- SQL and answers come from `openai/gpt-oss-120b` on Groq's free tier (`LLM_BASE_URL=https://api.groq.com/openai/v1`). Groq counts its free limits per model, so `LLM_FALLBACK_MODELS=openai/gpt-oss-20b` gives the demo a second daily allowance. When that is used up too, the rule-based generator answers. Each answer shows which one ran. A question takes one or two model calls, and a repeated question is answered from memory while the server instance stays warm.
- Secrets (`DATABASE_URL`, `JWT_SECRET`, `ENCRYPTION_KEY`, `DEMO_SOURCE_PASSWORD`, `LLM_API_KEY`) live in Vercel's encrypted env settings.

## Layout

```text
app/api/routes.py      endpoints, permission filtering, chat orchestration
app/api/demo.py        demo bootstrap, viewer restrictions, rate limit
app/services/core.py   SQL validation, rule-based generator, parsing, retrieval, LLM client
app/models.py          SQLAlchemy models (platform database)
app/security.py        JWT, Argon2, Fernet
migrations/            Alembic
public/                frontend
demo/                  sample business database and documents
deploy/                Supabase setup
tests/
evals/                 accuracy evaluation
```

## Known gaps

- Only PostgreSQL sources. `database_type` is stored so other dialects could be added, but they are rejected for now rather than half-supported.
- The keyword router and the rule-based generator are simple. Anything beyond aggregates and grouping needs an LLM configured.
- Uploads are stored on local disk unless `STORAGE_BACKEND=s3`. On Vercel that disk is temporary, which is why uploads are off in the demo.
- No malware scanning on uploads and no per-tenant rate limits outside demo mode.

## My role

I built this on my own, starting from an individual assignment during my ITI training. The web UI, hosted demo and later fixes were built with an AI coding assistant (Claude), as the co-author tags in the history show.

## Licence

The code is under the [MIT licence](LICENSE). The assignment PDF is ITI's and is not covered by it.
