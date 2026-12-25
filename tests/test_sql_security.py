import pytest

from app.api.routes import mask_rows
from app.services.core import UnsafeSQL, classify, local_embedding, similarity, validate_sql, unique_names


ALLOWED = {"invoices": ["id", "tenant_code", "invoice_value", "status"]}


def test_select_gets_backend_limit():
    sql, tables = validate_sql('SELECT "id", "status" FROM invoices', ALLOWED, max_rows=25)
    assert tables == ["invoices"]
    assert "LIMIT 25" in sql


def test_count_star_is_allowed_but_projection_star_is_rejected():
    sql, _ = validate_sql("SELECT COUNT(*) AS total FROM invoices", ALLOWED)
    assert "COUNT(*)" in sql

    with pytest.raises(UnsafeSQL, match="Wildcard"):
        validate_sql("SELECT * FROM invoices", ALLOWED)


def test_row_filter_is_backend_injected():
    sql, _ = validate_sql(
        'SELECT "invoice_value" FROM invoices',
        ALLOWED,
        row_filters={"invoices": {"tenant_code": "demo"}},
    )
    assert "WHERE invoices.tenant_code = 'demo'" in sql


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE invoices",
        "DELETE FROM invoices",
        "SELECT * FROM pg_catalog.pg_user",
        "SELECT 1; SELECT 2",
        "SELECT id FROM invoices -- bypass",
        "SELECT secret FROM invoices",
        "SELECT pg_read_file('/etc/passwd') FROM invoices",
    ],
)
def test_unsafe_or_unauthorized_sql_is_rejected(sql):
    with pytest.raises(UnsafeSQL):
        validate_sql(sql, ALLOWED)


def test_column_filter_and_aggregate_permissions_are_enforced():
    rules = {
        "invoices": {
            "invoice_value": {"can_filter": False, "can_aggregate": False},
            "status": {"can_filter": True, "can_aggregate": True},
        }
    }
    with pytest.raises(UnsafeSQL, match="cannot be used for filtering"):
        validate_sql(
            'SELECT "status" FROM invoices WHERE "invoice_value" > 100',
            ALLOWED,
            column_rules=rules,
        )

    with pytest.raises(UnsafeSQL, match="cannot be aggregated"):
        validate_sql('SELECT SUM("invoice_value") AS total FROM invoices', ALLOWED, column_rules=rules)


def test_alias_columns_are_checked():
    sql, _ = validate_sql('SELECT i."invoice_value" FROM invoices AS i', ALLOWED)
    assert "invoice_value" in sql

    with pytest.raises(UnsafeSQL):
        validate_sql('SELECT i."secret" FROM invoices AS i', ALLOWED)


def test_sensitive_results_are_masked():
    rows = [{"tenant_code": "demo", "invoice_value": 100}]
    assert mask_rows(rows, {"tenant_code": "full"})[0]["tenant_code"] == "***"


def test_classifier_modes_and_local_retrieval():
    assert classify("What is the total invoice value?", True, False) == "database"
    assert classify("What does the uploaded contract say?", False, True) == "document"
    assert classify("Compare invoices with the uploaded contract", True, True) == "hybrid"

    query = local_embedding("contract value payment")
    related = local_embedding("approved contract value")
    unrelated = local_embedding("database invoice status")
    assert similarity(query, related) > similarity(query, unrelated)


JOINED = {
    "invoices": ["id", "tenant_code", "customer_id", "invoice_value", "status"],
    "customers": ["id", "tenant_code", "name", "country"],
}
TENANT_FILTERS = {"invoices": {"tenant_code": "demo"}, "customers": {"tenant_code": "demo"}}


def test_row_filters_use_table_aliases_in_joins():
    sql, tables = validate_sql(
        "SELECT c.name, SUM(i.invoice_value) AS total FROM invoices AS i JOIN customers AS c ON c.id = i.customer_id "
        "WHERE i.status = 'paid' OR i.status = 'approved' GROUP BY c.name ORDER BY total DESC",
        JOINED,
        row_filters=TENANT_FILTERS,
    )
    assert tables == ["customers", "invoices"]
    assert "i.tenant_code = 'demo'" in sql and "c.tenant_code = 'demo'" in sql
    # The OR from the model must stay grouped so it cannot bypass the tenant filter.
    assert "(i.status = 'paid' OR i.status = 'approved')" in sql


