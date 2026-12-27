-- Joins in the core layer must neither drop nor multiply sales.
with staging as (
    select
        count(*) as lines,
        count(distinct order_id) as orders,
        sum(quantity * unit_price - discount_amount) as net_amount
    from {{ ref('stg_shop__order_items') }}
),

core as (
    select
        (select count(*) from {{ ref('fct_order_items') }}) as lines,
        (select count(*) from {{ ref('fct_orders') }}) as orders,
        (select sum(net_amount) from {{ ref('fct_order_items') }}) as net_amount,
        (select sum(net_amount) from {{ ref('fct_orders') }}) as header_net_amount
)

select
    staging.*,
    core.header_net_amount
from staging
cross join core
where
    staging.lines <> core.lines
    or staging.orders <> core.orders
    or staging.net_amount <> core.net_amount
    or staging.net_amount <> core.header_net_amount
