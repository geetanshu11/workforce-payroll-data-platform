# Database design

Each environment has its own database. `ops` stores operational control, `raw` stores immutable record versions, and `mart` contains typed dbt models. The reporting partition is one month and one site. A correction creates a complete candidate snapshot for that partition using new registers plus carried-forward registers.

## Operational and source tables

| Table | Grain / primary key | Foreign keys and role |
|---|---|---|
| ops.environment | One boolean singleton | Fixed demo/internal database identity |
| ops.sites | site | Client and approved site-label aliases; no unnecessary separate client dimension |
| ops.batches | id | site → sites; base_snapshot records the version reviewed at preview |
| ops.ingestion_files | id; unique batch_id + sha256 | batch_id → batches; archived file, state, extraction preview |
| ops.pipeline_runs | generated id | batch_id → batches; stage attempts and actual execution timestamps |
| ops.validation_errors | generated id | batch_id → batches; rejected files and review issues |
| ops.snapshots | id = approved batch ID | id → batches; site → sites; recorded tolerances and publication time |
| raw.records | id | file_id → ingestion_files; one extracted row at its document grain, immutable source data and references |
| ops.snapshot_records | snapshot_id + record_id | snapshot_id → snapshots; record_id → raw.records |
| ops.snapshot_registers | snapshot_id + kind | snapshot_id → snapshots; file_id → ingestion_files; PRESENT/NIL/NA declaration |
| ops.current_snapshots | period + site | site → sites; snapshot_id → snapshots; atomic publication pointer |
| ops.reconciliation_exceptions | snapshot_id + exception_key | snapshot_id → snapshots; business difference and review explanation |

The partial unique index on active batches allows only one approved/running batch per month/site. Transaction-scoped partition locks protect approval/load/publication. A session lock protects each running stage. Actual concurrent-connection behavior still needs the normal-server test.

## dbt models

All incremental record models have physical primary key `(snapshot_id, record_key)`, and foreign keys from `snapshot_id` to `ops.snapshots.id` and `id` to `raw.records.id`, applied by the dbt post-hook. Each candidate contains complete records for that partition. `delete+insert` replaces candidate keys on retry while keeping earlier snapshots.

| Model | record_key / grain |
|---|---|
| dim_employee | Employee code within month/site snapshot; designation and employment dates as reported that month |
| fact_daily_attendance | Employee code + date |
| fact_monthly_attendance | Employee code; reported total, P/A counts, uninterpreted annotation total |
| fact_payroll | Employee code; printed wage components |
| fact_payslip | Employee code; slip totals and components |
| fact_bonus | Employee code; bonus payable and paid |
| fact_leave | Employee code + leave start date + leave type |
| fact_overtime | Employee code + date; one daily row required |
| fact_advances | Employee code + date; one transaction per day required |
| fact_fines | Employee code + date; one transaction per day required |
| fact_damage_deductions | Employee code + date; one transaction per day required |
| fact_client_billing | Invoice ID |

Unmatched identities use a stable unresolved record key and nullable employee_code. There is deliberately no fact-to-employee foreign key that would discard unmatched records. The source and snapshot foreign keys remain enforced, while SQL reports the missing employee link. Multiple transactions at the same declared daily grain require a reviewed aggregation or a versioned adapter extension; they are rejected as duplicates rather than silently collapsed.

`stg_records` is a typed view over snapshot membership and raw data. `monthly_submission_status` produces a row for each expected register, including missing ones. `payroll_revision_history` uses ROW_NUMBER and LAG across published versions. `executive_summary` aggregates only snapshots referenced by `current_snapshots`. `reconciliation` combines comparison queries and CTE aggregates. These views do not need independent surrogate keys.

## Atomic reporting

Raw and candidate rows can exist before a batch is published. Dashboard queries join `ops.current_snapshots`, so unfinished candidates never appear as completed reports. The pipeline runs dbt transformations, data tests, SQL reconciliation and report export before changing that pointer in one transaction. A load failure rolls back its transaction. A later-stage failure leaves the old pointer intact. A stale draft is rejected if another version was published after its preview.

## Decimal and source lineage

Money and earned-day values use NUMERIC(18,6). Python uses Decimal and generated values use ROUND_HALF_UP. Parquet mirrors DECIMAL(18,6). Each fact retains file checksum, file ID/name, page, source row and original data JSON. The transformed model contains both original component meanings and typed values. No calendar-day maximum is imposed on earned units.

## Limitations

Monthly employee dimensions describe site assignments by reporting month, not a full daily SCD2 history. Date, designation and client do not get separate tables without a business need. Record status updates capture the latest review decision and reviewer; a separate immutable history of every exception-comment edit is not implemented. No encryption-at-rest or automated backup service is bundled.
