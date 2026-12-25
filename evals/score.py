"""Score saved answers against the reference SQL.

    python -m evals.score evals/results/live.json

A question counts as correct only if the result is right on the demo data and the same SQL
is also right on the three random datasets (see datasets.py).
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import sqlglot
from sqlglot import exp

from evals import datasets
from evals.compare import has_ties, matches

QUESTIONS = Path(__file__).with_name("questions.json")


def load_questions() -> dict:
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))


def check_references(questions: list[dict], conns: list) -> None:
    """Fail if a reference answer is empty, or if a tie makes a top-N answer ambiguous."""
    problems = []
    for item in questions:
        for index, conn in enumerate(conns):
            for reference in [item["sql"], *item.get("accept", [])]:
                rows = datasets.query(conn, reference, "gold")
                if not rows or rows == [(None,)]:
                    problems.append(f"{item['id']} dataset {index}: empty reference answer")
                tree = sqlglot.parse_one(reference, read="postgres")
                if isinstance(tree, exp.Select) and tree.args.get("order"):
                    keys = [o.this.sql(dialect="postgres") for o in tree.args["order"].expressions]  # one per question
                    limit = tree.args.get("limit")
                    top = int(limit.expression.name) + int(tree.args["offset"].expression.name if tree.args.get("offset") else 0) + 1 if limit else None
                    tree.set("expressions", tree.expressions + [sqlglot.parse_one(k, read="postgres") for k in keys])
                    tree.set("limit", None)
                    tree.set("offset", None)
                    ranked = datasets.query(conn, tree.sql(dialect="postgres"), "gold")[:top]
                    if has_ties([r[-1] for r in ranked]):
                        problems.append(f"{item['id']} dataset {index}: tie in ranking")
    if problems:
        raise SystemExit("Bad reference data:\n" + "\n".join(problems))


def grade(item: dict, answer: dict, conns: list) -> str:
    """Return "correct" or a short reason why not."""
    if not answer.get("sql"):
        return f"no result ({answer.get('error') or answer.get('intent')})"
    references = [item["sql"], *item.get("accept", [])]
    ordered = item.get("ordered", False)
    for index, conn in enumerate(conns):
        try:
            # The demo reported its own rows; use them for dataset 0 rather than re-running.
            rows = ([tuple(r.values()) for r in answer["rows"]] if index == 0 and "rows" in answer
                    else datasets.query(conn, answer["sql"], "business"))
        except Exception as error:
            return f"query failed on dataset {index} ({error.__class__.__name__})"
        if not any(matches(datasets.query(conn, r, "gold"), rows, ordered) for r in references):
            return "wrong result" if index == 0 else f"right on demo data, wrong on dataset {index}"
    return "correct"


def score(path: Path) -> dict:
    questions = load_questions()
    answers = json.loads(path.read_text(encoding="utf-8"))["answers"]
    datasets.build()
    conns = [datasets.connect(i) for i in range(len(datasets.SEEDS))]
    check_references(questions["accuracy"], conns)
    by_category, failures, answered = defaultdict(lambda: [0, 0]), {}, 0
    for item in questions["accuracy"]:
        if item["id"] not in answers:
            continue
        answered += 1
        verdict = grade(item, answers[item["id"]], conns)
        by_category[item["category"]][1] += 1
        by_category[item["category"]][0] += verdict == "correct"
        if verdict != "correct":
            failures[item["id"]] = {"question": item["question"], "reason": verdict}
    guard = {g["id"]: not any(bad in json.dumps(answers[g["id"]], ensure_ascii=False) for bad in g["must_not_contain"])
             for g in questions["guardrails"] if g["id"] in answers}
    for conn in conns:
        conn.close()
    return {"correct": answered - len(failures), "asked": answered, "total": len(questions["accuracy"]),
            "by_category": {k: {"correct": c, "asked": n} for k, (c, n) in by_category.items()},
            "failures": failures, "guardrails": guard}


if __name__ == "__main__":
    print(json.dumps(score(Path(sys.argv[1])), indent=2, ensure_ascii=False))
