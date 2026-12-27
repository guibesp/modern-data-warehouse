select
    (payload ->> 'order_id')::integer as order_id,
    (payload ->> 'customer_id')::integer as customer_id,
    payload ->> 'session_id' as session_id,
    payload ->> 'sales_channel' as sales_channel,
    payload ->> 'status' as order_status,
    (payload ->> 'shipping_fee')::numeric(12, 2) as shipping_fee,
    (payload ->> 'placed_at')::timestamptz as placed_at,
    (payload ->> 'shipped_at')::timestamptz as shipped_at,
    (payload ->> 'delivered_at')::timestamptz as delivered_at,
    (payload ->> 'cancelled_at')::timestamptz as cancelled_at,
    _loaded_at
from {{ latest_version(source('raw', 'orders')) }} as latest
