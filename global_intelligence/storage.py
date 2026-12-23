"""Relational SQLite store for Global Market Intelligence (events, sources, exposures, cases & learning)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from config.settings import GLOBAL_DB_PATH


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    group_name TEXT NOT NULL,
    method TEXT NOT NULL,
    url TEXT,
    rss_url TEXT,
    poll_interval_min INTEGER,
    reliability_tier TEXT NOT NULL,
    region TEXT,
    licensing_note TEXT,
    enabled INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS source_health (
    source_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    last_collected_at TEXT,
    articles_fetched INTEGER DEFAULT 0,
    error_message TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS raw_articles (
    article_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT,
    url TEXT,
    published_at TEXT,
    collected_at TEXT NOT NULL,
    reliability_tier TEXT,
    content_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    canonical_title TEXT NOT NULL,
    categories_json TEXT NOT NULL,
    country TEXT,
    status TEXT DEFAULT 'ANNOUNCED',
    tender_stage TEXT DEFAULT '',
    event_date TEXT,
    first_collected_at TEXT,
    primary_source_id TEXT,
    reliability_tier TEXT,
    source_count INTEGER DEFAULT 1,
    independent_sources INTEGER DEFAULT 1,
    summary TEXT
);

CREATE TABLE IF NOT EXISTS event_sources (
    event_id TEXT NOT NULL,
    article_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    is_original INTEGER DEFAULT 0,
    PRIMARY KEY (event_id, article_id)
);

CREATE TABLE IF NOT EXISTS event_entities (
    event_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_value TEXT NOT NULL,
    PRIMARY KEY (event_id, entity_type, entity_value)
);

CREATE TABLE IF NOT EXISTS companies (
    symbol TEXT PRIMARY KEY,
    sector TEXT,
    sub_sector TEXT,
    products_json TEXT,
    raw_materials_json TEXT,
    govt_dependence TEXT,
    exposure_json TEXT
);

CREATE TABLE IF NOT EXISTS impact_relationships (
    impact_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    relationship_id TEXT NOT NULL,
    economic_variable TEXT,
    transmission_chain TEXT,
    first_order_json TEXT,
    second_order_json TEXT,
    negative_json TEXT,
    horizon TEXT
);

CREATE TABLE IF NOT EXISTS corporate_events (
    corp_event_id TEXT PRIMARY KEY,
    symbol TEXT,
    event_id TEXT,
    lifecycle_stage TEXT NOT NULL,
    announced_date TEXT,
    disclosed_value_cr REAL,
    verification_status TEXT
);

CREATE TABLE IF NOT EXISTS research_cases (
    case_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    event_id TEXT NOT NULL,
    outcome_label TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data_as_of TEXT,
    first_order_json TEXT,
    second_order_json TEXT,
    negative_json TEXT,
    supporting_json TEXT,
    contradicting_json TEXT,
    questions_json TEXT,
    market_validation_json TEXT
);

CREATE TABLE IF NOT EXISTS event_outcomes (
    outcome_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    symbol TEXT,
    recorded_at TEXT NOT NULL,
    outcome_category TEXT NOT NULL,
    ret_5d_pct REAL,
    notes TEXT
);
"""


