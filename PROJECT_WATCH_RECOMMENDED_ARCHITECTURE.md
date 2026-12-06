# Project Watch — Recommended Architecture

## Selected Practical Pilot Architecture
- **Frontend (Already Hosted):** **Vercel** (`https://frontend-xi-olive-78.vercel.app/`) — React + Vite SPA over HTTPS with `VITE_API_URL` pointing to the hosted backend.
- **Backend API & Workers:** **Railway** (Singapore `asia-southeast1` region) running the existing FastAPI `Dockerfile` (1–2 GB RAM allocation, 2 Uvicorn workers for ML/GeoPandas headroom, HTTPS TLS termination).
- **Database:** **Railway PostGIS Template** (`postgis/postgis`, PostgreSQL 16 + PostGIS enabled via `CREATE EXTENSION postgis;`) on private Railway networking with encrypted connections and scheduled backups.
- **Cache & Rate Limiting:** **Railway Redis** on private networking (`REDIS_URL`) backing `project_watch/api/rate_limit.py`.
- **Private Evidence Object Storage:** **Cloudflare R2** private bucket (zero egress fees, S3-compatible `boto3` presigned URLs for site photos and audit PDFs).
- **MFA & Satellite (Optional/Configured):** SMTP / SMS provider credentials via env vars (`ALLOW_DEV_OTP=false` in production); Google Earth Engine service account (`GEE_ENABLED=true`) when agency credentials are authorized.

## Why This Architecture Fits Project Watch
1. **Lowest Total Cost Without Compromising Security:** Pools FastAPI, PostGIS, and Redis into one Railway workspace (~$15–$25/mo) and leverages Cloudflare R2's $0 egress and 10 GB free tier for evidence media.
2. **Low Latency for India:** Vercel Edge + Railway Singapore (`asia-southeast1`) + Cloudflare R2 global edge.
3. **Zero Vendor Lock-In:** Standard `Dockerfile`, `DATABASE_URL`, `REDIS_URL`, and S3-compatible `boto3` APIs allow clean migration to AWS/GCP/NIC cloud later.
4. **Full Feature Support:** Preserves 6-role RBAC, AES-256-GCM bid encryption, GeoAlchemy2/PostGIS spatial queries, Alembic migrations, offline IndexedDB sync, and `/ready` dependency checks.
