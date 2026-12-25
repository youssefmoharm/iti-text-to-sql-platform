"""The scorer decides the published accuracy number, so its rules are pinned down here."""
from datetime import date
from decimal import Decimal

import pytest

from evals.compare import matches
from evals.score import load_questions


@pytest.mark.parametrize("expected,actual", [
    ([(Decimal("5.00"),)], [(5,)]),
    ([(Decimal("1.666666"),)], [(1.67,)]),
    ([("Egypt", 3), ("UAE", 1)], [(1, "UAE"), (3, "Egypt")]),          # row and column order
    ([("Egypt",)], [("Egypt", 3)]),                                    # extra column
    ([(date(2026, 11, 15),)], [("2026-11-15",)]),
])
def test_accepts_equivalent_results(expected, actual):
    assert matches(expected, actual)


@pytest.mark.parametrize("expected,actual", [
    ([(5,)], [(6,)]),
    ([(5,)], []),
    ([("a",), ("b",)], [("a",)]),
    ([("a",)], [("a",), ("b",)]),
    ([("a",)], [("a",), ("a",)]),
    ([("a", 1)], [("a",)]),
    ([("a", 1), ("b", 2)], [("a", 2), ("b", 1)]),                      # right values, wrong pairing
    ([(None,)], [(0,)]),
])
def test_rejects_wrong_results(expected, actual):
    assert not matches(expected, actual)


def test_order_only_matters_when_asked():
    assert matches([("a",), ("b",)], [("b",), ("a",)])
    assert not matches([("a",), ("b",)], [("b",), ("a",)], ordered=True)


def test_question_ids_are_unique():
    questions = load_questions()
    ids = [q["id"] for q in questions["accuracy"] + questions["guardrails"]]
    assert len(ids) == len(set(ids)) and len(questions["accuracy"]) == 50
