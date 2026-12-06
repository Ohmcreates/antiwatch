"""Plain-English auditor explanation generator (Phase 7)."""

from project_watch.db.models import FlagRecord

DISCLAIMER = "This score is a lead for audit, not evidence of wrongdoing."


def explain_contract_flags(contract_id: str, flags: list[FlagRecord]) -> str:
    """Produce a plain-English explanation listing each flag with its evidence.

    Always ends with: "This score is a lead for audit, not evidence of wrongdoing."
    """
    active = [f for f in flags if f.flag_type != "cannot_assess"]
    if not active:
        if flags:
            reasons = "; ".join(f.explanation for f in flags)
            return f"Contract {contract_id} had insufficient data for some checks ({reasons}). {DISCLAIMER}"
        return f"No risk flags triggered for contract {contract_id}. {DISCLAIMER}"

    sorted_flags = sorted(active, key=lambda f: f.score_contribution, reverse=True)
    parts: list[str] = []
    for f in sorted_flags:
        contrib = int(round(f.score_contribution))
        parts.append(f"{f.explanation.rstrip('.')} ({f.module}, +{contrib}).")

    return " ".join(parts) + f" {DISCLAIMER}"
