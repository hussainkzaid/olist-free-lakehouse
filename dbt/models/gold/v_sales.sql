-- Analyst-friendly view: the fact table with every dimension joined. Canceled/unavailable orders excluded.
{{ config(materialized='view') }}
select
    f.*,
    d.date, d.year, d.quarter, d.month, d.month_name, d.day_name, d.is_weekend,
    c.city  as customer_city,  c.state as customer_state,
    p.category,
    s.store_id, s.city as store_city, s.state as store_state
from {{ ref('fact_sales') }} f
join {{ ref('dim_date') }}     d on d.date_key = f.order_date_key
join {{ ref('dim_customer') }} c on c.customer_key = f.customer_key
join {{ ref('dim_product') }}  p on p.product_key = f.product_key
join {{ ref('dim_store') }}    s on s.store_key = f.store_key
where f.order_status not in ('canceled', 'unavailable')
