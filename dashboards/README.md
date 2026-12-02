# Dashboard: "Olist sales, delivery & data health"

Built in Databricks (Dashboards > Create dashboard). Run `sql/01_views.sql` first, then add these datasets
(Data tab > Add SQL dataset; if you use the `workspace` catalog, replace `olist.` with `workspace.`). Each page below lists its tiles; the fastest way to build a page is to paste the
listed tiles into the Genie box on the empty page and fix anything it gets wrong in the right-hand panel.

| Dataset | SQL |
| --- | --- |
| kpis | `SELECT * FROM olist.gold.v_kpis` |
| monthly | `SELECT * FROM olist.gold.v_monthly_revenue WHERE month BETWEEN '2016-09-01' AND '2018-08-01'` |
| categories | `SELECT * FROM olist.gold.v_category_sales` |
| state_sales | `SELECT * FROM olist.gold.v_state_sales` |
| states | `SELECT * FROM olist.gold.v_delivery_by_state` |
| sellers | `SELECT * FROM olist.gold.v_seller_performance WHERE orders >= 30` |
| risk | `SELECT * FROM olist.gold.v_open_order_risk` |
| dq | `SELECT * FROM olist.gold.v_dq_health` |
| tests | `SELECT * FROM olist.gold.v_test_results` |
| freshness | `SELECT * FROM olist.gold.v_table_freshness` |

The `monthly` filter keeps the line chart to the real 2016–2018 history; without it the chart draws a straight
line from Aug 2018 to the simulated orders of today.

**Page 1 - Sales**
- Counters (`kpis`): revenue, orders, customers, average order value, repeat-customer %
- Line: revenue by month (`monthly`)
- Bar: top 10 categories by revenue; table with orders, revenue and average review (`categories`)
- Bar: revenue by customer state, top 15 (`state_sales`)

**Page 2 - Delivery & AI**
- Counters (`risk`): open orders scored; high-risk open orders (`risk_band = 'high'`)
- Bar: open orders by risk band (`risk`)
- Bar: late delivery % by customer state (`states`)
- Bar: sellers with the highest late % (`sellers`, at least 30 orders, top 15)
- Table: riskiest open orders with `top_reasons` (`risk`)

**Page 3 - Data health**
- Counters: rows quarantined in the latest run (`dq`); tests passed out of total (`tests`); failed tests (`tests`, `status = 'fail'`)
- Line: quarantine % by run and table (`dq`)
- Table: latest data tests with status and failing rows (`tests`)
- Table: freshness per table, hours since last load (`freshness`)
- Table: pipeline runs (`dq`)

After publishing, use the dashboard's **Export** to save the `.lvdash.json` file into this folder so it is
versioned in Git.
