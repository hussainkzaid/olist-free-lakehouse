-- Grain: one row per order item. Loaded incrementally: each run merges only items whose
-- order or item row was ingested after the newest row already in this table.
{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['order_id', 'order_item_id'],
    zorder=['product_key', 'store_key']
) }}

with items as (
    select * from {{ source('silver', 'order_items') }}
),
orders as (
    select * from {{ source('silver', 'orders') }}
),
customers as (
    select customer_id, customer_unique_id from {{ source('silver', 'customers') }}
)
select
    i.order_id,
    i.order_item_id,
    cast(date_format(o.purchase_ts, 'yyyyMMdd') as int)       as order_date_key,
    xxhash64(c.customer_unique_id)                            as customer_key,
    xxhash64(i.product_id)                                    as product_key,
    xxhash64(i.seller_id)                                     as store_key,
    o.order_status,
    o.purchase_ts,
    o.estimated_delivery_date,
    o.delivered_customer_ts,
    p.main_payment_type,
    p.installments,
    i.price,
    i.freight_value,
    i.price + i.freight_value                                 as gross_amount,
    datediff(o.estimated_delivery_date, to_date(o.purchase_ts)) as promised_days,
    case when o.delivered_customer_ts is not null
         then datediff(o.delivered_customer_ts, o.purchase_ts) end as delivery_days,
    case when o.delivered_customer_ts is not null
         then to_date(o.delivered_customer_ts) > o.estimated_delivery_date end as is_late,
    r.review_score,
    o.purchase_month                                          as order_month,
    greatest(i._ingested_at, o._ingested_at)                  as source_ingested_at
from items i
join orders o     on o.order_id = i.order_id
join customers c  on c.customer_id = o.customer_id
left join {{ ref('stg_order_payments') }} p on p.order_id = i.order_id
left join {{ ref('stg_order_reviews') }}  r on r.order_id = i.order_id
{% if is_incremental() %}
where greatest(i._ingested_at, o._ingested_at) > (select max(source_ingested_at) from {{ this }})
{% endif %}
