"""Quick Phase 1 CLI verification script for Scorpio Auto-PO Control Tower."""

from __future__ import annotations

import json

from agent import run_all_scenarios


def main() -> None:
    print("=" * 80)
    print("SCORPIO AUTO-PO CONTROL TOWER — PHASE 1 CLI VERIFICATION (KILL SWITCH OFF)")
    print("=" * 80)

    results = run_all_scenarios(global_kill_switch=False, paused_categories=set(), temperature=0.0)
    for res in results:
        print(f"\n[Scenario {res['scenario_id']}] {res['scenario_title']} ({res['sku']})")
        print(f"  Decision : {res['decision']} ({res['color']}) | Status: {res['status']}")
        print(f"  PO ID    : {res['po_id']} | Amount: ₹{res['total_amount_inr']:,.2f}")
        print(f"  Passed   : {res['checks_passed']}")
        print(f"  Failed   : {res['checks_failed']}")
        print(f"  Reason   : {res['reason']}")
        print(f"  Note     : {res['note']}")
        print("  Tool Trace:")
        print(json.dumps(res["tool_trace"], indent=2))

    print("\n" + "=" * 80)
    print("KILL SWITCH VERIFICATION (GLOBAL KILL SWITCH ON)")
    print("=" * 80)
    ks_results = run_all_scenarios(global_kill_switch=True, paused_categories=set(), temperature=0.0)
    for res in ks_results:
        print(
            f"  [Scenario {res['scenario_id']}] {res['sku']} -> "
            f"{res['decision']} | {res['status']}"
        )


if __name__ == "__main__":
    main()

