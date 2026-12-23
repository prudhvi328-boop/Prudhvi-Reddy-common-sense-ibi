"""Engine 1: Global Source Registry & Multi-Source Fault-Tolerant Collector."""

from __future__ import annotations

import email.utils
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from config.settings import SOURCES_REGISTRY_PATH

IST = timezone(timedelta(hours=5, minutes=30))


def load_sources_registry(path: Path = SOURCES_REGISTRY_PATH) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return list(payload.get("sources", []))
    except Exception:
        return []


def _parse_pub_iso(pub_raw: str, fallback_iso: str) -> str:
    if not pub_raw:
        return fallback_iso
    try:
        dt = email.utils.parsedate_to_datetime(pub_raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        else:
            dt = dt.astimezone(IST)
        return dt.isoformat()
    except Exception:
        return pub_raw.strip() or fallback_iso


def _strip_html(text: str) -> str:
    if not text:
        return ""
    if "<" in text and ">" in text:
        return re.sub(r"\s+", " ", BeautifulSoup(text, "html.parser").get_text(" ")).strip()
    return re.sub(r"\s+", " ", text).strip()


def parse_rss_or_atom(xml_content: bytes | str, source_meta: Dict[str, Any], collected_at: str) -> List[Dict[str, Any]]:
    """Parse RSS 2.0 or Atom feeds cleanly without failing on partial XML quirks."""
    items_out: List[Dict[str, Any]] = []
    text = xml_content.decode("utf-8", errors="replace") if isinstance(xml_content, (bytes, bytearray)) else str(xml_content)
    sid = source_meta.get("source_id", "unknown")
    rel = source_meta.get("reliability_tier", "S3")

    entries: List[tuple[str, str, str, str]] = []
    try:
        root = ET.fromstring(text)
        # RSS 2.0
        for item in root.findall(".//item")[:25]:
            t = (item.findtext("title") or "").strip()
            d = _strip_html(item.findtext("description") or "")
            l = (item.findtext("link") or "").strip()
            p = (item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip()
            if t:
                entries.append((t, d, l, p))
        # Atom fallback
        if not entries:
            for entry in root.findall(".//{http://www.w3.org/2005/Atom}entry")[:25]:
                t = (entry.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
                d = _strip_html(entry.findtext("{http://www.w3.org/2005/Atom}summary") or entry.findtext("{http://www.w3.org/2005/Atom}content") or "")
                l_el = entry.find("{http://www.w3.org/2005/Atom}link")
                l = (l_el.attrib.get("href", "") if l_el is not None else "").strip()
                p = (entry.findtext("{http://www.w3.org/2005/Atom}updated") or entry.findtext("{http://www.w3.org/2005/Atom}published") or "").strip()
                if t:
                    entries.append((t, d, l, p))
    except Exception:
        soup = BeautifulSoup(text, "html.parser")
        for item in soup.find_all("item")[:25]:
            t = item.title.get_text(strip=True) if item.title else ""
            d = _strip_html(item.description.get_text() if item.description else "")
            l = item.link.get_text(strip=True) if item.link else ""
            p = item.pubdate.get_text(strip=True) if item.pubdate else ""
            if t:
                entries.append((t, d, l, p))

    for title, summary, link, pub_raw in entries:
        norm_key = f"{sid}|{title.lower()[:120]}|{link[:120]}"
        h = hashlib.sha1(norm_key.encode("utf-8", errors="ignore")).hexdigest()[:16]
        items_out.append(
            {
                "article_id": f"ART-{h}",
                "source_id": sid,
                "source_name": source_meta.get("name", sid),
                "source_group": source_meta.get("group", ""),
                "region": source_meta.get("region", "Global"),
                "title": title,
                "summary": summary[:400],
                "url": link,
                "published_at": _parse_pub_iso(pub_raw, collected_at),
                "collected_at": collected_at,
                "reliability_tier": rel,
                "content_hash": hashlib.sha1(title.lower().encode("utf-8", errors="ignore")).hexdigest()[:12],
            }
        )
    return items_out


def collect_global_sources(
    enable_live: bool = True,
    registry_path: Path = SOURCES_REGISTRY_PATH,
    timeout: int = 6,
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Poll permitted RSS feeds independently; log failure per-source without halting the pipeline."""
    sources = load_sources_registry(registry_path)
    collected_at = datetime.now(IST).isoformat()
    articles: List[Dict[str, Any]] = []
    health_rows: List[Dict[str, Any]] = []

    for src in sources:
        sid = src["source_id"]
        if not src.get("enabled", True):
            health_rows.append({
                "source_id": sid,
                "status": "DISABLED_POLICY",
                "last_collected_at": collected_at,
                "articles_fetched": 0,
                "error_message": src.get("licensing_note", "Disabled / requires explicit license"),
            })
            continue

        if src.get("method") != "rss" or not src.get("rss_url"):
            health_rows.append({
                "source_id": sid,
                "status": "MANAGED_ELSEWHERE" if src.get("method") in ("rest_api", "market_feed") else "MANUAL_PORTAL",
                "last_collected_at": collected_at,
                "articles_fetched": 0,
                "error_message": "",
            })
            continue

        if not enable_live:
            health_rows.append({
                "source_id": sid,
                "status": "OFFLINE_CACHE_ONLY",
                "last_collected_at": collected_at,
                "articles_fetched": 0,
                "error_message": "Live polling disabled (--no-live / test mode)",
            })
            continue

        try:
            resp = requests.get(
                src["rss_url"],
                headers={"User-Agent": "Mozilla/5.0 (compatible; CommonSenseIBI/1.0)"},
                timeout=timeout,
            )
            if resp.status_code == 200 and resp.content:
                parsed = parse_rss_or_atom(resp.content, src, collected_at)
                articles.extend(parsed)
                health_rows.append({
                    "source_id": sid,
                    "status": "OK" if parsed else "EMPTY",
                    "last_collected_at": collected_at,
                    "articles_fetched": len(parsed),
                    "error_message": "",
                })
            else:
                health_rows.append({
                    "source_id": sid,
                    "status": "HTTP_ERROR",
                    "last_collected_at": collected_at,
                    "articles_fetched": 0,
                    "error_message": f"HTTP {resp.status_code}",
                })
        except Exception as exc:
            health_rows.append({
                "source_id": sid,
                "status": "FAILED",
                "last_collected_at": collected_at,
                "articles_fetched": 0,
                "error_message": str(exc)[:140],
            })

    return articles, health_rows
