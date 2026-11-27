-- One row per calendar day from the first Olist order to one year from today.
with days as (
    select explode(sequence(to_date('2016-01-01'), date_add(current_date(), 365), interval 1 day)) as date
)
select
    cast(date_format(date, 'yyyyMMdd') as int) as date_key,
    date,
    year(date)                                 as year,
    quarter(date)                              as quarter,
    month(date)                                as month,
    date_format(date, 'MMMM')                  as month_name,
    dayofweek(date)                            as day_of_week,
    date_format(date, 'EEEE')                  as day_name,
    dayofweek(date) in (1, 7)                  as is_weekend
from days
