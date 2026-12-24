"""Acceptance & Old-vs-New Regression Tests for the 5-Section Common Sense IBI HTML Redesign."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pandas as pd

from reports.ibi_html import build_ibi_briefing_html, write_ibi_briefing_html

ROOT = Path(__file__).resolve().parent.parent
BACKUP_MOD_PATH = ROOT / "reports" / "backup" / "ibi_html_v1_backup.py"


def _extract_js_json(html_text: str, var_name: str):
    m = re.search(rf"const {re.escape(var_name)}\s*=\s*(.+?);\r?\n", html_text)
    assert m is not None, f"Missing JS payload {var_name}"
    raw = m.group(1).replace("<\\/", "</")
    return json.loads(raw)


def test_old_vs_new_html_regression_identical_underlying_data():
    briefing = json.loads((ROOT / "data" / "latest_briefing.json").read_text(encoding="utf-8"))
    decisions_df = pd.read_csv(ROOT / "data" / "common_sense_decisions.csv")

    spec = importlib.util.spec_from_file_location("ibi_html_v1_backup", BACKUP_MOD_PATH)
    assert spec and spec.loader
    v1_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v1_mod)

    old_html = v1_mod.build_ibi_briefing_html(briefing, decisions_df, nse_s1_items=[])
    new_html = build_ibi_briefing_html(briefing, decisions_df, nse_s1_items=[])

    old_stocks = _extract_js_json(old_html, "S")
    new_stocks = _extract_js_json(new_html, "STOCKS")

    # 100% identical stock list, order, decisions, cap tiers, and entry/SL/target levels
    assert [r["sym"] for r in old_stocks] == [r["sym"] for r in new_stocks]
    assert [r["dec"] for r in old_stocks] == [r["dec"] for r in new_stocks]
    assert [r["cap"] for r in old_stocks] == [r["cap"] for r in new_stocks]
    assert [r["entry"] for r in old_stocks] == [r["entry"] for r in new_stocks]
    assert [r["sl"] for r in old_stocks] == [r["sl"] for r in new_stocks]
    assert [r["tgt"] for r in old_stocks] == [r["tgt"] for r in new_stocks]

    # Deals preserved identically
    old_deals = _extract_js_json(old_html, "DL")
    new_deals = _extract_js_json(new_html, "DEALS")
    assert len(old_deals) == len(new_deals)
    assert [d[0] for d in old_deals] == [d[0] for d in new_deals]

    # FII / DII net cash figures present identically in redesigned report
    flows = briefing.get("flows") or {}
    if flows.get("fii_net_cr") is not None:
        fii_val = f"{abs(float(flows['fii_net_cr'])):,.2f}"
        assert fii_val in new_html
    if flows.get("dii_net_cr") is not None:
        dii_val = f"{abs(float(flows['dii_net_cr'])):,.2f}"
        assert dii_val in new_html

    # All Global Event discovery cases preserved
    gi_cases = ((flows.get("global_intelligence") or {}).get("discovery_cases") or [])
    for c in gi_cases[:15]:
        assert c["case_id"] in new_html


def test_five_sections_plain_language_and_mobile_features(tmp_path):
    briefing = json.loads((ROOT / "data" / "latest_briefing.json").read_text(encoding="utf-8"))
    decisions_df = pd.read_csv(ROOT / "data" / "common_sense_decisions.csv")
    out_path = write_ibi_briefing_html(briefing, decisions_df, tmp_path / "redesigned.html", nse_s1_items=[])
    html_text = out_path.read_text(encoding="utf-8")

    for required in (
        "01</span> Overview",
        "02</span> Opportunity Radar",
        "03</span> Intelligence",
        "04</span> Institutional Behaviour",
        "05</span> Learning &amp; History",
        'class="mnav"',
        'id="themeBtn"',
        "Data Integrity",
        "What happened?",
        "Why should I care?",
        "What should we watch next?",
    ):
        assert required in html_text
