{{ config(materialized='incremental', unique_key=['snapshot_id','record_key'], incremental_strategy='delete+insert', post_hook="{{ fact_constraints() }}") }}
select * from {{ ref('stg_records') }} where kind='attendance_totals'
{% if var('snapshot_id', '') %} and snapshot_id='{{ var('snapshot_id') }}'::uuid {% endif %}
