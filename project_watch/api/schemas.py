"""Pydantic v2 response & request schemas for Project Watch API."""

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class ContractListItem(BaseModel):
    contract_id: str
    district: str
    road_name: str
    package_no: str
    contractor_company_id: Optional[str] = None
    tender_date: Optional[date] = None
    estimated_cost: float
    awarded_cost: Optional[float] = None
    physical_progress_pct: float
    financial_progress_pct: float
    status: str
    score: float = 0.0
    n_flags: int = 0
    top_flag: Optional[str] = None


class BidOut(BaseModel):
    bid_id: str
    company_id: str
    bid_amount: float
    rank: Optional[int] = None
    is_winner: bool


class PaymentOut(BaseModel):
    payment_id: str
    paid_at: date
    amount: float
    cumulative_pct: float
    milestone: Optional[str] = None
    bill_ref: Optional[str] = None


class FlagOut(BaseModel):
    module: str
    flag_type: str
    severity: int
    score_contribution: float
    evidence: dict[str, Any]
    explanation: str


class SatelliteOut(BaseModel):
    window_before: Optional[str] = None
    window_after: Optional[str] = None
    ndvi_change: Optional[float] = None
    brightness_change: Optional[float] = None
    control_ndvi_change: Optional[float] = None
    result: str
    cloud_pct: Optional[float] = None
    image_dates: Optional[dict[str, Any]] = None


class ReviewIn(BaseModel):
    status: Literal["open", "reviewed", "escalated", "cleared"]
    note: str = Field(default="")
    reviewer: str = Field(default="auditor")


class ReviewOut(BaseModel):
    contract_id: str
    status: str
    note: str
    reviewer: str
    updated_at: datetime


class ContractDetailOut(BaseModel):
    contract: ContractListItem
    bids: list[BidOut]
    payments: list[PaymentOut]
    flags: list[FlagOut]
    satellite_results: list[SatelliteOut]
    explanation: str
    latest_review: Optional[ReviewOut] = None


class CompanyDetailOut(BaseModel):
    company_id: str
    name: str
    cin: Optional[str] = None
    gstin: Optional[str] = None
    incorporation_date: Optional[date] = None
    registered_address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    pan_masked: Optional[str] = None
    directors: list[dict[str, str]]
    bank_accounts_synthetic_only: list[dict[str, Optional[str]]]


class ThumbsOut(BaseModel):
    contract_id: str
    before_path: Optional[str] = None
    after_path: Optional[str] = None


class StatsOut(BaseModel):
    total_contracts: int
    total_flags: int
    by_district: dict[str, int]
    by_module: dict[str, int]


class ObservationOut(BaseModel):
    id: int
    contract_id: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    accuracy_m: float = 0.0
    distance_m: Optional[float] = None
    matched: int = 0
    image_url: Optional[str] = None
    source: str = "web"
    note: Optional[str] = None
    captured_at: Optional[str] = None


class RuleConfigOut(BaseModel):
    rule_key: str
    enabled: bool
    severity: str
    weight: float
    action: str


class RuleConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    severity: Optional[str] = None
    weight: Optional[float] = None
    action: Optional[str] = None


class AuditTrailOut(BaseModel):
    data_access_logs: list[dict[str, Any]]
    reviews: list[dict[str, Any]]
