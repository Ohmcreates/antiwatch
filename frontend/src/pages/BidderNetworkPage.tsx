import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listContracts } from "../api/client";
import { ScoreBadge } from "../components/ScoreBadge";
import type { ContractListItem } from "../types/watch";

export function BidderNetworkPage() {
  const [flagged, setFlagged] = useState<ContractListItem[]>([]);

  useEffect(() => {
    listContracts({ minScore: 15, sort: "score_desc" }).then((res) => {
      setFlagged(
        res.items.filter((c) =>
          ["bid_rotation", "shared_director", "shared_address", "shared_phone", "shell_signal"].includes(
            c.top_flag ?? ""
          )
        )
      );
    });
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Flagged Bidder Network</h1>
        <p className="text-sm text-[#57534e] mt-1">
          Contracts with bid-rotation rings, shared directors/addresses/phones, or shell-company signals.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {flagged.length === 0 ? (
          <div className="dossier-card p-5 text-sm text-[#57534e] col-span-full">
            No network-flagged contracts loaded. Select a contract from the Risk Ledger to inspect its bidder graph.
          </div>
        ) : (
          flagged.map((c) => (
            <Link
              key={c.contract_id}
              to={`/contracts/${c.contract_id}?tab=graph`}
              className="dossier-card dossier-card-interactive p-4 block space-y-2"
            >
              <div className="flex items-center justify-between">
                <span className="font-mono-tabular text-sm font-semibold text-[#1d4ed8]">
                  {c.contract_id}
                </span>
                <ScoreBadge score={c.score} />
              </div>
              <p className="text-sm font-medium text-[#141413] truncate">{c.road_name}</p>
              <p className="text-xs text-[#57534e] font-mono-tabular">
                {c.district} · Signal: {c.top_flag}
              </p>
            </Link>
          ))
        )}
      </div>
    </div>
  );
}
