"""Deterministic procurement tools backed by 4 Excel files inside ./data/.

Zero hardcoded scenario outcomes: every check reads directly from Excel via
pandas.read_excel(), and stateful PO / simulation updates persist atomically
under a process-wide lock so concurrent Streamlit sessions never corrupt .xlsx ZIPs.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile
import threading
from typing import Any
import zipfile

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"
INVENTORY_FILE = DATA_DIR / "inventory.xlsx"
SUPPLIERS_FILE = DATA_DIR / "suppliers_and_catalog.xlsx"
OPEN_POS_BUDGET_FILE = DATA_DIR / "open_pos_and_budget.xlsx"
AUDIT_LOG_FILE = DATA_DIR / "audit_log.xlsx"

PRICE_VARIANCE_LIMIT_PCT = 5.0  # ±5% (Assumption)
AUTO_PO_LIMIT_FALLBACK = 200000.0  # ₹2,00,000 (Assumption)
AUDIT_COLUMNS = [
    "timestamp",
    "sku",
    "item_name",
    "decision",
    "reason",
    "llm_temp",
    "po_status",
]

_EXCEL_LOCK = threading.RLock()


def _atomic_write_df(df: pd.DataFrame, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.stem}_", suffix=".xlsx")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        df.to_excel(tmp_path, index=False, engine="openpyxl")
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_sheets(sheets: dict[str, pd.DataFrame], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.stem}_", suffix=".xlsx")
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with pd.ExcelWriter(tmp_path, engine="openpyxl") as writer:
            for sheet_name, df in sheets.items():
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _ensure_data_exists() -> None:
    with _EXCEL_LOCK:
        if not (
            INVENTORY_FILE.exists()
            and SUPPLIERS_FILE.exists()
            and OPEN_POS_BUDGET_FILE.exists()
            and AUDIT_LOG_FILE.exists()
        ):
            from setup_data import build_excel_files

            build_excel_files()


def _read_excel_safe(path: Path, sheet_name: str | None = None) -> pd.DataFrame:
    """Read an .xlsx sheet under lock, self-healing corrupted ZIP files automatically."""
    with _EXCEL_LOCK:
        _ensure_data_exists()
        try:
            if sheet_name is not None:
                return pd.read_excel(path, sheet_name=sheet_name, engine="openpyxl")
            return pd.read_excel(path, engine="openpyxl")
        except (zipfile.BadZipFile, EOFError, KeyError, OSError, ValueError):
            if path == AUDIT_LOG_FILE:
                empty_df = pd.DataFrame(columns=AUDIT_COLUMNS)
                _atomic_write_df(empty_df, AUDIT_LOG_FILE)
                return empty_df
            from setup_data import build_excel_files

            build_excel_files()
            if sheet_name is not None:
                return pd.read_excel(path, sheet_name=sheet_name, engine="openpyxl")
            return pd.read_excel(path, engine="openpyxl")


def _write_open_pos_and_budgets(open_pos_df: pd.DataFrame, budgets_df: pd.DataFrame) -> None:
    _atomic_write_sheets(
        {"open_pos": open_pos_df, "budgets": budgets_df},
        OPEN_POS_BUDGET_FILE,
    )


def list_inventory() -> list[dict[str, Any]]:
    df = _read_excel_safe(INVENTORY_FILE)
    return df.to_dict(orient="records")


def read_erp_tables() -> dict[str, pd.DataFrame]:
    """Return all live ERP Excel sheets for inspection and simulation controls."""
    with _EXCEL_LOCK:
        return {
            "inventory": _read_excel_safe(INVENTORY_FILE),
            "suppliers": _read_excel_safe(SUPPLIERS_FILE),
            "open_pos": _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="open_pos"),
            "budgets": _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="budgets"),
        }


def check_inventory(sku: str) -> dict[str, Any]:
    df = _read_excel_safe(INVENTORY_FILE)
    rows = df[df["sku"] == sku]
    if rows.empty:
        return {"found": False, "sku": sku, "error": f"Unknown SKU: {sku}"}
    row = rows.iloc[0]
    current_stock = int(row["current_stock"])
    reorder_level = int(row["reorder_level"])
    return {
        "found": True,
        "sku": str(row["sku"]),
        "item_name": str(row["item_name"]),
        "category": str(row["category"]),
        "current_stock": current_stock,
        "reorder_level": reorder_level,
        "needs_reorder": current_stock < reorder_level,
        "system_uom": str(row["system_uom"]),
        "order_qty": int(row["order_qty"]),
        "dept_id": str(row["dept_id"]),
        "default_supplier_id": str(row["default_supplier_id"]),
    }


def check_open_pos(sku: str) -> dict[str, Any]:
    df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="open_pos")
    matches = df[
        (df["sku"].astype(str) == str(sku))
        & (df["status"].astype(str).str.upper() == "OPEN")
    ]
    open_list = matches.to_dict(orient="records")
    return {
        "sku": sku,
        "has_open_po": len(open_list) > 0,
        "open_pos": open_list,
    }


def check_supplier_risk(supplier_id: str) -> dict[str, Any]:
    df = _read_excel_safe(SUPPLIERS_FILE)
    rows = df[df["supplier_id"].astype(str) == str(supplier_id)]
    if rows.empty:
        return {
            "found": False,
            "supplier_id": supplier_id,
            "risk_flag": "HIGH",
            "risk_note": f"Unknown supplier: {supplier_id}",
            "backup_supplier_id": "",
        }
    row = rows.iloc[0]
    backup = "" if pd.isna(row["backup_supplier_id"]) else str(row["backup_supplier_id"]).strip()
    return {
        "found": True,
        "supplier_id": str(row["supplier_id"]),
        "supplier_name": str(row["supplier_name"]),
        "risk_flag": str(row["risk_flag"]).upper().strip(),
        "risk_note": "" if pd.isna(row["risk_note"]) else str(row["risk_note"]),
        "backup_supplier_id": backup,
    }


def get_price_history(sku: str, supplier_id: str) -> dict[str, Any]:
    with _EXCEL_LOCK:
        inv_df = _read_excel_safe(INVENTORY_FILE)
        sup_df = _read_excel_safe(SUPPLIERS_FILE)
    inv_rows = inv_df[inv_df["sku"].astype(str) == str(sku)]
    sup_rows = sup_df[
        (sup_df["sku"].astype(str) == str(sku))
        & (sup_df["supplier_id"].astype(str) == str(supplier_id))
    ]
    if inv_rows.empty or sup_rows.empty:
        return {"found": False, "sku": sku, "supplier_id": supplier_id}

    qty = int(inv_rows.iloc[0]["order_qty"])
    sup = sup_rows.iloc[0]
    last_price = float(sup["last_order_price"])
    quoted_price = float(sup["current_quoted_price"])
    variance_pct = ((quoted_price - last_price) / last_price) * 100.0 if last_price else 0.0
    total_quoted = quoted_price * qty
    total_last = last_price * qty

    return {
        "found": True,
        "sku": sku,
        "supplier_id": supplier_id,
        "order_qty": qty,
        "last_order_price": round(last_price, 2),
        "current_quoted_price": round(quoted_price, 2),
        "price_variance_pct": round(variance_pct, 2),
        "price_spike_flag": abs(variance_pct) > PRICE_VARIANCE_LIMIT_PCT,
        "total_quoted_amount": round(total_quoted, 2),
        "financial_impact": round(total_quoted - total_last, 2),
        "threshold_label": "±5% (Assumption)",
    }


def verify_uom_and_catalog(sku: str, supplier_id: str) -> dict[str, Any]:
    with _EXCEL_LOCK:
        inv_df = _read_excel_safe(INVENTORY_FILE)
        sup_df = _read_excel_safe(SUPPLIERS_FILE)
    inv_rows = inv_df[inv_df["sku"].astype(str) == str(sku)]
    sup_rows = sup_df[
        (sup_df["sku"].astype(str) == str(sku))
        & (sup_df["supplier_id"].astype(str) == str(supplier_id))
    ]
    if inv_rows.empty or sup_rows.empty:
        return {"found": False, "sku": sku, "supplier_id": supplier_id}

    inv = inv_rows.iloc[0]
    sup = sup_rows.iloc[0]
    sys_uom = str(inv["system_uom"]).strip()
    sup_uom = str(sup["supplier_uom"]).strip()
    pack_size = int(sup["units_per_pack"])
    order_qty = int(inv["order_qty"])
    last_qty = int(sup["last_order_qty"])
    uom_match = sys_uom.lower() == sup_uom.lower() and pack_size == 1

    ambiguity_note = ""
    if not uom_match:
        low_packs = max(1, order_qty // max(1, pack_size))
        high_units = order_qty * max(1, pack_size)
        ambiguity_note = (
            f"'{sys_uom}' vs '{sup_uom}' ({low_packs} packs / {order_qty}L "
            f"vs {order_qty} packs / {high_units}L; last order {last_qty})"
        )

    return {
        "found": True,
        "sku": sku,
        "supplier_id": supplier_id,
        "system_uom": sys_uom,
        "supplier_uom": sup_uom,
        "units_per_pack": pack_size,
        "last_order_qty": last_qty,
        "uom_match": uom_match,
        "ambiguity_note": ambiguity_note,
    }


def check_budget(dept_id: str, total_amount: float) -> dict[str, Any]:
    df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="budgets")
    rows = df[df["dept_id"].astype(str) == str(dept_id)]
    if rows.empty:
        return {
            "found": False,
            "dept_id": dept_id,
            "within_budget": False,
            "within_auto_limit": False,
        }
    row = rows.iloc[0]
    remaining = float(row["remaining_budget"])
    auto_limit = float(row["auto_po_limit"])
    return {
        "found": True,
        "dept_id": str(dept_id),
        "remaining_budget": round(remaining, 2),
        "auto_po_limit": round(auto_limit, 2),
        "requested_amount": round(float(total_amount), 2),
        "within_budget": float(total_amount) <= remaining,
        "within_auto_limit": float(total_amount) <= auto_limit,
    }


def record_po_in_erp(
    sku: str,
    supplier_id: str,
    qty: int,
    uom: str,
    dept_id: str,
    total_amount: float,
    po_type: str = "SCORPIO_AUTO",
) -> str:
    """Persist a raised/approved PO into open_pos and deduct department budget."""
    with _EXCEL_LOCK:
        open_pos_df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="open_pos")
        budgets_df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="budgets")

        prefix = "PO-AUTO" if po_type == "SCORPIO_AUTO" else "PO-APR"
        seq = len(open_pos_df) + 1
        po_id = f"{prefix}-{sku.split('-')[-1]}-{seq}"
        new_po = pd.DataFrame(
            [
                {
                    "po_id": po_id,
                    "sku": sku,
                    "supplier_id": supplier_id,
                    "qty": int(qty),
                    "uom": uom,
                    "status": "OPEN",
                    "created_at": "Just now",
                    "created_by": po_type,
                }
            ]
        )
        open_pos_df = pd.concat([open_pos_df, new_po], ignore_index=True)

        b_mask = budgets_df["dept_id"].astype(str) == str(dept_id)
        if b_mask.any():
            idx = budgets_df[b_mask].index[0]
            current_rem = float(budgets_df.at[idx, "remaining_budget"])
            budgets_df.at[idx, "remaining_budget"] = max(0.0, round(current_rem - float(total_amount), 2))

        _write_open_pos_and_budgets(open_pos_df, budgets_df)
        return po_id


def cancel_po_in_erp(sku: str, dept_id: str, total_amount: float) -> str | None:
    """Mark latest OPEN Scorpio PO for SKU as CANCELLED and refund department budget."""
    with _EXCEL_LOCK:
        open_pos_df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="open_pos")
        budgets_df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="budgets")

        mask = (
            (open_pos_df["sku"].astype(str) == str(sku))
            & (open_pos_df["status"].astype(str).str.upper() == "OPEN")
            & (open_pos_df["created_by"].astype(str).str.startswith("SCORPIO"))
        )
        cancelled_id = None
        if mask.any():
            idx = open_pos_df[mask].index[-1]
            cancelled_id = str(open_pos_df.at[idx, "po_id"])
            open_pos_df.at[idx, "status"] = "CANCELLED"

            b_mask = budgets_df["dept_id"].astype(str) == str(dept_id)
            if b_mask.any():
                b_idx = budgets_df[b_mask].index[0]
                current_rem = float(budgets_df.at[b_idx, "remaining_budget"])
                budgets_df.at[b_idx, "remaining_budget"] = round(current_rem + float(total_amount), 2)

            _write_open_pos_and_budgets(open_pos_df, budgets_df)
        return cancelled_id


def switch_to_backup_supplier(sku: str, backup_supplier_id: str) -> bool:
    """Switch SKU's default_supplier_id in inventory.xlsx to the approved backup vendor."""
    with _EXCEL_LOCK:
        inv_df = _read_excel_safe(INVENTORY_FILE)
        sup_df = _read_excel_safe(SUPPLIERS_FILE)
        valid_backup = not sup_df[
            (sup_df["sku"].astype(str) == str(sku))
            & (sup_df["supplier_id"].astype(str) == str(backup_supplier_id))
        ].empty
        mask = inv_df["sku"].astype(str) == str(sku)
        if mask.any() and valid_backup:
            inv_df.at[inv_df[mask].index[0], "default_supplier_id"] = backup_supplier_id
            _atomic_write_df(inv_df, INVENTORY_FILE)
            return True
        return False


