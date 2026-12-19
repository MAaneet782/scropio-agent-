"""Diagnostic test for SKU-005 (Paint) temperature=0.0 vs 1.0 behavior."""

from __future__ import annotations

import json
import os

from dotenv import load_dotenv
from google import genai
from google.genai import types

from agent import GEMINI_MODEL, evaluate_sku
from tools import (
    check_budget,
    check_inventory,
    check_open_pos,
    check_supplier_risk,
    get_price_history,
    verify_uom_and_catalog,
)

load_dotenv(override=False)


def build_paint_trace() -> tuple[dict, str]:
    sku = "SKU-005"
    inv = check_inventory(sku)
    sup_id = inv["default_supplier_id"]
    open_pos = check_open_pos(sku)
    risk = check_supplier_risk(sup_id)
    price = get_price_history(sku, sup_id)
    uom = verify_uom_and_catalog(sku, sup_id)
    budget = check_budget(inv["dept_id"], price.get("total_quoted_amount", 0.0))
    trace = {
        "check_inventory": inv,
        "check_open_pos": open_pos,
        "check_supplier_risk": risk,
        "get_price_history": price,
        "verify_uom_and_catalog": uom,
        "check_budget": budget,
    }
    reason = f"UoM mismatch ({uom['system_uom']} vs {uom['supplier_uom']})"
    return trace, reason


def test_direct_model(model_name: str, trace: dict, reason: str) -> None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    print("=" * 88)
    print(f"DIRECT GEMINI TEST | model={model_name} | key_loaded={bool(api_key)}")
    print("=" * 88)
    if not api_key:
        print("No GEMINI_API_KEY found in .env — skipping live call.")
        return

    client = genai.Client(api_key=api_key)
    total_amt = trace.get("get_price_history", {}).get("total_quoted_amount", 0.0)
    prompt = (
        "You are Scorpio, an enterprise B2B procurement assistant. "
        "Write 1–2 plain-text sentences (no markdown, no prefix label) as a procurement "
        "escalation note for the buyer based on these verified tool facts. "
        f"Keep all numbers accurate (total quoted: ₹{float(total_amt):,.0f}).\n\n"
        f"Item: Paint\nDecision: HUMAN_APPROVAL\nReason: {reason}\n"
        f"Verified trace:\n{json.dumps(trace, default=str)}"
    )

    for temp in (0.0, 1.0):
        print(f"\n--- temperature = {temp} ---")
        for run_idx in range(1, 4):
            try:
                cfg: dict = {"temperature": float(temp), "max_output_tokens": 140}
                if temp == 0.0:
                    cfg["seed"] = 42
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(**cfg),
                )
                txt = (resp.text or "").strip().replace("\n", " ")
                print(f"  [GEMINI_LIVE] Run {run_idx}: {txt}")
            except Exception as exc:
                print(f"  [FALLBACK/ERR] Run {run_idx}: {type(exc).__name__}: {str(exc)[:180]}")
                break


def test_agent_side_by_side() -> None:
    print("\n" + "=" * 88)
    print(f"SIDE-BY-SIDE SKU-005 (PAINT) VIA AGENT.EVALUATE_SKU | model={GEMINI_MODEL}")
    print("=" * 88)
    outputs_0 = []
    outputs_1 = []
    for i in range(1, 4):
        r0 = evaluate_sku("SKU-005", temperature=0.0)
        r1 = evaluate_sku("SKU-005", temperature=1.0)
        s0 = r0["tool_trace"]["llm_drafting"]["source"]
        s1 = r1["tool_trace"]["llm_drafting"]["source"]
        outputs_0.append(r0["note"])
        outputs_1.append(r1["note"])
        print(f"\nRun {i}:")
        print(f"  temp=0.0 [{s0}]: {r0['note']}")
        print(f"  temp=1.0 [{s1}]: {r1['note']}")

    print("\nSummary:")
    print(f"  Unique outputs at temp=0.0: {len(set(outputs_0))} / 3")
    print(f"  Unique outputs at temp=1.0: {len(set(outputs_1))} / 3")


if __name__ == "__main__":
    paint_trace, paint_reason = build_paint_trace()
    test_direct_model("gemini-2.5-flash", paint_trace, paint_reason)
    test_agent_side_by_side()
