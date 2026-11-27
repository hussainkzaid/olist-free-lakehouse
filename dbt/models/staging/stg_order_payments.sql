-- Payments are per order (not per item): summarise to one row per order before joining.
select
    order_id,
    sum(payment_value)                  as order_payment_value,
    max_by(payment_type, payment_value) as main_payment_type,
    max(payment_installments)           as installments
from {{ source('silver', 'order_payments') }}
group by order_id
