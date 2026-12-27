-- Return and acquisition cost of paid campaigns over the whole period.
SELECT
    campaign_name,
    marketing_channel,
    sum(spend) AS spend,
    sum(attributed_orders) AS orders,
    sum(attributed_revenue) AS revenue,
    round(sum(attributed_revenue) / nullif(sum(spend), 0), 2) AS roas,
    round(sum(spend) / nullif(sum(new_customers), 0), 2) AS acquisition_cost
FROM marts.mart_campaign_monthly
WHERE spend IS NOT NULL
GROUP BY campaign_name, marketing_channel
ORDER BY roas DESC;
