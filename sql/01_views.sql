-- Views the dashboard and analysts use. Run once after the first successful job run
-- (order_delivery_risk and dq_summary are created by the job's ml_score and dq_summary tasks).
USE CATALOG olist;   -- using the built-in `workspace` catalog instead? change this one line

CREATE OR REPLACE VIEW gold.v_monthly_revenue AS
SELECT DATE_TRUNC('MONTH', date)          AS month,
       COUNT(DISTINCT order_id)           AS orders,
       SUM(gross_amount)                  AS revenue,
       SUM(gross_amount) / COUNT(DISTINCT order_id) AS avg_order_value
FROM gold.v_sales
GROUP BY 1;

CREATE OR REPLACE VIEW gold.v_category_sales AS
SELECT category, COUNT(DISTINCT order_id) AS orders, SUM(gross_amount) AS revenue,
       ROUND(AVG(review_score), 2) AS avg_review
FROM gold.v_sales GROUP BY category;

CREATE OR REPLACE VIEW gold.v_delivery_by_state AS
SELECT customer_state,
       COUNT(*)                                  AS delivered_items,
       ROUND(100 * AVG(CAST(is_late AS INT)), 1) AS late_pct,
       ROUND(AVG(delivery_days), 1)              AS avg_delivery_days
FROM gold.v_sales WHERE is_late IS NOT NULL GROUP BY customer_state;

CREATE OR REPLACE VIEW gold.v_seller_performance AS
SELECT store_id, store_state,
       COUNT(DISTINCT order_id)                  AS orders,
       SUM(gross_amount)                         AS revenue,
       ROUND(100 * AVG(CAST(is_late AS INT)), 1) AS late_pct,
       ROUND(AVG(review_score), 2)               AS avg_review
FROM gold.v_sales GROUP BY store_id, store_state;

CREATE OR REPLACE VIEW gold.v_open_order_risk AS
SELECT r.order_id, r.purchase_ts, r.estimated_delivery_date, r.customer_state,
       s.store_id, s.state AS store_state, r.risk_score, r.risk_band, r.top_reasons,
       r.model_version, r.scored_at
FROM gold.order_delivery_risk r
LEFT JOIN gold.dim_store s ON s.store_key = r.store_key;

CREATE OR REPLACE VIEW gold.v_dq_health AS
SELECT run_ts, table_name, silver_rows, quarantined_rows, quarantine_pct, fact_sales_rows
FROM gold.dq_summary;

-- Headline numbers for counter tiles (one row)
CREATE OR REPLACE VIEW gold.v_kpis AS
WITH per_customer AS (
  SELECT customer_key, COUNT(DISTINCT order_id) AS n_orders FROM gold.v_sales GROUP BY customer_key)
SELECT (SELECT SUM(gross_amount) FROM gold.v_sales)                                   AS revenue,
       (SELECT COUNT(DISTINCT order_id) FROM gold.v_sales)                            AS orders,
       (SELECT COUNT(*) FROM per_customer)                                            AS customers,
       (SELECT SUM(gross_amount) / COUNT(DISTINCT order_id) FROM gold.v_sales)        AS avg_order_value,
       (SELECT ROUND(100 * AVG(CASE WHEN n_orders > 1 THEN 1 ELSE 0 END), 2) FROM per_customer) AS repeat_customer_pct,
       (SELECT ROUND(100 * AVG(CAST(is_late AS INT)), 1) FROM gold.v_sales WHERE is_late IS NOT NULL) AS late_pct;

-- Revenue by customer state
CREATE OR REPLACE VIEW gold.v_state_sales AS
SELECT customer_state,
       COUNT(DISTINCT order_id)                            AS orders,
       SUM(gross_amount)                                   AS revenue,
       SUM(gross_amount) / COUNT(DISTINCT order_id)        AS avg_order_value
FROM gold.v_sales GROUP BY customer_state;

-- Gold data tests from the latest build_gold run (23 checks)
CREATE OR REPLACE VIEW gold.v_test_results AS
SELECT run_ts, test, severity, failing_rows, status
FROM gold.test_results
WHERE run_ts = (SELECT MAX(run_ts) FROM gold.test_results);

-- How fresh each layer is (hours since the last load)
CREATE OR REPLACE VIEW gold.v_table_freshness AS
SELECT layer, table_name, last_loaded,
       TIMESTAMPDIFF(HOUR, last_loaded, CURRENT_TIMESTAMP()) AS hours_since_load
FROM (
  SELECT 'silver' AS layer, 'silver.orders'            AS table_name, MAX(_ingested_at)       AS last_loaded FROM silver.orders
  UNION ALL SELECT 'silver', 'silver.order_items',          MAX(_ingested_at)       FROM silver.order_items
  UNION ALL SELECT 'gold',   'gold.fact_sales',              MAX(source_ingested_at) FROM gold.fact_sales
  UNION ALL SELECT 'gold',   'gold.order_delivery_risk',     MAX(scored_at)          FROM gold.order_delivery_risk
  UNION ALL SELECT 'gold',   'gold.test_results',            MAX(run_ts)             FROM gold.test_results
  UNION ALL SELECT 'gold',   'gold.dq_summary',              MAX(run_ts)             FROM gold.dq_summary);
