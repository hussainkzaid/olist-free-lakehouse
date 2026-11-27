# Genie: ask the data questions in plain English

Genie turns a question such as "which states had the most late deliveries last month?" into SQL on your gold
tables and answers with a table or chart. Setup takes about 15 minutes in the Databricks UI.

> First check that **Genie** appears in the left sidebar of your Free Edition workspace. If it does not, skip this
> part; the dashboard and the Streamlit app cover the same questions.

## 1. Create the space

Genie > **New** > choose your SQL warehouse, then add these tables:

| Table | Why |
| --- | --- |
| `olist.gold.v_sales` | every sale with date, category, customer and store attributes |
| `olist.gold.fact_sales` | the raw fact table (for item-level questions) |
| `olist.gold.dim_customer`, `dim_product`, `dim_store`, `dim_date` | dimensions |
| `olist.gold.v_open_order_risk` | the AI model's risk scores for open orders |
| `olist.gold.v_dq_health` | data-quality results per pipeline run |

Title: **Olist sales assistant**. Description: *Questions about Olist sales, deliveries, sellers and delivery risk.*

## 2. Paste these general instructions

```
- Revenue means SUM(gross_amount) from v_sales. gross_amount = price + freight_value, in Brazilian reais (BRL).
- An order can have several items; count orders with COUNT(DISTINCT order_id).
- "Store" and "seller" mean the same thing (dim_store / store_id).
- Late delivery: is_late = true. Only delivered orders have is_late; ignore NULLs when computing late rates.
- Customers are people: use customer_key / customer_unique_id, never customer_id.
- States are two-letter Brazilian codes (SP = São Paulo, RJ = Rio de Janeiro, MG = Minas Gerais).
- Risk questions use v_open_order_risk; risk_band is low, medium or high.
- Exclude canceled and unavailable orders (v_sales already does).
```

## 3. Add example questions with trusted SQL

Add each as a **SQL query** example so Genie learns the house style:

**Which 5 categories brought the most revenue in 2018?**
```sql
SELECT category, ROUND(SUM(gross_amount), 2) AS revenue
FROM olist.gold.v_sales WHERE year = 2018
GROUP BY category ORDER BY revenue DESC LIMIT 5;
```

**What is the late-delivery rate by state?**
```sql
SELECT customer_state, ROUND(100 * AVG(CAST(is_late AS INT)), 1) AS late_pct, COUNT(*) AS delivered_items
FROM olist.gold.v_sales WHERE is_late IS NOT NULL
GROUP BY customer_state ORDER BY late_pct DESC;
```

**Which sellers have the most high-risk open orders?**
```sql
SELECT store_id, store_state, COUNT(*) AS high_risk_orders
FROM olist.gold.v_open_order_risk WHERE risk_band = 'high'
GROUP BY store_id, store_state ORDER BY high_risk_orders DESC LIMIT 10;
```

## 4. Test it

Try: *"Monthly revenue in 2017 as a line chart"*, *"Average review score for late vs on-time orders"*,
*"How many orders did customers in RJ place?"*, *"Which tables quarantined rows in the last run?"*.
If an answer is wrong, add a better example SQL or an instruction line, then ask again. Share the space with the
`analysts` group so they can use it without writing SQL.
