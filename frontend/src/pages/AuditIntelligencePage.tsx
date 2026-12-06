import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

const TABS = [
  { id: "dashboard", label: "Risk Dashboard" },
  { id: "network", label: "Bidder Network" },
  { id: "payments", label: "Payment Analysis" },
  { id: "construction", label: "Construction Analysis" },
  { id: "investigations", label: "Investigations" },
  { id: "reports", label: "Audit Reports" },
  { id: "evidence", label: "Evidence Explorer" },
] as const;

export function AuditIntelligencePage() {
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("dashboard");
  const [dashboard, setDashboard] = useState<Record<string, unknown> | null>(null);
  const [payments, setPayments] = useState<Array<Record<string, unknown>>>([]);
  const [construction, setConstruction] = useState<Array<Record<string, unknown>>>([]);
  const [investigations, setInvestigations] = useState<Array<Record<string, unknown>>>([]);
  const [evidence, setEvidence] = useState<Record<string, Array<Record<string, unknown>>> | null>(null);
  const [error, setError] = useState("");
  const token = localStorage.getItem("pw_token") ?? "";

  useEffect(() => {
    if (!token) {
      setError("Sign in as an Auditor, Government Officer, or Admin to access Audit Intelligence.");
      return;
    }
    const headers = { Authorization: `Bearer ${token}` };
    Promise.all([
      fetch(`${API_BASE}/egov/audit-intelligence/dashboard`, { headers }).then((r) => (r.ok ? r.json() : null)),
      fetch(`${API_BASE}/egov/audit-intelligence/payments`, { headers }).then((r) => (r.ok ? r.json() : [])),
      fetch(`${API_BASE}/egov/audit-intelligence/construction`, { headers }).then((r) => (r.ok ? r.json() : [])),
      fetch(`${API_BASE}/egov/investigations`, { headers }).then((r) => (r.ok ? r.json() : [])),
      fetch(`${API_BASE}/egov/audit-intelligence/evidence`, { headers }).then((r) => (r.ok ? r.json() : null)),
    ])
      .then(([d, p, c, inv, ev]) => {
        if (!d) {
          setError("Insufficient permissions for Audit Intelligence.");
          return;
        }
        setDashboard(d);
        setPayments(p);
        setConstruction(c);
        setInvestigations(inv);
        setEvidence(ev);
      })
      .catch(() => {
        if (localStorage.getItem("pw_demo_preview") === "true") {
          setDashboard({
            mode: "synthetic_demo_preview",
            monitored_projects: 3,
            flagged_contracts: 1,
            open_investigations: 1,
            note: "Synthetic Demo Preview Mode — Backend API unreachable.",
          });
          setPayments([
            {
              contract_id: "PMGSY-DEMO-031",
              disbursed_pct: 74,
              physical_progress_pct: 41,
              flag: "payment_ahead_of_progress (synthetic demo)",
            },
          ]);
          setConstruction([
            {
              contract_id: "PMGSY-DEMO-031",
              ndvi_delta: -0.04,
              gps_matched_photos: "11/14 (synthetic demo)",
            },
          ]);
          setInvestigations([
            {
              investigation_id: "INV-DEMO-01",
              contract_id: "PMGSY-DEMO-031",
              status: "open_demo",
              summary: "Synthetic demo lead: disbursement velocity exceeds verified site clearing.",
            },
          ]);
          setEvidence({
            field_photos: [{ id: "PHO-DEMO-01", sha256: "9f86d081...", geofence: "verified (demo)" }],
          });
          setError("");
          return;
        }
        setError("API offline");
      });
  }, [token]);

  if (error) {
    return (
      <div className="pw-card p-6 space-y-3 border-l-4 border-l-[#D65A5A]">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#D65A5A]">
          Workspace Connection Notice
        </p>
        <h1 className="font-editorial-serif text-2xl text-[#101827]">Audit Intelligence</h1>
        <p className="text-sm text-[#475569]">{error}</p>
        <div className="flex flex-wrap gap-2 pt-1">
          <Link to="/login" className="btn-primary">
            Go to Role Login
          </Link>
          <Link to="/public" className="btn-secondary">
            Open Public RTI Portal
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="border-b border-[#e4e2da] pb-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
          Cross-Module Oversight
        </p>
        <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
          Audit Intelligence
        </h1>
        <p className="mt-1.5 text-sm text-[#475569] max-w-2xl">
          Seven integrated modules grounded in persisted procurement, payment, construction, and satellite records.
        </p>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Audit Intelligence modules">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`rounded-full px-4 py-1.5 text-xs font-medium border transition-colors cursor-pointer ${
              tab === t.id
                ? "bg-[#101827] text-white border-[#101827]"
                : "bg-white text-[#475569] border-[#e4e2da] hover:border-[#cfc9be] hover:text-[#101827]"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "dashboard" && dashboard && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {Object.entries(dashboard)
            .filter(([, v]) => typeof v === "number")
            .map(([k, v]) => (
              <div key={k} className="dossier-card p-3">
                <p className="text-[11px] uppercase tracking-wider text-[#57534e]">{k.replace(/_/g, " ")}</p>
                <p className="text-xl font-bold font-mono-tabular mt-1">{String(v)}</p>
              </div>
            ))}
        </div>
      )}

      {tab === "network" && (
        <div className="dossier-card p-5 space-y-2">
          <p className="text-sm font-semibold">Bidder Relationship Graph</p>
          <p className="text-xs text-[#57534e]">Inspect shared directors, addresses, phones, and rotation rings.</p>
          <Link to="/network" className="inline-block rounded-lg bg-[#141413] px-3 py-1.5 text-xs font-semibold text-white">
            Open Interactive Bidder Network
          </Link>
        </div>
      )}

      {tab === "payments" && (
        <div className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-bold">Payment Anomalies ({payments.length})</h2>
          {payments.length === 0 ? (
            <p className="text-xs text-[#57534e]">No payment anomalies recorded.</p>
          ) : (
            payments.map((p, i) => (
              <div key={i} className="rounded-lg border border-[#e5e2dc] p-3 text-xs">
                <p className="font-semibold">{String(p.contract_id)} · {String(p.rule)} ({String(p.severity)})</p>
                <p className="text-[#57534e]">{String(p.explanation)}</p>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "construction" && (
        <div className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-bold">Construction Progress & Discrepancies ({construction.length})</h2>
          {construction.length === 0 ? (
            <p className="text-xs text-[#57534e]">No construction inspection records yet.</p>
          ) : (
            construction.map((c, i) => (
              <div key={i} className="rounded-lg border border-[#e5e2dc] p-3 text-xs">
                <p className="font-semibold">{String(c.contract_id)} — {String(c.road_name)} ({String(c.status)})</p>
                <p className="text-[#57534e]">Physical: {String(c.physical_progress_pct)}% · Financial: {String(c.financial_progress_pct)}%</p>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "investigations" && (
        <div className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-bold">Active Investigations ({investigations.length})</h2>
          {investigations.length === 0 ? (
            <p className="text-xs text-[#57534e]">No investigations opened yet.</p>
          ) : (
            investigations.map((inv) => (
              <div key={String(inv.investigation_id)} className="rounded-lg border border-[#e5e2dc] p-3 text-xs">
                <p className="font-semibold">{String(inv.investigation_id)} · {String(inv.contract_id)} · Status: {String(inv.status)}</p>
                <p className="text-[#57534e]">{String(inv.observations)}</p>
              </div>
            ))
          )}
        </div>
      )}

      {tab === "reports" && (
        <div className="dossier-card p-5 space-y-2">
          <p className="text-sm font-semibold">12-Section Audit PDF Reports</p>
          <p className="text-xs text-[#57534e]">Open any contract in the Risk Ledger to download its verified 12-section PDF dossier.</p>
          <Link to="/" className="inline-block rounded-lg bg-[#141413] px-3 py-1.5 text-xs font-semibold text-white">
            Select Contract in Risk Ledger
          </Link>
        </div>
      )}

      {tab === "evidence" && evidence && (
        <div className="dossier-card p-5 space-y-3 text-xs">
          <h2 className="text-sm font-bold">Unified Evidence Explorer</h2>
          <p>Documents: {evidence.documents?.length ?? 0} · Site Photographs: {evidence.site_photographs?.length ?? 0} · Satellite Scenes: {evidence.satellite_scenes?.length ?? 0}</p>
        </div>
      )}
    </div>
  );
}
