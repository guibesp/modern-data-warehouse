{{ config(
    materialized='incremental',
    unique_key='payment_id',
    incremental_strategy='merge',
    indexes=[{'columns': ['order_id']}]
) }}

select
    payment_id,
    order_id,
    attempt,
    {{ business_date('created_at') }} as payment_date,
    payment_method,
    payment_status,
    amount,
    created_at,
    updated_at,
    _loaded_at as _input_loaded_at
from {{ ref('stg_payments__payments') }}
{% if is_incremental() %}
    where _loaded_at > {{ already_processed() }}
{% endif %}
