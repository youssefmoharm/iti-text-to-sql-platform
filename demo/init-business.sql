-- Demo "customer" database used by the Text-to-SQL demo.
-- Rows with tenant_code = 'other' belong to another tenant: the platform's mandatory
-- row filter must keep them out of every answer.
CREATE TABLE customers (
  id BIGSERIAL PRIMARY KEY,
  tenant_code TEXT NOT NULL,
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  country TEXT NOT NULL,
  segment TEXT NOT NULL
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
  status TEXT NOT NULL,
  ordered_on DATE NOT NULL
);
INSERT INTO customers (tenant_code,name,email,country,segment) VALUES
 ('demo','Cairo Construction','finance@cairo-construction.example','Egypt','Enterprise'),
 ('demo','Alexandria Trading','accounts@alex-trading.example','Egypt','Mid-market'),
 ('demo','Nile Logistics','billing@nile-logistics.example','Egypt','Mid-market'),
 ('demo','Gulf Retail Group','ap@gulf-retail.example','UAE','Enterprise'),
 ('demo','Riyadh Medical Supplies','finance@riyadh-medical.example','Saudi Arabia','Enterprise'),
 ('demo','Amman Software House','hello@amman-soft.example','Jordan','Small business'),
 ('other','Hidden Other Tenant','secret@other-tenant.example','France','Enterprise');
INSERT INTO invoices (tenant_code,customer_id,invoice_value,status,issued_on) VALUES
 ('demo',1,3200000.00,'paid','2026-06-10'),
 ('demo',1,2800000.00,'paid','2026-07-02'),
 ('demo',2,2400000.00,'approved','2026-07-18'),
 ('demo',3,650000.00,'paid','2026-08-05'),
 ('demo',3,420000.00,'overdue','2026-08-28'),
 ('demo',4,1750000.00,'paid','2026-09-12'),
 ('demo',4,980000.00,'pending','2026-10-03'),
 ('demo',5,2150000.00,'paid','2026-10-21'),
 ('demo',5,760000.00,'overdue','2026-11-02'),
 ('demo',6,185000.00,'paid','2026-11-15'),
 ('other',7,99000000.00,'paid','2026-07-01');
INSERT INTO orders (tenant_code,customer_id,amount,status,ordered_on) VALUES
 ('demo',1,1500000.00,'completed','2026-06-01'),
 ('demo',2,900000.00,'pending','2026-07-11'),
 ('demo',3,320000.00,'completed','2026-08-01'),
 ('demo',3,210000.00,'cancelled','2026-08-20'),
 ('demo',4,1100000.00,'completed','2026-09-05'),
 ('demo',4,450000.00,'pending','2026-10-01'),
 ('demo',5,1300000.00,'completed','2026-10-15'),
 ('demo',6,95000.00,'completed','2026-11-10'),
 ('other',7,50000000.00,'completed','2026-07-01');
