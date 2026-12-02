# Dashboard guide: what each chart shows

Owner: **Alaa Ebaid Abdelaziz Ahmed** · Team 228 · Code: `sql/`, `dashboards/`, `app/`

The same three pages exist in three places:
the **Databricks dashboard** (live), the **Power BI report** (`dashboards/olist_report.pbix`) and the public
**Streamlit app** (https://olist-lakehouse.streamlit.app, demo mode on a 3,000-order sample).
All of them read only the gold layer, through the SQL views in `sql/01_views.sql`.

## Page 1: Sales — "How is the business doing?"

| Chart | Shows | View |
| --- | --- | --- |
| Counters | Revenue, orders, customers, average order value, repeat-customer % | `v_kpis` |
| Revenue by month | Growth from 2016 to Aug 2018 (stops there because Sep–Oct 2018 have only a handful of orders) | `v_monthly_revenue` |
| Top 10 categories | Revenue per category, plus a table with orders and average review | `v_category_sales` |
| Revenue by state | Top 15 customer states (São Paulo leads) | `v_state_sales` |

## Page 2: Delivery & AI — "Which orders will be late, and why?"

| Chart | Shows | View |
| --- | --- | --- |
| Counters | Open orders scored; high-risk open orders | `v_open_order_risk` |
| Orders by risk band | How many open orders are low / medium / high | `v_open_order_risk` |
| Late % by customer state | Far northern states are late most often | `v_delivery_by_state` |
| Sellers with most late deliveries | Sellers with at least 30 orders | `v_seller_performance` |
| Riskiest open orders | Each order with its risk score and top 3 reasons | `v_open_order_risk` |

## Page 3: Data health — "Can I trust today's numbers?"

| Chart | Shows | View |
| --- | --- | --- |
| Counters | Rows quarantined, tests passed, failed tests | `v_dq_health`, `v_test_results` |
| Quarantine % by run | Data quality over time per table | `v_dq_health` |
| Data tests | Latest result of the 23 gold tests | `v_test_results` |
| Freshness | Hours since each table was last loaded | `v_table_freshness` |

## Alerts

Three SQL alerts run at 04:00 Cairo after the daily job (`sql/03_alerts.sql`): a quarantine spike (more than 2% of a
table's rows failed rules), stale data (no new fact rows for 26 hours) and too many high-risk orders (more than 50).

## Numbers from the 2 Dec 2026 run

| Headline number | Value |
| --- | --- |
| Orders (Sales page) | 101.2K |
| Revenue (Sales page) | R$ 16.35M |
| Average order value | R$ 161.52 |
| Repeat customers | 6.0% |
| Open orders scored / high risk (Delivery & AI page) | 3,000 / 631 |
| Failed tests / rows quarantined (Data health page) | 0 / 0 |

Screenshots of every page: `docs/screenshots/`.
