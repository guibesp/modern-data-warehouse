-- Monthly revenue, margin rate, average order value and cancellation rate.
SELECT
    d.month_start,
    sum(s.orders_recognized) AS orders,
    sum(s.net_revenue) AS net_revenue,
    round(sum(s.gross_margin) / sum(s.costed_revenue), 3) AS margin_rate,
    round(sum(s.net_revenue) / sum(s.orders_recognized), 2) AS average_order_value,
    round(sum(s.orders_cancelled)::numeric / sum(s.orders_placed), 3) AS cancellation_rate
FROM marts.mart_sales_daily AS s
JOIN core.dim_date AS d ON d.date_key = s.order_date
GROUP BY d.month_start
ORDER BY d.month_start;
