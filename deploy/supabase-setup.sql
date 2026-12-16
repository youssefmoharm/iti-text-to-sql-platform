-- One-time setup for the hosted demo on a single managed PostgreSQL database
-- (Supabase in the live deployment). Two schemas keep the two concerns apart:
--   platform : the application's own tables (users, permissions, chunks, audits)
--   business : the sample "customer" database that visitors query
-- Replace the two passwords before running; never commit real values.
CREATE SCHEMA IF NOT EXISTS extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- Application role: owns the platform schema only.
CREATE ROLE platform_app LOGIN PASSWORD 'CHANGE_ME_PLATFORM_PASSWORD';
CREATE SCHEMA platform AUTHORIZATION platform_app;
GRANT USAGE ON SCHEMA extensions TO platform_app;
ALTER ROLE platform_app SET search_path = platform, extensions;

-- Sample business data (same content as demo/init-business.sql).
CREATE SCHEMA business;
SET search_path = business;
\ir ../demo/init-business.sql

-- Read-only role the platform uses to answer questions. It can read the business
-- schema and nothing else, and every transaction it opens is read-only.
CREATE ROLE chat_readonly LOGIN PASSWORD 'CHANGE_ME_READONLY_PASSWORD';
GRANT USAGE ON SCHEMA business TO chat_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA business TO chat_readonly;
ALTER ROLE chat_readonly SET search_path = business;
ALTER ROLE chat_readonly SET default_transaction_read_only = on;
