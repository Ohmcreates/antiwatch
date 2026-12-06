export interface ContractListItem {
  contract_id: string;
  district: string;
  road_name: string;
  package_no: string;
  contractor_company_id: string | null;
  tender_date: string | null;
  estimated_cost: number;
  awarded_cost: number | null;
  physical_progress_pct: number;
  financial_progress_pct: number;
  status: string;
  score: number;
  n_flags: number;
  top_flag: string | null;
}

export interface BidOut {
  bid_id: string;
  company_id: string;
  bid_amount: number;
  rank: number | null;
  is_winner: boolean;
}

export interface PaymentOut {
  payment_id: string;
  paid_at: string;
  amount: number;
  cumulative_pct: number;
  milestone: string | null;
  bill_ref: string | null;
}

export interface FlagOut {
  module: "similarity" | "network" | "pricing" | "payments" | "satellite" | string;
  flag_type: string;
  severity: number;
  score_contribution: number;
  evidence: Record<string, unknown>;
  explanation: string;
}

export interface SatelliteOut {
  window_before: string | null;
  window_after: string | null;
  ndvi_change: number | null;
  brightness_change: number | null;
  control_ndvi_change: number | null;
  result: string;
  cloud_pct: number | null;
  image_dates: Record<string, unknown> | null;
}

export interface ReviewOut {
  contract_id: string;
  status: "open" | "reviewed" | "escalated" | "cleared" | string;
  note: string;
  reviewer: string;
  updated_at: string;
}

export interface ContractDetailOut {
  contract: ContractListItem;
  bids: BidOut[];
  payments: PaymentOut[];
  flags: FlagOut[];
  satellite_results: SatelliteOut[];
  explanation: string;
  latest_review: ReviewOut | null;
}

export interface CompanyDetailOut {
  company_id: string;
  name: string;
  cin: string | null;
  gstin: string | null;
  incorporation_date: string | null;
  registered_address: string | null;
  phone: string | null;
  email: string | null;
  pan_masked: string | null;
  directors: Array<{ din: string; name: string }>;
  bank_accounts_synthetic_only: Array<{
    account_hash: string | null;
    ifsc: string | null;
    note: string | null;
  }>;
}

export interface StatsOut {
  total_contracts: number;
  total_flags: number;
  by_district: Record<string, number>;
  by_module: Record<string, number>;
}
