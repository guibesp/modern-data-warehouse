-- Best sellers of the latest full month that also ran out of stock.
SELECT sku, product_name, category, units_sold, net_revenue, average_stock, warehouse_stockout_days
FROM marts.mart_product_monthly
WHERE month_start = (SELECT max(month_start) - interval '1 month' FROM marts.mart_product_monthly)
  AND warehouse_stockout_days > 0
ORDER BY net_revenue DESC
LIMIT 10;