def apply_erp_simulation(
    sku: str,
    *,
    current_stock: int | None = None,
    order_qty: int | None = None,
    quoted_price: float | None = None,
    risk_flag: str | None = None,
    resolve_uom_to_drums: bool | None = None,
    open_po_status: str | None = None,
    remaining_budget: float | None = None,
) -> None:
    """Apply live What-If overrides directly to the 4 Excel files for simulation."""
    with _EXCEL_LOCK:
        inv_df = _read_excel_safe(INVENTORY_FILE)
        sup_df = _read_excel_safe(SUPPLIERS_FILE)
        open_pos_df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="open_pos")
        budgets_df = _read_excel_safe(OPEN_POS_BUDGET_FILE, sheet_name="budgets")

        inv_mask = inv_df["sku"].astype(str) == str(sku)
        if not inv_mask.any():
            return
        i_idx = inv_df[inv_mask].index[0]
        supplier_id = str(inv_df.at[i_idx, "default_supplier_id"])
        dept_id = str(inv_df.at[i_idx, "dept_id"])

        if current_stock is not None:
            inv_df.at[i_idx, "current_stock"] = int(current_stock)
        if order_qty is not None:
            inv_df.at[i_idx, "order_qty"] = int(order_qty)

        sup_mask = (sup_df["sku"].astype(str) == str(sku)) & (
            sup_df["supplier_id"].astype(str) == supplier_id
        )
        if sup_mask.any():
            s_idx = sup_df[sup_mask].index[0]
            if quoted_price is not None:
                sup_df.at[s_idx, "current_quoted_price"] = float(quoted_price)
            if risk_flag is not None:
                sup_df.at[s_idx, "risk_flag"] = str(risk_flag).upper().strip()
            if resolve_uom_to_drums is True:
                sup_uom = str(sup_df.at[s_idx, "supplier_uom"])
                inv_df.at[i_idx, "system_uom"] = sup_uom
                sup_df.at[s_idx, "units_per_pack"] = 1
            elif resolve_uom_to_drums is False and sku == "SKU-005":
                inv_df.at[i_idx, "system_uom"] = "units"
                sup_df.at[s_idx, "supplier_uom"] = "drum (20L)"
                sup_df.at[s_idx, "units_per_pack"] = 20

        if open_po_status is not None:
            po_mask = open_pos_df["sku"].astype(str) == str(sku)
            if po_mask.any():
                for p_idx in open_pos_df[po_mask].index:
                    open_pos_df.at[p_idx, "status"] = str(open_po_status).upper().strip()

        if remaining_budget is not None:
            b_mask = budgets_df["dept_id"].astype(str) == dept_id
            if b_mask.any():
                budgets_df.at[budgets_df[b_mask].index[0], "remaining_budget"] = float(
                    remaining_budget
                )

        _atomic_write_df(inv_df, INVENTORY_FILE)
        _atomic_write_df(sup_df, SUPPLIERS_FILE)
        _write_open_pos_and_budgets(open_pos_df, budgets_df)


