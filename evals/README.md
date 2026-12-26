# Accuracy evaluation

Measures one thing: how often the platform turns a plain-English question into SQL that returns the right answer.

## Method

- **100 fixed questions** in [`questions.jsonl`](questions.jsonl), each with one or more known-correct queries. Several are listed where a question has more than one fair reading, such as months shown as `2026-10` or as a date.
- **Two databases**, rebuilt from a fixed seed on every run. `sales` (40 questions) is the hosted demo's database with more rows. `company` (60 questions) is a larger one with ten tables that the prompts were never adjusted for.
- **The same path as `/api/chat`**: route the question, generate SQL, validate it, add the row filters, run it read-only. A query that the validator refuses, or that PostgreSQL can't run, counts as wrong.
- **Results are compared, not SQL text.** The rows must be the same, no more and no fewer. Column names, column order and extra columns are ignored, because the prompt asks the model to show the values it ranked by. Row order counts only when the question asks for one. Numbers may differ by rounding to two decimals.
- **One attempt per question.** If the provider fails or limits the rate, the call is retried. If it stays down, the run stops and can be resumed, so an outage is never scored as an answer.

The questions and correct queries were written, with an AI coding assistant (Claude), and committed before any model was run on them. If a question turns out to be wrong or ambiguous, fix it for every model, say so in the commit and run everything again. The version in each report changes with the questions, data, scoring or SQL pipeline, so results with different versions are not comparable.

## Held-out questions

[`questions_heldout.jsonl`](questions_heldout.jsonl) has 60 more questions, about a third database (`clinic`) with row filters and a masked column. They were committed on 26 December 2026, before the work on showing the model stored values began. The main set's failures were known by then and guided that work, so a higher score on it could just mean the changes fit those questions. The held-out set is the fair test:

- Don't change prompts or code because of a held-out answer. Use the main set for that.
- Report held-out results before and after a change, each from a single run.
- Once its failures have been used to improve the platform, it stops being held out and needs replacing.

```bash
python -m evals.run --set heldout
```

## What the number doesn't cover

- Questions about uploaded documents, or that mix documents with data.
- The wording of the written answer. Only the data behind it is checked.
- Follow-up questions, relative dates ("last month"), typos, and languages other than English.
- Very large or badly named schemas. Both databases have clear English names, and this is not a public benchmark such as Spider or BIRD, so don't compare the number with their leaderboards.
- Small differences. With 100 questions the 95% interval is several points either way.

## Running it

It needs a local PostgreSQL server and a superuser on it, because it creates and drops three databases (`text2sql_eval_sales`, `text2sql_eval_company`, `text2sql_eval_clinic`) and a role. It refuses any other host.

```bash
export EVAL_PGHOST=localhost EVAL_PGUSER=postgres EVAL_PGPASSWORD=postgres

python -m evals.run --rules     # the rule-based generator, no key needed

export LLM_BASE_URL=https://api.groq.com/openai/v1 LLM_MODEL=openai/gpt-oss-120b LLM_API_KEY=...
python -m evals.run             # about 17 minutes at the default pace of one call every 10 seconds
```

If the key has a daily request limit, add `--limit 40` and run the same command again the next day; it continues where it stopped.

To see what a change to the validator or to query execution does, replay the SQL of an earlier run. It makes no model calls:

```bash
python -m evals.run --replay evals/results/openai-gpt-oss-120b.json
```

A change to the prompt or the schema given to the model needs a new run instead. Reports are written to `evals/results/`.
