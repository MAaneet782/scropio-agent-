# Scorpio Auto-PO Control Tower

A **B2B procurement governance prototype** — an autonomous buy-side Procurement AI Agent orchestrated by **LangGraph (`StateGraph`)**, backed by a **4-file Excel mini-ERP** (`data/*.xlsx`), a deterministic Kill Switch gate, and optional server-side LLM phrasing.

Scorpio monitors low-stock SKUs and routes Purchase Order (PO) decisions through a **compiled LangGraph `StateGraph` (`MemorySaver` checkpointing + `interrupt()` HITL loop)** enforcing deterministic safety rules before any AI note is generated.

## LangGraph Architecture (`agent.py` + `tools.py`)

```text
START
  │
  ▼
[kill_switch_gate] ──(PAUSED)───────────────────────────────────┐
  │ (ACTIVE)                                                    │
  ▼                                                             │
[excel_erp_checks]  (6 LangGraph @tool wrappers reading Excel)  │
  │                                                             │
  ▼                                                             │
[traffic_light_router]  (Green / Amber / Red rules)             │
  │                                                             ▼
  ├──(GREEN / RED / NO_ACTION)──────────────────────────▶ [ai_drafting] ──▶ END
  │                                                             ▲
  └──(AMBER: HUMAN_APPROVAL)──▶ [human_approval_gate] ──────────┘
                                    │   (interrupt() checkpoint)
                                    └──(Use SUP-B2 / SUP-C2)──▶ loops back to excel_erp_checks
```

1. **Node 1 — `kill_switch_gate` (pure Python outside LLM):** Enforces Global Kill Switch and per-category pauses (`PAUSED_BY_KILL_SWITCH`), skipping downstream ERP/LLM work immediately via conditional routing.
2. **Node 2 — `excel_erp_checks` (`@tool` wrappers over `tools.py`):** Thread-locked, atomic Excel readers (`pandas` + `openpyxl`) executing `check_inventory`, `check_open_pos`, `check_supplier_risk`, `get_price_history`, `verify_uom_and_catalog`, and `check_budget`.
3. **Node 3 — `traffic_light_router`:** Deterministic Green (`AUTO_PO`), Amber (`HUMAN_APPROVAL`), Red (`BLOCKED`), or `NO_ACTION` classification.
4. **Node 4 — `ai_drafting`:** Phrases plain-English buyer alerts using `GEMINI_API_KEY` (`.env` locally or Streamlit `Secrets`) with clean deterministic template fallback when no secret is set.
5. **Node 5 — `human_approval_gate` (`interrupt()` + `Command(resume=...)`):** Pauses Amber items on per-SKU checkpoints; clicking **`Approve`** / **`Reject`** finishes the thread cleanly, while clicking **`Use SUP-B2` / `Use SUP-C2`** switches vendors in Excel and loops back to `excel_erp_checks` automatically.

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
python test_cli.py       # Prints LangGraph Mermaid diagram + runs HITL & Kill Switch tests
streamlit run app.py
```

## Deploy to Streamlit Community Cloud

1. Push this repository to GitHub (`.gitignore` excludes `.env`, `.env.*`, `.streamlit/secrets.toml`, `__pycache__/`, and local media).
2. Go to [share.streamlit.io](https://share.streamlit.io/) and click **New app**.
3. Select your repository/branch and set **Main file path** to `app.py`.
4. *(Optional)* Under **Advanced settings → Secrets**, add:
   ```toml
   GEMINI_API_KEY = "your_gemini_api_key_here"
   ```
5. Click **Deploy**.
