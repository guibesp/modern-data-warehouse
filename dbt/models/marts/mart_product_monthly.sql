-- Sales and stock are aggregated apart and only then combined, so neither multiplies the other.
with sales as (
    select
        calendar.month_start,
        products.sku,
        sum(items.quantity)::integer as units_sold,
        sum(items.net_amount) as net_revenue,
        sum(items.margin_amount) as gross_margin
    from {{ ref('fct_order_items') }} as items
    inner join {{ ref('dim_product') }} as products on items.product_key = products.product_key
    inner join {{ ref('dim_date') }} as calendar on items.order_date = calendar.date_key
    where items.is_revenue_recognized
    group by calendar.month_start, products.sku
),

stock as (
    select
        calendar.month_start,
        inventory.sku,
        avg(inventory.on_hand_qty) as average_stock,
        count(*) filter (where inventory.available_qty <= 0) as stockout_days
    from {{ ref('fct_inventory_daily') }} as inventory
    inner join {{ ref('dim_date') }} as calendar on inventory.snapshot_date = calendar.date_key
    group by calendar.month_start, inventory.sku
),

catalogue as (
    select
        sku,
        product_name,
        category,
        is_discontinued
    from {{ ref('dim_product') }}
    where is_current
)

select
    month_start,
    catalogue.sku,
    catalogue.product_name,
    catalogue.category,
    catalogue.is_discontinued,
    coalesce(sales.units_sold, 0) as units_sold,
    coalesce(sales.net_revenue, 0)::numeric(14, 2) as net_revenue,
    sales.gross_margin::numeric(14, 2) as gross_margin,
    (sales.gross_margin / nullif(sales.net_revenue, 0))::numeric(6, 4) as margin_rate,
    stock.average_stock::numeric(10, 2) as average_stock,
    coalesce(stock.stockout_days, 0)::integer as warehouse_stockout_days
from sales
full outer join stock using (month_start, sku)
inner join catalogue using (sku)
