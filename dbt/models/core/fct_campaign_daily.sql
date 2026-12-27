-- Rebuilt on every run: a handful of rows per day does not justify incremental logic.
select
    spend.spend_date,
    coalesce(campaigns.campaign_key, 'unknown') as campaign_key,
    spend.impressions,
    spend.clicks,
    spend.spend
from {{ ref('stg_ads__campaign_spend') }} as spend
left join {{ ref('dim_campaign') }} as campaigns
    on spend.campaign_code = campaigns.campaign_code
