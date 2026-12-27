-- The shop and the payment provider are independent systems that must agree on the money.
-- The provider may publish up to one day late, so the last two days are not judged yet.
with horizon as (
    select min(loaded_until) - interval '2 days' as settled_until
    from {{ source('ops', 'watermark') }}
)

select
    orders.order_id,
    orders.order_status,
    orders.total_amount,
    orders.captured_amount
from {{ ref('fct_orders') }} as orders
cross join horizon
where
    orders.order_status in ('shipped', 'delivered')
    and orders.shipped_at < horizon.settled_until
    and orders.captured_amount <> orders.total_amount
