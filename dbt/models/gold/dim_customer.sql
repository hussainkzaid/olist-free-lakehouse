-- One row per real person (customer_unique_id), with their most recent known address.
with customer_orders as (
    select c.customer_unique_id, c.customer_zip_code_prefix, c.customer_city, c.customer_state, o.purchase_ts
    from {{ source('silver', 'customers') }} c
    left join {{ source('silver', 'orders') }} o on o.customer_id = c.customer_id
),
latest as (
    select *, row_number() over (partition by customer_unique_id order by purchase_ts desc nulls last) as rn
    from customer_orders
)
select
    xxhash64(l.customer_unique_id) as customer_key,
    l.customer_unique_id,
    l.customer_zip_code_prefix     as zip_prefix,
    l.customer_city                as city,
    l.customer_state               as state,
    g.lat,
    g.lng
from latest l
left join {{ source('silver', 'geolocation') }} g on g.zip_prefix = l.customer_zip_code_prefix
where l.rn = 1
