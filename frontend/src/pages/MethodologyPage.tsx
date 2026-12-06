import { LEAD_DISCLAIMER } from "../api/client";

const MODULES = [
  {
    name: "Tender Document Similarity",
    weight: "20 / 100",
    detail:
      "Strips issuer boilerplate (>60% doc frequency, >=0.90 match), indexes 5-char shingles with MinHash/LSH, and checks Jaccard (>=0.80), embedding cosine (>=0.90), PDF author+24h metadata, and 3+ shared distinctive typos.",
  },
  {
    name: "Hidden Bidder Connections",
    weight: "25 / 100",
    detail:
      "Normalizes addresses, E.164 phones, and emails; builds a NetworkX bipartite graph; screens 1-hop & 2-hop links, bid rotation, cover bidding (8+ bids, 0 wins), and shell signals (<180 days or residential address).",
  },
  {
    name: "Pricing Anomalies",
    weight: "15 / 100",
    detail:
      "Peer-grouped by district, road type, and year (state fallback <10 peers): bid-to-estimate >=0.98 vs median <0.90, low CV (<10th pct), relative difference (>90th pct), single bidder, repeated bidder sets (3+), unit-rate outlier (>95th pct).",
  },
  {
    name: "Payment Anomalies",
    weight: "20 / 100",
    detail:
      "Progress lag >=20 pts, front-loading >=40% in first 10% of duration, March clustering >=50%, final payment before completion, cost overrun >=25%, time overrun >=50% vs district median.",
  },
  {
    name: "Satellite Verification",
    weight: "20 / 100",
    detail:
      "Sentinel-2 NDVI drop (>=0.15) & brightness rise (>=0.05) inside a 25 m road buffer minus a 150-250 m control ring, with Sentinel-1 VV SAR fallback. Limited by 10 m pixel size, narrow roads, resurfacing, and monsoon cloud.",
  },
];

const SCORE_BANDS = [
  { band: "70 to 100", label: "High risk", action: "Priority investigation; pull physical files and payment vouchers" },
  { band: "40 to 69", label: "Medium risk", action: "Desk review; check the top two or three flags" },
  { band: "15 to 39", label: "Low risk", action: "Sample review; monitor for new flags" },
  { band: "0 to 14", label: "Minimal", action: "No action unless new data changes the score" },
];

const AUDITOR_RULES = [
  "A score is not a finding — it prioritizes investigation, never proves fraud.",
  "One flag is rarely enough — prioritize contracts where 3+ modules flag simultaneously.",
  "Check the evidence, not just the score — verify director links, authorised advances, and satellite windows.",
  "cannot_assess is not no_change — insufficient imagery requires a site visit, not a ghost-road assumption.",
  "Score changes matter — rising scores across monthly runs warrant urgent review.",
  "Document your review — logging reviewed, escalated, or cleared builds labels for the LightGBM layer.",
];

export function MethodologyPage() {
  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Methodology &amp; Limitations</h1>
        <p className="text-sm text-[#57534e] mt-1">
          Analysis framework, thresholds (<code>config/thresholds.yaml</code>), score bands, and audit interpretation rules.
        </p>
      </div>

      <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm font-medium text-amber-950">
        {LEAD_DISCLAIMER}
      </div>

      <div className="space-y-3">
        {MODULES.map((m) => (
          <section key={m.name} className="dossier-card p-5">
            <div className="flex items-center justify-between mb-1.5">
              <h2 className="text-base font-semibold">{m.name}</h2>
              <span className="font-mono-tabular text-xs rounded bg-[#f7f6f2] border border-[#e5e2dc] px-2 py-0.5">
                Weight: {m.weight}
              </span>
            </div>
            <p className="text-sm text-[#57534e] leading-relaxed">{m.detail}</p>
          </section>
        ))}
      </div>

      <section className="dossier-card p-5 space-y-3">
        <h2 className="text-base font-semibold text-[#141413]">Score Bands for Auditors</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          {SCORE_BANDS.map((b) => (
            <div key={b.band} className="rounded-lg bg-[#f7f6f2] border border-[#e5e2dc] p-3">
              <p className="font-mono-tabular text-xs font-semibold text-[#141413]">
                {b.band} · {b.label}
              </p>
              <p className="text-xs text-[#57534e] mt-1">{b.action}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="dossier-card p-5 space-y-2">
        <h2 className="text-base font-semibold text-[#141413]">Interpretation Rules for Auditors</h2>
        <ol className="list-decimal list-inside space-y-1.5 text-sm text-[#57534e]">
          {AUDITOR_RULES.map((rule) => (
            <li key={rule}>{rule}</li>
          ))}
        </ol>
      </section>

      <section className="dossier-card p-5 text-sm text-[#57534e] space-y-2">
        <h2 className="text-base font-semibold text-[#141413]">What Project Watch Does Not Do &amp; Privacy Governance</h2>
        <p>
          Satellite imagery (10 m) cannot verify layer thickness, material quality, or resurfacing.
          Bank-account records (<code>bank_accounts</code>) are not publicly available in India and are
          explicitly marked <code>synthetic_only</code> for demo and testing. Every view of a company
          or director record is logged to <code>data_access_log</code>.
        </p>
      </section>
    </div>
  );
}
