"""Global Market Intelligence package (10-Engine Independent Discovery -> Economic Transmission -> NSE Validation)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import (
    COMPANY_MASTER_PATH,
    ECONOMIC_RELATIONSHIPS_PATH,
    GLOBAL_DB_PATH,
    SOURCES_REGISTRY_PATH,
)
from global_intelligence.case_builder import (
    build_opportunity_discovery_cases,
    build_weekly_learning_review,
    record_case_outcome,
)
from global_intelligence.event_processor import (
    build_global_event_radar,
    classify_event_categories,
    deduplicate_articles_to_events,
    detect_tender_stage,
)
from global_intelligence.source_registry import collect_global_sources, load_sources_registry
from global_intelligence.storage import (
    load_recent_cases,
    persist_processed_intelligence,
    save_health_records,
    sync_sources_and_companies,
)
from global_intelligence.transmission_engine import (
    analyze_economic_transmission,
    load_company_exposure_master,
    load_economic_relationships,
)


def run_global_intelligence_pipeline(
    enable_live: bool = True,
    extra_articles: Optional[List[Dict[str, Any]]] = None,
    footprints: Optional[List[Any]] = None,
    data_as_of: str = "",
    db_path: Path = GLOBAL_DB_PATH,
) -> Dict[str, Any]:
    """Run Engines 1-8 & persist relational records to data/global_intelligence.db."""
    sources = load_sources_registry(SOURCES_REGISTRY_PATH)
    companies = load_company_exposure_master(COMPANY_MASTER_PATH)
    sync_sources_and_companies(sources, companies, db_path=db_path)

    articles, health = collect_global_sources(enable_live=enable_live, registry_path=SOURCES_REGISTRY_PATH)
    if extra_articles:
        articles = list(articles) + list(extra_articles)

    events = deduplicate_articles_to_events(articles)
    radar_alerts = build_global_event_radar(events)
    impacts = analyze_economic_transmission(
        events,
        relationships_path=ECONOMIC_RELATIONSHIPS_PATH,
        companies_path=COMPANY_MASTER_PATH,
    )
    cases = build_opportunity_discovery_cases(
        events=events,
        impacts=impacts,
        footprints=footprints,
        data_as_of=data_as_of,
    )

    save_health_records(health, db_path=db_path)
    persist_processed_intelligence(
        raw_articles=articles,
        events=events,
        impacts=impacts,
        cases=cases,
        db_path=db_path,
    )

    # Convert top transmission chains into legacy-compatible news_events for Stage 1C/3 integration
    mapped_leads: List[Dict[str, Any]] = []
    seen_sym_event: set[tuple[str, str]] = set()
    for imp in impacts:
        ev_id = imp["event_id"]
        ev_obj = next((e for e in events if e["event_id"] == ev_id), {})
        bt = ev_obj.get("published_at") or ev_obj.get("collected_at") or ""
        src_url = ev_obj.get("primary_url", "")
        src_name = f"Global Intelligence ({imp.get('primary_source', 'Macro/Policy')})"

        for role, sent_val, items in (
            ("1st-Order Winner", "positive", imp.get("first_order_positive", [])),
            ("2nd-Order Beneficiary", "uncertain", imp.get("second_order_positive", [])),
            ("Negative Cost/Margin Risk", "negative", imp.get("negative_affected", [])),
        ):
            for it in items:
                sym = it["symbol"]
                if (sym, ev_id) in seen_sym_event:
                    continue
                seen_sym_event.add((sym, ev_id))
                mapped_leads.append({
                    "symbol": sym,
                    "category": "global_developments" if sent_val != "negative" else "negative_event",
                    "headline": f"[{role} · {imp['relationship_title']}] {imp['event_title']}",
                    "broadcast_time": bt,
                    "polled_time": ev_obj.get("collected_at", bt),
                    "verified_exchange_filing": False,
                    "source": src_name,
                    "source_type": "Industry Transmission Lead",
                    "source_url": src_url,
                    "order_value_cr": None,
                    "is_recurring": False,
                    "sentiment": sent_val,
                    "is_thematic_lead": True,
                    "corroborated": ev_obj.get("independent_sources", 1) >= 2 or ev_obj.get("reliability_tier") == "S1",
                })

    return {
        "sources_count": len(sources),
        "raw_articles_count": len(articles),
        "events": events,
        "radar_alerts": radar_alerts,
        "transmission_chains": impacts,
        "discovery_cases": cases if cases else load_recent_cases(limit=20, db_path=db_path),
        "source_health": health,
        "mapped_leads": mapped_leads,
        "learning_review": build_weekly_learning_review(db_path=db_path),
    }


__all__ = [
    "run_global_intelligence_pipeline",
    "collect_global_sources",
    "load_sources_registry",
    "deduplicate_articles_to_events",
    "classify_event_categories",
    "detect_tender_stage",
    "build_global_event_radar",
    "analyze_economic_transmission",
    "load_company_exposure_master",
    "load_economic_relationships",
    "build_opportunity_discovery_cases",
    "record_case_outcome",
    "build_weekly_learning_review",
    "load_recent_cases",
]
