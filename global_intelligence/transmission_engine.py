"""Engines 5 & 6: Economic Transmission Engine (1st-Order, 2nd-Order & Negative Opportunity Mapping)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

from config.settings import COMPANY_MASTER_PATH, ECONOMIC_RELATIONSHIPS_PATH


def load_company_exposure_master(path: Path = COMPANY_MASTER_PATH) -> Dict[str, Dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")).get("companies", {}))
    except Exception:
        return {}


def load_economic_relationships(path: Path = ECONOMIC_RELATIONSHIPS_PATH) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        return list(json.loads(path.read_text(encoding="utf-8")).get("relationships", []))
    except Exception:
        return []


def _enrich_company_list(symbols: List[str], role: str, companies: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for sym in symbols:
        s = sym.upper()
        meta = companies.get(s, {})
        out.append({
            "symbol": s,
            "exposure_order": role,  # FIRST_ORDER_POSITIVE | SECOND_ORDER_POSITIVE | NEGATIVE_EXPOSURE
            "sector": meta.get("sector", "UNMAPPED / NSE CASH"),
            "sub_sector": meta.get("sub_sector", ""),
            "business_rationale": meta.get("import_export_exposure") or meta.get("govt_dependence") or "Economic relationship mapping",
            "raw_materials": meta.get("raw_materials", []),
        })
    return out


def analyze_economic_transmission(
    events: List[Dict[str, Any]],
    relationships_path: Path = ECONOMIC_RELATIONSHIPS_PATH,
    companies_path: Path = COMPANY_MASTER_PATH,
) -> List[Dict[str, Any]]:
    """Map global/macro/policy/commodity events to 1st-order winners, 2nd-order winners & negatively exposed businesses."""
    relationships = load_economic_relationships(relationships_path)
    companies = load_company_exposure_master(companies_path)
    chains_out: List[Dict[str, Any]] = []

    for ev in events:
        text_low = f"{ev.get('canonical_title', '')} {ev.get('summary', '')}".lower()
        for rel in relationships:
            triggers = rel.get("trigger_keywords", [])
            neg_mods = rel.get("negative_modifiers", [])
            if not any(kw.lower() in text_low for kw in triggers):
                continue
            if neg_mods and any(nm.lower() in text_low for nm in neg_mods):
                # Skip e.g. positive crude-surge when headline actually discusses falling crude,
                # or skip normal-monsoon rule when headline reports drought/deficit
                continue

            first_pos = _enrich_company_list(rel.get("first_order_positive", []), "FIRST_ORDER_POSITIVE", companies)
            second_pos = _enrich_company_list(rel.get("second_order_positive", []), "SECOND_ORDER_POSITIVE", companies)
            neg_exp = _enrich_company_list(rel.get("negative_affected", []), "NEGATIVE_EXPOSURE", companies)

            imp_id = "IMP-" + hashlib.sha1(f"{ev['event_id']}|{rel['id']}".encode("utf-8")).hexdigest()[:10].upper()
            chains_out.append({
                "impact_id": imp_id,
                "event_id": ev["event_id"],
                "event_title": ev["canonical_title"],
                "event_date": ev.get("event_date", ""),
                "primary_source": ev.get("primary_source_name", ev.get("primary_source_id", "")),
                "reliability_tier": ev.get("reliability_tier", "S3"),
                "relationship_id": rel["id"],
                "relationship_title": rel["title"],
                "economic_variable": rel.get("economic_variable", ""),
                "transmission_chain": rel.get("transmission_chain", ""),
                "horizon": rel.get("horizon", ""),
                "first_order_positive": first_pos,
                "second_order_positive": second_pos,
                "negative_affected": neg_exp,
                "questions": list(rel.get("questions", [])),
            })

    return chains_out
