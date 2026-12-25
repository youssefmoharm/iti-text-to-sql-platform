"""Test databases for the accuracy check.

Dataset 0 is the hosted demo's own data. It is tiny, so a wrong query can hit the right
answer by luck (for example an INNER JOIN where every customer happens to have an invoice).
Datasets 1-3 use the same tables filled with more, seeded random rows, including customers
without invoices or orders and rows from another tenant and another year.

Each dataset is its own database. Generated SQL runs in the schema ``business``, as in the
demo. Reference SQL runs in ``gold``: views that only show the demo tenant's rows, so the
right answers do not depend on the row-filter code being tested.
"""
import os
import random
from datetime import date, timedelta
from pathlib import Path

import psycopg
from psycopg import sql

ADMIN_URL = os.getenv("EVAL_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/postgres")
SEEDS = (None, 11, 29, 47)
SEED_SQL = Path(__file__).resolve().parents[1] / "demo" / "init-business.sql"
CUSTOMERS = [("Cairo Construction", "Egypt", "Enterprise"), ("Alexandria Trading", "Egypt", "Mid-market"),
             ("Nile Logistics", "Egypt", "Mid-market"), ("Gulf Retail Group", "UAE", "Enterprise"),
             ("Riyadh Medical Supplies", "Saudi Arabia", "Enterprise"), ("Amman Software House", "Jordan", "Small business"),
             ("Jeddah Foods", "Saudi Arabia", "Mid-market"), ("Dubai Marine", "UAE", "Small business"),
             ("Aswan Solar", "Egypt", "Small business"), ("Muscat Textiles", "Oman", "Enterprise"),
             ("Doha Print", "Qatar", "Small business"), ("Tunis Olive Oil", "Tunisia", "Mid-market")]
TABLES = {"customers": ["id", "tenant_code", "name", "email", "country", "segment"],
          "invoices": ["id", "tenant_code", "customer_id", "invoice_value", "status", "issued_on"],
          "orders": ["id", "tenant_code", "customer_id", "amount", "status", "ordered_on"]}


def _fill(cur, seed: int) -> None:
    rng = random.Random(seed)
    cur.execute("TRUNCATE customers, invoices, orders RESTART IDENTITY")
    customers = [("demo", *c) for c in CUSTOMERS] + [("other", f"Other Tenant {i}", rng.choice(["Egypt", "France"]), "Enterprise") for i in range(4)]
    for tenant, name, country, segment in customers:
        email = name.lower().replace(" ", ".") + "@mail.example"
        cur.execute("INSERT INTO customers (tenant_code,name,email,country,segment) VALUES (%s,%s,%s,%s,%s)",
                    (tenant, name, email, country, segment))
    demo_ids = list(range(1, len(CUSTOMERS) + 1))
    for table, value, day, statuses, rows in (
        ("invoices", "invoice_value", "issued_on", ["paid", "paid", "approved", "overdue", "pending"], 44),
        ("orders", "amount", "ordered_on", ["completed", "completed", "pending", "cancelled"], 38),
    ):
        # Two random customers get no rows at all in this table. The two customers the
        # questions depend on by name or country always have some.
        without = rng.sample([i for i in demo_ids if i not in (4, 5)], 2)
        active = [i for i in demo_ids if i not in without]
        for n in range(rows + 10):
            other = n >= rows
            customer = rng.randint(13, 16) if other else active[n] if n < len(active) else rng.choice(active)
            status = "completed" if table == "orders" and customer == 5 else rng.choice(statuses)
            cur.execute(sql.SQL("INSERT INTO {} (tenant_code,customer_id,{},status,{}) VALUES (%s,%s,%s,%s,%s)").format(
                *map(sql.Identifier, (table, value, day))),
                ("other" if other else "demo", customer, rng.randint(50_000, 3_500_000) + rng.randint(0, 99) / 100, status,
                 date(2025, 9, 1) + timedelta(days=rng.randint(0, 455))))


def database_name(index: int) -> str:
    return f"text2sql_eval_{index}"


def connect(index: int):
    return psycopg.connect(ADMIN_URL, dbname=database_name(index), autocommit=True)


def build() -> None:
    """Drop and recreate the test databases. Only touches databases named text2sql_eval_*."""
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        for index in range(len(SEEDS)):
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database_name(index))))
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name(index))))
    for index, seed in enumerate(SEEDS):
        with connect(index) as conn, conn.cursor() as cur:
            cur.execute("CREATE SCHEMA business")
            cur.execute("SET search_path = business")
            cur.execute(SEED_SQL.read_text(encoding="utf-8"))
            if seed is not None:
                _fill(cur, seed)
            cur.execute("CREATE SCHEMA gold")
            for table in TABLES:
                cur.execute(f"CREATE VIEW gold.{table} AS SELECT * FROM business.{table} WHERE tenant_code = 'demo'")


def query(conn, statement: str, schema: str) -> list[tuple]:
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SET LOCAL statement_timeout = 10000")
        cur.execute(sql.SQL("SET LOCAL search_path = {}").format(sql.Identifier(schema)))
        cur.execute(statement)
        return cur.fetchall()
