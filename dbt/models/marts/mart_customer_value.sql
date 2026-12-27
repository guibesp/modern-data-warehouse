with horizon as (
    -- Recency is measured against the data, not the wall clock, so results are reproducible.
    select max(order_date) as last_order_date from {{ ref('fct_orders') }}
),

purchases as (
    select
        customers.customer_id,
        min(orders.order_date) as first_order_date,
        max(orders.order_date) as last_order_date,
        count(*)::integer as orders,
        sum(orders.net_amount) as net_revenue
    from {{ ref('fct_orders') }} as orders
    inner join {{ ref('dim_customer') }} as customers
        on orders.customer_key = customers.customer_key
    where orders.is_revenue_recognized and customers.customer_id is not null
    group by customers.customer_id
)

select
    purchases.customer_id,
    current_customer.state,
    current_customer.loyalty_tier,
    current_customer.signup_date,
    purchases.first_order_date,
    purchases.last_order_date,
    horizon.last_order_date - purchases.last_order_date as days_since_last_order,
    purchases.orders,
    purchases.net_revenue::numeric(14, 2) as net_revenue,
    (purchases.net_revenue / purchases.orders)::numeric(14, 2) as average_order_value,
    case
        when horizon.last_order_date - purchases.last_order_date > 60 then 'dormant'
        when purchases.orders >= 4 then 'loyal'
        when purchases.orders >= 2 then 'repeat'
        else 'one_time'
    end as customer_segment
from purchases
inner join {{ ref('dim_customer') }} as current_customer
    on purchases.customer_id = current_customer.customer_id and current_customer.is_current
cross join horizon
