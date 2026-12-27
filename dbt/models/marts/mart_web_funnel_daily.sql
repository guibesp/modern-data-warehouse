select
    session_date,
    device,
    count(*)::integer as sessions,
    (count(*) filter (where viewed_product))::integer as sessions_with_product_view,
    (count(*) filter (where added_to_cart))::integer as sessions_with_cart,
    (count(*) filter (where started_checkout))::integer as sessions_with_checkout,
    (count(*) filter (where purchased))::integer as sessions_with_purchase,
    (count(*) filter (where purchased)::numeric / count(*))::numeric(6, 4) as conversion_rate
from {{ ref('fct_sessions') }}
group by session_date, device
