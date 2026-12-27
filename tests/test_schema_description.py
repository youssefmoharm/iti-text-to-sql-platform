"""What the model is told about the data must stay within the user's permissions."""
from types import SimpleNamespace

import pytest

import app.services.core as core

SCHEMA = {"customers": ["id", "tenant_code", "email", "segment", "tier"], "notes": ["body"]}
TYPES = {"customers": {"id": "bigint", "tenant_code": "text", "email": "text", "segment": "text", "tier": "text", "secret": "text"},
         "notes": {"body": "text"}, "payroll": {"grade": "text"}}
FILTERS = {"customers": {"tenant_code": "demo"}}
MASKS = {"customers": {"email": "partial"}}
RULES = {"customers": {"tier": {"can_filter": False, "can_aggregate": True}}}


@pytest.fixture
def connection():
    core._values.clear()
    yield SimpleNamespace(host="h", port=1, database_name="d", username="u", encrypted_password="x", ssl_enabled=False)
    core._values.clear()


@pytest.fixture
def reads(monkeypatch):
    calls = []

    def stored(c, columns, row_filters):
        calls.append((columns, row_filters))
        return {("customers", "segment"): ["Enterprise", "Mid-market"]}

    monkeypatch.setattr(core, "_stored_values", stored)
    return calls


def test_values_are_read_only_from_unrestricted_permitted_columns(connection, reads):
    text = core.describe_schema(connection, SCHEMA, TYPES, FILTERS, MASKS, RULES)
    assert reads == [([("customers", "segment"), ("notes", "body")], FILTERS)]
    assert text["customers"]["segment"] == 'text, values: ["Enterprise", "Mid-market"]'
    assert text["customers"]["email"].startswith("text (masked")
    assert "cannot be used in WHERE" in text["customers"]["tier"]
    assert "secret" not in text["customers"] and "payroll" not in text


def test_users_with_different_row_filters_do_not_share_values(connection, reads):
    core.describe_schema(connection, SCHEMA, TYPES, FILTERS, MASKS, RULES)
    core.describe_schema(connection, SCHEMA, TYPES, FILTERS, MASKS, RULES)
    assert len(reads) == 1
    core.describe_schema(connection, SCHEMA, TYPES, {"customers": {"tenant_code": "other"}}, MASKS, RULES)
    assert len(reads) == 2


def test_value_hints_can_be_switched_off(connection, reads, monkeypatch):
    monkeypatch.setattr(core.settings, "llm_value_hints", False)
    assert core.describe_schema(connection, SCHEMA, TYPES)["customers"]["segment"] == "text"
    assert reads == []


def test_unreadable_values_do_not_block_the_question(connection, monkeypatch):
    def boom(*args):
        raise OSError("down")

    monkeypatch.setattr(core, "_stored_values", boom)
    assert core.describe_schema(connection, SCHEMA, TYPES)["customers"]["segment"] == "text"


@pytest.mark.parametrize("rows, expected", [
    ([("t", "c", "paid", 5), ("t", "c", "open", 2)], {("t", "c"): ["open", "paid"]}),
    ([("t", "c", f"name {i}", 1) for i in range(5)], {}),
    ([("t", "c", f"v{i}", 9) for i in range(21)], {}),
    ([("t", "c", "x" * 41, 9)], {}),
], ids=["short repeating list", "values that identify a record", "too many values", "long text"])
def test_only_short_repeating_lists_are_shown(monkeypatch, connection, rows, expected):
    class Fake:
        read_only = False

        def __enter__(self): return self
        def __exit__(self, *args): return False
        def cursor(self): return self
        def execute(self, query): pass
        def fetchall(self): return rows

    monkeypatch.setattr(core.psycopg, "connect", lambda **kwargs: Fake())
    monkeypatch.setattr(core, "pg_kwargs", lambda c: {})
    assert core._stored_values(connection, [("t", "c")], {}) == expected
