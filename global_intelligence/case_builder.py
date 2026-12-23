"""Engines 7, 8 & 10: Opportunity Discovery Cases, Market Validation & Historical Learning."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import GLOBAL_DB_PATH
from global_intelligence.storage import get_connection

IST = timezone(timedelta(hours=5, minutes=30))

CASE_OUTCOME_INVESTIGATING = "OPPORTUNITY UNDER INVESTIGATION"
CASE_OUTCOME_POS_DEVELOPING = "POSITIVE EVIDENCE DEVELOPING"
CASE_OUTCOME_NEG_DEVELOPING = "NEGATIVE EVIDENCE DEVELOPING"
CASE_OUTCOME_PRICED_IN = "ALREADY REFLECTED IN PRICES"
CASE_OUTCOME_INSUFFICIENT = "INSUFFICIENT EVIDENCE"
CASE_OUTCOME_INVALIDATED = "THESIS INVALIDATED"


def _as_fp_dict(fp: Any) -> Dict[str, Any]:
    if isinstance(fp, dict):
        return fp
    return {
        "symbol": getattr(fp, "symbol", ""),
        "classification": getattr(getattr(fp, "classification", ""), "value", getattr(fp, "classification", "")),
        "ret_1d_pct": getattr(fp, "ret_1d_pct", None),
        "ret_5d_pct": getattr(fp, "ret_5d_pct", None),
        "vol_ratio_1d": getattr(fp, "vol_ratio_1d", None),
        "delivery_pct": getattr(fp, "delivery_pct", None),
        "rs_sector_5d": getattr(fp, "rs_sector_5d", None),
    }


def build_opportunity_discovery_cases(
    events: List[Dict[str, Any]],
    impacts: List[Dict[str, Any]],
    footprints: Optional[List[Any]] = None,
    data_as_of: str = "",
) -> List[Dict[str, Any]]:
    """Build evidence-led Opportunity Discovery Cases linking global events -> transmission -> IBI validation."""
    fp_map: Dict[str, Dict[str, Any]] = {}
    for raw_fp in (footprints or []):
        fpd = _as_fp_dict(raw_fp)
        if fpd.get("symbol"):
            fp_map[str(fpd["symbol"]).upper()] = fpd

    impacts_by_ev: Dict[str, List[Dict[str, Any]]] = {}
    for imp in impacts:
        impacts_by_ev.setdefault(imp["event_id"], []).append(imp)

    now_str = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    cases_out: List[Dict[str, Any]] = []

    for ev in events:
        ev_imps = impacts_by_ev.get(ev["event_id"], [])
        if not ev_imps:
            continue

        first_order: List[Dict[str, Any]] = []
        second_order: List[Dict[str, Any]] = []
        negatives: List[Dict[str, Any]] = []
        questions: List[str] = []
        seen_1, seen_2, seen_neg = set(), set(), set()

        for imp in ev_imps:
            for item in imp.get("first_order_positive", []):
                if item["symbol"] not in seen_1:
                    seen_1.add(item["symbol"])
                    first_order.append(item)
            for item in imp.get("second_order_positive", []):
                if item["symbol"] not in seen_2:
                    seen_2.add(item["symbol"])
                    second_order.append(item)
            for item in imp.get("negative_affected", []):
                if item["symbol"] not in seen_neg:
                    seen_neg.add(item["symbol"])
                    negatives.append(item)
            for q in imp.get("questions", []):
                if q not in questions:
                    questions.append(q)

        # Compare predicted transmission against observed IBI market footprint metrics (if scanned)
        market_val: Dict[str, Any] = {}
        pos_hits = 0
        neg_hits = 0
        priced_in_hits = 0
        supporting: List[str] = [
            f"Primary event source: {ev.get('primary_source_name', ev.get('primary_source_id'))} "
            f"(Reliability {ev.get('reliability_tier', 'S3')}; {ev.get('independent_sources', 1)} independent source(s) across {ev.get('source_count', 1)} article(s)).",
            f"Economic variable: {ev_imps[0].get('economic_variable', '')} — {ev_imps[0].get('transmission_chain', '')}",
        ]
        contradicting: List[str] = []

        for item in first_order + second_order:
            sym = item["symbol"]
            fp = fp_map.get(sym)
            if not fp:
                market_val[sym] = {"status": "Unverified / Not in active scan cache"}
                continue
            r5 = fp.get("ret_5d_pct")
            vr = fp.get("vol_ratio_1d")
            deliv = fp.get("delivery_pct")
            cls_str = str(fp.get("classification") or "")
            market_val[sym] = {
                "classification": cls_str,
                "ret_1d_pct": fp.get("ret_1d_pct"),
                "ret_5d_pct": r5,
                "vol_ratio_1d": vr,
                "delivery_pct": deliv,
                "rs_sector_5d": fp.get("rs_sector_5d"),
            }
            if r5 is not None and r5 >= 15.0:
                priced_in_hits += 1
                contradicting.append(f"{sym}: already ran {r5:+.1f}% over 5D — verify if priced in.")
            elif (vr or 0.0) >= 1.5 and (fp.get("rs_sector_5d") or 0.0) > 0:
                pos_hits += 1
                supporting.append(f"{sym} ({item['exposure_order']}): Vol {vr}x, 5D Sector RS {fp.get('rs_sector_5d'):+.1f} pp, class {cls_str}.")
            elif "DISTRIBUTION" in cls_str.upper():
                neg_hits += 1
                contradicting.append(f"{sym}: expected positive beneficiary showing DISTRIBUTION warning.")

        for item in negatives:
            sym = item["symbol"]
            fp = fp_map.get(sym)
            if fp:
                market_val[sym] = {
                    "role": "NEGATIVE_EXPOSURE",
                    "classification": fp.get("classification"),
                    "ret_1d_pct": fp.get("ret_1d_pct"),
                    "ret_5d_pct": fp.get("ret_5d_pct"),
                    "vol_ratio_1d": fp.get("vol_ratio_1d"),
                }
                if (fp.get("ret_5d_pct") or 0.0) <= -2.0 or "DISTRIBUTION" in str(fp.get("classification", "")).upper():
                    neg_hits += 1
                    supporting.append(f"{sym} (Negative Risk): price/volume weakness matches margin pressure thesis ({fp.get('ret_5d_pct')}% 5D).")

        if ev.get("tender_stage"):
            supporting.append(f"Corporate/Procurement lifecycle stage detected: {ev['tender_stage']} (preserve exact status; do not assume earned revenue before WORK_ORDER_SIGNED).")

        if priced_in_hits > 0 and pos_hits == 0:
            outcome_label = CASE_OUTCOME_PRICED_IN
        elif pos_hits > 0:
            outcome_label = CASE_OUTCOME_POS_DEVELOPING
        elif neg_hits > 0 and not (first_order or second_order):
            outcome_label = CASE_OUTCOME_NEG_DEVELOPING
        elif not fp_map:
            outcome_label = CASE_OUTCOME_INVESTIGATING
            contradicting.append("Market validation metrics not yet attached — inspect NSE price/volume/delivery before acting.")
        else:
            outcome_label = CASE_OUTCOME_INVESTIGATING

        cid = "CASE-" + hashlib.sha1(ev["event_id"].encode("utf-8")).hexdigest()[:8].upper()
        cases_out.append({
            "case_id": cid,
            "title": ev["canonical_title"],
            "event_id": ev["event_id"],
            "relationship_titles": [im["relationship_title"] for im in ev_imps],
            "outcome_label": outcome_label,
            "created_at": now_str,
            "data_as_of": data_as_of or ev.get("event_date", ""),
            "first_order_winners": first_order,
            "second_order_winners": second_order,
            "negative_exposures": negatives,
            "supporting_evidence": supporting,
            "contradicting_evidence": contradicting or ["No immediate contradiction flagged; primary source corroboration required."],
            "outstanding_questions": questions or ["Verify company-specific revenue materiality & order-book exposure."],
            "market_validation": market_val,
        })

    return cases_out


def record_case_outcome(
    case_id: str,
    symbol: str,
    outcome_category: str,  # CORRECT_DISCOVERY | MISSED_OPPORTUNITY | FALSE_SIGNAL | INDIRECT_HIT
    ret_5d_pct: Optional[float] = None,
    notes: str = "",
    db_path: Path = GLOBAL_DB_PATH,
) -> str:
    """Engine 10: Persist historical outcome observation for learning review (never auto-rewrites rules)."""
    oid = "OUT-" + hashlib.sha1(f"{case_id}|{symbol}|{outcome_category}".encode("utf-8")).hexdigest()[:10].upper()
    ts = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    with get_connection(db_path) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO event_outcomes
               (outcome_id, case_id, symbol, recorded_at, outcome_category, ret_5d_pct, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (oid, case_id, symbol.upper(), ts, outcome_category, ret_5d_pct, notes),
        )
        conn.commit()
    return oid


def build_weekly_learning_review(db_path: Path = GLOBAL_DB_PATH) -> Dict[str, Any]:
    """Summarize historical outcomes cleanly without inventing missing statistics."""
    if not db_path.exists():
        return {"total_cases": 0, "total_outcomes": 0, "breakdown": {}}
    with get_connection(db_path) as conn:
        c_cnt = conn.execute("SELECT COUNT(*) FROM research_cases").fetchone()[0]
        rows = conn.execute(
            "SELECT outcome_category, COUNT(*) AS n, AVG(ret_5d_pct) AS avg_5d FROM event_outcomes GROUP BY outcome_category"
        ).fetchall()
    breakdown = {
        r["outcome_category"]: {"count": int(r["n"]), "avg_5d_pct": round(float(r["avg_5d"]), 2) if r["avg_5d"] is not None else None}
        for r in rows
    }
    return {
        "total_cases": int(c_cnt),
        "total_outcomes": sum(v["count"] for v in breakdown.values()),
        "breakdown": breakdown,
    }
