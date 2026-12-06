import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listContracts } from "../api/client";
import { ScoreBadge } from "../components/ScoreBadge";
import type { ContractListItem } from "../types/watch";

const DISTRICT_COORDS: Record<string, { x: number; y: number }> = {
  Agra: { x: 18, y: 38 },
  Jhansi: { x: 25, y: 78 },
  Kanpur: { x: 46, y: 50 },
  Lucknow: { x: 54, y: 38 },
  Varanasi: { x: 78, y: 72 },
  Gorakhpur: { x: 84, y: 36 },
};

export function CorridorMapPage() {
  const [contracts, setContracts] = useState<ContractListItem[]>([]);

  useEffect(() => {
    listContracts({ minScore: 0, sort: "score_desc" }).then((res) => setContracts(res.items));
  }, []);

  const byDistrict = contracts.reduce<Record<string, ContractListItem[]>>((acc, c) => {
    (acc[c.district] ??= []).push(c);
    return acc;
  }, {});

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">UP PMGSY Corridor Risk Map</h1>
        <p className="text-sm text-[#57534e] mt-1">
          Spatial distribution of flagged road corridors across the 6 pilot districts.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 dossier-card p-6">
          <svg
            viewBox="0 0 100 100"
            role="img"
            aria-label="District risk map across 6 Uttar Pradesh districts"
            className="w-full h-80 bg-[#f7f6f2] rounded-lg border border-[#e5e2dc]"
          >
            {Object.entries(DISTRICT_COORDS).map(([dist, pos]) => {
              const items = byDistrict[dist] ?? [];
              const maxScore = items.reduce((m, c) => Math.max(m, c.score), 0);
              const fill = maxScore >= 50 ? "#b91c1c" : maxScore >= 20 ? "#b45309" : "#15803d";
              return (
                <g key={dist}>
                  <circle cx={pos.x} cy={pos.y} r={5.5} fill={fill} opacity={0.85} />
                  <text x={pos.x} y={pos.y + 9} textAnchor="middle" fontSize="3.4" fill="#141413" fontWeight="600">
                    {dist} ({items.length})
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        <div className="dossier-card p-5 space-y-3">
          <h2 className="text-sm font-semibold">Top Risk Corridors</h2>
          <ul className="space-y-2.5 text-sm">
            {contracts.slice(0, 8).map((c) => (
              <li key={c.contract_id} className="flex items-center justify-between border-b border-[#e5e2dc] pb-2">
                <div>
                  <Link to={`/contracts/${c.contract_id}`} className="font-mono-tabular text-xs font-semibold text-[#1d4ed8] hover:underline">
                    {c.contract_id}
                  </Link>
                  <p className="text-xs text-[#57534e]">{c.district}</p>
                </div>
                <ScoreBadge score={c.score} />
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
