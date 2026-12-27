with activity as (
    select distinct
        customers.customer_id,
        calendar.month_start as activity_month
    from {{ ref('fct_orders') }} as orders
    inner join {{ ref('dim_customer') }} as customers
        on orders.customer_key = customers.customer_key
    inner join {{ ref('dim_date') }} as calendar on orders.order_date = calendar.date_key
    where orders.is_revenue_recognized and customers.customer_id is not null
),

cohorts as (
    select
        customer_id,
        activity_month,
        min(activity_month) over (partition by customer_id) as cohort_month
    from activity
),

counts as (
    select
        cohort_month,
        activity_month,
        count(*)::integer as active_customers
    from cohorts
    group by cohort_month, activity_month
)

select
    cohort_month,
    activity_month,
    (
        extract(year from age(activity_month, cohort_month)) * 12
        + extract(month from age(activity_month, cohort_month))
    )::integer as months_since_first_order,
    active_customers,
    first_value(active_customers)
        over (partition by cohort_month order by activity_month) as cohort_size,
    (
        active_customers::numeric
        / first_value(active_customers) over (partition by cohort_month order by activity_month)
    )::numeric(6, 4) as retention_rate
from counts
