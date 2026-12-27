-- How much each purchase segment contributes.
SELECT
    customer_segment,
    count(*) AS customers,
    sum(net_revenue) AS net_revenue,
    round(100 * sum(net_revenue) / sum(sum(net_revenue)) OVER (), 1) AS revenue_share_pct
FROM marts.mart_customer_value
GROUP BY customer_segment
ORDER BY net_revenue DESC;
