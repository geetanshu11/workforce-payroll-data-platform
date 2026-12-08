select snapshot_id,kind,record_key,count(*) from {{ ref('stg_records') }} where snapshot_id='{{ var('snapshot_id') }}'::uuid group by 1,2,3 having count(*)>1
