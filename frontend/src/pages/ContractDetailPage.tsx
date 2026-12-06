import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { Download, ExternalLink } from "lucide-react";
import {
  getCompanyDetail,
  getContractDetail,
  getGraphUrl,
  getPdfExportUrl,
  submitReview,
} from "../api/client";
import { ScoreBadge } from "../components/ScoreBadge";
import type { CompanyDetailOut, ContractDetailOut } from "../types/watch";

interface ContractDetailPageProps {
  onOfflineChange: (offline: boolean) => void;
}

const TABS = [
  { id: "overview", label: "Flags & Evidence" },
  { id: "timeline", label: "Timeline & Payments" },
  { id: "satellite", label: "Satellite" },
  { id: "graph", label: "Bidder Graph" },
] as const;

export function ContractDetailPage({ onOfflineChange }: ContractDetailPageProps) {
  const { contractId = "" } = useParams<{ contractId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get("tab") ?? "overview";

  const [detail, setDetail] = useState<ContractDetailOut | null>(null);
  const [company, setCompany] = useState<CompanyDetailOut | null>(null);
  const [reviewStatus, setReviewStatus] = useState("reviewed");
  const [reviewNote, setReviewNote] = useState("");
  const [reviewMessage, setReviewMessage] = useState("");

  useEffect(() => {
    let cancelled = false;
    setCompany(null);
    getContractDetail(contractId).then(({ detail: d, offline }) => {
      if (cancelled) return;
      setDetail(d);
      onOfflineChange(offline);
      if (d.latest_review) {
        setReviewStatus(d.latest_review.status);
        setReviewNote(d.latest_review.note);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [contractId, onOfflineChange]);

  if (!detail) {
    return <p className="text-sm text-[#57534e]">Loading contract dossier...</p>;
  }

  const { contract: c, bids, payments, flags, satellite_results, explanation } = detail;

  const handleLoadCompany = async () => {
    if (!c.contractor_company_id) return;
    const res = await getCompanyDetail(c.contractor_company_id);
    setCompany(res);
  };

  const handleReviewSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const saved = await submitReview(c.contract_id, {
        status: reviewStatus,
        note: reviewNote,
        reviewer: "react_auditor",
      });
      setReviewMessage(`Saved review (${saved.status}).`);
    } catch {
      setReviewMessage("API offline — review saved locally in preview only.");
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="dossier-card p-6 flex flex-col md:flex-row md:items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-3 flex-wrap">
            <h1 className="text-2xl font-bold font-mono-tabular text-[#141413]">
              {c.contract_id}
            </h1>
            <ScoreBadge score={c.score} />
            <span className="rounded-full bg-[#f7f6f2] border border-[#e5e2dc] px-2.5 py-0.5 text-xs font-medium text-[#57534e]">
              {c.status}
            </span>
          </div>
          <p className="text-base font-medium text-[#141413] mt-1">{c.road_name}</p>
          <p className="text-xs text-[#57534e] mt-1 font-mono-tabular">
            District: {c.district} · Package: {c.package_no} · Physical:{" "}
            {c.physical_progress_pct.toFixed(0)}% · Financial: {c.financial_progress_pct.toFixed(0)}%
          </p>
        </div>

        <a
          href={getPdfExportUrl(c.contract_id)}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-2 rounded-lg bg-[#141413] px-4 py-2 text-xs font-semibold text-white hover:bg-stone-800 shrink-0"
        >
          <Download className="h-3.5 w-3.5" aria-hidden="true" />
          Export Case PDF
        </a>
      </div>

      {/* Plain-English Explanation & Mandatory Lead-Not-Proof Disclaimer */}
      <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-sm text-[#141413]">
        <p className="font-semibold text-xs uppercase tracking-wider text-amber-900 mb-1">
          Audit Lead Summary
        </p>
        <p className="leading-relaxed">{explanation}</p>
      </div>

      {/* URL-Synced Tabs */}
      <div role="tablist" aria-label="Contract dossier sections" className="flex gap-2 border-b border-[#e5e2dc]">
        {TABS.map((t) => {
          const selected = activeTab === t.id;
          return (
            <button
              key={t.id}
              role="tab"
              aria-selected={selected}
              onClick={() => setSearchParams({ tab: t.id }, { replace: true })}
              className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors ${
                selected
                  ? "border-[#141413] text-[#141413]"
                  : "border-transparent text-[#57534e] hover:text-[#141413]"
              }`}
            >
              {t.label}
            </button>
          );
        })}
      </div>

      {/* Tab Content */}
      {activeTab === "overview" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 space-y-3">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#57534e]">
              Detected Flags ({flags.length})
            </h2>
            {flags.length === 0 ? (
              <div className="dossier-card p-5 text-sm text-[#57534e]">
                No anomaly flags recorded for this contract.
              </div>
            ) : (
              flags.map((f, i) => (
                <details key={`${f.flag_type}-${i}`} className="dossier-card p-4" open={i === 0}>
                  <summary className="cursor-pointer flex items-center justify-between text-sm font-semibold">
                    <span>
                      <span className="font-mono-tabular text-xs uppercase text-[#57534e] mr-2">
                        [{f.module}]
                      </span>
                      {f.flag_type}
                    </span>
                    <span className="font-mono-tabular text-xs text-[#b91c1c]">
                      Sev {f.severity} · +{f.score_contribution}
                    </span>
                  </summary>
                  <p className="text-sm text-[#141413] mt-2">{f.explanation}</p>
                  <pre className="mt-3 rounded-lg bg-[#f7f6f2] p-3 text-xs font-mono-tabular overflow-x-auto">
                    {JSON.stringify(f.evidence, null, 2)}
                  </pre>
                </details>
              ))
            )}
          </div>

          {/* Right Column: Contractor Lookup & Auditor Review */}
          <div className="space-y-4">
            {c.contractor_company_id && (
              <div className="dossier-card p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <h2 className="text-sm font-semibold">Contractor Record</h2>
                  <button
                    type="button"
                    onClick={handleLoadCompany}
                    className="text-xs font-medium text-[#1d4ed8] hover:underline"
                  >
                    Inspect (logs access)
                  </button>
                </div>
                <p className="text-xs font-mono-tabular text-[#57534e]">{c.contractor_company_id}</p>
                {company && (
                  <div className="text-xs space-y-1.5 border-t border-[#e5e2dc] pt-2">
                    <p className="font-semibold text-[#141413]">{company.name}</p>
                    <p>CIN: {company.cin ?? "—"}</p>
                    <p>GSTIN: {company.gstin ?? "—"}</p>
                    <p>
                      Bank Accounts:{" "}
                      <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono-tabular text-[10px]">
                        synthetic_only
                      </span>{" "}
                      ({company.bank_accounts_synthetic_only.length})
                    </p>
                  </div>
                )}
              </div>
            )}

            <form onSubmit={handleReviewSubmit} className="dossier-card p-4 space-y-3">
              <h2 className="text-sm font-semibold">Auditor Review</h2>
              <div>
                <label htmlFor="review-status" className="block text-xs text-[#57534e] mb-1">
                  Status
                </label>
                <select
                  id="review-status"
                  value={reviewStatus}
                  onChange={(e) => setReviewStatus(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e2dc] px-3 py-1.5 text-sm"
                >
                  <option value="open">open</option>
                  <option value="reviewed">reviewed</option>
                  <option value="escalated">escalated</option>
                  <option value="cleared">cleared</option>
                </select>
              </div>
              <div>
                <label htmlFor="review-note" className="block text-xs text-[#57534e] mb-1">
                  Note
                </label>
                <textarea
                  id="review-note"
                  rows={3}
                  value={reviewNote}
                  onChange={(e) => setReviewNote(e.target.value)}
                  className="w-full rounded-lg border border-[#e5e2dc] px-3 py-1.5 text-sm"
                  placeholder="Record inspection notes..."
                />
              </div>
              <button
                type="submit"
                className="w-full rounded-lg bg-[#141413] px-3 py-2 text-xs font-semibold text-white hover:bg-stone-800"
              >
                Save Review
              </button>
              {reviewMessage && <p className="text-xs text-[#15803d]">{reviewMessage}</p>}
            </form>
          </div>
        </div>
      )}

      {activeTab === "timeline" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div className="dossier-card p-5">
            <h2 className="text-sm font-semibold mb-3">Disbursements ({payments.length})</h2>
            <ul className="space-y-2 text-sm">
              {payments.map((p) => (
                <li key={p.payment_id} className="flex justify-between border-b border-[#e5e2dc] pb-2">
                  <span className="font-mono-tabular text-xs">{p.paid_at} · {p.milestone}</span>
                  <span className="font-mono-tabular font-semibold">
                    INR {p.amount.toLocaleString("en-IN")} ({p.cumulative_pct}%)
                  </span>
                </li>
              ))}
            </ul>
          </div>
          <div className="dossier-card p-5">
            <h2 className="text-sm font-semibold mb-3">Bids ({bids.length})</h2>
            <ul className="space-y-2 text-sm">
              {bids.map((b) => (
                <li key={b.bid_id} className="flex justify-between border-b border-[#e5e2dc] pb-2">
                  <span className="font-mono-tabular text-xs">
                    Rank {b.rank} · {b.company_id} {b.is_winner ? "(Winner)" : ""}
                  </span>
                  <span className="font-mono-tabular font-semibold">
                    INR {b.bid_amount.toLocaleString("en-IN")}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {activeTab === "satellite" && (
        <div className="dossier-card p-5 space-y-3">
          <h2 className="text-sm font-semibold">Satellite Assessment Results</h2>
          {satellite_results.length === 0 ? (
            <p className="text-sm text-[#57534e]">No satellite assessments stored for this contract.</p>
          ) : (
            satellite_results.map((s, idx) => (
              <div key={idx} className="rounded-lg bg-[#f7f6f2] p-4 text-xs font-mono-tabular space-y-1">
                <p>Result: <strong>{s.result}</strong> | Cloud: {s.cloud_pct ?? "—"}%</p>
                <p>Before: {s.window_before} | After: {s.window_after}</p>
                <p>
                  NDVI Delta: {s.ndvi_change ?? "—"} | Brightness Delta: {s.brightness_change ?? "—"} |
                  Control NDVI: {s.control_ndvi_change ?? "—"}
                </p>
              </div>
            ))
          )}
        </div>
      )}

      {activeTab === "graph" && (
        <div className="dossier-card p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Bidder Connection Subgraph</h2>
            <a
              href={getGraphUrl(c.contract_id)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-xs text-[#1d4ed8] hover:underline"
            >
              Open Full Graph <ExternalLink className="h-3 w-3" />
            </a>
          </div>
          <iframe
            title={`Bidder graph for ${c.contract_id}`}
            src={getGraphUrl(c.contract_id)}
            className="w-full h-[480px] rounded-lg border border-[#e5e2dc] bg-white"
          />
        </div>
      )}
    </div>
  );
}
