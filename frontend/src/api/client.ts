import type {
  CompanyDetailOut,
  ContractDetailOut,
  ContractListItem,
  ReviewOut,
  StatsOut,
} from "../types/watch";

const API_BASE = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export const LEAD_DISCLAIMER = "This score is a lead for audit, not evidence of wrongdoing.";

const FALLBACK_CONTRACTS: ContractListItem[] = [
  {
    contract_id: "PMGSY-UP-031",
    district: "Lucknow",
    road_name: "Lucknow Block Link Road 031",
    package_no: "UP-LUC-2020-031",
    contractor_company_id: "COMP-035",
    tender_date: "2020-04-10",
    estimated_cost: 34200000,
    awarded_cost: 31800000,
    physical_progress_pct: 0,
    financial_progress_pct: 100,
    status: "flagged_demo",
    score: 55.0,
    n_flags: 3,
    top_flag: "payment_ahead_of_progress",
  },
  {
    contract_id: "PMGSY-UP-001",
    district: "Lucknow",
    road_name: "Lucknow Block Link Road 001",
    package_no: "UP-LUC-2020-001",
    contractor_company_id: "COMP-032",
    tender_date: "2020-04-10",
    estimated_cost: 28900000,
    awarded_cost: 26100000,
    physical_progress_pct: 100,
    financial_progress_pct: 96.5,
    status: "completed",
    score: 20.0,
    n_flags: 1,
    top_flag: "copied_bid_document",
  },
  {
    contract_id: "PMGSY-UP-012",
    district: "Gorakhpur",
    road_name: "Gorakhpur Block Link Road 012",
    package_no: "UP-GOR-2021-012",
    contractor_company_id: "COMP-030",
    tender_date: "2021-01-10",
    estimated_cost: 41000000,
    awarded_cost: 38200000,
    physical_progress_pct: 100,
    financial_progress_pct: 97.0,
    status: "completed",
    score: 18.0,
    n_flags: 1,
    top_flag: "bid_rotation",
  },
  {
    contract_id: "PMGSY-UP-071",
    district: "Kanpur",
    road_name: "Kanpur Block Link Road 071",
    package_no: "UP-KAN-2020-071",
    contractor_company_id: "COMP-038",
    tender_date: "2020-04-10",
    estimated_cost: 25400000,
    awarded_cost: 22900000,
    physical_progress_pct: 100,
    financial_progress_pct: 98.0,
    status: "completed",
    score: 0.0,
    n_flags: 0,
    top_flag: null,
  },
];

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    throw new Error(`API ${res.status}: ${res.statusText}`);
  }
  return (await res.json()) as T;
}

export async function listContracts(params?: {
  district?: string;
  minScore?: number;
  sort?: string;
}): Promise<{ items: ContractListItem[]; offline: boolean }> {
  const qs = new URLSearchParams();
  if (params?.district) qs.set("district", params.district);
  if (params?.minScore !== undefined) qs.set("min_score", String(params.minScore));
  if (params?.sort) qs.set("sort", params.sort);
  const query = qs.toString() ? `?${qs.toString()}` : "";
  try {
    const items = await fetchJson<ContractListItem[]>(`/contracts${query}`);
    return { items, offline: false };
  } catch {
    let items = [...FALLBACK_CONTRACTS];
    if (params?.district) items = items.filter((c) => c.district === params.district);
    if (params?.minScore !== undefined) {
      items = items.filter((c) => c.score >= (params.minScore ?? 0));
    }
    return { items, offline: true };
  }
}

