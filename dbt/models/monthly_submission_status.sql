{{ config(materialized='view') }}
select s.id as snapshot_id,s.period,s.site,k.kind,coalesce(r.state,'MISSING') as submission_state
from ops.snapshots s cross join (values ('employees'),('attendance'),('attendance_totals'),('wages'),('payslips'),('bonus'),('leave'),('overtime'),('fines'),('advances'),('damage')) k(kind)
left join ops.snapshot_registers r on r.snapshot_id=s.id and r.kind=k.kind
