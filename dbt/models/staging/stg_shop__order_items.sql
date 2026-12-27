select
    (payload ->> 'order_item_id')::integer as order_item_id,
    (payload ->> 'order_id')::integer as order_id,
    (payload ->> 'line_number')::integer as line_number,
    (payload ->> 'product_id')::integer as product_id,
    (payload ->> 'quantity')::integer as quantity,
    (payload ->> 'unit_price')::numeric(12, 2) as unit_price,
    (payload ->> 'discount_amount')::numeric(12, 2) as discount_amount,
    _loaded_at
from {{ latest_version(source('raw', 'order_items')) }} as latest
