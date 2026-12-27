{# Every natural key must have gapless, non-overlapping versions and exactly one current row. #}
{% test contiguous_history(model, natural_key) %}

with versions as (
    select
        {{ natural_key }} as natural_key,
        valid_from,
        valid_to,
        is_current,
        lead(valid_from) over (partition by {{ natural_key }} order by valid_from) as next_from,
        count(*) filter (where is_current) over (partition by {{ natural_key }}) as current_rows
    from {{ model }}
    where {{ natural_key }} is not null
)

select *
from versions
where
    valid_from >= valid_to
    or (next_from is not null and valid_to <> next_from)
    or (next_from is null and not is_current)
    or current_rows <> 1

{% endtest %}
