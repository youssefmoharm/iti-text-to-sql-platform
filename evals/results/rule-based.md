# Text-to-SQL accuracy: rule-based

**16 of 100 questions answered correctly (16%).** 95% confidence interval: 10% to 24%.

Run on 2026-12-25, evaluation version `fb321d15ce8c6949`. Method and limits: [evals/README.md](../README.md).

| Kind of question | Correct | Questions |
| --- | ---: | ---: |
| single table | 11 | 27 |
| join | 5 | 32 |
| dates | 0 | 14 |
| missing or excluded | 0 | 7 |
| multi-step | 0 | 20 |

| Database | Correct | Questions |
| --- | ---: | ---: |
| sales | 13 | 40 |
| company | 3 | 60 |

| Why it failed | Questions |
| --- | ---: |
| The query ran but returned the wrong data | 84 |

## Questions it got wrong

- `s05` List the names of our customers in Jordan. The query ran but returned the wrong data.
- `s06` How many different countries are our customers in? The query ran but returned the wrong data.
- `s13` What is the average order amount for each order status? The query ran but returned the wrong data.
- `s15` Which customer has the highest total order amount? The query ran but returned the wrong data.
- `s16` How much did we invoice in 2026? The query ran but returned the wrong data.
- `s17` How many invoices were issued in October 2026? The query ran but returned the wrong data.
- `s18` Show the total invoice value for each month of 2026. The query ran but returned the wrong data.
- `s19` How many orders were placed in the first quarter of 2026? The query ran but returned the wrong data.
- `s20` Which customers have never been invoiced? The query ran but returned the wrong data.
- `s21` Which customers have at least one overdue invoice? The query ran but returned the wrong data.
- `s22` What is the total value of invoices that have not been paid yet? The query ran but returned the wrong data.
- `s23` Which customers have been invoiced but never placed an order? The query ran but returned the wrong data.
- `s24` Which countries have a total invoice value above 30 million? The query ran but returned the wrong data.
- `s25` What percentage of our invoices are overdue? The query ran but returned the wrong data.
- `s26` Which customers have an average invoice value above the overall average invoice value? The query ran but returned the wrong data.
- `s27` For each country, show the total invoice value and the total order amount. The query ran but returned the wrong data.
- `s29` When was our most recent invoice issued? The query ran but returned the wrong data.
- `s30` How many enterprise customers do we have in Egypt? The query ran but returned the wrong data.
- `s31` What is the total value of paid invoices from mid-market customers? The query ran but returned the wrong data.
- `s33` Which customers have more than 10 invoices? The query ran but returned the wrong data.
- `s34` Which month of 2026 had the highest total invoice value? The query ran but returned the wrong data.
- `s35` Show the total amount of completed orders by customer segment, from highest to lowest. The query ran but returned the wrong data.
- `s36` Among customers with at least one invoice, what is the average number of invoices per customer? The query ran but returned the wrong data.
- `s37` What percentage of our total invoice value comes from customers in Egypt? The query ran but returned the wrong data.
- `s38` What is the difference between the total value of paid invoices and the total amount of completed orders? The query ran but returned the wrong data.
- `s39` How many more invoices did we issue in 2025 than in 2026? The query ran but returned the wrong data.
- `s40` List pending orders above 500,000 with the customer name and the amount. The query ran but returned the wrong data.
- `c02` What is the average salary? The query ran but returned the wrong data.
- `c03` How many employees work in each department? The query ran but returned the wrong data.
- `c04` What is the average salary in the Engineering department? The query ran but returned the wrong data.
- `c05` Who is the highest paid employee? The query ran but returned the wrong data.
- `c06` List our departments and their budgets, largest budget first. The query ran but returned the wrong data.
- `c07` Which employees report directly to the Chief Executive? The query ran but returned the wrong data.
- `c08` Which employees earn more than their manager? The query ran but returned the wrong data.
- `c09` How many employees were hired in 2024? The query ran but returned the wrong data.
- `c10` Who has been with the company the longest? The query ran but returned the wrong data.
- `c11` Who is the highest paid employee in each department? The query ran but returned the wrong data.
- `c12` Which departments spend more than 500,000 on salaries in total? The query ran but returned the wrong data.
- `c13` How many employees earn more than the company average salary? The query ran but returned the wrong data.
- `c14` Which manager has the most direct reports? The query ran but returned the wrong data.
- `c15` How many products are discontinued? The query ran but returned the wrong data.
- `c16` What is our most expensive product that is still being sold? The query ran but returned the wrong data.
- `c17` How many products do we have in each category? The query ran but returned the wrong data.
- `c19` List the products supplied by German suppliers. The query ran but returned the wrong data.
- `c20` Which suppliers don't supply any products? The query ran but returned the wrong data.
- `c21` Which products have never been ordered? The query ran but returned the wrong data.
- `c22` How many units do we have in stock in Alexandria? The query ran but returned the wrong data.
- `c23` What is the total stock in each warehouse city? The query ran but returned the wrong data.
- `c24` What percentage of its capacity is each warehouse using? The query ran but returned the wrong data.
- `c25` What is the total value of our stock at current product prices? The query ran but returned the wrong data.
- `c26` Which five products have the most units in stock across all warehouses? The query ran but returned the wrong data.
- `c27` Which discontinued products do we still have in stock? The query ran but returned the wrong data.
- `c28` How many orders came through each sales channel? The query ran but returned the wrong data.
- `c29` How many delivered orders were placed online? The query ran but returned the wrong data.
- `c30` How many orders were placed on each day of the first week of March 2026 (1 to 7 March)? The query ran but returned the wrong data.
- `c31` How many orders did we get between 1 June 2026 and 30 June 2026, including both days? The query ran but returned the wrong data.
- `c32` Compare the number of orders in 2025 and 2026. The query ran but returned the wrong data.
- `c33` What is the total sales value after discount? The query ran but returned the wrong data.
- `c34` What is the total sales value after discount, leaving out cancelled orders? The query ran but returned the wrong data.
- `c35` Rank the product categories by total units ordered, highest first. The query ran but returned the wrong data.
- `c36` Which 3 customers ordered the most units in total? The query ran but returned the wrong data.
- `c37` Which salesperson handled the most orders? The query ran but returned the wrong data.
- `c38` Which employees in the Sales department have never handled an order? The query ran but returned the wrong data.
- `c39` What is the average number of products (order lines) per order? The query ran but returned the wrong data.
- `c40` What is the average order value after discount? The query ran but returned the wrong data.
- `c41` What is the largest order by total value after discount? Show the order id and its value. The query ran but returned the wrong data.
- `c43` How much have we refunded in total? The query ran but returned the wrong data.
- `c44` How much did we refund in 2026 for damaged items? The query ran but returned the wrong data.
- `c45` What is the total refund amount by product category? The query ran but returned the wrong data.
- `c46` What percentage of order lines were returned? The query ran but returned the wrong data.
- `c47` What percentage of all orders were cancelled? The query ran but returned the wrong data.
- `c48` What is the best-selling product by units in the Kitchen category? The query ran but returned the wrong data.
- `c49` What is the best-selling product by units in each category? The query ran but returned the wrong data.
- `c50` Which suppliers supply products in more than 3 different categories? The query ran but returned the wrong data.
- `c51` Which products cost more than the average price of their own category? The query ran but returned the wrong data.
- `c52` How many products do we buy from each supplier country? The query ran but returned the wrong data.
- `c53` Which products cost between 100 and 150? The query ran but returned the wrong data.
- `c54` Find all products with "lamp" in the name. The query ran but returned the wrong data.
- `c55` Which products are not stocked in the Cairo warehouse at all? The query ran but returned the wrong data.
- `c56` What was the total sales value after discount for each quarter of 2025? The query ran but returned the wrong data.
- `c57` What is the median salary? The query ran but returned the wrong data.
- `c58` What is the second highest salary in the company? The query ran but returned the wrong data.
- `c59` How many products were ordered in January 2026 but not in February 2026? The query ran but returned the wrong data.
- `c60` Show the number of orders and the average discount percent of their order lines for each sales channel. The query ran but returned the wrong data.