def test_row_filters_reach_subqueries_and_union_branches():
    sql, _ = validate_sql(
        "SELECT name FROM customers WHERE id IN (SELECT customer_id FROM invoices)", JOINED, row_filters=TENANT_FILTERS
    )
    assert "FROM invoices WHERE invoices.tenant_code = 'demo'" in sql
    assert "customers.tenant_code = 'demo'" in sql

    sql, _ = validate_sql("SELECT id FROM invoices UNION SELECT id FROM customers", JOINED, row_filters=TENANT_FILTERS)
    assert sql.count("tenant_code = 'demo'") == 2


def test_cte_cannot_shadow_a_permitted_table():
    with pytest.raises(UnsafeSQL, match="shadow"):
        validate_sql("WITH invoices AS (SELECT id FROM customers) SELECT id FROM invoices", JOINED)


def test_unknown_alias_in_where_is_still_rejected():
    with pytest.raises(UnsafeSQL):
        validate_sql("SELECT SUM(invoice_value) AS secret_total FROM invoices WHERE secret_total > 1", JOINED)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT query_to_xml('select * from pg_shadow', true, true, '') FROM customers",
        "SELECT pg_catalog.query_to_xml('select * from pg_shadow', true, true, '') FROM customers",
        "SELECT name FROM customers WHERE lo_get(1) IS NOT NULL",
        "SELECT some_unknown_function(name) FROM customers",
        "SELECT name FROM customers, some_unknown_function('x')",
    ],
)
def test_functions_that_can_run_sql_strings_are_rejected(sql):
    with pytest.raises(UnsafeSQL):
        validate_sql(sql, JOINED, row_filters=TENANT_FILTERS)


@pytest.mark.parametrize(
    "expression",
    ["COUNT(*)", "ROUND(AVG(invoice_value), 2)", "COALESCE(MAX(status), 'none')", "MAX(UPPER(status))", "MAX(INITCAP(status))"],
)
def test_ordinary_functions_still_pass(expression):
    validate_sql(f"SELECT {expression} FROM invoices", JOINED, row_filters=TENANT_FILTERS)


def test_default_jwt_secret_refused_in_production(monkeypatch):
    from pydantic import ValidationError

    from app.config import Settings

    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(environment="production", _env_file=None)
    assert Settings(environment="production", jwt_secret="x" * 40, _env_file=None).environment == "production"


MASKED = {"customers": {"email": "partial"}}
CUSTOMERS = {"customers": ["id", "tenant_code", "name", "email", "country"]}


@pytest.mark.parametrize(
    "query, expected",
    [
        ("SELECT email FROM customers", {"email": "partial"}),
        ("SELECT c.email AS contact FROM customers AS c", {"contact": "partial"}),
        ('SELECT "email" AS "Contact", name FROM customers', {"Contact": "partial"}),
    ],
)
def test_masked_column_follows_its_alias(query, expected):
    _, _, output_masks = validate_sql(query, CUSTOMERS, masked=MASKED)
    assert output_masks == expected


@pytest.mark.parametrize(
    "query",
    [
        "SELECT UPPER(email) AS e FROM customers",
        "SELECT email || '' AS e FROM customers",
        "SELECT SUBSTRING(email FROM 1 FOR 3) AS e FROM customers",
        "SELECT x.e FROM (SELECT email AS e FROM customers) AS x",
        "WITH x AS (SELECT email AS e FROM customers) SELECT e FROM x",
        "SELECT name FROM customers WHERE email LIKE 'a%'",
        "SELECT name FROM customers ORDER BY email",
        "SELECT email AS e FROM customers ORDER BY e",
        "SELECT (SELECT MAX(email) FROM customers) AS e",
        "SELECT name FROM customers UNION SELECT email FROM customers",
        "SELECT CASE WHEN id > 0 THEN email END AS e FROM customers",
        "SELECT COUNT(DISTINCT email) AS n FROM customers",
    ],
)
def test_masked_column_cannot_be_derived(query):
    with pytest.raises(UnsafeSQL):
        validate_sql(query, CUSTOMERS, masked=MASKED)


def test_mask_rows_matches_postgres_folded_alias():
    rows = [{"contact": "someone@example.com", "name": "A"}]
    assert mask_rows(rows, {"Contact": "partial"})[0] == {"contact": "so***om", "name": "A"}


# Subqueries, CTEs, repeated names and outer joins

HIDDEN = {"employees": ["id", "name", "tenant_code"], "invoices": ["id", "customer_id", "invoice_value", "tenant_code"]}


