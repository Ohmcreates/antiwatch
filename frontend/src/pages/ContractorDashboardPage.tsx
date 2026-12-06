import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

interface ContractorDashboardData {
  company_profile: {
    org_id: string;
    name: string;
    registration_no?: string;
    gstin?: string;
    pan_masked?: string;
    address?: string;
    contractor_class?: string;
    annual_turnover?: number;
    verification_status: string;
  };
  available_tenders: Array<{
    tender_id: string;
    tender_number: string;
    title: string;
    issuing_dept: string;
    estimated_value: number;
    submission_deadline?: string;
    status: string;
  }>;
  applications: Array<{
    submission_id: string;
    tender_id: string;
    bid_id?: string;
    status: string;
    submission_hash: string;
  }>;
  bids: Array<{
    bid_id: string;
    tender_id: string;
    bid_amount: number;
    submission_status: string;
    is_winner: boolean;
  }>;
  contracts: Array<{
    contract_id: string;
    tender_id?: string;
    road_name: string;
    awarded_cost?: number;
    status: string;
  }>;
  payments: Array<{
    payment_id: string;
    contract_id: string;
    amount: number;
    paid_at?: string;
    bill_ref?: string;
  }>;
}

const DEMO_CONTRACTOR_DATA: ContractorDashboardData = {
  company_profile: {
    org_id: "DEMO-CONTRACTOR",
    name: "Demo Infra Builders Pvt Ltd (Synthetic Preview)",
    registration_no: "PWD-UP-2024-DEMO",
    gstin: "09AAACD1234F1Z5",
    contractor_class: "Class-A",
    verification_status: "demo_preview",
  },
  available_tenders: [
    {
      tender_id: "TND-DEMO-01",
      tender_number: "PMGSY-UP-2026-DEMO-01",
      title: "NH-48 Feeder Corridor Strengthening (Synthetic Sample)",
      issuing_dept: "PWD Western Division",
      estimated_value: 42500000,
      submission_deadline: "2026-12-30",
      status: "published",
    },
  ],
  applications: [
    {
      submission_id: "SUB-DEMO-101",
      tender_id: "TND-DEMO-01",
      bid_id: "BID-DEMO-101",
      status: "submitted",
      submission_hash: "sha256:9f86d081884c7d659a2feaa0c55ad015",
    },
  ],
  bids: [
    {
      bid_id: "BID-DEMO-101",
      tender_id: "TND-DEMO-01",
      bid_amount: 41200000,
      submission_status: "sealed_encrypted",
      is_winner: false,
    },
  ],
  contracts: [
    {
      contract_id: "PMGSY-DEMO-031",
      tender_id: "TND-DEMO-00",
      road_name: "Lucknow–Barabanki Link Road (Synthetic Sample)",
      awarded_cost: 31800000,
      status: "in_progress",
    },
  ],
  payments: [
    {
      payment_id: "PAY-DEMO-01",
      contract_id: "PMGSY-DEMO-031",
      amount: 9500000,
      paid_at: "2026-11-18",
      bill_ref: "RA-BILL-01-DEMO",
    },
  ],
};

