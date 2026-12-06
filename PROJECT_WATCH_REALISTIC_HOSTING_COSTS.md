# Project Watch — Realistic Hosting Cost Estimates

*Indicative INR conversion assumes **1 USD ≈ ₹85** (variable with exchange rates and usage). Free tiers (such as Vercel Hobby or Cloudflare R2 10 GB) are subject to provider terms and are not guaranteed permanently for commercial/government workloads.*

## Scenario A — Minimal Pilot (Synthetic Data & Low Traffic)
- **Workload:** 1 FastAPI container (512 MB–1 GB RAM), 1 small PostGIS DB (1–5 GB), 1 small Redis (128 MB), < 5 GB evidence photos.
- **Railway Hobby ($5 base + usage):** ~$12–$15/month (**~₹1,020–₹1,275/month**)
  - FastAPI compute + PostGIS + Redis pooled usage (~$10–$14/mo) + volume disk (~$0.75/mo) + low egress (<$0.50/mo)
- **Cloudflare R2 (< 10 GB, $0 egress):** $0.00/month (**₹0**)
- **Vercel Frontend (Hobby):** $0.00/month (**₹0**)
- **Email/SMS MFA:** $0 (free dev/low-volume SMTP tier) to ~$5/month (**₹0–₹425/month**)
- **Total Scenario A:** **~$12–$20 / month (~₹1,020–₹1,700 / month)**

## Scenario B — Small Real-World Pilot (Limited Departments, Contractors & Projects)
- **Workload:** FastAPI (1.5–2 GB RAM, 2 workers for LightGBM/GeoPandas), PostGIS (10–20 GB + snapshots), Redis (256 MB), 25 GB evidence photos/PDFs, transactional MFA OTPs.
- **Railway Pro ($20 base credit + usage overage):** ~$25–$35/month (**~₹2,125–₹2,975/month**)
- **Cloudflare R2 (25 GB: 10 GB free + 15 GB × $0.015):** ~$0.23/month (**~₹20/month**)
- **Vercel Frontend (Pro if team collaboration needed, else Hobby $0):** $0–$20/month (**₹0–₹1,700/month**)
- **SMTP/SMS OTP Delivery (e.g., Resend/Postmark + MSG91/Twilio):** ~$5–$15/month (**~₹425–₹1,275/month**)
- **Monitoring / Uptime (Better Stack / Sentry free/starter):** $0–$10/month (**₹0–₹850/month**)
- **GEE Satellite API:** $0 (non-commercial research/eligible govt quota) or GCP billing if commercial
- **Total Scenario B:** **~$30–$80 / month (~₹2,550–₹6,800 / month)**

## Scenario C — Growth Configuration (Multi-District Traffic & Heavy Evidence Storage)
- **Workload:** FastAPI (4 GB RAM, 2+ vCPU / autoscaling), Managed PostGIS HA + PITR (100 GB), Redis (1 GB), 500 GB evidence storage, high OTP & audit volume.
- **Backend + PostGIS + Redis (Railway Pro/Scale or AWS/GCP):** ~$110–$180/month (**~₹9,350–₹15,300/month**)
- **Cloudflare R2 (500 GB × $0.015, $0 egress):** ~$7.35/month (**~₹625/month**)
- **Vercel Pro + Monitoring + SMS/Email:** ~$45–$80/month (**~₹3,825–₹6,800/month**)
- **Total Scenario C:** **~$162–$267 / month (~₹13,770–₹22,695 / month)**
