import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getStats, listContracts } from "../api/client";
import { ScoreBadge } from "../components/ScoreBadge";
import type { ContractListItem, StatsOut } from "../types/watch";

interface RiskLedgerPageProps {
  onOfflineChange: (offline: boolean) => void;
}

const DISTRICTS = ["", "Lucknow", "Agra", "Jhansi", "Varanasi", "Kanpur", "Gorakhpur"];

export function RiskLedgerPage({ onOfflineChange }: RiskLedgerPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const district = searchParams.get("district") ?? "";
  const minScore = Number(searchParams.get("minScore") ?? "0");
  const sort = searchParams.get("sort") ?? "score_desc";

  const [contracts, setContracts] = useState<ContractListItem[]>([]);
  const [stats, setStats] = useState<StatsOut | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    Promise.all([
      listContracts({ district: district || undefined, minScore, sort }),
      getStats(),
    ]).then(([cRes, sRes]) => {
      if (cancelled) return;
      setContracts(cRes.items);
      setStats(sRes);
      onOfflineChange(cRes.offline);
      setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [district, minScore, sort, onOfflineChange]);

  const updateFilter = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (!value || value === "0") {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-[#e4e2da] pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[#40A982]">
            Portfolio Oversight
          </p>
          <h1 className="mt-1 font-editorial-serif text-3xl sm:text-4xl tracking-tight text-[#101827]">
            PMGSY Contract Risk Ledger
          </h1>
          <p className="text-sm text-[#475569] mt-1.5 max-w-2xl">
            Prioritized audit leads across tender similarity, bidder networks, pricing, payments, and satellite verification.
          </p>
        </div>
      </div>

      {/* KPI Strip */}
      {stats && (
        <section aria-label="Portfolio summary" className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="dossier-card p-4">
            <p className="text-xs font-medium text-[#57534e]">Total Contracts</p>
            <p className="text-2xl font-bold font-mono-tabular mt-1">{stats.total_contracts}</p>
          </div>
          <div className="dossier-card p-4">
            <p className="text-xs font-medium text-[#57534e]">Active Audit Flags</p>
            <p className="text-2xl font-bold font-mono-tabular mt-1">{stats.total_flags}</p>
          </div>
          <div className="dossier-card p-4">
            <p className="text-xs font-medium text-[#57534e]">Showing (Filtered)</p>
            <p className="text-2xl font-bold font-mono-tabular mt-1">{contracts.length}</p>
          </div>
          <div className="dossier-card p-4">
            <p className="text-xs font-medium text-[#57534e]">Districts Covered</p>
            <p className="text-2xl font-bold font-mono-tabular mt-1">
              {Object.keys(stats.by_district).length}
            </p>
          </div>
        </section>
      )}

      {/* URL-Synced Filters */}
      <section aria-label="Filter contracts" className="dossier-card p-4 flex flex-wrap items-end gap-4">
        <div>
          <label htmlFor="filter-district" className="block text-xs font-semibold text-[#57534e] mb-1">
            District
          </label>
          <select
            id="filter-district"
            value={district}
            onChange={(e) => updateFilter("district", e.target.value)}
            className="rounded-lg border border-[#e5e2dc] bg-white px-3 py-1.5 text-sm"
          >
            <option value="">All Districts</option>
            {DISTRICTS.filter(Boolean).map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label htmlFor="filter-score" className="block text-xs font-semibold text-[#57534e] mb-1">
            Min Score ({minScore})
          </label>
          <input
            id="filter-score"
            type="range"
            min={0}
            max={80}
            step={5}
            value={minScore}
            onChange={(e) => updateFilter("minScore", e.target.value)}
            className="w-40 accent-[#141413]"
          />
        </div>

        <div>
          <label htmlFor="filter-sort" className="block text-xs font-semibold text-[#57534e] mb-1">
            Sort Order
          </label>
          <select
            id="filter-sort"
            value={sort}
            onChange={(e) => updateFilter("sort", e.target.value)}
            className="rounded-lg border border-[#e5e2dc] bg-white px-3 py-1.5 text-sm"
          >
            <option value="score_desc">Highest Risk First</option>
            <option value="score_asc">Lowest Risk First</option>
            <option value="contract_id">Contract ID</option>
          </select>
        </div>
      </section>

      {/* Risk Table */}
      <div className="dossier-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[#e5e2dc] bg-[#f7f6f2] text-xs uppercase tracking-wider text-[#57534e]">
                <th className="py-3 px-4">Contract ID</th>
                <th className="py-3 px-4">District</th>
                <th className="py-3 px-4">Road Name</th>
                <th className="py-3 px-4 text-right">Physical %</th>
                <th className="py-3 px-4 text-right">Financial %</th>
                <th className="py-3 px-4">Top Flag</th>
                <th className="py-3 px-4">Risk Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#e5e2dc]">
              {loading ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-[#57534e]">
                    Loading contract ledger...
                  </td>
                </tr>
              ) : contracts.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-[#57534e]">
                    No contracts match the current filters.
                  </td>
                </tr>
              ) : (
                contracts.slice(0, 100).map((c) => (
                  <tr key={c.contract_id} className="hover:bg-[#f7f6f2]/60 transition-colors">
                    <td className="py-3 px-4 font-mono-tabular font-semibold">
                      <Link
                        to={`/contracts/${encodeURIComponent(c.contract_id)}`}
                        className="text-[#1d4ed8] hover:underline"
                      >
                        {c.contract_id}
                      </Link>
                    </td>
                    <td className="py-3 px-4">{c.district}</td>
                    <td className="py-3 px-4 max-w-xs truncate">{c.road_name}</td>
                    <td className="py-3 px-4 text-right font-mono-tabular">
                      {c.physical_progress_pct.toFixed(0)}%
                    </td>
                    <td className="py-3 px-4 text-right font-mono-tabular">
                      {c.financial_progress_pct.toFixed(0)}%
                    </td>
                    <td className="py-3 px-4 font-mono-tabular text-xs text-[#57534e]">
                      {c.top_flag ?? "—"}
                    </td>
                    <td className="py-3 px-4">
                      <ScoreBadge score={c.score} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
