{{ config(materialized='view') }}
-- Each register contributes independently; unmatched attendance remains visible.
with contributions as (
    select p.snapshot_id,p.period,p.site,p.client,p.designation,
           count(*) as employees,sum(p.basic) as basic,sum(p.hra) as hra,
           sum(p.bonus) as bonus,sum(p.deductions) as deductions,sum(p.net) as net_payroll,
           0::numeric as attendance_units,0::numeric as present_days,0::numeric as absent_days
    from {{ ref('fact_payroll') }} p
    join ops.current_snapshots c on c.snapshot_id=p.snapshot_id
    group by 1,2,3,4,5
    union all
    select a.snapshot_id,a.period,a.site,a.client,a.designation,
           0::bigint,0::numeric,0::numeric,0::numeric,0::numeric,0::numeric,
           sum(a.reported_total),sum(a.count_p),sum(a.count_a)
    from {{ ref('fact_monthly_attendance') }} a
    join ops.current_snapshots c on c.snapshot_id=a.snapshot_id
    group by 1,2,3,4,5
)
select snapshot_id,period,site,client,designation,sum(employees)::bigint as employees,
       sum(basic) as basic,sum(hra) as hra,sum(bonus) as bonus,sum(deductions) as deductions,
       sum(net_payroll) as net_payroll,sum(attendance_units) as attendance_units,
       sum(present_days) as present_days,sum(absent_days) as absent_days
from contributions group by 1,2,3,4,5
