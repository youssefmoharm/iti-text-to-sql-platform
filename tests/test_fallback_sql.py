"""The offline SQL engine must produce useful queries that still pass validation."""
import pytest

from app.services.core import best_passage, fallback_sql, summarize_rows, validate_sql

SCHEMA = {
    "customers": ["id", "tenant_code", "name", "email", "country", "segment"],
    "invoices": ["id", "tenant_code", "customer_id", "invoice_value", "status", "issued_on"],
    "orders": ["id", "tenant_code", "customer_id", "amount", "status", "ordered_on"],
}
FILTERS = {table: {"tenant_code": "demo"} for table in SCHEMA}


@pytest.mark.parametrize(
    "question, expected",
    [
        ("What is the total invoice value?", ['SUM("invoices"."invoice_value")']),
        ("How many customers are there?", ["COUNT(*)", 'FROM "customers"']),
        ("Top 3 customers by invoice value", ['JOIN "customers"', 'GROUP BY "customers"."name"', "LIMIT 3"]),
        ("Total invoice value by country", ['GROUP BY "customers"."country"']),
        ("Average order amount by status", ['AVG("orders"."amount")', 'GROUP BY "orders"."status"']),
        ("How many paid invoices?", ["\"invoices\".\"status\" = 'paid'"]),
    ],
)
def test_fallback_sql_patterns(question, expected):
    sql = fallback_sql(question, SCHEMA)
    for fragment in expected:
        assert fragment in sql
    validated, _ = validate_sql(sql, SCHEMA, row_filters=FILTERS)
    assert "tenant_code = 'demo'" in validated


def test_status_word_used_as_adjective_is_not_a_filter():
    sql = fallback_sql("Compare the total invoice value with the approved value in the contract", SCHEMA)
    assert "WHERE" not in sql


def test_fallback_requires_a_permitted_table():
    with pytest.raises(ValueError):
        fallback_sql("total invoices", {})


def test_summaries_and_passages_are_readable():
    assert summarize_rows([{"total_invoice_value": 15295000.0}]) == "Total invoice value: 15,295,000."
    assert "Egypt: 9,470,000" in summarize_rows([{"country": "Egypt", "total": 9470000.0}, {"country": "UAE", "total": 1.5}])
    assert summarize_rows([]).startswith("The query ran successfully")
    text = "POLICY TITLE Section 1. Payment is due in thirty days. Unrelated sentence about parking."
    assert "thirty days" in best_passage("When is payment due?", text)
