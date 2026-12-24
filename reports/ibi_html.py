"""Self-contained 5-Section Plain-Language HTML Briefing Generator (Common Sense IBI Redesign).

Presentation layer ONLY — consumes existing Common Sense, IBI, TVE, and Global
Intelligence outputs strictly without modifying classifications, thresholds, or decisions.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from config.settings import CACHE_DIR
from reports.ibi_briefing import (
    _clean_cell,
    _compute_tve_list,
    _fmt_num,
    _fmt_pct,
    _map_af_label,
    _what_to_see_next,
)
from reports.ibi_html_assets import HTML_CSS, HTML_SCRIPT
from stage1_discovery.nse_unusual_scanner import (
    gocharting_url,
    nse_quote_url,
    scan_nse_s1_unusual_volume,
    screener_url,
)
from stage3_decision.tve_framework import (
    TVEAssessment,
    get_current_session_window_guidance,
)

STAGE_PLAIN: Dict[str, str] = {
    "EARLY_DISCOVERY": "Early buying activity",
    "DEVELOPING_ACCUMULATION": "Possible accumulation developing",
    "CATALYST_EMERGING": "Emerging company catalyst",
    "CONFIRMED_MOMENTUM": "Confirmed momentum",
    "EXECUTION_READY": "High-conviction / eligible",
    "LATE_MOMENTUM": "Extended move (late stage)",
    "DISTRIBUTION_CHURN": "Selling pressure / distribution",
    "PROCEDURAL_FILING": "Routine statutory notice",
    "INSUFFICIENT": "Requires more evidence",
}

PROVENANCE_PLAIN: Dict[str, str] = {
    "R0_FILING": "Company filing detected",
    "R1_CORROBORATED": "Multiple sources confirmed",
    "R2_CHANNEL_LEAD": "News / sector report (unverified)",
    "R3_FOOTPRINT_ONLY": "Unusual market activity",
    "R4_NOISE": "Unverified commentary",
}

CAP_PLAIN: Dict[str, str] = {
    "LARGE": "Large cap",
    "MID": "Mid cap",
    "SMALL": "Small cap",
    "MICRO": "Micro cap",
    "UNVERIFIED": "Cap unverified",
}


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _safe_url(url: Any) -> str:
    s = str(url or "").strip()
    return s if (s.startswith("https://") or s.startswith("http://")) else ""


def _safe_float(val: Any, default: Optional[float] = None) -> Optional[float]:
    if val is None:
        return default
    try:
        if pd.isna(val):
            return default
        return float(val)
    except Exception:
        return default


def _json_for_script(obj: Any) -> str:
    """Serialize JSON safely for inline <script> blocks (escapes </ to prevent XSS/breakout)."""
    return json.dumps(obj, ensure_ascii=False, default=str).replace("</", "<\\/")


def _fmt_cr(val: Any, signed: bool = True) -> str:
    v = _safe_float(val)
    if v is None:
        return "Data unavailable"
    if signed:
        sign = "+" if v > 0 else ("-" if v < 0 else "")
        return f"{sign}₹{abs(v):,.2f} Cr"
    return f"₹{v:,.2f} Cr"


def _fmt_int_signed(val: Any) -> str:
    v = _safe_float(val)
    if v is None:
        return "Data unavailable"
    iv = int(round(v))
    return f"{'+' if iv > 0 else ''}{iv:,}"


def _format_vol_plain(vol_r: Optional[float]) -> str:
    if vol_r is None:
        return "Data unavailable"
    pct = int(round((vol_r - 1.0) * 100.0))
    if pct >= 10:
        return f"{pct}% above avg ({vol_r:.2f}x)"
    if pct <= -10:
        return f"{abs(pct)}% below avg ({vol_r:.2f}x)"
    return f"Near average ({vol_r:.2f}x)"


def _plain_market_condition(regime_label: str, gate_status: str) -> tuple[str, str]:
    up = regime_label.upper()
    if "SHOCK" in up:
        return "Market Caution (Shock)", "New immediate long setups suspended"
    if "RISK-OFF" in up:
        return "Weak / Risk-Off", "Avoid aggressive buying; prioritize relative strength"
    if "RISK-ON" in up:
        return "Constructive / Risk-On", "Supportive backdrop; still verify stock quality"
    if "SELECTIVE" in gate_status.upper():
        return "Selective / Mixed", "Be selective with entries; look for standalone strength"
    return regime_label, "Monitor index and sector breadth closely"


def _build_market_interpretation(
    regime_label: str,
    sec_adv: int,
    sec_dec: int,
    fii_net: Optional[float],
    dii_net: Optional[float],
    nifty_200: Optional[float],
    gate_reason: str,
) -> str:
    parts: List[str] = []
    if sec_adv + sec_dec > 0:
        if sec_dec > sec_adv:
            parts.append(f"Indian sector breadth is weak ({sec_adv} advancing vs {sec_dec} declining sectors).")
        elif sec_adv > sec_dec:
            parts.append(f"Sector breadth is constructive ({sec_adv} advancing vs {sec_dec} declining sectors).")
        else:
            parts.append(f"Sector breadth is evenly split ({sec_adv} advancing vs {sec_dec} declining).")

    if fii_net is not None and dii_net is not None:
        fii_side = "net buyers" if fii_net > 0 else ("net sellers" if fii_net < 0 else "flat")
        dii_side = "net buyers" if dii_net > 0 else ("net sellers" if dii_net < 0 else "flat")
        parts.append(
            f"Foreign institutions (FII) were {fii_side} ({_fmt_cr(fii_net, True)}) while domestic institutions (DII) were {dii_side} ({_fmt_cr(dii_net, True)})."
        )
    if nifty_200 is not None:
        pos_rel = "above" if nifty_200 >= 0 else "below"
        parts.append(f"NIFTY 50 sits {abs(nifty_200):.1f}% {pos_rel} its 200-day moving average.")
    if gate_reason:
        parts.append(gate_reason)
    return " ".join(parts) or "Market regime interpretation generated from latest available exchange benchmarks."


def _load_5session_history(symbol: str, latest_deliv: Optional[float], latest_deliv_date: str) -> List[Dict[str, str]]:
    """Read last 5 completed trading sessions from local daily CSV cache (never invents missing delivery)."""
    cache_csv = CACHE_DIR / f"daily_{symbol.upper()}.csv"
    if not cache_csv.exists():
        return []
    try:
        df = pd.read_csv(cache_csv, index_col=0, parse_dates=True)
        if df.empty or len(df) < 2:
            return []
        closes = pd.to_numeric(df["Close"], errors="coerce")
        vols = pd.to_numeric(df["Volume"], errors="coerce").fillna(0.0)
        adv20 = vols.shift(1).rolling(20, min_periods=5).mean().fillna(vols.mean())
        rows: List[Dict[str, str]] = []
        tail_count = min(5, len(df) - 1)
        for idx_pos in range(len(df) - tail_count, len(df)):
            dt_str = df.index[idx_pos].strftime("%Y-%m-%d") if hasattr(df.index[idx_pos], "strftime") else str(df.index[idx_pos])[:10]
            c_now = float(closes.iloc[idx_pos])
            c_prev = float(closes.iloc[idx_pos - 1])
            chg = ((c_now / c_prev) - 1.0) * 100.0 if c_prev > 0 else 0.0
            base_v = float(adv20.iloc[idx_pos])
            vr = (float(vols.iloc[idx_pos]) / base_v) if base_v > 0 else None
            deliv_txt = f"{latest_deliv:.1f}% delivered" if (latest_deliv is not None and latest_deliv_date == dt_str) else "Unavailable"
            if vr is not None and vr >= 1.8 and chg > 1.0:
                note = "Volume expansion + price strength"
            elif vr is not None and vr >= 1.8 and -1.0 <= chg <= 1.0:
                note = "High turnover with tight price range"
            elif vr is not None and vr >= 1.5 and chg < -1.0:
                note = "Elevated volume with selling pressure"
            elif chg > 0.5:
                note = "Constructive close"
            elif chg < -0.5:
                note = "Soft close"
            else:
                note = "Routine consolidation"
            rows.append({
                "date": dt_str,
                "chg": f"{chg:+.2f}%",
                "vol_x": f"{vr:.2f}x" if vr is not None else "N/A",
                "deliv": deliv_txt,
                "note": note,
            })
        return rows
    except Exception:
        return []


def _simple_company_event_label(dec_row: Dict[str, Any]) -> tuple[str, str]:
    """Map corporate filing row cleanly without treating routine board meetings as positive catalysts."""
    is_proc = bool(dec_row.get("Procedural_Notice"))
    head_low = str(dec_row.get("Catalyst_Description") or dec_row.get("Catalyst") or "").lower()
    if is_proc or ("board meeting" in head_low and "result" not in head_low and "order" not in head_low):
        return "No material impact established", "p-gy"
    cq = str(dec_row.get("Catalyst_Quality") or "")
    if cq == "Negative" or dec_row.get("Decision") == "AVOID":
        return "Potentially negative", "p-r"
    if cq in ("High", "Moderate") and "CONFIRMED" in str(dec_row.get("Verification") or "").upper():
        return "Potentially positive", "p-g"
    if "UNVERIFIED" in str(dec_row.get("Verification") or "").upper():
        return "Needs verification", "p-a"
    return "New development", "p-b"


def build_ibi_briefing_html(
    briefing_data: Dict[str, Any],
    decisions_df: pd.DataFrame,
    tve_assessments: Optional[List[TVEAssessment]] = None,
    nse_s1_items: Optional[List[Any]] = None,
    capital_inr: float = 100_000.0,
    risk_pct: float = 1.0,
) -> str:
    """Render the self-contained 5-Section Plain-Language Common Sense IBI HTML Report."""
    macro = briefing_data.get("macro_regime", {}) or {}
    flows = briefing_data.get("flows", {}) or {}
    cov = briefing_data.get("coverage", {}) or {}
    footprints = briefing_data.get("footprints", []) or []
    fp_by_sym = {str(fp.get("symbol", "")).upper(): fp for fp in footprints if fp.get("symbol")}

    regime_label = str(macro.get("regime_label") or "SELECTIVE / MIXED")
    gate_status = str(macro.get("regime_gate_status") or "SELECTIVE")
    session_state = str(
        briefing_data.get("market_session_state")
        or macro.get("market_session_state")
        or macro.get("session_type")
        or "POST_CLOSE"
    ).upper()
    trade_date = str(
        briefing_data.get("data_as_of")
        or macro.get("data_as_of")
        or macro.get("latest_nse_trade_date")
        or briefing_data.get("briefing_date")
        or "Latest"
    )
    report_ts = str(
        briefing_data.get("generated_at")
        or macro.get("generated_at")
        or macro.get("report_timestamp")
        or ""
    )
    is_closed = session_state in ("WEEKEND", "CLOSED")
    idx_memberships_cfg = briefing_data.get("index_memberships") or {}

    vix = str(macro.get("india_vix_display") or "Data unavailable")
    nifty_200 = _safe_float(macro.get("nifty_vs_200dma_pct"))
    sec_adv = int(macro.get("sector_advances") or 0)
    sec_dec = int(macro.get("sector_declines") or 0)
    deliv_date_cov = str(cov.get("latest_delivery_date") or "Unavailable")
    deliv_lag = cov.get("delivery_stale_sessions")
    deliv_lag_txt = f"{deliv_lag} session(s)" if deliv_lag is not None else "Unknown"

    fii_net = _safe_float(flows.get("fii_net_cr"))
    dii_net = _safe_float(flows.get("dii_net_cr"))
    fii_buy = _safe_float(flows.get("fii_gross_buy_cr"))
    fii_sell = _safe_float(flows.get("fii_gross_sell_cr"))
    dii_buy = _safe_float(flows.get("dii_gross_buy_cr"))
    dii_sell = _safe_float(flows.get("dii_gross_sell_cr"))
    comb_net = _safe_float(flows.get("combined_net_cr"))
    cash_date = str(flows.get("cash_trade_date") or trade_date)
    cash_status = str(flows.get("cash_data_status") or "Unavailable")
    cash_source = str(flows.get("cash_source") or "NSE")
    deriv = flows.get("derivatives_oi") or {}
    posture_summary = str(macro.get("institutional_posture_summary") or "")

    # Cached S1 NSE Unusual Volume / Delivery
    s1_high_rows: List[List[str]] = []
    s1_churn_rows: List[List[str]] = []
    if nse_s1_items is None:
        try:
            s1_res = scan_nse_s1_unusual_volume(enable_live=False)
            nse_s1_items = list(s1_res.get("items") or [])
        except Exception:
            nse_s1_items = []
    for it in (nse_s1_items or []):
        sym = str(getattr(it, "symbol", "") or "").upper()
        if not sym:
            continue
        chg = _safe_float(getattr(it, "change_1d_pct", None))
        turn = _safe_float(getattr(it, "turnover_cr", None))
        rvol = _safe_float(getattr(it, "rvol", None))
        deliv = _safe_float(getattr(it, "delivery_pct", None))
        drat = _safe_float(getattr(it, "delivery_ratio", None))
        if deliv is not None and deliv < 25.0 and len(s1_churn_rows) < 25:
            s1_churn_rows.append([
                sym, _fmt_pct(chg), f"{turn:.1f} Cr" if turn is not None else "N/A",
                f"{deliv:.1f}%", f"{rvol:.2f}x" if rvol is not None else "N/A",
                gocharting_url(sym), screener_url(sym), nse_quote_url(sym),
            ])
        elif len(s1_high_rows) < 25:
            s1_high_rows.append([
                sym, _fmt_pct(chg), f"{turn:.1f} Cr" if turn is not None else "N/A",
                f"{deliv:.1f}%" if deliv is not None else "N/A",
                f"{rvol:.2f}x" if rvol is not None else "N/A",
                f"{drat:.2f}x" if drat is not None else "N/A",
                gocharting_url(sym), screener_url(sym), nse_quote_url(sym),
            ])

    # TVE assessments (purely reading existing outputs)
    df = decisions_df.copy() if isinstance(decisions_df, pd.DataFrame) else pd.DataFrame()
    if tve_assessments is None and not df.empty:
        tve_assessments = _compute_tve_list(df, footprints, capital_inr, risk_pct)
    tve_by_sym: Dict[str, TVEAssessment] = {
        str(a.symbol).upper(): a for a in (tve_assessments or []) if getattr(a, "symbol", "")
    }

    records: List[Dict[str, Any]] = []
    seen_syms: set[str] = set()
    buy_cnt = watch_cnt = wait_cnt = avoid_cnt = 0
    corp_intel_rows: List[Dict[str, str]] = []

    if not df.empty and "Stock" in df.columns:
        for _, row in df.iterrows():
            sym = str(row.get("Stock", "")).strip().upper()
            if not sym or sym in seen_syms:
                continue
            seen_syms.add(sym)
            dec = str(row.get("Decision", "") or "WAIT").strip().upper()
            if dec in ("BUY", "ELIGIBLE"):
                buy_cnt += 1
            elif dec == "WATCH":
                watch_cnt += 1
            elif dec == "AVOID":
                avoid_cnt += 1
            else:
                wait_cnt += 1

            fp = fp_by_sym.get(sym, {})
            tve = tve_by_sym.get(sym)
            ibi_cls = str(fp.get("classification") or row.get("Signal_Classification") or "WATCH")
            af_desc = _map_af_label(getattr(tve, "tve_classification", "") if tve else "", ibi_cls)
            entry = _safe_float(row.get("Entry_Trigger"))
            max_entry = _safe_float(row.get("Max_Entry"))
            sl = _safe_float(row.get("Stop_Loss"))
            tgt = _safe_float(row.get("Target"))
            rr = _safe_float(row.get("RR"))
            ret1 = _safe_float(fp.get("ret_1d_pct"))
            ret5 = _safe_float(fp.get("ret_5d_pct"), _safe_float(row.get("Pre_5D_Ret")))
            vol_r = _safe_float(fp.get("vol_ratio_1d"), _safe_float(row.get("Pre_5D_Vol")))
            deliv_p = _safe_float(fp.get("delivery_pct")) or (_safe_float(tve.delivery_pct) if tve else None)
            rs_n = _safe_float(fp.get("rs_nifty_5d"))
            rs_s = _safe_float(fp.get("rs_sector_5d"))

            pos = getattr(tve, "position_plan", None) if tve else None
            tve_qty = f"{pos.quantity} sh (₹{pos.investment_inr:,.0f})" if pos and pos.quantity > 0 else ("Deferred / Blocked" if dec in ("AVOID", "WAIT") else "Check SL")
            supp = fp.get("supporting_evidence") or ([str(row.get("Reason"))] if row.get("Reason") else [])
            contr = fp.get("contradicting_evidence") or ([str(row.get("Key_Risks"))] if row.get("Key_Risks") else [])

            cap_tier_val = str(fp.get("cap_tier") or row.get("Cap_Tier") or "UNVERIFIED")
            cap_ver_raw = row.get("Cap_Verified")
            cap_verified = bool(cap_ver_raw) if pd.notna(cap_ver_raw) else bool(fp.get("cap_verified", cap_tier_val in ("LARGE", "MID", "SMALL", "MICRO")))
            prov_tier = str(row.get("Provenance_Tier") or ("R0_FILING" if "CONFIRMED" in str(row.get("Verification") or "").upper() else "R2_CHANNEL_LEAD"))
            is_proc_raw = row.get("Procedural_Notice")
            is_proc = bool(is_proc_raw) if pd.notna(is_proc_raw) else False
            research_stage = str(row.get("Research_Stage") or ("PROCEDURAL_FILING" if is_proc else ("EARLY_DISCOVERY" if "EARLY" in ibi_cls.upper() else ("DEVELOPING_ACCUMULATION" if "ABSORPTION" in ibi_cls.upper() else ("LATE_MOMENTUM" if "LATE" in ibi_cls.upper() or "FADING" in ibi_cls.upper() else ("DISTRIBUTION_CHURN" if "DISTRIB" in ibi_cls.upper() else ("CONFIRMED_MOMENTUM" if "CONFIRMED" in ibi_cls.upper() else "CATALYST_EMERGING")))))))
            sector_val = str(fp.get("sector_name") or "UNMAPPED / NSE CASH")
            indices_list = list(fp.get("index_memberships") or idx_memberships_cfg.get(sym) or [])
            next_chk = _clean_cell(_what_to_see_next(af_desc, fp, row.to_dict()), 130)
            inval_txt = _clean_cell(fp.get("invalidation_condition") or "Review stop-loss & market regime gate", 120)

            row_dict = row.to_dict()
            lbl_txt, lbl_cls = _simple_company_event_label(row_dict)
            if len(corp_intel_rows) < 25 and str(row.get("Catalyst_Description") or row.get("Catalyst") or "").strip():
                corp_intel_rows.append({
                    "sym": sym,
                    "cap": CAP_PLAIN.get(cap_tier_val, cap_tier_val),
                    "headline": _clean_cell(row.get("Catalyst_Description") or row.get("Catalyst"), 140),
                    "simple_label": lbl_txt,
                    "label_cls": lbl_cls,
                    "date": str(row.get("Broadcast_Time") or trade_date)[:16],
                    "url": _safe_url(row.get("Source_URL")),
                    "gochart": gocharting_url(sym),
                })

            records.append({
                "rank": int(row.get("Rank")) if pd.notna(row.get("Rank")) else len(records) + 1,
                "sym": sym,
                "cap": cap_tier_val,
                "cap_plain": CAP_PLAIN.get(cap_tier_val, cap_tier_val),
                "cap_verified": cap_verified,
                "sector": sector_val,
                "indices": ", ".join(indices_list) if indices_list else "None mapped",
                "prov": prov_tier,
                "prov_plain": PROVENANCE_PLAIN.get(prov_tier, str(row.get("Source_Type") or "Market report")),
                "stage": research_stage,
                "stage_plain": STAGE_PLAIN.get(research_stage, research_stage.replace("_", " ").title()),
                "is_proc": is_proc,
                "exec_stance": str(row.get("Execution_Stance") or dec),
                "dec": dec,
                "claim": _clean_cell(row.get("Claim_Summary") or row.get("Catalyst_Description") or row.get("Catalyst"), 160),
                "why_watching": _clean_cell(row.get("Reason") or row.get("Catalyst_Description") or "Under monitoring per Common Sense filters.", 120),
                "pos_one": _clean_cell(supp[0], 105) if supp else "No strong positive confirmation yet",
                "con_one": _clean_cell(contr[0], 105) if contr else "Monitor follow-through & volume",
                "ret1": ret1,
                "ret1_s": _fmt_pct(ret1) if ret1 is not None else "Data unavailable",
                "ret5_s": _fmt_pct(ret5) if ret5 is not None else "Data unavailable",
                "vol_s": f"{vol_r:.2f}x" if vol_r is not None else "Data unavailable",
                "vol_plain": _format_vol_plain(vol_r),
                "deliv": deliv_p,
                "deliv_s": f"{deliv_p:.1f}%" if deliv_p is not None else "Data unavailable",
                "rs_n_s": f"{rs_n:+.2f} pp" if rs_n is not None else "Data unavailable",
                "rs_s_s": f"{rs_s:+.2f} pp" if rs_s is not None else "Data unavailable",
                "entry": f"₹{entry:,.2f}" if entry else "N/A",
                "max_entry": f"₹{max_entry:,.2f}" if max_entry else "N/A",
                "sl": f"₹{sl:,.2f}" if sl else "N/A",
                "tgt": f"₹{tgt:,.2f}" if tgt else "N/A",
                "rr": f"{rr:.2f}R" if rr else "N/A",
                "reaction": str(row.get("Reaction status") or ""),
                "sig_dates": f"1st Vol: {fp.get('first_volume_signal_date') or 'N/A'} | 1st Deliv: {fp.get('first_delivery_signal_date') or 'N/A'} | Earliest: {fp.get('earliest_signal_date') or 'N/A'}",
                "tve_trends": f"M:{tve.monthly_trend} · W:{tve.weekly_trend} · D:{tve.daily_trend}" if tve else "Unavailable",
                "dma": f"20D: {tve.dma_20 or 'N/A'} | 50D: {tve.dma_50 or 'N/A'} | 200D: {tve.dma_200 or 'N/A'}" if tve else "N/A",
                "cpr": f"Pivot {tve.cpr_pivot} | BC {tve.cpr_bc} – TC {tve.cpr_tc}" if tve and tve.cpr_pivot else "N/A",
                "zones": ", ".join(tve.value_zones_nearby) if (tve and tve.value_zones_nearby) else "No nearby 20/50 DMA or CPR zone",
                "liq": f"{tve.liquidity_status} (20D Avg ₹{tve.avg_turnover_20d_cr:.1f} Cr)" if tve else "Verify turnover",
                "tve_qty": tve_qty,
                "support": "; ".join([_clean_cell(x, 110) for x in supp[:3]]) or "None recorded",
                "contra": "; ".join([_clean_cell(x, 110) for x in contr[:3]]) or "No major contradiction flagged",
                "inval": inval_txt,
                "next_chk": next_chk,
                "src_url": _safe_url(row.get("Source_URL")),
                "gochart": gocharting_url(sym),
                "screener": screener_url(sym),
                "nse": nse_quote_url(sym),
                "history_5d": _load_5session_history(sym, deliv_p, str(fp.get("delivery_date") or deliv_date_cov)),
            })

    # Include notable unusual footprints not already in decisions_df
    for fp in footprints:
        sym = str(fp.get("symbol") or "").upper()
        if not sym or sym in seen_syms:
            continue
        vol_r = _safe_float(fp.get("vol_ratio_1d"), 0.0) or 0.0
        deliv_p = _safe_float(fp.get("delivery_pct"))
        cls_u = str(fp.get("classification") or "").upper()
        if vol_r < 1.5 and "ACCUM" not in cls_u and "DISTRIB" not in cls_u:
            continue
        seen_syms.add(sym)
        ret1 = _safe_float(fp.get("ret_1d_pct"))
        ret5 = _safe_float(fp.get("ret_5d_pct"))
        rs_n = _safe_float(fp.get("rs_nifty_5d"))
        rs_s = _safe_float(fp.get("rs_sector_5d"))
        cap_t = str(fp.get("cap_tier") or "UNVERIFIED")
        fp_stage = "DISTRIBUTION_CHURN" if "DISTRIB" in cls_u else ("EARLY_DISCOVERY" if "EARLY" in cls_u else ("DEVELOPING_ACCUMULATION" if "ABSORPTION" in cls_u else ("LATE_MOMENTUM" if "LATE" in cls_u else ("CONFIRMED_MOMENTUM" if "CONFIRMED" in cls_u else "CATALYST_EMERGING"))))
        supp = fp.get("supporting_evidence") or []
        contr = fp.get("contradicting_evidence") or []
        dec_fp = "AVOID" if "DISTRIB" in cls_u else "WATCH"
        if dec_fp == "AVOID":
            avoid_cnt += 1
        else:
            watch_cnt += 1
        records.append({
            "rank": len(records) + 1,
            "sym": sym,
            "cap": cap_t,
            "cap_plain": CAP_PLAIN.get(cap_t, cap_t),
            "cap_verified": bool(fp.get("cap_verified", cap_t in ("LARGE", "MID", "SMALL", "MICRO"))),
            "sector": str(fp.get("sector_name") or "UNMAPPED / NSE CASH"),
            "indices": ", ".join(fp.get("index_memberships") or idx_memberships_cfg.get(sym) or []) or "None mapped",
            "prov": "R3_FOOTPRINT_ONLY",
            "prov_plain": PROVENANCE_PLAIN["R3_FOOTPRINT_ONLY"],
            "stage": fp_stage,
            "stage_plain": STAGE_PLAIN.get(fp_stage, fp_stage),
            "is_proc": False,
            "exec_stance": "DO_NOT_CHASE" if dec_fp == "AVOID" else "INVESTIGATE_EARLY",
            "dec": dec_fp,
            "claim": "Participation footprint detected without text announcement",
            "why_watching": f"Volume {_format_vol_plain(vol_r)} without confirmed filing yet.",
            "pos_one": _clean_cell(supp[0], 105) if supp else "Elevated market participation",
            "con_one": _clean_cell(contr[0], 105) if contr else "No confirmed company filing yet",
            "ret1": ret1,
            "ret1_s": _fmt_pct(ret1) if ret1 is not None else "Data unavailable",
            "ret5_s": _fmt_pct(ret5) if ret5 is not None else "Data unavailable",
            "vol_s": f"{vol_r:.2f}x",
            "vol_plain": _format_vol_plain(vol_r),
            "deliv": deliv_p,
            "deliv_s": f"{deliv_p:.1f}%" if deliv_p is not None else "Data unavailable",
            "rs_n_s": f"{rs_n:+.2f} pp" if rs_n is not None else "Data unavailable",
            "rs_s_s": f"{rs_s:+.2f} pp" if rs_s is not None else "Data unavailable",
            "entry": "N/A", "max_entry": "N/A", "sl": "N/A", "tgt": "N/A", "rr": "N/A",
            "reaction": str(fp.get("absorption_hypothesis") or "INVESTIGATE"),
            "sig_dates": f"1st Vol: {fp.get('first_volume_signal_date') or 'N/A'} | Earliest: {fp.get('earliest_signal_date') or 'N/A'}",
            "tve_trends": "Check Daily/Weekly structure",
            "dma": f"200D dist: {_fmt_pct(fp.get('dist_200dma_pct'))}",
            "cpr": "Inspect GoCharting Floor Pivots",
            "zones": f"20D Supp: {fp.get('support_20d') or 'N/A'} | Res: {fp.get('resistance_20d') or 'N/A'}",
            "liq": f"20D Avg ₹{(_safe_float(fp.get('avg_turnover_20d_cr'), 0.0) or 0.0):.1f} Cr",
            "tve_qty": "Pending setup",
            "support": "; ".join([_clean_cell(x, 110) for x in supp[:3]]) or "Elevated volume",
            "contra": "; ".join([_clean_cell(x, 110) for x in contr[:3]]) or "No catalyst filing yet",
            "inval": _clean_cell(fp.get("invalidation_condition") or "Loss of 20D support", 120),
            "next_chk": "Verify filings & next-session follow-through",
            "src_url": "",
            "gochart": gocharting_url(sym),
            "screener": screener_url(sym),
            "nse": nse_quote_url(sym),
            "history_5d": _load_5session_history(sym, deliv_p, str(fp.get("delivery_date") or deliv_date_cov)),
        })

    # Discovery Categories (EMPTY categories MUST remain empty — never backfilled!)
    radar_buckets = [
        ("EARLY_DISCOVERY", "Early buying activity", "Stocks showing emerging unusual participation"),
        ("DEVELOPING_ACCUMULATION", "Possible accumulation developing", "Stocks showing potential demand absorption near support"),
        ("CATALYST_EMERGING", "Emerging company catalyst", "Companies with developing filings or sector/global leads"),
        ("CONFIRMED_MOMENTUM", "Confirmed momentum", "Stocks with stronger confirmed price & volume follow-through"),
        ("EXECUTION_READY", "High-conviction / eligible", "Stocks satisfying existing BUY / execution eligibility checks"),
    ]
    bucket_html_cards = ""
    stage_counts: Dict[str, int] = {}
    for bkey, btitle, bdesc in radar_buckets:
        if bkey == "EXECUTION_READY":
            matches = [r for r in records if r["dec"] in ("BUY", "ELIGIBLE") and not r["is_proc"]]
        else:
            matches = [r for r in records if r["stage"] == bkey and r["dec"] != "AVOID" and not r["is_proc"]]
        stage_counts[bkey] = len(matches)
        if matches:
            pills_html = " ".join(
                f'<button type="button" class="chip" onclick="openStockModal(\'{_esc(m["sym"])}\')"><b>{_esc(m["sym"])}</b> · {_esc(m["dec"])}</button>'
                for m in matches[:10]
            )
            extra = f' <span class="muted" style="font-size:11px;">+{len(matches) - 10} more below</span>' if len(matches) > 10 else ""
            body_html = f'<div class="chips" style="margin-top:8px;">{pills_html}{extra}</div>'
        else:
            body_html = (
                f'<div class="empty-slot"><span class="pill p-gy">EMPTY SLOT</span> '
                f'No qualifying stocks found today in <b>{_esc(bkey)}</b>. Keeping this category empty rather than forcing an opportunity.</div>'
            )
        bucket_html_cards += (
            f'<div class="bucket-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;">'
            f'  <span style="font-weight:700;font-size:14px;">{_esc(btitle)}</span>'
            f'  <span class="pill p-b">{len(matches)}</span>'
            f'</div>'
            f'<div class="muted" style="font-size:11.5px;">{_esc(bdesc)}</div>'
            f'{body_html}'
            f'</div>'
        )

    # Top 5 Overview Priority Candidates (max 5 non-late, non-procedural, non-avoid)
    priority_cands = [
        r for r in records
        if r["dec"] != "AVOID" and not r["is_proc"] and r["stage"] not in ("LATE_MOMENTUM", "DISTRIBUTION_CHURN", "PROCEDURAL_FILING")
    ][:5]
    top5_overview_html = ""
    for r in priority_cands:
        dcls = "p-g" if r["dec"] in ("BUY", "ELIGIBLE") else ("p-b" if r["dec"] == "WATCH" else "p-a")
        top5_overview_html += (
            f'<div class="scard">'
            f'  <div class="scard-head"><div><div class="ssym">{_esc(r["sym"])}</div><div class="smeta">{_esc(r["cap_plain"])} · {_esc(r["sector"])}</div></div>'
            f'  <span class="pill {dcls}">{_esc(r["dec"])}</span></div>'
            f'  <div class="sqa">'
            f'    <div><b class="pos">Positive:</b> {_esc(r["pos_one"])}</div>'
            f'    <div><b class="neg">Concern:</b> {_esc(r["con_one"])}</div>'
            f'    <div><b>Next:</b> {_esc(r["next_chk"])}</div>'
            f'  </div>'
            f'  <div class="scard-foot"><a href="{_esc(r["gochart"])}" target="_blank" rel="noopener">GoChart</a>'
            f'  <button type="button" class="btn-expand" onclick="openStockModal(\'{_esc(r["sym"])}\')">Inspect ↗</button></div>'
            f'</div>'
        )
    if not top5_overview_html:
        top5_overview_html = '<div class="empty-slot">No non-late, non-avoid priority candidates qualified today.</div>'

    # Sector Leading / Weakest & Market Summary
    sectors = macro.get("sector_performance") or []
    sorted_sec = sorted([s for s in sectors if _safe_float(s.get("change_1d_pct")) is not None], key=lambda x: float(x["change_1d_pct"]), reverse=True)
    lead_sec_txt = ", ".join(f"{str(s['name']).replace('NIFTY ', '')} ({_fmt_pct(s['change_1d_pct'])})" for s in sorted_sec[:3]) or "Data unavailable"
    weak_sec_txt = ", ".join(f"{str(s['name']).replace('NIFTY ', '')} ({_fmt_pct(s['change_1d_pct'])})" for s in sorted_sec[-3:]) or "Data unavailable"
    sec_tiles_html = "".join(
        f'<div class="sec-tile {"sec-up" if (_safe_float(s.get("change_1d_pct"), 0.0) or 0.0) > 0.1 else ("sec-dn" if (_safe_float(s.get("change_1d_pct"), 0.0) or 0.0) < -0.1 else "")}">'
        f'<div style="font-weight:700;font-size:11px;">{_esc(str(s.get("name", "")).replace("NIFTY ", ""))}</div>'
        f'<div style="font-size:13px;font-weight:800;">{_esc(_fmt_pct(_safe_float(s.get("change_1d_pct"))) if _safe_float(s.get("change_1d_pct")) is not None else "N/A")}</div>'
        f'<div class="muted" style="font-size:10.5px;">5D {_esc(_fmt_pct(_safe_float(s.get("ret_5d_pct"))) if _safe_float(s.get("ret_5d_pct")) is not None else "N/A")}</div>'
        f'</div>'
        for s in sectors
    ) or '<div class="muted">Sector benchmark series unavailable.</div>'

    mkt_title, mkt_sub = _plain_market_condition(regime_label, gate_status)
    mkt_interp = _build_market_interpretation(regime_label, sec_adv, sec_dec, fii_net, dii_net, nifty_200, str(macro.get("gate_reason") or ""))

    # Global Intelligence Cases -> plain "What happened / Why should I care / What next?"
    gi = flows.get("global_intelligence") or {}
    gi_cases = list(gi.get("discovery_cases") or [])
    gi_radar = list(gi.get("radar_alerts") or [])
    events_g_payload: List[Dict[str, str]] = []
    global_cards_html = ""
    for idx, c in enumerate(gi_cases[:15]):
        w1 = ", ".join(x.get("symbol", "") for x in (c.get("first_order_winners") or [])) or "None identified"
        w2 = ", ".join(x.get("symbol", "") for x in (c.get("second_order_winners") or [])) or "None identified"
        neg = ", ".join(x.get("symbol", "") for x in (c.get("negative_exposures") or [])) or "None identified"
        supp_l = [str(s) for s in (c.get("supporting_evidence") or [])]
        contr_l = [str(s) for s in (c.get("contradicting_evidence") or [])]
        q_l = [str(s) for s in (c.get("outstanding_questions") or [])]
        impact_dir = "Mixed" if (w1 != "None identified" and neg != "None identified") else ("Potentially Positive" if w1 != "None identified" else ("Potentially Negative" if neg != "None identified" else "Unclear"))
        why_care = supp_l[1] if len(supp_l) > 1 else (supp_l[0] if supp_l else "Check transmission to Indian companies.")
        watch_nxt = q_l[0] if q_l else "Await official company announcements or margin confirmation."
        events_g_payload.append({
            "case_id": str(c.get("case_id") or ""),
            "title": str(c.get("title") or ""),
            "outcome_label": str(c.get("outcome_label") or ""),
            "data_as_of": str(c.get("data_as_of") or trade_date),
            "why_care": why_care,
            "w1": w1,
            "w2": w2,
            "neg": neg,
            "risks": "; ".join(contr_l[:2]) or "Policy execution & commodity volatility",
            "watch_next": "; ".join(q_l[:3]) or watch_nxt,
        })
        global_cards_html += f"""
        <div class="scard">
          <div class="scard-head">
            <div><span class="pill p-b">{_esc(c.get('case_id'))}</span> <span class="pill p-gy">{_esc(impact_dir)}</span></div>
            <span class="muted" style="font-size:11px;">{_esc(c.get('data_as_of') or trade_date)}</span>
          </div>
          <div style="font-weight:700;font-size:14px;">What happened? {_esc(_clean_cell(c.get('title'), 110))}</div>
          <div class="sqa">
            <div><b>Why should I care?</b> {_esc(_clean_cell(why_care, 145))}</div>
            <div><b class="pos">Direct (+):</b> {_esc(w1)} · <b>Indirect (+):</b> {_esc(w2)}</div>
            <div><b class="neg">Potential risk (-):</b> {_esc(neg)}</div>
            <div><b>What should we watch next?</b> {_esc(_clean_cell(watch_nxt, 110))}</div>
          </div>
          <div class="scard-foot">
            <span class="pill p-a">{_esc(c.get('outcome_label'))}</span>
            <button type="button" class="btn-expand" onclick="openEventModal({idx})">Event Investigation ↗</button>
          </div>
        </div>
        """

    # Top developments summary for Overview (mix global cases + top verified filings)
    overview_dev_html = ""
    for idx, ev_p in enumerate(events_g_payload[:3]):
        overview_dev_html += (
            f'<div style="padding:8px 0;border-bottom:1px solid var(--line);">'
            f'<b>{_esc(_clean_cell(ev_p["title"], 95))}</b> <span class="pill p-b">{_esc(ev_p["case_id"])}</span>'
            f'<div class="muted" style="font-size:12px;">{_esc(_clean_cell(ev_p["why_care"], 130))} '
            f'<a href="#sec-intel" onclick="showSection(\'sec-intel\');openEventModal({idx});return false;">Open investigation ↗</a></div>'
            f'</div>'
        )
    for cr in corp_intel_rows[:max(0, 5 - len(events_g_payload[:3]))]:
        overview_dev_html += (
            f'<div style="padding:8px 0;border-bottom:1px solid var(--line);">'
            f'<b>{_esc(cr["sym"])}:</b> {_esc(_clean_cell(cr["headline"], 95))} <span class="pill {cr["label_cls"]}">{_esc(cr["simple_label"])}</span>'
            f'<div class="muted" style="font-size:12px;"><a href="#sec-radar" onclick="openStockModal(\'{_esc(cr["sym"])}\');return false;">Inspect company ↗</a></div>'
            f'</div>'
        )
    if not overview_dev_html:
        overview_dev_html = '<div class="muted">No major new developments recorded in current snapshot.</div>'

    # Indian Company Intelligence table
    corp_rows_html = "".join(
        f'<tr><td><b>{_esc(r["sym"])}</b><div class="muted" style="font-size:11px;">{_esc(r["cap"])}</div></td>'
        f'<td>{_esc(r["headline"])}</td>'
        f'<td><span class="pill {r["label_cls"]}">{_esc(r["simple_label"])}</span></td>'
        f'<td class="muted">{_esc(r["date"])}</td>'
        f'<td><a href="{_esc(r["gochart"])}" target="_blank" rel="noopener">GoChart</a>'
        f'{(" · <a href=\x22" + _esc(r["url"]) + "\x22 target=\x22_blank\x22 rel=\x22noopener\x22>Filing</a>") if r["url"] else ""}</td></tr>'
        for r in corp_intel_rows
    ) or '<tr><td colspan="5" class="muted">No company announcements in current snapshot.</td></tr>'

    # Raw Derivatives Participant OI table (inside collapsible details)
    idx_fut = deriv.get("index_futures") or {}
    stk_fut = deriv.get("stock_futures") or {}
    deriv_rows_html = "".join(
        f'<tr><td><b>{_esc(p)}</b></td>'
        f'<td class="{"pos" if (_safe_float((idx_fut.get(p) or {}).get("net"), 0) or 0) >= 0 else "neg"}">{_esc(_fmt_int_signed((idx_fut.get(p) or {}).get("net")))}</td>'
        f'<td class="{"pos" if (_safe_float((stk_fut.get(p) or {}).get("net"), 0) or 0) >= 0 else "neg"}">{_esc(_fmt_int_signed((stk_fut.get(p) or {}).get("net")))}</td></tr>'
        for p in ("FII", "DII", "Proprietary", "Clients")
        if idx_fut.get(p) or stk_fut.get(p)
    ) or '<tr><td colspan="3" class="muted">Derivatives participant OI unavailable.</td></tr>'

    # Multi-session Institutional Footprint History for top 4 active stocks
    hist_blocks_html = ""
    for r in records[:4]:
        if not r.get("history_5d"):
            continue
        tr_rows = "".join(
            f'<tr><td>{_esc(h["date"])}</td><td class="{"pos" if h["chg"].startswith("+") else ("neg" if h["chg"].startswith("-") else "")}">{_esc(h["chg"])}</td>'
            f'<td>{_esc(h["vol_x"])}</td><td>{_esc(h["deliv"])}</td><td>{_esc(h["note"])}</td></tr>'
            for h in r["history_5d"]
        )
        hist_blocks_html += (
            f'<div style="margin-bottom:12px;">'
            f'<div style="font-weight:700;margin-bottom:4px;">{_esc(r["sym"])} <span class="muted" style="font-weight:500;">({ _esc(r["cap_plain"]) } · {_esc(r["dec"])})</span></div>'
            f'<div class="tscroll"><table><thead><tr><th>Date</th><th>Price Move</th><th>Rel Volume</th><th>Delivery</th><th>Interpretation</th></tr></thead><tbody>{tr_rows}</tbody></table></div>'
            f'</div>'
        )
    if not hist_blocks_html:
        hist_blocks_html = '<div class="muted">Multi-session cached OHLCV history unavailable in current run.</div>'

    # Deals rows for JS
    deals_rows = [
        [
            str(dl.get("symbol") or "").upper(),
            f"{dl.get('deal_type') or 'DEAL'} · {dl.get('client_name') or 'Unknown'}",
            str(dl.get("classification") or "UNRECONCILED"),
            f"{dl.get('disclosed_activity') or ''} — {dl.get('interpretation') or ''}",
        ]
        for dl in (flows.get("deal_analysis") or [])[:25]
    ]

    # Section 05: Learning & History
    reassessed = list(briefing_data.get("reassessed_hypotheses") or [])
    follow_th = list(briefing_data.get("follow_through") or [])
    ft_persisted = sum(1 for f in follow_th if f.get("outcome_status") == "PERSISTED")
    ft_reversed = sum(1 for f in follow_th if f.get("outcome_status") in ("REVERSED", "FALSE_POSITIVE"))
    ft_unres = sum(1 for f in follow_th if f.get("outcome_status") not in ("PERSISTED", "REVERSED", "FALSE_POSITIVE"))

    ft_rows_html = "".join(
        f'<tr><td><b>{_esc(f.get("symbol"))}</b></td>'
        f'<td>{_esc(f.get("first_signal_date"))}</td>'
        f'<td>{_esc(STAGE_PLAIN.get(str(f.get("original_classification", "")).upper(), f.get("original_classification")))}</td>'
        f'<td>{_esc(f.get("sessions_elapsed", 0))}</td>'
        f'<td>{_esc(_fmt_pct(f.get("ret_1d_pct")) if f.get("ret_1d_pct") is not None else "N/A")}</td>'
        f'<td>{_esc(_fmt_pct(f.get("ret_3d_pct")) if f.get("ret_3d_pct") is not None else "N/A")}</td>'
        f'<td>{_esc(_fmt_pct(f.get("ret_5d_pct")) if f.get("ret_5d_pct") is not None else "N/A")}</td>'
        f'<td><span class="pill {"p-g" if f.get("outcome_status") == "PERSISTED" else ("p-r" if f.get("outcome_status") in ("REVERSED", "FALSE_POSITIVE") else "p-gy")}">{_esc(f.get("outcome_status"))}</span></td>'
        f'<td class="muted">{_esc(f.get("note"))}</td></tr>'
        for f in follow_th[:40]
    ) or '<tr><td colspan="9" class="muted">No prior tracked discovery snapshots evaluated yet. History builds automatically after subsequent runs.</td></tr>'

    lessons: List[str] = []
    if follow_th:
        lessons.append(f"Tracked {len(follow_th)} prior observation(s): {ft_persisted} positive follow-through, {ft_reversed} reversed/weakened, {ft_unres} unresolved (awaiting elapsed sessions).")
        if ft_reversed > ft_persisted and ft_reversed >= 2:
            lessons.append("Reversed outcomes currently outnumber persisted moves — avoid chasing entries in selective/weak regimes without follow-through.")
    else:
        lessons.append("Insufficient multi-day outcome sample size yet — no automatic strategy rule adjustments suggested.")

    # Data Integrity metadata statuses
    ohlcv_ok = trade_date and trade_date != "Latest"
    deliv_ok = deliv_date_cov not in ("", "Unavailable")
    cash_ok = "Unavailable" not in cash_status
    deriv_ok = bool(deriv)
    gi_ok = len(gi_cases) > 0 or int(gi.get("raw_articles_count") or 0) > 0
    mcp_h = flows.get("nse_mcp_health") or {}
    mcp_ok = bool(mcp_h.get("healthy"))
    all_adv = macro.get("all_stock_advances")
    all_dec = macro.get("all_stock_declines")
    all_breadth_txt = f"All-NSE: {int(all_adv):,}A / {int(all_dec):,}D · " if (all_adv is not None and all_dec is not None) else ""

    no_buy_banner = (
        '<div class="callout warn-box" style="margin-bottom:12px;"><b>No confirmed BUY opportunities today.</b> '
        'The watchlist below contains stocks worth monitoring closely once price, volume, or market conditions confirm.</div>'
        if buy_cnt == 0
        else f'<div class="callout" style="margin-bottom:12px;"><b>{buy_cnt} confirmed BUY setup(s)</b> qualified alongside research candidates below.</div>'
    )

    body_html = f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Common Sense IBI — Market Intelligence ({_esc(trade_date)})</title>
<style>{HTML_CSS}</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-in">
    <div>
      <div class="brand-row">
        <span class="brand-title">COMMON SENSE IBI</span>
        <span class="brand-sub">Market &amp; Institutional Intelligence Dashboard</span>
      </div>
      <div class="meta-pills">
        <span class="mpill">Data As Of: {_esc(trade_date)}</span>
        <span class="mpill {'closed' if is_closed else 'live'}">Session State: {_esc(session_state)}{' (MARKET CLOSED / CACHED)' if is_closed else ''}</span>
        <span class="mpill">Generated: {_esc(report_ts or 'Latest')}</span>
      </div>
    </div>
    <div class="top-ctrl">
      <input id="topSrch" class="srch" type="search" placeholder="Search stock or event..."/>
      <button id="themeBtn" class="btn-ui" type="button">Dark Theme</button>
      <button id="szBtn" class="btn-ui" type="button">Size</button>
    </div>
  </div>
  <nav class="dnav" aria-label="Primary sections">
    <div class="dnav-in">
      <button type="button" class="ntab on" data-sec="sec-overview"><span class="num">01</span> Overview</button>
      <button type="button" class="ntab" data-sec="sec-radar"><span class="num">02</span> Opportunity Radar</button>
      <button type="button" class="ntab" data-sec="sec-intel"><span class="num">03</span> Intelligence</button>
      <button type="button" class="ntab" data-sec="sec-inst"><span class="num">04</span> Institutional Behaviour</button>
      <button type="button" class="ntab" data-sec="sec-history"><span class="num">05</span> Learning &amp; History</button>
    </div>
  </nav>
</header>

<div class="int-strip">
  <div class="int-box">
    <span class="int-lbl">Data Integrity</span>
    <span class="int-item"><i class="dot {'d-g' if ohlcv_ok else 'd-gy'}"></i>Market data: <b>{'Verified (' + _esc(trade_date) + ')' if ohlcv_ok else 'Unavailable'}</b></span>
    <span class="int-item"><i class="dot {'d-g' if (deliv_ok and deliv_lag == 0) else ('d-a' if deliv_ok else 'd-gy')}"></i>Delivery: <b>{_esc(deliv_date_cov)}</b> (Lag: {_esc(deliv_lag_txt)})</span>
    <span class="int-item"><i class="dot {'d-a' if 'Provisional' in cash_status else ('d-g' if cash_ok else 'd-gy')}"></i>FII/DII: <b>{_esc(cash_status)}</b></span>
    <span class="int-item"><i class="dot {'d-g' if deriv_ok else 'd-gy'}"></i>Derivatives OI: <b>{'Verified' if deriv_ok else 'Unavailable'}</b></span>
    <span class="int-item"><i class="dot {'d-g' if gi_ok else 'd-gy'}"></i>Global intel: <b>{_esc(str(gi.get('sources_count', 0)) + ' sources') if gi_ok else 'Cached / Unavailable'}</b></span>
    <span class="int-item"><i class="dot {'d-g' if mcp_ok else 'd-gy'}"></i>NSE MCP: <b>{'Connected (Bhavcopy + CM)' if mcp_ok else 'Fallback / Cached'}</b></span>
  </div>
</div>

<main class="wrap">
  <!-- SECTION 01: OVERVIEW -->
  <section id="sec-overview" class="sec-panel on">
    <div class="g6">
      <div class="mcard">
        <div class="mlbl">Market Condition</div>
        <div class="mval">{_esc(mkt_title)}</div>
        <div class="msub">{_esc(mkt_sub)} · India VIX: <b>{_esc(vix)}</b></div>
      </div>
      <div class="mcard">
        <div class="mlbl">Market Breadth</div>
        <div class="mval">{sec_adv} Advancing / {sec_dec} Declining</div>
        <div class="msub">{_esc(all_breadth_txt)}Sectors ({_esc(trade_date)}) · Nifty vs 200D: <b>{_esc(_fmt_pct(nifty_200) if nifty_200 is not None else 'N/A')}</b></div>
      </div>
      <div class="mcard">
        <div class="mlbl">FII Net Cash</div>
        <div class="mval {'pos' if (fii_net or 0) >= 0 else 'neg'}">{_esc(_fmt_cr(fii_net, True))}</div>
        <div class="msub">{_esc(cash_date)} · {_esc(cash_status)}</div>
      </div>
      <div class="mcard">
        <div class="mlbl">DII Net Cash</div>
        <div class="mval {'pos' if (dii_net or 0) >= 0 else 'neg'}">{_esc(_fmt_cr(dii_net, True))}</div>
        <div class="msub">{_esc(cash_date)} · {_esc(cash_status)}</div>
      </div>
      <div class="mcard">
        <div class="mlbl">Leading Sectors</div>
        <div class="mval" style="font-size:14px;">{_esc(lead_sec_txt)}</div>
        <div class="msub">1-day sector leadership ({_esc(trade_date)})</div>
      </div>
      <div class="mcard">
        <div class="mlbl">Weakest Sectors</div>
        <div class="mval" style="font-size:14px;">{_esc(weak_sec_txt)}</div>
        <div class="msub">1-day sector pressure ({_esc(trade_date)})</div>
      </div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Today's Market Interpretation</span><span class="csub">Evidence-based summary</span></div>
      <div class="callout">{_esc(mkt_interp)}</div>
      <div class="opp-strip">
        <span class="opp-chip">Evaluated: <b>{len(records)}</b></span>
        <span class="opp-chip">Early buying: <b>{stage_counts.get('EARLY_DISCOVERY', 0)}</b></span>
        <span class="opp-chip">Developing accumulation: <b>{stage_counts.get('DEVELOPING_ACCUMULATION', 0)}</b></span>
        <span class="opp-chip">Emerging catalysts: <b>{stage_counts.get('CATALYST_EMERGING', 0)}</b></span>
        <span class="opp-chip">Confirmed momentum: <b>{stage_counts.get('CONFIRMED_MOMENTUM', 0)}</b></span>
        <span class="opp-chip">Queue: <b>{buy_cnt} BUY · {watch_cnt} WATCH · {wait_cnt} WAIT · {avoid_cnt} AVOID</b></span>
      </div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Stocks Worth Watching (Top {len(priority_cands)} Priority)</span><button type="button" class="btn-ui" onclick="showSection('sec-radar')">Open Full Radar ↗</button></div>
      {no_buy_banner}
      <div class="scard-grid">{top5_overview_html}</div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Today's Important Developments</span><button type="button" class="btn-ui" onclick="showSection('sec-intel')">Open Intelligence ↗</button></div>
      {overview_dev_html}
    </div>
  </section>

  <!-- SECTION 02: OPPORTUNITY RADAR -->
  <section id="sec-radar" class="sec-panel">
    <div class="card">
      <div class="ctitle"><span>Discovery Categories</span><span class="csub">Existing Common Sense stages — empty categories never backfilled</span></div>
      <div class="bucket-grid">{bucket_html_cards}</div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Research Stock Cards</span><span class="csub" id="radarCnt">Showing {len(records)} stocks</span></div>
      <div class="toolbar">
        <div class="chips">
          <button type="button" class="chip on" data-f="ALL">All ({len(records)})</button>
          <button type="button" class="chip" data-f="WATCH">WATCH ({watch_cnt})</button>
          <button type="button" class="chip" data-f="WAIT">WAIT ({wait_cnt})</button>
          <button type="button" class="chip" data-f="AVOID">AVOID ({avoid_cnt})</button>
          <button type="button" class="chip" data-f="EARLY">Early / Developing</button>
          <button type="button" class="chip" data-f="LARGE">Large Cap</button>
          <button type="button" class="chip" data-f="MIDSMALL">Mid / Small / Micro</button>
          <button type="button" class="chip" data-f="HDEL">Delivery ≥ 50%</button>
        </div>
        <input id="radarSrch" class="srch" type="search" placeholder="Filter by symbol, sector, catalyst..."/>
      </div>
      <div id="radarCards" class="scard-grid"></div>
    </div>

    <details class="acc">
      <summary><span>Full Technical Stock Ledger ({len(records)} Evaluated Stocks)</span><span class="csub">Expand compact institutional table &amp; trade levels</span></summary>
      <div class="tscroll">
        <table>
          <thead><tr><th>#</th><th>Stock</th><th>1D / 5D</th><th>Rel Vol</th><th>Delivery</th><th>Nifty 5D</th><th>Stage &amp; Origin</th><th>Decision</th><th>Trade Levels</th><th></th></tr></thead>
          <tbody id="fullLedgerTb"></tbody>
        </table>
      </div>
    </details>
  </section>

  <!-- SECTION 03: INTELLIGENCE -->
  <section id="sec-intel" class="sec-panel">
    <div class="card">
      <div class="ctitle"><span>Appendix D — Global Event Intelligence &amp; Opportunity Discovery Cases ({len(gi_cases)})</span><span class="csub">What happened · Why should I care · What should we watch next</span></div>
      <div class="chips" style="margin-bottom:10px;">{"".join(f'<span class="pill p-a">{_esc(r.get("theme"))} ({_esc(r.get("event_count"))})</span>' for r in gi_radar[:6]) or '<span class="muted" style="font-size:12px;">No converging Global Radar alerts in current snapshot.</span>'}</div>
      <div class="scard-grid">{global_cards_html or '<div class="empty-slot">No global transmission cases active in current snapshot.</div>'}</div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Indian Company Intelligence ({len(corp_intel_rows)} Filings &amp; Leads)</span><span class="csub">Routine board meetings &amp; statutory notices separated cleanly</span></div>
      <div class="tscroll">
        <table>
          <thead><tr><th>Company</th><th>Announcement / Lead</th><th>Plain Assessment</th><th>Time</th><th>Links</th></tr></thead>
          <tbody>{corp_rows_html}</tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- SECTION 04: INSTITUTIONAL BEHAVIOUR -->
  <section id="sec-inst" class="sec-panel">
    <div class="g2">
      <div class="card">
        <div class="ctitle"><span>FII / FPI Cash Activity</span><span class="csub">{_esc(cash_date)} · {_esc(cash_status)}</span></div>
        <div class="mval {'pos' if (fii_net or 0) >= 0 else 'neg'}">{_esc(_fmt_cr(fii_net, True))} Net</div>
        <div class="muted" style="font-size:12px;margin-top:6px;">Gross Buy: <b>{_esc(_fmt_cr(fii_buy, False))}</b> · Gross Sell: <b>{_esc(_fmt_cr(fii_sell, False))}</b> · Source: {_esc(cash_source)}</div>
      </div>
      <div class="card">
        <div class="ctitle"><span>DII Cash Activity</span><span class="csub">{_esc(cash_date)} · {_esc(cash_status)}</span></div>
        <div class="mval {'pos' if (dii_net or 0) >= 0 else 'neg'}">{_esc(_fmt_cr(dii_net, True))} Net</div>
        <div class="muted" style="font-size:12px;margin-top:6px;">Gross Buy: <b>{_esc(_fmt_cr(dii_buy, False))}</b> · Gross Sell: <b>{_esc(_fmt_cr(dii_sell, False))}</b> · Combined Net: <b>{_esc(_fmt_cr(comb_net, True))}</b></div>
      </div>
    </div>

    <div class="card">
      <div class="ctitle"><span>What Derivatives Positioning Means</span><span class="csub">FII, DII, Proprietary &amp; Clients</span></div>
      <div class="callout">{_esc(posture_summary or 'Futures OI reflects hedging and positioning mix across participants; it is not direct proof of directional conviction.')}</div>
      <details class="acc" style="margin-top:10px;">
        <summary><span>Raw Participant Futures Net OI Table</span><span class="csub">NSE Clearing participant contracts</span></summary>
        <div class="tscroll"><table><thead><tr><th>Participant</th><th>Index Futures Net</th><th>Stock Futures Net</th></tr></thead><tbody>{deriv_rows_html}</tbody></table></div>
      </details>
    </div>

    <div class="card">
      <div class="ctitle"><span>Sector Performance &amp; Unusual Activity Categories</span><span class="csub">Delivery, Volume, Churn &amp; Bulk/Block Deals</span></div>
      <div class="sec-row" style="margin-bottom:12px;">{sec_tiles_html}</div>
      <div class="g3">
        <div class="mcard"><div class="mlbl">Unusual Delivery</div><div class="mval">{len(s1_high_rows)}</div><div class="msub">Delivery behaviour differs meaningfully from normal history (not standalone proof of buying).</div></div>
        <div class="mcard"><div class="mlbl">High Intraday Activity</div><div class="mval">{len(s1_churn_rows)}</div><div class="msub">High trading volume with low (&lt;25%) delivery — verify before trusting breakout.</div></div>
        <div class="mcard"><div class="mlbl">Bulk / Block Deals</div><div class="mval">{len(deals_rows)}</div><div class="msub">Disclosed exchange transactions (matched two-sided trades kept separate).</div></div>
      </div>
      <div style="display:flex;flex-direction:column;gap:8px;margin-top:12px;">
        <details class="acc"><summary><span>Unusual Delivery Leaders ({len(s1_high_rows)})</span><span class="csub">Expand exchange S1 list</span></summary><div class="tscroll"><table><thead><tr><th>Symbol</th><th>1D %</th><th>Turnover</th><th>Delivered</th><th>Rel Vol</th><th>Deliv Ratio</th></tr></thead><tbody id="s1tb"></tbody></table></div></details>
        <details class="acc"><summary><span>High Intraday Activity / Churn Watch ({len(s1_churn_rows)})</span><span class="csub">&lt;25% delivery</span></summary><div class="tscroll"><table><thead><tr><th>Symbol</th><th>1D %</th><th>Turnover</th><th>Delivered</th><th>Rel Vol</th></tr></thead><tbody id="chtb"></tbody></table></div></details>
        <details class="acc"><summary><span>Reconciled Bulk &amp; Block Deals ({len(deals_rows)})</span><span class="csub">Counterparty disclosure</span></summary><div class="tscroll"><table><thead><tr><th>Symbol</th><th>Deal &amp; Client</th><th>Classification</th><th>Details</th></tr></thead><tbody id="dltb"></tbody></table></div></details>
      </div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Institutional Footprint History (Last 5 Completed Sessions)</span><span class="csub">Actual cached session tape — missing delivery never fabricated</span></div>
      {hist_blocks_html}
    </div>
  </section>

  <!-- SECTION 05: LEARNING & HISTORY -->
  <section id="sec-history" class="sec-panel">
    <div class="g3">
      <div class="mcard"><div class="mlbl">Tracked Discoveries</div><div class="mval">{len(follow_th)}</div><div class="msub">Prior observations tracked from immutable history</div></div>
      <div class="mcard"><div class="mlbl">Positive Follow-Through</div><div class="mval pos">{ft_persisted}</div><div class="msub">Hypotheses that held gain &gt; +1.5%</div></div>
      <div class="mcard"><div class="mlbl">Reversed / Unresolved</div><div class="mval">{ft_reversed} Rev / {ft_unres} Unres</div><div class="msub">Reassessed hypotheses: {len(reassessed)}</div></div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Empirical Lessons &amp; Guardrails</span><span class="csub">Derived strictly from tracked outcomes</span></div>
      {"".join(f'<div style="margin-bottom:5px;">• {_esc(ln)}</div>' for ln in lessons)}
      <div class="muted" style="font-size:12px;margin-top:6px;">Active IST session guidance: {_esc(get_current_session_window_guidance())}</div>
    </div>

    <div class="card">
      <div class="ctitle"><span>Research Outcome Tracker</span><span class="csub">Forward returns measured without altering historical classification</span></div>
      <div class="tscroll">
        <table>
          <thead><tr><th>Stock</th><th>Signal Date</th><th>Initial Observation</th><th>Sessions</th><th>1D</th><th>3D</th><th>5D</th><th>Outcome</th><th>Note</th></tr></thead>
          <tbody>{ft_rows_html}</tbody>
        </table>
      </div>
    </div>
  </section>

  <section class="disc">
    <b>Research Integrity &amp; Risk Safeguards:</b> This dashboard presents existing Common Sense IBI and TVE conclusions in simpler language without changing trading rules or creating automated orders. Existing 50/200 DMA, VWAP, gap, and stop-loss rules remain authoritative.
  </section>
</main>

<!-- Android Bottom Navigation -->
<nav class="mnav" aria-label="Mobile sections">
  <button type="button" class="mbtn on" data-sec="sec-overview"><span class="ico">📊</span>Overview</button>
  <button type="button" class="mbtn" data-sec="sec-radar"><span class="ico">🎯</span>Radar</button>
  <button type="button" class="mbtn" data-sec="sec-intel"><span class="ico">🌐</span>Intel</button>
  <button type="button" class="mbtn" data-sec="sec-inst"><span class="ico">🏦</span>IBI</button>
  <button type="button" class="mbtn" data-sec="sec-history"><span class="ico">📚</span>History</button>
</nav>

<div id="modalBg" class="modal-bg" role="dialog" aria-modal="true">
  <div id="modalBody" class="modal-box"></div>
</div>
"""

    script_block = (
        HTML_SCRIPT
        .replace("__STOCKS_JSON__", _json_for_script(records))
        .replace("__EVENTS_G_JSON__", _json_for_script(events_g_payload))
        .replace("__S1_HIGH_JSON__", _json_for_script(s1_high_rows))
        .replace("__S1_CHURN_JSON__", _json_for_script(s1_churn_rows))
        .replace("__DEALS_JSON__", _json_for_script(deals_rows))
    )
    return body_html + script_block + "\n</body>\n</html>\n"


def write_ibi_briefing_html(
    briefing_data: Dict[str, Any],
    decisions_df: pd.DataFrame,
    out_path: Path,
    tve_assessments: Optional[List[TVEAssessment]] = None,
    nse_s1_items: Optional[List[Any]] = None,
    capital_inr: float = 100_000.0,
    risk_pct: float = 1.0,
) -> Path:
    """Write the self-contained 5-section HTML report to disk using LF line endings."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    html_text = build_ibi_briefing_html(
        briefing_data=briefing_data,
        decisions_df=decisions_df,
        tve_assessments=tve_assessments,
        nse_s1_items=nse_s1_items,
        capital_inr=capital_inr,
        risk_pct=risk_pct,
    )
    out_path.write_bytes(html_text.encode("utf-8"))
    return out_path
