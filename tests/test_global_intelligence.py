"""Unit tests for the 10-Engine Global Market Intelligence Scanner integration."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

from global_intelligence import (
    analyze_economic_transmission,
    build_global_event_radar,
    build_weekly_learning_review,
    deduplicate_articles_to_events,
    detect_tender_stage,
    load_company_exposure_master,
    load_sources_registry,
    record_case_outcome,
    run_global_intelligence_pipeline,
)
from global_intelligence.source_registry import parse_rss_or_atom
from reports.ibi_html import build_ibi_briefing_html

ROOT = Path(__file__).resolve().parent.parent


def test_source_registry_company_master_and_rss_atom_parsers():
    sources = load_sources_registry()
    groups = {s["group"] for s in sources}
    assert {"B_CENTRAL_GOVT", "A_CENTRAL_BANKS", "A_GLOBAL_INSTITUTIONS", "C_STATE_GOVT", "D_EXCHANGE", "E_TENDERS_PROCUREMENT", "F_COMMODITIES_MACRO"}.issubset(groups)

    companies = load_company_exposure_master()
    assert "ONGC" in companies and "IOC" in companies and "HINDALCO" in companies and "POLYCAB" in companies
    assert "crude_oil_up" in companies["ONGC"]["tailwinds"]
    assert "crude_oil_up" in companies["IOC"]["headwinds"]

    rss_xml = """<rss><channel><item>
      <title>China restricts copper exports amid smelter power squeeze</title>
      <description>Supply curbs tighten LME copper balance.</description>
      <link>https://example.org/copper-curbs</link>
      <pubDate>Mon, 21 Dec 2026 06:00:00 +0000</pubDate>
    </item></channel></rss>"""
    parsed_rss = parse_rss_or_atom(rss_xml, {"source_id": "test_rss", "reliability_tier": "S3"}, "2026-12-21T11:30:00+05:30")
    assert len(parsed_rss) == 1
    assert parsed_rss[0]["source_id"] == "test_rss"

    atom_xml = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <title>Federal Reserve signals rate cut path ahead</title>
      <summary>Monetary policy liquidity outlook easing.</summary>
      <link href="https://example.org/fed-cut"/>
      <updated>2026-12-21T07:00:00Z</updated>
    </entry></feed>"""
    parsed_atom = parse_rss_or_atom(atom_xml, {"source_id": "fed_reserve", "reliability_tier": "S1"}, "2026-12-21T12:30:00+05:30")
    assert len(parsed_atom) == 1
    assert "Federal Reserve" in parsed_atom[0]["title"]


def test_cross_source_deduplication_tender_lifecycle_and_radar():
    raw_articles = [
        {
            "article_id": "A1",
            "source_id": "pib_india",
            "source_name": "PIB India",
            "title": "Cabinet approves power transmission grid infrastructure outlay and invites bids for HVDC corridors",
            "summary": "Budget allocated for Rs 12000 crore transmission expansion across states.",
            "url": "https://pib.gov.in/1",
            "published_at": "2026-12-21T08:00:00+05:30",
            "collected_at": "2026-12-21T08:05:00+05:30",
            "reliability_tier": "S1",
        },
        {
            "article_id": "A2",
            "source_id": "et_economy",
            "source_name": "ET Economy",
            "title": "Cabinet approves power transmission grid infrastructure outlay and invites bids for HVDC corridors in India",
            "summary": "Syndicated coverage of PIB power transmission corridor bid.",
            "url": "https://et.example/1",
            "published_at": "2026-12-21T08:30:00+05:30",
            "collected_at": "2026-12-21T08:35:00+05:30",
            "reliability_tier": "S3",
        },
        {
            "article_id": "A3",
            "source_id": "livemint_markets",
            "source_name": "LiveMint",
            "title": "Govt cabinet approves power transmission grid infrastructure outlay for HVDC corridors",
            "summary": "Repetition of same PIB notice.",
            "url": "https://mint.example/1",
            "published_at": "2026-12-21T08:45:00+05:30",
            "collected_at": "2026-12-21T08:50:00+05:30",
            "reliability_tier": "S3",
        },
    ]
    events = deduplicate_articles_to_events(raw_articles)
    # 3 repetitions must collapse into 1 canonical event with S1 PIB selected as primary origin
    assert len(events) == 1
    ev = events[0]
    assert ev["source_count"] == 3
    assert ev["independent_sources"] == 3
    assert ev["primary_source_id"] == "pib_india"
    assert ev["reliability_tier"] == "S1"
    assert "Infrastructure" in ev["categories"] and "Energy" in ev["categories"]
    assert detect_tender_stage("Company receives Letter of Intent (LOI issued) for substation") == "LOI_ISSUED"
    assert detect_tender_stage("Invites bids under new transmission tender announced today") == "TENDER_ANNOUNCED"

    radar = build_global_event_radar(events + [{"event_id": "E2", "canonical_title": "New railway capex and transformer grid tenders announced", "summary": ""}])
    assert any("Infrastructure Buildout" in r["theme"] and r["event_count"] == 2 for r in radar)


