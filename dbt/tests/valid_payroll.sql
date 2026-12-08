select * from {{ ref('fact_payroll') }} where snapshot_id='{{ var('snapshot_id') }}'::uuid and (net is null or basic is null or earned_days is null or gross is null)
