{% macro fact_constraints() %}
do $$
begin
  if not exists(select 1 from pg_constraint where conrelid='{{ this }}'::regclass and contype='p') then
    alter table {{ this }} add primary key(snapshot_id, record_key);
  end if;
  if not exists(select 1 from pg_constraint where conrelid='{{ this }}'::regclass and contype='f') then
    alter table {{ this }} add foreign key(snapshot_id) references ops.snapshots(id);
    alter table {{ this }} add foreign key(id) references raw.records(id);
  end if;
end $$;
{% endmacro %}
