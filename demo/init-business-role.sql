-- Read-only login used by the platform. Application-level validation is defense in
-- depth; this database role is the hard boundary.
CREATE ROLE chat_readonly LOGIN PASSWORD 'readonly_demo_password';
GRANT CONNECT ON DATABASE business TO chat_readonly;
GRANT USAGE ON SCHEMA public TO chat_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO chat_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO chat_readonly;
ALTER ROLE chat_readonly SET default_transaction_read_only = on;
