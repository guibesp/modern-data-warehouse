select
    (payload ->> 'product_id')::integer as product_id,
    payload ->> 'sku' as sku,
    payload ->> 'product_name' as product_name,
    payload ->> 'category' as category,
    (payload ->> 'list_price')::numeric(12, 2) as list_price,
    (payload ->> 'unit_cost')::numeric(12, 2) as unit_cost,
    _is_deleted as is_discontinued,
    _effective_at as effective_at,
    _loaded_at
from {{ all_versions(source('raw', 'products')) }} as versions
