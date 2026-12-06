import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

interface DepartmentDashboardData {
  total_published_tenders: number;
  total_applications: number;
  total_submitted_bids: number;
  total_eligible_bidders: number;
  pending_technical_evaluations: number;
  pending_financial_evaluations: number;
  awarded_contracts: number;
  tenders: Array<{
    tender_id: string;
    tender_number: string;
    title: string;
    status: string;
    applications_count: number;
    submitted_bids_count: number;
    eligible_bidders_count: number;
    pending_technical_evaluations: number;
    pending_financial_evaluations: number;
  }>;
}

const DEMO_DEPT_DATA: DepartmentDashboardData = {
  total_published_tenders: 4,
  total_applications: 19,
  total_submitted_bids: 17,
  total_eligible_bidders: 14,
  pending_technical_evaluations: 2,
  pending_financial_evaluations: 1,
  awarded_contracts: 1,
  tenders: [
    {
      tender_id: "TND-DEMO-01",
      tender_number: "PMGSY-UP-2026-DEMO-01",
      title: "NH-48 Feeder Corridor Strengthening (Synthetic Sample)",
      status: "published",
      applications_count: 6,
      submitted_bids_count: 5,
      eligible_bidders_count: 4,
      pending_technical_evaluations: 1,
      pending_financial_evaluations: 1,
    },
    {
      tender_id: "TND-DEMO-02",
      tender_number: "PMGSY-UP-2026-DEMO-02",
      title: "District Water & Culvert Upgrade (Synthetic Sample)",
      status: "awarded",
      applications_count: 8,
      submitted_bids_count: 8,
      eligible_bidders_count: 7,
      pending_technical_evaluations: 0,
      pending_financial_evaluations: 0,
    },
  ],
};

export function TenderManagementPage() {
  const [data, setData] = useState<DepartmentDashboardData | null>(null);
  const [analysis, setAnalysis] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState("");
  const token = localStorage.getItem("pw_token") ?? "";

  useEffect(() => {
    if (!token) {
      setError("Sign in as a Government Officer, Auditor, or Admin to view Tender Management.");
      return;
    }
    fetch(`${API_BASE}/egov/department/dashboard`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(async (res) => {
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err.detail ?? "Unable to load tender management dashboard");
        }
        return res.json();
      })
      .then((d) => setData(d))
      .catch((e: Error) => {
        if (localStorage.getItem("pw_demo_preview") === "true") {
          setData(DEMO_DEPT_DATA);
          setError("");
          return;
        }
        setError(e.message);
      });
  }, [token]);

  const runAnalysis = async (tenderId: string) => {
    const res = await fetch(`${API_BASE}/egov/tenders/${encodeURIComponent(tenderId)}/analyze`, {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
    });
    if (res.ok) {
      setAnalysis(await res.json());
    }
  };

  if (error) {
    return (
      <div className="pw-card p-6 space-y-3 border-l-4 border-l-[#D65A5A]">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#D65A5A]">
          Workspace Connection Notice
        </p>
        <h1 className="font-editorial-serif text-2xl text-[#101827]">Tender Management</h1>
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

  if (!data) {
    return <p className="text-sm text-[#57534e]">Loading tender management metrics...</p>;
  }

  const metrics = [
    { label: "Published Tenders", value: data.total_published_tenders },
    { label: "Applications", value: data.total_applications },
    { label: "Submitted Bids", value: data.total_submitted_bids },
    { label: "Eligible Bidders", value: data.total_eligible_bidders },
    { label: "Pending Tech Eval", value: data.pending_technical_evaluations },
    { label: "Pending Fin Eval", value: data.pending_financial_evaluations },
    { label: "Awarded Contracts", value: data.awarded_contracts },
  ];

  return (
    <div className="space-y-6">
      <div className="border-b border-[#e4e2da] pb-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
          Issuing Authority
        </p>
        <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
          Tender Management Dashboard
        </h1>
        <p className="mt-1.5 text-sm text-[#475569]">
          Live counts across tenders, applications, bids, and evaluations.
        </p>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-3">
        {metrics.map((m) => (
          <div key={m.label} className="dossier-card p-3">
            <p className="text-[11px] uppercase tracking-wider text-[#57534e]">{m.label}</p>
            <p className="text-xl font-bold font-mono-tabular mt-1">{m.value}</p>
          </div>
        ))}
      </div>

      <div className="dossier-card overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-[#e5e2dc] text-[#57534e] uppercase">
            <tr>
              <th className="p-3">Tender</th>
              <th className="p-3">Status</th>
              <th className="p-3">Apps</th>
              <th className="p-3">Bids</th>
              <th className="p-3">Eligible</th>
              <th className="p-3">Pending Tech</th>
              <th className="p-3">Pending Fin</th>
              <th className="p-3">AI Audit</th>
            </tr>
          </thead>
          <tbody>
            {data.tenders.map((t) => (
              <tr key={t.tender_id} className="border-b border-[#e5e2dc] last:border-0">
                <td className="p-3 font-medium">{t.tender_number} — {t.title}</td>
                <td className="p-3">{t.status}</td>
                <td className="p-3 font-mono-tabular">{t.applications_count}</td>
                <td className="p-3 font-mono-tabular">{t.submitted_bids_count}</td>
                <td className="p-3 font-mono-tabular">{t.eligible_bidders_count}</td>
                <td className="p-3 font-mono-tabular">{t.pending_technical_evaluations}</td>
                <td className="p-3 font-mono-tabular">{t.pending_financial_evaluations}</td>
                <td className="p-3">
                  <button
                    type="button"
                    onClick={() => runAnalysis(t.tender_id)}
                    className="rounded-md bg-[#141413] px-2.5 py-1 text-[11px] font-semibold text-white"
                  >
                    Analyze Bids
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {analysis && (
        <div className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-bold">Cross-Bid AI Analysis: {String(analysis.tender_id)}</h2>
          <pre className="text-xs bg-stone-50 p-3 rounded-lg overflow-x-auto">{JSON.stringify(analysis, null, 2)}</pre>
        </div>
      )}
    </div>
  );
}
