select
    payload ->> 'campaign_code' as campaign_code,
    payload ->> 'campaign_name' as campaign_name,
    payload ->> 'channel' as marketing_channel,
    (payload ->> 'starts_on')::date as starts_on,
    (payload ->> 'ends_on')::date as ends_on,
    ((payload ->> 'daily_budget_cents')::numeric / 100)::numeric(12, 2) as daily_budget
from {{ latest_version(source('raw', 'campaigns')) }} as latest
