# Scorpio Auto-PO Control Tower

A **B2B procurement governance prototype** — an autonomous buy-side Procurement AI Agent with a deterministic Kill Switch, built with **Python + Streamlit**, backed by a **4-file Excel mini-ERP** (`data/*.xlsx`) and optional server-side LLM phrasing.

Scorpio monitors low-stock SKUs and routes Purchase Order (PO) decisions through a **3-tier deterministic safety boundary**—a two-level Kill Switch sitting outside the LLM, 5+1 deterministic Excel checks, and a 3-color decision router (`AUTO_PO`, `HUMAN_APPROVAL`, `BLOCKED`).

## Architecture

1. **Node 1 — Kill Switch Gate (`agent.py`, pure Python):**
   - **Global Kill Switch:** Immediately halts all autonomous PO creation (`PAUSED_BY_KILL_SWITCH`).
   - **Category Pause Overrides:** Pause individual categories (`Bearings`, `Steel`, `Packaging`, `Gaskets`, `Paint`) without halting the rest of the pipeline.
2. **Node 2 — Deterministic Excel ERP Tools (`tools.py`, reading `data/*.xlsx` via `pandas`):**
   - `check_inventory(sku)`
   - `check_open_pos(sku)`
   - `check_supplier_risk(supplier_id)`
   - `get_price_history(sku, supplier_id)`
   - `verify_uom_and_catalog(sku, supplier_id)`
   - `check_budget(dept_id, total_amount)`
3. **Node 3 — 3-Color Decision Router (`agent.py`):**
   - **GREEN (`AUTO_PO`):** All checks pass, no open PO, `LOW` supplier risk, price variance within `±5% (Assumption)`, exact UoM match, PO value `≤ ₹2,00,000 (Assumption)`, within department budget, and Kill Switch OFF. Includes `1-Click Undo PO` (`2-hour grace window (Assumption)`).
   - **AMBER (`HUMAN_APPROVAL`):** Price spike beyond `±5% (Assumption)`, `MEDIUM`/`HIGH` supplier risk, UoM mismatch, or PO exceeds auto-approve limit. Supports `Approve`, `Reject`, and `Use SUP-B2` / `Use SUP-C2` backup supplier switching.
   - **RED (`BLOCKED`):** Duplicate open PO (`PO-8841`), over department budget, or active Kill Switch override.
4. **Drafting Layer (`agent.py`):**
   - Used **only** to phrase plain-English PO briefs and escalation alerts—never for math, duplicate detection, risk scoring, or UoM conversion.
   - Reads server-side `GEMINI_API_KEY` from `.env` (local) or Streamlit **Secrets** (`st.secrets`) cleanly without exposing API credentials or key inputs in the UI. Automatically falls back to deterministic templates if no secret is configured.
   - Includes a sidebar **LLM Temperature** slider (`0.0` default factual B2B phrasing vs. `0.7`–`1.0` drift demonstration).

## Exact 5 Scenarios (`setup_data.py` / `data/*.xlsx`)

| # | SKU | Item | Expected Decision | Key Behavior |
|---|---|---|---|---|
| 1 | `SKU-001` | Bearings | `AUTO_PO` (Green) | `Apex Bearings Co.` (`₹85,000`) + 1-click `Undo PO` |
| 2 | `SKU-002` | Steel sheets | `HUMAN_APPROVAL` (Amber) | `Bharat Steel Corp.` `+22%` spike (`₹3,05,000`) + `Use SUP-B2` |
| 3 | `SKU-003` | Packaging film | `HUMAN_APPROVAL` (Amber) | `SwiftPack Logistics` `HIGH` risk + backup `SUP-C2` |
| 4 | `SKU-004` | Gaskets | `BLOCKED` (Red) | `SealTech Gaskets` blocked by existing open `PO-8841` |
| 5 | `SKU-005` | Paint | `HUMAN_APPROVAL` (Amber) | `ChromaCoat Paints` `units` vs `drum (20L)` (`20×` risk) |

## Explicit Governance Assumptions

- Price variance auto-approve band: **`±5% (Assumption)`**
- Auto-approve PO value limit: **`≤ ₹2,00,000 (Assumption)`**
- Undo / Rollback grace window: **`2-hour grace window (Assumption)`**
- Non-Reversal Rate target: **`>98% target (Assumption)`**

## Local Setup & Run

```bash
pip install -r requirements.txt
copy .env.example .env   # Optional: add GEMINI_API_KEY locally (never commit .env)
streamlit run app.py
```

If `./data/*.xlsx` files are absent on startup, `tools.py` automatically regenerates clean baseline workbooks via `setup_data.py`.

## Deploy to Streamlit Community Cloud

1. Push this repository to GitHub (`.gitignore` already excludes `.env`, `.env.*`, `.streamlit/secrets.toml`, `__pycache__/`, and local `demo_videos/`).
2. Go to [share.streamlit.io](https://share.streamlit.io/) and click **New app**.
3. Choose your repository/branch and set **Main file path** to `app.py`.
4. *(Optional for live AI drafting)* Open **Advanced settings → Secrets** and add:
   ```toml
   GEMINI_API_KEY = "your_gemini_api_key_here"
   ```
   *(If omitted, the app runs seamlessly using deterministic templates without crashing or showing key prompts.)*
5. Click **Deploy**.
