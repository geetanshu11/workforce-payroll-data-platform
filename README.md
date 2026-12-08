# Workforce & Payroll Data Platform

A data engineering project for processing monthly attendance, payroll and employee records. The application compares different registers, identifies discrepancies and generates reports.

## What it does

- Reads PDF, Excel and CSV files.
- Processes new monthly data without duplicating existing records.
- Handles corrections to previous payroll records.
- Compares attendance, wages, bonuses and payslips.
- Displays results through a Streamlit dashboard.

## Tech Stack

Python, PostgreSQL, SQL, dbt, Airflow, Streamlit, Docker and Parquet.

## Running the project

Start Docker Desktop and run:

```powershell
Copy-Item .env.example .env
docker compose -p workforce-demo up --build -d
```

Open http://localhost:8505.

Sample monthly files are available in the `demo` folder.

## Data

The repository contains synthetic workforce and payroll records for demonstration and testing. No confidential company data is included.

The application runs locally and supports predefined document formats.
