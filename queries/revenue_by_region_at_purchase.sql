-- Revenue by the customer's state at purchase time and by the current one.
-- The difference is what an SCD type 1 dimension would silently misreport.
WITH sales AS (
    SELECT bought.state AS state_at_purchase, today.state AS current_state, o.net_amount
    FROM core.fct_orders AS o
    JOIN core.dim_customer AS bought USING (customer_key)
    JOIN core.dim_customer AS today ON today.customer_id = bought.customer_id AND today.is_current
    WHERE o.is_revenue_recognized
)
SELECT
    state,
    sum(net_amount) FILTER (WHERE side = 'purchase') AS revenue_at_purchase_state,
    sum(net_amount) FILTER (WHERE side = 'current') AS revenue_at_current_state
FROM (
    SELECT state_at_purchase AS state, net_amount, 'purchase' AS side FROM sales
    UNION ALL
    SELECT current_state, net_amount, 'current' FROM sales
) AS both_views
GROUP BY state
ORDER BY revenue_at_purchase_state DESC;
