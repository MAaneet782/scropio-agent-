"""Scorpio Auto-PO Agent: Kill Switch gate, Excel tool runner, and Gemini drafting."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Iterable

from dotenv import load_dotenv

from tools import (
    check_budget,
    check_inventory,
    check_open_pos,
    check_supplier_risk,
    get_price_history,
    list_inventory,
    verify_uom_and_catalog,
)

load_dotenv(override=False)

GEMINI_MODEL = "gemini-3.5-flash-lite"


def _read_streamlit_secret(key_name: str) -> str:
    """Safely read a deployment secret from Streamlit Secrets when running inside Streamlit."""
    try:
        import streamlit as st

        val = st.secrets.get(key_name, "")
        if isinstance(val, str) and val.strip():
            return val.strip()
        nested = st.secrets.get("gemini", {})
        if isinstance(nested, dict):
            nval = nested.get("api_key", "")
            if isinstance(nval, str) and nval.strip():
                return nval.strip()
    except Exception:
        pass
    return ""


def _resolve_gemini_key(api_key_override: str | None = None) -> str:
    if api_key_override and api_key_override.strip():
        return api_key_override.strip()
    env_val = os.getenv("GEMINI_API_KEY", "").strip()
    if env_val:
        return env_val
    return _read_streamlit_secret("GEMINI_API_KEY")


def has_env_gemini_key() -> bool:
    return bool(_resolve_gemini_key())


def _fallback_note(
    item_name: str,
    decision: str,
    reason: str,
    trace: dict[str, Any],
    temperature: float,
) -> str:
    high_temp = temperature >= 0.5
    if decision == "NO_ACTION":
        return f"No PO needed for {item_name}: stock is already above reorder threshold."
    if decision == "PAUSED_BY_KILL_SWITCH":
        return (
            f"Holding {item_name} for now because the pause switch is flipped on."
            if high_temp
            else f"{item_name} halted: Kill Switch active, no PO created."
        )
    if decision == "AUTO_PO":
        price = trace.get("get_price_history", {})
        inv = trace.get("check_inventory", {})
        total = price.get("total_quoted_amount", 0)
        qty = inv.get("order_qty", 0)
        uom = inv.get("system_uom", "units")
        if high_temp:
            return f"Looks great! Placed an order for {qty} {uom} of {item_name} around ₹{total:,.0f}."
        return f"Auto-PO placed: {qty} {uom} of {item_name} at ₹{total:,.0f} (all checks passed)."
    if decision == "BLOCKED":
        open_pos = trace.get("check_open_pos", {}).get("open_pos", [])
        po_id = open_pos[0].get("po_id", "OPEN") if open_pos else "open PO"
        if high_temp:
            return f"Whoa, {po_id} is already open for {item_name}, skipping this one!"
        return f"Blocked: duplicate open {po_id} exists for {item_name}."
    # HUMAN_APPROVAL
    if "variance" in reason.lower() or "price" in reason.lower():
        pct = trace.get("get_price_history", {}).get("price_variance_pct", 0)
        if high_temp:
            return f"{item_name} jumped +{pct:g}%—maybe market noise? Check before buying."
        return f"Review {item_name}: quoted price +{pct:g}% vs last order (exceeds ±5% Assumption)."
    if "high" in reason.lower() or "risk" in reason.lower():
        if high_temp:
            return f"{item_name} vendor has been late lately; consider trying a backup."
        return f"Review {item_name}: supplier flagged HIGH risk for late deliveries."
    if "uom" in reason.lower():
        if high_temp:
            return f"{item_name} units look confusing (units vs 20L drum). Please pick one."
        return f"Review {item_name}: UoM mismatch (units vs drum 20L); confirm quantity."
    return f"Review {item_name}: {reason}"


def _draft_with_gemini(
    item_name: str,
    decision: str,
    reason: str,
    trace: dict[str, Any],
    temperature: float,
    api_key_override: str | None = None,
) -> tuple[str, str, dict[str, Any]]:
    api_key = _resolve_gemini_key(api_key_override)
    if not api_key:
        meta = {
            "source": "FALLBACK",
            "temperature": round(float(temperature), 2),
            "detail": "Drafted via deterministic template",
        }
        return (
            _fallback_note(item_name, decision, reason, trace, temperature),
            "Deterministic template",
            meta,
        )

    last_err = ""
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key)
        total_amt = trace.get("get_price_history", {}).get("total_quoted_amount", 0.0)
        prompt = (
            "You are Scorpio, an enterprise B2B procurement assistant. "
            "Write 1–2 plain-text sentences (no markdown, no prefix label) as a procurement "
            "escalation note for the buyer based on these verified tool facts. "
            f"Keep all numbers accurate (total quoted: ₹{float(total_amt):,.0f}).\n\n"
            f"Item: {item_name}\nDecision: {decision}\nReason: {reason}\n"
            f"Verified trace:\n{json.dumps(trace, default=str)}"
        )
        cfg_kwargs: dict[str, Any] = {
            "temperature": float(temperature),
            "max_output_tokens": 140,
        }
        if float(temperature) == 0.0:
            cfg_kwargs["seed"] = 42

        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(**cfg_kwargs),
        )
        text = (response.text or "").strip().replace("\n", " ")
        if text:
            meta = {
                "source": "GEMINI_LIVE",
                "temperature": round(float(temperature), 2),
            }
            return text, "Scorpio AI · Live", meta
        last_err = "EmptyResponse"
    except Exception as exc:
        last_err = type(exc).__name__

    meta = {
        "source": "FALLBACK",
        "temperature": round(float(temperature), 2),
        "detail": f"Template fallback ({last_err})",
    }
    return (
        _fallback_note(item_name, decision, reason, trace, temperature),
        "Deterministic template",
        meta,
    )


def evaluate_sku(
    sku: str,
    global_pause: bool = False,
    paused_categories: Iterable[str] | None = None,
    temperature: float = 0.0,
    api_key_override: str | None = None,
) -> dict[str, Any]:
    """Run Node 1 (Kill Switch) -> Node 2 (Excel tools) -> Node 3 (Gate) -> Node 4 (Gemini)."""
    paused_set = set(paused_categories or [])
    inv = check_inventory(sku)
    if not inv.get("found"):
        raise ValueError(f"Unknown SKU in Excel: {sku}")

    ts = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    item_name = inv["item_name"]
    category = inv["category"]

    # Node 1: Kill Switch Gate (pure code, before PO logic)
    if global_pause or category in paused_set:
        scope = "Global Kill Switch" if global_pause else f"Category pause ({category})"
        reason = f"{scope} is ON"
        trace = {"kill_switch": {"allowed": False, "scope": scope}}
        note, note_source, draft_meta = _draft_with_gemini(
            item_name=item_name,
            decision="PAUSED_BY_KILL_SWITCH",
            reason=reason,
            trace=trace,
            temperature=temperature,
            api_key_override=api_key_override,
        )
        trace["llm_drafting"] = draft_meta
        return {
            "timestamp": ts,
            "sku": sku,
            "item_name": item_name,
            "category": category,
            "supplier_id": inv["default_supplier_id"],
            "dept_id": inv["dept_id"],
            "order_qty": inv["order_qty"],
            "system_uom": inv["system_uom"],
            "backup_supplier_id": "",
            "decision": "PAUSED_BY_KILL_SWITCH",
            "color": "RED",
            "po_status": "PAUSED_BY_KILL_SWITCH",
            "reason": reason,
            "note": note,
            "note_source": note_source,
            "llm_temp": round(float(temperature), 2),
            "total_amount": 0.0,
            "tool_trace": trace,
        }

    # Node 2: 5 Deterministic Excel Tools (+ budget check)
    supplier_id = inv["default_supplier_id"]
    open_pos = check_open_pos(sku)
    risk = check_supplier_risk(supplier_id)
    price = get_price_history(sku, supplier_id)
    uom = verify_uom_and_catalog(sku, supplier_id)
    budget = check_budget(inv["dept_id"], price.get("total_quoted_amount", 0.0))

    trace = {
        "check_inventory": inv,
        "check_open_pos": open_pos,
        "check_supplier_risk": risk,
        "get_price_history": price,
        "verify_uom_and_catalog": uom,
        "check_budget": budget,
    }

    # Node 3: Traffic-Light Decision Gate (pure deterministic rules)
    reasons: list[str] = []
    if not inv["needs_reorder"]:
        decision = "NO_ACTION"
        color = "SLATE"
        po_status = "STOCK_SUFFICIENT"
        reasons.append(
            f"Stock {inv['current_stock']} >= reorder level {inv['reorder_level']}"
        )
    elif open_pos["has_open_po"]:
        po = open_pos["open_pos"][0]
        decision = "BLOCKED"
        color = "RED"
        po_status = "DUPLICATE_BLOCKED"
        reasons.append(f"Duplicate {po['po_id']} open ({po['created_at']})")
    elif not budget["within_budget"]:
        decision = "BLOCKED"
        color = "RED"
        po_status = "OVER_BUDGET_BLOCKED"
        reasons.append("Over department budget")
    else:
        if price.get("price_spike_flag"):
            pct = price["price_variance_pct"]
            reasons.append(f"Price spike {pct:+.0f}% (> ±5% Assumption)")
        if risk["risk_flag"] in ("MEDIUM", "HIGH"):
            reasons.append(f"Supplier {risk['risk_flag']} risk")
        if not uom["uom_match"]:
            reasons.append(f"UoM mismatch ({uom['system_uom']} vs {uom['supplier_uom']})")
        if not budget["within_auto_limit"]:
            reasons.append(f"Exceeds ₹{budget['auto_po_limit']:,.0f} limit (Assumption)")

        if reasons:
            decision = "HUMAN_APPROVAL"
            color = "AMBER"
            po_status = "PENDING_APPROVAL"
        else:
            decision = "AUTO_PO"
            color = "GREEN"
            po_status = "AUTO_ORDERED"
            reasons.append("All 5 Excel checks passed")

    reason_text = " · ".join(reasons)

    # Node 4: Gemini Drafting Layer ONLY
    note, note_source, draft_meta = _draft_with_gemini(
        item_name=item_name,
        decision=decision,
        reason=reason_text,
        trace=trace,
        temperature=temperature,
        api_key_override=api_key_override,
    )
    trace["llm_drafting"] = draft_meta

    return {
        "timestamp": ts,
        "sku": sku,
        "item_name": item_name,
        "category": category,
        "supplier_id": supplier_id,
        "dept_id": inv["dept_id"],
        "order_qty": inv["order_qty"],
        "system_uom": inv["system_uom"],
        "backup_supplier_id": risk.get("backup_supplier_id", ""),
        "decision": decision,
        "color": color,
        "po_status": po_status,
        "reason": reason_text,
        "note": note,
        "note_source": note_source,
        "llm_temp": round(float(temperature), 2),
        "total_amount": (
            0.0 if decision == "NO_ACTION" else float(price.get("total_quoted_amount", 0.0))
        ),
        "tool_trace": trace,
    }


def run_all_scenarios(
    global_pause: bool = False,
    paused_categories: Iterable[str] | None = None,
    temperature: float = 0.0,
    api_key_override: str | None = None,
) -> list[dict[str, Any]]:
    skus = [row["sku"] for row in list_inventory()]
    return [
        evaluate_sku(
            sku=sku,
            global_pause=global_pause,
            paused_categories=paused_categories,
            temperature=temperature,
            api_key_override=api_key_override,
        )
        for sku in skus
    ]
