# Text-to-SQL accuracy: openai/gpt-oss-120b, held-out questions

**56 of 60 questions answered correctly (93%).** 95% confidence interval: 84% to 97%.

Run on 2026-12-27, evaluation version `39bdf415944d3878`. Method and limits: [evals/README.md](../README.md).

| Kind of question | Correct | Questions |
| --- | ---: | ---: |
| single table | 18 | 19 |
| missing or excluded | 6 | 6 |
| dates | 8 | 8 |
| join | 13 | 14 |
| multi-step | 11 | 13 |

| Database | Correct | Questions |
| --- | ---: | ---: |
| clinic | 56 | 60 |

| Why it failed | Questions |
| --- | ---: |
| The query ran but returned the wrong data | 2 |
| The platform's SQL validator refused the query | 2 |

## Questions it got wrong

- `h09` How many patients does each insurance provider cover? The query ran but returned the wrong data.
- `h40` Which patients have been prescribed insulin? The query ran but returned the wrong data.
- `h52` Who has the highest consultation fee in each specialty? The platform's SQL validator refused the query (Wildcard columns are forbidden; select permitted columns explicitly).
- `h54` For each doctor, show the number of appointments and the total amount received. The platform's SQL validator refused the query (Unauthorized column: p.amount).
