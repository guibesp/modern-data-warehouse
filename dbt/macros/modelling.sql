{% macro surrogate_key(columns) -%}
    md5(concat_ws('|', {% for column in columns %}{{ column }}::text{% if not loop.last %}, {% endif %}{% endfor %}))
{%- endmacro %}


{# Calendar day in the timezone the business reports in. #}
{% macro business_date(timestamp_column) -%}
    ({{ timestamp_column }} at time zone '{{ var("business_timezone") }}')::date
{%- endmacro %}


{# Newest version of each record in an append-only raw table. #}
{% macro latest_version(relation) -%}
    (
        select distinct on (_record_key) *
        from {{ relation }}
        order by _record_key, _effective_at desc, _raw_id desc
    )
{%- endmacro %}


{# One row per record and effective time; a corrected version replaces the original. #}
{% macro all_versions(relation) -%}
    (
        select distinct on (_record_key, _effective_at) *
        from {{ relation }}
        order by _record_key, _effective_at, _raw_id desc
    )
{%- endmacro %}


{# High-water mark of what an incremental model has already processed. #}
{% macro already_processed(column='_input_loaded_at') -%}
    (select coalesce(max({{ column }}), '-infinity'::timestamptz) from {{ this }})
{%- endmacro %}
