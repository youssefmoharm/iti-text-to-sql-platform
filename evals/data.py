"""Builds the two throwaway databases the evaluation runs against.

``sales`` is the hosted demo's database (demo/init-business.sql) with more rows, because with
its original ten invoices a wrong query can land on the right number by luck. ``company`` is a
larger schema that the prompts were never adjusted for. The rows come from a fixed random seed,
so every run sees the same data.

Each database also gets a ``gold`` schema of views holding only what the user is allowed to
see. The known-correct queries read those views, so they don't depend on the platform's own
row filtering being right.
"""
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
DATABASES = {"sales": "text2sql_eval_sales", "company": "text2sql_eval_company"}
ROW_FILTERS = {"sales": {"tenant_code": "demo"}, "company": {}}
# The hosted demo also masks customer e-mails, which limits how a query may use that column.
MASKS = {"sales": {"customers": {"email": "partial"}}, "company": {}}
READER, READER_PASSWORD = "text2sql_eval_reader", "text2sql_eval_reader"
SEED = 20261225


def _copy(cur, table, columns, rows):
    with cur.copy(f"COPY {table} ({columns}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def _day(rng, start, end):
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def _fill_sales(cur):
    rng = Random(SEED)
    cur.execute((ROOT / "demo" / "init-business.sql").read_text(encoding="utf-8"))
    places = ["Aswan", "Giza", "Luxor", "Tanta", "Dubai", "Sharjah", "Jeddah", "Dammam", "Aqaba", "Irbid", "Doha", "Rabat"]
    trades = ["Foods", "Textiles", "Pharma", "Motors", "Plastics", "Printing", "Hotels", "Steel"]
    names = [f"{place} {trade}" for place in places for trade in trades]
    rng.shuffle(names)
    countries = ["Egypt", "Egypt", "Egypt", "UAE", "UAE", "Saudi Arabia", "Saudi Arabia", "Jordan", "Qatar", "Morocco"]
    segments = ["Enterprise", "Mid-market", "Mid-market", "Small business", "Small business"]
    customers, invoices, orders = [], [], []
    for customer_id, name in enumerate(names, start=101):
        tenant = "other" if customer_id % 4 == 0 else "demo"
        customers.append((customer_id, tenant, name, f"billing@{name.lower().replace(' ', '-')}.example",
                          rng.choice(countries), rng.choice(segments)))
        for _ in range(rng.choice([0, 2, 4, 6, 8, 9, 11, 13])):
            invoices.append((tenant, customer_id, rng.randrange(20_000, 900_000) + rng.choice([0, 0.5, 0.25]),
                             rng.choice(["paid"] * 5 + ["approved", "overdue", "pending"]),
                             _day(rng, date(2025, 1, 1), date(2026, 11, 30))))
        for _ in range(rng.choice([0, 1, 3, 5, 7, 10])):
            orders.append((tenant, customer_id, rng.randrange(10_000, 700_000) + rng.choice([0, 0.5, 0.75]),
                           rng.choice(["completed"] * 5 + ["pending", "pending", "cancelled"]),
                           _day(rng, date(2025, 1, 1), date(2026, 11, 30))))
    _copy(cur, "customers", "id,tenant_code,name,email,country,segment", customers)
    _copy(cur, "invoices", "tenant_code,customer_id,invoice_value,status,issued_on", invoices)
    _copy(cur, "orders", "tenant_code,customer_id,amount,status,ordered_on", orders)


def _fill_company(cur):
    rng = Random(SEED + 1)
    cur.execute((ROOT / "evals" / "company.sql").read_text(encoding="utf-8"))
    departments = ["Sales", "Marketing", "Finance", "Engineering", "Support", "Logistics", "Legal"]
    _copy(cur, "departments", "id,name,budget",
          [(i, name, rng.randrange(400, 2500) * 1000) for i, name in enumerate(departments, start=1)])
    first = ["Omar", "Mona", "Youssef", "Salma", "Karim", "Nour", "Hana", "Tarek", "Laila", "Adam", "Dina", "Ziad"]
    last = ["Hassan", "Farouk", "Nabil", "Saleh", "Mansour", "Aziz", "Khalil", "Fahmy"]
    people = [f"{a} {b}" for a in first for b in last]
    rng.shuffle(people)
    employees, heads = [(1, people[0], "Chief Executive", 4, None, date(2015, 3, 1), 98000)], {}
    for employee_id in range(2, 81):
        # Legal (7) has a head and nobody else; Sales is the largest team because it takes the orders.
        department = employee_id - 1 if employee_id <= 8 else rng.choice([1, 1, 1, 2, 3, 4, 4, 5, 5, 6])
        head = heads.get(department)
        if head is None:
            heads[department] = employee_id
        title = "Head of Department" if head is None else rng.choice(["Specialist", "Senior Specialist", "Coordinator", "Analyst"])
        salary = rng.randrange(52_000, 80_000) if head is None else rng.randrange(18_000, 62_000)
        employees.append((employee_id, people[employee_id - 1], title, department, head or 1,
                          _day(rng, date(2016, 1, 1), date(2026, 10, 31)), salary))
    _copy(cur, "employees", "id,full_name,job_title,department_id,manager_id,hired_on,salary", employees)
    supplier_names = ["Delta Supply", "Orient Tools", "Nordic Parts", "Anatolia Trade", "Rhine Works", "Lotus Goods",
                      "Atlas Imports", "Blue Harbor", "Pyramid Source", "Milano Forniture", "Sahara Traders", "Iberia Stock"]
    supplier_countries = ["Egypt", "Egypt", "Sweden", "Turkey", "Germany", "China", "China", "Germany", "Egypt", "Italy", "Morocco", "Spain"]
    _copy(cur, "suppliers", "id,name,country",
          [(i, n, c) for i, (n, c) in enumerate(zip(supplier_names, supplier_countries), start=1)])
    catalogue = {"Furniture": ["Desk", "Chair", "Shelf", "Cabinet"], "Lighting": ["Lamp", "Spotlight", "Lantern"],
                 "Kitchen": ["Kettle", "Pan", "Toaster", "Blender"], "Tools": ["Drill", "Hammer", "Saw", "Wrench"],
                 "Electronics": ["Speaker", "Monitor", "Router"], "Garden": ["Hose", "Planter"]}
    _copy(cur, "categories", "id,name", list(enumerate(catalogue, start=1)))
    products = []
    for category_id, kinds in enumerate(catalogue.values(), start=1):
        for kind in kinds:
            for line in ("Basic", "Plus", "Pro", "Max"):
                product_id = len(products) + 1
                # Supplier 12 has no products.
                products.append((product_id, f"SKU-{product_id:04d}", f"{kind} {line}", category_id, rng.randrange(1, 12),
                                 rng.randrange(800, 60_000) / 100, rng.random() < 0.15))
    _copy(cur, "products", "id,sku,name,category_id,supplier_id,unit_price,discontinued", products)
    cities = ["Cairo", "Alexandria", "Port Said", "Assiut"]
    _copy(cur, "warehouses", "id,city,capacity", [(i, c, rng.randrange(4, 20) * 1000) for i, c in enumerate(cities, start=1)])
    _copy(cur, "stock", "warehouse_id,product_id,quantity",
          [(w, p[0], rng.choice([0, rng.randrange(1, 40), rng.randrange(40, 400)]))
           for w in range(1, 5) for p in products if rng.random() < 0.7])
    buyers = [f"{a} {b}" for a in ["Green", "Royal", "Metro", "Sunrise", "Harbor", "Silver", "Golden", "Central"]
              for b in ["Hotel", "Market", "Clinic", "School", "Cafe"]]
    sellers = [e[0] for e in employees if e[3] == 1]
    orders, lines, returned = [], [], []
    for order_id in range(1, 1201):
        moment = datetime.combine(_day(rng, date(2025, 1, 1), date(2026, 11, 30)), datetime.min.time())
        moment += timedelta(minutes=rng.randrange(8 * 60, 20 * 60))
        status = rng.choice(["delivered"] * 7 + ["shipped", "processing", "cancelled"])
        # The first seller never takes an order.
        orders.append((order_id, rng.choice(buyers), rng.choice(sellers[1:]), moment, status,
                       rng.choice(["online", "online", "store", "phone"])))
        # The last two products are never ordered.
        for product in rng.sample(products[:-2], rng.choice([1, 1, 2, 3, 4])):
            line_id = len(lines) + 1
            quantity, discount = rng.randrange(1, 13), rng.choice([0, 0, 0, 5, 10, 15, 20])
            price = round(product[5] * rng.choice([1, 1, 0.95]), 2)
            lines.append((line_id, order_id, product[0], quantity, price, discount))
            if status == "delivered" and rng.random() < 0.08:
                returned.append((len(returned) + 1, line_id, moment.date() + timedelta(days=rng.randrange(2, 30)),
                                 rng.choice(["damaged", "damaged", "wrong item", "changed mind", "late delivery"]),
                                 round(price * quantity * (1 - discount / 100), 2)))
    _copy(cur, "sales_orders", "id,customer_name,employee_id,ordered_at,status,channel", orders)
    _copy(cur, "order_lines", "id,order_id,product_id,quantity,unit_price,discount_percent", lines)
    _copy(cur, "returns", "id,order_line_id,returned_on,reason,refund_amount", returned)


def build(admin: dict) -> None:
    """Drop and recreate both databases and the read-only role that the platform logs in as."""
    with psycopg.connect(**admin, autocommit=True) as conn:
        for name in DATABASES.values():
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name)))
            conn.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 ENCODING 'UTF8'").format(sql.Identifier(name)))
        conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(READER)))
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(READER), sql.Literal(READER_PASSWORD)))
    for key, fill in (("sales", _fill_sales), ("company", _fill_company)):
        with psycopg.connect(**{**admin, "dbname": DATABASES[key]}) as conn, conn.cursor() as cur:
            fill(cur)
            cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
            tables = [row[0] for row in cur.fetchall()]
            cur.execute("CREATE SCHEMA gold")
            for table in tables:
                where = " AND ".join(f"{column} = '{value}'" for column, value in ROW_FILTERS[key].items()) or "TRUE"
                cur.execute(f"CREATE VIEW gold.{table} AS SELECT * FROM public.{table} WHERE {where}")
            cur.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}")
