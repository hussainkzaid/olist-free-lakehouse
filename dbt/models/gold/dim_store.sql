-- Olist is a marketplace with no physical shops: each seller is treated as a store.
select
    xxhash64(s.seller_id)      as store_key,
    s.seller_id                as store_id,
    s.seller_zip_code_prefix   as zip_prefix,
    s.seller_city              as city,
    s.seller_state             as state,
    g.lat,
    g.lng
from {{ source('silver', 'sellers') }} s
left join {{ source('silver', 'geolocation') }} g on g.zip_prefix = s.seller_zip_code_prefix
