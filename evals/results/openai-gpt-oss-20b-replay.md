# Text-to-SQL accuracy: openai/gpt-oss-20b

**84 of 100 questions answered correctly (84%).** 95% confidence interval: 76% to 90%.

Run on 2026-12-25, evaluation version `fb321d15ce8c6949`. Method and limits: [evals/README.md](../README.md).

No new model calls: this replays the SQL recorded on 2026-12-25 (version `2a6c8651de8cbb86`), so any difference from that report comes from the platform, not the model.

| Kind of question | Correct | Questions |
| --- | ---: | ---: |
| single table | 24 | 27 |
| join | 24 | 32 |
| dates | 12 | 14 |
| missing or excluded | 6 | 7 |
| multi-step | 18 | 20 |

| Database | Correct | Questions |
| --- | ---: | ---: |
| sales | 28 | 40 |
| company | 56 | 60 |

| Why it failed | Questions |
| --- | ---: |
| The query ran but returned the wrong data | 11 |
| The platform's SQL validator refused the query | 5 |

## Questions it got wrong

- `s04` How many invoices are overdue? The query ran but returned the wrong data.
- `s09` How many orders were cancelled? The query ran but returned the wrong data.
- `s14` Who are our top 5 customers by total invoice value? The platform's SQL validator refused the query (Masked column can only be selected directly: customers.email).
- `s15` Which customer has the highest total order amount? The platform's SQL validator refused the query (Masked column can only be selected directly: customers.email).
- `s21` Which customers have at least one overdue invoice? The platform's SQL validator refused the query (Masked column can only be selected directly: customers.email).
- `s23` Which customers have been invoiced but never placed an order? The platform's SQL validator refused the query (Masked column can only be selected directly: customers.email).
- `s25` What percentage of our invoices are overdue? The query ran but returned the wrong data.
- `s27` For each country, show the total invoice value and the total order amount. The query ran but returned the wrong data.
- `s30` How many enterprise customers do we have in Egypt? The query ran but returned the wrong data.
- `s31` What is the total value of paid invoices from mid-market customers? The query ran but returned the wrong data.
- `s32` How many overdue invoices are there in each country? The query ran but returned the wrong data.
- `s33` Which customers have more than 10 invoices? The platform's SQL validator refused the query (Masked column can only be selected directly: customers.email).
- `c27` Which discontinued products do we still have in stock? The query ran but returned the wrong data.
- `c31` How many orders did we get between 1 June 2026 and 30 June 2026, including both days? The query ran but returned the wrong data.
- `c52` How many products do we buy from each supplier country? The query ran but returned the wrong data.
- `c56` What was the total sales value after discount for each quarter of 2025? The query ran but returned the wrong data.
