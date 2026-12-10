CREATE TABLE customers (
  id BIGSERIAL PRIMARY KEY,
  tenant_code TEXT NOT NULL,
  name TEXT NOT NULL,
  country TEXT NOT NULL
);
CREATE TABLE invoices (
  id BIGSERIAL PRIMARY KEY,
  tenant_code TEXT NOT NULL,
  customer_id BIGINT NOT NULL REFERENCES customers(id),
  invoice_value NUMERIC(14,2) NOT NULL,
  status TEXT NOT NULL,
  issued_on DATE NOT NULL
);
CREATE TABLE orders (
  id BIGSERIAL PRIMARY KEY,
  tenant_code TEXT NOT NULL,
  customer_id BIGINT NOT NULL REFERENCES customers(id),
  amount NUMERIC(14,2) NOT NULL,
  status TEXT NOT NULL
);
INSERT INTO customers (tenant_code,name,country) VALUES
 ('demo','Cairo Construction','Egypt'),
 ('demo','Alexandria Trading','Egypt'),
 ('other','Hidden Other Tenant','France');
INSERT INTO invoices (tenant_code,customer_id,invoice_value,status,issued_on) VALUES
 ('demo',1,3200000.00,'paid','2026-06-10'),
 ('demo',1,2800000.00,'paid','2026-07-02'),
 ('demo',2,2400000.00,'approved','2026-07-18'),
 ('other',3,99000000.00,'paid','2026-07-01');
INSERT INTO orders (tenant_code,customer_id,amount,status) VALUES
 ('demo',1,1500000.00,'completed'),('demo',2,900000.00,'pending'),('other',3,50000000.00,'completed');
CREATE ROLE chat_readonly LOGIN PASSWORD 'readonly_demo_password';
GRANT CONNECT ON DATABASE business TO chat_readonly;
GRANT USAGE ON SCHEMA public TO chat_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO chat_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO chat_readonly;

