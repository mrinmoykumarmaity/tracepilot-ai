# TracePilot — Disaster Recovery & Rollback Runbook

## 1. Preserving Persistent Volumes (Docker)
TracePilot stores durable state in three named Docker volumes:
- `tracepilot_mysql_data` — MySQL 8.4 database (all users, cases, reports, chat history, metrics, ML registry, evaluation runs)
- `tracepilot_chroma_data` — Persistent ChromaDB runbook vector index (`R01`–`R08` only)
- `tracepilot_uploads_data` — Transient private uploads (24h max TTL)

**Never run `docker compose down -v` or `docker volume prune` on production data.**

## 2. Backup & Restore (MySQL 8.4)
```powershell
# Logical backup (uses container env vars without exposing secrets)
docker compose exec -T mysql sh -c 'mysqldump -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"' > backup-tracepilot.sql

# Restore
Get-Content backup-tracepilot.sql | docker compose exec -T mysql sh -c 'mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE"'
```

## 3. Disk Full / Read-Only Docker VM Recovery
If host `C:` hits `0 bytes` free and Docker remounts `/var/lib/docker` read-only:
1. Free at least **10–15 GB** on `C:` (Recycle Bin, `pip`/`npm` caches, unused files).
2. Restart Docker Desktop (`docker desktop start`). **Do not factory reset.**
3. Verify storage writability: `docker exec tracepilot-api sh -c "touch /tmp/rw && rm /tmp/rw"`.
4. Safely reclaim stale build cache only: `docker builder prune -f`.
5. Rebuild sequentially (`frontend`, then `api`, then `worker`) and bring services up (`docker compose up -d --no-deps api worker frontend`).

## 4. ML Model Rollback (`iforest-v1.2.0` → `iforest-v1.1.0`)
Previous model artifacts remain persisted under `ml_models/`:
- `iso_forest_iforest-v1.0.0.joblib`
- `iso_forest_iforest-v1.1.0.joblib`
- `iso_forest_iforest-v1.2.0.joblib`

To roll back immediately, update `ml_models/active_model.json` to point to `iforest-v1.1.0` and restart `api` and `worker` (no retraining required).

## 5. Git Checkpoint Rollback
- Phase 3 stable tag: `v3.0.0-phase3-stable` (`27c261364b31ea073071915537a2dfbabec11432`)
- Phase 4 stable tag: `v4.0.0-phase4-stable` (`741ea3d10ec847d16684059b34954e31e2b7d9e5`)

## 6. Database Migration Rollback
```powershell
cd backend
alembic downgrade 0002_chat_and_metrics
# Re-apply:
alembic upgrade head
```
(Rebuilding ChromaDB runbook vectors is non-destructive via `POST /api/v1/ai/rag/reindex`.)
