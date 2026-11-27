select
    xxhash64(p.product_id)                                                    as product_key,
    p.product_id,
    coalesce(t.product_category_name_english, p.product_category_name, 'unknown') as category,
    p.product_weight_g                                                        as weight_g,
    p.product_length_cm * p.product_height_cm * p.product_width_cm            as volume_cm3,
    p.product_photos_qty                                                      as photos_qty
from {{ source('silver', 'products') }} p
left join {{ source('silver', 'category_translation') }} t on t.product_category_name = p.product_category_name
