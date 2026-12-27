select
    {{ surrogate_key(['campaign_code']) }} as campaign_key,
    campaign_code,
    campaign_name,
    marketing_channel,
    starts_on,
    ends_on,
    daily_budget
from {{ ref('stg_ads__campaigns') }}

union all

select
    campaign_key,
    null as campaign_code,
    campaign_name,
    marketing_channel,
    null as starts_on,
    null as ends_on,
    null as daily_budget
from (
    values
        ('none', 'No campaign', 'organic'),
        ('unknown', 'Not tracked', 'unknown')
) as special_members (campaign_key, campaign_name, marketing_channel)
