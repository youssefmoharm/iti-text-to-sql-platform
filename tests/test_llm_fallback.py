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
    monkeypatch.setattr(core.settings, "llm_fallback_models", [])
    core._answers.clear()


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


@pytest.fixture
def provider(model_configured, monkeypatch):
    """Answers for every model except those in .limited. Records the models called."""
    monkeypatch.setattr(core.settings, "llm_fallback_models", ["test/backup"])
    core._answers.clear()

    class Provider:
        limited, status = set(), 429

    state = Provider()
    state.called = []

    def post(url, json, **kwargs):
        state.called.append(json["model"])
        request = httpx.Request("POST", url)
        if json["model"] in state.limited:
            return httpx.Response(state.status, request=request)
        return httpx.Response(200, request=request, json={"choices": [{"message": {"content": '{"sql": "SELECT 1 AS x"}'}}]})

    monkeypatch.setattr(core.httpx, "post", post)
    yield state
    core._answers.clear()


def test_backup_model_answers_when_the_first_is_rate_limited(provider):
    provider.limited = {"test/model"}
    assert core.generate_sql("how many invoices", SCHEMA) == ("SELECT 1 AS x", "model")
    assert core.answered_by.get() == "test/backup"
    assert provider.called == ["test/model", "test/backup"]


def test_rules_answer_when_every_model_is_rate_limited(provider):
    provider.limited = {"test/model", "test/backup"}
    assert core.generate_sql("how many invoices", SCHEMA)[1] == "rules"
    assert core.answered_by.get() is None


def test_a_bad_key_is_not_retried_on_the_backup(provider):
    provider.limited, provider.status = {"test/model"}, 401
    assert core.generate_sql("how many invoices", SCHEMA)[1] == "rules"
    assert provider.called == ["test/model"]


def test_repeated_question_is_answered_from_memory(provider):
    for _ in range(3):
        assert core.generate_sql("how many invoices", SCHEMA)[1] == "model"
    assert provider.called == ["test/model"]
    core.generate_sql("how many invoices", {"invoices": ["id"]})
    assert len(provider.called) == 2, "a different permitted schema must not share an answer"


def test_backup_answers_are_not_remembered(provider):
    provider.limited = {"test/model"}
    core.generate_sql("how many invoices", SCHEMA)
    provider.limited = set()
    core.generate_sql("how many invoices", SCHEMA)
    assert provider.called[-1] == "test/model"


def test_raw_line_breaks_in_the_sql_string_are_accepted(model_configured, monkeypatch):
    monkeypatch.setattr(core.httpx, "post", reply('{"sql": "SELECT COUNT(*)\nFROM invoices"}'))
    assert core.generate_sql("how many invoices", SCHEMA) == ("SELECT COUNT(*)\nFROM invoices", "model")
