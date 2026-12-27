{{ config(
    materialized='incremental',
    unique_key='session_id',
    incremental_strategy='merge',
    indexes=[{'columns': ['session_date']}]
) }}

-- A late event changes the whole session, so every session touched by a new load is recomputed.
with events as (
    select *
    from {{ ref('stg_web__events') }}
    {% if is_incremental() %}
        where session_id in (
            select touched.session_id
            from {{ ref('stg_web__events') }} as touched
            where touched._loaded_at > {{ already_processed() }}
        )
    {% endif %}
),

sessions as (
    select
        session_id,
        min(event_at) as started_at,
        max(event_at) as ended_at,
        max(device) as device,
        max(customer_id) as customer_id,
        max(campaign_code) as campaign_code,
        count(*)::integer as event_count,
        count(*) filter (where event_type = 'product_view')::integer as product_views,
        bool_or(event_type = 'product_view') as viewed_product,
        bool_or(event_type = 'add_to_cart') as added_to_cart,
        bool_or(event_type = 'checkout_start') as started_checkout,
        bool_or(event_type = 'purchase') as purchased,
        max(_loaded_at) as _input_loaded_at
    from events
    group by session_id
)

select
    sessions.session_id,
    {{ business_date('sessions.started_at') }} as session_date,
    case
        when sessions.campaign_code is null then 'none'
        else coalesce(campaigns.campaign_key, 'unknown')
    end as campaign_key,
    sessions.customer_id is not null as is_identified,
    sessions.device,
    sessions.started_at,
    sessions.ended_at,
    sessions.event_count,
    sessions.product_views,
    sessions.viewed_product,
    sessions.added_to_cart,
    sessions.started_checkout,
    sessions.purchased,
    sessions._input_loaded_at
from sessions
left join {{ ref('dim_campaign') }} as campaigns
    on sessions.campaign_code = campaigns.campaign_code
