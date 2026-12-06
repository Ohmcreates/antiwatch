# Project Watch — 5-Minute Demo Script

1. **Generate & Score the Synthetic Dataset (< 1 min)**
   ```bash
   make synth
   make detect-all
   make score
   ```
2. **Launch the Dashboard & API**
   ```bash
   make api        # http://localhost:8000/docs
   make dashboard  # http://localhost:8501
   ```
3. **Walk Through the Top-Risk Contract (< 3 min)**
   - On the **Risk Table** page, verify contracts are sorted highest-risk first and select a top-scoring contract (e.g., `PMGSY-UP-031`, a 100%-paid / 0%-physical-progress ghost-road contract, or `PMGSY-UP-001`, a copied-bid tender).
   - Click **Open Selected Contract** to open the **Contract Page**:
     1. Review the **0–100 Risk Score** badge and plain-English explanation ending with *"This score is a lead for audit, not evidence of wrongdoing."*
     2. Inspect the **Timeline** (tender, award, disbursements, satellite window).
     3. Expand each **Flag & Evidence** item to see exact values, peer statistics, and `thresholds.yaml` cutoffs.
     4. Compare the **Before / After** satellite thumbnails.
     5. Inspect the interactive **Bidder Connection Graph** and expand the **Contractor Record** (noting `bank_accounts` are labelled `synthetic_only` and the view is logged to `data_access_log`).
     6. Submit an auditor review (`escalated`) or download the PDF case file via `GET /export/{contract_id}.pdf`.
4. **Explore State-Wide Map & Network (< 1 min)**
   - Switch to **Map** to see all 300 road alignments colour-coded by risk score, then **Bidder Network** and **Methodology**.
