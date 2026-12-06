"""Shared Flag contract for all Project Watch detection modules."""

from typing import Any, Optional

from pydantic import BaseModel, Field


class Flag(BaseModel):
    """Standardized risk lead emitted by every detection module.

    A Flag is an explainable risk lead for auditors, never proof of fraud.
    """

    contract_id: str = Field(..., min_length=1, description="Single contract_id key")
    module: str = Field(..., min_length=1, description="Detection module name")
    flag_type: str = Field(..., min_length=1, description="Specific anomaly or 'cannot_assess'")
    severity: int = Field(..., ge=1, le=5, description="Severity on a 1 (low) to 5 (critical) scale")
    score_contribution: float = Field(
        ..., ge=0.0, description="Contribution of this flag to the module/overall risk score"
    )
    evidence: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured evidence: values, thresholds, document pairs, image dates, etc.",
    )
    explanation: str = Field(..., min_length=1, description="Human-readable auditor explanation")


def cannot_assess_flag(
    contract_id: str,
    module: str,
    reason: str,
    evidence: Optional[dict[str, Any]] = None,
) -> Flag:
    """Create a standardized 'cannot_assess' flag when required data is missing.

    Args:
        contract_id: The contract identifier.
        module: Name of the detection module.
        reason: Clear explanation of why assessment could not run.
        evidence: Optional diagnostic metadata.

    Returns:
        Flag with flag_type='cannot_assess', severity=1, score_contribution=0.0.
    """
    return Flag(
        contract_id=contract_id,
        module=module,
        flag_type="cannot_assess",
        severity=1,
        score_contribution=0.0,
        evidence={"reason": reason, **(evidence or {})},
        explanation=f"{module} could not assess contract {contract_id}: {reason}",
    )
