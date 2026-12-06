"""Real-world procurement dataset preparation, label governance, and leakage-free evaluation (Phase 2)."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Optional

from sklearn.metrics import average_precision_score, confusion_matrix, roc_auc_score

VALID_REAL_WORLD_LABELS = {
    "confirmed_irregularity",
    "officially_documented_non_compliance",
    "unresolved_allegation",
    "audit_observation",
    "no_known_adverse_finding",
    "insufficient_evidence",
}

POSITIVE_LABELS = {"confirmed_irregularity", "officially_documented_non_compliance"}
NEGATIVE_LABELS = {"no_known_adverse_finding"}
EXCLUDED_FROM_SUPERVISED = {"unresolved_allegation", "audit_observation", "insufficient_evidence"}

# Features only observable after an investigation or final award must NEVER be used for pre-award prediction
POST_INVESTIGATION_FEATURE_KEYS = {
    "investigation_outcome",
    "audit_finding_text",
    "cag_para_no",
    "recovery_amount",
    "blacklisted_after_award",
}


@dataclass(frozen=True)
class RealWorldRecord:
    record_id: str
    tender_id: str
    company_id: str
    procurement_date: date
    finding_date: Optional[date]
    source: str
    source_document: str
    label: str
    label_confidence: str
    reviewer: str
    adjudication_status: str
    supporting_evidence: str
    features: dict[str, float]


def validate_and_prepare_records(raw_records: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate provenance, enforce label governance, deduplicate, and strip post-investigation leakage."""
    seen_ids: set[str] = set()
    clean_records: list[RealWorldRecord] = []
    excluded_records: list[dict[str, str]] = []
    stripped_leakage_keys: set[str] = set()

    for row in raw_records:
        rid = str(row.get("record_id", "")).strip()
        if not rid or rid in seen_ids:
            excluded_records.append({"record_id": rid or "missing", "reason": "duplicate_or_missing_id"})
            continue
        seen_ids.add(rid)

        label = str(row.get("label", "")).strip()
        if label not in VALID_REAL_WORLD_LABELS:
            excluded_records.append({"record_id": rid, "reason": f"invalid_label:{label}"})
            continue

        if label in EXCLUDED_FROM_SUPERVISED:
            excluded_records.append({"record_id": rid, "reason": f"non_adjudicated_label:{label}"})
            continue

        raw_feats = dict(row.get("features") or {})
        safe_feats: dict[str, float] = {}
        for k, v in raw_feats.items():
            if k in POST_INVESTIGATION_FEATURE_KEYS:
                stripped_leakage_keys.add(k)
                continue
            try:
                safe_feats[k] = float(v)
            except (TypeError, ValueError):
                continue

        proc_dt = date.fromisoformat(str(row["procurement_date"]))
        find_dt = date.fromisoformat(str(row["finding_date"])) if row.get("finding_date") else None
        clean_records.append(
            RealWorldRecord(
                record_id=rid,
                tender_id=str(row["tender_id"]),
                company_id=str(row["company_id"]),
                procurement_date=proc_dt,
                finding_date=find_dt,
                source=str(row["source"]),
                source_document=str(row["source_document"]),
                label=label,
                label_confidence=str(row.get("label_confidence", "medium")),
                reviewer=str(row.get("reviewer", "unassigned")),
                adjudication_status=str(row.get("adjudication_status", "adjudicated")),
                supporting_evidence=str(row.get("supporting_evidence", "")),
                features=safe_feats,
            )
        )

    checksum = hashlib.sha256(
        json.dumps([r.record_id for r in clean_records], sort_keys=True).encode("utf-8")
    ).hexdigest()

    return {
        "records": clean_records,
        "excluded": excluded_records,
        "stripped_leakage_keys": sorted(stripped_leakage_keys),
        "dataset_checksum": checksum,
        "positives": sum(1 for r in clean_records if r.label in POSITIVE_LABELS),
        "negatives": sum(1 for r in clean_records if r.label in NEGATIVE_LABELS),
    }


def split_leakage_free(
    records: list[RealWorldRecord],
    train_frac: float = 0.70,
    val_frac: float = 0.15,
) -> dict[str, list[RealWorldRecord]]:
    """Temporal + tender-grouped split ensuring no tender_id spans train/val/test."""
    by_tender: dict[str, list[RealWorldRecord]] = {}
    for r in records:
        by_tender.setdefault(r.tender_id, []).append(r)

    ordered_tenders = sorted(
        by_tender.items(),
        key=lambda kv: min(item.procurement_date for item in kv[1]),
    )
    n_t = len(ordered_tenders)
    n_train = max(1, int(n_t * train_frac)) if n_t >= 3 else n_t
    n_val = max(1, int(n_t * val_frac)) if n_t >= 3 else 0

    train = [r for _, grp in ordered_tenders[:n_train] for r in grp]
    val = [r for _, grp in ordered_tenders[n_train : n_train + n_val] for r in grp]
    test = [r for _, grp in ordered_tenders[n_train + n_val :] for r in grp]
    return {"train": train, "val": val, "test": test}


def compute_real_world_metrics(
    y_true: list[int],
    y_prob: list[float],
    threshold: float = 0.5,
    top_k: int = 10,
) -> dict[str, Any]:
    """Compute full classification, ranking, and confusion-matrix metrics."""
    if not y_true:
        return {"status": "EMPTY_EVALUATION_SET", "n": 0}
    y_pred = [1 if p >= threshold else 0 for p in y_prob]
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fnr = fn / (fn + tp) if (fn + tp) else 0.0

    has_both = len(set(y_true)) == 2
    pr_auc = float(average_precision_score(y_true, y_prob)) if has_both else None
    roc_auc = float(roc_auc_score(y_true, y_prob)) if has_both else None

    ranked = sorted(zip(y_prob, y_true), key=lambda x: -x[0])
    k = min(top_k, len(ranked))
    p_at_k = sum(y for _, y in ranked[:k]) / k if k else 0.0
    total_pos = sum(y_true)
    r_at_k = sum(y for _, y in ranked[:k]) / total_pos if total_pos else 0.0

    return {
        "n": len(y_true),
        "positives": total_pos,
        "negatives": len(y_true) - total_pos,
        "threshold": threshold,
        "tp": int(tp),
        "fp": int(fp),
        "tn": int(tn),
        "fn": int(fn),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "fnr": round(fnr, 4),
        "pr_auc": round(pr_auc, 4) if pr_auc is not None else None,
        "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
        f"precision_at_{k}": round(p_at_k, 4),
        f"recall_at_{k}": round(r_at_k, 4),
    }


def run_real_world_evaluation(dataset_path: Optional[Path]) -> dict[str, Any]:
    """Run real-world evaluation if an independently labelled dataset exists; otherwise return BLOCKED."""
    if dataset_path is None or not dataset_path.exists():
        return {
            "status": "BLOCKED",
            "reason": "No independently labelled real-world procurement dataset present; synthetic evaluation is kept strictly separate.",
        }
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    prepared = validate_and_prepare_records(raw)
    splits = split_leakage_free(prepared["records"])
    return {
        "status": "PREPARED",
        "dataset_checksum": prepared["dataset_checksum"],
        "counts": {
            "total_valid": len(prepared["records"]),
            "positives": prepared["positives"],
            "negatives": prepared["negatives"],
            "excluded": len(prepared["excluded"]),
            "train": len(splits["train"]),
            "val": len(splits["val"]),
            "test": len(splits["test"]),
        },
        "stripped_leakage_keys": prepared["stripped_leakage_keys"],
    }
