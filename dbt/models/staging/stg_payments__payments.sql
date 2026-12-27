select
    payload ->> 'payment_id' as payment_id,
    (payload ->> 'order_id')::integer as order_id,
    (payload ->> 'attempt')::integer as attempt,
    payload ->> 'method' as payment_method,
    lower(payload ->> 'status') as payment_status,
    ((payload ->> 'amount_cents')::numeric / 100)::numeric(12, 2) as amount,
    (payload ->> 'created_at')::timestamptz as created_at,
    (payload ->> 'updated_at')::timestamptz as updated_at,
    _loaded_at
from {{ latest_version(source('raw', 'payments')) }} as latest
