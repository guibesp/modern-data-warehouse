with delivery as (
    select
        calendar.month_start,
        spend.campaign_key,
        sum(spend.spend) as spend,
        sum(spend.impressions) as impressions,
        sum(spend.clicks) as clicks
    from {{ ref('fct_campaign_daily') }} as spend
    inner join {{ ref('dim_date') }} as calendar on spend.spend_date = calendar.date_key
    group by calendar.month_start, spend.campaign_key
),

ranked_orders as (
    select
        orders.*,
        row_number() over (
            partition by customers.customer_id order by orders.placed_at, orders.order_id
        ) = 1 and customers.customer_id is not null as is_first_order
    from {{ ref('fct_orders') }} as orders
    inner join {{ ref('dim_customer') }} as customers
        on orders.customer_key = customers.customer_key
    where orders.is_revenue_recognized
),

results as (
    select
        calendar.month_start,
        orders.campaign_key,
        count(*)::integer as orders,
        (count(*) filter (where orders.is_first_order))::integer as new_customers,
        sum(orders.net_amount) as net_revenue
    from ranked_orders as orders
    inner join {{ ref('dim_date') }} as calendar on orders.order_date = calendar.date_key
    group by calendar.month_start, orders.campaign_key
)

select
    month_start,
    campaign_key,
    campaigns.campaign_name,
    campaigns.marketing_channel,
    delivery.spend::numeric(14, 2) as spend,
    delivery.impressions::bigint as impressions,
    delivery.clicks::bigint as clicks,
    coalesce(results.orders, 0) as attributed_orders,
    coalesce(results.new_customers, 0) as new_customers,
    coalesce(results.net_revenue, 0)::numeric(14, 2) as attributed_revenue,
    (coalesce(results.net_revenue, 0) / nullif(delivery.spend, 0))::numeric(10, 2) as roas,
    (delivery.spend / nullif(results.new_customers, 0))::numeric(10, 2) as acquisition_cost
from delivery
full outer join results using (month_start, campaign_key)
inner join {{ ref('dim_campaign') }} as campaigns using (campaign_key)
