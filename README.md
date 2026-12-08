# Workforce & Payroll Data Platform

A local data engineering application that processes monthly workforce records and compares attendance, wages, payslips, bonuses and deductions. It flags discrepancies for review and publishes downloadable reports.

## Features

- PDF, Excel and CSV ingestion with extraction previews and validation.
- Incremental monthly processing, duplicate detection and versioned corrections.
- SQL reconciliation, missing-record checks and grouped review items.
- Attendance, payroll and client operations dashboards.

## Architecture

```text
Monthly files → Python → PostgreSQL → dbt → Streamlit
                   └── Parquet archive
             Airflow orchestrates processing
```

Python handles extraction and validation. PostgreSQL stores records, dbt builds reporting models, and Airflow coordinates approved batches. Docker Compose runs the services locally.

## Run locally

Install Docker Desktop (Linux containers). From the project directory in PowerShell:

```powershell
Copy-Item .env.example .env
docker compose -p workforce-demo up --build -d
```

Open http://localhost:8505. If the port is busy, change `APP_PORT` in `.env` and recreate the services with `docker compose -p workforce-demo up -d`.

In **Monthly upload**, choose `2022-06` and `SIM-SITE-01`, then upload the CSV files from `demo/monthly/2022-06/SIM-SITE-01/`. Preview and approve the batch. Open Overview when the status is `published`.

Try July for incremental ingestion, re-upload July to test duplicate handling, or upload `demo/scenarios/corrected_june_wages.csv` as document type `wages` for June to test reconciliation. PDF and Excel alternatives are in `demo/formats/`. Submit only one copy of each register.

Stop services without deleting data:

```powershell
docker compose -p workforce-demo stop
```

## Data and limitations

All bundled records are synthetic, covering nine months across two fictional sites. They are provided for demonstration and testing only. No real employee, client or payroll records are included.

The application supports specific text-based document layouts, not arbitrary or scanned PDFs. Reconciliation flags are review items, not proof of incorrect payments. This is a local prototype, not a production payroll system. Shared deployment requires authentication, access controls and backups.

See [document formats](docs/formats.md), [monthly workflow](docs/accounts_guide.md), [setup and tests](docs/windows_setup.md) and [data assumptions](docs/provenance_privacy.md).
