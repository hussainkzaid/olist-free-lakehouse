# Power BI report on the gold layer (free)

Power BI Desktop is free on Windows. It reads the gold star schema from the Databricks SQL warehouse, so the
report shows the same numbers as the Databricks dashboard. Publishing to the Power BI Service needs a paid licence;
for the project, share the `.pbix` file and screenshots instead. The finished report is in
[`dashboards/olist_report.pbix`](../dashboards/olist_report.pbix); the revenue-by-month line is filtered to
dates on or before 31 Aug 2018, because Sep–Oct 2018 hold only a handful of orders.

## 1. Connect

1. Install **Power BI Desktop** from the Microsoft Store.
2. In Databricks: avatar > **Settings** > **Developer** > **Access tokens** > **Generate new token**.
   Name `powerbi`, scope **BI Tools**, 90 days. Copy the token (starts with `dapi`). Do not commit it.
3. In Power BI: **Get data** > **More…** > search **Databricks** > **Azure Databricks** (it also works for Databricks on AWS).
   - Server hostname: `dbc-965942ae-6cb4.cloud.databricks.com`
   - HTTP path: `/sql/1.0/warehouses/5ac6e77b8d21e77f` (SQL Warehouses > your warehouse > Connection details)
   - Data connectivity mode: **Import** (fast, and the warehouse does not need to stay on while you present)
4. Sign in with **Personal Access Token** and paste the token.
5. In the navigator open `olist` > `gold` and tick:
   - Star schema: `fact_sales`, `dim_date`, `dim_customer`, `dim_product`, `dim_store`
   - Ready-made views: `v_open_order_risk`, `v_dq_health`, `v_test_results`, `v_table_freshness`
6. **Transform data** (Power Query) > on `fact_sales`, filter `order_status` to exclude `canceled` and `unavailable`
   (the same rule as `gold.v_sales`), then **Close & Apply**.

## 2. Model (Model view, 3rd icon on the left)

Power BI usually detects these; check each one is **many-to-one, single direction**, from the fact to the dimension:

| From (many) | To (one) |
| --- | --- |
| `fact_sales[order_date_key]` | `dim_date[date_key]` |
| `fact_sales[customer_key]` | `dim_customer[customer_key]` |
| `fact_sales[product_key]` | `dim_product[product_key]` |
| `fact_sales[store_key]` | `dim_store[store_key]` |

Then right-click `dim_date` > **Mark as date table** > column `date`. Hide the key columns in report view.
`dim_store` is the sellers table: Olist is a marketplace with no shops, so each seller acts as a store.

## 3. Measures (on `fact_sales`, New measure)

```DAX
Revenue = SUM ( fact_sales[gross_amount] )
Orders = DISTINCTCOUNT ( fact_sales[order_id] )
Customers = DISTINCTCOUNT ( fact_sales[customer_key] )
Avg Order Value = DIVIDE ( [Revenue], [Orders] )
Late % =
    DIVIDE (
        CALCULATE ( DISTINCTCOUNT ( fact_sales[order_id] ), fact_sales[is_late] = TRUE () ),
        CALCULATE ( DISTINCTCOUNT ( fact_sales[order_id] ), NOT ISBLANK ( fact_sales[is_late] ) )
    )
Avg Review = AVERAGE ( fact_sales[review_score] )
Repeat Customer % =
    VAR c = SUMMARIZE ( fact_sales, fact_sales[customer_key], "n", DISTINCTCOUNT ( fact_sales[order_id] ) )
    RETURN DIVIDE ( COUNTROWS ( FILTER ( c, [n] > 1 ) ), COUNTROWS ( c ) )
Revenue MoM % =
    VAR prev = CALCULATE ( [Revenue], DATEADD ( dim_date[date], -1, MONTH ) )
    RETURN DIVIDE ( [Revenue] - prev, prev )
High-risk Orders = CALCULATE ( COUNTROWS ( v_open_order_risk ), v_open_order_risk[risk_band] = "high" )
```

Format `Revenue` and `Avg Order Value` as currency (R$), and the `%` measures as percentages.

## 4. Pages

**Sales**
- Cards: Revenue, Orders, Customers, Avg Order Value, Repeat Customer %
- Line: Revenue by `dim_date[date]` (month level). Add a date slicer limited to Sep 2016 – Aug 2018 for the history.
- Bar: Revenue by `dim_product[category]`, top 10 (Filters pane > Top N)
- Bar (or filled map, if map visuals are enabled in Options > Security): Revenue by `dim_customer[state]`

**Delivery & AI**
- Cards: Late %, Avg Review, High-risk Orders
- Bar: Late % by `dim_customer[state]`
- Bar: Late % by `dim_store[store_id]`, top 15, with a visual-level filter Orders ≥ 30
- Donut: count of `v_open_order_risk[order_id]` by `risk_band`
- Table: `v_open_order_risk` order_id, customer_state, risk_score, risk_band, top_reasons, sorted by risk_score

**Data health**
- Line: `v_dq_health[quarantine_pct]` by `run_ts`, legend `table_name`
- Table: `v_test_results` (test, severity, failing_rows, status) with conditional formatting on `status`
- Table: `v_table_freshness` (table_name, last_loaded, hours_since_load)

## 5. Refresh and hand-in

- **Home > Refresh** pulls the latest data (the SQL warehouse starts automatically; give it a minute).
- Save as `powerbi/olist_report.pbix` in the repo, plus one screenshot per page in `docs/screenshots/`.
- If the token expires, **File > Options > Data source settings** > Edit permissions > paste a new token.
