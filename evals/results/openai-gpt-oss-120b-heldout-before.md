# Text-to-SQL accuracy: openai/gpt-oss-120b, held-out questions

**49 of 60 questions answered correctly (82%).** 95% confidence interval: 70% to 89%.

Run on 2026-12-26, evaluation version `1db316bc622a1e3a`. Method and limits: [evals/README.md](../README.md).

| Kind of question | Correct | Questions |
| --- | ---: | ---: |
| single table | 14 | 19 |
| missing or excluded | 6 | 6 |
| dates | 8 | 8 |
| join | 10 | 14 |
| multi-step | 11 | 13 |

| Database | Correct | Questions |
| --- | ---: | ---: |
| clinic | 49 | 60 |

| Why it failed | Questions |
| --- | ---: |
| The query ran but returned the wrong data | 10 |
| The platform's SQL validator refused the query | 1 |

## Questions it got wrong

- `h02` How many female patients do we have? The query ran but returned the wrong data.
- `h09` How many patients does each insurance provider cover? The query ran but returned the wrong data.
- `h10` How many appointments did patients miss without cancelling? The query ran but returned the wrong data.
- `h13` How many follow-up visits were completed? The query ran but returned the wrong data.
- `h16` How much was paid by bank transfer? The query ran but returned the wrong data.
- `h34` How many emergency visits did the pediatrics doctors handle? The query ran but returned the wrong data.
- `h40` Which patients have been prescribed insulin? The query ran but returned the wrong data.
- `h41` Which doctors have more than 5 no-shows? The platform's SQL validator refused the query (SQL comments are forbidden).
- `h42` How many appointments did male patients have? The query ran but returned the wrong data.
- `h49` What percentage of appointments are no-shows for each specialty? The query ran but returned the wrong data.
- `h60` What is the difference between the average fee of cardiology and dermatology doctors? The query ran but returned the wrong data.
