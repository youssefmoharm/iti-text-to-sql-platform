# Text-to-SQL accuracy: openai/gpt-oss-120b

**82 of 100 questions answered correctly (82%).** 95% confidence interval: 73% to 88%.

Run on 2026-12-25, evaluation version `2a6c8651de8cbb86`. Method and limits: [evals/README.md](../README.md).

| Kind of question | Correct | Questions |
| --- | ---: | ---: |
| single table | 25 | 27 |
| join | 26 | 32 |
| dates | 13 | 14 |
| missing or excluded | 6 | 7 |
| multi-step | 12 | 20 |

| Database | Correct | Questions |
| --- | ---: | ---: |
| sales | 31 | 40 |
| company | 51 | 60 |

| Why it failed | Questions |
| --- | ---: |
| The query ran but returned the wrong data | 11 |
| The platform's SQL validator refused the query | 7 |

## Questions it got wrong

- `s04` How many invoices are overdue? The query ran but returned the wrong data.
- `s20` Which customers have never been invoiced? The query ran but returned the wrong data.
- `s21` Which customers have at least one overdue invoice? The query ran but returned the wrong data.
- `s25` What percentage of our invoices are overdue? The query ran but returned the wrong data.
- `s27` For each country, show the total invoice value and the total order amount. The query ran but returned the wrong data.
- `s30` How many enterprise customers do we have in Egypt? The query ran but returned the wrong data.
- `s31` What is the total value of paid invoices from mid-market customers? The query ran but returned the wrong data.
- `s32` How many overdue invoices are there in each country? The query ran but returned the wrong data.
- `s36` Among customers with at least one invoice, what is the average number of invoices per customer? The platform's SQL validator refused the query (Unauthorized column: inv_cnt).
- `c07` Which employees report directly to the Chief Executive? The platform's SQL validator refused the query (Unauthorized column: ce.id).
- `c27` Which discontinued products do we still have in stock? The query ran but returned the wrong data.
- `c31` How many orders did we get between 1 June 2026 and 30 June 2026, including both days? The query ran but returned the wrong data.
- `c34` What is the total sales value after discount, leaving out cancelled orders? The query ran but returned the wrong data.
- `c39` What is the average number of products (order lines) per order? The platform's SQL validator refused the query (Unauthorized column: product_count).
- `c40` What is the average order value after discount? The platform's SQL validator refused the query (Unauthorized column: order_total).
- `c49` What is the best-selling product by units in each category? The platform's SQL validator refused the query (Unauthorized column: category_name).
- `c51` Which products cost more than the average price of their own category? The platform's SQL validator refused the query (Unauthorized column: avg_cat.avg_unit_price).
- `c59` How many products were ordered in January 2026 but not in February 2026? The platform's SQL validator refused the query (Unauthorized column: jan.product_id).
