# TracePilot Deployment Guide (Sample-Only Public Demo & Full Local Build)

## Recommended Public Portfolio Topology (Synthetic Samples Only)

To safely publish TracePilot without accepting private user logs or credentials:

1. **Managed MySQL 8.4** (e.g., PlanetScale, Railway MySQL, Aiven, or AWS RDS MySQL 8.4)
   - Create database `tracepilot` and a least-privilege user.
2. **Backend API Web Service** (e.g., Render Web Service / Fly.io / Railway)
   - Build from `backend/Dockerfile`.
   - Set environment variables:
     - `DATABASE_URL=mysql+pymysql://<user>:<pass>@<host>:3306/tracepilot`
     - `JWT_SECRET=<cryptographically random 32+ char string>`
     - `UPLOAD_MODE=sample_only` *(disables private file uploads at the API)*
     - `CORS_ORIGINS=https://<your-frontend-domain>`
     - `AI_ENABLED=false`
     - `AI_PROVIDER=disabled`
   - Run migration once before traffic cutover:
     ```bash
     cd backend && alembic upgrade head && python -m app.seed
     ```
   - Configure readiness probe: `GET /ready`
3. **Private Background Worker** (e.g., Render Background Worker / Container host)
   - Build from `worker/Dockerfile`.
   - Set the **exact same `DATABASE_URL`** and `UPLOAD_MODE=sample_only`.
   - Mount a shared volume or configure object storage if running in multi-host upload mode (for `sample_only`, generate/bundle `samples/data` into both images, or share a read-only mount / S3-compatible bucket).
4. **Static React Frontend** (e.g., Vercel / Netlify / Cloudflare Pages)
   - Root directory: `frontend`
   - Build command: `npm run build`
   - Output directory: `dist`
   - Environment variable: `VITE_API_BASE_URL=https://<your-api-domain>/api/v1`

## Release & Rollback Checklist

1. Pin dependencies in `backend/requirements.txt`, `worker/requirements.txt`, and `frontend/package-lock.json`.
2. Apply backward-compatible Alembic migrations (`alembic upgrade head`).
3. Verify `GET /health` and `GET /ready` return HTTP 200.
4. Open the live frontend, click **Try sample incident**, verify `INC-042` completes with `200 attempts`, `150 failures`, `50 successes`, `rate_limit`, and download the PDF.
5. **Rollback**: stop new worker claims, let active leases finish, restore previous compatible API & worker images, and repeat the `INC-042` smoke test.
