# Project Watch — Cloud Deployment Decision & Readiness Gate

## 1. Deployment Readiness Gate

| Requirement | Status | Required Action |
| :--- | :--- | :--- |
| **Provider selected** | **PASS (Recommended)** | User to approve **Vercel + Railway (PostGIS & Redis) + Cloudflare R2** |
| **Backend hosting** | **BLOCKED** | User to sign in to Railway (`railway login`) and authorize workspace plan ($5 Hobby / $20 Pro) |
| **PostgreSQL/PostGIS** | **BLOCKED** | Deploy Railway **PostGIS** template and run `CREATE EXTENSION postgis;` + `alembic upgrade head` |
| **Redis** | **BLOCKED** | Add Railway **Redis** service and wire `REDIS_URL` |
| **Object storage** | **BLOCKED** | Create private **Cloudflare R2** bucket and wire `boto3` presigned-URL adapter in backend |
| **Backend secrets** | **BLOCKED** | Generate `JWT_SECRET` & `BID_ENCRYPTION_KEYS` in Railway Variables (never in Git/chat) |
| **MFA delivery** | **BLOCKED** | Configure live `SMTP_*` / `SMS_*` provider credentials (`ALLOW_DEV_OTP=false`) |
| **Vercel API URL** | **BLOCKED** | Set `VITE_API_URL` in Vercel after backend domain is live, then redeploy |
| **GEE credentials** | **BLOCKED (Optional)** | Add Google Earth Engine service account JSON if live satellite imagery is required |

## 2. Repository Compatibility Findings (Phase 4)
- `Dockerfile` currently uses `--workers 4`; for a 1–2 GB RAM pilot container with `lightgbm`, `geopandas`, and `sentence-transformers`, `--workers 2` is recommended to avoid OOM.
- `project_watch/api/main.py` already supports `CORS_ORIGINS`, strips `localhost` when `APP_ENV=production`, emits `X-Request-ID`, and checks DB + Redis in `GET /ready`.
- `project_watch/api/main.py` mounts `/uploads` on local disk; migrating `egov.py` / `main.py` uploads to private R2 presigned URLs is required before scaling to multiple backend replicas.

## 3. Authorization & Final Maturity Level
- **Deployment Authorized:** **Not yet authorized** (no paid services provisioned).
- **Final Maturity Level:** **Level 4 — Integrated Audit Pilot** (hosted Vercel frontend + verified local full-stack backend). Remains Level 4 until the Railway backend, PostGIS, Redis, R2 storage, and live MFA are provisioned and verified end-to-end.
