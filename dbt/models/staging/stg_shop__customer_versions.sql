-- Names and e-mails stop here: no analytical question in scope needs them.
select
    (payload ->> 'customer_id')::integer as customer_id,
    payload ->> 'city' as city,
    upper(trim(payload ->> 'state')) as state,
    payload ->> 'loyalty_tier' as loyalty_tier,
    (payload ->> 'created_at')::timestamptz as created_at,
    _effective_at as effective_at,
    _loaded_at
from {{ all_versions(source('raw', 'customers')) }} as versions
