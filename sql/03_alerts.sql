-- Queries for Databricks SQL alerts (SQL editor > Alerts > Create alert). Each returns one value.
USE CATALOG olist;   -- using the built-in `workspace` catalog instead? change this one line

-- Alert A: quarantine spike. Trigger when value > 2 (more than 2% of a table's rows failed rules in the last run)
SELECT MAX(quarantine_pct) AS value
FROM gold.v_dq_health
WHERE run_ts = (SELECT MAX(run_ts) FROM gold.v_dq_health);

-- Alert B: stale data. Trigger when value > 26 (hours since the fact table last received rows)
SELECT TIMESTAMPDIFF(HOUR, MAX(source_ingested_at), CURRENT_TIMESTAMP()) AS value FROM gold.fact_sales;

-- Alert C: many risky orders. Trigger when value > 50
SELECT COUNT(*) AS value FROM gold.v_open_order_risk WHERE risk_band = 'high';
