"""Mock ERP & procurement datasets for Scorpio Auto-PO Control Tower."""

from __future__ import annotations

from typing import Any

# Explicit governance thresholds — all labeled as (Assumption) per B2B governance spec.
ASSUMPTIONS: dict[str, Any] = {
    "price_variance_green_max_pct": 5.0,
    "price_variance_green_label": "±5% (Assumption)",
    "price_variance_amber_max_pct": 25.0,
    "price_variance_amber_label": "+5% to +25% or higher (Assumption)",
    "auto_approve_value_limit_inr": 200000.0,
    "auto_approve_value_label": "≤ ₹2,00,000 (Assumption)",
    "undo_grace_window_hours": 2,
    "undo_grace_window_label": "2-hour grace window (Assumption)",
    "non_reversal_target_pct": 98.0,
    "non_reversal_target_label": ">98% target (Assumption)",
}

CATEGORIES: list[str] = [
    "Bearings",
    "Steel",
    "Packaging",
    "Gaskets",
    "Paint",
]

DEPARTMENTS: dict[str, dict[str, Any]] = {
    "DEPT-MFG-01": {
        "dept_id": "DEPT-MFG-01",
        "dept_name": "Plant Manufacturing & Maintenance",
        "budget_limit_inr": 1500000.0,
        "budget_remaining_inr": 850000.0,
    }
}

SUPPLIERS: dict[str, dict[str, Any]] = {
    "SUP-BRG-01": {
        "supplier_id": "SUP-BRG-01",
        "supplier_name": "Apex Precision Bearings Pvt. Ltd.",
        "risk_level": "LOW",
        "is_blacklisted": False,
        "alert_notes": "On-time delivery rate 99.2% over last 12 months. No open quality flags.",
        "backup_supplier_id": None,
    },
    "SUP-STL-01": {
        "supplier_id": "SUP-STL-01",
        "supplier_name": "Bharat Steel Corp.",
        "risk_level": "LOW",
        "is_blacklisted": False,
        "alert_notes": "Usual supplier. Recent raw-material surcharge applied to cold-rolled sheets.",
        "backup_supplier_id": "SUP-STL-02",
    },
    "SUP-STL-02": {
        "supplier_id": "SUP-STL-02",
        "supplier_name": "Kalyani Industrial Steels",
        "risk_level": "LOW",
        "is_blacklisted": False,
        "alert_notes": "Approved secondary steel vendor. Lead time 5 days.",
        "backup_supplier_id": None,
    },
    "SUP-PKG-01": {
        "supplier_id": "SUP-PKG-01",
        "supplier_name": "SwiftPack Logistics & Films",
        "risk_level": "HIGH",
        "is_blacklisted": False,
        "alert_notes": (
            "Flagged HIGH RISK by Scorpio yesterday: 3 consecutive late deliveries "
            "(avg +6 days delay) and partial fulfillment on last 2 shipments."
        ),
        "backup_supplier_id": "SUP-PKG-02",
    },
    "SUP-PKG-02": {
        "supplier_id": "SUP-PKG-02",
        "supplier_name": "SafeWrap Industrial Packaging",
        "risk_level": "LOW",
        "is_blacklisted": False,
        "alert_notes": "Approved backup supplier. 98.5% on-time delivery; ₹820/roll (+2.5% vs baseline).",
        "backup_supplier_id": None,
        "quoted_unit_price_inr": 820.0,
    },
    "SUP-GSK-01": {
        "supplier_id": "SUP-GSK-01",
        "supplier_name": "SealTech Gaskets & Seals",
        "risk_level": "LOW",
        "is_blacklisted": False,
        "alert_notes": "Reliable vendor. No delivery or quality alerts.",
        "backup_supplier_id": None,
    },
    "SUP-PNT-01": {
        "supplier_id": "SUP-PNT-01",
        "supplier_name": "ChromaCoat Industrial Paints",
        "risk_level": "LOW",
        "is_blacklisted": False,
        "alert_notes": "Catalog sells in 20L drums; ERP item master lists base UoM as 'units'.",
        "backup_supplier_id": None,
    },
}

