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
