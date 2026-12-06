# Project Watch (AntiWatch)

**Monitor. Investigate. Verify.**  
*Every project leaves evidence. Every rupee deserves accountability.*

- **Live Frontend:** https://projectwatch-app.vercel.app/
- **Repository:** https://github.com/Ohmcreates/antiwatch

---

## Overview

**Project Watch** is a PMGSY Public Procurement and Infrastructure Audit Intelligence Platform connecting procurement tenders, bidder relationship graphs, financial disbursements, GPS-geofenced field evidence, and Sentinel-2 satellite observations into one verifiable audit ledger.

> **Audit Principle:** AI-generated risk scores are investigation leads for authorized human review—never automated proof of misconduct.

---

## Six Isolated User Portals

| Role | Entry Route | Scope |
| :--- | :--- | :--- |
| **Public (RTI)** | `/`, `/public` | Open project transparency overview, citizen complaint submission, and reference tracking (no login required) |
| **Company / Bidder** (`contractor`) | `/contractor` | Company profile, open tender eligibility, encrypted bid submission (isolated from competitor bids) |
| **Government Department** (`dept_officer`) | `/tenders` | Tender creation, publishing, two-stage technical/financial evaluation, contract awards |
| **Auditor** (`auditor`) | `/audit-intelligence`, `/ledger`, `/network` | 7 integrated Audit Intelligence modules, bidder network graphs, payment/construction cross-checks |
| **Site Engineer** (`site_engineer`) | `/field`, `/satellite` | GPS geofence verification, live camera capture, IndexedDB offline upload queue & sync |
| **System Administrator** (`admin`) | `/settings`, `/ledger` | Organization/user governance, rule weights, session revocation, immutable audit logs |

---

## Tech Stack

- **Frontend:** React 18, TypeScript, Vite 6, Tailwind CSS v4, React Router, Lucide Icons, Vitest, Playwright
- **Backend:** FastAPI, SQLAlchemy, SQLite / PostgreSQL, LightGBM + SHAP, AES-256-GCM bid encryption, Google Earth Engine (Sentinel-2) integration
- **Deployment:** Frontend hosted on Vercel (`https://frontend-xi-olive-78.vercel.app/`). Connecting live authentication and workspaces requires running the FastAPI backend locally or setting `VITE_API_URL` to a hosted backend instance.

---

## Local Development

### 1. Backend (FastAPI)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn project_watch.api.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend (React + Vite)

```bash
cd frontend
npm install
npm run dev
```

### 3. Verification Suites

```bash
# Backend regression suite
make test

# Frontend unit tests & production build
cd frontend && npm test && npm run build

# Playwright E2E (6 roles + 6 responsive viewports + role isolation)
cd frontend && npx playwright test --reporter=list
```
