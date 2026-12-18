"""Stage 1: Macro Regime Gate, Information Discovery, Accumulation Detector & Catalyst Quality."""

from stage1_discovery.accumulation_detector import (
    AccumulationFootprint,
    SignalClassification,
    UniverseScanCoverage,
    analyze_stock_footprint,
    scan_universe_footprints,
)
from stage1_discovery.bse_nse_filings import fetch_exchange_filings
from stage1_discovery.catalyst_classifier import (
    PRICE_THRESHOLDS,
    VOL_THRESHOLDS,
    CatalystAssessment,
    ReactionStatus,
    classify_contract_type,
    classify_tiered_reaction,
    evaluate_catalyst_quality,
    resolve_cap_tier,
)
from stage1_discovery.macro_regime import (
    BenchmarkSnapshot,
    MacroRegimeAssessment,
    MacroTransmissionItem,
    RegimeGateStatus,
    RegimeLabel,
    assess_macro_regime,
)
from stage1_discovery.news_institutional import (
    analyze_bulk_block_deals,
    fetch_flows_and_macro_catalysts,
    map_news_article_to_symbols,
    parse_participant_oi_csv,
)
from stage1_discovery.pre_news_scanner import (
    PreNewsSessionBar,
    PreNewsSignal,
    extract_last_3_sessions,
    inspect_pre_news_activity,
    scan_pre_news_anomalies,
)

__all__ = [
    "RegimeLabel",
    "RegimeGateStatus",
    "BenchmarkSnapshot",
    "MacroTransmissionItem",
    "MacroRegimeAssessment",
    "assess_macro_regime",
    "SignalClassification",
    "UniverseScanCoverage",
    "AccumulationFootprint",
    "analyze_stock_footprint",
    "scan_universe_footprints",
    "fetch_exchange_filings",
    "fetch_flows_and_macro_catalysts",
    "map_news_article_to_symbols",
    "analyze_bulk_block_deals",
    "parse_participant_oi_csv",
    "CatalystAssessment",
    "ReactionStatus",
    "PRICE_THRESHOLDS",
    "VOL_THRESHOLDS",
    "resolve_cap_tier",
    "classify_contract_type",
    "classify_tiered_reaction",
    "evaluate_catalyst_quality",
    "PreNewsSessionBar",
    "PreNewsSignal",
    "extract_last_3_sessions",
    "inspect_pre_news_activity",
    "scan_pre_news_anomalies",
]
