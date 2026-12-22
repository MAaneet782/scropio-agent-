"""Scorpio Auto-PO Control Tower — Modern SaaS Bento Dashboard (UI polish pass 2)."""

from __future__ import annotations

import base64
from datetime import datetime
import html
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from agent import evaluate_sku, has_env_gemini_key, resume_hitl_decision, run_all_scenarios
from tools import (
    append_audit_log,
    apply_erp_simulation,
    cancel_po_in_erp,
    list_inventory,
    read_audit_log,
    read_erp_tables,
    record_po_in_erp,
    reset_erp_baseline,
    switch_to_backup_supplier,
    update_po_status,
)

st.set_page_config(
    page_title="Scorpio Auto-PO Control Tower",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Preserved widget keys audit (exact keys, types & relative order):
#   - (API key input & .env plumbing intentionally hidden from UI for public deployment)
#   - unkeyed st.slider ("LLM Temperature", sidebar)
#   - keyed st.toggle x5 ("pause_cat_{cat}", sidebar)
#   - keyed st.toggle ("global_kill_switch_toggle", Overview Kill Switch tile — first main toggle)
#   - unkeyed st.button ("▶ Run All 5 Scenarios", primary — first button)
#   - unkeyed st.selectbox ("Select Scenario") & unkeyed st.button ("Run Selected")
#   - keyed st.button ("undo_{sku}", "approve_{sku}", "reject_{sku}", "backup_{sku}")
#   - keyed simulation controls inside collapsed expander ("sim_*")
#   - unkeyed st.download_button ("Download CSV", Audit Log)

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
_INLINE_FALLBACK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
    '<rect width="120" height="120" rx="16" fill="#F1F5F9"/>'
    '<polygon points="60,26 92,42 92,76 60,92 28,76 28,42" '
    'fill="#E2E8F0" stroke="#475569" stroke-width="2" stroke-linejoin="round"/>'
    '<polyline points="28,42 60,58 92,42" fill="none" stroke="#475569" stroke-width="2"/>'
    '<line x1="60" y1="58" x2="60" y2="92" stroke="#475569" stroke-width="2"/>'
    '</svg>'
)
_SHIELD_MARK_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
    'fill="none" stroke="#ffffff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'
    '<path d="m9 12 2 2 4-4"/>'
    '</svg>'
)
_THUMB_KEYWORDS = (
    ("bearing", "bearings"),
    ("steel", "steel"),
    ("packaging", "packaging"),
    ("film", "packaging"),
    ("gasket", "gaskets"),
    ("paint", "paint"),
)
_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


