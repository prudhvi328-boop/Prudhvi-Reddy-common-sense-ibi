"""Settings for the Information-First, Market-Confirmed Common Sense Strategy."""

from dataclasses import dataclass
from pathlib import Path
import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CACHE_DIR = DATA_DIR / "cache"
REPORTS_DIR = BASE_DIR / "reports" / "output"
JOURNAL_PATH = DATA_DIR / "trade_journal.csv"
HYPOTHESES_PATH = DATA_DIR / "prior_hypotheses.json"
DISCOVERY_HISTORY_PATH = DATA_DIR / "discovery_history.jsonl"
BRIEFING_JSON_PATH = DATA_DIR / "latest_briefing.json"
UNIVERSE_CSV_PATH = DATA_DIR / "nse_universe.csv"
GLOBAL_DB_PATH = DATA_DIR / "global_intelligence.db"
SOURCES_REGISTRY_PATH = BASE_DIR / "config" / "sources_registry.json"
COMPANY_MASTER_PATH = BASE_DIR / "config" / "company_exposure_master.json"
ECONOMIC_RELATIONSHIPS_PATH = BASE_DIR / "config" / "economic_relationships.json"

CAP_TIER_ORDER = ("LARGE", "MID", "SMALL", "MICRO")

# Per-tier 20D average rupee turnover (Rs Cr), delivery %, RVOL, and controlled 3D return ceilings
TIER_TURNOVER_MIN_CR = {
    "LARGE": 15.0,
    "MID": 5.0,
    "SMALL": 2.0,
    "MICRO": 1.0,
    "UNVERIFIED": 3.0,
}
TIER_DELIVERY_MIN_PCT = {
    "LARGE": 50.0,
    "MID": 55.0,
    "SMALL": 60.0,
    "MICRO": 65.0,
    "UNVERIFIED": 55.0,
}
TIER_VOL_RATIO_MIN = {
    "LARGE": 1.3,
    "MID": 1.5,
    "SMALL": 2.0,
    "MICRO": 2.5,
    "UNVERIFIED": 1.5,
}
TIER_RET_3D_MAX_PCT = {
    "LARGE": 4.0,
    "MID": 6.0,
    "SMALL": 10.0,
    "MICRO": 12.0,
    "UNVERIFIED": 6.0,
}

for _d in (DATA_DIR, CACHE_DIR, REPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


@dataclass
class Settings:
    # Strategy Horizon & Capacity
    HOLDING_HORIZON_DAYS: str = "2-5 trading days"
    MAX_DAILY_BUY_CANDIDATES: int = 2

    # Liquidity Floors
    MIN_PRICE: float = 50.0
    MIN_AVG_VOLUME_20D: int = 100_000
    MIN_AVG_TURNOVER_CR: float = 5.0

    # Catalyst Freshness Thresholds (%)
    EARLY_5D_MAX_PCT: float = 8.0
    LATE_5D_MIN_PCT: float = 15.0
    POST_REACTION_HOURS: float = 36.0
    POST_REACTION_MOVE_PCT: float = 4.0

    # Unusual Participation Thresholds (Relative Volume vs 20D Avg)
    UNUSUAL_VOL_LOW: float = 1.5
    UNUSUAL_VOL_MED: float = 2.0
    UNUSUAL_VOL_HIGH: float = 3.0

    # Market Confirmation Thresholds
    MIN_VOLUME_EXPANSION_RATIO: float = 1.25
    MIN_VWAP_SUSTAIN_PCT: float = 55.0
    MAX_ACCEPTABLE_ENTRY_SLIP_PCT: float = 1.5
    MIN_REWARD_RISK_RATIO: float = 1.5
    MAX_SL_PCT: float = 5.0

    # Macro Regime Gate Thresholds (descriptive warning indicators, not rigid laws)
    REGIME_BROAD_WEAK_SECTOR_PCT: float = 70.0
    REGIME_RISK_OFF_NIFTY_5D_PCT: float = -2.0
    REGIME_RISK_ON_NIFTY_5D_PCT: float = 0.5

    # API Keys (Optional)
    APIFY_TOKEN: str = os.getenv("APIFY_TOKEN", "")
    BHARATSTOCK_API_KEY: str = os.getenv("BHARATSTOCK_API_KEY", "")


settings = Settings()
