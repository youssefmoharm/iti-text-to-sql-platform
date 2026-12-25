# Text-to-SQL accuracy: openai/gpt-oss-20b

**79 of 100 questions answered correctly (79%).** 95% confidence interval: 70% to 86%.

Run on 2026-12-25, evaluation version `2a6c8651de8cbb86`. Method and limits: [evals/README.md](../README.md).

| Kind of question | Correct | Questions |
| --- | ---: | ---: |
| single table | 24 | 27 |
| join | 27 | 32 |
| dates | 12 | 14 |
| missing or excluded | 5 | 7 |
| multi-step | 11 | 20 |

| Database | Correct | Questions |
| --- | ---: | ---: |
| sales | 28 | 40 |
| company | 51 | 60 |

| Why it failed | Questions |
| --- | ---: |
| The query ran but returned the wrong data | 14 |
| The platform's SQL validator refused the query | 7 |

## Questions it got wrong

- `s04` How many invoices are overdue? The query ran but returned the wrong data.
- `s09` How many orders were cancelled? The query ran but returned the wrong data.
- `s20` Which customers have never been invoiced? The query ran but returned the wrong data.
- `s21` Which customers have at least one overdue invoice? The query ran but returned the wrong data.
- `s23` Which customers have been invoiced but never placed an order? The query ran but returned the wrong data.
- `s25` What percentage of our invoices are overdue? The query ran but returned the wrong data.
- `s26` Which customers have an average invoice value above the overall average invoice value? The platform's SQL validator refused the query (Unauthorized column: cust_avg.avg_invoice_value).
- `s27` For each country, show the total invoice value and the total order amount. The query ran but returned the wrong data.
- `s30` How many enterprise customers do we have in Egypt? The query ran but returned the wrong data.
- `s31` What is the total value of paid invoices from mid-market customers? The query ran but returned the wrong data.
- `s32` How many overdue invoices are there in each country? The query ran but returned the wrong data.
- `s36` Among customers with at least one invoice, what is the average number of invoices per customer? The platform's SQL validator refused the query (Unauthorized column: invoice_count).
- `c27` Which discontinued products do we still have in stock? The query ran but returned the wrong data.
- `c31` How many orders did we get between 1 June 2026 and 30 June 2026, including both days? The query ran but returned the wrong data.
- `c39` What is the average number of products (order lines) per order? The platform's SQL validator refused the query (Unauthorized column: order_line_count).
- `c40` What is the average order value after discount? The platform's SQL validator refused the query (Unauthorized column: order_total).
- `c49` What is the best-selling product by units in each category? The platform's SQL validator refused the query (Unauthorized column: product_name).
- `c51` Which products cost more than the average price of their own category? The platform's SQL validator refused the query (Unauthorized column: avg_cat.avg_price).
- `c52` How many products do we buy from each supplier country? The query ran but returned the wrong data.
- `c56` What was the total sales value after discount for each quarter of 2025? The query ran but returned the wrong data.
- `c58` What is the second highest salary in the company? The platform's SQL validator refused the query (Unauthorized column: rn).
