# Docker & MySQL 8.4 Verification Guide

SQLite remains the zero-setup default for local standalone execution (`DATABASE_URL=sqlite:///./data/tracepilot.db`). When running on a machine with **Docker Desktop** and **MySQL 8.4**, follow these steps to verify the full production queue & locking path.

## 1. Start the Docker Stack (Windows PowerShell)

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
```

Wait until `tracepilot-mysql` and `tracepilot-api` report `(healthy)`.

## 2. Verify Alembic Migrations (`0001` → `0002`)

```powershell
docker compose exec api sh -c "cd /app/backend && alembic current"
```

Expected output: `0002_chat_and_metrics (head)`.

## 3. Verify `SELECT ... FOR UPDATE SKIP LOCKED` Job Queue

On MySQL 8.4, `backend/app/queue.py` automatically switches to the `with_for_update(skip_locked=True)` code path when `DATABASE_URL` starts with `mysql`.

```powershell
# Confirm MySQL dialect is active
docker compose exec api python -c "from app.config import get_settings; print('is_mysql:', get_settings().is_mysql)"
# Start a second worker replica briefly to verify zero duplicate reports
docker compose up -d --scale worker=2
```

Submit `INC-042` twice via `http://localhost:8081` and confirm each case completes with exactly **one** row in `reports` and **one** `jobs` row with `state = 'completed'`.

## 4. Verify Persistent Tables & Owner Isolation in MySQL

```powershell
docker compose exec mysql mysql -u tracepilot -ptracepilot_dev_change_me tracepilot -e "SHOW TABLES; SELECT COUNT(*) AS guides FROM guide_chunks; SELECT provider, COUNT(*) AS calls FROM provider_metrics GROUP BY provider;"
```

## 5. Run Integration Tests Against MySQL 8.4

```powershell
$env:DATABASE_URL = "mysql+pymysql://tracepilot:tracepilot_dev_change_me@127.0.0.1:3306/tracepilot"
$env:PYTHONPATH = "$PWD\shared;$PWD\backend;$PWD\worker"
.\.venv\Scripts\python.exe -m unittest tests.test_api_integration tests.test_phase3_integration tests.test_queue_and_retention -v
```

## 6. Clean Shutdown

```powershell
docker compose down -v
```
