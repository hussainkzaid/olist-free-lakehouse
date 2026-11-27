-- Fails if any row's gross_amount does not equal price + freight_value.
select order_id, order_item_id
from {{ ref('fact_sales') }}
where abs(gross_amount - (price + freight_value)) > 0.001
