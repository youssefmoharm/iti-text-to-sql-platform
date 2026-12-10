import pytest

from app.api.routes import mask_rows
from app.services.core import UnsafeSQL, classify, local_embedding, similarity, validate_sql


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


MULTI = {"customers": ["id", "name", "tenant_code"], "orders": ["id", "customer_id", "total", "tenant_code"]}
FILTERS = {"customers": {"tenant_code": "demo"}, "orders": {"tenant_code": "demo"}}


def test_union_branches_each_get_the_row_filter():
    # Regression: the filter was added to the last branch only, so the first
    # branch of a UNION returned every tenant's rows.
    sql, _ = validate_sql("SELECT name FROM customers UNION SELECT name FROM customers", MULTI, FILTERS)
    assert sql.count("customers.tenant_code = 'demo'") == 2


def test_subqueries_are_filtered_in_their_own_scope():
    sql, _ = validate_sql(
        "SELECT name FROM customers WHERE customers.id IN (SELECT customer_id FROM orders)", MULTI, FILTERS
    )
    assert "FROM orders WHERE orders.tenant_code = 'demo'" in sql
    assert "AND customers.tenant_code = 'demo'" in sql

    sql, _ = validate_sql("SELECT name FROM (SELECT name, tenant_code FROM customers) AS s", MULTI, FILTERS)
    assert "FROM customers WHERE customers.tenant_code = 'demo'" in sql


def test_row_filter_uses_table_alias():
    # Regression: "customers.tenant_code" on a table aliased "c" is invalid in Postgres.
    sql, _ = validate_sql(
        "SELECT c.name, o.total FROM customers c JOIN orders o ON o.customer_id = c.id", MULTI, FILTERS
    )
    assert "c.tenant_code = 'demo'" in sql and "o.tenant_code = 'demo'" in sql


def test_or_cannot_escape_the_row_filter():
    sql, _ = validate_sql("SELECT name FROM customers WHERE customers.tenant_code = 'other' OR 1 = 1", MULTI, FILTERS)
    assert "(customers.tenant_code = 'other' OR 1 = 1) AND customers.tenant_code = 'demo'" in sql


def test_unqualified_column_only_ambiguous_within_query_tables():
    # Regression: tenant_code also exists on orders, which this query does not use.
    sql, _ = validate_sql("SELECT name FROM customers WHERE tenant_code = 'demo'", MULTI)
    assert "tenant_code" in sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT query_to_xml('select * from pg_shadow', true, true, '') FROM customers",
        "SELECT lo_get(1) FROM customers",
        "SELECT some_unknown_function(name) FROM customers",
    ],
)
def test_functions_that_run_sql_strings_are_rejected(sql):
    with pytest.raises(UnsafeSQL):
        validate_sql(sql, MULTI, FILTERS)


def test_default_jwt_secret_refused_in_production(monkeypatch):
    from pydantic import ValidationError

    from app.config import Settings

    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(environment="production", _env_file=None)
    assert Settings(environment="production", jwt_secret="x" * 40, _env_file=None).environment == "production"
