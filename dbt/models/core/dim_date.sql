select
    day::date as date_key,
    extract(year from day)::integer as year,
    extract(quarter from day)::integer as quarter,
    extract(month from day)::integer as month,
    date_trunc('month', day)::date as month_start,
    date_trunc('week', day)::date as week_start,
    extract(isodow from day)::integer as iso_weekday,
    extract(isodow from day) >= 6 as is_weekend
from generate_series(
    '{{ var("calendar_start") }}'::date, '{{ var("calendar_end") }}'::date, interval '1 day'
) as calendar (day)