@st.cache_data
def thumb_uri(product_name: str) -> str:
    """Resolve local product thumbnail from /assets/ as a base64 data URI."""
    try:
        needle = str(product_name or "").strip().lower()
        asset_key = "fallback"
        for keyword, candidate in _THUMB_KEYWORDS:
            if keyword in needle:
                asset_key = candidate
                break

        for name in (asset_key, "fallback"):
            for ext in (".jpg", ".jpeg", ".png", ".webp", ".svg"):
                candidate_path = ASSETS_DIR / f"{name}{ext}"
                if candidate_path.is_file():
                    raw = candidate_path.read_bytes()
                    b64 = base64.b64encode(raw).decode("ascii")
                    return f"data:{_MIME_TYPES[ext]};base64,{b64}"
    except Exception:
        pass

    fallback_b64 = base64.b64encode(_INLINE_FALLBACK_SVG.encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{fallback_b64}"


def inject_css() -> None:
    """Single consolidated design system stylesheet using stable selectors only."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');

        :root {
            --accent: #4f46e5;
            --accent-hover: #4338ca;
            --accent-tint: rgba(79, 70, 229, 0.10);
            --accent-border: rgba(79, 70, 229, 0.28);

            --ink: #0f172a;
            --ink-body: #475569;
            --ink-muted: #64748b;

            --green: #16a34a;
            --green-strong: #15803d;
            --green-tint: rgba(22, 163, 74, 0.12);
            --green-matrix: rgba(22, 163, 74, 0.05);

            --amber: #d97706;
            --amber-strong: #b45309;
            --amber-tint: rgba(217, 119, 6, 0.12);
            --amber-matrix: rgba(217, 119, 6, 0.05);

            --red: #dc2626;
            --red-strong: #b91c1c;
            --red-tint: rgba(220, 38, 38, 0.12);
            --red-matrix: rgba(220, 38, 38, 0.05);

            --slate-400: #94a3b8;
            --glass-bg: rgba(255, 255, 255, 0.68);
            --glass-solid: rgba(255, 255, 255, 0.98);
            --glass-border: rgba(255, 255, 255, 0.74);
            --hairline: rgba(15, 23, 42, 0.07);
            --shadow: 0 8px 30px rgba(15, 23, 42, 0.055);
            --shadow-hover: 0 12px 32px rgba(15, 23, 42, 0.085);

            --r-inner: 12px;
            --r-card: 16px;
            --r-tile: 20px;
        }

        html, body, [class*="css"] {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            font-feature-settings: 'cv11', 'ss01';
            color: var(--ink);
            font-size: 14px;
            line-height: 1.55;
        }

        /* Subtle gradient mesh background so glass tiles have depth to blur */
        .stApp {
            background-color: #f4f6fb;
            background-image:
                radial-gradient(at 10% 8%, rgba(148, 179, 255, 0.075) 0px, transparent 48%),
                radial-gradient(at 88% 12%, rgba(196, 181, 253, 0.07) 0px, transparent 46%),
                radial-gradient(at 52% 92%, rgba(186, 204, 240, 0.065) 0px, transparent 52%);
            background-attachment: fixed;
            overflow-x: hidden;
        }

        /* Hack: hide Streamlit Deploy/menu/footer chrome while keeping sidebar minimize & expand toggles visible + clickable */
        header[data-testid="stHeader"] {
            background: transparent !important;
            pointer-events: none !important;
        }
        /* Streamlit 1.64 renders stExpandSidebarButton inside stToolbar when collapsed, so keep toolbar container visible */
        header[data-testid="stHeader"] [data-testid="stToolbar"] {
            display: flex !important;
            background: transparent !important;
            pointer-events: none !important;
        }
        [data-testid="stSidebarCollapseButton"] {
            width: auto !important;
            height: auto !important;
            visibility: visible !important;
            opacity: 1 !important;
            pointer-events: auto !important;
        }
        [data-testid="stSidebarCollapseButton"] button,
        [data-testid="stExpandSidebarButton"],
        [data-testid="collapsedControl"],
        button[aria-label="Open sidebar"],
        button[aria-label="Close sidebar"] {
            visibility: visible !important;
            opacity: 1 !important;
            pointer-events: auto !important;
        }
        [data-testid="stSidebarCollapseButton"] button,
        [data-testid="stExpandSidebarButton"] {
            width: 34px !important;
            height: 34px !important;
            min-width: 34px !important;
            min-height: 34px !important;
            display: inline-flex !important;
            align-items: center !important;
            justify-content: center !important;
            border-radius: 10px !important;
            background: rgba(255, 255, 255, 0.90) !important;
            backdrop-filter: blur(12px) saturate(140%);
            -webkit-backdrop-filter: blur(12px) saturate(140%);
            border: 1px solid rgba(15, 23, 42, 0.10) !important;
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.06) !important;
            color: var(--ink) !important;
            transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease;
        }
        [data-testid="stSidebarCollapseButton"] button span,
        [data-testid="stExpandSidebarButton"] span {
            color: var(--ink) !important;
        }
        [data-testid="stSidebarCollapseButton"] button:hover,
        [data-testid="stExpandSidebarButton"]:hover {
            background: #ffffff !important;
            border-color: var(--accent-border) !important;
            box-shadow: 0 4px 14px rgba(79, 70, 229, 0.14) !important;
        }
        [data-testid="stSidebarCollapseButton"] button:hover span,
        [data-testid="stExpandSidebarButton"]:hover span {
            color: var(--accent) !important;
        }
        [data-testid="stSidebarCollapseButton"] button:focus-visible,
        [data-testid="stExpandSidebarButton"]:focus-visible {
            outline: 2px solid var(--accent) !important;
            outline-offset: 2px !important;
        }
        [data-testid="stToolbarActions"],
        [data-testid="stStatusWidget"],
        [data-testid="stMainMenu"],
        [data-testid="stDeployButton"],
        [data-testid="stDecoration"],
        #MainMenu,
        footer {
            display: none !important;
        }

        .block-container {
            max-width: 1280px;
            padding: 24px 32px 64px !important;
        }

        /* Frosted sidebar panel */
        section[data-testid="stSidebar"] {
            background: rgba(255, 255, 255, 0.76) !important;
            backdrop-filter: blur(14px) saturate(140%);
            -webkit-backdrop-filter: blur(14px) saturate(140%);
            border-right: 1px solid var(--hairline);
        }
        @supports not (backdrop-filter: blur(1px)) {
            section[data-testid="stSidebar"] { background: #ffffff !important; }
        }

        /* Hack: sticky 56px top app bar */
        div[data-testid="stElementContainer"]:has(.topbar) {
            position: sticky;
            top: 8px;
            z-index: 50;
        }
        .topbar {
            min-height: 56px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            padding: 8px 16px;
            background: rgba(255, 255, 255, 0.78);
            backdrop-filter: blur(16px) saturate(150%);
            -webkit-backdrop-filter: blur(16px) saturate(150%);
            border: 1px solid var(--glass-border);
            box-shadow: 0 0 0 1px var(--hairline), var(--shadow);
            border-radius: var(--r-card);
            box-sizing: border-box;
        }
        @supports not (backdrop-filter: blur(1px)) {
            .topbar { background: #ffffff; }
        }
        .topbar-left {
            display: flex;
            align-items: center;
            gap: 12px;
            min-width: 0;
        }
        .brand-mark {
            width: 28px;
            height: 28px;
            border-radius: 8px;
            background: var(--accent);
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
            box-shadow: 0 2px 8px rgba(79, 70, 229, 0.28);
        }
        .topbar-title {
            font-size: 18px;
            font-weight: 600;
            letter-spacing: -0.01em;
            color: var(--ink);
            line-height: 1.2;
            margin: 0;
        }
        .topbar-sub {
            font-size: 12.5px;
            color: var(--ink-muted);
            line-height: 1.25;
            margin: 0;
        }
        .topbar-right {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }

        /* Section headers with numbered indigo eyebrows */
        .sec-head {
            margin: 24px 0 12px 0;
        }
        .sec-eyebrow {
            font-size: 11px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: var(--accent);
            line-height: 1.2;
            margin: 0 0 4px 0;
        }
        .sec-title {
            font-size: 20px;
            font-weight: 600;
            letter-spacing: -0.01em;
            color: var(--ink);
            line-height: 1.25;
            margin: 0;
        }
        .sec-desc {
            font-size: 13.5px;
            color: var(--ink-muted);
            margin: 2px 0 0 0;
        }

        /* Equal-height Bento columns & cards (Streamlit 1.64 wraps st.container in stLayoutWrapper) */
        div[data-testid="stHorizontalBlock"] {
            align-items: stretch !important;
        }
        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
            display: flex;
            flex-direction: column;
        }
        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] > div,
        div[data-testid="stHorizontalBlock"] div[data-testid="stVerticalBlock"],
        div[data-testid="stHorizontalBlock"] div[data-testid="stLayoutWrapper"],
        div[data-testid="stHorizontalBlock"] div[data-testid="stElementContainer"],
        div[data-testid="stHorizontalBlock"] div[data-testid="stMarkdown"],
        div[data-testid="stHorizontalBlock"] div[data-testid="stMarkdownContainer"] {
            display: flex;
            flex-direction: column;
            flex: 1 1 auto;
        }
        /* Inside scenario cards, keep action buttons/expanders compact at the bottom while the top brief stretches */
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-header-row) > div[data-testid="stElementContainer"]:not(:has(.card-header-row)) {
            flex: 0 0 auto !important;
        }
        .card-note-box {
            flex: 1 1 auto;
        }

        /* Glass Bento tiles */
        .bento-tile {
            background: var(--glass-bg);
            backdrop-filter: blur(14px) saturate(140%);
            -webkit-backdrop-filter: blur(14px) saturate(140%);
            border: 1px solid var(--glass-border);
            box-shadow: 0 0 0 1px var(--hairline), var(--shadow);
            border-radius: var(--r-tile);
            padding: 16px 20px;
            height: 100%;
            box-sizing: border-box;
            transition: transform 180ms ease, box-shadow 180ms ease;
        }
        .bento-tile:hover {
            transform: translateY(-2px);
            box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.08), var(--shadow-hover);
        }
        .bento-tile-solid {
            background: var(--glass-solid);
            backdrop-filter: none;
            -webkit-backdrop-filter: none;
        }
        .bento-tile-solid:hover {
            transform: none;
        }
        .bento-tile-top-green { border-top: 3px solid var(--green); }
        .bento-tile-top-amber { border-top: 3px solid var(--amber); }

        .kpi-tile {
            padding: 14px 18px;
            height: 118px;
            min-height: 118px;
            max-height: 120px;
            display: flex;
            flex-direction: column;
            justify-content: space-between;
        }
        @supports not (backdrop-filter: blur(1px)) {
            .bento-tile { background: #ffffff; }
        }

        /* Hack: style Streamlit 1.64 bordered stVerticalBlock containers (matched strictly via direct > child scope markers so outer page block is untouched) */
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .ks-tile-scope),
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-green),
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-amber),
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-red),
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-slate),
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .audit-table-scope) {
            position: relative;
            overflow: hidden;
            height: 100%;
            background: var(--glass-bg);
            backdrop-filter: blur(14px) saturate(140%);
            -webkit-backdrop-filter: blur(14px) saturate(140%);
            border: 1px solid var(--glass-border) !important;
            box-shadow: 0 0 0 1px var(--hairline), var(--shadow);
            border-radius: var(--r-card) !important;
            padding: 16px 18px;
            box-sizing: border-box;
            transition: transform 180ms ease, box-shadow 180ms ease;
        }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-green):hover,
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-amber):hover,
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-red):hover,
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-slate):hover {
            transform: translateY(-2px);
            box-shadow: 0 0 0 1px rgba(15, 23, 42, 0.08), var(--shadow-hover);
        }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .ks-tile-scope) {
            border-radius: var(--r-tile) !important;
            height: 118px !important;
            min-height: 118px !important;
            max-height: 120px !important;
            padding: 14px 16px !important;
        }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .ks-paused-flag) {
            border-color: rgba(220, 38, 38, 0.34) !important;
            box-shadow:
                0 0 0 1px rgba(220, 38, 38, 0.14),
                0 0 24px rgba(220, 38, 38, 0.14),
                var(--shadow);
        }

        /* 4px status-colored LEFT accent bar via ::before pseudo-element clipped to rounded corners */
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-green)::before,
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-amber)::before,
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-red)::before,
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-slate)::before {
            content: "";
            position: absolute;
            left: 0;
            top: 0;
            bottom: 0;
            width: 4px;
            z-index: 2;
        }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-green)::before { background: var(--green); }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-amber)::before { background: var(--amber); }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-red)::before { background: var(--red); }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-slate)::before { background: var(--slate-400); }

        /* Near-solid white surface for dense Audit Log container (no glass behind tables) */
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .audit-table-scope) {
            background: var(--glass-solid) !important;
            backdrop-filter: none !important;
            -webkit-backdrop-filter: none !important;
            border-radius: var(--r-tile) !important;
            padding: 16px 20px !important;
        }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .undo-btn-scope) div[data-testid="stButton"] > button {
            background: rgba(255, 255, 255, 0.85) !important;
            border: 1px solid rgba(220, 38, 38, 0.28) !important;
            color: var(--red) !important;
        }
        div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .undo-btn-scope) div[data-testid="stButton"] > button:hover {
            background: var(--red-tint) !important;
            border-color: rgba(220, 38, 38, 0.45) !important;
        }
        @supports not (backdrop-filter: blur(1px)) {
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .ks-tile-scope),
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-green),
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-amber),
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-red),
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-slate) { background: #ffffff; }
        }

        /* Type scale */
        .t-label {
            font-size: 11px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: var(--ink-muted);
            line-height: 1.25;
            margin: 0;
        }
        .t-kpi-num {
            font-size: 32px;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            letter-spacing: -0.025em;
            color: var(--ink);
            line-height: 1.05;
            margin: 0;
        }
        .t-card-title {
            font-size: 16px;
            font-weight: 600;
            letter-spacing: -0.01em;
            color: var(--ink);
            line-height: 1.25;
            margin: 0;
        }
        .t-body {
            font-size: 14px;
            font-weight: 400;
            color: var(--ink-body);
            line-height: 1.55;
            margin: 0;
        }
        .t-mono, code, pre {
            font-family: 'JetBrains Mono', ui-monospace, monospace !important;
            font-variant-numeric: tabular-nums;
        }
        .sku-mono {
            font-family: 'JetBrains Mono', ui-monospace, monospace;
            font-size: 11px;
            font-weight: 500;
            color: var(--ink-body);
            background: rgba(15, 23, 42, 0.06);
            padding: 1px 6px;
            border-radius: 6px;
            white-space: nowrap;
            display: inline-block;
        }

        /* Thumbnails */
        .prod-thumb {
            width: 56px;
            height: 56px;
            border-radius: 8px;
            object-fit: cover;
            background: #F1F5F9;
            border: 1px solid rgba(15, 23, 42, 0.08);
            flex-shrink: 0;
            display: block;
        }
        .thumb-36 {
            width: 36px;
            height: 36px;
            border-radius: 8px;
            object-fit: cover;
            background: #F1F5F9;
            border: 1px solid rgba(15, 23, 42, 0.08);
            flex-shrink: 0;
            display: block;
        }
        .thumb-28 {
            width: 28px;
            height: 28px;
            border-radius: 6px;
            object-fit: cover;
            background: #F1F5F9;
            border: 1px solid rgba(15, 23, 42, 0.08);
            flex-shrink: 0;
            display: block;
        }
        .card-header-row {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 12px;
        }
        .card-header-left {
            display: flex;
            align-items: center;
            gap: 12px;
            min-width: 0;
        }
        .card-title-stack {
            display: flex;
            flex-direction: column;
            gap: 3px;
            min-width: 0;
        }
        .card-title-group {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
            min-width: 0;
        }
        .card-vendor {
            font-size: 12.5px;
            font-weight: 500;
            color: var(--ink-muted);
            line-height: 1.35;
            white-space: normal;
            word-break: break-word;
        }

        /* Standardized Status Pills (24px tall, dot + label) */
        .pill {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            height: 24px;
            min-width: 104px;
            padding: 0 10px;
            border-radius: 999px;
            font-size: 11.5px;
            font-weight: 600;
            white-space: nowrap;
            box-sizing: border-box;
            flex-shrink: 0;
        }
        .pill-compact {
            min-width: 0;
            padding: 0 9px;
        }
        .pill-dot {
            width: 6.5px;
            height: 6.5px;
            border-radius: 999px;
            display: inline-block;
            flex-shrink: 0;
        }
        .pill-green { background: var(--green-tint); color: var(--green-strong); }
        .pill-amber { background: var(--amber-tint); color: var(--amber-strong); }
        .pill-red { background: var(--red-tint); color: var(--red-strong); }
        .pill-indigo { background: var(--accent-tint); color: var(--accent); }
        .pill-neutral { background: rgba(15, 23, 42, 0.06); color: var(--ink-body); }

        .dot-green { background: var(--green); }
        .dot-amber { background: var(--amber); }
        .dot-red { background: var(--red); }
        .dot-indigo { background: var(--accent); }
        .dot-neutral { background: var(--ink-muted); }

        .progress-track {
            width: 100%;
            height: 5px;
            border-radius: 999px;
            background: rgba(15, 23, 42, 0.08);
            overflow: hidden;
            margin: 6px 0 4px 0;
        }
        .progress-fill {
            height: 100%;
            border-radius: 999px;
            background: var(--accent);
            transition: width 200ms ease;
        }
        .progress-fill-warn { background: var(--amber); }

        .mini-row {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 6px;
            margin-top: 8px;
        }
        .mini-box {
            background: rgba(255, 255, 255, 0.72);
            border: 1px solid var(--hairline);
            border-radius: 10px;
            padding: 6px 4px;
            text-align: center;
        }
        .mini-val {
            font-size: 18px;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            color: var(--ink);
            line-height: 1.1;
        }
        .mini-lbl {
            font-size: 10.5px;
            font-weight: 500;
            color: var(--ink-muted);
            margin-top: 2px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }

        /* Pipeline Strip */
        .pipeline {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            background: var(--glass-bg);
            backdrop-filter: blur(14px) saturate(140%);
            -webkit-backdrop-filter: blur(14px) saturate(140%);
            border: 1px solid var(--glass-border);
            box-shadow: 0 0 0 1px var(--hairline), var(--shadow);
            border-radius: 999px;
            padding: 7px 14px;
            flex-wrap: wrap;
            transition: background-color 200ms ease, border-color 200ms ease;
        }
        .pipeline-steps {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }
        .step-chip {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            font-size: 12px;
            font-weight: 600;
            color: var(--ink-body);
            background: rgba(255, 255, 255, 0.80);
            border: 1px solid var(--hairline);
            border-radius: 999px;
            padding: 4px 11px;
            white-space: nowrap;
            transition: color 200ms ease, background-color 200ms ease, border-color 200ms ease, opacity 200ms ease;
        }
        .step-chip-indigo {
            color: var(--accent);
            background: var(--accent-tint);
            border-color: var(--accent-border);
        }
        .step-chip-paused {
            color: var(--red-strong);
            background: var(--red-tint);
            border-color: rgba(220, 38, 38, 0.25);
        }
        .step-chip-muted { opacity: 0.40; filter: grayscale(1); }
        .step-arrow { color: var(--ink-muted); font-size: 12px; }
        .step-connector-dashed {
            width: 18px;
            height: 0;
            border-top: 1.5px dashed #cbd5e1;
            display: inline-block;
        }
        .halted-caption {
            font-size: 11.5px;
            font-weight: 600;
            color: var(--red-strong);
            margin-left: auto;
            white-space: nowrap;
        }

        /* Boundary Matrix equal-height tiles */
        .matrix-tile {
            border-radius: var(--r-card);
            padding: 16px 20px;
            height: 100%;
            min-height: 204px;
            box-sizing: border-box;
            border: 1px solid var(--glass-border);
            box-shadow: 0 0 0 1px var(--hairline), var(--shadow);
            backdrop-filter: blur(14px) saturate(140%);
            -webkit-backdrop-filter: blur(14px) saturate(140%);
        }
        .matrix-green { background: linear-gradient(180deg, var(--green-matrix), var(--glass-bg)); border-top: 3px solid var(--green); }
        .matrix-amber { background: linear-gradient(180deg, var(--amber-matrix), var(--glass-bg)); border-top: 3px solid var(--amber); }
        .matrix-red { background: linear-gradient(180deg, var(--red-matrix), var(--glass-bg)); border-top: 3px solid var(--red); }
        .matrix-head {
            display: flex;
            align-items: center;
            gap: 8px;
            font-size: 15px;
            font-weight: 600;
            color: var(--ink);
            margin-bottom: 10px;
        }
        .matrix-list {
            margin: 0;
            padding-left: 18px;
            font-size: 13.5px;
            line-height: 1.55;
            color: var(--ink-body);
        }

        /* Scenario metric pills */
        .metric-strip {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 8px;
            margin: 14px 0 12px 0;
        }
        .metric-cell {
            background: rgba(255, 255, 255, 0.80);
            border: 1px solid rgba(15, 23, 42, 0.07);
            border-radius: var(--r-inner);
            padding: 9px 11px;
        }
        .metric-lbl {
            font-size: 10.5px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            color: var(--ink-muted);
            line-height: 1.2;
        }
        .metric-val {
            font-size: 15px;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            color: var(--ink);
            margin-top: 3px;
            line-height: 1.2;
        }
        .val-amber { color: var(--amber-strong) !important; }
        .val-red { color: var(--red-strong) !important; }

        /* Full-visibility AI Brief panel (no clipped company/unit text) */
        .card-note-box {
            background: rgba(248, 250, 252, 0.92);
            border: 1px solid rgba(15, 23, 42, 0.06);
            border-radius: 10px;
            padding: 10px 12px;
            margin: 0 0 12px 0;
        }
        .card-note-head {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 8px;
            flex-wrap: wrap;
            margin-bottom: 6px;
        }
        .card-note-kicker {
            font-size: 10.5px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: var(--ink-muted);
        }
        .card-note-text,
        .note-clamp-1,
        .note-clamp-2 {
            font-size: 13.5px;
            line-height: 1.55;
            color: var(--ink-body);
            white-space: normal;
            overflow: visible;
            word-break: break-word;
            margin: 0;
        }

        .callout {
            display: flex;
            align-items: flex-start;
            gap: 8px;
            background: rgba(255, 255, 255, 0.80);
            border: 1px solid var(--hairline);
            border-left-width: 3px;
            border-radius: 10px;
            padding: 8px 12px;
            font-size: 13px;
            color: var(--ink);
            line-height: 1.45;
            white-space: normal;
            overflow: visible;
        }
        .callout-red { border-left-color: var(--red); background: rgba(220, 38, 38, 0.06); }

        /* Approval Inbox slim full-width rows */
        .inbox-empty-row {
            min-height: 56px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 12px 20px;
        }
        .inbox-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            padding: 12px 4px;
            border-top: 1px solid #f1f5f9;
        }
        .inbox-row:first-child { border-top: none; }
        .inbox-row-left {
            display: flex;
            align-items: center;
            gap: 12px;
            min-width: 0;
            flex: 1 1 auto;
        }
        .inbox-row-meta {
            display: flex;
            align-items: center;
            gap: 8px;
            flex-wrap: wrap;
        }
        .inbox-reason {
            font-size: 13px;
            color: var(--ink-body);
            white-space: normal;
            overflow: visible;
            line-height: 1.45;
            margin: 2px 0 0 0;
            max-width: 720px;
        }
        .inbox-row-right {
            display: flex;
            align-items: center;
            gap: 14px;
            flex-shrink: 0;
        }
        .inbox-val {
            font-size: 14px;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            color: var(--ink);
        }

        /* Card Checks Table + KV fallback */
        .checks-tbl {
            width: 100%;
            border-collapse: collapse;
            font-size: 12.5px;
            margin-bottom: 8px;
        }
        .checks-tbl th {
            text-align: left;
            font-size: 10.5px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: var(--ink-muted);
            padding: 6px 8px;
            border-bottom: 1px solid #e2e8f0;
        }
        .checks-tbl td {
            padding: 7px 8px;
            border-bottom: 1px solid #f1f5f9;
            color: var(--ink-body);
            vertical-align: middle;
        }
        .checks-tbl tr:last-child td { border-bottom: none; }
        .checks-note-bar {
            background: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 8px 10px;
            font-size: 12.5px;
            color: var(--ink);
            margin-top: 6px;
        }

        /* Custom HTML Audit Log Table (near-solid white, sticky header, 56px rows) */
        .audit-outer {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
            overflow: hidden;
            box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
        }
        .audit-scroll-wrap {
            max-height: 380px;
            overflow-y: auto;
            overflow-x: hidden;
        }
        .audit-tbl {
            width: 100%;
            table-layout: fixed;
            border-collapse: collapse;
            background: #ffffff;
        }
        .audit-tbl thead th {
            position: sticky;
            top: 0;
            z-index: 5;
            background: #f8fafc;
            font-size: 11px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: var(--ink-muted);
            text-align: left;
            padding: 11px 12px;
            border-bottom: 1px solid #e2e8f0;
        }
        .audit-tbl thead th.num-col { text-align: right; }
        .audit-tbl tbody tr {
            height: 56px;
            border-bottom: 1px solid #f1f5f9;
            transition: background-color 150ms ease;
        }
        .audit-tbl tbody tr:last-child { border-bottom: none; }
        .audit-tbl tbody tr:hover { background-color: #f8fafc; }
        .audit-tbl tbody td {
            padding: 10px 12px;
            vertical-align: middle;
            font-size: 13.5px;
            color: var(--ink-body);
        }
        .audit-time-main {
            font-size: 13px;
            font-weight: 600;
            font-variant-numeric: tabular-nums;
            color: var(--ink);
            line-height: 1.25;
        }
        .audit-time-sub {
            font-size: 11px;
            color: var(--ink-muted);
            line-height: 1.25;
        }
        .audit-prod-cell {
            display: flex;
            align-items: center;
            gap: 10px;
            min-width: 0;
        }
        .audit-prod-name {
            font-size: 13.5px;
            font-weight: 600;
            color: var(--ink);
            line-height: 1.25;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .audit-reason-clamp {
            white-space: normal;
            overflow: visible;
            word-break: break-word;
            line-height: 1.45;
            font-size: 13px;
            color: var(--ink-body);
        }
        .audit-temp-cell {
            font-family: 'JetBrains Mono', ui-monospace, monospace;
            font-size: 13px;
            font-variant-numeric: tabular-nums;
            text-align: right;
            color: var(--ink);
        }
        .audit-empty {
            height: 120px;
            display: flex;
            flex-direction: column;
            align-items: center;
            justify-content: center;
            gap: 6px;
            color: var(--ink-muted);
            font-size: 13.5px;
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
        }

        .empty-state {
            text-align: center;
            padding: 20px 12px;
            color: var(--ink-muted);
            font-size: 13.5px;
        }
        .empty-icon { font-size: 20px; opacity: 0.7; margin-bottom: 4px; }

        /* Expanders & slate-50 Tool Trace */
        div[data-testid="stExpander"] {
            background: rgba(255, 255, 255, 0.60);
            border: 1px solid var(--hairline) !important;
            border-radius: var(--r-inner) !important;
        }
        div[data-testid="stExpander"] summary p {
            font-size: 13px !important;
            font-weight: 500 !important;
            color: var(--ink-body) !important;
        }
        div[data-testid="stExpander"] summary:hover { color: var(--accent) !important; }
        div[data-testid="stJson"] {
            background: #f8fafc !important;
            color: #0f172a !important;
            border: 1px solid #e2e8f0;
            border-radius: var(--r-inner);
            padding: 10px 12px;
            font-family: 'JetBrains Mono', ui-monospace, monospace !important;
            font-size: 12px !important;
            overflow-x: auto;
        }

        .chip-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
        .fact-chip {
            font-size: 11.5px;
            font-weight: 500;
            padding: 3px 8px;
            border-radius: 999px;
            display: inline-flex;
            align-items: center;
            gap: 4px;
        }
        .fact-ok { background: var(--green-tint); color: var(--green-strong); }
        .fact-miss { background: var(--amber-tint); color: var(--amber-strong); }

        /* Hack: unify buttons & selectbox to 38px height, 10px radius, indigo accent */
        div[data-testid="stButton"] > button,
        div[data-testid="stDownloadButton"] > button {
            height: 38px !important;
            min-height: 38px !important;
            border-radius: 10px !important;
            font-size: 13.5px !important;
            font-weight: 600 !important;
            transition: transform 160ms ease, background-color 160ms ease, border-color 160ms ease, box-shadow 160ms ease;
        }
        div[data-testid="stButton"] > button[kind="primary"] {
            background-color: var(--accent) !important;
            border-color: var(--accent) !important;
            color: #ffffff !important;
        }
        div[data-testid="stButton"] > button[kind="primary"]:hover {
            background-color: var(--accent-hover) !important;
            border-color: var(--accent-hover) !important;
            box-shadow: 0 4px 12px rgba(79, 70, 229, 0.25);
        }
        div[data-testid="stButton"] > button[kind="secondary"],
        div[data-testid="stDownloadButton"] > button {
            background: rgba(255, 255, 255, 0.80) !important;
            border: 1px solid var(--hairline) !important;
            color: var(--ink) !important;
        }
        div[data-testid="stButton"] > button[kind="secondary"]:hover,
        div[data-testid="stDownloadButton"] > button:hover {
            border-color: var(--accent-border) !important;
            color: var(--accent) !important;
        }
        div[data-testid="stButton"] > button:active { transform: scale(0.99); }
        div[data-testid="stButton"] > button:focus-visible,
        div[data-testid="stDownloadButton"] > button:focus-visible,
        input:focus-visible {
            outline: 2px solid var(--accent) !important;
            outline-offset: 2px !important;
        }

        div[data-baseweb="select"] > div {
            min-height: 38px !important;
            height: 38px !important;
            border-radius: 10px !important;
            background: rgba(255, 255, 255, 0.80) !important;
            border-color: var(--hairline) !important;
            display: flex !important;
            align-items: center !important;
        }
        div[data-baseweb="select"] > div:focus-within,
        div[data-baseweb="input"]:focus-within {
            border-color: var(--accent) !important;
            box-shadow: 0 0 0 2px rgba(79, 70, 229, 0.16) !important;
        }
        div[data-baseweb="tag"] {
            background-color: var(--accent-tint) !important;
            color: var(--accent) !important;
            border: 1px solid var(--accent-border) !important;
        }

        div[data-testid="stSlider"] div[role="slider"] {
            background-color: var(--accent) !important;
            border-color: var(--accent) !important;
            box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.16) !important;
        }
        div[data-testid="stSlider"] [data-baseweb="slider"] > div > div > div {
            background-color: var(--accent) !important;
        }
        div[data-testid="stSlider"] [data-testid="stThumbValue"] {
            color: var(--accent) !important;
        }
        div[data-testid="stToggle"] input:checked + div,
        div[data-testid="stCheckbox"] input[role="switch"]:checked + div {
            background-color: var(--accent) !important;
        }

        .gap-12 { height: 12px; }
        .gap-16 { height: 16px; }
        .gap-24 { height: 24px; }

        .side-group {
            font-size: 11px;
            font-weight: 600;
            letter-spacing: 0.08em;
            font-variant: small-caps;
            color: var(--ink-muted);
            margin: 16px 0 8px 0;
        }

        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after { transition: none !important; animation: none !important; }
            .bento-tile:hover,
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-green):hover,
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-amber):hover,
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-red):hover,
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .card-bar-slate):hover { transform: none !important; }
        }

        /* Prevent fixed expand-sidebar toggle from overlapping topbar on narrow/laptop screens when collapsed */
        @media (max-width: 1360px) {
            [data-testid="stAppViewContainer"]:has([data-testid="stExpandSidebarButton"]) .block-container {
                padding-top: 56px !important;
            }
        }

        @media (max-width: 1100px) {
            .audit-scroll-wrap { overflow-x: auto; }
            .audit-tbl { min-width: 820px; }
        }

        @media (max-width: 900px) {
            .block-container { padding: 56px 12px 48px !important; }
            div[data-testid="stElementContainer"]:has(.topbar) { position: static !important; }
            .topbar { flex-direction: column; align-items: flex-start; gap: 10px; }
            div[data-testid="stHorizontalBlock"] {
                flex-direction: column !important;
                gap: 12px !important;
            }
            div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"] {
                width: 100% !important;
                flex: 1 1 100% !important;
            }
            .kpi-tile,
            div[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .ks-tile-scope) {
                height: auto !important;
                min-height: 0 !important;
                max-height: none !important;
            }
            .mini-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            .metric-strip { grid-template-columns: 1fr; }
            .pipeline { border-radius: 16px; justify-content: flex-start; }
            .step-arrow, .step-connector-dashed { display: none; }
            .inbox-row { flex-direction: column; align-items: flex-start; }
            .inbox-reason { max-width: 100%; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def pill(label: str, tone: str = "neutral", compact: bool = False) -> str:
    """Standardized 24px soft-tint status pill with dot + text label."""
    safe = html.escape(str(label))
    cls = "pill pill-compact" if compact else "pill"
    return (
        f'<span class="{cls} pill-{tone}">'
        f'<span class="pill-dot dot-{tone}"></span>{safe}</span>'
    )


def tile(inner_html: str, extra_class: str = "") -> str:
    """Render a frosted-glass Bento tile."""
    return f'<div class="bento-tile {extra_class}">{inner_html}</div>'


def callout(message: str, tone: str = "red", icon: str = "⊘") -> str:
    """Slim single-line glass callout."""
    safe_msg = html.escape(message)
    return (
        f'<div class="callout callout-{tone}" title="{safe_msg}">'
        f'<span style="font-weight:600; flex-shrink:0;">{html.escape(icon)}</span>'
        f'<span style="overflow:hidden; text-overflow:ellipsis;">{safe_msg}</span></div>'
    )


def section_header(eyebrow: str, title: str, desc: str = "") -> str:
    desc_html = f'<p class="sec-desc">{html.escape(desc)}</p>' if desc else ""
    return (
        f'<div class="sec-head">'
        f'<p class="sec-eyebrow">{html.escape(eyebrow)}</p>'
        f'<p class="sec-title">{html.escape(title)}</p>'
        f'{desc_html}'
        f'</div>'
    )


def topbar(global_pause: bool, active_key_ok: bool) -> str:
    """Slim 56px top app bar with inline SVG shield, chips, and read-only KS pill."""
    try:
        ks_pill = pill("PAUSED", "red", compact=True) if global_pause else pill("ACTIVE", "green", compact=True)
        gem_chip = pill("AI Engine Ready", "neutral", compact=True) if active_key_ok else ""
        return (
            f'<div class="topbar">'
            f'<div class="topbar-left">'
            f'<span class="brand-mark">{_SHIELD_MARK_SVG}</span>'
            f'<div>'
            f'<p class="topbar-title">Scorpio Auto-PO Control Tower</p>'
            f'<p class="topbar-sub">B2B procurement governance</p>'
            f'</div>'
            f'</div>'
            f'<div class="topbar-right">'
            f'{pill("LangGraph Engine", "neutral", compact=True)}'
            f'{pill("4 Excel ERP files", "neutral", compact=True)}'
            f'{gem_chip}'
            f'{ks_pill}'
            f'</div>'
            f'</div>'
        )
    except Exception:
        return '<div class="topbar"><p class="topbar-title">Scorpio Auto-PO Control Tower</p></div>'


def card_header(res: dict[str, Any], badge_html: str) -> str:
    """Render card header flex row: [56x56 thumb] [title + SKU + full supplier name] ... [status badge]."""
    uri = thumb_uri(res["item_name"])
    safe_name = html.escape(res["item_name"])
    safe_sku = html.escape(res["sku"])
    trace = res.get("tool_trace", {})
    risk_info = trace.get("check_supplier_risk", {}) if isinstance(trace, dict) else {}
    sup_name = str(risk_info.get("supplier_name") or "").strip()
    sup_id = str(res.get("supplier_id") or "").strip()
    dept_id = str(res.get("dept_id") or "").strip()
    vendor_parts = [p for p in (sup_name or (f"Supplier {sup_id}" if sup_id else ""), sup_id if sup_name else "", dept_id) if p]
    vendor_line = " · ".join(vendor_parts)
    vendor_html = f'<div class="card-vendor">{html.escape(vendor_line)}</div>' if vendor_line else ""
    return (
        f'<div class="card-header-row">'
        f'<div class="card-header-left">'
        f'<img class="prod-thumb" src="{uri}" alt="{safe_name}" />'
        f'<div class="card-title-stack">'
        f'<div class="card-title-group">'
        f'<span class="t-card-title">{safe_name}</span>'
        f'<span class="sku-mono">{safe_sku}</span>'
        f'</div>'
        f'{vendor_html}'
        f'</div>'
        f'</div>'
        f'{badge_html}'
        f'</div>'
    )


def checks_table_html(res: dict[str, Any]) -> str:
    """Render structured Check | Result | Detail table from existing tool_trace data."""
    try:
        trace = res.get("tool_trace", {})
        rows: list[tuple[str, str, str, str]] = []

        if "kill_switch" in trace:
            ks = trace["kill_switch"]
            rows.append((
                "Kill Switch Gate",
                "FAIL",
                "red",
                f"{ks.get('scope', 'Active')} halted evaluation",
            ))
        else:
            rows.append(("Kill Switch Gate", "PASS", "green", "Active — cleared"))

        if "check_inventory" in trace:
            inv = trace["check_inventory"]
            ok = bool(inv.get("needs_reorder", False))
            rows.append((
                "Inventory",
                "PASS" if ok else "INFO",
                "green" if ok else "neutral",
                f"{inv.get('current_stock', 0)} / {inv.get('reorder_level', 0)} {inv.get('system_uom', '')} · Order {inv.get('order_qty', 0)}",
            ))

        if "check_open_pos" in trace:
            op = trace["check_open_pos"]
            if op.get("has_open_po"):
                po = (op.get("open_pos") or [{}])[0]
                rows.append((
                    "Open POs",
                    "FAIL",
                    "red",
                    f"{po.get('po_id', 'OPEN')} open ({po.get('created_at', '')})",
                ))
            else:
                rows.append(("Open POs", "PASS", "green", "No open duplicate PO"))

        if "check_supplier_risk" in trace:
            rk = trace["check_supplier_risk"]
            flag = str(rk.get("risk_flag", "LOW")).upper()
            tone = "green" if flag == "LOW" else ("amber" if flag == "MEDIUM" else "red")
            res_lbl = "PASS" if flag == "LOW" else "WARN"
            rows.append((
                "Supplier Risk",
                res_lbl,
                tone,
                f"{flag} · {rk.get('supplier_name', rk.get('supplier_id', ''))}",
            ))

        if "get_price_history" in trace:
            pr = trace["get_price_history"]
            spike = bool(pr.get("price_spike_flag", False))
            pct = pr.get("price_variance_pct", 0)
            rows.append((
                "Price History",
                "WARN" if spike else "PASS",
                "amber" if spike else "green",
                f"{pct:+g}% · ₹{float(pr.get('current_quoted_price', 0)):,.0f} vs ₹{float(pr.get('last_order_price', 0)):,.0f}",
            ))

        if "verify_uom_and_catalog" in trace:
            uom = trace["verify_uom_and_catalog"]
            matched = bool(uom.get("uom_match", True))
            detail = (
                f"{uom.get('system_uom', '')} == {uom.get('supplier_uom', '')}"
                if matched
                else uom.get("ambiguity_note") or f"{uom.get('system_uom', '')} vs {uom.get('supplier_uom', '')}"
            )
            rows.append(("UoM & Catalog", "PASS" if matched else "WARN", "green" if matched else "amber", detail))

        if "check_budget" in trace:
            bg = trace["check_budget"]
            in_b = bool(bg.get("within_budget", True))
            in_lim = bool(bg.get("within_auto_limit", True))
            if not in_b:
                r_lbl, r_tone = "FAIL", "red"
                b_det = f"₹{float(bg.get('requested_amount', 0)):,.0f} > ₹{float(bg.get('remaining_budget', 0)):,.0f} budget"
            elif not in_lim:
                r_lbl, r_tone = "WARN", "amber"
                b_det = f"₹{float(bg.get('requested_amount', 0)):,.0f} > ₹{float(bg.get('auto_po_limit', 0)):,.0f} limit (Assumption)"
            else:
                r_lbl, r_tone = "PASS", "green"
                b_det = f"₹{float(bg.get('requested_amount', 0)):,.0f} ≤ ₹{float(bg.get('auto_po_limit', 0)):,.0f} limit (Assumption)"
            rows.append(("Budget & Limit", r_lbl, r_tone, b_det))

        trs = "".join(
            f'<tr>'
            f'<td style="font-weight:600; color:var(--ink); width:26%;">{html.escape(chk)}</td>'
            f'<td style="width:18%;">{pill(res_lbl, tone, compact=True)}</td>'
            f'<td>{html.escape(str(det))}</td>'
            f'</tr>'
            for chk, res_lbl, tone, det in rows
        )
        safe_note = html.escape(str(res.get("note", "")))
        return (
            f'<table class="checks-tbl">'
            f'<thead><tr><th>Check</th><th>Result</th><th>Detail</th></tr></thead>'
            f'<tbody>{trs}</tbody></table>'
            f'<div class="checks-note-bar"><strong>Draft note:</strong> {safe_note} '
            f'<span style="color:var(--ink-muted);">· Status: <span class="t-mono">{html.escape(str(res.get("po_status", "")))}</span> '
            f'· Temp {float(res.get("llm_temp", 0.0)):.1f}</span></div>'
        )
    except Exception:
        return (
            f'<p class="t-body"><strong>Note:</strong> {html.escape(str(res.get("note", "")))}</p>'
            f'<p class="t-body"><strong>Reason:</strong> {html.escape(str(res.get("reason", "")))}</p>'
        )


def inbox_rows_html(amber_pending: list[dict[str, Any]]) -> str:
    """Render slim full-width Approval Inbox tile above the Audit Log (display-only)."""
    try:
        cnt = len(amber_pending)
        cnt_pill = pill(f"{cnt} pending", "amber" if cnt else "neutral", compact=True)
        if not amber_pending:
            return (
                '<div class="bento-tile inbox-empty-row">'
                '<div style="display:flex; align-items:center; gap:10px;">'
                '<span class="t-label">Approval Inbox</span>'
                '<span style="color:var(--ink-muted); font-size:13.5px;">✓ No pending approvals</span>'
                '</div>'
                f'{cnt_pill}'
                '</div>'
            )

        rows_html = "".join(
            f'<div class="inbox-row">'
            f'<div class="inbox-row-left">'
            f'<img class="thumb-36" src="{thumb_uri(r["item_name"])}" alt="{html.escape(r["item_name"])}" />'
            f'<div style="min-width:0;">'
            f'<div class="inbox-row-meta">'
            f'<strong style="font-size:14px; color:var(--ink);">{html.escape(r["item_name"])}</strong>'
            f'<span class="sku-mono">{html.escape(r["sku"])}</span>'
            f'</div>'
            f'<p class="inbox-reason" title="{html.escape(r["reason"])}">{html.escape(r["reason"])}</p>'
            f'</div>'
            f'</div>'
            f'<div class="inbox-row-right">'
            f'<span class="inbox-val">{html.escape(format_inr(r["total_amount"]))}</span>'
            f'{pill("Pending", "amber", compact=True)}'
            f'</div>'
            f'</div>'
            for r in amber_pending
        )
        return tile(
            f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">'
            f'<p class="t-label">Approval Inbox · Escalated items</p>{cnt_pill}</div>'
            f'{rows_html}'
        )
    except Exception:
        return tile('<p class="t-label">Approval Inbox</p><p class="t-body">Unable to render inbox preview.</p>')


def _format_audit_time(ts_raw: Any) -> tuple[str, str]:
    s = str(ts_raw or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(s[:19], fmt)
            return dt.strftime("%H:%M:%S"), dt.strftime("%d %b %Y")
        except Exception:
            continue
    return s or "—", ""


def _decision_pill_html(raw: Any) -> str:
    val = str(raw or "").strip()
    key = val.upper()
    mapping = {
        "AUTO_PO": ("Auto-PO", "green"),
        "HUMAN_APPROVAL": ("Needs approval", "amber"),
        "BLOCKED": ("Blocked", "red"),
        "PAUSED_BY_KILL_SWITCH": ("Paused", "red"),
        "NO_ACTION": ("Stock sufficient", "neutral"),
    }
    lbl, tone = mapping.get(key, (val or "—", "neutral"))
    return pill(lbl, tone, compact=True)


def _status_pill_html(raw: Any) -> str:
    val = str(raw or "").strip()
    key = val.upper()
    mapping = {
        "PENDING_APPROVAL": ("Pending", "amber"),
        "APPROVED": ("Approved", "green"),
        "REJECTED": ("Rejected", "red"),
        "ROLLED_BACK": ("Rolled back", "neutral"),
        "DUPLICATE_BLOCKED": ("Duplicate blocked", "red"),
        "OVER_BUDGET_BLOCKED": ("Over budget", "red"),
        "PAUSED_BY_KILL_SWITCH": ("Paused", "red"),
        "AUTO_ORDERED": ("Auto-ordered", "green"),
        "STOCK_SUFFICIENT": ("Stock sufficient", "neutral"),
    }
    lbl, tone = mapping.get(key, (val or "—", "neutral"))
    return pill(lbl, tone, compact=True)


def audit_table_html(audit_df: pd.DataFrame) -> str:
    """Render full-width clean HTML Audit Log table with zero truncation at 1440px."""
    if audit_df.empty:
        return (
            '<div class="audit-empty">'
            '<span style="font-size:20px; opacity:0.65;">▤</span>'
            '<span>No audit entries yet</span>'
            '</div>'
        )

    rows_out: list[str] = []
    for _, row in audit_df.iterrows():
        t_main, t_sub = _format_audit_time(row.get("timestamp"))
        sku = str(row.get("sku", ""))
        item_name = str(row.get("item_name", sku))
        reason = str(row.get("reason", ""))
        temp_val = row.get("llm_temp", 0.0)
        try:
            temp_str = f"{float(temp_val):.1f}"
        except Exception:
            temp_str = str(temp_val)

        rows_out.append(
            f'<tr>'
            f'<td><div class="audit-time-main">{html.escape(t_main)}</div>'
            f'<div class="audit-time-sub">{html.escape(t_sub)}</div></td>'
            f'<td><div class="audit-prod-cell">'
            f'<img class="thumb-28" src="{thumb_uri(item_name)}" alt="{html.escape(item_name)}" />'
            f'<div style="min-width:0;">'
            f'<div class="audit-prod-name">{html.escape(item_name)}</div>'
            f'<span class="sku-mono">{html.escape(sku)}</span>'
            f'</div></div></td>'
            f'<td>{_decision_pill_html(row.get("decision"))}</td>'
            f'<td><div class="audit-reason-clamp" title="{html.escape(reason)}">{html.escape(reason)}</div></td>'
            f'<td class="audit-temp-cell">{html.escape(temp_str)}</td>'
            f'<td>{_status_pill_html(row.get("po_status"))}</td>'
            f'</tr>'
        )

    return (
        '<div class="audit-outer">'
        '<div class="audit-scroll-wrap">'
        '<table class="audit-tbl">'
        '<colgroup>'
        '<col style="width:14%;">'
        '<col style="width:22%;">'
        '<col style="width:14%;">'
        '<col style="width:30%;">'
        '<col style="width:6%;">'
        '<col style="width:14%;">'
        '</colgroup>'
        '<thead><tr>'
        '<th>Time</th>'
        '<th>Product</th>'
        '<th>Decision</th>'
        '<th>Reason</th>'
        '<th class="num-col">Temp</th>'
        '<th>Status</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows_out)}</tbody>'
        '</table>'
        '</div>'
        '</div>'
    )


def pipeline_strip(
    global_pause: bool,
    paused_categories: list[str],
    temp: float,
) -> str:
    """Reactive 4-step pipeline strip driven strictly by existing Kill Switch state."""
    temp_str = f"{float(temp):.1f}"
    if global_pause:
        strip_html = (
            '<div class="pipeline">'
            '<div class="pipeline-steps">'
            '<span class="step-chip step-chip-paused">⛔ 1. Kill Switch · PAUSED</span>'
            '<span class="step-connector-dashed"></span>'
            '<span class="step-chip step-chip-muted">2. 4 Excel ERP Checks</span>'
            '<span class="step-connector-dashed"></span>'
            '<span class="step-chip step-chip-muted">3. Traffic-Light Gate</span>'
            '<span class="step-connector-dashed"></span>'
            f'<span class="step-chip step-chip-muted">4. AI Draft (Temp {temp_str})</span>'
            '</div>'
            '<span class="halted-caption">Agent halted</span>'
            '</div>'
        )
    else:
        strip_html = (
            '<div class="pipeline">'
            '<div class="pipeline-steps">'
            '<span class="step-chip"><span class="pill-dot dot-green"></span>1. Kill Switch · ACTIVE</span>'
            '<span class="step-arrow">→</span>'
            '<span class="step-chip">2. 4 Excel ERP Checks</span>'
            '<span class="step-arrow">→</span>'
            '<span class="step-chip">3. Traffic-Light Gate</span>'
            '<span class="step-arrow">→</span>'
            f'<span class="step-chip step-chip-indigo">4. AI Draft (Temp {temp_str})</span>'
            '</div>'
            '</div>'
        )

    if paused_categories:
        cats = ", ".join(paused_categories)
        strip_html += (
            f'<div style="margin-top:8px;">'
            f'{pill(f"Paused: {cats}", "amber", compact=True)}'
            f'</div>'
        )
    return strip_html


def init_state() -> None:
    if "global_pause" not in st.session_state:
        st.session_state.global_pause = False
    if "paused_categories" not in st.session_state:
        st.session_state.paused_categories = []
    if "llm_temp" not in st.session_state:
        st.session_state.llm_temp = 0.0
    if "api_key_override" not in st.session_state:
        st.session_state.api_key_override = ""
    if "results" not in st.session_state:
        st.session_state.results = []
    if "sku_filter" not in st.session_state:
        st.session_state.sku_filter = "All 5 scenarios"
    if "auto_po_history" not in st.session_state:
        st.session_state.auto_po_history = {}


def compute_metrics(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Read-only display KPI calculations using tracked auto-POs."""
    history = st.session_state.auto_po_history
    if history:
        total_auto = len(history)
        kept = sum(1 for s in history.values() if s != "ROLLED_BACK")
        rate = (kept / total_auto) * 100.0
        nr_has_data = True
        nr_display = f"{rate:.0f}%"
        nr_sub = f"{kept}/{total_auto} kept · >98% target (Assumption)"
        nr_progress = rate
    else:
        nr_has_data = False
        nr_display = ""
        nr_sub = "Target: >98% (Assumption)"
        nr_progress = None

    prevented_total = sum(
        1 for r in results if r["decision"] in ("HUMAN_APPROVAL", "BLOCKED")
    )
    dup_cnt = sum(
        1 for r in results if r["decision"] == "BLOCKED" and "duplicate" in r["reason"].lower()
    )
    risk_cnt = sum(1 for r in results if "risk" in r["reason"].lower())
    price_cnt = sum(
        1 for r in results if "price" in r["reason"].lower() or "spike" in r["reason"].lower()
    )
    uom_cnt = sum(1 for r in results if "uom" in r["reason"].lower())
    return {
        "nr_has_data": nr_has_data,
        "nr_display": nr_display,
        "nr_sub": nr_sub,
        "nr_progress": nr_progress,
        "prevented_total": prevented_total,
        "dup_cnt": dup_cnt,
        "risk_cnt": risk_cnt,
        "price_cnt": price_cnt,
        "uom_cnt": uom_cnt,
    }


def _commit_evaluation_result(res: dict[str, Any]) -> None:
    """Persist AUTO_PO into ERP open_pos/budget, record audit log, and track Non-Reversal."""
    if res["decision"] == "AUTO_PO":
        po_id = record_po_in_erp(
            sku=res["sku"],
            supplier_id=res["supplier_id"],
            qty=res["order_qty"],
            uom=res["system_uom"],
            dept_id=res["dept_id"],
            total_amount=res["total_amount"],
            po_type="SCORPIO_AUTO",
        )
        res["erp_po_id"] = po_id
        st.session_state.auto_po_history[po_id] = "AUTO_ORDERED"

    append_audit_log(
        sku=res["sku"],
        item_name=res["item_name"],
        decision=res["decision"],
        reason=res["reason"],
        llm_temp=res["llm_temp"],
        po_status=res["po_status"],
        timestamp=res["timestamp"],
    )


def handle_run_all() -> None:
    results = run_all_scenarios(
        global_pause=st.session_state.global_pause,
        paused_categories=st.session_state.paused_categories,
        temperature=st.session_state.llm_temp,
        api_key_override=st.session_state.api_key_override,
        enable_hitl=True,
    )
    for r in results:
        _commit_evaluation_result(r)
    st.session_state.results = results


def handle_run_single(target_sku: str, show_live_steps: bool = True) -> None:
    """Run one selected SKU cleanly via LangGraph StateGraph with live progress."""
    if show_live_steps:
        with st.status(f"Running Scorpio LangGraph on {target_sku}...", expanded=True) as status:
            st.write("1. `kill_switch_gate` — checking Global & Category Kill Switch...")
            st.write("2. `excel_erp_checks` — reading `inventory.xlsx`, `open_pos_and_budget.xlsx`, `suppliers_and_catalog.xlsx`...")
            st.write("3. `traffic_light_router` — evaluating deterministic Green / Amber / Red rules...")
            res = evaluate_sku(
                sku=target_sku,
                global_pause=st.session_state.global_pause,
                paused_categories=st.session_state.paused_categories,
                temperature=st.session_state.llm_temp,
                api_key_override=st.session_state.api_key_override,
                enable_hitl=True,
            )
            st.write(f"4. `ai_drafting` — Decision: **{res['decision']}** · Draft source: `{res['note_source']}`")
            status.update(
                label=f"{res['item_name']} ({target_sku}) → {res['decision']}",
                state="complete",
                expanded=False,
            )
    else:
        res = evaluate_sku(
            sku=target_sku,
            global_pause=st.session_state.global_pause,
            paused_categories=st.session_state.paused_categories,
            temperature=st.session_state.llm_temp,
            api_key_override=st.session_state.api_key_override,
            enable_hitl=True,
        )

    _commit_evaluation_result(res)
    existing = [r for r in st.session_state.results if r["sku"] != target_sku]
    existing.append(res)
    st.session_state.results = sorted(existing, key=lambda x: x["sku"])


def handle_status_update(
    res: dict[str, Any],
    new_status: str,
    note: str,
    *,
    custom_qty: int | None = None,
    custom_amount: float | None = None,
) -> None:
    if new_status in ("APPROVED", "REJECTED") and res.get("thread_id"):
        try:
            resumed = resume_hitl_decision(
                res["thread_id"],
                action="approve" if new_status == "APPROVED" else "reject",
                temperature=st.session_state.llm_temp,
            )
            if resumed:
                res["tool_trace"] = resumed["tool_trace"]
                res["graph_path"] = resumed.get("graph_path", [])
        except Exception:
            pass

    res["po_status"] = new_status
    if new_status == "ROLLED_BACK":
        cancel_po_in_erp(
            sku=res["sku"],
            dept_id=res["dept_id"],
            total_amount=res["total_amount"],
        )
        po_id = res.get("erp_po_id")
        if po_id:
            st.session_state.auto_po_history[po_id] = "ROLLED_BACK"
    elif new_status == "APPROVED":
        qty = custom_qty if custom_qty is not None else res["order_qty"]
        amt = custom_amount if custom_amount is not None else res["total_amount"]
        po_id = record_po_in_erp(
            sku=res["sku"],
            supplier_id=res["supplier_id"],
            qty=qty,
            uom=res["system_uom"],
            dept_id=res["dept_id"],
            total_amount=amt,
            po_type="SCORPIO_APPROVED",
        )
        res["erp_po_id"] = po_id
        res["total_amount"] = amt

    update_po_status(res["sku"], new_status, note)


def format_inr(val: float) -> str:
    return f"₹{val:,.0f}"


def status_pill_for_row(res: dict[str, Any]) -> str:
    decision = res["decision"]
    po_status = res["po_status"]
    if po_status == "ROLLED_BACK":
        return pill("Rolled back", "neutral")
    if po_status == "APPROVED":
        return pill("Approved", "green")
    if po_status == "REJECTED":
        return pill("Rejected", "red")
    if decision == "NO_ACTION":
        return pill("Stock sufficient", "neutral")
    if decision == "PAUSED_BY_KILL_SWITCH":
        return pill("Paused", "red")
    if decision == "AUTO_PO":
        return pill("Auto-PO", "green")
    if decision == "HUMAN_APPROVAL":
        return pill("Approval", "amber")
    return pill("Duplicate blocked", "red")


def left_bar_class(res: dict[str, Any]) -> str:
    decision = res["decision"]
    po_status = res["po_status"]
    if po_status in ("ROLLED_BACK", "REJECTED") or decision == "NO_ACTION":
        return "card-bar-slate"
    if po_status == "APPROVED" or decision == "AUTO_PO":
        return "card-bar-green"
    if decision == "HUMAN_APPROVAL" or po_status in ("PENDING_APPROVAL", "BACKUP_REQUESTED"):
        return "card-bar-amber"
    return "card-bar-red"


def render_scenario_card(res: dict[str, Any]) -> None:
    trace = res.get("tool_trace", {})
    inv = trace.get("check_inventory", {})
    price = trace.get("get_price_history", {})
    risk = trace.get("check_supplier_risk", {})
    uom = trace.get("verify_uom_and_catalog", {})

    stock_txt = (
        f"{inv['current_stock']} / {inv['reorder_level']}"
        if "current_stock" in inv and "reorder_level" in inv
        else "Halted"
    )
    val_txt = format_inr(res["total_amount"]) if res["total_amount"] else "—"

    third_val_cls = ""
    if "price_variance_pct" in price and price["price_variance_pct"] != 0:
        third_lbl = "Price variance"
        third_val = f"{price['price_variance_pct']:+.0f}%"
        if price.get("price_spike_flag") or abs(float(price["price_variance_pct"])) > 5.0:
            third_val_cls = "val-amber"
    elif risk.get("risk_flag") == "HIGH":
        third_lbl = "Supplier risk"
        third_val = "HIGH"
        third_val_cls = "val-red"
    elif uom and not uom.get("uom_match", True):
        third_lbl = "UoM risk"
        third_val = f"{uom.get('units_per_pack', 20)}× pack"
        third_val_cls = "val-amber"
    else:
        third_lbl = "Supplier risk"
        third_val = risk.get("risk_flag", "PAUSED")

    decision = res["decision"]
    po_status = res["po_status"]
    bar_cls = left_bar_class(res)
    undo_marker = (
        '<span class="undo-btn-scope"></span>'
        if (decision == "AUTO_PO" and po_status == "AUTO_ORDERED")
        else ""
    )
    safe_note = html.escape(res["note"])

    with st.container(border=True):
        st.markdown(
            f'<span class="{bar_cls}"></span>{undo_marker}'
            + card_header(res, status_pill_for_row(res))
            + f'<div class="metric-strip">'
            f'<div class="metric-cell"><div class="metric-lbl">Est. value</div>'
            f'<div class="metric-val">{html.escape(val_txt)}</div></div>'
            f'<div class="metric-cell"><div class="metric-lbl">Stock / reorder</div>'
            f'<div class="metric-val">{html.escape(stock_txt)}</div></div>'
            f'<div class="metric-cell"><div class="metric-lbl">{html.escape(third_lbl)}</div>'
            f'<div class="metric-val {third_val_cls}">{html.escape(str(third_val))}</div></div>'
            f'</div>'
            f'<div class="card-note-box">'
            f'<div class="card-note-head">'
            f'<span class="card-note-kicker">Scorpio Brief</span>'
            f'{pill(res["note_source"], "neutral", compact=True)}'
            f'</div>'
            f'<p class="card-note-text">{safe_note}</p>'
            f'</div>',
            unsafe_allow_html=True,
        )

        # Action buttons (exact keys, types & labels preserved)
        if decision == "AUTO_PO" and po_status == "AUTO_ORDERED":
            if st.button("Undo PO", key=f"undo_{res['sku']}", width="stretch"):
                handle_status_update(
                    res,
                    "ROLLED_BACK",
                    f"Buyer rolled back {res['item_name']} PO (cancelled in open_pos)",
                )
                st.rerun()
        elif decision == "HUMAN_APPROVAL" and po_status == "PENDING_APPROVAL":
            custom_qty = None
            custom_amt = None
            if res["sku"] == "SKU-005" and uom and not uom.get("uom_match", True):
                choice = st.radio(
                    "Confirm Paint order qty",
                    options=[
                        "40L (2 drums · ₹9,000)",
                        "800L (40 drums · ₹1,80,000)",
                    ],
                    horizontal=True,
                    key=f"paint_qty_{res['sku']}",
                    label_visibility="collapsed",
                )
                if choice.startswith("40L"):
                    custom_qty = 2
                    custom_amt = 9000.0
                else:
                    custom_qty = 40
                    custom_amt = 180000.0

            backup_id = res.get("backup_supplier_id", "")
            if backup_id:
                a1, a2, a3 = st.columns([1.0, 1.0, 1.25], gap="small")
            else:
                a1, a2 = st.columns(2, gap="small")
                a3 = None

            with a1:
                if st.button("Approve", key=f"approve_{res['sku']}", type="primary", width="stretch"):
                    handle_status_update(
                        res,
                        "APPROVED",
                        f"Buyer approved {res['item_name']} PO",
                        custom_qty=custom_qty,
                        custom_amount=custom_amt,
                    )
                    st.rerun()
            with a2:
                if st.button("Reject", key=f"reject_{res['sku']}", width="stretch"):
                    handle_status_update(res, "REJECTED", f"Buyer rejected {res['item_name']} PO")
                    st.rerun()
            if a3 is not None:
                with a3:
                    if st.button(f"Use {backup_id}", key=f"backup_{res['sku']}", width="stretch"):
                        resumed = None
                        try:
                            resumed = resume_hitl_decision(
                                res.get("thread_id", ""),
                                action="use_backup",
                                backup_supplier_id=backup_id,
                                temperature=st.session_state.llm_temp,
                            )
                        except Exception:
                            resumed = None

                        if resumed is not None:
                            _commit_evaluation_result(resumed)
                            existing = [r for r in st.session_state.results if r["sku"] != res["sku"]]
                            existing.append(resumed)
                            st.session_state.results = sorted(existing, key=lambda x: x["sku"])
                            st.rerun()
                        elif switch_to_backup_supplier(res["sku"], backup_id):
                            handle_run_single(res["sku"], show_live_steps=False)
                            st.rerun()
        elif decision == "BLOCKED":
            st.markdown(
                callout(res["reason"], tone="red", icon="⊘"),
                unsafe_allow_html=True,
            )

        with st.expander("Checks", expanded=False):
            st.markdown(checks_table_html(res), unsafe_allow_html=True)

        with st.expander("Tool Trace", expanded=False):
            if trace:
                chips = " ".join(
                    f'<span class="sku-mono">{html.escape(str(k))}</span>'
                    for k in trace.keys()
                )
                st.markdown(
                    f'<div style="display:flex; flex-wrap:wrap; gap:6px; margin-bottom:8px;">{chips}</div>',
                    unsafe_allow_html=True,
                )
            st.json(trace)


inject_css()
init_state()

inventory_rows = list_inventory()
categories = [row["category"] for row in inventory_rows]
env_key_ok = has_env_gemini_key()
active_key_ok = env_key_ok or bool(st.session_state.api_key_override.strip())

# ---------------------------------------------------------------------------
# Sidebar — Frosted Panel, 3 Small-Caps Groups (API keys & .env plumbing hidden)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<div class="side-group">LLM Drafting</div>', unsafe_allow_html=True)
    if active_key_ok:
        st.markdown(pill("AI Drafting Active", "green", compact=True), unsafe_allow_html=True)
    else:
        st.markdown(pill("Deterministic Template Mode", "neutral", compact=True), unsafe_allow_html=True)

    st.session_state.llm_temp = st.slider(
        "LLM Temperature",
        min_value=0.0,
        max_value=1.0,
        value=0.0,
        step=0.1,
        help="0.0 strict factual B2B phrasing · 0.7 demonstrates variance.",
    )

    st.markdown('<div class="side-group">Kill Switch Overrides</div>', unsafe_allow_html=True)
    paused_list: list[str] = []
    for cat in categories:
        checked = st.toggle(
            f"Pause {cat}",
            value=(cat in st.session_state.paused_categories),
            key=f"pause_cat_{cat}",
        )
        if checked:
            paused_list.append(cat)
    st.session_state.paused_categories = paused_list

    st.markdown('<div class="side-group">Assumptions</div>', unsafe_allow_html=True)
    with st.expander("Assumptions", expanded=False):
        st.markdown(
            '<ul class="matrix-list" style="font-size:12.5px;">'
            '<li>Price band: ±5% (Assumption)</li>'
            '<li>Auto-PO limit: ₹2,00,000 (Assumption)</li>'
            '<li>Undo window: 2 hours (Assumption)</li>'
            '<li>Non-Reversal target: &gt;98% (Assumption)</li>'
            '</ul>',
            unsafe_allow_html=True,
        )

# ---------------------------------------------------------------------------
# Slim 56px Top App Bar (replaces old header card; reads existing KS state)
# ---------------------------------------------------------------------------
topbar_slot = st.empty()

# ---------------------------------------------------------------------------
# 01 · Overview (Kill Switch tile + 3 KPI tiles + Pipeline + Boundary Matrix)
# ---------------------------------------------------------------------------
st.markdown(section_header("01 · Overview", "Control Tower Overview"), unsafe_allow_html=True)

m = compute_metrics(st.session_state.results)
ks_col, k1, k2, k3 = st.columns([1.1, 1.75, 1.0, 1.55], gap="medium")

with ks_col:
    with st.container(border=True):
        st.markdown('<span class="ks-tile-scope"></span>', unsafe_allow_html=True)
        pill_slot = st.empty()
        st.session_state.global_pause = st.toggle(
            "Global Kill Switch",
            value=st.session_state.global_pause,
            key="global_kill_switch_toggle",
        )
        ks_pill = (
            pill("PAUSED", "red", compact=True)
            if st.session_state.global_pause
            else pill("ACTIVE", "green", compact=True)
        )
        pill_slot.markdown(
            f'<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:2px;">'
            f'<span class="t-label">Kill Switch</span>{ks_pill}</div>',
            unsafe_allow_html=True,
        )
        if st.session_state.global_pause:
            st.markdown(
                '<span class="ks-paused-flag"></span>'
                '<span style="font-size:12px; color:var(--red-strong); font-weight:600;">All auto-POs halted</span>',
                unsafe_allow_html=True,
            )

# Populate sticky topbar right after toggle resolves so it never lags a rerun
topbar_slot.markdown(
    topbar(st.session_state.global_pause, active_key_ok),
    unsafe_allow_html=True,
)

with k1:
    if m["nr_has_data"]:
        clamped = max(0.0, min(100.0, float(m["nr_progress"])))
        fill_cls = "progress-fill" if clamped >= 98.0 else "progress-fill progress-fill-warn"
        st.markdown(
            tile(
                f'<p class="t-label">Non-Reversal Rate</p>'
                f'<div><div class="t-kpi-num">{html.escape(m["nr_display"])}</div>'
                f'<div class="progress-track"><div class="{fill_cls}" style="width:{clamped:.1f}%;"></div></div></div>'
                f'<p class="t-body" style="font-size:12px; color:var(--ink-muted);">{html.escape(m["nr_sub"])}</p>',
                extra_class="kpi-tile",
            ),
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            tile(
                f'<p class="t-label">Non-Reversal Rate</p>'
                f'<div><div style="font-size:14.5px; font-weight:500; color:var(--ink-muted);">◔ Run scenarios to compute</div>'
                f'<div class="progress-track"><div class="progress-fill" style="width:0%;"></div></div></div>'
                f'<p class="t-body" style="font-size:12px; color:var(--ink-muted);">{html.escape(m["nr_sub"])}</p>',
                extra_class="kpi-tile",
            ),
            unsafe_allow_html=True,
        )
with k2:
    st.markdown(
        tile(
            f'<p class="t-label">Prevented Errors</p>'
            f'<div class="t-kpi-num">{m["prevented_total"]}</div>'
            f'<p class="t-body" style="font-size:12px; color:var(--ink-muted);">Blocked or paused</p>',
            extra_class="kpi-tile",
        ),
        unsafe_allow_html=True,
    )
with k3:
    st.markdown(
        tile(
            '<p class="t-label">Error Breakdown</p>'
            '<div class="mini-row">'
            f'<div class="mini-box"><div class="mini-val">{m["dup_cnt"]}</div><div class="mini-lbl">Duplicate</div></div>'
            f'<div class="mini-box"><div class="mini-val">{m["risk_cnt"]}</div><div class="mini-lbl">Risky</div></div>'
            f'<div class="mini-box"><div class="mini-val">{m["price_cnt"]}</div><div class="mini-lbl">Price</div></div>'
            f'<div class="mini-box"><div class="mini-val">{m["uom_cnt"]}</div><div class="mini-lbl">UoM</div></div>'
            '</div>',
            extra_class="kpi-tile",
        ),
        unsafe_allow_html=True,
    )

st.markdown('<div class="gap-12"></div>', unsafe_allow_html=True)

st.markdown(
    pipeline_strip(
        st.session_state.global_pause,
        st.session_state.paused_categories,
        st.session_state.llm_temp,
    ),
    unsafe_allow_html=True,
)

st.markdown('<div class="gap-12"></div>', unsafe_allow_html=True)

with st.expander("Governance Boundary Matrix · Auto-PO / Human Approval / Blocked", expanded=False):
    bm1, bm2, bm3 = st.columns(3, gap="medium")
    with bm1:
        st.markdown(
            '<div class="matrix-tile matrix-green">'
            '<div class="matrix-head"><span class="pill-dot dot-green"></span>Auto-PO</div>'
            '<ul class="matrix-list">'
            '<li>All 5 Excel checks pass</li>'
            '<li>Price variance ≤ ±5% (Assumption)</li>'
            '<li>LOW supplier risk &amp; exact UoM</li>'
            '<li>PO value ≤ ₹2,00,000 (Assumption)</li>'
            '</ul></div>',
            unsafe_allow_html=True,
        )
    with bm2:
        st.markdown(
            '<div class="matrix-tile matrix-amber">'
            '<div class="matrix-head"><span class="pill-dot dot-amber"></span>Human Approval</div>'
            '<ul class="matrix-list">'
            '<li>Price spike &gt; +5% (Assumption)</li>'
            '<li>HIGH / MEDIUM supplier risk</li>'
            '<li>UoM mismatch (units vs 20L drum)</li>'
            '<li>PO exceeds ₹2,00,000 (Assumption)</li>'
            '</ul></div>',
            unsafe_allow_html=True,
        )
    with bm3:
        st.markdown(
            '<div class="matrix-tile matrix-red">'
            '<div class="matrix-head"><span class="pill-dot dot-red"></span>Blocked</div>'
            '<ul class="matrix-list">'
            '<li>Duplicate open PO in ERP</li>'
            '<li>Over remaining dept budget</li>'
            '<li>Global or category Kill Switch ON</li>'
            '<li>Hard stop — never auto-ordered</li>'
            '</ul></div>',
            unsafe_allow_html=True,
        )

# ---------------------------------------------------------------------------
# 02 · Scenarios (Runner + 2-Col Bento Cards + Collapsed ERP Simulator)
# ---------------------------------------------------------------------------
st.markdown(
    section_header(
        "02 · Scenarios",
        "Scenario Runner",
        "Evaluate all 5 ERP scenarios or step through one SKU live.",
    ),
    unsafe_allow_html=True,
)

rc1, rc2, rc3 = st.columns([1.4, 2.2, 1.0], gap="small")
sku_choices = ["All 5 scenarios"] + [
    f"{r['sku']} — {r['item_name']}" for r in inventory_rows
]
with rc1:
    if st.button("▶ Run All 5 Scenarios", type="primary", width="stretch"):
        st.session_state.sku_filter = "All 5 scenarios"
        handle_run_all()
        st.rerun()
with rc2:
    chosen = st.selectbox(
        "Select Scenario",
        options=sku_choices,
        index=sku_choices.index(st.session_state.sku_filter)
        if st.session_state.sku_filter in sku_choices
        else 0,
        label_visibility="collapsed",
    )
    st.session_state.sku_filter = chosen
with rc3:
    run_sel_clicked = st.button("Run Selected", width="stretch")

status_banner = st.empty()
if run_sel_clicked:
    if st.session_state.sku_filter == "All 5 scenarios":
        handle_run_all()
    else:
        target_sku = st.session_state.sku_filter.split(" — ")[0]
        with status_banner.container():
            handle_run_single(target_sku, show_live_steps=True)
    st.rerun()

st.markdown('<div class="gap-12"></div>', unsafe_allow_html=True)

if st.session_state.sku_filter == "All 5 scenarios":
    visible_results = st.session_state.results
else:
    target_sku = st.session_state.sku_filter.split(" — ")[0]
    visible_results = [r for r in st.session_state.results if r["sku"] == target_sku]

if not visible_results:
    empty_msg = (
        "Click <strong>Run All 5 Scenarios</strong> or pick a scenario and click <strong>Run Selected</strong>."
        if st.session_state.sku_filter == "All 5 scenarios"
        else f"Selected <strong>{html.escape(st.session_state.sku_filter)}</strong> — click <strong>Run Selected</strong> to run Scorpio live on this SKU."
    )
    st.markdown(
        tile(
            f'<div class="empty-state">'
            f'<div class="empty-icon">◎</div>{empty_msg}</div>'
        ),
        unsafe_allow_html=True,
    )
else:
    for idx in range(0, len(visible_results), 2):
        cols = st.columns(2, gap="medium")
        for offset, col in enumerate(cols):
            if idx + offset < len(visible_results):
                with col:
                    render_scenario_card(visible_results[idx + offset])
        if idx + 2 < len(visible_results):
            st.markdown('<div class="gap-16"></div>', unsafe_allow_html=True)

st.markdown('<div class="gap-12"></div>', unsafe_allow_html=True)

with st.expander("Live ERP Simulator · What-If Values & Excel State", expanded=False):
    erp = read_erp_tables()
    inv_df = erp["inventory"]
    sup_df = erp["suppliers"]
    open_pos_df = erp["open_pos"]
    budgets_df = erp["budgets"]

    sim_l, sim_r = st.columns([1.25, 1.75], gap="medium")
    with sim_l:
        sim_options = [f"{r['sku']} — {r['item_name']}" for r in inventory_rows]
        sim_choice = st.selectbox("Select SKU to simulate", options=sim_options, key="sim_sku_select")
        sim_sku = sim_choice.split(" — ")[0]

        inv_row = inv_df[inv_df["sku"].astype(str) == sim_sku].iloc[0]
        sup_id = str(inv_row["default_supplier_id"])
        sup_row = sup_df[
            (sup_df["sku"].astype(str) == sim_sku) & (sup_df["supplier_id"].astype(str) == sup_id)
        ].iloc[0]
        dept_id = str(inv_row["dept_id"])
        bud_row = budgets_df[budgets_df["dept_id"].astype(str) == dept_id].iloc[0]

        sc1, sc2 = st.columns(2, gap="small")
        with sc1:
            sim_stock = st.number_input(
                f"Stock (reorder {int(inv_row['reorder_level'])})",
                min_value=0,
                max_value=500,
                value=int(inv_row["current_stock"]),
                step=1,
                key=f"sim_stock_{sim_sku}",
            )
        with sc2:
            sim_qty = st.number_input(
                "Order Qty",
                min_value=1,
                max_value=500,
                value=int(inv_row["order_qty"]),
                step=5,
                key=f"sim_qty_{sim_sku}",
            )

        last_p = float(sup_row["last_order_price"])
        cur_p = float(sup_row["current_quoted_price"])
        sim_price = st.number_input(
            f"Quoted Price ₹ (last ₹{last_p:,.0f})",
            min_value=10.0,
            max_value=50000.0,
            value=cur_p,
            step=50.0,
            key=f"sim_price_{sim_sku}",
        )
        live_var = ((sim_price - last_p) / last_p) * 100.0 if last_p else 0.0
        st.caption(f"Live price variance: **{live_var:+.1f}%** (Green band: ±5% Assumption)")

        sr1, sr2 = st.columns(2, gap="small")
        with sr1:
            cur_risk = str(sup_row["risk_flag"]).upper()
            sim_risk = st.selectbox(
                "Supplier Risk",
                options=["LOW", "HIGH"],
                index=0 if cur_risk == "LOW" else 1,
                key=f"sim_risk_{sim_sku}",
            )
        with sr2:
            sim_budget = st.number_input(
                f"{dept_id} Budget ₹",
                min_value=0.0,
                max_value=5000000.0,
                value=float(bud_row["remaining_budget"]),
                step=25000.0,
                key=f"sim_budget_{sim_sku}",
            )

        sku_pos = open_pos_df[open_pos_df["sku"].astype(str) == sim_sku]
        sim_po_status = None
        if not sku_pos.empty:
            cur_po_st = str(sku_pos.iloc[-1]["status"]).upper()
            sim_po_status = st.selectbox(
                f"Existing PO Status ({sku_pos.iloc[-1]['po_id']})",
                options=["OPEN", "RECEIVED"],
                index=0 if cur_po_st == "OPEN" else 1,
                key=f"sim_po_{sim_sku}",
            )

        sim_uom_resolved = None
        if sim_sku == "SKU-005":
            sim_uom_resolved = st.checkbox(
                "Resolve Paint UoM mismatch (align ERP to 20L drums)",
                value=(str(inv_row["system_uom"]) == str(sup_row["supplier_uom"])),
                key="sim_uom_paint",
            )

        sb1, sb2 = st.columns(2, gap="small")
        with sb1:
            if st.button("Apply & Run SKU", key="sim_apply_btn", type="primary", width="stretch"):
                apply_erp_simulation(
                    sim_sku,
                    current_stock=int(sim_stock),
                    order_qty=int(sim_qty),
                    quoted_price=float(sim_price),
                    risk_flag=sim_risk,
                    resolve_uom_to_drums=sim_uom_resolved,
                    open_po_status=sim_po_status,
                    remaining_budget=float(sim_budget),
                )
                st.session_state.sku_filter = f"{sim_sku} — {inv_row['item_name']}"
                handle_run_single(sim_sku, show_live_steps=True)
                st.rerun()
        with sb2:
            if st.button("Reset ERP Baseline", key="sim_reset_btn", width="stretch"):
                reset_erp_baseline()
                st.session_state.results = []
                st.session_state.auto_po_history = {}
                st.session_state.sku_filter = "All 5 scenarios"
                st.rerun()

    with sim_r:
        t1, t2, t3, t4 = st.tabs(["inventory.xlsx", "suppliers.xlsx", "open_pos", "budgets"])
        with t1:
            st.dataframe(inv_df, width="stretch", hide_index=True)
        with t2:
            st.dataframe(sup_df, width="stretch", hide_index=True)
        with t3:
            st.dataframe(open_pos_df, width="stretch", hide_index=True)
        with t4:
            st.dataframe(budgets_df, width="stretch", hide_index=True)

# ---------------------------------------------------------------------------
# 03 · Governance log (Full-Width Slim Inbox + Full-Width HTML Audit Table)
# ---------------------------------------------------------------------------
st.markdown(
    section_header("03 · Governance log", "Approval Inbox & Audit Log"),
    unsafe_allow_html=True,
)

amber_pending = [
    r
    for r in st.session_state.results
    if r["decision"] == "HUMAN_APPROVAL" and r["po_status"] == "PENDING_APPROVAL"
]
st.markdown(inbox_rows_html(amber_pending), unsafe_allow_html=True)

st.markdown('<div class="gap-16"></div>', unsafe_allow_html=True)

audit_df = read_audit_log()
entry_cnt = len(audit_df)
entry_lbl = "1 entry" if entry_cnt == 1 else f"{entry_cnt} entries"

with st.container(border=True):
    st.markdown('<span class="audit-table-scope"></span>', unsafe_allow_html=True)
    al_l, al_r = st.columns([3.2, 1.0], gap="small")
    with al_l:
        st.markdown(
            f'<div style="display:flex; align-items:center; gap:10px; padding-top:8px;">'
            f'<span class="t-label">Audit Log · data/audit_log.xlsx</span>'
            f'{pill(entry_lbl, "neutral", compact=True)}'
            f'</div>',
            unsafe_allow_html=True,
        )
    with al_r:
        st.download_button(
            "Download CSV",
            data=audit_df.to_csv(index=False).encode("utf-8"),
            file_name="audit_log.csv",
            mime="text/csv",
            width="stretch",
            disabled=audit_df.empty,
        )

    try:
        st.markdown(audit_table_html(audit_df), unsafe_allow_html=True)
    except Exception:
        st.dataframe(audit_df, width="stretch", hide_index=True)

# ---------------------------------------------------------------------------
# 04 · What broke & how I fixed it (Temp 0.0 vs 0.7 Comparison)
# ---------------------------------------------------------------------------
st.markdown(
    section_header(
        "04 · What broke & how I fixed it",
        "Temp 0.0 vs 0.7",
        "Why deterministic Excel checks + Temperature 0.0 keep B2B alerts reliable.",
    ),
    unsafe_allow_html=True,
)
latest_src = (
    st.session_state.results[0]["note_source"]
    if st.session_state.results
    else "Illustrative comparison"
)
tc1, tc2 = st.columns(2, gap="medium")
with tc1:
    st.markdown(
        tile(
            f'<div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:8px;">'
            f'<span class="t-label">Temp 0.0 · Factual B2B</span>'
            f'<div style="display:flex; gap:6px;">{pill(latest_src, "neutral", compact=True)}</div></div>'
            f'<p class="note-clamp-2" style="color:var(--ink);">'
            f'Review Paint (SKU-005): ERP lists 40 units vs. supplier drum (20L); confirm 40L (2 drums) or 800L (40 drums).</p>'
            f'<div class="chip-row">'
            f'<span class="fact-chip fact-ok">✓ Qty exact</span>'
            f'<span class="fact-chip fact-ok">✓ UoM preserved</span>'
            f'<span class="fact-chip fact-ok">✓ 20× risk flagged</span>'
            f'</div>',
            extra_class="bento-tile-top-green",
        ),
        unsafe_allow_html=True,
    )
with tc2:
    st.markdown(
        tile(
            f'<div style="display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:8px;">'
            f'<span class="t-label">Temp 0.7 · Loose wording</span>'
            f'{pill("Illustrative comparison", "neutral", compact=True)}</div>'
            f'<p class="note-clamp-2">'
            f'Paint units look a bit confusing right now — maybe check with the vendor and pick whatever quantity feels right.</p>'
            f'<div class="chip-row">'
            f'<span class="fact-chip fact-miss">✗ Qty dropped</span>'
            f'<span class="fact-chip fact-miss">✗ UoM vague</span>'
            f'<span class="fact-chip fact-miss">✗ 20× risk missing</span>'
            f'</div>',
            extra_class="bento-tile-top-amber",
        ),
        unsafe_allow_html=True,
    )
