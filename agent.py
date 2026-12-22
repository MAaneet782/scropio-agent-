"""Scorpio Auto-PO Agent powered by LangGraph StateGraph + deterministic Excel ERP checks."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from typing import Any, Iterable, TypedDict
import uuid

from dotenv import load_dotenv
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from tools import (
    check_budget,
    check_inventory,
    check_open_pos,
    check_supplier_risk,
    get_price_history,
    list_inventory,
    switch_to_backup_supplier,
    verify_uom_and_catalog,
)

load_dotenv(override=False)

GEMINI_MODEL = "gemini-3.5-flash-lite"


# ---------------------------------------------------------------------------
# LangChain / LangGraph @tool wrappers for the deterministic Excel ERP checks
# ---------------------------------------------------------------------------
@tool("check_inventory")
def tool_check_inventory(sku: str) -> dict[str, Any]:
    """Read current stock, reorder level, order_qty, and system_uom for SKU from inventory.xlsx."""
    return check_inventory(sku)


@tool("check_open_pos")
def tool_check_open_pos(sku: str) -> dict[str, Any]:
    """Check open_pos_and_budget.xlsx for any existing OPEN purchase order on SKU."""
    return check_open_pos(sku)


@tool("check_supplier_risk")
def tool_check_supplier_risk(supplier_id: str) -> dict[str, Any]:
    """Fetch supplier risk flag (LOW/MEDIUM/HIGH), notes, and backup vendor from Excel."""
    return check_supplier_risk(supplier_id)


@tool("get_price_history")
def tool_get_price_history(sku: str, supplier_id: str) -> dict[str, Any]:
    """Compare quoted unit price vs last order price in Excel and flag > ±5% variance."""
    return get_price_history(sku, supplier_id)


@tool("verify_uom_and_catalog")
def tool_verify_uom_and_catalog(sku: str, supplier_id: str) -> dict[str, Any]:
    """Compare ERP system_uom against supplier_uom and pack multipliers."""
    return verify_uom_and_catalog(sku, supplier_id)


@tool("check_budget")
def tool_check_budget(dept_id: str, total_amount: float) -> dict[str, Any]:
    """Verify PO amount against remaining department budget and ₹2,00,000 auto-PO limit."""
    return check_budget(dept_id, total_amount)


SCORPIO_TOOLS = [
    tool_check_inventory,
    tool_check_open_pos,
    tool_check_supplier_risk,
    tool_get_price_history,
    tool_verify_uom_and_catalog,
    tool_check_budget,
]


# ---------------------------------------------------------------------------
# Secret Resolution & Gemini Drafting Layer (Drafting ONLY — Zero Logic/Math)
# ---------------------------------------------------------------------------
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


# ---------------------------------------------------------------------------
# LangGraph State & Nodes
# ---------------------------------------------------------------------------
class ScorpioState(TypedDict, total=False):
    sku: str
    global_pause: bool
    paused_categories: list[str]
    temperature: float
    api_key_override: str | None
    enable_hitl: bool
    thread_id: str
    timestamp: str
    inv: dict[str, Any]
    item_name: str
    category: str
    supplier_id: str
    dept_id: str
    order_qty: int
    system_uom: str
    backup_supplier_id: str
    decision: str
    color: str
    po_status: str
    reason: str
    total_amount: float
    note: str
    note_source: str
    tool_trace: dict[str, Any]
    graph_path: list[str]
    _hitl_next: str


def _node_kill_switch_gate(state: ScorpioState) -> ScorpioState:
    """Node 1: Deterministic Kill Switch gate sitting completely outside the LLM."""
    sku = state["sku"]
    inv = tool_check_inventory.invoke({"sku": sku})
    if not inv.get("found"):
        raise ValueError(f"Unknown SKU in Excel: {sku}")

    ts = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    item_name = inv["item_name"]
    category = inv["category"]
    paused_set = set(state.get("paused_categories") or [])
    path = list(state.get("graph_path") or []) + ["kill_switch_gate"]

    updates: ScorpioState = {
        "timestamp": ts,
        "inv": inv,
        "item_name": item_name,
        "category": category,
        "supplier_id": inv["default_supplier_id"],
        "dept_id": inv["dept_id"],
        "order_qty": inv["order_qty"],
        "system_uom": inv["system_uom"],
        "backup_supplier_id": "",
        "graph_path": path,
    }

    if state.get("global_pause") or category in paused_set:
        scope = "Global Kill Switch" if state.get("global_pause") else f"Category pause ({category})"
        updates.update(
            {
                "decision": "PAUSED_BY_KILL_SWITCH",
                "color": "RED",
                "po_status": "PAUSED_BY_KILL_SWITCH",
                "reason": f"{scope} is ON",
                "total_amount": 0.0,
                "tool_trace": {"kill_switch": {"allowed": False, "scope": scope}},
            }
        )
    else:
        updates.update(
            {
                "decision": "",
                "color": "",
                "po_status": "",
                "reason": "",
                "total_amount": 0.0,
                "tool_trace": {},
            }
        )
    return updates


def _route_after_kill_switch(state: ScorpioState) -> str:
    if state.get("decision") == "PAUSED_BY_KILL_SWITCH":
        return "ai_drafting"
    return "excel_erp_checks"


def _node_excel_erp_checks(state: ScorpioState) -> ScorpioState:
    """Node 2: Execute all 5+1 deterministic Excel ERP checks via LangGraph @tool wrappers."""
    sku = state["sku"]
    inv = tool_check_inventory.invoke({"sku": sku})
    supplier_id = inv["default_supplier_id"]

    open_pos = tool_check_open_pos.invoke({"sku": sku})
    risk = tool_check_supplier_risk.invoke({"supplier_id": supplier_id})
    price = tool_get_price_history.invoke({"sku": sku, "supplier_id": supplier_id})
    uom = tool_verify_uom_and_catalog.invoke({"sku": sku, "supplier_id": supplier_id})
    budget = tool_check_budget.invoke(
        {"dept_id": inv["dept_id"], "total_amount": float(price.get("total_quoted_amount", 0.0))}
    )

    trace = {
        "check_inventory": inv,
        "check_open_pos": open_pos,
        "check_supplier_risk": risk,
        "get_price_history": price,
        "verify_uom_and_catalog": uom,
        "check_budget": budget,
    }
    path = list(state.get("graph_path") or []) + ["excel_erp_checks"]

    return {
        "inv": inv,
        "item_name": inv["item_name"],
        "category": inv["category"],
        "supplier_id": supplier_id,
        "dept_id": inv["dept_id"],
        "order_qty": inv["order_qty"],
        "system_uom": inv["system_uom"],
        "backup_supplier_id": risk.get("backup_supplier_id", ""),
        "tool_trace": trace,
        "graph_path": path,
    }


def _node_traffic_light_router(state: ScorpioState) -> ScorpioState:
    """Node 3: Pure deterministic Green / Amber / Red routing rules."""
    trace = dict(state.get("tool_trace") or {})
    inv = trace["check_inventory"]
    open_pos = trace["check_open_pos"]
    risk = trace["check_supplier_risk"]
    price = trace["get_price_history"]
    uom = trace["verify_uom_and_catalog"]
    budget = trace["check_budget"]

    reasons: list[str] = []
    if not inv["needs_reorder"]:
        decision = "NO_ACTION"
        color = "SLATE"
        po_status = "STOCK_SUFFICIENT"
        reasons.append(f"Stock {inv['current_stock']} >= reorder level {inv['reorder_level']}")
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
    total_amount = 0.0 if decision == "NO_ACTION" else float(price.get("total_quoted_amount", 0.0))
    path = list(state.get("graph_path") or []) + ["traffic_light_router"]

    return {
        "decision": decision,
        "color": color,
        "po_status": po_status,
        "reason": reason_text,
        "total_amount": total_amount,
        "graph_path": path,
    }


def _node_ai_drafting(state: ScorpioState) -> ScorpioState:
    """Node 4: LLM phrasing layer ONLY (never computes math, risk, or thresholds)."""
    trace = dict(state.get("tool_trace") or {})
    note, note_source, draft_meta = _draft_with_gemini(
        item_name=state["item_name"],
        decision=state["decision"],
        reason=state["reason"],
        trace=trace,
        temperature=float(state.get("temperature", 0.0)),
        api_key_override=state.get("api_key_override"),
    )
    path = list(state.get("graph_path") or []) + ["ai_drafting"]
    trace["llm_drafting"] = draft_meta
    trace["langgraph"] = {
        "framework": "langgraph",
        "thread_id": state.get("thread_id", ""),
        "nodes_executed": path,
        "checkpoint_status": (
            "INTERRUPTED_FOR_HITL"
            if (state.get("enable_hitl") and state.get("decision") == "HUMAN_APPROVAL")
            else "COMPLETED"
        ),
    }

    return {
        "note": note,
        "note_source": note_source,
        "tool_trace": trace,
        "graph_path": path,
    }


def _route_after_draft(state: ScorpioState) -> str:
    if state.get("enable_hitl") and state.get("decision") == "HUMAN_APPROVAL":
        return "human_approval_gate"
    return "done"


def _node_human_approval_gate(state: ScorpioState) -> ScorpioState:
    """Node 5: True LangGraph HITL interrupt checkpoint + backup vendor loop-back."""
    resume_payload = interrupt(
        {
            "sku": state["sku"],
            "item_name": state["item_name"],
            "decision": state["decision"],
            "reason": state["reason"],
            "backup_supplier_id": state.get("backup_supplier_id", ""),
        }
    )
    payload = resume_payload if isinstance(resume_payload, dict) else {}
    action = str(payload.get("action", "")).lower().strip()
    path = list(state.get("graph_path") or [])

    if action == "use_backup":
        backup_id = str(payload.get("backup_supplier_id") or state.get("backup_supplier_id") or "").strip()
        if backup_id:
            switch_to_backup_supplier(state["sku"], backup_id)
        return {
            "timestamp": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            "graph_path": path + ["human_approval_gate:use_backup"],
            "_hitl_next": "loop_excel",
        }

    new_status = "APPROVED" if action == "approve" else "REJECTED"
    step_lbl = "human_approval_gate:approve" if action == "approve" else "human_approval_gate:reject"
    new_path = path + [step_lbl]
    trace = dict(state.get("tool_trace") or {})
    lg_meta = dict(trace.get("langgraph") or {})
    lg_meta["nodes_executed"] = new_path
    lg_meta["checkpoint_status"] = f"RESUMED_{new_status}"
    trace["langgraph"] = lg_meta

    return {
        "po_status": new_status,
        "tool_trace": trace,
        "graph_path": new_path,
        "_hitl_next": "done",
    }


def _route_after_hitl(state: ScorpioState) -> str:
    if state.get("_hitl_next") == "loop_excel":
        return "excel_erp_checks"
    return "done"


def build_scorpio_graph(checkpointer: Any | None = None):
    """Build and compile the Scorpio Auto-PO LangGraph StateGraph."""
    builder = StateGraph(ScorpioState)
    builder.add_node("kill_switch_gate", _node_kill_switch_gate)
    builder.add_node("excel_erp_checks", _node_excel_erp_checks)
    builder.add_node("traffic_light_router", _node_traffic_light_router)
    builder.add_node("ai_drafting", _node_ai_drafting)
    builder.add_node("human_approval_gate", _node_human_approval_gate)

    builder.add_edge(START, "kill_switch_gate")
    builder.add_conditional_edges(
        "kill_switch_gate",
        _route_after_kill_switch,
        {"ai_drafting": "ai_drafting", "excel_erp_checks": "excel_erp_checks"},
    )
    builder.add_edge("excel_erp_checks", "traffic_light_router")
    builder.add_edge("traffic_light_router", "ai_drafting")
    builder.add_conditional_edges(
        "ai_drafting",
        _route_after_draft,
        {"human_approval_gate": "human_approval_gate", "done": END},
    )
    builder.add_conditional_edges(
        "human_approval_gate",
        _route_after_hitl,
        {"excel_erp_checks": "excel_erp_checks", "done": END},
    )
    return builder.compile(checkpointer=checkpointer)


CHECKPOINTER = MemorySaver()
SCORPIO_GRAPH = build_scorpio_graph(checkpointer=CHECKPOINTER)


def get_graph_mermaid() -> str:
    """Return Mermaid definition of the live compiled LangGraph workflow."""
    return SCORPIO_GRAPH.get_graph().draw_mermaid()


def _state_to_result(out: ScorpioState, temperature: float) -> dict[str, Any]:
    return {
        "timestamp": out["timestamp"],
        "sku": out["sku"],
        "item_name": out["item_name"],
        "category": out["category"],
        "supplier_id": out["supplier_id"],
        "dept_id": out["dept_id"],
        "order_qty": out["order_qty"],
        "system_uom": out["system_uom"],
        "backup_supplier_id": out.get("backup_supplier_id", ""),
        "decision": out["decision"],
        "color": out["color"],
        "po_status": out["po_status"],
        "reason": out["reason"],
        "note": out["note"],
        "note_source": out["note_source"],
        "llm_temp": round(float(temperature), 2),
        "total_amount": float(out.get("total_amount", 0.0)),
        "tool_trace": out.get("tool_trace", {}),
        "thread_id": out.get("thread_id", ""),
        "graph_path": out.get("graph_path", []),
        "hitl_interrupted": "__interrupt__" in out,
    }


def evaluate_sku(
    sku: str,
    global_pause: bool = False,
    paused_categories: Iterable[str] | None = None,
    temperature: float = 0.0,
    api_key_override: str | None = None,
    *,
    enable_hitl: bool = False,
    thread_id: str | None = None,
) -> dict[str, Any]:
    """Run Node 1 -> Node 2 -> Node 3 -> Node 4 (and optional HITL interrupt) via LangGraph."""
    tid = thread_id or f"scorpio-{sku}-{uuid.uuid4().hex[:8]}"
    initial: ScorpioState = {
        "sku": sku,
        "global_pause": bool(global_pause),
        "paused_categories": list(paused_categories or []),
        "temperature": float(temperature),
        "api_key_override": api_key_override,
        "enable_hitl": bool(enable_hitl),
        "thread_id": tid,
        "graph_path": [],
    }
    out = SCORPIO_GRAPH.invoke(initial, config={"configurable": {"thread_id": tid}})
    return _state_to_result(out, temperature=float(temperature))


def resume_hitl_decision(
    thread_id: str,
    action: str,
    *,
    backup_supplier_id: str = "",
    temperature: float = 0.0,
) -> dict[str, Any] | None:
    """Resume an interrupted LangGraph HITL thread for Approve / Reject / Use Backup."""
    if not thread_id:
        return None
    config = {"configurable": {"thread_id": thread_id}}
    snap = SCORPIO_GRAPH.get_state(config)
    if not snap or not snap.next:
        return None
    out = SCORPIO_GRAPH.invoke(
        Command(
            resume={
                "action": action,
                "backup_supplier_id": backup_supplier_id,
            }
        ),
        config=config,
    )
    return _state_to_result(out, temperature=float(temperature))


def run_all_scenarios(
    global_pause: bool = False,
    paused_categories: Iterable[str] | None = None,
    temperature: float = 0.0,
    api_key_override: str | None = None,
    *,
    enable_hitl: bool = False,
) -> list[dict[str, Any]]:
    skus = [row["sku"] for row in list_inventory()]
    return [
        evaluate_sku(
            sku=sku,
            global_pause=global_pause,
            paused_categories=paused_categories,
            temperature=temperature,
            api_key_override=api_key_override,
            enable_hitl=enable_hitl,
        )
        for sku in skus
    ]
