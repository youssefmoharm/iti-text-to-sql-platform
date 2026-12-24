"""A configured model that fails must not break chat: the rule-based path takes over."""
import httpx
import pytest

import app.services.core as core

SCHEMA = {"invoices": ["id", "tenant_code", "invoice_value", "status"]}


@pytest.fixture
def model_configured(monkeypatch):
    monkeypatch.setattr(core.settings, "llm_base_url", "https://llm.invalid/v1")
    monkeypatch.setattr(core.settings, "llm_model", "test/model")
    monkeypatch.setattr(core.settings, "llm_api_key", "k")


def reply(content):
    request = httpx.Request("POST", "https://llm.invalid/v1/chat/completions")
    return lambda *a, **k: httpx.Response(200, request=request, json={"choices": [{"message": {"content": content}}]})


def test_uses_model_sql_when_available(model_configured, monkeypatch):
    monkeypatch.setattr(core.httpx, "post", reply('{"sql": "SELECT COUNT(*) FROM invoices"}'))
    assert core.generate_sql("how many invoices", SCHEMA) == ("SELECT COUNT(*) FROM invoices", "model")


@pytest.mark.parametrize("status", [401, 402, 429, 500])
def test_provider_errors_fall_back_to_rules(model_configured, monkeypatch, status):
    request = httpx.Request("POST", "https://llm.invalid/v1/chat/completions")
    monkeypatch.setattr(core.httpx, "post", lambda *a, **k: httpx.Response(status, request=request))
    sql, engine = core.generate_sql("total invoice value", SCHEMA)
    assert engine == "rules"
    assert 'SUM("invoices"."invoice_value")' in sql


def test_timeout_falls_back_to_rules(model_configured, monkeypatch):
    def boom(*a, **k):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(core.httpx, "post", boom)
    assert core.generate_sql("how many invoices", SCHEMA)[1] == "rules"
    assert core.safe_llm([{"role": "user", "content": "hi"}]) is None


@pytest.mark.parametrize("content", ["not json at all", '{"explanation": "no sql key"}', '{"sql": "  "}'])
def test_unusable_model_output_falls_back_to_rules(model_configured, monkeypatch, content):
    monkeypatch.setattr(core.httpx, "post", reply(content))
    assert core.generate_sql("how many invoices", SCHEMA)[1] == "rules"


def test_no_model_configured_uses_rules():
    assert core.generate_sql("how many invoices", SCHEMA)[1] == "rules"