def reset_erp_baseline() -> None:
    """Restore all 4 Excel files to the exact 5 brief baseline scenarios."""
    with _EXCEL_LOCK:
        from setup_data import build_excel_files

        build_excel_files()


def read_audit_log() -> pd.DataFrame:
    df = _read_excel_safe(AUDIT_LOG_FILE)
    for col in AUDIT_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    return df[AUDIT_COLUMNS]


def append_audit_log(
    sku: str,
    item_name: str,
    decision: str,
    reason: str,
    llm_temp: float,
    po_status: str,
    timestamp: str | None = None,
) -> pd.DataFrame:
    with _EXCEL_LOCK:
        df = read_audit_log()
        ts = timestamp or datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        new_row = pd.DataFrame(
            [
                {
                    "timestamp": ts,
                    "sku": sku,
                    "item_name": item_name,
                    "decision": decision,
                    "reason": reason,
                    "llm_temp": round(float(llm_temp), 2),
                    "po_status": po_status,
                }
            ]
        )
        updated = pd.concat([new_row, df], ignore_index=True)
        _atomic_write_df(updated, AUDIT_LOG_FILE)
        return updated


def update_po_status(sku: str, new_status: str, note_reason: str | None = None) -> pd.DataFrame:
    """Update the latest audit row for a SKU in data/audit_log.xlsx."""
    with _EXCEL_LOCK:
        df = read_audit_log()
        mask = df["sku"].astype(str) == str(sku)
        if mask.any():
            idx = df[mask].index[0]
            df.at[idx, "po_status"] = new_status
            if note_reason:
                df.at[idx, "reason"] = note_reason
            df.at[idx, "timestamp"] = (
                datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
            )
            _atomic_write_df(df, AUDIT_LOG_FILE)
        return df


def clear_audit_log() -> None:
    with _EXCEL_LOCK:
        _atomic_write_df(pd.DataFrame(columns=AUDIT_COLUMNS), AUDIT_LOG_FILE)
