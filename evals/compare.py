"""Decides whether a query result answers the question."""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from itertools import permutations

TOLERANCE = 0.01  # so an average rounded to cents still counts


def _number(value):
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def cell(value):
    """Bring database values and JSON values (from the API) to the same form."""
    if _number(value):
        return float(value)
    if isinstance(value, datetime) and value.time() == datetime.min.time():
        return value.date().isoformat()
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, str) and value.endswith("T00:00:00"):
        return value[:10]
    return value


def same_cell(a, b) -> bool:
    if _number(a) and _number(b):
        return abs(a - b) <= TOLERANCE
    return a == b


def _sort_key(row):
    return [(0, "", v) if _number(v) else (1, str(v), 0) for v in row]


def _same_rows(expected, actual, ordered) -> bool:
    if not ordered:
        expected, actual = sorted(expected, key=_sort_key), sorted(actual, key=_sort_key)
    return all(all(map(same_cell, a, b)) for a, b in zip(expected, actual))


def matches(expected: list[tuple], actual: list[tuple], ordered: bool = False) -> bool:
    """True if actual has the same rows as expected.

    Column names and column order do not matter, and extra columns are allowed because the
    app asks the model to show the values it ranks or filters by. Missing columns, missing
    rows, extra rows and (when the question asks for an order) wrong order are all failures.
    """
    expected = [tuple(map(cell, r)) for r in expected]
    actual = [tuple(map(cell, r)) for r in actual]
    if len(expected) != len(actual):
        return False
    if not expected:
        return True
    width, available = len(expected[0]), len(actual[0])
    if available < width:
        return False
    # Only try columns that could hold the expected values on their own.
    def fits(i, j):
        return _same_rows([(r[i],) for r in expected], [(r[j],) for r in actual], ordered)
    options = [[j for j in range(available) if fits(i, j)] for i in range(width)]
    for pick in permutations(range(available), width):
        if all(j in options[i] for i, j in enumerate(pick)) and _same_rows(
                expected, [tuple(r[j] for j in pick) for r in actual], ordered):
            return True
    return False


def has_ties(values: list) -> bool:
    return any(n > 1 for n in Counter(map(cell, values)).values())
