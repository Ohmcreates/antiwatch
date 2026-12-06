"""Loader and validator for config/thresholds.yaml."""

from functools import lru_cache
from pathlib import Path
from typing import Dict

import yaml
from pydantic import BaseModel, Field


class SimilarityThresholds(BaseModel):
    minhash_num_perm: int
    shingle_size: int
    jaccard: float
    tfidf_cosine: float
    embedding_cosine: float
    boilerplate_doc_freq_ratio: float
    boilerplate_sim_threshold: float
    metadata_time_window_hours: int
    min_shared_typos: int
    min_token_length: int


class NetworkThresholds(BaseModel):
    min_shared_attributes: int
    address_fuzzy_threshold: float
    commercial_complex_min_companies: int
    commercial_complex_weight_factor: float
    max_company_hops: int
    bid_rotation_min_companies: int
    bid_rotation_min_tenders: int
    bid_rotation_win_share_max: float
    cover_bidder_min_bids: int
    shell_company_max_age_days: int
    shell_residential_keywords: list[str]


class PricingThresholds(BaseModel):
    min_peer_group_size: int
    bid_to_estimate_min: float
    bid_to_estimate_peer_median_max: float
    cv_peer_percentile: float
    rel_diff_peer_percentile: float
    single_bidder_count: int
    repeated_bidders_min_tenders: int
    unit_rate_peer_percentile: float


class PaymentsThresholds(BaseModel):
    progress_lag_pct_threshold: float
    front_loading_pct: float
    front_loading_period_pct: float
    march_clustering_pct: float
    final_payment_min_progress_pct: float
    cost_overrun_pct: float
    time_overrun_pct: float


class SatelliteThresholds(BaseModel):
    road_buffer_meters: float
    control_buffer_inner_meters: float
    control_buffer_outer_meters: float
    before_window_days: int
    after_window_days: int
    max_cloud_pct: float
    min_clear_images: int
    ndvi_drop: float
    brightness_rise: float
    sar_backscatter_change_db: float
    min_payment_pct_for_flag: float
    high_severity_payment_pct: float


class ScoringThresholds(BaseModel):
    max_score: float = Field(default=100.0)
    min_ml_labelled_contracts: int = Field(default=50)
    module_weights: Dict[str, float]
    severity_multipliers: Dict[str, float]
    risk_bands: Dict[str, float]


class ThresholdsConfig(BaseModel):
    similarity: SimilarityThresholds
    network: NetworkThresholds
    pricing: PricingThresholds
    payments: PaymentsThresholds
    satellite: SatelliteThresholds
    scoring: ScoringThresholds


DEFAULT_THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.yaml"


@lru_cache(maxsize=1)
def get_thresholds(path: Path | None = None) -> ThresholdsConfig:
    """Load and validate detection and scoring thresholds from YAML."""
    target = path or DEFAULT_THRESHOLDS_PATH
    with target.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return ThresholdsConfig.model_validate(raw)
