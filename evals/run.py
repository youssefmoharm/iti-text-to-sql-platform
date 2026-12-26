"""Measure how often the platform turns a question into SQL that returns the right answer.

    python -m evals.run --rules      # the built-in rule-based generator, no key needed
    python -m evals.run              # the model set in LLM_BASE_URL / LLM_MODEL / LLM_API_KEY

Every question goes through the same steps as /api/chat: route, generate, validate, add row
filters, run read-only. See evals/README.md for the method.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import psycopg

from app.security import encrypt
from app.services import core
from evals import data
from evals.scoring import matches, wilson

HERE = Path(__file__).resolve().parent
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_ATTEMPTS = 6
LONGEST_WAIT = 120
QUESTION_SETS = {"main": "questions.jsonl", "heldout": "questions_heldout.jsonl"}
REASONS = {
    "wrong_result": "The query ran but returned the wrong data",
    "rejected": "The platform's SQL validator refused the query",
    "sql_error": "PostgreSQL could not run the query",
    "misrouted": "The router did not send the question to the database",
}


class ProviderUnavailable(RuntimeError):
    """The model could not be reached, so there is nothing to score."""


class PatientModel:
    """Wraps core.llm so that provider trouble is retried instead of scored.

    In production a failed call falls back to the rule-based generator. Here that would mix two
    generators into one number, so calls are paced and retried, and the run stops if that fails.
    """

    def __init__(self, call, interval):
        self.call, self.interval, self.last, self.gave_up = call, interval, 0.0, None

    def __call__(self, messages, temperature=0):
        failure = None
        for attempt in range(MAX_ATTEMPTS):
            time.sleep(max(0.0, self.last + self.interval - time.monotonic()))
            self.last = time.monotonic()
            wait = min(2 ** attempt * 2, 60)
            try:
                return self.call(messages, temperature)
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                failure = f"HTTP {status}"
                if status != 429 and status < 500:
                    break
                try:
                    wait = float(error.response.headers.get("retry-after", wait)) + 1
                except ValueError:
                    pass
                if wait > LONGEST_WAIT:
                    failure += f", retry after {wait:.0f} s"
                    break
            except httpx.TransportError as error:
                failure = error.__class__.__name__
            time.sleep(wait)
        # core.safe_llm swallows this exception, so ask() also calls check().
        self.gave_up = failure
        raise ProviderUnavailable(failure)

    def check(self):
        if self.gave_up:
            raise ProviderUnavailable(self.gave_up)


def load_questions(name="main"):
    return [json.loads(line) for line in (HERE / QUESTION_SETS[name]).read_text(encoding="utf-8").splitlines() if line]


def fingerprint(questions="main"):
    """Identifies the questions, data and rules, so results from different versions are never mixed."""
    digest = hashlib.sha256()
    for path in (HERE / QUESTION_SETS[questions], HERE / "data.py", HERE / "company.sql", HERE / "clinic.sql", HERE / "scoring.py",
                 HERE.parent / "demo" / "init-business.sql", HERE.parent / "app" / "services" / "core.py"):
        digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def connection(admin, database):
    """What a registered database connection looks like to the platform."""
    return SimpleNamespace(host=admin["host"], port=admin["port"], database_name=data.DATABASES[database],
                           username=data.READER, encrypted_password=encrypt(data.READER_PASSWORD),
                           ssl_enabled=False, connection_options={"schemas": ["public"]})


def readable_schema(conn):
    schema, types = defaultdict(list), defaultdict(dict)
    for _, table, _, column, kind, *_ in core.discover(conn)["columns"]:
        schema[table].append(column)
        types[table][column] = kind
    return dict(schema), dict(types)


def expected_results(admin, question):
    settings = {**admin, "dbname": data.DATABASES[question["db"]], "options": "-c search_path=gold -c TimeZone=UTC"}
    with psycopg.connect(**settings) as conn:
        return [conn.execute(query).fetchall() for query in question["gold"]]


def ask(question, conn, schema, types, filters, model=None, recorded=None):
    """Run one question through the platform. Returns (rows or None, details).

    ``recorded`` is an earlier result whose SQL is used again instead of generating new SQL."""
    masks = data.MASKS[question["db"]]
    details = {"engine": None, "sql": None, "outcome": None, "error": None}
    if core.classify(question["question"], True, False) not in {"database", "hybrid"}:
        return None, {**details, "outcome": "misrouted"}
    if recorded:
        raw, details["engine"] = recorded["sql"], recorded["engine"]
    else:
        description = core.describe_schema(conn, schema, types, filters, masks) if model else None
        raw, details["engine"] = core.generate_sql(question["question"], schema, description)
    if model:
        model.check()
    details["sql"] = raw
    try:
        safe, *_ = core.validate_sql(raw, schema, filters, masked=masks)
    except Exception as error:  # chat_run treats any validator failure as a rejection
        return None, {**details, "outcome": "rejected", "error": str(error)[:300]}
    try:
        rows, _ = core.execute(conn, safe)
    except Exception as error:
        return None, {**details, "outcome": "sql_error", "error": str(error)[:300]}
    return [list(row.values()) for row in rows], details


def score(question, rows, details, expected):
    if details["outcome"] is None:
        ordered = question.get("ordered", False)
        details["outcome"] = "correct" if any(matches(answer, rows, ordered) for answer in expected) else "wrong_result"
    return {"id": question["id"], "db": question["db"], "kind": question["kind"], "question": question["question"], **details}


def report(run):
    results = run["results"]
    total, correct = len(results), sum(r["outcome"] == "correct" for r in results)
    low, high = wilson(correct, total)
    suffix = ", held-out questions" if run.get("questions") == "heldout" else ""
    lines = [f"# Text-to-SQL accuracy: {run['generator']}{suffix}", "",
             f"**{correct} of {total} questions answered correctly ({100 * correct / total:.0f}%).** "
             f"95% confidence interval: {100 * low:.0f}% to {100 * high:.0f}%.", "",
             f"Run on {run['finished_at'][:10]}, evaluation version `{run['fingerprint']}`. Method and limits: "
             "[evals/README.md](../README.md).", ""]
    if run.get("replayed_from"):
        lines += [f"No new model calls: this replays the SQL recorded on {run['replayed_from']['finished_at'][:10]} (version "
                  f"`{run['replayed_from']['fingerprint']}`), so any difference from that report comes from the platform, not the model.", ""]
    fallbacks = sum(r["engine"] == "rules" for r in results)
    if run["generator"] != "rule-based" and fallbacks:
        lines += [f"In {fallbacks} of these the model's reply held no usable SQL, so the platform's rule-based generator answered.", ""]
    for title, key in (("Kind of question", "kind"), ("Database", "db")):
        lines += [f"| {title} | Correct | Questions |", "| --- | ---: | ---: |"]
        groups = defaultdict(list)
        for result in results:
            groups[result[key]].append(result["outcome"] == "correct")
        lines += [f"| {name} | {sum(hits)} | {len(hits)} |" for name, hits in groups.items()] + [""]
    failures = Counter(r["outcome"] for r in results if r["outcome"] != "correct")
    if failures:
        lines += ["| Why it failed | Questions |", "| --- | ---: |"]
        lines += [f"| {REASONS[name]} | {count} |" for name, count in failures.most_common()]
        lines += ["", "## Questions it got wrong", ""]
        for r in results:
            if r["outcome"] != "correct":
                note = f" ({r['error'].splitlines()[0]})" if r["error"] else ""
                lines.append(f"- `{r['id']}` {r['question']} {REASONS[r['outcome']]}{note}.")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rules", action="store_true", help="measure the rule-based generator instead of the model")
    parser.add_argument("--replay", type=Path, metavar="RESULTS.json",
                        help="reuse the SQL of an earlier run, to measure a change in validation or execution without model calls")
    parser.add_argument("--set", choices=QUESTION_SETS, default="main", help="which questions to ask (default main)")
    parser.add_argument("--interval", type=float, default=10, help="seconds between model calls (default 10, for free-tier limits)")
    parser.add_argument("--limit", type=int, help="stop after this many questions; run again to continue (for daily request limits)")
    parser.add_argument("--out", type=Path, default=HERE / "results")
    args = parser.parse_args()
    admin = {"host": os.getenv("EVAL_PGHOST", "localhost"), "port": int(os.getenv("EVAL_PGPORT", "5432")),
             "user": os.getenv("EVAL_PGUSER", "postgres"), "password": os.getenv("EVAL_PGPASSWORD") or None, "dbname": "postgres"}
    if admin["host"] not in LOCAL_HOSTS:
        sys.exit("This drops and recreates databases, so it only runs against a PostgreSQL server on this machine.")

    model, earlier = None, None
    if args.replay:
        earlier = json.loads(args.replay.read_text(encoding="utf-8"))
        generator = earlier["generator"]
    elif args.rules:
        core.settings.llm_base_url = core.settings.llm_model = None
        generator = "rule-based"
    elif core.settings.llm_base_url and core.settings.llm_model:
        generator = core.settings.llm_model
        core.settings.llm_fallback_models = []  # measure one model at a time
        core.llm = model = PatientModel(core.llm, args.interval)
    else:
        sys.exit("Set LLM_BASE_URL, LLM_MODEL and LLM_API_KEY, or pass --rules.")

    data.build(admin)
    connections = {name: connection(admin, name) for name in data.DATABASES}
    readable = {name: readable_schema(conn) for name, conn in connections.items()}
    schemas = {name: schema for name, (schema, _) in readable.items()}
    filters = {name: {t: data.ROW_FILTERS[name] for t, columns in schema.items() if data.ROW_FILTERS[name] and set(data.ROW_FILTERS[name]) <= set(columns)} for name, schema in schemas.items()}

    if core.settings.llm_value_hints:  # a silent failure here would waste a whole run
        shown = json.dumps(core.describe_schema(connections["sales"], *readable["sales"], filters["sales"], data.MASKS["sales"]))
        if "overdue" not in shown or "@" in shown or ".example" in shown:
            sys.exit("The schema description is missing stored values, or shows values it must not.")

    args.out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^a-z0-9.]+", "-", generator.lower()).strip("-") + ("-heldout" if args.set == "heldout" else "") + ("-replay" if earlier else "")
    partial = args.out / f"{stem}.partial.json"
    run = {"generator": generator, "questions": args.set, "fingerprint": fingerprint(args.set), "results": []}
    recorded = {}
    if earlier:
        run["replayed_from"] = {key: earlier[key] for key in ("finished_at", "fingerprint")}
        recorded = {result["id"]: result for result in earlier["results"]}
    if partial.exists():
        saved = json.loads(partial.read_text(encoding="utf-8"))
        if saved["fingerprint"] != run["fingerprint"]:
            sys.exit(f"{partial} was made with a different version. Finish it with that version, or delete it.")
        run = saved
        print(f"Resuming after {len(run['results'])} questions")
    done = {result["id"] for result in run["results"]}
    waiting = [question for question in load_questions(args.set) if question["id"] not in done]
    batch = waiting if args.limit is None else waiting[:args.limit]
    for question in batch:
        db = question["db"]
        try:
            rows, details = ask(question, connections[db], *readable[db], filters[db], model, recorded.get(question["id"]))
        except ProviderUnavailable as error:
            sys.exit(f"Stopped at {question['id']}: the model is unavailable ({error}). Run the same command again to continue.")
        result = score(question, rows, details, expected_results(admin, question))
        run["results"].append(result)
        partial.write_text(json.dumps(run, indent=1), encoding="utf-8")
        print(f"{result['id']} {result['outcome']}", flush=True)

    if len(batch) < len(waiting):
        sys.exit(f"{len(run['results'])} questions done, {len(waiting) - len(batch)} to go. Run the same command again to continue.")
    run["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (args.out / f"{stem}.json").write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    text = report(run)
    (args.out / f"{stem}.md").write_text(text, encoding="utf-8")
    partial.unlink(missing_ok=True)
    print("\n" + text.split("\n## ")[0])


if __name__ == "__main__":
    main()
