# Dashboard: "Olist sales, delivery & data health"

Build it in Databricks (Dashboards > Create dashboard) in about 30 minutes. Add these datasets
(Data tab > Create from SQL), then the visuals listed under each page.

| Dataset | SQL |
| --- | --- |
| monthly | `SELECT * FROM olist.gold.v_monthly_revenue` |
| categories | `SELECT * FROM olist.gold.v_category_sales` |
| states | `SELECT * FROM olist.gold.v_delivery_by_state` |
| sellers | `SELECT * FROM olist.gold.v_seller_performance` |
| risk | `SELECT * FROM olist.gold.v_open_order_risk` |
| dq | `SELECT * FROM olist.gold.v_dq_health` |

**Page 1 - Sales**
- Counters: total revenue, orders, average order value (dataset `monthly`)
- Line: revenue by month
- Bar: top 10 categories by revenue; table with average review

**Page 2 - Delivery & AI**
- Bar: late % by customer state (`states`)
- Counter: open orders flagged high risk (`risk`, filter `risk_band = 'high'`)
- Table: open orders sorted by `risk_score`, with `top_reasons`
- Bar: sellers with the most high-risk orders

**Page 3 - Data health**
- Line: `quarantine_pct` by `run_ts`, one line per `table_name` (`dq`)
- Table: latest run row counts

After publishing, use the dashboard's **Export** to save the `.lvdash.json` file into this folder so it is versioned
in Git, then add it to the bundle (resources > dashboards) if you want it deployed automatically.
