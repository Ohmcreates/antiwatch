import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Eye,
  FileSearch,
  Lock,
  Menu,
  Network,
  Radar,
  Satellite,
  ShieldCheck,
  Sparkles,
  Wallet,
  X,
} from "lucide-react";

interface DemoProject {
  id: string;
  name: string;
  corridor: string;
  budget: string;
  riskScore: number;
  riskLabel: "High" | "Medium" | "Low";
  procurement: {
    bidders: number;
    sharedIpOrDirector: string;
    bidSpread: string;
    signal: string;
  };
  financial: {
    disbursed: string;
    physicalProgress: string;
    variance: string;
    signal: string;
  };
  construction: {
    ndviDelta: string;
    fieldPhotos: number;
    gpsMatch: string;
    signal: string;
  };
}

const DEMO_PROJECTS: DemoProject[] = [
  {
    id: "NH48",
    name: "NH-48 Corridor Widening (Pkg IV)",
    corridor: "Western Logistics Belt",
    budget: "₹ 412.0 Cr",
    riskScore: 78.4,
    riskLabel: "High",
    procurement: {
      bidders: 3,
      sharedIpOrDirector: "2 bidders share registered signatory & address",
      bidSpread: "0.41% spread across L1/L2",
      signal: "Potential bid-rotation cluster flagged for auditor review",
    },
    financial: {
      disbursed: "74% released",
      physicalProgress: "41% verified",
      variance: "+33% disbursement lead",
      signal: "Milestone 3 invoice preceded satellite earthwork confirmation",
    },
    construction: {
      ndviDelta: "-0.04 (stalled clearing)",
      fieldPhotos: 14,
      gpsMatch: "11/14 within 35m geofence",
      signal: "3 site photos captured outside corridor boundary",
    },
  },
  {
    id: "ML04",
    name: "Metro Line 4 Elevated Viaduct",
    corridor: "East-West Urban Transit",
    budget: "₹ 890.5 Cr",
    riskScore: 46.2,
    riskLabel: "Medium",
    procurement: {
      bidders: 6,
      sharedIpOrDirector: "No shared directors detected",
      bidSpread: "6.8% healthy spread",
      signal: "Competitive tender participation across 6 pre-qualified firms",
    },
    financial: {
      disbursed: "52% released",
      physicalProgress: "47% verified",
      variance: "+5% normal buffer",
      signal: "Mobilization advance reconciled against pier cap schedule",
    },
    construction: {
      ndviDelta: "-0.19 (active deck erection)",
      fieldPhotos: 38,
      gpsMatch: "38/38 within 20m geofence",
      signal: "Pier 19–24 pouring verified; steel batch test pending upload",
    },
  },
  {
    id: "DW09",
    name: "District Water Grid & Treatment",
    corridor: "Northern Rural Basin",
    budget: "₹ 164.0 Cr",
    riskScore: 18.5,
    riskLabel: "Low",
    procurement: {
      bidders: 8,
      sharedIpOrDirector: "Independent entities verified",
      bidSpread: "11.2% spread",
      signal: "Open e-procurement with full public bid disclosure",
    },
    financial: {
      disbursed: "61% released",
      physicalProgress: "63% verified",
      variance: "-2% conservative draw",
      signal: "Disbursements strictly aligned with certified measurement books",
    },
    construction: {
      ndviDelta: "-0.26 (trenching & tank slab)",
      fieldPhotos: 52,
      gpsMatch: "52/52 within 15m geofence",
      signal: "All intake structures corroborated by Sentinel-2 & site logs",
    },
  },
];

