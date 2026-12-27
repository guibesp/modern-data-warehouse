with versions as (
    select
        *,
        md5(concat_ws(
            '|', sku, product_name, category, list_price, unit_cost, is_discontinued
        )) as attributes_hash
    from {{ ref('stg_shop__product_versions') }}
),

changes as (
    select
        *,
        lag(attributes_hash) over (partition by product_id order by effective_at) as previous_hash
    from versions
),

history as (
    select
        *,
        row_number() over (partition by product_id order by effective_at) as version_number,
        lead(effective_at) over (partition by product_id order by effective_at) as next_effective_at
    from changes
    where previous_hash is distinct from attributes_hash
)

select
    {{ surrogate_key(['product_id', 'effective_at']) }} as product_key,
    product_id,
    sku,
    product_name,
    category,
    list_price,
    unit_cost,
    is_discontinued,
    version_number::integer as version_number,
    -- The first observed version also answers for facts older than the first extraction.
    case when version_number = 1 then '1900-01-01'::timestamptz else effective_at end as valid_from,
    coalesce(next_effective_at, '9999-12-31'::timestamptz) as valid_to,
    next_effective_at is null as is_current,
    _loaded_at
from history

union all

select
    'unknown' as product_key,
    null as product_id,
    'Unknown' as sku,
    'Unknown' as product_name,
    'Unknown' as category,
    null as list_price,
    null as unit_cost,
    true as is_discontinued,
    1 as version_number,
    '1900-01-01'::timestamptz as valid_from,
    '9999-12-31'::timestamptz as valid_to,
    true as is_current,
    '1900-01-01'::timestamptz as _loaded_at