export async function getContractDetail(
  contractId: string
): Promise<{ detail: ContractDetailOut; offline: boolean }> {
  try {
    const detail = await fetchJson<ContractDetailOut>(`/contracts/${contractId}`);
    return { detail, offline: false };
  } catch {
    const found =
      FALLBACK_CONTRACTS.find((c) => c.contract_id === contractId) ?? FALLBACK_CONTRACTS[0];
    return {
      offline: true,
      detail: {
        contract: found,
        bids: [
          {
            bid_id: `BID-${found.contract_id}-1`,
            company_id: found.contractor_company_id ?? "COMP-035",
            bid_amount: found.awarded_cost ?? found.estimated_cost,
            rank: 1,
            is_winner: true,
          },
        ],
        payments: [
          {
            payment_id: `PAY-${found.contract_id}-1`,
            paid_at: "2020-08-23",
            amount: (found.awarded_cost ?? found.estimated_cost) * 0.5,
            cumulative_pct: 50,
            milestone: "RA Bill 1",
            bill_ref: "BILL-031-1",
          },
          {
            payment_id: `PAY-${found.contract_id}-2`,
            paid_at: "2020-11-21",
            amount: (found.awarded_cost ?? found.estimated_cost) * 0.5,
            cumulative_pct: 100,
            milestone: "RA Bill 2",
            bill_ref: "BILL-031-2",
          },
        ],
        flags: found.top_flag
          ? [
              {
                module: "payments",
                flag_type: found.top_flag,
                severity: 5,
                score_contribution: 20,
                evidence: {
                  financial_progress_pct: found.financial_progress_pct,
                  physical_progress_pct: found.physical_progress_pct,
                  threshold: 20,
                },
                explanation:
                  "Financial progress exceeds physical progress; satellite shows no surface change.",
              },
            ]
          : [],
        satellite_results: [
          {
            window_before: "2020-02-24..2020-05-24",
            window_after: "2020-10-22..2020-12-21",
            ndvi_change: 0.01,
            brightness_change: 0.004,
            control_ndvi_change: 0.01,
            result: found.physical_progress_pct === 0 ? "no_change" : "change_detected",
            cloud_pct: 8.5,
            image_dates: { mode: "offline_preview" },
          },
        ],
        explanation: `${found.top_flag ?? "No flags"} (${found.score}). ${LEAD_DISCLAIMER}`,
        latest_review: null,
      },
    };
  }
}

export async function getCompanyDetail(companyId: string): Promise<CompanyDetailOut | null> {
  try {
    return await fetchJson<CompanyDetailOut>(`/companies/${companyId}?viewer=react_auditor`);
  } catch {
    return null;
  }
}

export async function getStats(): Promise<StatsOut> {
  try {
    return await fetchJson<StatsOut>("/stats");
  } catch {
    return {
      total_contracts: 300,
      total_flags: 160,
      by_district: { Lucknow: 50, Agra: 50, Jhansi: 50, Varanasi: 50, Kanpur: 50, Gorakhpur: 50 },
      by_module: { similarity: 8, network: 12, pricing: 85, payments: 20, satellite: 35 },
    };
  }
}

export async function submitReview(
  contractId: string,
  payload: { status: string; note: string; reviewer: string }
): Promise<ReviewOut> {
  return fetchJson<ReviewOut>(`/contracts/${contractId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getPdfExportUrl(contractId: string): string {
  return `${API_BASE}/export/${contractId}.pdf`;
}

export function getGraphUrl(contractId: string): string {
  return `${API_BASE}/contracts/${contractId}/graph`;
}

export function getCsvExportUrl(): string {
  return `${API_BASE}/export/contracts.csv`;
}

export interface ObservationOut {
  id: number;
  contract_id: string | null;
  lat: number | null;
  lon: number | null;
  distance_m: number | null;
  matched: number;
  image_url: string | null;
  source: string;
  note: string | null;
  captured_at: string | null;
}

export interface RuleConfigOut {
  rule_key: string;
  enabled: boolean;
  severity: string;
  weight: number;
  action: string;
}

export interface AuditTrailOut {
  data_access_logs: Array<{
    id: number;
    user: string;
    entity_type: string;
    entity_id: string;
    viewed_at: string | null;
  }>;
  reviews: Array<{
    id: number;
    contract_id: string;
    status: string;
    note: string;
    reviewer: string;
    updated_at: string | null;
  }>;
}

export async function uploadObservation(form: FormData, contractId?: string): Promise<ObservationOut> {
  const path = contractId ? `/contracts/${contractId}/observations` : "/observations";
  const res = await fetch(`${API_BASE}${path}`, { method: "POST", body: form });
  if (!res.ok) throw new Error(`Upload failed (${res.status})`);
  return (await res.json()) as ObservationOut;
}

export async function listRules(): Promise<RuleConfigOut[]> {
  try {
    return await fetchJson<RuleConfigOut[]>("/rules");
  } catch {
    return [
      { rule_key: "copied_bid_document", enabled: true, severity: "high", weight: 20, action: "send_to_review" },
      { rule_key: "shared_bank_account", enabled: true, severity: "critical", weight: 20, action: "escalate" },
      { rule_key: "payment_ahead_of_progress", enabled: true, severity: "high", weight: 20, action: "hold_award_review" },
      { rule_key: "payment_without_visible_change", enabled: true, severity: "critical", weight: 20, action: "escalate" },
    ];
  }
}

export async function updateRule(
  ruleKey: string,
  patch: Partial<Omit<RuleConfigOut, "rule_key">>
): Promise<RuleConfigOut> {
  return fetchJson<RuleConfigOut>(`/rules/${ruleKey}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export async function getAuditTrail(): Promise<AuditTrailOut> {
  try {
    return await fetchJson<AuditTrailOut>("/audit");
  } catch {
    return { data_access_logs: [], reviews: [] };
  }
}
