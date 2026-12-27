select
    (payload ->> 'snapshot_date')::date as snapshot_date,
    payload ->> 'warehouse_code' as warehouse_code,
    payload ->> 'sku' as sku,
    (payload ->> 'on_hand_qty')::integer as on_hand_qty,
    (payload ->> 'reserved_qty')::integer as reserved_qty,
    _loaded_at
from {{ latest_version(source('raw', 'inventory')) }} as latest
