select
    payload ->> 'campaign_code' as campaign_code,
    (payload ->> 'spend_date')::date as spend_date,
    (payload ->> 'impressions')::integer as impressions,
    (payload ->> 'clicks')::integer as clicks,
    ((payload ->> 'spend_cents')::numeric / 100)::numeric(12, 2) as spend
from {{ latest_version(source('raw', 'campaign_spend')) }} as latest
