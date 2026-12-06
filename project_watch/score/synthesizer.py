"""Cross-Module Intelligence Synthesizer (Section 5).

Connects procurement, financial/payment, and construction/satellite evidence
without double-counting correlated indicators, separates confirmed data
discrepancies from inferred suspicious patterns, and generates missing-document
recommendations and alternative explanations.
"""

from typing import Any

from sqlalchemy.orm import Session

from project_watch.db.models import Contract, FlagRecord, Payment, RiskScore
from project_watch.db.models_egov import InspectionReport, Invoice, SiteInspection
from project_watch.score.explain import DISCLAIMER


class CrossModuleSynthesizer:
    """Synthesizes connected procurement, financial, and construction findings."""

    CONFIRMED_DISCREPANCY_TYPES = {
        "duplicate_invoice_ref",
        "duplicate_amount_vendor",
        "missing_measurement_cert",
        "incomplete_supporting_doc",
        "payment_ahead_of_progress",
        "construction_progress_discrepancy",
        "contradictory_progress",
        "missing_geotagged_photos",
        "unverified_materials",
        "invalid_gps_coordinates",
        "final_payment_before_completion",
    }

    def synthesize(self, session: Session, contract_id: str) -> dict[str, Any]:
        contract = session.get(Contract, contract_id)
        if contract is None:
            raise ValueError(f"Contract {contract_id} not found")

        flags = session.query(FlagRecord).filter_by(contract_id=contract_id).all()
        rs = session.query(RiskScore).filter_by(contract_id=contract_id, version="rules-v1").first()
        payments = session.query(Payment).filter_by(contract_id=contract_id).order_by(Payment.paid_at).all()
        invoices = session.query(Invoice).filter_by(contract_id=contract_id).all()
        inspections = session.query(SiteInspection).filter_by(contract_id=contract_id).all()
        reports = session.query(InspectionReport).filter_by(contract_id=contract_id).all()

        active = [f for f in flags if f.flag_type != "cannot_assess"]
        procurement = [f for f in active if f.module in ("similarity", "network", "pricing")]
        financial = [f for f in active if f.module == "payments"]
        construction = [f for f in active if f.module == "satellite"]

        confirmed = [f for f in active if f.flag_type in self.CONFIRMED_DISCREPANCY_TYPES]
        inferred = [f for f in active if f.flag_type not in self.CONFIRMED_DISCREPANCY_TYPES]

        missing_docs: list[str] = []
        if any(f.flag_type == "missing_measurement_cert" for f in financial):
            missing_docs.append("Independent Measurement Certificate(s) for flagged invoices")
        if any(f.flag_type == "incomplete_supporting_doc" for f in financial):
            missing_docs.append("Complete supporting vouchers and bill annexures")
        if any(f.flag_type == "missing_geotagged_photos" for f in construction):
            missing_docs.append("Geotagged site inspection photographs")
        if any(f.flag_type == "unverified_materials" for f in construction):
            missing_docs.append("On-site material delivery challans and lab test reports")
        if any(f.flag_type == "cannot_assess" for f in flags):
            missing_docs.append("Additional baseline records for unassessed checks")

        recommended_actions: list[str] = []
        if procurement:
            recommended_actions.append(
                "Review bid evaluation files, director DIN linkages, and original tender submissions."
            )
        if financial:
            recommended_actions.append(
                "Reconcile payment vouchers, duplicate invoice references, and measurement books."
            )
        if construction:
            recommended_actions.append(
                "Conduct independent physical verification of road length, crust thickness, and materials."
            )
        if not recommended_actions:
            recommended_actions.append("No immediate escalation; maintain routine periodic monitoring.")

        alternative_explanations = [
            "Shared business addresses may reflect a common CA firm or commercial complex.",
            "Advance disbursements may reflect authorised mobilisation milestones.",
            "Delayed physical progress or flat satellite signals may reflect monsoon weather or resurfacing.",
        ]

        # Unified narrative connecting the 3 domains
        domains_hit = []
        if procurement:
            domains_hit.append(f"procurement ({len(procurement)} indicator(s))")
        if financial:
            domains_hit.append(f"financial/payments ({len(financial)} indicator(s))")
        if construction:
            domains_hit.append(f"construction/satellite ({len(construction)} indicator(s))")

        score_val = rs.score if rs else 0.0
        risk_level = (
            "HIGH" if score_val >= 70 else "MEDIUM" if score_val >= 40 else "LOW" if score_val >= 15 else "MINIMAL"
        )

        if not active:
            narrative = f"Contract {contract_id} has no active risk flags across procurement, financial, or construction modules. {DISCLAIMER}"
        else:
            narrative = (
                f"Contract {contract_id} ({contract.road_name}, {contract.district}) scored {score_val:.1f}/100 ({risk_level}) "
                f"with correlated signals across {', '.join(domains_hit)}. "
                f"Confirmed data discrepancies ({len(confirmed)}): {', '.join(sorted({f.flag_type for f in confirmed})) or 'none'}. "
                f"Inferred suspicious patterns ({len(inferred)}): {', '.join(sorted({f.flag_type for f in inferred})) or 'none'}. "
                f"Total payments recorded: {len(payments)} (invoices: {len(invoices)}), site inspections: {len(inspections) + len(reports)}. "
                f"{DISCLAIMER}"
            )

        return {
            "contract_id": contract_id,
            "risk_score": score_val,
            "risk_level": risk_level,
            "narrative": narrative,
            "procurement_flags": [f.flag_type for f in procurement],
            "financial_flags": [f.flag_type for f in financial],
            "construction_flags": [f.flag_type for f in construction],
            "confirmed_discrepancies": [
                {"module": f.module, "flag_type": f.flag_type, "explanation": f.explanation, "evidence": f.evidence}
                for f in confirmed
            ],
            "inferred_patterns": [
                {"module": f.module, "flag_type": f.flag_type, "explanation": f.explanation, "evidence": f.evidence}
                for f in inferred
            ],
            "missing_documents": missing_docs,
            "alternative_explanations": alternative_explanations,
            "recommended_actions": recommended_actions,
            "disclaimer": DISCLAIMER,
        }
