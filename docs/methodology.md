# Project Watch: Analysis Framework & Evaluation Criteria

> **Core Principle:** Every signal is a **lead, not a verdict**. The system prioritises which contracts deserve human investigation. It does not determine guilt. **This score is a lead for audit, not evidence of wrongdoing.**

## 1. The Five Analysis Modules (`config/thresholds.yaml`)

| Module | Maximum Weight | Key Criteria | Evidence Required | Main False Positive Risk |
|---|---:|---|---|---|
| **Document Similarity** | 20 | Jaccard >= 0.80, embedding >= 0.90, same PDF author + <=24h, or 3+ shared typos (after >60% boilerplate removal) | Top 5 matching paragraph pairs, similarity values, metadata matches | Legitimate industry boilerplate not stripped |
| **Bidder Network** | 25 | Shared director/address (`>= 90` fuzzy)/phone/email/bank within 2 hops; rotation (`3+` firms, `5–8+` tenders); cover bidder (`8+` bids, 0 wins); shell (`< 180` days or residential address) | Full connection path (node names, edge types), tender counts, dates | Commercial complex addresses (down-weighted `0.3x`), shared CA firm |
| **Pricing Anomalies** | 15 | Bid-to-estimate `>= 0.98` (peer median `< 0.90`), CV `< 10th` pct, relative diff `> 90th` pct, single bidder, repeated bidder set (`3+`), unit rate `> 95th` pct | Contract value vs peer median/percentile and threshold | Difficult terrain not controlled for in peer group |
| **Payment Anomalies** | 20 | Financial % − Physical % `>= 20`, front-loading `>= 40%` in first `10%`, March clustering `>= 50%`, final payment `< 95–100%` progress, cost overrun `>= 25%`, time overrun `>= 50%` vs district median | Payment table with dates, amounts, cumulative %, physical progress, district median | Authorised mobilisation advances |
| **Satellite Verification** | 20 | Sentinel-2 NDVI drop `>= 0.15` & brightness rise `>= 0.05` vs 150–250 m control ring (`no_change` with `>= 50%` paid; severity 5 at `>= 90%`); Sentinel-1 VV fallback; else `cannot_assess` | Before/after thumbnails, change values, control values, image dates, cloud % | Cloud cover, narrow roads (`< 4–10 m`), resurfacing |

## 2. Score Bands for Auditors

| Score | Band | Suggested Action |
|---|---|---|
| **70 to 100** | High risk | Priority investigation; pull physical files and payment vouchers |
| **40 to 69** | Medium risk | Desk review; check the top two or three flags |
| **15 to 39** | Low risk | Sample review; monitor for new flags |
| **0 to 14** | Minimal | No action unless new data changes the score |

When 50+ contracts have two-class labels in `ground_truth`, LightGBM (`ml-v1`) + SHAP values are stored alongside `rules-v1`, never replacing it.

## 3. Interpretation Rules for Auditors

1. **A score is not a finding.** A high score means multiple warning signs justify investigation, not that fraud occurred.
2. **One flag is rarely enough.** Look for contracts where three or more modules raise flags simultaneously.
3. **Check the evidence, not just the score.** Inspect the underlying director links, authorised advance rules, and satellite windows before escalating.
4. **`cannot_assess` is not `no_change`.** Insufficient satellite imagery means a physical site visit is needed, not evidence of a ghost road.
5. **Score changes matter.** Rising scores across monthly runs (new payment, new link, persistent `no_change`) are the highest urgency.
6. **Document your review.** Log `reviewed`, `escalated`, or `cleared` with reasons to build training labels for the ML layer.

## 4. What Project Watch Does Not Do

- Does **not** verify road quality, layer thickness, or material standards (10 m Sentinel-2 cannot measure these).
- Does **not** access live treasury vouchers or individual bank account numbers (`bank_accounts` are marked `synthetic_only` for demo/testing).
- Does **not** confirm beneficial control from DIN registration alone.
- Does **not** cover maintenance contracts (pilot is new-construction PMGSY roads only) or update in real time.
- Every view of a company or director record is logged to `data_access_log`.
