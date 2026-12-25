"""Ask the test questions and save the answers for evals.score.

    python -m evals.run local                       # LLM_* settings, or the rules if none are set
    python -m evals.run live --max-questions 25     # the hosted demo

The live run is meant for a free model quota that visitors share: it is slow on purpose,
asks at most --max-questions, continues where the last run stopped, and stops as soon as the
demo falls back to the rules. Rule-based answers are never saved as model answers.
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from evals.score import load_questions

RESULTS = Path(__file__).with_name("results")


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run_local(path: Path) -> None:
    from app.api.demo import MASKED_COLUMNS
    from app.services.core import generate_sql, settings, validate_sql
    from evals.datasets import TABLES

    filters = {t: {"tenant_code": "demo"} for t in TABLES}
    masks = {t: {c: k for c, k in MASKED_COLUMNS.items() if c in cols} for t, cols in TABLES.items()}
    answers = {}
    for item in load_questions()["accuracy"]:
        raw, engine = generate_sql(item["question"], TABLES)
        answer = {"engine": engine, "generated_sql": raw}
        try:
            answer["sql"] = validate_sql(raw, TABLES, filters, masked=masks)[0]
        except ValueError as error:
            answer["error"] = f"rejected: {error}"
        answers[item["id"]] = answer
    save(path, {"target": "local", "model": settings.llm_model or "rules", "answers": answers})


def ask(client: httpx.Client, question: str) -> dict:
    # A new session per question, so earlier questions cannot influence the answer and the
    # 30-minute token never expires mid-run.
    session = client.post("/api/demo/session").raise_for_status().json()
    response = client.post("/api/chat", headers={"Authorization": f"Bearer {session['access_token']}"},
                           json={"conversation_id": session["conversation_id"], "message": question})
    answer = {"asked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": session["llm_model"]}
    if response.status_code == 400:  # the validator refused the SQL, or PostgreSQL did
        return answer | {"engine": None, "error": response.json()["detail"]}
    body = response.raise_for_status().json()
    sql = body["sql"] or {}
    return answer | {"engine": body["engine"]["sql"], "answer_engine": body["engine"]["answer"], "intent": body["intent"],
                     "sql": sql.get("query"), "rows": sql.get("rows"), "answer": body["answer"], "latency_ms": body["latency_ms"]}


def run_live(path: Path, base_url: str, limit: int, pause: float) -> None:
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"target": base_url, "answers": {}}
    questions = load_questions()
    todo = [q for q in questions["accuracy"] + questions["guardrails"] if q["id"] not in data["answers"]]
    with httpx.Client(base_url=base_url, timeout=90) as client:
        for n, item in enumerate(todo[:limit]):
            if n:
                time.sleep(pause)
            answer = ask(client, item["question"])
            if answer["engine"] == "rules":
                time.sleep(65)  # one retry after the per-minute limit has reset
                answer = ask(client, item["question"])
            if answer["engine"] == "rules":
                print(f"{item['id']}: the demo is answering with the rules; stopping, run again later")
                break
            data["answers"][item["id"]] = answer
            save(path, data)
            print(item["id"], answer.get("sql") or answer.get("error") or answer.get("intent"), flush=True)
    print(f"{len(data['answers'])} answers saved, {len(todo) - min(limit, len(todo))} or more questions left" if len(todo) > limit
          else f"{len(data['answers'])} answers saved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("target", choices=["local", "live"])
    parser.add_argument("--url", default="https://iti-text-to-sql-platform.vercel.app")
    parser.add_argument("--max-questions", type=int, default=25)
    parser.add_argument("--pause", type=float, default=20)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.target == "local":
        run_local(args.out or RESULTS / "rules.json")
    else:
        run_live(args.out or RESULTS / "live.json", args.url, args.max_questions, args.pause)
