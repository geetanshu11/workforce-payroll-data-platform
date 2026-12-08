{{ config(materialized='view') }}
select p.snapshot_id,p.period,p.site,p.employee_code,p.net,p.filename,p.sha256,s.published_at,
row_number() over(partition by p.period,p.site,p.record_key order by s.published_at,s.id) as revision,
p.net-lag(p.net) over(partition by p.period,p.site,p.record_key order by s.published_at,s.id) as net_change
from {{ ref('fact_payroll') }} p join ops.snapshots s on s.id=p.snapshot_id where s.published_at is not null
