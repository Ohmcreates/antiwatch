# Project Watch — Deployment Execution Guide

> **Authorization Gate:** Do NOT run provisioning or billing commands until the user explicitly authorizes the selected cloud provider and logs in via CLI/dashboard.

## 1. Provider Account Setup & CLI Authentication
1. **Railway:** Create account / workspace at `https://railway.com`, then authenticate locally:
   ```bash
   npm install -g @railway/cli
   railway login
   ```
2. **Cloudflare R2:** Create a Cloudflare account -> **R2 Object Storage** -> **Create bucket** (`project-watch-evidence-prod`, private access only, no public `r2.dev` subdomain).
3. **Vercel:** Already authenticated (`frontend` project in `ommgudu2007-4979s-projects`).

## 2. Generate Production Secrets Locally (Never Commit or Paste in Chat)
```bash
# 64-char hex JWT secret
python3 -c "import secrets; print(secrets.token_hex(32))"

# Base64 32-byte AES-256-GCM key for BID_ENCRYPTION_KEYS
python3 -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
```

## 3. Provision Database (PostGIS) & Redis on Railway
1. In Railway Project Dashboard -> **+ Create** -> **Template** -> search **PostGIS** (`postgis/postgis`) and deploy.
2. Connect via Railway PostgreSQL shell / `psql "$DATABASE_URL"` and enable PostGIS:
   ```sql
   CREATE EXTENSION IF NOT EXISTS postgis;
   SELECT PostGIS_Full_Version();
   ```
3. In Railway Project Dashboard -> **+ Create** -> **Database** -> **Add Redis**.

## 4. Deploy FastAPI Backend Service on Railway
1. Link repo or deploy from `/Users/danger/watch`:
   ```bash
   railway init
   railway up
   ```
2. Set production environment variables in **Railway Service -> Variables**:
   - `APP_ENV=production`
   - `ALLOW_DEV_OTP=false`
   - `CORS_ORIGINS=https://frontend-xi-olive-78.vercel.app`
   - `DATABASE_URL=${{PostGIS.DATABASE_URL}}`
   - `REDIS_URL=${{Redis.REDIS_URL}}`
   - `JWT_SECRET=<generated-secret>`
   - `BID_ENCRYPTION_KEYS={"v1":"<generated-b64-key>"}`
   - `BID_ENCRYPTION_ACTIVE_VERSION=v1`
   - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`
   - `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (when R2 adapter is enabled)
3. Run Alembic migrations against the hosted DB:
   ```bash
   railway run .venv/bin/alembic upgrade head
   ```
4. Verify health & readiness:
   ```bash
   curl -i https://<your-railway-domain>.up.railway.app/health
   curl -i https://<your-railway-domain>.up.railway.app/ready
   ```

## 5. Connect Vercel Frontend & Redeploy
```bash
cd /Users/danger/watch/frontend
npx vercel env add VITE_API_URL production
# Enter: https://<your-railway-domain>.up.railway.app
npx vercel --prod --yes
```

## 6. Post-Deploy Verification & Backup Test
1. Verify `https://frontend-xi-olive-78.vercel.app/public` and `/login` connect to `https://<your-railway-domain>.up.railway.app` with zero CORS errors.
2. Run backup & restore drill against a staging DB:
   ```bash
   pg_dump --format=custom --file=backup.dump "$DATABASE_URL"
   pg_restore --dbname="$STAGING_DATABASE_URL" --clean --if-exists backup.dump
   ```