def test_independent_transmission_first_second_order_and_negative_exposures():
    # Headline mentions ZERO Indian stocks -> engine must still connect 1st, 2nd & negative impacts!
    events = deduplicate_articles_to_events([
        {
            "article_id": "COPPER1",
            "source_id": "reuters_world_business",
            "title": "China tightens copper export restriction and smelter output cuts",
            "summary": "Global refined copper supply shrinks sharply.",
            "reliability_tier": "S3",
            "published_at": "2026-12-21T06:00:00+05:30",
            "collected_at": "2026-12-21T06:05:00+05:30",
        },
        {
            "article_id": "AGRI1",
            "source_id": "pib_india",
            "title": "Union Government launches major irrigation canal programme and normal monsoon crop support",
            "summary": "Expanded irrigation and nutrient support across agricultural districts.",
            "reliability_tier": "S1",
            "published_at": "2026-12-21T07:00:00+05:30",
            "collected_at": "2026-12-21T07:05:00+05:30",
        },
        {
            "article_id": "DROUGHT1",
            "source_id": "imf_news",
            "title": "Severe drought and El Nino rainfall deficit hits regional crop production",
            "summary": "Irrigation shortfall weighs on rural farm demand.",
            "reliability_tier": "S1",
            "published_at": "2026-12-21T07:30:00+05:30",
            "collected_at": "2026-12-21T07:35:00+05:30",
        },
    ])
    chains = analyze_economic_transmission(events)
    by_rel = {c["relationship_id"]: c for c in chains}

    # Copper shock: Producers win, downstream cable/transformer companies flagged negative risk
    assert "REL_METALS_COPPER_AL" in by_rel
    w1_cop = {x["symbol"] for x in by_rel["REL_METALS_COPPER_AL"]["first_order_positive"]}
    neg_cop = {x["symbol"] for x in by_rel["REL_METALS_COPPER_AL"]["negative_affected"]}
    assert "HINDALCO" in w1_cop and "POLYCAB" in neg_cop

    # Normal irrigation boost -> 1st-order fertilisers, 2nd-order tractors & rural banks
    assert "REL_AGRI_IRRIGATION_MONSOON" in by_rel
    w1_agri = {x["symbol"] for x in by_rel["REL_AGRI_IRRIGATION_MONSOON"]["first_order_positive"]}
    w2_agri = {x["symbol"] for x in by_rel["REL_AGRI_IRRIGATION_MONSOON"]["second_order_positive"]}
    assert "COROMANDEL" in w1_agri and "M&M" in w2_agri

    # Drought headline -> negative modifier blocks REL_AGRI_IRRIGATION_MONSOON on DROUGHT1 and fires REL_DROUGHT_STRESS
    assert "REL_DROUGHT_STRESS" in by_rel
    drought_neg = {x["symbol"] for x in by_rel["REL_DROUGHT_STRESS"]["negative_affected"]}
    assert {"M&M", "COROMANDEL", "FACT"}.issubset(drought_neg)