# Exact 5 test scenarios matching the case brief.
SKUS: dict[str, dict[str, Any]] = {
    "SKU-BRG-101": {
        "sku": "SKU-BRG-101",
        "scenario_id": 1,
        "scenario_title": "Bearings (Normal)",
        "name": "Deep Groove Ball Bearings (6205-2RS)",
        "category": "Bearings",
        "dept_id": "DEPT-MFG-01",
        "current_stock": 18,
        "reorder_level": 50,
        "required_qty": 100,
        "system_uom": "units",
        "supplier_id": "SUP-BRG-01",
        "supplier_uom": "units",
        "supplier_pack_size": 1,
        "last_order_price_inr": 450.0,
        "quoted_unit_price_inr": 450.0,
        "last_order_qty": 100,
        "expected_decision": "AUTO_PO",
    },
    "SKU-STL-202": {
        "sku": "SKU-STL-202",
        "scenario_id": 2,
        "scenario_title": "Steel sheets (Price Spike)",
        "name": "Cold-Rolled Steel Sheets (2mm)",
        "category": "Steel",
        "dept_id": "DEPT-MFG-01",
        "current_stock": 12,
        "reorder_level": 40,
        "required_qty": 50,
        "system_uom": "sheets",
        "supplier_id": "SUP-STL-01",
        "supplier_uom": "sheets",
        "supplier_pack_size": 1,
        "last_order_price_inr": 2500.0,
        "quoted_unit_price_inr": 3050.0,  # +22% spike
        "last_order_qty": 50,
        "expected_decision": "HUMAN_APPROVAL",
    },
    "SKU-PKG-303": {
        "sku": "SKU-PKG-303",
        "scenario_id": 3,
        "scenario_title": "Packaging film (Risky Supplier)",
        "name": "Industrial Stretch Packaging Film",
        "category": "Packaging",
        "dept_id": "DEPT-MFG-01",
        "current_stock": 15,
        "reorder_level": 60,
        "required_qty": 80,
        "system_uom": "rolls",
        "supplier_id": "SUP-PKG-01",
        "supplier_uom": "rolls",
        "supplier_pack_size": 1,
        "last_order_price_inr": 800.0,
        "quoted_unit_price_inr": 800.0,
        "last_order_qty": 80,
        "expected_decision": "HUMAN_APPROVAL",
    },
    "SKU-GSK-404": {
        "sku": "SKU-GSK-404",
        "scenario_id": 4,
        "scenario_title": "Gaskets (Duplicate)",
        "name": "High-Pressure Flange Gaskets",
        "category": "Gaskets",
        "dept_id": "DEPT-MFG-01",
        "current_stock": 20,
        "reorder_level": 50,
        "required_qty": 60,
        "system_uom": "units",
        "supplier_id": "SUP-GSK-01",
        "supplier_uom": "units",
        "supplier_pack_size": 1,
        "last_order_price_inr": 320.0,
        "quoted_unit_price_inr": 320.0,
        "last_order_qty": 60,
        "expected_decision": "BLOCKED",
    },
    "SKU-PNT-505": {
        "sku": "SKU-PNT-505",
        "scenario_id": 5,
        "scenario_title": "Paint (Unit Mix-Up)",
        "name": "Epoxy Industrial Primer Paint",
        "category": "Paint",
        "dept_id": "DEPT-MFG-01",
        "current_stock": 8,
        "reorder_level": 30,
        "required_qty": 40,
        "system_uom": "units",
        "supplier_id": "SUP-PNT-01",
        "supplier_uom": "drums of 20L",
        "supplier_pack_size": 20,
        "last_order_price_inr": 4200.0,
        "quoted_unit_price_inr": 4200.0,
        "last_order_qty": 40,  # Last order was 40 drums (800L)
        "expected_decision": "HUMAN_APPROVAL",
    },
}

OPEN_POS: list[dict[str, Any]] = [
    {
        "po_id": "PO-MAN-8842",
        "sku": "SKU-GSK-404",
        "po_type": "MANUAL",
        "qty": 60,
        "uom": "units",
        "supplier_id": "SUP-GSK-01",
        "total_amount_inr": 19200.0,
        "status": "OPEN / IN-TRANSIT",
        "created_at": "2 hours ago",
        "created_by": "Buyer (R. Sharma)",
    }
]

