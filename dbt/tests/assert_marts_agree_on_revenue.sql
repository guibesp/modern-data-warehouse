-- One definition of revenue: every mart must add up to the same total.
with expected as (
    select sum(net_amount) as revenue
    from {{ ref('fct_orders') }}
    where is_revenue_recognized
),

totals as (
    select
        'mart_sales_daily' as mart,
        sum(net_revenue) as revenue
    from {{ ref('mart_sales_daily') }}
    union all
    select
        'mart_product_monthly' as mart,
        sum(net_revenue) as revenue
    from {{ ref('mart_product_monthly') }}
    union all
    select
        'mart_campaign_monthly' as mart,
        sum(attributed_revenue) as revenue
    from {{ ref('mart_campaign_monthly') }}
)

select
    totals.mart,
    totals.revenue,
    expected.revenue as expected_revenue
from totals
cross join expected
where totals.revenue <> expected.revenue