def test_sqlite_pipeline_discovery_cases_learning_and_dashboard_html(tmp_path):
    db_file = tmp_path / "global_intel.db"
    sample_articles = [
        {
            "article_id": "OIL1",
            "source_id": "eia_energy",
            "source_name": "US EIA Energy",
            "title": "OPEC+ announces steep crude oil supply cut sending Brent oil higher",
            "summary": "Upstream energy tighter while oil importers face higher fuel bills.",
            "url": "https://eia.gov/1",
            "published_at": "2026-12-21T05:30:00+05:30",
            "collected_at": "2026-12-21T05:35:00+05:30",
            "reliability_tier": "S1",
        }
    ]
    sample_footprints = [
        {
            "symbol": "ONGC",
            "classification": "EARLY ACCUMULATION",
            "ret_1d_pct": 2.4,
            "ret_5d_pct": 4.2,
            "vol_ratio_1d": 2.1,
            "delivery_pct": 61.0,
            "rs_sector_5d": 3.5,
        },
        {
            "symbol": "IOC",
            "classification": "DISTRIBUTION WARNING",
            "ret_1d_pct": -2.1,
            "ret_5d_pct": -3.8,
            "vol_ratio_1d": 1.9,
            "delivery_pct": 42.0,
            "rs_sector_5d": -2.9,
        },
    ]

    res = run_global_intelligence_pipeline(
        enable_live=False,
        extra_articles=sample_articles,
        footprints=sample_footprints,
        data_as_of="2026-12-18",
        db_path=db_file,
    )
    assert db_file.exists()
    assert len(res["events"]) == 1
    assert len(res["discovery_cases"]) == 1
    case = res["discovery_cases"][0]
    assert case["outcome_label"] == "POSITIVE EVIDENCE DEVELOPING"
    assert any(l["symbol"] == "IOC" and l["sentiment"] == "negative" for l in res["mapped_leads"])

    # Verify relational SQLite tables populated cleanly
    with sqlite3.connect(str(db_file)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] >= 10
        assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM research_cases").fetchone()[0] == 1

    # Record outcome & verify learning review
    record_case_outcome(case["case_id"], "ONGC", "CORRECT_DISCOVERY", ret_5d_pct=6.4, notes="Held support", db_path=db_file)
    review = build_weekly_learning_review(db_path=db_file)
    assert review["total_outcomes"] == 1
    assert review["breakdown"]["CORRECT_DISCOVERY"]["avg_5d_pct"] == 6.4

    # Verify HTML briefing renders Appendix D cleanly with discovery cases
    briefing = {
        "briefing_date": "2026-12-18",
        "data_as_of": "2026-12-18",
        "generated_at": "2026-12-23 23:45 IST",
        "market_session_state": "POST_CLOSE",
        "macro_regime": {"regime_label": "SELECTIVE / MIXED", "regime_gate_status": "SELECTIVE", "latest_nse_trade_date": "2026-12-18"},
        "flows": {"cash_trade_date": "18-Dec-2026", "global_intelligence": res},
        "coverage": {"total_scanned": 2, "total_targeted": 2, "excluded_count": 0},
        "footprints": sample_footprints,
    }
    html_out = build_ibi_briefing_html(briefing, pd.DataFrame(), nse_s1_items=[])
    assert "Appendix D — Global Event Intelligence" in html_out
    assert case["case_id"] in html_out


def test_dashboard_section2_global_intelligence_tabs_render():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=20)
    at.run()
    at.sidebar.radio[0].set_value("2. Intelligence & Catalysts").run()
    assert not at.exception
