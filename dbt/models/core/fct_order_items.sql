{{ config(
    materialized='incremental',
    unique_key='order_item_id',
    incremental_strategy='merge',
    indexes=[{'columns': ['order_date']}, {'columns': ['product_key']}]
) }}

with order_items as (
    select
        items.order_item_id,
        items.order_id,
        items.line_number,
        orders.order_date,
        orders.customer_key,
        orders.campaign_key,
        coalesce(products.product_key, 'unknown') as product_key,
        orders.sales_channel,
        orders.is_revenue_recognized,
        items.quantity,
        items.unit_price,
        items.quantity * items.unit_price as gross_amount,
        items.discount_amount,
        items.quantity * items.unit_price - items.discount_amount as net_amount,
        -- Null when the product was purged from the catalogue before it was ever extracted.
        items.quantity * products.unit_cost as cost_amount,
        items.quantity * items.unit_price
        - items.discount_amount
        - items.quantity * products.unit_cost as margin_amount,
        greatest(
            items._loaded_at, orders._input_loaded_at, products._loaded_at
        ) as _input_loaded_at
    from {{ ref('stg_shop__order_items') }} as items
    inner join {{ ref('fct_orders') }} as orders on items.order_id = orders.order_id
    left join {{ ref('dim_product') }} as products
        on
            items.product_id = products.product_id
            and orders.placed_at >= products.valid_from
            and orders.placed_at < products.valid_to
)

select *
from order_items
{% if is_incremental() %}
    where _input_loaded_at > {{ already_processed() }}
{% endif %}
