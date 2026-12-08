# Windows 11 installation

## What you need

Use Docker Desktop with its WSL2 backend and Linux containers. The laptop target is 16 GB RAM with about 6 GB for WSL. Keep the project in a normal local folder, for example `C:\Projects\workforce_platform`. Extract the ZIP before running commands. Do not run the application from inside the ZIP preview.

The steady-state limits are 768 MB for PostgreSQL, 1 GB for Streamlit and 2.25 GB for the Airflow scheduler and its one active worker. The optional Airflow web interface adds 768 MB. These are configured limits, not measured laptop performance. Leave the optional interface off initially. First-time image builds require internet access and can take substantial time and disk space.

## First start

1. Start Docker Desktop and wait for its engine to be ready.
2. Open the extracted project folder in File Explorer. Click the address bar, type `powershell`, and press Enter.
3. Check Docker:

```powershell
docker version
docker compose version
```

4. Create the local settings and start the services:

```powershell
Copy-Item .env.example .env
docker compose -p workforce-demo up --build -d
docker compose -p workforce-demo ps -a
```

`setup` and `airflow-init` should finish with exit code 0. `postgres`, `app` and `scheduler` should remain running. The scheduler starts only after database initialization completes.

5. Open http://localhost:8505 in your browser. This address is your own computer. The application port is bound to 127.0.0.1.
6. Follow the accounts guide to preview and approve the first month. **Approved** means queued; **published** means the full processing sequence succeeded. Open exceptions remain business review items.

## Check the installation

Use these commands to check your installation:

```powershell
docker compose -p workforce-demo config --quiet
docker compose -p workforce-demo exec scheduler airflow dags list-import-errors
docker compose -p workforce-demo logs --tail 100 scheduler
```

Upload June and July, re-upload July, and submit the correction example described in the accounts guide. Confirm that the reports remain stable during a failed or incomplete batch.

To run the integration suite in a disposable test database:

```powershell
docker compose -p workforce-demo exec postgres createdb -U workforce workforce_test
docker compose -p workforce-demo run --rm `
  -e TEST_DATABASE_URL=postgresql://workforce:localdemo@postgres:5432/workforce_test `
  app pytest -q
```

If `workforce_test` already exists, skip the creation command. The tests reset only a database explicitly named with the `_test` suffix. Replace `localdemo` if you changed the demonstration password. 

## Everyday use

```powershell
docker compose -p workforce-demo start
docker compose -p workforce-demo stop
```

Stopping preserves the database and raw records in Docker volumes. Do not use `down -v` unless you intentionally want to erase those records.

## Troubleshooting

- **Page does not open:** run `docker compose -p workforce-demo ps -a`, then `docker compose -p workforce-demo logs --tail 80 app`.
- **Batch remains approved:** inspect scheduler logs. Check that the DAG appears and is enabled. The normal discovery interval is one minute.
- **Batch failed:** read its error in Monthly upload. A dbt failure has local logs under `/data/logs/<batch-id>`. Correct the source if needed, or queue a safe restart after fixing the environment.
- **Container exited or memory pressure:** keep the optional Airflow web service off, close heavy applications and check `docker stats`. Limits have not been benchmarked on this laptop.
- **Port already used:** change `APP_PORT` in `.env`, then run `docker compose -p workforce-demo up -d`. Open the new localhost port.
- **Permission issues:** all normal application workers use UID 1000; the setup service initializes the shared volume. Do not change volume ownership casually.

## Optional Airflow web interface

```powershell
docker compose -p workforce-demo exec scheduler airflow users create `
  --username admin --firstname Local --lastname User --role Admin `
  --email local@example.invalid --password ChooseYourOwnPassword
docker compose -p workforce-demo --profile monitor up -d airflow-web
```

Open http://localhost:8080. Use a password you chose. The accounts application already shows processing status, so this interface is optional.

## Manual CLI

The CLI requires the same reviewed approval as the interface. Run `python -m facility.cli --help` inside the app container. For an existing approved batch:

```powershell
docker compose -p workforce-demo exec app python -m facility.cli run BATCH_ID
docker compose -p workforce-demo exec app python -m facility.cli status
```

Use the batch ID shown in the application. Avoid manually running a batch while Airflow is processing it; the batch lock will reject concurrent execution.

## Private environment

Copy `config/internal.env.example` to `.env.internal`. Set a private, URL-safe alphanumeric password and secret. Then start a distinct Compose project:

```powershell
docker compose --env-file .env.internal -p workforce-internal up --build -d
```

Open http://localhost:8502. Add the actual site and client in Site settings, including exact site phrases from the source documents. Do not change the real records' reporting periods. Use one employee identity namespace per monthly dataset.

Separate project names create separate databases and volumes. The database and storage mode markers also reject switching an existing environment between demo and internal.

## Backup

Back up both PostgreSQL and the records volume. A database-only backup cannot reproduce the original archived files. Stop uploads and the scheduler while taking a coordinated backup, and test restoration into a separate environment before operational use. No automated backup/restore service is included.

Reference documentation: [Docker Desktop WSL](https://docs.docker.com/desktop/features/wsl/), [Compose services](https://docs.docker.com/reference/compose-file/services/), [Airflow 2.11 Docker setup](https://airflow.apache.org/docs/apache-airflow/2.11.0/howto/docker-compose/index.html).