@pytest.mark.parametrize("query", [
    "SELECT AVG(n) AS a FROM (SELECT customer_id, COUNT(*) AS n FROM invoices GROUP BY customer_id) s",
    "SELECT t.n FROM (SELECT COUNT(*) AS n FROM invoices) t",
    "WITH t AS (SELECT customer_id, SUM(invoice_value) AS total FROM invoices GROUP BY customer_id) SELECT MAX(t.total) AS m FROM t",
    "WITH a AS (SELECT id FROM employees), b AS (SELECT a.id FROM a) SELECT b.id FROM b JOIN employees e ON e.id = b.id",
    "WITH RECURSIVE r AS (SELECT id FROM employees UNION ALL SELECT e.id FROM employees e JOIN r ON r.id = e.id) SELECT r.id FROM r",
    "WITH t(x) AS (SELECT id FROM employees) SELECT x FROM t",
    "SELECT e.name FROM employees e WHERE EXISTS (SELECT 1 FROM invoices i WHERE i.customer_id = e.id)",
    "SELECT id FROM employees UNION SELECT id FROM invoices ORDER BY id",
])
def test_subqueries_and_ctes_are_allowed(query):
    sql, _ = validate_sql(query, HIDDEN, row_filters={"employees": {"tenant_code": "demo"}, "invoices": {"tenant_code": "demo"}})
    tables = sum(sql.count(f"FROM {t}") + sql.count(f"JOIN {t}") for t in HIDDEN)
    assert sql.count("tenant_code = 'demo'") == tables


# employees.secret and the payroll table exist in the source database but are not permitted.
@pytest.mark.parametrize("query", [
    "SELECT t.secret FROM employees t",
    "SELECT t.secret FROM (SELECT secret FROM employees) t",
    "SELECT t.secret FROM employees t WHERE EXISTS (SELECT 1 FROM (SELECT 1 AS secret) t)",
    "SELECT (SELECT secret FROM employees LIMIT 1) AS x FROM (SELECT 1 AS secret) t",
    "SELECT (SELECT t.secret FROM employees T LIMIT 1) AS x FROM (SELECT 1 AS secret) t",
    "SELECT (SELECT s.v FROM (SELECT t.secret AS v) s, (SELECT 1 AS secret) t) AS x FROM employees t",
    "SELECT p.x FROM payroll p, (WITH payroll AS (SELECT 1 AS x) SELECT x FROM payroll) q",
    "WITH a AS (SELECT x FROM payroll), payroll AS (SELECT 1 AS x) SELECT a.x FROM a",
    "WITH payroll AS (SELECT x FROM payroll) SELECT x FROM payroll",
    "WITH payroll AS (SELECT 1 AS x) SELECT p.x FROM public.payroll p",
    'WITH "Payroll" AS (SELECT 1 AS x) SELECT p.x FROM payroll p',
    "SELECT t.a FROM employees AS t(a, b, c)",
    "SELECT secret FROM employees e, (SELECT 1 AS secret) t(a)",
    'SELECT secret FROM employees e, (SELECT 1 AS "SECRET") t',
    "WITH t(a) AS (SELECT 1 AS secret) SELECT secret FROM employees e, t",
])
def test_scoping_cannot_reach_hidden_columns_or_tables(query):
    with pytest.raises(UnsafeSQL):
        validate_sql(query, HIDDEN)


def test_column_rules_cannot_be_escaped_through_a_subquery():
    rules = {"invoices": {"invoice_value": {"can_filter": True, "can_aggregate": False}}}
    for query in ("SELECT SUM(v) AS s FROM (SELECT invoice_value AS v FROM invoices) t",
                  "WITH t AS (SELECT invoice_value AS v FROM invoices) SELECT SUM(v) AS s FROM t"):
        with pytest.raises(UnsafeSQL, match="Restricted column"):
            validate_sql(query, HIDDEN, column_rules=rules)


def test_outer_join_keeps_rows_without_a_match():
    sql, _ = validate_sql("SELECT e.name FROM employees e LEFT JOIN invoices i ON i.customer_id = e.id WHERE i.id IS NULL",
                          HIDDEN, row_filters={"employees": {"tenant_code": "demo"}, "invoices": {"tenant_code": "demo"}})
    assert "(SELECT * FROM invoices WHERE invoices.tenant_code = 'demo') AS i" in sql
    assert "(SELECT * FROM employees WHERE employees.tenant_code = 'demo') AS e" in sql
    assert "i.tenant_code" not in sql


def test_repeated_column_names_are_kept_and_stay_masked():
    names = unique_names(["name", "name", "name_2", "Name", "total"])
    assert len({n.lower() for n in names}) == 5 and names[0] == "name" and names[2] == "name_2"
    row = dict(zip(unique_names(["email", "email"]), ["someone@x.com", "other@x.com"]))
    assert set(mask_rows([row], {"email": "full"})[0].values()) == {"***"}