const HOW_IT_WORKS_STEPS = [
  {
    code: "01",
    title: "Discover",
    headline: "Ingest public tenders, contracts, and project baselines.",
    detail:
      "Every infrastructure award enters the ledger with budget ceilings, corridor coordinates, milestones, and participating bidder metadata.",
    metric: "Public & Department Portals",
  },
  {
    code: "02",
    title: "Connect",
    headline: "Map corporate relationships, bids, and payment flows.",
    detail:
      "Entity resolution links shared directors, addresses, bank patterns, and recurring bid pairs across multi-company tender histories.",
    metric: "Bidder Network Graph",
  },
  {
    code: "03",
    title: "Observe",
    headline: "Pair field engineer captures with Sentinel-2 satellite telemetry.",
    detail:
      "Offline-resilient site photos carry SHA-256 hashes and GPS coordinates, cross-checked against multi-temporal NDVI and NDBI change.",
    metric: "Field + Satellite Evidence",
  },
  {
    code: "04",
    title: "Investigate",
    headline: "Surface explainable cross-module risk signals.",
    detail:
      "Procurement, financial velocity, and physical construction gaps combine into transparent, auditable risk scores—never black-box verdicts.",
    metric: "Cross-Module Intelligence",
  },
  {
    code: "05",
    title: "Verify",
    headline: "Document findings in an immutable audit trail.",
    detail:
      "Auditors review linked evidence packages, record determinations, and publish accountable status updates without altering historical logs.",
    metric: "Immutable Audit Ledger",
  },
];

const ROADMAP_STAGES = [
  {
    stage: "Stage 1",
    title: "Core Ledger & 6-Role RBAC",
    status: "Implemented",
    tone: "emerald" as const,
    description:
      "Public RTI portal, contractor workspace, department tender management, auditor investigations, site engineer capture, and admin controls.",
  },
  {
    stage: "Stage 2",
    title: "Field GPS & Satellite Pipeline",
    status: "Partially implemented",
    tone: "emerald" as const,
    description:
      "Offline IndexedDB capture and SHA-256 hashing are implemented; live Google Earth Engine Sentinel-2 fetches require configured agency credentials.",
  },
  {
    stage: "Stage 3",
    title: "Real-World AI Calibration",
    status: "Under verification",
    tone: "amber" as const,
    description:
      "Evaluating procurement anomaly scoring against independently labelled public tender datasets with reproducible holdout validation.",
  },
  {
    stage: "Stage 4",
    title: "Hosted Multi-Agency Scale",
    status: "Planned",
    tone: "neutral" as const,
    description:
      "Managed PostgreSQL, Redis rate-limiting, automated encrypted backups, and multi-agency SSO rollout.",
  },
];

