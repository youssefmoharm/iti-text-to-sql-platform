# Five-Minute Project Demo

## Before presenting

1. Open Docker Desktop and wait until **Engine running** appears.
2. Open PowerShell in the project folder.
3. Run:

   ```powershell
   docker compose up --build -d
   docker compose exec api python -m scripts.seed --tenant demo --email admin@example.com --password ChangeMe123!
   python scripts/run_demo.py
   ```

4. Confirm the last command prints that the database, document, and hybrid demos passed.
5. Open these pages before sharing your screen:

   - API documentation: http://localhost:8000/docs
   - API readiness: http://localhost:8000/ready
   - Metrics: http://localhost:8000/metrics
   - Saved demo evidence: `demo/results.json`

## Presentation script

### 1. Introduction

Say:

> This is a secure multi-tenant Text-to-SQL and Document Chat platform. It answers questions using a tenant's PostgreSQL database, uploaded documents, or both, while enforcing permissions and producing citations.

Show `http://localhost:8000/ready`. Point out that the API and platform database are ready.

### 2. Architecture and API

Open `http://localhost:8000/docs` and briefly show these endpoint groups:

- Authentication
- Database connections and schema synchronization
- Users, roles, and permissions
- Knowledge bases and file upload
- Conversations and chat
- Citations and SQL traces

Explain that source-database passwords are encrypted and that tenant identity comes from the signed JWT.

### 3. Database chat

Open the first object in `demo/results.json`.

Question demonstrated:

> What is the total invoice value?

Expected result: **8,400,000 EGP**.

Show the generated SQL and point out:

- It is a read-only `SELECT`.
- The backend added `tenant_code = 'demo'`.
- A result limit was added.
- The answer contains a database citation and SQL execution trace.

### 4. Document chat

Open the second object in `demo/results.json`.

Question demonstrated:

> What is the approved contract value?

Expected result: **9,000,000 EGP** from `contract.txt`.

Point out the document citation and explain that uploaded PDF, DOCX, XLSX, CSV, and TXT files are parsed, chunked, embedded, and retrieved using pgvector.

### 5. Hybrid chat

Open the third object in `demo/results.json`.

Question demonstrated:

> Compare the total invoice value with the approved contract value.

Expected evidence:

- Database total: **8,400,000 EGP**
- Contract value: **9,000,000 EGP**
- Difference: **600,000 EGP below the contract value**
- Both database and document citations are attached.

### 6. Security and production features

Mention:

- Tenant isolation and role-based permissions
- Table/column permissions, masking, and backend-controlled row filters
- SQL AST validation, SELECT-only execution, read-only database role, timeout, and row limit
- Encrypted credentials and Argon2 password hashing
- Redis/Celery background processing and MinIO/S3 storage support
- Prometheus metrics, readiness checks, audit records, citations, and SSE streaming

### 7. Test evidence

Show `demo/test-results.xml` or state:

> The automated suite passes 25 out of 25 tests, covering authentication, tenant isolation, encryption, SQL security, document parsing, retrieval, permissions, and all three chat modes.

## If a live command fails

Do not rebuild during the presentation. Show `demo/results.json`, which contains the saved output from the successful end-to-end run, and `demo/test-results.xml`, which contains the automated test evidence.

## Login used by the demo

- Tenant: `demo`
- Email: `admin@example.com`
- Password: `ChangeMe123!`

These credentials are only for the local demonstration and must not be used in production.
