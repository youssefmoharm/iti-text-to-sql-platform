"""Decides whether a query result answers the question, by comparing data rather than SQL text."""
from datetime import date, datetime
from decimal import Decimal
from math import sqrt

# Two decimals is how people round averages and percentages, so 14.62 matches 14.6199.
TOLERANCE = 0.0051


def normalise(value):
    """Make equal values look equal: 5, 5.0, Decimal(5) and "5"; a date and its midnight timestamp."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    if isinstance(value, (date, datetime)):
        value = value.isoformat()
    text = str(value).strip()
    head, separator, clock = text.partition("T")
    if separator and clock[:8] == "00:00:00" and clock[8:] in {"", "Z", "+00:00"}:
        return head
    try:
        return float(text)
    except ValueError:
        return text


def _same(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= TOLERANCE
    return type(a) is type(b) and a == b


def _same_rows(expected, actual, ordered):
    if ordered:
        return all(all(map(_same, e, a)) for e, a in zip(expected, actual))
    remaining = list(actual)
    for row in expected:
        match = next((i for i, other in enumerate(remaining) if all(map(_same, row, other))), None)
        if match is None:
            return False
        del remaining[match]
    return True


def matches(expected, actual, ordered=False):
    """True when ``actual`` holds the expected rows, no more and no fewer.

    Column names and column order are ignored. Extra columns are allowed, because the platform's
    prompt tells the model to show the values it ranked or filtered by next to the answer.
    Row order only counts when the question asks for one.
    """
    if len(expected) != len(actual):
        return False
    if not expected:
        return True
    expected = [[normalise(v) for v in row] for row in expected]
    actual = [[normalise(v) for v in row] for row in actual]
    width, available = len(expected[0]), len(actual[0])
    candidates = [[a for a in range(available)
                   if _same_rows([[row[e]] for row in expected], [[row[a]] for row in actual], ordered)]
                  for e in range(width)]

    def assign(chosen):
        if len(chosen) == width:
            return _same_rows(expected, [[row[a] for a in chosen] for row in actual], ordered)
        return any(assign([*chosen, a]) for a in candidates[len(chosen)] if a not in chosen)

    return assign([])


def wilson(correct, total, z=1.96):
    """95% confidence interval for a proportion."""
    if not total:
        return 0.0, 0.0
    p = correct / total
    centre, spread = p + z * z / (2 * total), z * sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return (centre - spread) / (1 + z * z / total), (centre + spread) / (1 + z * z / total)
