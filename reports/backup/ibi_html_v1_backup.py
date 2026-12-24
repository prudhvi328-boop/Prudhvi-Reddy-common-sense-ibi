"""Self-contained interactive HTML IBI Intelligence Briefing generator.

Builds a crisp, responsive, mobile-friendly single-file HTML briefing directly
from structured Common Sense Strategy outputs (`briefing_data`, `decisions_df`,
cached S1 NSE unusual volume/delivery data, and TVE assessments) — avoiding
lossy PDF-to-HTML conversion while preserving every calculation, link, and disclaimer.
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


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def _safe_url(url: Any) -> str:
    s = str(url or "").strip()
    if s.startswith("https://") or s.startswith("http://"):
        return s
    return ""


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
    raw = json.dumps(obj, ensure_ascii=False, default=str)
    return raw.replace("</", "<\\/")


def _fmt_cr(val: Any, signed: bool = True) -> str:
    v = _safe_float(val)
    if v is None:
        return "Unavailable"
    if signed:
        sign = "+" if v > 0 else ("-" if v < 0 else "")
        return f"{sign}₹{abs(v):,.2f} Cr"
    return f"₹{v:,.2f} Cr"


def _fmt_int_signed(val: Any) -> str:
    v = _safe_float(val)
    if v is None:
        return "N/A"
    iv = int(round(v))
    sign = "+" if iv > 0 else ""
    return f"{sign}{iv:,}"


def _build_fii_dii_svg(fii_net: Optional[float], dii_net: Optional[float], comb_net: Optional[float]) -> str:
    vals = [v for v in (fii_net, dii_net, comb_net) if v is not None]
    if not vals:
        return '<div class="muted" style="font-size:12px;">FII/DII cash flow values unavailable.</div>'
    max_abs = max([abs(v) for v in vals] + [1.0])
    rows = [
        ("FII / FPI Net", fii_net),
        ("DII Net", dii_net),
        ("Combined Net", comb_net),
    ]
    bars_html: List[str] = []
    for label, v in rows:
        if v is None:
            pct = 0.0
            color = "#94a3b8"
            val_txt = "Unavailable"
        else:
            pct = min(100.0, max(3.0, (abs(v) / max_abs) * 100.0))
            color = "#059669" if v >= 0 else "#dc2626"
            val_txt = _fmt_cr(v, signed=True)
        bars_html.append(
            f'<div class="bar-row">'
            f'<div class="bar-lbl">{_esc(label)}</div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{pct:.1f}%;background:{color};"></div></div>'
            f'<div class="bar-val" style="color:{color};">{_esc(val_txt)}</div>'
            f"</div>"
        )
    return '<div class="bar-list">' + "".join(bars_html) + "</div>"


def _build_deriv_svg(deriv: Dict[str, Any]) -> str:
    if not isinstance(deriv, dict) or not deriv:
        return '<div class="muted" style="font-size:12px;">Derivatives participant OI unavailable.</div>'
    parts = ["FII", "DII", "Proprietary", "Clients"]
    idx_fut = deriv.get("index_futures") or {}
    stk_fut = deriv.get("stock_futures") or {}
    rows: List[str] = []
    all_vals = []
    for p in parts:
        iv = _safe_float((idx_fut.get(p) or {}).get("net"), 0.0) or 0.0
        sv = _safe_float((stk_fut.get(p) or {}).get("net"), 0.0) or 0.0
        all_vals.extend([abs(iv), abs(sv)])
    max_oi = max(all_vals + [1.0])

    for p in parts:
        iv = _safe_float((idx_fut.get(p) or {}).get("net"))
        sv = _safe_float((stk_fut.get(p) or {}).get("net"))
        ic = "#059669" if (iv or 0) >= 0 else "#dc2626"
        sc = "#0284c7" if (sv or 0) >= 0 else "#d97706"
        iw = min(100.0, max(2.0, (abs(iv or 0) / max_oi) * 100.0)) if iv is not None else 0.0
        sw = min(100.0, max(2.0, (abs(sv or 0) / max_oi) * 100.0)) if sv is not None else 0.0
        rows.append(
            f'<div class="oi-row">'
            f'<div class="oi-part">{_esc(p)}</div>'
            f'<div class="oi-bars">'
            f'  <div class="oi-line"><span class="oi-tag">Idx Fut</span>'
            f'    <div class="bar-track thin"><div class="bar-fill" style="width:{iw:.1f}%;background:{ic};"></div></div>'
            f'    <span class="oi-num" style="color:{ic};">{_esc(_fmt_int_signed(iv))}</span></div>'
            f'  <div class="oi-line"><span class="oi-tag">Stk Fut</span>'
            f'    <div class="bar-track thin"><div class="bar-fill" style="width:{sw:.1f}%;background:{sc};"></div></div>'
            f'    <span class="oi-num" style="color:{sc};">{_esc(_fmt_int_signed(sv))}</span></div>'
            f"</div></div>"
        )
    return '<div class="oi-wrap">' + "".join(rows) + "</div>"


def _sector_heat_class(ret_1d: Optional[float]) -> str:
    if ret_1d is None:
        return "sec-flat"
    if ret_1d >= 1.25:
        return "sec-bull2"
    if ret_1d > 0.15:
        return "sec-bull1"
    if ret_1d <= -1.25:
        return "sec-bear2"
    if ret_1d < -0.15:
        return "sec-bear1"
    return "sec-flat"


def build_ibi_briefing_html(
    briefing_data: Dict[str, Any],
    decisions_df: pd.DataFrame,
    tve_assessments: Optional[List[TVEAssessment]] = None,
    nse_s1_items: Optional[List[Any]] = None,
    capital_inr: float = 100_000.0,
    risk_pct: float = 1.0,
) -> str:
    """Render a complete, self-contained interactive HTML IBI Intelligence Briefing."""
    macro = briefing_data.get("macro_regime", {}) or {}
    flows = briefing_data.get("flows", {}) or {}
    cov = briefing_data.get("coverage", {}) or {}
    footprints = briefing_data.get("footprints", []) or []
    fp_by_sym = {
        str(fp.get("symbol", "")).upper(): fp
        for fp in footprints
        if fp.get("symbol")
    }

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
    is_market_closed = session_state in ("WEEKEND", "CLOSED")
    idx_memberships_cfg = briefing_data.get("index_memberships") or {}
    vix = str(macro.get("india_vix_display") or "N/A")
    nifty_200 = _safe_float(macro.get("nifty_vs_200dma_pct"))
    sec_adv = macro.get("sector_advances", 0)
    sec_dec = macro.get("sector_declines", 0)
    deliv_lag = cov.get("delivery_stale_sessions")
    deliv_lag_txt = f"{deliv_lag} session(s)" if deliv_lag is not None else "N/A"
    cov_scanned = cov.get("total_scanned", 0)
    cov_targeted = cov.get("total_targeted", 0)
    cov_excl = cov.get("excluded_count", 0)

    # FII / DII & Derivatives
    fii_net = _safe_float(flows.get("fii_net_cr"))
    dii_net = _safe_float(flows.get("dii_net_cr"))
    comb_net = _safe_float(flows.get("combined_net_cr"))
    cash_date = str(flows.get("cash_trade_date") or trade_date)
    cash_status = str(flows.get("cash_data_status") or "Provisional (NSE)")
    deriv = flows.get("derivatives_oi") or {}
    fii_idx_net = ((deriv.get("index_futures") or {}).get("FII") or {}).get("net")
    fii_stk_net = ((deriv.get("stock_futures") or {}).get("FII") or {}).get("net")
    posture_summary = str(macro.get("institutional_posture_summary") or "")

    # Cached S1 NSE full-market unusual volume / delivery scan
    s1_status = ""
    s1_high_rows: List[List[str]] = []
    s1_churn_rows: List[List[str]] = []
    if nse_s1_items is None:
        try:
            s1_res = scan_nse_s1_unusual_volume(enable_live=False)
            nse_s1_items = list(s1_res.get("items") or [])
            s1_status = str(s1_res.get("status_note") or "")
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
        links = {
            "g": gocharting_url(sym),
            "s": screener_url(sym),
            "n": nse_quote_url(sym),
        }
        if deliv is not None and deliv < 25.0 and len(s1_churn_rows) < 25:
            s1_churn_rows.append([
                sym,
                _fmt_pct(chg),
                f"{turn:.1f} Cr" if turn is not None else "N/A",
                f"{deliv:.1f}%",
                f"{rvol:.2f}x" if rvol is not None else "N/A",
                links["g"],
                links["s"],
                links["n"],
            ])
        elif len(s1_high_rows) < 25:
            s1_high_rows.append([
                sym,
                _fmt_pct(chg),
                f"{turn:.1f} Cr" if turn is not None else "N/A",
                f"{deliv:.1f}%" if deliv is not None else "N/A",
                f"{rvol:.2f}x" if rvol is not None else "N/A",
                f"{drat:.2f}x" if drat is not None else "N/A",
                links["g"],
                links["s"],
                links["n"],
            ])

    # TVE assessments
    df = decisions_df.copy() if isinstance(decisions_df, pd.DataFrame) else pd.DataFrame()
    if tve_assessments is None and not df.empty:
        tve_assessments = _compute_tve_list(df, footprints, capital_inr, risk_pct)
    tve_by_sym: Dict[str, TVEAssessment] = {
        str(a.symbol).upper(): a for a in (tve_assessments or []) if getattr(a, "symbol", "")
    }

    # Build Master Stock Ledger payload (all actionable + WATCH + WAIT + AVOID rows, deduplicated cleanly)
    records: List[Dict[str, Any]] = []
    seen_syms: set[str] = set()
    watch_cnt = 0
    wait_cnt = 0
    avoid_cnt = 0
    buy_cnt = 0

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
            af_code = "DIST" if ("DIST" in af_desc.upper() or dec == "AVOID") else (af_desc.split()[0].upper() if af_desc else "E")

            entry = _safe_float(row.get("Entry_Trigger"))
            max_entry = _safe_float(row.get("Max_Entry"))
            sl = _safe_float(row.get("Stop_Loss"))
            tgt = _safe_float(row.get("Target"))
            rr = _safe_float(row.get("RR"))

            ret1 = _safe_float(fp.get("ret_1d_pct"))
            ret5 = _safe_float(fp.get("ret_5d_pct"), _safe_float(row.get("Pre_5D_Ret")))
            vol_r = _safe_float(fp.get("vol_ratio_1d"), _safe_float(row.get("Pre_5D_Vol")))
            deliv_p = _safe_float(fp.get("delivery_pct"))
            if deliv_p is None and tve is not None:
                deliv_p = _safe_float(tve.delivery_pct)
            rs_n = _safe_float(fp.get("rs_nifty_5d"))
            rs_s = _safe_float(fp.get("rs_sector_5d"))

            pos = getattr(tve, "position_plan", None) if tve else None
            tve_qty = f"{pos.quantity} sh (₹{pos.investment_inr:,.0f})" if pos and pos.quantity > 0 else (
                "Blocked / Wait" if dec in ("AVOID", "WAIT") else "Check SL"
            )
            tve_trends = (
                f"M:{tve.monthly_trend} · W:{tve.weekly_trend} · D:{tve.daily_trend}"
                if tve
                else "Insufficient cached 1Y OHLCV"
            )
            tve_liq = (
                f"{tve.liquidity_status} (20D Avg ₹{tve.avg_turnover_20d_cr:.1f} Cr)"
                if tve
                else "Verify exchange turnover"
            )
            tve_zones = ", ".join(tve.value_zones_nearby) if (tve and tve.value_zones_nearby) else "No nearby 20/50 DMA or CPR zone"
            cpr_str = (
                f"Pivot {tve.cpr_pivot} | BC {tve.cpr_bc} – TC {tve.cpr_tc}"
                if tve and tve.cpr_pivot
                else "N/A"
            )
            dma_str = (
                f"20D: {tve.dma_20 or 'N/A'} | 50D: {tve.dma_50 or 'N/A'} | 200D: {tve.dma_200 or 'N/A'}"
                if tve
                else "N/A"
            )

            supp = fp.get("supporting_evidence") or []
            contr = fp.get("contradicting_evidence") or []
            if not supp and row.get("Reason"):
                supp = [str(row.get("Reason"))]
            if not contr and row.get("Key_Risks"):
                contr = [str(row.get("Key_Risks"))]

            cap_tier_val = str(fp.get("cap_tier") or row.get("Cap_Tier") or "UNVERIFIED")
            cap_ver_raw = row.get("Cap_Verified")
            cap_verified = bool(cap_ver_raw) if pd.notna(cap_ver_raw) else bool(fp.get("cap_verified", cap_tier_val in ("LARGE", "MID", "SMALL", "MICRO")))
            prov_tier = str(row.get("Provenance_Tier") or ("R0_FILING" if "CONFIRMED" in str(row.get("Verification") or "").upper() else "R2_CHANNEL_LEAD"))
            materiality = str(row.get("Materiality") or "LOW")
            is_proc_raw = row.get("Procedural_Notice")
            is_proc = bool(is_proc_raw) if pd.notna(is_proc_raw) else False
            research_stage = str(row.get("Research_Stage") or ("PROCEDURAL_FILING" if is_proc else ("EARLY_DISCOVERY" if "EARLY" in ibi_cls.upper() else ("DEVELOPING_ACCUMULATION" if "ABSORPTION" in ibi_cls.upper() else ("LATE_MOMENTUM" if "LATE" in ibi_cls.upper() or "FADING" in ibi_cls.upper() else ("DISTRIBUTION_CHURN" if "DISTRIB" in ibi_cls.upper() else ("CONFIRMED_MOMENTUM" if "CONFIRMED" in ibi_cls.upper() else "CATALYST_EMERGING")))))))
            exec_stance = str(row.get("Execution_Stance") or dec)
            claim_sum = str(row.get("Claim_Summary") or _clean_cell(row.get("Catalyst_Description") or row.get("Catalyst"), 160))
            sector_val = str(fp.get("sector_name") or "UNMAPPED / NSE CASH")
            indices_list = list(fp.get("index_memberships") or idx_memberships_cfg.get(sym) or [])
            pv_hyp = str(fp.get("price_volume_hypothesis") or "")

            records.append({
                "rank": int(row.get("Rank")) if pd.notna(row.get("Rank")) else len(records) + 1,
                "sym": sym,
                "cap": cap_tier_val,
                "cap_verified": cap_verified,
                "sector": sector_val,
                "indices": ", ".join(indices_list) if indices_list else "None mapped",
                "prov": prov_tier,
                "mat": materiality,
                "is_proc": is_proc,
                "stage": research_stage,
                "exec_stance": exec_stance,
                "pv_hyp": pv_hyp,
                "claim": _clean_cell(claim_sum, 160),
                "ret1": ret1,
                "ret1_s": _fmt_pct(ret1) if ret1 is not None else "N/A",
                "ret5_s": _fmt_pct(ret5) if ret5 is not None else "N/A",
                "vol": vol_r,
                "vol_s": f"{vol_r:.2f}x" if vol_r is not None else "N/A",
                "deliv": deliv_p,
                "deliv_s": f"{deliv_p:.1f}%" if deliv_p is not None else "N/A",
                "rs_n_s": f"{rs_n:+.2f} pp" if rs_n is not None else "N/A",
                "rs_s_s": f"{rs_s:+.2f} pp" if rs_s is not None else "N/A",
                "af": af_code,
                "af_desc": af_desc,
                "ibi_cls": ibi_cls,
                "dec": dec,
                "entry": f"₹{entry:,.2f}" if entry else "N/A",
                "max_entry": f"₹{max_entry:,.2f}" if max_entry else "N/A",
                "sl": f"₹{sl:,.2f}" if sl else "N/A",
                "tgt": f"₹{tgt:,.2f}" if tgt else "N/A",
                "rr": f"{rr:.2f}R" if rr else "N/A",
                "catalyst": _clean_cell(row.get("Catalyst_Description") or row.get("Catalyst"), 160),
                "cat_type": str(row.get("Catalyst") or ""),
                "src_type": str(row.get("Source_Type") or ""),
                "verif": str(row.get("Verification") or ""),
                "reaction": str(row.get("Reaction status") or ""),
                "btime": str(row.get("Broadcast_Time") or fp.get("first_news_date") or ""),
                "sig_dates": (
                    f"1st Vol: {fp.get('first_volume_signal_date') or 'N/A'} | "
                    f"1st Deliv: {fp.get('first_delivery_signal_date') or 'N/A'} | "
                    f"Earliest: {fp.get('earliest_signal_date') or 'N/A'} "
                    f"({fp.get('sessions_observed') or 0} sess)"
                ),
                "tve_trends": tve_trends,
                "dma": dma_str,
                "cpr": cpr_str,
                "zones": tve_zones,
                "liq": tve_liq,
                "tve_qty": tve_qty,
                "support": "; ".join([_clean_cell(x, 110) for x in supp[:3]]) or _clean_cell(row.get("Reason"), 140),
                "contra": "; ".join([_clean_cell(x, 110) for x in contr[:3]]) or "No structural contradiction flagged",
                "inval": _clean_cell(fp.get("invalidation_condition") or "Review stop-loss & regime gate", 120),
                "next_chk": _clean_cell(_what_to_see_next(af_desc, fp, row.to_dict()), 130),
                "src_url": _safe_url(row.get("Source_URL")),
                "gochart": gocharting_url(sym),
                "screener": screener_url(sym),
                "nse": nse_quote_url(sym),
            })

    # Include top unusual footprints not already in decisions_df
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
        tve_fp = tve_by_sym.get(sym)
        af_desc = _map_af_label(getattr(tve_fp, "tve_classification", "") if tve_fp else "", cls_u)
        af_code = "DIST" if "DIST" in af_desc.upper() else (af_desc.split()[0].upper() if af_desc else "E")
        ret1 = _safe_float(fp.get("ret_1d_pct"))
        ret5 = _safe_float(fp.get("ret_5d_pct"))
        rs_n = _safe_float(fp.get("rs_nifty_5d"))
        rs_s = _safe_float(fp.get("rs_sector_5d"))
        fp_sector = str(fp.get("sector_name") or "UNMAPPED / NSE CASH")
        fp_indices = list(fp.get("index_memberships") or idx_memberships_cfg.get(sym) or [])
        fp_stage = (
            "DISTRIBUTION_CHURN"
            if "DISTRIB" in cls_u
            else (
                "EARLY_DISCOVERY"
                if "EARLY" in cls_u
                else (
                    "DEVELOPING_ACCUMULATION"
                    if "ABSORPTION" in cls_u
                    else (
                        "LATE_MOMENTUM"
                        if ("LATE" in cls_u or "FADING" in cls_u)
                        else ("CONFIRMED_MOMENTUM" if "CONFIRMED" in cls_u else "CATALYST_EMERGING")
                    )
                )
            )
        )
        records.append({
            "rank": len(records) + 1,
            "sym": sym,
            "cap": str(fp.get("cap_tier") or "UNVERIFIED"),
            "cap_verified": bool(fp.get("cap_verified", fp.get("cap_tier") in ("LARGE", "MID", "SMALL", "MICRO"))),
            "sector": fp_sector,
            "indices": ", ".join(fp_indices) if fp_indices else "None mapped",
            "prov": "R3_FOOTPRINT_ONLY",
            "mat": "MEDIUM" if vol_r >= 2.0 else "LOW",
            "is_proc": False,
            "stage": fp_stage,
            "exec_stance": "DO_NOT_CHASE" if "DISTRIB" in cls_u else "INVESTIGATE_EARLY",
            "pv_hyp": str(fp.get("price_volume_hypothesis") or ""),
            "claim": "[R3_FOOTPRINT_ONLY] Participation footprint observed without text claim",
            "ret1": ret1,
            "ret1_s": _fmt_pct(ret1) if ret1 is not None else "N/A",
            "ret5_s": _fmt_pct(ret5) if ret5 is not None else "N/A",
            "vol": vol_r,
            "vol_s": f"{vol_r:.2f}x",
            "deliv": deliv_p,
            "deliv_s": f"{deliv_p:.1f}%" if deliv_p is not None else "N/A",
            "rs_n_s": f"{rs_n:+.2f} pp" if rs_n is not None else "N/A",
            "rs_s_s": f"{rs_s:+.2f} pp" if rs_s is not None else "N/A",
            "af": af_code,
            "af_desc": af_desc,
            "ibi_cls": str(fp.get("classification") or "WATCH"),
            "dec": "AVOID" if "DISTRIB" in cls_u else "WATCH",
            "entry": "N/A",
            "max_entry": "N/A",
            "sl": "N/A",
            "tgt": "N/A",
            "rr": "N/A",
            "catalyst": "Volume/Delivery footprint without confirmed news filing yet",
            "cat_type": "Participation Detector",
            "src_type": "NSE Bhavcopy / OHLCV",
            "verif": "UNVERIFIED (FOOTPRINT ONLY)",
            "reaction": str(fp.get("absorption_hypothesis") or "INVESTIGATE"),
            "btime": str(fp.get("latest_date") or trade_date),
            "sig_dates": (
                f"1st Vol: {fp.get('first_volume_signal_date') or 'N/A'} | "
                f"1st Deliv: {fp.get('first_delivery_signal_date') or 'N/A'} | "
                f"Earliest: {fp.get('earliest_signal_date') or 'N/A'}"
            ),
            "tve_trends": "Run full scan / Quick Research Card for 1Y M/W/D trend",
            "dma": f"200D dist: {_fmt_pct(fp.get('dist_200dma_pct'))}",
            "cpr": "Inspect GoCharting Floor Pivots",
            "zones": f"20D Supp: {fp.get('support_20d') or 'N/A'} | 20D Res: {fp.get('resistance_20d') or 'N/A'}",
            "liq": f"1D Turn ₹{(_safe_float(fp.get('turnover_1d_cr'), 0.0) or 0.0):.1f} Cr | 20D Avg ₹{(_safe_float(fp.get('avg_turnover_20d_cr'), 0.0) or 0.0):.1f} Cr",
            "tve_qty": "Pending Setup",
            "support": "; ".join([_clean_cell(x, 110) for x in (fp.get("supporting_evidence") or [])[:3]]) or "Elevated participation",
            "contra": "; ".join([_clean_cell(x, 110) for x in (fp.get("contradicting_evidence") or [])[:3]]) or "No catalyst filing yet",
            "inval": _clean_cell(fp.get("invalidation_condition") or "Loss of 20D support / follow-through failure", 120),
            "next_chk": "Check NSE corporate filings & next-session delivery/VWAP follow-through",
            "src_url": "",
            "gochart": gocharting_url(sym),
            "screener": screener_url(sym),
            "nse": nse_quote_url(sym),
        })

    # Top 5 Stage-Bucketed Spotlight (NO backfilling of empty buckets with late movers or procedural notices)
    spotlight_slots = [
        ("EARLY_DISCOVERY", "Slot 1 · Early Accumulation"),
        ("DEVELOPING_ACCUMULATION", "Slot 2 · Developing Absorption"),
        ("CATALYST_EMERGING", "Slot 3 · Catalyst Emerging"),
        ("CONFIRMED_MOMENTUM", "Slot 4 · Confirmed Momentum"),
        ("EXECUTION_READY", "Slot 5 · Top Eligible / High-Conviction"),
    ]
    used_spot_syms: set[str] = set()
    spotlight_entries: List[tuple[str, str, Optional[Dict[str, Any]]]] = []
    for slot_key, slot_title in spotlight_slots:
        pick: Optional[Dict[str, Any]] = None
        if slot_key == "EXECUTION_READY":
            elig = [
                r for r in records
                if r["sym"] not in used_spot_syms
                and r["dec"] != "AVOID"
                and not r["is_proc"]
                and r["stage"] not in ("LATE_MOMENTUM", "DISTRIBUTION_CHURN", "PROCEDURAL_FILING")
            ]
            buy_first = [r for r in elig if r["dec"] in ("BUY", "ELIGIBLE")]
            pick = (buy_first[0] if buy_first else (elig[0] if elig else None))
        else:
            matches = [
                r for r in records
                if r["sym"] not in used_spot_syms
                and r["dec"] != "AVOID"
                and not r["is_proc"]
                and r["stage"] == slot_key
            ]
            pick = matches[0] if matches else None
        if pick is not None:
            used_spot_syms.add(pick["sym"])
        spotlight_entries.append((slot_key, slot_title, pick))

    avoid_records = [r for r in records if r["dec"] == "AVOID" or r["af"] == "DIST"][:8]

    # Benchmarks HTML
    benchmarks = macro.get("benchmarks") or []
    bench_html_rows = ""
    for b in benchmarks:
        c1 = _safe_float(b.get("change_1d_pct"))
        c5 = _safe_float(b.get("ret_5d_pct"))
        c10 = _safe_float(b.get("ret_10d_pct"))
        bench_html_rows += (
            f"<tr><td><b>{_esc(b.get('name'))}</b></td>"
            f"<td>{_esc(_fmt_num(b.get('close')))}</td>"
            f'<td class="{"pos" if (c1 or 0) >= 0 else "neg"}">{_esc(_fmt_pct(c1) if c1 is not None else "N/A")}</td>'
            f'<td class="{"pos" if (c5 or 0) >= 0 else "neg"}">{_esc(_fmt_pct(c5) if c5 is not None else "N/A")}</td>'
            f'<td class="{"pos" if (c10 or 0) >= 0 else "neg"}">{_esc(_fmt_pct(c10) if c10 is not None else "N/A")}</td></tr>'
        )

    # Sector Heatmap Tiles
    sectors = macro.get("sector_performance") or []
    sec_tiles_html = ""
    for s in sectors:
        c1 = _safe_float(s.get("change_1d_pct"))
        c5 = _safe_float(s.get("ret_5d_pct"))
        cls = _sector_heat_class(c1)
        sec_tiles_html += (
            f'<div class="sec-tile {cls}">'
            f'<div class="sec-name">{_esc(str(s.get("name", "")).replace("NIFTY ", ""))}</div>'
            f'<div class="sec-1d">1D {_esc(_fmt_pct(c1) if c1 is not None else "N/A")}</div>'
            f'<div class="sec-5d">5D {_esc(_fmt_pct(c5) if c5 is not None else "N/A")}</div>'
            f"</div>"
        )
    if not sec_tiles_html:
        sec_tiles_html = '<div class="muted" style="font-size:12px;">Sector index series unavailable.</div>'

    # Reconciled Bulk & Block Deals
    deals_rows: List[List[str]] = []
    for dl in (flows.get("deal_analysis") or [])[:25]:
        deals_rows.append([
            str(dl.get("symbol") or "").upper(),
            f"{dl.get('deal_type') or 'DEAL'} · {dl.get('client_name') or 'Unknown'}",
            str(dl.get("classification") or "UNRECONCILED"),
            f"{dl.get('disclosed_activity') or ''} — {dl.get('interpretation') or ''}",
            _safe_url(dl.get("source_url")),
            gocharting_url(str(dl.get("symbol") or "")),
        ])

    # Global Event Intelligence & Economic Transmission Cases
    gi = flows.get("global_intelligence") or {}
    gi_cases = list(gi.get("discovery_cases") or [])
    gi_radar = list(gi.get("radar_alerts") or [])
    gi_cases_rows_html = ""
    for c in gi_cases[:15]:
        w1 = ", ".join(x.get("symbol", "") for x in (c.get("first_order_winners") or [])[:5]) or "None"
        w2 = ", ".join(x.get("symbol", "") for x in (c.get("second_order_winners") or [])[:5]) or "None"
        neg = ", ".join(x.get("symbol", "") for x in (c.get("negative_exposures") or [])[:5]) or "None"
        supp_txt = "; ".join(str(s) for s in (c.get("supporting_evidence") or [])[:2])
        gi_cases_rows_html += (
            f"<tr>"
            f"<td><b>{_esc(c.get('case_id'))}</b><div class=\"muted\" style=\"font-size:10.5px;\">{_esc(c.get('data_as_of'))}</div></td>"
            f"<td><b>{_esc(_clean_cell(c.get('title'), 95))}</b><div class=\"muted\" style=\"font-size:10.5px;\">{_esc(supp_txt[:140])}</div></td>"
            f"<td><span class=\"pill p-b\">{_esc(c.get('outcome_label'))}</span></td>"
            f"<td><span class=\"pos\">1st+</span> {_esc(w1)}<br/><span class=\"neu\">2nd+</span> {_esc(w2)}</td>"
            f"<td class=\"neg\">{_esc(neg)}</td>"
            f"</tr>"
        )
    gi_radar_badges = " ".join(
        f'<span class="pill p-a">{_esc(r.get("theme"))} ({_esc(r.get("event_count"))})</span>'
        for r in gi_radar[:6]
    )

    # Top 5 Stage-Bucketed Spotlight Cards HTML (explicit empty slots instead of backfilling late movers)
    top5_cards_html = ""
    for idx, (slot_key, slot_title, r) in enumerate(spotlight_entries, 1):
        if r is None:
            top5_cards_html += f"""
            <div class="pcard" style="border-top-color:#94a3b8;background:#f8fafc;cursor:default;">
              <div class="pcard-top">
                <span style="font-size:11px;font-weight:700;color:#475569;">{_esc(slot_title)}</span>
                <span class="pill p-gy">EMPTY SLOT</span>
              </div>
              <div class="muted" style="font-size:11.5px;margin-top:6px;">No qualifying non-late candidate in <b>{_esc(slot_key)}</b> today. Slot preserved unfilled (no backfilling).</div>
            </div>
            """
            continue
        dec_cls = "p-g" if r["dec"] in ("BUY", "ELIGIBLE") else ("p-b" if r["dec"] == "WATCH" else ("p-r" if r["dec"] == "AVOID" else "p-a"))
        ver_tag = "verified" if r["cap_verified"] else "unverified"
        top5_cards_html += f"""
        <div class="pcard" onclick="focusStock('{_esc(r['sym'])}')">
          <div style="font-size:10.5px;font-weight:700;color:#1e40af;">{_esc(slot_title)} · <span class="pill p-gy">{_esc(r['prov'])}</span></div>
          <div class="pcard-top">
            <div>
              <span class="psym">{_esc(r['sym'])}</span>
              <span class="pcap">{_esc(r['cap'])} ({_esc(ver_tag)})</span>
            </div>
            <span class="pill {dec_cls}">{_esc(r['dec'])}</span>
          </div>
          <div class="pmetrics">
            <span>1D: <b class="{"pos" if (r['ret1'] or 0) >= 0 else "neg"}">{_esc(r['ret1_s'])}</b></span>
            <span>Vol: <b>{_esc(r['vol_s'])}</b></span>
            <span>Deliv: <b>{_esc(r['deliv_s'])}</b></span>
          </div>
          <div class="pnote"><b class="pos">Support:</b> {_esc(_clean_cell(r['support'], 75))}</div>
          <div class="pnote"><b class="neg">Counter:</b> {_esc(_clean_cell(r['contra'], 75))}</div>
          <div class="pnote"><b>Next:</b> {_esc(_clean_cell(r['next_chk'], 70))}</div>
          <div class="pnote"><b>Invalidation:</b> {_esc(_clean_cell(r['inval'], 65))}</div>
          <div class="plinks" onclick="event.stopPropagation();">
            <a href="{_esc(r['gochart'])}" target="_blank" rel="noopener">GoChart</a>
            <a href="{_esc(r['screener'])}" target="_blank" rel="noopener">Screener</a>
            <a href="{_esc(r['nse'])}" target="_blank" rel="noopener">NSE</a>
          </div>
        </div>
        """

    avoid_items_html = ""
    for r in avoid_records[:6]:
        avoid_items_html += (
            f'<div class="avoid-row" onclick="focusStock(\'{_esc(r["sym"])}\')">'
            f'<b>{_esc(r["sym"])}</b> <span class="pill p-r">{_esc(r["dec"])}</span> '
            f'<span class="muted">{_esc(_clean_cell(r["contra"], 90))}</span>'
            f"</div>"
        )
    if not avoid_items_html:
        avoid_items_html = '<div class="muted" style="font-size:12px;">No AVOID / Distribution warnings triggered in current snapshot.</div>'

    max_risk_inr = capital_inr * (risk_pct / 100.0)
    session_focus = get_current_session_window_guidance()
    regime_pill_cls = "p-g" if "RISK-ON" in regime_label.upper() else ("p-r" if "RISK-OFF" in regime_label.upper() or "SHOCK" in regime_label.upper() else "p-a")

    fii_dii_bars = _build_fii_dii_svg(fii_net, dii_net, comb_net)
    deriv_bars = _build_deriv_svg(deriv)

    ledger_json = _json_for_script(records)
    s1_high_json = _json_for_script(s1_high_rows)
    s1_churn_json = _json_for_script(s1_churn_rows)
    deals_json = _json_for_script(deals_rows)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Common Sense IBI — Intelligence Briefing ({_esc(trade_date)})</title>
<style>
:root{{--bg:#f8fafc;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--accent:#2563eb;--pos:#059669;--neg:#dc2626;--warn:#d97706;}}
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;background:var(--bg);color:var(--ink);font-size:13px;line-height:1.45;}}
a{{color:var(--accent);text-decoration:none;}}a:hover{{text-decoration:underline;}}
.ribbon{{background:linear-gradient(135deg,#0f172a 0%,#1e293b 100%);color:#f8fafc;padding:14px 20px;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:12px;border-bottom:3px solid #2563eb;}}
.ribbon h1{{font-size:17px;font-weight:700;letter-spacing:-.2px;}}
.ribbon-sub{{font-size:11.5px;color:#cbd5e1;margin-top:3px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;}}
.rbadge{{background:#334155;color:#f1f5f9;padding:2px 8px;border-radius:999px;font-size:11px;font-weight:600;}}
.ribbon-right{{text-align:right;font-size:11.5px;color:#cbd5e1;display:flex;flex-direction:column;align-items:flex-end;gap:4px;}}
.btn-mini{{background:#1e40af;color:#fff;border:1px solid #3b82f6;border-radius:6px;padding:3px 9px;font-size:11px;cursor:pointer;font-weight:600;}}
.btn-mini:hover{{background:#1d4ed8;}}
.wrap{{max-width:1440px;margin:0 auto;padding:14px 16px 32px;display:flex;flex-direction:column;gap:14px;}}
.kgrid{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;}}
@media(max-width:980px){{.kgrid{{grid-template-columns:repeat(2,minmax(0,1fr));}}}}
@media(max-width:560px){{.kgrid{{grid-template-columns:1fr;}}}}
.kcard{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;box-shadow:0 1px 2px rgba(15,23,42,.04);}}
.klbl{{font-size:11px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted);font-weight:700;margin-bottom:4px;}}
.kval{{font-size:18px;font-weight:800;color:var(--ink);margin-bottom:4px;display:flex;align-items:center;gap:8px;flex-wrap:wrap;}}
.ksub{{font-size:11.5px;color:var(--muted);}}
.g2{{display:grid;grid-template-columns:1.05fr 1fr;gap:14px;}}
@media(max-width:1024px){{.g2{{grid-template-columns:1fr;}}}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;box-shadow:0 1px 2px rgba(15,23,42,.04);}}
.ctitle{{font-size:14px;font-weight:700;color:var(--ink);margin-bottom:10px;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;}}
.csub{{font-size:11.5px;color:var(--muted);font-weight:500;}}
.bar-list{{display:flex;flex-direction:column;gap:7px;margin-bottom:10px;}}
.bar-row{{display:grid;grid-template-columns:108px 1fr 112px;gap:8px;align-items:center;font-size:12px;}}
.bar-lbl{{font-weight:600;color:#334155;}}
.bar-track{{background:#e2e8f0;height:9px;border-radius:999px;overflow:hidden;}}
.bar-track.thin{{height:6px;}}
.bar-fill{{height:100%;border-radius:999px;}}
.bar-val{{text-align:right;font-weight:700;font-variant-numeric:tabular-nums;}}
.oi-wrap{{display:flex;flex-direction:column;gap:7px;margin-top:8px;}}
.oi-row{{display:grid;grid-template-columns:82px 1fr;gap:8px;align-items:center;padding:5px 8px;background:#f8fafc;border:1px solid #eef2f7;border-radius:7px;}}
.oi-part{{font-weight:700;font-size:12px;color:#1e293b;}}
.oi-bars{{display:flex;flex-direction:column;gap:4px;}}
.oi-line{{display:grid;grid-template-columns:46px 1fr 76px;gap:6px;align-items:center;font-size:11px;}}
.oi-tag{{color:var(--muted);font-weight:600;}}
.oi-num{{text-align:right;font-weight:700;font-variant-numeric:tabular-nums;}}
.note-box{{margin-top:10px;padding:8px 10px;background:#f8fafc;border-left:3px solid #94a3b8;border-radius:6px;font-size:11.5px;color:#334155;}}
.sec-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(122px,1fr));gap:8px;margin-bottom:10px;}}
.sec-tile{{border-radius:8px;padding:7px 9px;border:1px solid var(--line);}}
.sec-bull2{{background:#ecfdf5;border-color:#a7f3d0;color:#065f46;}}
.sec-bull1{{background:#f0fdf4;border-color:#bbf7d0;color:#166534;}}
.sec-flat{{background:#f8fafc;border-color:#e2e8f0;color:#334155;}}
.sec-bear1{{background:#fff7ed;border-color:#fed7aa;color:#9a3412;}}
.sec-bear2{{background:#fef2f2;border-color:#fecaca;color:#991b1b;}}
.sec-name{{font-weight:700;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.sec-1d{{font-size:12.5px;font-weight:800;margin-top:2px;}}
.sec-5d{{font-size:10.5px;opacity:.85;}}
.p5grid{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;}}
@media(max-width:1180px){{.p5grid{{grid-template-columns:repeat(3,minmax(0,1fr));}}}}
@media(max-width:720px){{.p5grid{{grid-template-columns:1fr;}}}}
.pcard{{border:1px solid var(--line);border-top:3px solid #2563eb;border-radius:9px;padding:10px 11px;background:#fff;cursor:pointer;transition:transform .12s,box-shadow .12s;display:flex;flex-direction:column;gap:5px;}}
.pcard:hover{{transform:translateY(-2px);box-shadow:0 6px 16px rgba(15,23,42,.08);}}
.pcard-top{{display:flex;justify-content:space-between;align-items:flex-start;gap:6px;}}
.rank-dot{{font-size:11px;font-weight:800;color:#2563eb;margin-right:3px;}}
.psym{{font-size:14px;font-weight:800;color:var(--ink);}}
.pcap{{font-size:10px;color:var(--muted);font-weight:700;margin-left:4px;}}
.pmetrics{{display:flex;flex-wrap:wrap;gap:8px;font-size:11.5px;color:#334155;}}
.pplan{{font-size:11px;color:#1e293b;background:#f8fafc;padding:4px 6px;border-radius:5px;}}
.pnote{{font-size:11px;color:var(--muted);}}
.plinks{{display:flex;gap:8px;font-size:11px;font-weight:600;margin-top:auto;padding-top:2px;}}
.strip2{{display:grid;grid-template-columns:1.2fr 1fr;gap:12px;margin-top:12px;}}
@media(max-width:860px){{.strip2{{grid-template-columns:1fr;}}}}
.avoid-row{{padding:5px 7px;border-radius:6px;background:#fef2f2;border:1px solid #fecaca;margin-bottom:5px;font-size:11.5px;cursor:pointer;}}
.tve-box{{padding:10px 12px;border-radius:8px;background:#eff6ff;border:1px solid #bfdbfe;font-size:12px;}}
.pill{{display:inline-block;padding:2px 7px;border-radius:999px;font-size:10.5px;font-weight:700;white-space:nowrap;}}
.p-g{{background:#dcfce7;color:#166534;}}
.p-b{{background:#dbeafe;color:#1e40af;}}
.p-a{{background:#fef3c7;color:#92400e;}}
.p-r{{background:#fee2e2;color:#991b1b;}}
.p-gy{{background:#e2e8f0;color:#334155;}}
.toolbar{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:10px;}}
.chips{{display:flex;flex-wrap:wrap;gap:5px;}}
.chip{{border:1px solid #cbd5e1;background:#f8fafc;color:#334155;padding:4px 9px;border-radius:999px;font-size:11.5px;font-weight:600;cursor:pointer;}}
.chip.on{{background:#0f172a;color:#fff;border-color:#0f172a;}}
.srch-wrap{{display:flex;align-items:center;gap:8px;}}
#srch{{border:1px solid #cbd5e1;border-radius:7px;padding:5px 10px;font-size:12px;min-width:210px;}}
.tscroll{{overflow-x:auto;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{background:#f1f5f9;color:#334155;font-weight:700;text-align:left;padding:7px 8px;border-bottom:2px solid #cbd5e1;white-space:nowrap;font-size:11px;text-transform:uppercase;letter-spacing:.3px;}}
td{{padding:7px 8px;border-bottom:1px solid #eef2f7;vertical-align:top;}}
tr.mRow:hover{{background:#f8fafc;}}
tr.hi-row{{background:#eff6ff !important;}}
.pos{{color:var(--pos);font-weight:700;}}
.neg{{color:var(--neg);font-weight:700;}}
.neu{{color:#475569;}}
.muted{{color:var(--muted);}}
.expBtn{{border:1px solid #cbd5e1;background:#fff;border-radius:5px;width:24px;height:24px;font-weight:800;cursor:pointer;color:#0f172a;}}
.hid{{display:none;}}
.dgrid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding:10px;background:#f8fafc;border-radius:8px;border:1px solid #e2e8f0;}}
@media(max-width:860px){{.dgrid{{grid-template-columns:1fr;}}}}
.dbox{{background:#fff;border:1px solid #e2e8f0;border-radius:7px;padding:9px 11px;font-size:11.5px;}}
.dbox h4{{font-size:11px;text-transform:uppercase;letter-spacing:.4px;color:#1e293b;margin-bottom:5px;border-bottom:1px solid #f1f5f9;padding-bottom:3px;}}
.slinks{{font-size:10.5px;margin-top:2px;display:flex;gap:6px;flex-wrap:wrap;}}
details.card{{padding:10px 14px;}}
details summary{{cursor:pointer;font-weight:700;font-size:13.5px;color:#0f172a;list-style:none;display:flex;justify-content:space-between;align-items:center;}}
details summary::-webkit-details-marker{{display:none;}}
details[open] summary{{margin-bottom:10px;padding-bottom:6px;border-bottom:1px solid var(--line);}}
.disc{{background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:12px 14px;font-size:11.5px;color:#78350f;}}
</style>
</head>
<body>
<header class="ribbon">
  <div>
    <h1>Prudhvi Reddy — Common Sense IBI Intelligence Briefing</h1>
    <div class="ribbon-sub">
      <span class="rbadge">Data As Of: {_esc(trade_date)}</span>
      <span class="rbadge" style="background:{'#991b1b' if is_market_closed else '#1e40af'};">Session State: {_esc(session_state)}{' (MARKET CLOSED / CACHED)' if is_market_closed else ''}</span>
      <span class="rbadge">Regime Gate: {_esc(gate_status)}</span>
      <span class="rbadge">Delivery Lag: {_esc(deliv_lag_txt)}</span>
      <span class="rbadge">Coverage: {_esc(cov_scanned)} / {_esc(cov_targeted)} ({_esc(cov_excl)} excl)</span>
    </div>
  </div>
  <div class="ribbon-right">
    <div>Generated: <b>{_esc(report_ts or 'Latest')}</b></div>
    <div>Open-World Intake + Market Reality Validation · Cap Priority: LARGE &gt; MID &gt; SMALL &gt; MICRO</div>
    <button id="szBtn" class="btn-mini" type="button">Check HTML Size</button>
  </div>
</header>

<main class="wrap">
  <!-- KPI Strip -->
  <section class="kgrid">
    <div class="kcard">
      <div class="klbl">1. Market Regime &amp; Volatility</div>
      <div class="kval">{_esc(regime_label)} <span class="pill {regime_pill_cls}">{_esc(gate_status)}</span></div>
      <div class="ksub">India VIX: <b>{_esc(vix)}</b> · Nifty vs 200 DMA: <b>{_esc(_fmt_pct(nifty_200) if nifty_200 is not None else 'N/A')}</b> · Sectors: <b>{_esc(sec_adv)}A / {_esc(sec_dec)}D</b></div>
    </div>
    <div class="kcard">
      <div class="klbl">2. FII / DII Cash Flows</div>
      <div class="kval">{_esc(_fmt_cr(comb_net, True))} <span class="pill p-gy">{_esc(cash_status)}</span></div>
      <div class="ksub">Date: <b>{_esc(cash_date)}</b> · FII: <b>{_esc(_fmt_cr(fii_net, True))}</b> · DII: <b>{_esc(_fmt_cr(dii_net, True))}</b></div>
    </div>
    <div class="kcard">
      <div class="klbl">3. FII Derivatives OI</div>
      <div class="kval">Idx {_esc(_fmt_int_signed(fii_idx_net))} | Stk {_esc(_fmt_int_signed(fii_stk_net))}</div>
      <div class="ksub">Source: NSE Clearing participant OI · Compare index hedging vs single-stock exposure carefully</div>
    </div>
    <div class="kcard">
      <div class="klbl">4. Decision Queue &amp; S1 Footprints</div>
      <div class="kval">{len(records)} Stocks <span class="pill p-b">{watch_cnt} WATCH · {wait_cnt} WAIT · {avoid_cnt} AVOID</span></div>
      <div class="ksub">BUY/Eligible: <b>{buy_cnt}</b> · S1 Unusual Delivery: <b>{len(s1_high_rows)}</b> · Intraday Churn (&lt;25%): <b>{len(s1_churn_rows)}</b></div>
    </div>
  </section>

  <!-- Step 1 & 2 Visual Row -->
  <section class="g2">
    <div class="card">
      <div class="ctitle">
        <span>Step 1 — Institutional Cash &amp; Participant Derivatives OI</span>
        <span class="csub">{_esc(cash_date)} · {_esc(cash_status)}</span>
      </div>
      {fii_dii_bars}
      <div style="font-size:12px;font-weight:700;color:#334155;margin:8px 0 4px;">NSE Participant Futures Net OI (Contracts)</div>
      {deriv_bars}
      <div class="note-box"><b>Posture Note:</b> {_esc(posture_summary or 'Participant positioning indicates exposure mix only — not direct proof of directional intent.')}</div>
    </div>

    <div class="card">
      <div class="ctitle">
        <span>Step 2 — Sector Heatmap &amp; Benchmark Indices</span>
        <span class="csub">1D / 5D Sector Transmission</span>
      </div>
      <div class="sec-grid">{sec_tiles_html}</div>
      <div class="tscroll">
        <table>
          <thead><tr><th>Benchmark</th><th>Close</th><th>1D %</th><th>5D %</th><th>10D %</th></tr></thead>
          <tbody>{bench_html_rows or '<tr><td colspan="5" class="muted">Benchmarks unavailable</td></tr>'}</tbody>
        </table>
      </div>
    </div>
  </section>

  <!-- Step 3: Top 5 Spotlight + Avoid / TVE Sizing -->
  <section class="card">
    <div class="ctitle">
      <span>Step 3 — Top 5 Priority Spotlight &amp; Next-Session Desk</span>
      <span class="csub">Click any card to focus &amp; expand its investigation in the Master Ledger below</span>
    </div>
    <div class="p5grid">{top5_cards_html}</div>

    <div class="strip2">
      <div>
        <div style="font-size:12px;font-weight:700;margin-bottom:6px;color:#991b1b;">Distribution / AVOID Watch ({len(avoid_records)} flagged)</div>
        {avoid_items_html}
      </div>
      <div class="tve-box">
        <div style="font-weight:700;color:#1e40af;margin-bottom:4px;">TVE Position Sizing &amp; Session Guidance (Additive)</div>
        <div><b>Formula:</b> <code>Qty = floor(Max Risk ₹ / (Entry − Stop Loss))</code></div>
        <div style="margin-top:3px;"><b>Default Plan:</b> Capital ₹{capital_inr:,.0f} · Risk {risk_pct:.1f}% = <b>₹{max_risk_inr:,.0f}</b> max risk/trade (excludes STT, brokerage &amp; overnight gap slippage).</div>
        <div style="margin-top:4px;"><b>Current Window:</b> {_esc(session_focus)}</div>
      </div>
    </div>
  </section>

  <!-- Step 4 & 5: Unified Master Stock Ledger -->
  <section class="card" id="ledgerCard">
    <div class="ctitle">
      <span>Step 4 &amp; 5 — Unified Master Stock Ledger ({len(records)} Evaluated Stocks)</span>
      <span class="csub" id="rcnt">Showing {len(records)} of {len(records)} symbols</span>
    </div>
    <div class="toolbar">
      <div class="chips">
        <button type="button" class="chip on" data-f="ALL">ALL ({len(records)})</button>
        <button type="button" class="chip" data-f="WATCH">WATCH</button>
        <button type="button" class="chip" data-f="WAIT">WAIT</button>
        <button type="button" class="chip" data-f="AVOID">AVOID</button>
        <button type="button" class="chip" data-f="A">A · Early Accum</button>
        <button type="button" class="chip" data-f="B">B · Momentum</button>
        <button type="button" class="chip" data-f="C">C · Value/Absorb</button>
        <button type="button" class="chip" data-f="D">D · Pre-Cat/Break</button>
        <button type="button" class="chip" data-f="DIST">DIST Warning</button>
        <button type="button" class="chip" data-f="HDEL">Deliv ≥ 50%</button>
      </div>
      <div class="srch-wrap">
        <input id="srch" type="search" placeholder="Search stock, sector, or catalyst..."/>
      </div>
    </div>
    <div class="tscroll">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Stock &amp; Charts</th>
            <th>Cap</th>
            <th>1D / 5D</th>
            <th>Vol 20D</th>
            <th>Deliv %</th>
            <th>RS 5D (N / Sec)</th>
            <th>TVE / IBI</th>
            <th>Decision</th>
            <th>Entry / SL / Target</th>
            <th></th>
          </tr>
        </thead>
        <tbody id="mtb"></tbody>
      </table>
    </div>
  </section>

  <!-- Step 6: Collapsible Appendices -->
  <details class="card" open>
    <summary><span>Appendix A — NSE S1 High-Delivery Unusual Volume Leaders ({len(s1_high_rows)})</span><span class="csub">{_esc(s1_status or 'Official NSE sec_bhavdata_full')}</span></summary>
    <div class="tscroll">
      <table>
        <thead><tr><th>Symbol &amp; Links</th><th>1D %</th><th>Turnover</th><th>Deliv %</th><th>RVOL 20D</th><th>Deliv Ratio</th><th>Action</th></tr></thead>
        <tbody id="s1tb"></tbody>
      </table>
    </div>
  </details>

  <details class="card">
    <summary><span>Appendix B — Low-Delivery / Intraday Churn Watch (&lt;25% Delivery · {len(s1_churn_rows)})</span><span class="csub">High volume with weak delivery requires strict verification</span></summary>
    <div class="tscroll">
      <table>
        <thead><tr><th>Symbol &amp; Links</th><th>1D %</th><th>Turnover</th><th>Deliv %</th><th>RVOL 20D</th><th>Risk Warning</th></tr></thead>
        <tbody id="chtb"></tbody>
      </table>
    </div>
  </details>

  <details class="card">
    <summary><span>Appendix C — Reconciled NSE Bulk &amp; Block Deals ({len(deals_rows)})</span><span class="csub">Counterparty &amp; matched-trade reconciliation preserved</span></summary>
    <div class="tscroll">
      <table>
        <thead><tr><th>Symbol</th><th>Deal &amp; Client</th><th>Classification</th><th>Disclosed Activity &amp; Interpretation</th></tr></thead>
        <tbody id="dltb"></tbody>
      </table>
    </div>
  </details>

  <details class="card">
    <summary><span>Appendix D — Global Event Intelligence &amp; Opportunity Discovery Cases ({len(gi_cases)})</span><span class="csub">Independent Global Events → 1st/2nd-Order &amp; Negative Exposures · Sources: {_esc(gi.get('sources_count', 0))}</span></summary>
    <div style="margin-bottom:8px;">{gi_radar_badges or '<span class="muted" style="font-size:11.5px;">No converging Global Radar alerts in current snapshot.</span>'}</div>
    <div class="tscroll">
      <table>
        <thead><tr><th>Case ID</th><th>Global Development &amp; Transmission Evidence</th><th>Research Outcome</th><th>1st &amp; 2nd Order (+)</th><th>Negative Risk (-)</th></tr></thead>
        <tbody>{gi_cases_rows_html or '<tr><td colspan="5" class="muted">No global transmission cases triggered in current snapshot.</td></tr>'}</tbody>
      </table>
    </div>
  </details>

  <section class="disc">
    <b>Methodological &amp; Risk Safeguards:</b> Common Sense Strategy separates observed S1/exchange facts, calculated indicators (50/200 DMA, RVOL, Delivery %, RS, Floor Pivots), and hypotheses. Provisional NSE FII/DII figures, unverified media catalysts, and delivery percentages do not independently prove institutional intent. Existing 50/200 DMA, gap, VWAP, and stop-loss rules remain authoritative. This report is an analytical research briefing, not automated order execution.
  </section>
</main>

<script>
const S = {ledger_json};
const S1 = {s1_high_json};
const CH = {s1_churn_json};
const DL = {deals_json};

let flt = "ALL";
let focusedSym = "";

function esc(x){{
  return String(x == null ? "" : x)
    .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")
    .replace(/"/g,"&quot;").replace(/'/g,"&#39;");
}}
function pc(s){{
  if(!s) return "neu";
  return String(s).startsWith("+") ? "pos" : (String(s).startsWith("-") ? "neg" : "neu");
}}
function decPill(d){{
  if(d==="BUY"||d==="ELIGIBLE") return "p-g";
  if(d==="WATCH") return "p-b";
  if(d==="AVOID") return "p-r";
  return "p-a";
}}
function afPill(a){{
  if(a==="A"||a==="B") return "p-g";
  if(a==="C"||a==="D") return "p-b";
  if(a==="DIST") return "p-r";
  return "p-gy";
}}

function matchesFilter(r, q){{
  if(flt==="WATCH" && r.dec!=="WATCH") return false;
  if(flt==="WAIT" && r.dec!=="WAIT") return false;
  if(flt==="AVOID" && r.dec!=="AVOID") return false;
  if(["A","B","C","D","DIST"].includes(flt) && r.af!==flt) return false;
  if(flt==="HDEL" && (r.deliv==null || r.deliv < 50)) return false;
  if(q){{
    const hay = (r.sym + " " + r.sector + " " + r.indices + " " + r.prov + " " + r.stage + " " + r.catalyst + " " + r.ibi_cls + " " + r.dec + " " + r.cap).toLowerCase();
    if(!hay.includes(q)) return false;
  }}
  return true;
}}

function render(){{
  const q = (document.getElementById("srch").value || "").trim().toLowerCase();
  const tb = document.getElementById("mtb");
  const rcnt = document.getElementById("rcnt");
  tb.innerHTML = "";
  let n = 0;
  S.forEach((r, idx) => {{
    if(!matchesFilter(r, q)) return;
    n++;
    const tr = document.createElement("tr");
    tr.className = "mRow" + (focusedSym===r.sym ? " hi-row" : "");
    tr.id = "row-" + r.sym;
    tr.innerHTML = `
      <td><b>${{esc(r.rank)}}</b></td>
      <td>
        <div><b>${{esc(r.sym)}}</b> <span class="muted" style="font-size:10.5px;">Sector: ${{esc(r.sector)}}</span></div>
        <div class="muted" style="font-size:10px;">Idx: ${{esc(r.indices)}} · <span class="pill p-gy" style="padding:0 5px;">${{esc(r.prov)}}</span></div>
        <div class="slinks">
          <a href="${{esc(r.gochart)}}" target="_blank" rel="noopener">GoChart</a>
          <a href="${{esc(r.screener)}}" target="_blank" rel="noopener">Screener</a>
          <a href="${{esc(r.nse)}}" target="_blank" rel="noopener">NSE</a>
        </div>
      </td>
      <td><span class="pill p-gy">${{esc(r.cap)}}</span><div class="muted" style="font-size:10px;">${{r.cap_verified ? "Verified" : "Unverified"}}</div></td>
      <td><div class="${{pc(r.ret1_s)}}">${{esc(r.ret1_s)}}</div><div class="muted" style="font-size:11px;">5D ${{esc(r.ret5_s)}}</div></td>
      <td><b>${{esc(r.vol_s)}}</b></td>
      <td>${{esc(r.deliv_s)}}</td>
      <td><div class="${{pc(r.rs_n_s)}}">N ${{esc(r.rs_n_s)}}</div><div class="${{pc(r.rs_s_s)}}" style="font-size:11px;">S ${{esc(r.rs_s_s)}}</div></td>
      <td><span class="pill ${{afPill(r.af)}}">${{esc(r.af)}}</span> <span style="font-size:11px;">${{esc(r.stage)}}</span></td>
      <td><span class="pill ${{decPill(r.dec)}}">${{esc(r.dec)}}</span><div class="muted" style="font-size:10px;">${{esc(r.exec_stance)}}</div></td>
      <td><div><b>${{esc(r.entry)}}</b></div><div class="muted" style="font-size:11px;">SL ${{esc(r.sl)}} · Tgt ${{esc(r.tgt)}} (${{esc(r.rr)}})</div></td>
      <td><button type="button" class="expBtn" aria-label="Expand row">${{focusedSym===r.sym ? "−" : "+"}}</button></td>
    `;
    const dr = document.createElement("tr");
    dr.className = focusedSym===r.sym ? "" : "hid";
    const srcLink = r.src_url ? `<div><a href="${{esc(r.src_url)}}" target="_blank" rel="noopener">Open Original Filing / Source ↗</a></div>` : "";
    dr.innerHTML = `<td colspan="11">
      <div class="dgrid">
        <div class="dbox">
          <h4>Provenance, Claim vs Reality &amp; Chronology</h4>
          <div><b>Provenance:</b> ${{esc(r.prov)}} · <b>Materiality:</b> ${{esc(r.mat)}} · <b>Procedural Notice?</b> ${{r.is_proc ? "Yes (Demoted)" : "No"}}</div>
          <div><b>Claim Summary:</b> ${{esc(r.claim)}}</div>
          <div><b>Source:</b> ${{esc(r.src_type)}} · <b>Verification:</b> ${{esc(r.verif)}}</div>
          <div><b>Sector / Indices / Cap:</b> ${{esc(r.sector)}} | ${{esc(r.indices)}} | ${{esc(r.cap)}} (${{r.cap_verified ? "Verified" : "Unverified"}})</div>
          <div class="muted" style="margin-top:4px;">${{esc(r.sig_dates)}}</div>
          ${{srcLink}}
        </div>
        <div class="dbox">
          <h4>TVE Structure, Value Zones &amp; Sizing</h4>
          <div><b>M/W/D Trend:</b> ${{esc(r.tve_trends)}}</div>
          <div><b>DMAs:</b> ${{esc(r.dma)}}</div>
          <div><b>CPR Pivots:</b> ${{esc(r.cpr)}}</div>
          <div><b>Value Zones:</b> ${{esc(r.zones)}}</div>
          <div><b>Liquidity:</b> ${{esc(r.liq)}}</div>
          <div><b>Trade Plan:</b> Entry ${{esc(r.entry)}} (Max ${{esc(r.max_entry)}}) · SL ${{esc(r.sl)}} · Tgt ${{esc(r.tgt)}} · <b>TVE Qty:</b> ${{esc(r.tve_qty)}}</div>
        </div>
        <div class="dbox">
          <h4>Common Sense Investigation</h4>
          <div><b class="pos">Supporting:</b> ${{esc(r.support)}}</div>
          <div style="margin-top:3px;"><b class="neg">Contradictions / Risks:</b> ${{esc(r.contra)}}</div>
          <div style="margin-top:3px;"><b>Invalidation:</b> ${{esc(r.inval)}}</div>
          <div style="margin-top:3px;"><b>Next Session Check:</b> ${{esc(r.next_chk)}}</div>
        </div>
      </div>
    </td>`;
    tr.querySelector(".expBtn").onclick = function(){{
      const h = dr.classList.toggle("hid");
      this.textContent = h ? "+" : "−";
    }};
    tb.appendChild(tr);
    tb.appendChild(dr);
  }});
  rcnt.textContent = `Showing ${{n}} of ${{S.length}} symbols`;
}}

function focusStock(sym){{
  flt = "ALL";
  focusedSym = sym;
  document.getElementById("srch").value = "";
  document.querySelectorAll(".chip").forEach(x=>x.classList.toggle("on", x.dataset.f==="ALL"));
  render();
  const el = document.getElementById("row-" + sym);
  if(el) el.scrollIntoView({{behavior:"smooth", block:"center"}});
}}

render();

document.querySelectorAll(".chip").forEach(b=>b.onclick=()=>{{
  document.querySelectorAll(".chip").forEach(x=>x.classList.remove("on"));
  b.classList.add("on");
  flt = b.dataset.f;
  focusedSym = "";
  render();
}});
document.getElementById("srch").oninput = () => {{ focusedSym = ""; render(); }};

document.getElementById("s1tb").innerHTML = S1.length ? S1.map(x=>`<tr>
  <td><b>${{esc(x[0])}}</b> <span class="slinks"><a href="${{esc(x[6])}}" target="_blank" rel="noopener">GoChart</a> <a href="${{esc(x[7])}}" target="_blank" rel="noopener">Screener</a> <a href="${{esc(x[8])}}" target="_blank" rel="noopener">NSE</a></span></td>
  <td class="${{pc(x[1])}}">${{esc(x[1])}}</td>
  <td>${{esc(x[2])}}</td>
  <td><b>${{esc(x[3])}}</b></td>
  <td>${{esc(x[4])}}</td>
  <td>${{esc(x[5])}}</td>
  <td class="neu">Check filings &amp; follow-through</td>
</tr>`).join("") : '<tr><td colspan="7" class="muted">No S1 unusual high-delivery items cached for this session.</td></tr>';

document.getElementById("chtb").innerHTML = CH.length ? CH.map(x=>`<tr>
  <td><b>${{esc(x[0])}}</b> <span class="slinks"><a href="${{esc(x[5])}}" target="_blank" rel="noopener">GoChart</a> <a href="${{esc(x[6])}}" target="_blank" rel="noopener">Screener</a> <a href="${{esc(x[7])}}" target="_blank" rel="noopener">NSE</a></span></td>
  <td class="${{pc(x[1])}}">${{esc(x[1])}}</td>
  <td>${{esc(x[2])}}</td>
  <td class="neg">${{esc(x[3])}}</td>
  <td>${{esc(x[4])}}</td>
  <td class="neu">Heavy intraday churn (&lt;25% delivery); verify filings &amp; next-session delivery</td>
</tr>`).join("") : '<tr><td colspan="6" class="muted">No low-delivery churn flags cached.</td></tr>';

document.getElementById("dltb").innerHTML = DL.length ? DL.map(x=>{{
  const cls = x[2]==="ONE_SIDED_BUY" ? "p-g" : (x[2].includes("SELL") ? "p-r" : "p-gy");
  const ref = x[4] ? ` <a href="${{esc(x[4])}}" target="_blank" rel="noopener">Disclosure ↗</a>` : "";
  return `<tr>
    <td><b>${{esc(x[0])}}</b> <div class="slinks"><a href="${{esc(x[5])}}" target="_blank" rel="noopener">GoChart</a></div></td>
    <td>${{esc(x[1])}}</td>
    <td><span class="pill ${{cls}}">${{esc(x[2])}}</span></td>
    <td>${{esc(x[3])}}${{ref}}</td>
  </tr>`;
}}).join("") : '<tr><td colspan="4" class="muted">No bulk/block deal disclosures recorded for this session.</td></tr>';

document.getElementById("szBtn").onclick = function(){{
  const bytes = new Blob([document.documentElement.outerHTML]).size;
  this.textContent = `Size: ${{(bytes/1024).toFixed(1)}} KB`;
}};
</script>
</body>
</html>
"""


def write_ibi_briefing_html(
    briefing_data: Dict[str, Any],
    decisions_df: pd.DataFrame,
    out_path: Path,
    tve_assessments: Optional[List[TVEAssessment]] = None,
    nse_s1_items: Optional[List[Any]] = None,
    capital_inr: float = 100_000.0,
    risk_pct: float = 1.0,
) -> Path:
    """Write the self-contained interactive HTML IBI Intelligence Briefing to disk."""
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
