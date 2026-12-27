{{ config(
    materialized='incremental',
    unique_key=['snapshot_date', 'warehouse_code', 'sku'],
    incremental_strategy='merge'
) }}

with snapshots as (
    select
        inventory.snapshot_date,
        inventory.warehouse_code,
        inventory.sku,
        coalesce(products.product_key, 'unknown') as product_key,
        inventory.on_hand_qty,
        inventory.reserved_qty,
        inventory.on_hand_qty - inventory.reserved_qty as available_qty,
        greatest(inventory._loaded_at, products._loaded_at) as _input_loaded_at
    from {{ ref('stg_wms__inventory') }} as inventory
    -- Counted at the end of the UTC day, the same instant the daily catalogue snapshot stands for.
    left join {{ ref('dim_product') }} as products
        on
            inventory.sku = products.sku
            and (inventory.snapshot_date + 1)::timestamp at time zone 'UTC' >= products.valid_from
            and (inventory.snapshot_date + 1)::timestamp at time zone 'UTC' < products.valid_to
)

select *
from snapshots
{% if is_incremental() %}
    where _input_loaded_at > {{ already_processed() }}
{% endif %}
