"""CLI verification script for Scorpio Auto-PO LangGraph StateGraph + Excel tools."""

from __future__ import annotations

import json

from agent import get_graph_mermaid, resume_hitl_decision, run_all_scenarios
from tools import reset_erp_baseline


def main() -> None:
    reset_erp_baseline()
    print("=" * 80)
    print("SCORPIO AUTO-PO — LANGGRAPH STATEGRAPH MERMAID DEFINITION")
    print("=" * 80)
    print(get_graph_mermaid())

    print("=" * 80)
    print("RUN ALL 5 SCENARIOS (KILL SWITCH OFF · HITL CHECKPOINTS ENABLED)")
    print("=" * 80)
    results = run_all_scenarios(global_pause=False, paused_categories=set(), temperature=0.0, enable_hitl=True)
    for res in results:
        print(f"\n[{res['sku']}] {res['item_name']} -> {res['decision']} ({res['color']}) | {res['po_status']}")
        print(f"  Thread ID : {res['thread_id']} | Interrupted: {res['hitl_interrupted']}")
        print(f"  Graph Path: {res['graph_path']}")
        print(f"  Reason    : {res['reason']}")
        print(f"  Note      : {res['note']}")

    # Demonstrate checkpointed HITL loop-back on SKU-003 -> SUP-C2
    pkg = next(r for r in results if r["sku"] == "SKU-003")
    resumed = resume_hitl_decision(pkg["thread_id"], action="use_backup", backup_supplier_id="SUP-C2")
    print("\n" + "=" * 80)
    print("HITL RESUME LOOP-BACK (SKU-003 -> SUP-C2)")
    print("=" * 80)
    print(json.dumps({"decision": resumed["decision"], "supplier": resumed["supplier_id"], "graph_path": resumed["graph_path"]}, indent=2))

    print("\n" + "=" * 80)
    print("KILL SWITCH GATE EARLY-EXIT CHECK (GLOBAL KILL SWITCH ON)")
    print("=" * 80)
    ks_results = run_all_scenarios(global_pause=True, paused_categories=set(), temperature=0.0)
    for res in ks_results:
        print(f"  [{res['sku']}] -> {res['decision']} | path={res['graph_path']}")

    reset_erp_baseline()


if __name__ == "__main__":
    main()
