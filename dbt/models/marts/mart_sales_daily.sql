with margins as (
    select
        order_id,
        sum(margin_amount) as margin_amount,
        sum(net_amount) filter (where cost_amount is not null) as costed_amount
    from {{ ref('fct_order_items') }}
    group by order_id
)

select
    orders.order_date,
    orders.sales_channel,
    cast(count(*) as integer) as orders_placed,
    cast(count(*) filter (where orders.is_revenue_recognized) as integer) as orders_recognized,
    cast(count(*) filter (where orders.order_status = 'cancelled') as integer) as orders_cancelled,
    cast(
        coalesce(sum(orders.net_amount) filter (where orders.is_revenue_recognized), 0) as numeric(14, 2)
    ) as net_revenue,
    cast(
        coalesce(sum(orders.discount_amount) filter (where orders.is_revenue_recognized), 0) as numeric(14, 2)
    ) as discount_amount,
    cast(
        coalesce(sum(orders.shipping_fee) filter (where orders.is_revenue_recognized), 0) as numeric(14, 2)
    ) as shipping_amount,
    cast(
        coalesce(sum(margins.margin_amount) filter (where orders.is_revenue_recognized), 0) as numeric(14, 2)
    ) as gross_margin,
    cast(
        coalesce(sum(margins.costed_amount) filter (where orders.is_revenue_recognized), 0) as numeric(14, 2)
    ) as costed_revenue,
    cast(sum(orders.refunded_amount) as numeric(14, 2)) as refunded_amount
from {{ ref('fct_orders') }} as orders
left join margins on orders.order_id = margins.order_id
group by orders.order_date, orders.sales_channel
