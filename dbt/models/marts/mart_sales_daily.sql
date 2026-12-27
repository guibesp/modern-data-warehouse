with margins as (
    select
        order_id,
        sum(margin_amount) as margin_amount
    from {{ ref('fct_order_items') }}
    group by order_id
)

select
    orders.order_date,
    orders.sales_channel,
    count(*)::integer as orders_placed,
    (count(*) filter (where orders.is_revenue_recognized))::integer as orders_recognized,
    (count(*) filter (where orders.order_status = 'cancelled'))::integer as orders_cancelled,
    coalesce(sum(orders.net_amount) filter (where orders.is_revenue_recognized), 0)
        ::numeric(14, 2) as net_revenue,
    coalesce(sum(orders.discount_amount) filter (where orders.is_revenue_recognized), 0)
        ::numeric(14, 2) as discount_amount,
    coalesce(sum(orders.shipping_fee) filter (where orders.is_revenue_recognized), 0)
        ::numeric(14, 2) as shipping_amount,
    coalesce(sum(margins.margin_amount) filter (where orders.is_revenue_recognized), 0)
        ::numeric(14, 2) as gross_margin,
    sum(orders.refunded_amount)::numeric(14, 2) as refunded_amount
from {{ ref('fct_orders') }} as orders
left join margins on orders.order_id = margins.order_id
group by orders.order_date, orders.sales_channel
