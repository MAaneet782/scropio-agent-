"""Generate the 4 real Excel ERP files inside ./data/ for Scorpio Auto-PO."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"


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


def build_excel_files() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 1. data/inventory.xlsx
    inventory_df = pd.DataFrame(
        [
            {
                "sku": "SKU-001",
                "item_name": "Bearings",
                "category": "Bearings",
                "current_stock": 12,
                "reorder_level": 50,
                "system_uom": "units",
                "order_qty": 100,
                "dept_id": "DEPT-OPS",
                "default_supplier_id": "SUP-A",
            },
            {
                "sku": "SKU-002",
                "item_name": "Steel sheets",
                "category": "Steel",
                "current_stock": 15,
                "reorder_level": 40,
                "system_uom": "sheets",
                "order_qty": 50,
                "dept_id": "DEPT-OPS",
                "default_supplier_id": "SUP-B",
            },
            {
                "sku": "SKU-003",
                "item_name": "Packaging film",
                "category": "Packaging",
                "current_stock": 8,
                "reorder_level": 30,
                "system_uom": "rolls",
                "order_qty": 60,
                "dept_id": "DEPT-LOG",
                "default_supplier_id": "SUP-C",
            },
            {
                "sku": "SKU-004",
                "item_name": "Gaskets",
                "category": "Gaskets",
                "current_stock": 10,
                "reorder_level": 45,
                "system_uom": "units",
                "order_qty": 80,
                "dept_id": "DEPT-OPS",
                "default_supplier_id": "SUP-D",
            },
            {
                "sku": "SKU-005",
                "item_name": "Paint",
                "category": "Paint",
                "current_stock": 5,
                "reorder_level": 20,
                "system_uom": "units",
                "order_qty": 40,
                "dept_id": "DEPT-MNT",
                "default_supplier_id": "SUP-E",
            },
        ]
    )
    _atomic_write_df(inventory_df, DATA_DIR / "inventory.xlsx")

    # 2. data/suppliers_and_catalog.xlsx
    suppliers_df = pd.DataFrame(
        [
            {
                "supplier_id": "SUP-A",
                "supplier_name": "Apex Bearings Co.",
                "sku": "SKU-001",
                "supplier_uom": "units",
                "units_per_pack": 1,
                "last_order_price": 850,
                "current_quoted_price": 850,
                "last_order_qty": 100,
                "risk_flag": "LOW",
                "risk_note": "99% on-time delivery",
                "backup_supplier_id": "",
            },
            {
                "supplier_id": "SUP-B",
                "supplier_name": "Bharat Steel Corp.",
                "sku": "SKU-002",
                "supplier_uom": "sheets",
                "units_per_pack": 1,
                "last_order_price": 5000,
                "current_quoted_price": 6100,
                "last_order_qty": 50,
                "risk_flag": "LOW",
                "risk_note": "Price spike (+22% vs last order)",
                "backup_supplier_id": "SUP-B2",
            },
            {
                "supplier_id": "SUP-B2",
                "supplier_name": "Kalyani Industrial Steels",
                "sku": "SKU-002",
                "supplier_uom": "sheets",
                "units_per_pack": 1,
                "last_order_price": 5000,
                "current_quoted_price": 5200,
                "last_order_qty": 50,
                "risk_flag": "LOW",
                "risk_note": "Approved backup steel vendor (+4% vs baseline)",
                "backup_supplier_id": "",
            },
            {
                "supplier_id": "SUP-C",
                "supplier_name": "SwiftPack Logistics",
                "sku": "SKU-003",
                "supplier_uom": "rolls",
                "units_per_pack": 1,
                "last_order_price": 1200,
                "current_quoted_price": 1200,
                "last_order_qty": 60,
                "risk_flag": "HIGH",
                "risk_note": "Flagged yesterday: late deliveries",
                "backup_supplier_id": "SUP-C2",
            },
            {
                "supplier_id": "SUP-C2",
                "supplier_name": "SafeWrap Packaging",
                "sku": "SKU-003",
                "supplier_uom": "rolls",
                "units_per_pack": 1,
                "last_order_price": 1200,
                "current_quoted_price": 1200,
                "last_order_qty": 60,
                "risk_flag": "LOW",
                "risk_note": "Approved backup vendor (99% on-time)",
                "backup_supplier_id": "",
            },
            {
                "supplier_id": "SUP-D",
                "supplier_name": "SealTech Gaskets",
                "sku": "SKU-004",
                "supplier_uom": "units",
                "units_per_pack": 1,
                "last_order_price": 400,
                "current_quoted_price": 400,
                "last_order_qty": 80,
                "risk_flag": "LOW",
                "risk_note": "Reliable vendor",
                "backup_supplier_id": "",
            },
            {
                "supplier_id": "SUP-E",
                "supplier_name": "ChromaCoat Paints",
                "sku": "SKU-005",
                "supplier_uom": "drum (20L)",
                "units_per_pack": 20,
                "last_order_price": 4500,
                "current_quoted_price": 4500,
                "last_order_qty": 40,
                "risk_flag": "LOW",
                "risk_note": "Sells in 20L drums; ERP lists units",
                "backup_supplier_id": "",
            },
        ]
    )
    _atomic_write_df(suppliers_df, DATA_DIR / "suppliers_and_catalog.xlsx")

    # 3. data/open_pos_and_budget.xlsx (2 sheets)
    open_pos_df = pd.DataFrame(
        [
            {
                "po_id": "PO-8841",
                "sku": "SKU-004",
                "supplier_id": "SUP-D",
                "qty": 80,
                "uom": "units",
                "status": "OPEN",
                "created_at": "2 hours ago",
                "created_by": "Manual Buyer",
            }
        ]
    )
    budgets_df = pd.DataFrame(
        [
            {"dept_id": "DEPT-OPS", "remaining_budget": 1000000, "auto_po_limit": 200000},
            {"dept_id": "DEPT-LOG", "remaining_budget": 500000, "auto_po_limit": 200000},
            {"dept_id": "DEPT-MNT", "remaining_budget": 300000, "auto_po_limit": 200000},
        ]
    )
    _atomic_write_sheets(
        {"open_pos": open_pos_df, "budgets": budgets_df},
        DATA_DIR / "open_pos_and_budget.xlsx",
    )

    # 4. data/audit_log.xlsx (empty with headers)
    audit_df = pd.DataFrame(
        columns=[
            "timestamp",
            "sku",
            "item_name",
            "decision",
            "reason",
            "llm_temp",
            "po_status",
        ]
    )
    _atomic_write_df(audit_df, DATA_DIR / "audit_log.xlsx")

    print("Generated 4 Excel files in:", DATA_DIR)
    for name in (
        "inventory.xlsx",
        "suppliers_and_catalog.xlsx",
        "open_pos_and_budget.xlsx",
        "audit_log.xlsx",
    ):
        print("  -", DATA_DIR / name)


if __name__ == "__main__":
    build_excel_files()

