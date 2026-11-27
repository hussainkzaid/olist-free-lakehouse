-- One review score per order (a few orders have more than one review).
select order_id, avg(review_score) as review_score
from {{ source('silver', 'order_reviews') }}
group by order_id
