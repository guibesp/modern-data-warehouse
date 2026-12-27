{{ config(
    materialized='incremental',
    unique_key='order_id',
    incremental_strategy='merge',
    indexes=[{'columns': ['order_date']}, {'columns': ['_input_loaded_at']}]
) }}

with items as (
    select
        order_id,
        sum(quantity)::integer as units,
        sum(quantity * unit_price) as gross_amount,
        sum(discount_amount) as discount_amount,
        max(_loaded_at) as _loaded_at
    from {{ ref('stg_shop__order_items') }}
    group by order_id
),

payments as (
    select
        order_id,
        coalesce(sum(amount) filter (where payment_status = 'captured'), 0) as captured_amount,
        coalesce(sum(amount) filter (where payment_status = 'refunded'), 0) as refunded_amount,
        max(_loaded_at) as _loaded_at
    from {{ ref('stg_payments__payments') }}
    group by order_id
),

orders as (
    select
        orders.order_id,
        {{ business_date('orders.placed_at') }} as order_date,
        coalesce(customers.customer_key, 'unknown') as customer_key,
        coalesce(sessions.campaign_key, 'unknown') as campaign_key,
        orders.sales_channel,
        orders.order_status,
        orders.placed_at,
        orders.shipped_at,
        orders.delivered_at,
        orders.cancelled_at,
        items.units,
        items.gross_amount,
        items.discount_amount,
        items.gross_amount - items.discount_amount as net_amount,
        orders.shipping_fee,
        items.gross_amount - items.discount_amount + orders.shipping_fee as total_amount,
        coalesce(payments.captured_amount, 0) as captured_amount,
        coalesce(payments.refunded_amount, 0) as refunded_amount,
        -- Money decides, not the order status: revenue counts while a captured payment stands.
        coalesce(payments.captured_amount, 0) > 0 as is_revenue_recognized,
        greatest(
            orders._loaded_at,
            items._loaded_at,
            payments._loaded_at,
            customers._loaded_at,
            sessions._input_loaded_at
        ) as _input_loaded_at
    from {{ ref('stg_shop__orders') }} as orders
    inner join items on orders.order_id = items.order_id
    left join payments on orders.order_id = payments.order_id
    left join {{ ref('fct_sessions') }} as sessions on orders.session_id = sessions.session_id
    left join {{ ref('dim_customer') }} as customers
        on
            orders.customer_id = customers.customer_id
            and orders.placed_at >= customers.valid_from
            and orders.placed_at < customers.valid_to
)

select *
from orders
{% if is_incremental() %}
    where _input_loaded_at > {{ already_processed() }}
{% endif %}