def get_connection(db_path: Path = GLOBAL_DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    return conn


def sync_sources_and_companies(
    sources: List[Dict[str, Any]],
    companies: Dict[str, Dict[str, Any]],
    db_path: Path = GLOBAL_DB_PATH,
) -> None:
    with get_connection(db_path) as conn:
        for s in sources:
            conn.execute(
                """INSERT OR REPLACE INTO sources
                   (source_id, name, group_name, method, url, rss_url, poll_interval_min, reliability_tier, region, licensing_note, enabled)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    s["source_id"],
                    s["name"],
                    s["group"],
                    s["method"],
                    s.get("url", ""),
                    s.get("rss_url", ""),
                    int(s.get("poll_interval_min", 15)),
                    s.get("reliability_tier", "S3"),
                    s.get("region", ""),
                    s.get("licensing_note", ""),
                    1 if s.get("enabled", True) else 0,
                ),
            )
        for sym, c in companies.items():
            conn.execute(
                """INSERT OR REPLACE INTO companies
                   (symbol, sector, sub_sector, products_json, raw_materials_json, govt_dependence, exposure_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    sym.upper(),
                    c.get("sector", "UNMAPPED / NSE CASH"),
                    c.get("sub_sector", ""),
                    json.dumps(c.get("products_services", [])),
                    json.dumps(c.get("raw_materials", [])),
                    c.get("govt_dependence", ""),
                    json.dumps(c),
                ),
            )
        conn.commit()


def save_health_records(health_rows: List[Dict[str, Any]], db_path: Path = GLOBAL_DB_PATH) -> None:
    with get_connection(db_path) as conn:
        for h in health_rows:
            conn.execute(
                """INSERT OR REPLACE INTO source_health
                   (source_id, status, last_collected_at, articles_fetched, error_message)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    h["source_id"],
                    h["status"],
                    h.get("last_collected_at", ""),
                    int(h.get("articles_fetched", 0)),
                    h.get("error_message", ""),
                ),
            )
        conn.commit()


def persist_processed_intelligence(
    raw_articles: List[Dict[str, Any]],
    events: List[Dict[str, Any]],
    impacts: List[Dict[str, Any]],
    cases: List[Dict[str, Any]],
    db_path: Path = GLOBAL_DB_PATH,
) -> None:
    with get_connection(db_path) as conn:
        for a in raw_articles:
            conn.execute(
                """INSERT OR IGNORE INTO raw_articles
                   (article_id, source_id, title, summary, url, published_at, collected_at, reliability_tier, content_hash)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    a["article_id"],
                    a["source_id"],
                    a["title"],
                    a.get("summary", ""),
                    a.get("url", ""),
                    a.get("published_at", ""),
                    a.get("collected_at", ""),
                    a.get("reliability_tier", "S3"),
                    a.get("content_hash", a["article_id"]),
                ),
            )
        for ev in events:
            conn.execute(
                """INSERT OR REPLACE INTO events
                   (event_id, canonical_title, categories_json, country, status, tender_stage, event_date, first_collected_at,
                    primary_source_id, reliability_tier, source_count, independent_sources, summary)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    ev["event_id"],
                    ev["canonical_title"],
                    json.dumps(ev.get("categories", [])),
                    ev.get("country", "Global"),
                    ev.get("status", "ANNOUNCED"),
                    ev.get("tender_stage", ""),
                    ev.get("event_date", ""),
                    ev.get("collected_at", ""),
                    ev.get("primary_source_id", ""),
                    ev.get("reliability_tier", "S3"),
                    int(ev.get("source_count", 1)),
                    int(ev.get("independent_sources", 1)),
                    ev.get("summary", ""),
                ),
            )
            for idx, src_art in enumerate(ev.get("supporting_articles", [])):
                conn.execute(
                    """INSERT OR IGNORE INTO event_sources (event_id, article_id, source_id, is_original)
                       VALUES (?, ?, ?, ?)""",
                    (ev["event_id"], src_art["article_id"], src_art["source_id"], 1 if idx == 0 else 0),
                )
            for etype, vals in (ev.get("entities") or {}).items():
                for val in vals:
                    conn.execute(
                        """INSERT OR IGNORE INTO event_entities (event_id, entity_type, entity_value)
                           VALUES (?, ?, ?)""",
                        (ev["event_id"], etype, str(val)),
                    )
        for imp in impacts:
            conn.execute(
                """INSERT OR REPLACE INTO impact_relationships
                   (impact_id, event_id, relationship_id, economic_variable, transmission_chain,
                    first_order_json, second_order_json, negative_json, horizon)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    imp["impact_id"],
                    imp["event_id"],
                    imp["relationship_id"],
                    imp.get("economic_variable", ""),
                    imp.get("transmission_chain", ""),
                    json.dumps(imp.get("first_order_positive", [])),
                    json.dumps(imp.get("second_order_positive", [])),
                    json.dumps(imp.get("negative_affected", [])),
                    imp.get("horizon", ""),
                ),
            )
        for c in cases:
            conn.execute(
                """INSERT OR REPLACE INTO research_cases
                   (case_id, title, event_id, outcome_label, created_at, data_as_of,
                    first_order_json, second_order_json, negative_json, supporting_json,
                    contradicting_json, questions_json, market_validation_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    c["case_id"],
                    c["title"],
                    c["event_id"],
                    c["outcome_label"],
                    c["created_at"],
                    c.get("data_as_of", ""),
                    json.dumps(c.get("first_order_winners", [])),
                    json.dumps(c.get("second_order_winners", [])),
                    json.dumps(c.get("negative_exposures", [])),
                    json.dumps(c.get("supporting_evidence", [])),
                    json.dumps(c.get("contradicting_evidence", [])),
                    json.dumps(c.get("outstanding_questions", [])),
                    json.dumps(c.get("market_validation", {})),
                ),
            )
        conn.commit()


def load_recent_cases(limit: int = 25, db_path: Path = GLOBAL_DB_PATH) -> List[Dict[str, Any]]:
    if not db_path.exists():
        return []
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM research_cases ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        out.append({
            "case_id": r["case_id"],
            "title": r["title"],
            "event_id": r["event_id"],
            "outcome_label": r["outcome_label"],
            "created_at": r["created_at"],
            "data_as_of": r["data_as_of"],
            "first_order_winners": json.loads(r["first_order_json"] or "[]"),
            "second_order_winners": json.loads(r["second_order_json"] or "[]"),
            "negative_exposures": json.loads(r["negative_json"] or "[]"),
            "supporting_evidence": json.loads(r["supporting_json"] or "[]"),
            "contradicting_evidence": json.loads(r["contradicting_json"] or "[]"),
            "outstanding_questions": json.loads(r["questions_json"] or "[]"),
            "market_validation": json.loads(r["market_validation_json"] or "{}"),
        })
    return out
