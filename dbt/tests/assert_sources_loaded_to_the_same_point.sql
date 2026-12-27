-- Facts combine several sources; building them from different days would show false gaps.
select
    min(loaded_until) as oldest,
    max(loaded_until) as newest
from {{ source('ops', 'watermark') }}
having min(loaded_until) <> max(loaded_until)
