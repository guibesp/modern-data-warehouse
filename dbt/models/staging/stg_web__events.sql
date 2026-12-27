{{ config(
    materialized='incremental',
    unique_key='event_id',
    incremental_strategy='merge',
    indexes=[{'columns': ['session_id']}, {'columns': ['_loaded_at']}]
) }}

-- The only persisted staging model: events are the largest source and never change after delivery,
-- so parsing and deduplicating all of them again on every run would be wasted work.
select distinct on (_record_key)
    payload ->> 'event_id' as event_id,
    payload ->> 'session_id' as session_id,
    payload ->> 'event_type' as event_type,
    (payload ->> 'event_ts')::timestamptz as event_at,
    (payload ->> 'customer_id')::integer as customer_id,
    payload ->> 'device' as device,
    payload ->> 'utm_campaign' as campaign_code,
    (payload ->> 'product_id')::integer as product_id,
    (payload ->> 'order_id')::integer as order_id,
    _loaded_at
from {{ source('raw', 'clickstream') }}
{% if is_incremental() %}
    where _loaded_at > {{ already_processed('_loaded_at') }}
{% endif %}
order by _record_key asc, _effective_at desc, _raw_id desc
