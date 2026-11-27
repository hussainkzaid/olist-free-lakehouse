-- Fails if any delivered order has a negative delivery time.
select order_id, order_item_id
from {{ ref('fact_sales') }}
where delivery_days < 0
