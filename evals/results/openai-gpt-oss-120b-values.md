# Text-to-SQL accuracy: openai/gpt-oss-120b

**98 of 100 questions answered correctly (98%).** 95% confidence interval: 93% to 99%.

Run on 2026-12-28, evaluation version `706c908425911c32`. Method and limits: [evals/README.md](../README.md).

| Kind of question | Correct | Questions |
| --- | ---: | ---: |
| single table | 27 | 27 |
| join | 31 | 32 |
| dates | 13 | 14 |
| missing or excluded | 7 | 7 |
| multi-step | 20 | 20 |

| Database | Correct | Questions |
| --- | ---: | ---: |
| sales | 40 | 40 |
| company | 58 | 60 |

| Why it failed | Questions |
| --- | ---: |
| The query ran but returned the wrong data | 1 |
| PostgreSQL could not run the query | 1 |

## Questions it got wrong

- `c27` Which discontinued products do we still have in stock? The query ran but returned the wrong data.
- `c44` How much did we refund in 2026 for damaged items? PostgreSQL could not run the query (column "returns.reason" must appear in the GROUP BY clause or be used in an aggregate function).