export function ContractorDashboardPage() {
  const [data, setData] = useState<ContractorDashboardData | null>(null);
  const [error, setError] = useState("");
  const [selectedTender, setSelectedTender] = useState("");
  const [bidAmount, setBidAmount] = useState("");
  const [bidText, setBidText] = useState("");
  const [msg, setMsg] = useState("");

  const token = localStorage.getItem("pw_token") ?? "";

  const loadDashboard = async () => {
    if (!token) {
      setError("Please sign in through the Company / Contractor portal.");
      return;
    }
    try {
      const res = await fetch(`${API_BASE}/egov/contractor/dashboard`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setError(err.detail ?? "Unable to load contractor dashboard");
        return;
      }
      setData(await res.json());
      setError("");
    } catch {
      if (localStorage.getItem("pw_demo_preview") === "true") {
        setData(DEMO_CONTRACTOR_DATA);
        setError("");
        return;
      }
      setError("API offline");
    }
  };

  useEffect(() => {
    loadDashboard();
  }, []);

  const handleApply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedTender) return;
    setMsg("Submitting bid...");
    const res = await fetch(`${API_BASE}/egov/tenders/${encodeURIComponent(selectedTender)}/apply`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        financial_bid_amount: Number(bidAmount),
        declarations_accepted: true,
        bid_text: bidText,
      }),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      setMsg(body.detail ?? "Application failed");
      return;
    }
    setMsg(`Submitted ${body.submission_id} (Bid ${body.bid_id})`);
    setBidAmount("");
    setBidText("");
    loadDashboard();
  };

  if (error) {
    return (
      <div className="pw-card p-6 space-y-3 border-l-4 border-l-[#D65A5A]">
        <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#D65A5A]">
          Workspace Connection Notice
        </p>
        <h1 className="font-editorial-serif text-2xl text-[#101827]">Contractor Portal</h1>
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
    return <p className="text-sm text-[#57534e]">Loading contractor workspace...</p>;
  }

  return (
    <div className="space-y-6">
      <div className="pw-card p-6 flex flex-wrap items-center justify-between gap-4 border-l-4 border-l-[#40A982]">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            Company Profile · {data.company_profile.org_id}
          </p>
          <h1 className="mt-1 font-editorial-serif text-3xl tracking-tight text-[#101827]">
            {data.company_profile.name}
          </h1>
          <p className="text-xs text-[#475569] mt-1">
            Reg: {data.company_profile.registration_no ?? "—"} · GSTIN: {data.company_profile.gstin ?? "—"} · Class: {data.company_profile.contractor_class ?? "—"}
          </p>
        </div>
        <span className="rounded-full border border-[#e5e2dc] px-3 py-1 text-xs font-semibold">
          Verification: {data.company_profile.verification_status}
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="dossier-card p-5 space-y-3">
          <h2 className="text-sm font-bold uppercase tracking-wider text-[#57534e]">Available Open Tenders</h2>
          {data.available_tenders.length === 0 ? (
            <p className="text-xs text-[#57534e]">No open tenders at this time.</p>
          ) : (
            <ul className="space-y-2">
              {data.available_tenders.map((t) => (
                <li key={t.tender_id} className="rounded-lg border border-[#e5e2dc] p-3 flex items-center justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold">{t.tender_number} — {t.title}</p>
                    <p className="text-xs text-[#57534e]">{t.issuing_dept} · Est. ₹{t.estimated_value.toLocaleString()}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedTender(t.tender_id)}
                    className="rounded-md bg-[#141413] px-3 py-1.5 text-xs font-medium text-white"
                  >
                    Apply
                  </button>
                </li>
              ))}
            </ul>
          )}

          {selectedTender && (
            <form onSubmit={handleApply} className="border-t border-[#e5e2dc] pt-4 space-y-3">
              <p className="text-xs font-semibold">Submit Bid for {selectedTender}</p>
              <input
                type="number"
                required
                placeholder="Financial Bid Amount (INR)"
                value={bidAmount}
                onChange={(e) => setBidAmount(e.target.value)}
                className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
              />
              <textarea
                placeholder="Technical methodology summary"
                value={bidText}
                onChange={(e) => setBidText(e.target.value)}
                className="w-full rounded-lg border border-[#e5e2dc] px-3 py-2 text-sm"
                rows={3}
              />
              <button type="submit" className="rounded-lg bg-[#141413] px-4 py-2 text-xs font-semibold text-white">
                Submit Encrypted Bid
              </button>
            </form>
          )}
          {msg && <p className="text-xs text-[#57534e]">{msg}</p>}
        </div>

        <div className="dossier-card p-5 space-y-3">
          <h2 className="text-sm font-bold uppercase tracking-wider text-[#57534e]">My Applications & Bids</h2>
          {data.applications.length === 0 ? (
            <p className="text-xs text-[#57534e]">No submitted applications yet.</p>
          ) : (
            <ul className="space-y-2">
              {data.applications.map((a) => (
                <li key={a.submission_id} className="rounded-lg border border-[#e5e2dc] p-3 text-xs space-y-1">
                  <div className="flex justify-between font-semibold">
                    <span>{a.tender_id} · {a.submission_id}</span>
                    <span>{a.status}</span>
                  </div>
                  <p className="text-[#57534e] font-mono-tabular">Bid: {a.bid_id} · Hash: {a.submission_hash.slice(0, 16)}…</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-bold uppercase tracking-wider text-[#57534e]">My Awarded Contracts</h2>
          {data.contracts.length === 0 ? (
            <p className="text-xs text-[#57534e]">No awarded contracts.</p>
          ) : (
            data.contracts.map((c) => (
              <div key={c.contract_id} className="rounded-lg border border-[#e5e2dc] p-3 text-xs flex justify-between">
                <span>{c.contract_id} — {c.road_name}</span>
                <span>₹{(c.awarded_cost ?? 0).toLocaleString()}</span>
              </div>
            ))
          )}
        </div>
        <div className="dossier-card p-5 space-y-2">
          <h2 className="text-sm font-bold uppercase tracking-wider text-[#57534e]">My Payment Records</h2>
          {data.payments.length === 0 ? (
            <p className="text-xs text-[#57534e]">No payment disbursements recorded.</p>
          ) : (
            data.payments.map((p) => (
              <div key={p.payment_id} className="rounded-lg border border-[#e5e2dc] p-3 text-xs flex justify-between">
                <span>{p.payment_id} ({p.contract_id})</span>
                <span>₹{p.amount.toLocaleString()}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