export function LandingPage() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("NH48");
  const [consoleTab, setConsoleTab] = useState<
    "procurement" | "financial" | "construction"
  >("procurement");
  const [activeStep, setActiveStep] = useState<number>(0);

  const selectedProject =
    DEMO_PROJECTS.find((p) => p.id === selectedProjectId) ?? DEMO_PROJECTS[0];

  const riskBadgeStyle =
    selectedProject.riskLabel === "High"
      ? "bg-[#D65A5A]/15 text-[#f29b9b] border-[#D65A5A]/40"
      : selectedProject.riskLabel === "Medium"
        ? "bg-[#E6A84A]/15 text-[#f5cb86] border-[#E6A84A]/40"
        : "bg-[#40A982]/15 text-[#7de0ba] border-[#40A982]/40";

  return (
    <div className="min-h-screen bg-[#F7F7F2] text-[#101827] selection:bg-[#40A982]/25">
      {/* Sticky Minimal Navigation */}
      <header className="sticky top-0 z-40 border-b border-[#e4e2da]/90 bg-[#F7F7F2]/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#101827] text-white">
              <Radar className="h-4 w-4 text-[#40A982]" />
            </span>
            <div className="leading-tight">
              <span className="block text-sm font-semibold tracking-tight text-[#101827]">
                Project Watch
              </span>
              <span className="block text-[10px] uppercase tracking-[0.14em] text-[#64748b]">
                Monitor · Investigate · Verify
              </span>
            </div>
          </Link>

          <nav
            aria-label="Primary"
            className="hidden items-center gap-7 text-sm text-[#475569] md:flex"
          >
            <a href="#platform" className="hover:text-[#101827] transition-colors">
              Platform
            </a>
            <a href="#intelligence" className="hover:text-[#101827] transition-colors">
              Intelligence
            </a>
            <a href="#how-it-works" className="hover:text-[#101827] transition-colors">
              How it works
            </a>
            <a href="#security" className="hover:text-[#101827] transition-colors">
              Evidence and security
            </a>
            <a href="#roadmap" className="hover:text-[#101827] transition-colors">
              About
            </a>
          </nav>

          <div className="hidden items-center gap-2.5 md:flex">
            <Link
              to="/login"
              className="rounded-full px-4 py-2 text-sm font-medium text-[#101827] hover:bg-[#e8e6de] transition-colors"
            >
              Sign in
            </Link>
            <Link to="/login?register=1" className="btn-primary">
              Request access
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          <button
            type="button"
            aria-label="Toggle navigation menu"
            onClick={() => setMobileMenuOpen((o) => !o)}
            className="inline-flex items-center justify-center rounded-lg border border-[#cfc9be] bg-white p-2 text-[#101827] md:hidden"
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>

        {mobileMenuOpen && (
          <div className="border-t border-[#e4e2da] bg-[#F7F7F2] px-4 py-4 md:hidden">
            <div className="flex flex-col gap-3 text-sm font-medium text-[#475569]">
              <a href="#platform" onClick={() => setMobileMenuOpen(false)}>
                Platform
              </a>
              <a href="#intelligence" onClick={() => setMobileMenuOpen(false)}>
                Intelligence
              </a>
              <a href="#how-it-works" onClick={() => setMobileMenuOpen(false)}>
                How it works
              </a>
              <a href="#security" onClick={() => setMobileMenuOpen(false)}>
                Evidence and security
              </a>
              <a href="#roadmap" onClick={() => setMobileMenuOpen(false)}>
                About
              </a>
              <div className="mt-2 flex flex-col gap-2 border-t border-[#e4e2da] pt-3">
                <Link
                  to="/login"
                  className="btn-secondary w-full"
                  onClick={() => setMobileMenuOpen(false)}
                >
                  Sign in
                </Link>
                <Link
                  to="/login?register=1"
                  className="btn-primary w-full"
                  onClick={() => setMobileMenuOpen(false)}
                >
                  Request access
                </Link>
              </div>
            </div>
          </div>
        )}
      </header>

      {/* Hero Section */}
      <section className="mx-auto max-w-6xl px-4 pb-16 pt-14 sm:px-6 sm:pt-20 lg:pb-24">
        <div className="mx-auto max-w-3xl text-center">
          <div className="inline-flex items-center gap-2 rounded-full border border-[#cfc9be] bg-white px-3.5 py-1 text-xs font-medium text-[#475569]">
            <span className="h-2 w-2 rounded-full bg-[#40A982]" />
            Public Infrastructure &amp; Audit Intelligence
          </div>
          <h1 className="mt-6 font-editorial-serif text-4xl leading-[1.06] tracking-tight text-[#101827] sm:text-6xl">
            Monitor every project.{" "}
            <span className="italic text-[#2d8a68]">Question every anomaly.</span>{" "}
            Verify every outcome.
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-base leading-relaxed text-[#475569] sm:text-lg">
            Every project leaves evidence. Every rupee deserves accountability.
            Project Watch connects procurement tenders, bidder networks, payment
            milestones, GPS field captures, and Sentinel-2 satellite telemetry in
            one auditable platform.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <a href="#platform" className="btn-primary px-6 py-3">
              Explore the platform
              <ArrowRight className="h-4 w-4" />
            </a>
            <a href="#how-it-works" className="btn-secondary px-6 py-3">
              See how it works
            </a>
            <Link
              to="/login"
              className="rounded-full px-4 py-3 text-sm font-medium text-[#101827] hover:bg-[#e8e6de] transition-colors"
            >
              Sign in to Workspace
            </Link>
          </div>
        </div>

        {/* Hero Dashboard Preview */}
        <div className="mt-14 overflow-hidden rounded-2xl border border-[#cfc9be] bg-white shadow-[0_24px_60px_-24px_rgba(16,24,39,0.18)]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e4e2da] bg-[#101827] px-5 py-3 text-xs text-[#929CAB]">
            <div className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-[#D65A5A]" />
              <span className="h-2.5 w-2.5 rounded-full bg-[#E6A84A]" />
              <span className="h-2.5 w-2.5 rounded-full bg-[#40A982]" />
              <span className="ml-2 font-mono-tabular text-[#F7F7F2]">
                watch.audit.gov / risk-ledger
              </span>
            </div>
            <span className="rounded-full border border-white/15 bg-white/5 px-2.5 py-0.5 text-[11px] text-[#929CAB]">
              Synthetic demonstration preview
            </span>
          </div>
          <div className="grid gap-6 p-6 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-4">
              <div className="rounded-xl border border-[#e4e2da] bg-[#F7F7F2] p-4">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                  Active Monitored Value
                </p>
                <p className="mt-1 font-mono-tabular text-2xl font-semibold text-[#101827]">
                  ₹ 1,466.5 Cr
                </p>
                <p className="mt-1 text-xs text-[#475569]">
                  3 corridors · 104 geotagged site records
                </p>
              </div>
              <div className="rounded-xl border border-[#e4e2da] bg-[#F7F7F2] p-4">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                  Cross-Module Signals
                </p>
                <div className="mt-2.5 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="text-[#475569]">Bid-cluster overlap</span>
                    <span className="font-mono-tabular font-semibold text-[#D65A5A]">
                      2 flagged
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-[#475569]">Disbursement lead</span>
                    <span className="font-mono-tabular font-semibold text-[#E6A84A]">
                      +33% max
                    </span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-[#475569]">Sentinel-2 verified</span>
                    <span className="font-mono-tabular font-semibold text-[#40A982]">
                      97.1% geofenced
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="lg:col-span-8">
              <div className="overflow-x-auto rounded-xl border border-[#e4e2da]">
                <table className="pw-table">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Procurement</th>
                      <th>Financial</th>
                      <th>Satellite / Site</th>
                      <th>Composite Risk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {DEMO_PROJECTS.map((proj) => (
                      <tr key={proj.id}>
                        <td>
                          <p className="font-medium text-[#101827]">{proj.name}</p>
                          <p className="text-xs text-[#64748b]">{proj.corridor}</p>
                        </td>
                        <td className="font-mono-tabular text-xs text-[#475569]">
                          {proj.procurement.bidders} bidders
                        </td>
                        <td className="font-mono-tabular text-xs text-[#475569]">
                          {proj.financial.variance}
                        </td>
                        <td className="font-mono-tabular text-xs text-[#475569]">
                          {proj.construction.gpsMatch}
                        </td>
                        <td>
                          <span
                            className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-mono-tabular text-xs font-semibold ${
                              proj.riskLabel === "High"
                                ? "border-[#D65A5A]/35 bg-[#D65A5A]/12 text-[#9b2c2c]"
                                : proj.riskLabel === "Medium"
                                  ? "border-[#E6A84A]/40 bg-[#E6A84A]/15 text-[#92580a]"
                                  : "border-[#40A982]/35 bg-[#40A982]/12 text-[#1f6f52]"
                            }`}
                          >
                            {proj.riskScore.toFixed(1)} · {proj.riskLabel}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Interactive Intelligence Console (Dark Contrast Band) */}
      <section id="platform" className="bg-[#101827] py-20 text-[#F7F7F2]">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#40A982]">
                Interactive Intelligence Console
              </p>
              <h2 className="mt-2 font-editorial-serif text-3xl sm:text-4xl tracking-tight">
                Inspect how Project Watch connects every signal.
              </h2>
            </div>
            <span className="inline-flex items-center gap-2 self-start rounded-full border border-white/15 bg-[#172235] px-3.5 py-1.5 text-xs text-[#929CAB]">
              <Sparkles className="h-3.5 w-3.5 text-[#40A982]" />
              Synthetic demonstration data
            </span>
          </div>

          <div className="mt-10 grid gap-6 lg:grid-cols-12">
            {/* Project Selector */}
            <div className="space-y-3 lg:col-span-4">
              {DEMO_PROJECTS.map((project) => {
                const active = project.id === selectedProject.id;
                return (
                  <button
                    key={project.id}
                    type="button"
                    onClick={() => setSelectedProjectId(project.id)}
                    className={`w-full rounded-xl border p-4 text-left transition-all cursor-pointer ${
                      active
                        ? "border-[#40A982] bg-[#172235] shadow-lg"
                        : "border-white/10 bg-[#172235]/40 hover:border-white/25"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono-tabular text-xs text-[#929CAB]">
                        {project.id}
                      </span>
                      <span className="font-mono-tabular text-xs font-semibold text-[#40A982]">
                        {project.budget}
                      </span>
                    </div>
                    <p className="mt-1.5 text-sm font-semibold text-white">
                      {project.name}
                    </p>
                    <p className="mt-1 text-xs text-[#929CAB]">{project.corridor}</p>
                  </button>
                );
              })}
            </div>

            {/* Console Detail Card */}
            <div className="rounded-2xl border border-white/10 bg-[#172235] p-6 lg:col-span-8">
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/10 pb-5">
                <div>
                  <h3 className="text-lg font-semibold text-white">
                    {selectedProject.name}
                  </h3>
                  <p className="text-xs text-[#929CAB]">
                    {selectedProject.corridor} · Budget {selectedProject.budget}
                  </p>
                </div>
                <span
                  className={`rounded-full border px-3 py-1 font-mono-tabular text-xs font-semibold ${riskBadgeStyle}`}
                >
                  Risk Score {selectedProject.riskScore.toFixed(1)} (
                  {selectedProject.riskLabel})
                </span>
              </div>

              {/* Console Tabs */}
              <div className="mt-5 flex flex-wrap gap-2">
                {[
                  { id: "procurement", label: "Procurement & Bids" },
                  { id: "financial", label: "Financial & Payments" },
                  { id: "construction", label: "Satellite & Field" },
                ].map((tab) => (
                  <button
                    key={tab.id}
                    type="button"
                    onClick={() =>
                      setConsoleTab(
                        tab.id as "procurement" | "financial" | "construction"
                      )
                    }
                    className={`rounded-full px-4 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                      consoleTab === tab.id
                        ? "bg-[#40A982] text-[#101827] font-semibold"
                        : "border border-white/15 bg-white/5 text-[#929CAB] hover:text-white"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {/* Tab Body */}
              <div className="mt-6 rounded-xl border border-white/10 bg-[#101827]/70 p-5">
                {consoleTab === "procurement" && (
                  <div className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Bidders
                        </p>
                        <p className="mt-1 font-mono-tabular text-lg font-semibold text-white">
                          {selectedProject.procurement.bidders} firms
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Bid Spread
                        </p>
                        <p className="mt-1 font-mono-tabular text-lg font-semibold text-white">
                          {selectedProject.procurement.bidSpread}
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Entity Overlap
                        </p>
                        <p className="mt-1 text-sm font-medium text-[#F7F7F2]">
                          {selectedProject.procurement.sharedIpOrDirector}
                        </p>
                      </div>
                    </div>
                    <div className="rounded-lg border border-white/10 bg-white/5 px-4 py-3 text-xs text-[#F7F7F2]">
                      <span className="font-semibold text-[#40A982]">Signal: </span>
                      {selectedProject.procurement.signal}
                    </div>
                  </div>
                )}

                {consoleTab === "financial" && (
                  <div className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Disbursed
                        </p>
                        <p className="mt-1 font-mono-tabular text-lg font-semibold text-white">
                          {selectedProject.financial.disbursed}
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Verified Progress
                        </p>
                        <p className="mt-1 font-mono-tabular text-lg font-semibold text-white">
                          {selectedProject.financial.physicalProgress}
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Velocity Variance
                        </p>
                        <p className="mt-1 font-mono-tabular text-lg font-semibold text-[#E6A84A]">
                          {selectedProject.financial.variance}
                        </p>
                      </div>
                    </div>
                    <div className="rounded-lg border border-white/10 bg-white/5 px-4 py-3 text-xs text-[#F7F7F2]">
                      <span className="font-semibold text-[#40A982]">Signal: </span>
                      {selectedProject.financial.signal}
                    </div>
                  </div>
                )}

                {consoleTab === "construction" && (
                  <div className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Sentinel-2 NDVI Delta
                        </p>
                        <p className="mt-1 font-mono-tabular text-lg font-semibold text-white">
                          {selectedProject.construction.ndviDelta}
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Field Captures
                        </p>
                        <p className="mt-1 font-mono-tabular text-lg font-semibold text-white">
                          {selectedProject.construction.fieldPhotos} photos
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] uppercase tracking-wider text-[#929CAB]">
                          Geofence Verification
                        </p>
                        <p className="mt-1 text-sm font-medium text-[#40A982]">
                          {selectedProject.construction.gpsMatch}
                        </p>
                      </div>
                    </div>
                    <div className="rounded-lg border border-white/10 bg-white/5 px-4 py-3 text-xs text-[#F7F7F2]">
                      <span className="font-semibold text-[#40A982]">Signal: </span>
                      {selectedProject.construction.signal}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Problem Section */}
      <section className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            Why Infrastructure Audits Fall Behind
          </p>
          <h2 className="mt-2 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
            Infrastructure delivery needs more than progress reports.
          </h2>
        </div>

        <div className="mt-10 grid gap-6 md:grid-cols-3">
          {[
            {
              num: "01",
              title: "Fragmented records",
              desc: "Tenders, company registries, payment vouchers, and site diaries sit in separate portals that never cross-reference one another.",
            },
            {
              num: "02",
              title: "Late discovery",
              desc: "Traditional post-completion audits detect over-billing or shell-company collusion months or years after disbursement.",
            },
            {
              num: "03",
              title: "Unverified claims",
              desc: "Self-reported progress percentages lack timestamped GPS photos and independent multi-temporal satellite corroboration.",
            },
          ].map((item) => (
            <div key={item.num} className="pw-card p-6">
              <span className="font-mono-tabular text-xs font-semibold text-[#40A982]">
                {item.num}
              </span>
              <h3 className="mt-3 text-lg font-semibold text-[#101827]">
                {item.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[#475569]">
                {item.desc}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* How It Works (5-Step Interactive Flow) */}
      <section
        id="how-it-works"
        className="border-y border-[#e4e2da] bg-white py-20"
      >
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#40A982]">
              How It Works
            </p>
            <h2 className="mt-2 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
              Five continuous stages from tender notice to verified completion.
            </h2>
          </div>

          <div className="mt-10 grid gap-8 lg:grid-cols-12">
            <div className="space-y-2 lg:col-span-5">
              {HOW_IT_WORKS_STEPS.map((step, idx) => {
                const isActive = idx === activeStep;
                return (
                  <button
                    key={step.code}
                    type="button"
                    onClick={() => setActiveStep(idx)}
                    className={`flex w-full items-center justify-between rounded-xl border px-4 py-3.5 text-left transition-all cursor-pointer ${
                      isActive
                        ? "border-[#101827] bg-[#101827] text-white"
                        : "border-[#e4e2da] bg-[#F7F7F2] text-[#101827] hover:border-[#cfc9be]"
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <span
                        className={`font-mono-tabular text-xs font-semibold ${
                          isActive ? "text-[#40A982]" : "text-[#64748b]"
                        }`}
                      >
                        {step.code}
                      </span>
                      <span className="text-sm font-semibold">{step.title}</span>
                    </div>
                    <ArrowRight
                      className={`h-4 w-4 ${
                        isActive ? "text-[#40A982]" : "text-[#929CAB]"
                      }`}
                    />
                  </button>
                );
              })}
            </div>

            <div className="flex flex-col justify-between rounded-2xl border border-[#e4e2da] bg-[#F7F7F2] p-8 lg:col-span-7">
              <div>
                <span className="inline-flex items-center rounded-full border border-[#40A982]/40 bg-[#40A982]/12 px-3 py-1 font-mono-tabular text-xs font-semibold text-[#1f6f52]">
                  {HOW_IT_WORKS_STEPS[activeStep].code} —{" "}
                  {HOW_IT_WORKS_STEPS[activeStep].title}
                </span>
                <h3 className="mt-5 font-editorial-serif text-3xl text-[#101827]">
                  {HOW_IT_WORKS_STEPS[activeStep].headline}
                </h3>
                <p className="mt-4 text-base leading-relaxed text-[#475569]">
                  {HOW_IT_WORKS_STEPS[activeStep].detail}
                </p>
              </div>
              <div className="mt-8 flex items-center justify-between border-t border-[#e4e2da] pt-4 text-xs text-[#64748b]">
                <span>Module: {HOW_IT_WORKS_STEPS[activeStep].metric}</span>
                <Link
                  to="/methodology"
                  className="font-medium text-[#101827] underline underline-offset-4 hover:text-[#2d8a68]"
                >
                  Read scoring methodology
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Three Intelligence Pillars */}
      <section id="intelligence" className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            Three Intelligence Pillars
          </p>
          <h2 className="mt-2 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
            Built for procurement officers, auditors, and site engineers.
          </h2>
        </div>

        <div className="mt-10 grid gap-6 lg:grid-cols-3">
          <div className="pw-card pw-card-interactive p-6">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#101827] text-[#40A982]">
              <Network className="h-5 w-5" />
            </div>
            <p className="mt-5 font-mono-tabular text-xs font-semibold text-[#64748b]">
              01 PROCUREMENT
            </p>
            <h3 className="mt-1 text-xl font-semibold text-[#101827]">
              Bidder &amp; Tender Integrity
            </h3>
            <p className="mt-2.5 text-sm leading-relaxed text-[#475569]">
              Detect single-bidder awards, tight bid clustering, shared directors,
              and recurring consortium links before contracts are signed.
            </p>
          </div>

          <div className="pw-card pw-card-interactive p-6">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#101827] text-[#40A982]">
              <Wallet className="h-5 w-5" />
            </div>
            <p className="mt-5 font-mono-tabular text-xs font-semibold text-[#64748b]">
              02 FINANCIAL
            </p>
            <h3 className="mt-1 text-xl font-semibold text-[#101827]">
              Disbursement Velocity
            </h3>
            <p className="mt-2.5 text-sm leading-relaxed text-[#475569]">
              Compare invoice releases against verified physical milestones to flag
              front-loaded advances and unexplained cost escalations.
            </p>
          </div>

          <div className="pw-card pw-card-interactive p-6">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#101827] text-[#40A982]">
              <Satellite className="h-5 w-5" />
            </div>
            <p className="mt-5 font-mono-tabular text-xs font-semibold text-[#64748b]">
              03 CONSTRUCTION
            </p>
            <h3 className="mt-1 text-xl font-semibold text-[#101827]">
              Field GPS &amp; Satellite Proof
            </h3>
            <p className="mt-2.5 text-sm leading-relaxed text-[#475569]">
              Anchor offline-capable site engineer captures with EXIF/GPS geofencing
              and corroborate ground clearing via Sentinel-2 NDVI/NDBI imagery.
            </p>
          </div>
        </div>
      </section>

      {/* Evidence & Security Section */}
      <section id="security" className="bg-[#101827] py-20 text-[#F7F7F2]">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
            <div className="lg:col-span-6">
              <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#40A982]">
                Security &amp; Audit Integrity
              </p>
              <h2 className="mt-2 font-editorial-serif text-3xl sm:text-5xl tracking-tight">
                Evidence before conclusions.
              </h2>
              <p className="mt-4 text-base leading-relaxed text-[#929CAB]">
                Every risk score links back to primary documents, hashed field
                captures, and timestamped audit events. Public citizens see open
                project progress; sensitive investigative dossiers stay strictly
                scoped to authorized roles.
              </p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:col-span-6">
              {[
                {
                  icon: Lock,
                  title: "6-Role Access Control",
                  desc: "Strict RBAC separation across Public, Contractor, Department, Auditor, Site Engineer, and Admin portals.",
                },
                {
                  icon: ShieldCheck,
                  title: "MFA & Hardened Auth",
                  desc: "OTP verification, rate-limited endpoints, and signed JWT sessions protect agency operations.",
                },
                {
                  icon: FileSearch,
                  title: "Immutable Audit Logs",
                  desc: "Every login, tender update, evidence upload, and risk override is recorded in an append-only log.",
                },
                {
                  icon: Eye,
                  title: "SHA-256 Evidence Chain",
                  desc: "Field photos and uploaded documents carry cryptographic hashes and geofence metadata.",
                },
              ].map((card) => {
                const Icon = card.icon;
                return (
                  <div
                    key={card.title}
                    className="rounded-xl border border-white/10 bg-[#172235] p-5"
                  >
                    <Icon className="h-5 w-5 text-[#40A982]" />
                    <h3 className="mt-3 text-sm font-semibold text-white">
                      {card.title}
                    </h3>
                    <p className="mt-1.5 text-xs leading-relaxed text-[#929CAB]">
                      {card.desc}
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      {/* Honest 4-Stage Roadmap */}
      <section id="roadmap" className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            Platform Roadmap
          </p>
          <h2 className="mt-2 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
            Transparent engineering status—from core ledger to hosted scale.
          </h2>
        </div>

        <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {ROADMAP_STAGES.map((item) => (
            <div key={item.stage} className="pw-card p-5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono-tabular text-xs font-semibold text-[#64748b]">
                  {item.stage}
                </span>
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                    item.tone === "emerald"
                      ? "border-[#40A982]/35 bg-[#40A982]/12 text-[#1f6f52]"
                      : item.tone === "amber"
                        ? "border-[#E6A84A]/40 bg-[#E6A84A]/15 text-[#92580a]"
                        : "border-[#e4e2da] bg-[#f1f0ea] text-[#475569]"
                  }`}
                >
                  {item.status}
                </span>
              </div>
              <h3 className="mt-3 text-base font-semibold text-[#101827]">
                {item.title}
              </h3>
              <p className="mt-2 text-xs leading-relaxed text-[#475569]">
                {item.description}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Final CTA */}
      <section className="mx-auto max-w-6xl px-4 pb-20 sm:px-6">
        <div className="rounded-2xl border border-[#cfc9be] bg-white px-6 py-14 text-center sm:px-12">
          <Building2 className="mx-auto h-7 w-7 text-[#40A982]" />
          <h2 className="mt-4 font-editorial-serif text-3xl sm:text-5xl tracking-tight text-[#101827]">
            Build infrastructure transparency through evidence.
          </h2>
          <p className="mx-auto mt-4 max-w-xl text-sm leading-relaxed text-[#475569] sm:text-base">
            Inspect public projects without an account, or sign in to your
            organization’s role-scoped portal.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link to="/public" className="btn-primary px-6 py-3">
              Open Public Portal
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link to="/login" className="btn-secondary px-6 py-3">
              Sign in to Workspace
            </Link>
          </div>
        </div>
      </section>

      {/* Minimal Footer */}
      <footer className="border-t border-[#e4e2da] bg-[#F7F7F2] py-10">
        <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-6 px-4 text-xs text-[#64748b] sm:flex-row sm:items-center sm:px-6">
          <div className="flex items-center gap-2.5">
            <CheckCircle2 className="h-4 w-4 text-[#40A982]" />
            <span>
              <strong className="text-[#101827]">Project Watch</strong> — Monitor.
              Investigate. Verify.
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-5">
            <a href="#platform" className="hover:text-[#101827]">
              Platform
            </a>
            <a href="#intelligence" className="hover:text-[#101827]">
              Intelligence
            </a>
            <a href="#security" className="hover:text-[#101827]">
              Security
            </a>
            <Link to="/methodology" className="hover:text-[#101827]">
              Documentation
            </Link>
            <Link to="/login?register=1" className="hover:text-[#101827]">
              Contact
            </Link>
            <Link to="/public" className="hover:text-[#101827]">
              Privacy
            </Link>
            <Link to="/login" className="hover:text-[#101827]">
              Terms
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
