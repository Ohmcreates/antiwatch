# Project Watch — Cloud Provider Comparison

All pricing and technical capabilities below are verified against current official provider documentation (USD billing converted at ~₹85/USD for indicative INR planning).

## 1. Backend Hosting Comparison (FastAPI Container)

| Criterion | Railway | Render | Fly.io |
| :--- | :--- | :--- | :--- |
| **Pricing Model** | Hobby: **$5/mo** (includes $5 usage credit); Pro: **$20/mo** (includes $20 credit). Usage: ~$10/GB RAM/mo, ~$20/vCPU/mo, $0.05/GB egress | Workspace: Hobby **$0/mo** (1 seat, 5 GB bandwidth) or Pro **$25/mo** (25 GB bandwidth). Services: Starter **$7/mo** (512 MB), Standard **$25/mo** (2 GB) | Per-second Machines: ~$2.19/mo (256 MB) to ~$6.70/mo (1 GB shared CPU); Performance from $33/mo (2 GB); $0.02/GB egress (NA/EU) |
| **Free Tier & Limits** | $0 trial (30-day limited credit, not permanent) | Free tier sleeps after 15 min inactivity (unusable for webhooks/auth) | No permanent free tier for always-on + managed DB |
| **Small Pilot Cost (1–2 GB RAM)** | **~$12–$20/mo** (pooled with DB/Redis on Hobby/Pro) | **$25/mo** (Standard 2 GB) + workspace/DB | **~$6.70–$15/mo** compute (DB separate) |
| **Deployment Complexity** | Low (`Dockerfile` auto-detected, `railway up`, private networking) | Low (`Dockerfile` / GitHub auto-deploy) | Medium (`fly.toml`, `flyctl`) |
| **TLS & Custom Domains** | Automatic HTTPS/TLS + custom domains | Automatic HTTPS/TLS + custom domains | Automatic HTTPS/TLS + custom domains ($2/mo dedicated IPv4) |
| **India Latency** | Singapore (`asia-southeast1`, ~40–70 ms to India) | Singapore (~45–75 ms to India) | Mumbai (`bom`) & Singapore (`sin`) (~10–65 ms) |
| **Vendor Lock-In** | Low (standard `Dockerfile` + Postgres/Redis URLs) | Low (standard `Dockerfile` + Postgres/Redis URLs) | Low-Medium (Fly-specific `fly.toml` / Machines) |

## 2. Managed Database Comparison (PostgreSQL + PostGIS)

| Criterion | Railway PostGIS Template | Render Managed PostgreSQL | Fly.io Managed Postgres (MPG) |
| :--- | :--- | :--- | :--- |
| **Monthly Base Cost** | Usage-based (~$0.15/GB disk + RAM/CPU; ~$5–$10/mo small) | Free expires in 30 days; Paid from **$6–$19+/mo** + $0.30/GB storage | Starts at **$38/mo** (Basic) + ~$0.28/GB storage |
| **PostGIS Support** | Supported via **PostGIS Template** (`postgis/postgis`) + `CREATE EXTENSION postgis;` (default Postgres plugin lacks PostGIS binaries) | Supported (`CREATE EXTENSION postgis;` on paid tiers) | Native **PostGIS** extension toggle in dashboard / `flyctl` |
| **Automated Backups** | Volume snapshots / scheduled backups | Automated daily backups on paid tiers | Automated backups + Point-in-Time Recovery (PITR) |

## 3. Managed Redis Comparison

| Criterion | Railway Redis | Render Key Value (Redis) | Upstash Redis |
| :--- | :--- | :--- | :--- |
| **Monthly Cost** | Usage-based (~$2–$5/mo for 256 MB) | Free (ephemeral/limited); Paid from **$10/mo** | Free tier (capped commands); Pay-as-you-go / Fixed from $10/mo |
| **Compatibility** | Standard `REDIS_URL` over private network | Standard `REDIS_URL` | TLS `rediss://` URL (Mumbai/Singapore regions) |

## 4. Private Object Storage Comparison (Evidence Photos & PDFs)

| Criterion | Cloudflare R2 | AWS S3 (Standard) | Google Cloud Storage |
| :--- | :--- | :--- | :--- |
| **Free Tier** | **10 GB/mo** storage, 1M Class A, 10M Class B requests (permanent) | 5 GB (first 12 months only) | 5 GB-mo (`us-central1` only, not Mumbai) |
| **Storage Cost / GB** | **$0.015 / GB-month** | **$0.023 / GB-month** | ~$0.020–$0.023 / GB-month |
| **Egress Cost** | **$0.00 (Zero egress fees)** | **$0.09 / GB** (after 100 GB free) | ~$0.12 / GB |
| **S3 API / Security** | S3-compatible (`boto3`), private buckets, presigned URLs | Native S3, IAM, KMS, private buckets, presigned URLs | HMAC/GCS SDK, IAM, private buckets, signed URLs |
