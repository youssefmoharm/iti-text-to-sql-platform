"""The accuracy evaluation is only worth quoting if its scoring is right."""
from datetime import date, datetime, timezone
from decimal import Decimal

import httpx
import pytest

from evals import run
from evals.scoring import matches, wilson


def test_ignores_column_order_extra_columns_and_row_order():
    expected = [("Egypt", Decimal("10.00")), ("Jordan", Decimal("5.50"))]
    assert matches(expected, [[5.5, 2, "Jordan"], [10, 7, "Egypt"]])


def test_values_must_belong_to_the_same_row():
    assert not matches([("Egypt", 10), ("Jordan", 5)], [["Egypt", 5], ["Jordan", 10]])


@pytest.mark.parametrize("actual", [[], [["Egypt"]], [["Egypt"], ["Jordan"], ["Qatar"]], [["Egypt"], ["Egypt"]]])
def test_missing_extra_or_repeated_rows_are_wrong(actual):
    assert not matches([("Egypt",), ("Jordan",)], actual)


def test_missing_column_is_wrong():
    assert not matches([("Egypt", 10)], [["Egypt"]])


def test_row_order_counts_only_when_asked():
    expected, swapped = [("a", 2), ("b", 1)], [["b", 1], ["a", 2]]
    assert matches(expected, swapped)
    assert not matches(expected, swapped, ordered=True)


def test_rounding_is_accepted_but_different_numbers_are_not():
    assert matches([(Decimal("14.6198830"),)], [[14.62]])
    assert not matches([(Decimal("14.6198830"),)], [[14.6]])
    assert not matches([(75,)], [[74]])


def test_dates_match_their_midnight_timestamps():
    assert matches([(date(2026, 11, 1),)], [["2026-11-01T00:00:00+00:00"]])
    assert matches([(datetime(2026, 11, 1, tzinfo=timezone.utc),)], [["2026-11-01"]])
    assert not matches([(date(2026, 11, 1),)], [["2026-11-01T09:30:00"]])


def test_null_is_not_zero_and_true_is_not_one():
    assert not matches([(None,)], [[0]])
    assert not matches([(True,)], [[1]])


def test_wilson_interval():
    low, high = wilson(80, 100)
    assert round(low, 3) == 0.711 and round(high, 3) == 0.867


@pytest.mark.parametrize("name, size", [("main", 100), ("heldout", 60)])
def test_question_sets_are_well_formed(name, size):
    questions = run.load_questions(name)
    assert len(questions) == size
    assert len({q["id"] for q in questions}) == len({q["question"] for q in questions}) == size
    assert all(q["db"] in run.data.DATABASES and q["gold"] for q in questions)


def http_error(status, **headers):
    response = httpx.Response(status, headers=headers, request=httpx.Request("POST", "https://llm.invalid"))
    return httpx.HTTPStatusError("failed", request=response.request, response=response)


def test_rate_limits_are_retried(monkeypatch):
    waits = []
    monkeypatch.setattr(run.time, "sleep", waits.append)
    replies = iter([http_error(429, **{"retry-after": "7"}), "answer"])

    def call(messages, temperature):
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    model = run.PatientModel(call, 0)
    assert model([]) == "answer"
    assert 8 in waits
    model.check()


@pytest.mark.parametrize("error", [http_error(401), http_error(429, **{"retry-after": "4000"}), httpx.ReadTimeout("slow")])
def test_provider_failure_stops_the_run_instead_of_being_scored(monkeypatch, error):
    monkeypatch.setattr(run.time, "sleep", lambda seconds: None)

    def call(messages, temperature):
        raise error

    model = run.PatientModel(call, 0)
    monkeypatch.setattr(run.core, "describe_schema", lambda *args: None)
    monkeypatch.setattr(run.core, "llm", model)
    monkeypatch.setattr(run.core.settings, "llm_base_url", "https://llm.invalid/v1")
    monkeypatch.setattr(run.core.settings, "llm_model", "test/model")
    monkeypatch.setattr(run.core.settings, "llm_fallback_models", [])
    with pytest.raises(run.ProviderUnavailable):
        run.ask({"question": "How many invoices are there?", "db": "company"}, None, {"invoices": ["id"]}, {}, {}, model)
