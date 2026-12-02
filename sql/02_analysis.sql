-- Analytical queries (window functions + CTEs). Each one feeds a dashboard tile.
USE CATALOG olist;   -- using the built-in `workspace` catalog instead? change this one line

-- 1. Month-over-month revenue growth
SELECT month, revenue,
       ROUND(100 * (revenue - LAG(revenue) OVER (ORDER BY month)) / LAG(revenue) OVER (ORDER BY month), 1) AS mom_growth_pct
FROM gold.v_monthly_revenue ORDER BY month;

-- 2. Top 10 categories by revenue with review score
SELECT * FROM gold.v_category_sales ORDER BY revenue DESC LIMIT 10;

-- 3. Top 3 sellers (stores) in every state
SELECT * FROM (
  SELECT store_state, store_id, revenue, RANK() OVER (PARTITION BY store_state ORDER BY revenue DESC) AS rank_in_state
  FROM gold.v_seller_performance)
WHERE rank_in_state <= 3 ORDER BY store_state, rank_in_state;

-- 4. Repeat-customer rate
WITH per_customer AS (SELECT customer_key, COUNT(DISTINCT order_id) AS n FROM gold.v_sales GROUP BY customer_key)
SELECT ROUND(100 * AVG(CAST(n > 1 AS INT)), 2) AS repeat_customer_pct FROM per_customer;

-- 5. Do late deliveries hurt reviews?
SELECT CASE WHEN is_late THEN 'late' ELSE 'on time' END AS delivery, ROUND(AVG(review_score), 2) AS avg_review, COUNT(*) AS items
FROM gold.v_sales WHERE is_late IS NOT NULL GROUP BY 1;

-- 6. Running total of revenue within each year
SELECT month, revenue, SUM(revenue) OVER (PARTITION BY YEAR(month) ORDER BY month) AS ytd_revenue
FROM gold.v_monthly_revenue ORDER BY month;

-- 7. Open orders the AI model flags as high risk, per seller
SELECT store_id, store_state, COUNT(*) AS high_risk_orders, ROUND(AVG(risk_score), 3) AS avg_risk
FROM gold.v_open_order_risk WHERE risk_band = 'high'
GROUP BY store_id, store_state ORDER BY high_risk_orders DESC LIMIT 20;

-- 8. Delta extension: compact and co-locate the fact table, then inspect its history
OPTIMIZE gold.fact_sales ZORDER BY (product_key, store_key);
DESCRIBE HISTORY gold.fact_sales LIMIT 5;
