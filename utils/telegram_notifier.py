"""Telegram Mobile Alert & IBI Briefing Notifier (PC-Independent Cloud Delivery).

Reads TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, and optional STREAMLIT_APP_URL from
environment variables / GitHub Secrets — never hardcoded.
"""

from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
import requests

from config.settings import BASE_DIR, BRIEFING_JSON_PATH, DATA_DIR
from stage1_discovery.greyoak_movers import (
    GREYOAK_UNUSUAL_URL,
    fetch_greyoak_unusual_volume,
)
from stage1_discovery.nse_unusual_scanner import (
    gocharting_url,
    nse_quote_url,
    scan_nse_s1_unusual_volume,
    screener_url,
)
from stage3_decision.alpha_hunter import AlphaHuntCandidate, hunt_best_daily_stocks
from stage3_decision.tve_framework import get_current_session_window_guidance

DECISIONS_CSV = DATA_DIR / "common_sense_decisions.csv"
LATEST_IBI_HTML = DATA_DIR / "latest_ibi_briefing.html"
LATEST_IBI_MD = DATA_DIR / "latest_ibi_briefing.md"
LATEST_IBI_PDF = DATA_DIR / "latest_ibi_briefing.pdf"
TELEGRAM_API_BASE = "https://api.telegram.org/bot{token}/{method}"


def _load_local_env(env_path: Optional[Path] = None) -> None:
    """Load key=value pairs from local .env without overriding existing environment variables."""
    target = env_path or (BASE_DIR / ".env")
    if not target.exists():
        return
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""), quote=True)


def _sym_anchor(symbol: str, with_links: bool = False) -> str:
    clean = symbol.strip().upper()
    sc = screener_url(clean)
    if not with_links:
        return f'<a href="{sc}">{_esc(clean)}</a>'
    gc = gocharting_url(clean)
    ns = nse_quote_url(clean)
    return f'<a href="{sc}">{_esc(clean)}</a> (<a href="{gc}">GoChart</a> · <a href="{ns}">NSE</a>)'


def format_telegram_briefing_html(
    briefing_data: Dict[str, Any],
    decisions_df: Optional[pd.DataFrame] = None,
    hunts: Optional[List[AlphaHuntCandidate]] = None,
    dashboard_url: Optional[str] = None,
    max_chars: int = 3900,
) -> str:
    """Format a mobile-friendly HTML Telegram alert for Samsung S25 Ultra reading."""
    mr = briefing_data.get("macro_regime") or {}
    fl = briefing_data.get("flows") or {}
    footprints = briefing_data.get("footprints") or []
    df = decisions_df if decisions_df is not None else pd.DataFrame()

    b_date = _esc(briefing_data.get("briefing_date") or mr.get("latest_nse_trade_date") or "N/A")
    regime_lbl = _esc(mr.get("regime_label", "NOT RUN"))
    gate_lbl = _esc(mr.get("regime_gate_status", "N/A"))
    session_lbl = _esc(mr.get("session_type", "auto"))

    lines: List[str] = [
        f"<b>🧠 Common Sense Strategy × IBI — {b_date}</b>",
        f"<b>Regime:</b> <code>{regime_lbl}</code> | <b>Gate:</b> <code>{gate_lbl}</code> | <i>{session_lbl}</i>",
        f"<i>{_esc(get_current_session_window_guidance())}</i>",
    ]

    fii_net = fl.get("fii_net_cr")
    dii_net = fl.get("dii_net_cr")
    if fii_net is not None or dii_net is not None:
        fii_s = f"{float(fii_net):+,.1f}" if fii_net is not None else "N/A"
        dii_s = f"{float(dii_net):+,.1f}" if dii_net is not None else "N/A"
        lines.append(
            f"<b>Flows ({_esc(fl.get('cash_trade_date', 'Latest'))}):</b> FII {fii_s} Cr | DII {dii_s} Cr"
        )

    if hunts:
        lines.append("")
        lines.append("<b>🎯 Today's Alpha Hunt (Tap → Screener / GoChart / NSE):</b>")
        for h in hunts[:6]:
            r1 = f"{h.ret_1d_pct:+.2f}%" if h.ret_1d_pct is not None else "N/A"
            rv = f"{h.rvol_1d:.1f}x" if h.rvol_1d is not None else "N/A"
            dl = f" | Deliv {h.delivery_pct:.0f}%" if h.delivery_pct is not None else ""
            lines.append(
                f"{h.rank}. {_sym_anchor(h.symbol, with_links=True)} ({_esc(h.cap_tier)}) — "
                f"<b>{r1}</b> | RVOL {rv}{dl}\n"
                f"   <i>{_esc(h.hunt_archetype)}</i>: {_esc(h.why_hunt_today[:110])}"
            )

    if not df.empty and "Signal_Classification" in df.columns:
        early = df[df["Signal_Classification"].isin(["EARLY ACCUMULATION", "POSSIBLE ABSORPTION", "PRE-CATALYST WATCH"])]["Stock"].tolist()
        conf = df[df["Signal_Classification"] == "CONFIRMED MOMENTUM"]["Stock"].tolist()
        dist = df[df["Signal_Classification"] == "DISTRIBUTION WARNING"]["Stock"].tolist()
        lines.append("")
        lines.append("<b>📊 IBI Priority Buckets:</b>")
        lines.append("• <b>Early/Absorption/Watch:</b> " + (", ".join(_sym_anchor(s) for s in early[:8]) or "None"))
        lines.append("• <b>Confirmed Momentum:</b> " + (", ".join(_sym_anchor(s) for s in conf[:6]) or "None"))
        if dist:
            lines.append("• <b>Distribution Warnings:</b> " + ", ".join(_sym_anchor(s) for s in dist[:6]))
    elif footprints:
        top_fp = [fp.get("symbol") for fp in footprints if fp.get("classification") in ("EARLY ACCUMULATION", "POSSIBLE ABSORPTION")][:8]
        if top_fp:
            lines.append("")
            lines.append("<b>📊 Early/Absorption:</b> " + ", ".join(_sym_anchor(str(s)) for s in top_fp))

    lines.append("")
    lines.append(f'🔥 <a href="{GREYOAK_UNUSUAL_URL}">Open NSE Unusual Volume (GreyOak)</a>')
    if dashboard_url:
        lines.append(f'📱 <a href="{_esc(dashboard_url)}">Open Interactive Dashboard</a>')
    lines.append("<i>Research & paper-first only. Places no automatic orders.</i>")

    msg = "\n".join(lines)
    if len(msg) > max_chars:
        msg = msg[: max_chars - 24].rsplit("\n", 1)[0] + "\n<i>…(see attached .md)</i>"
    return msg


def send_telegram_alert(
    message_html: str,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
    attachment_path: Optional[Path] = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    """Send HTML message and optional .md briefing file via Telegram Bot API."""
    token = (bot_token if bot_token is not None else os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    cid = (chat_id if chat_id is not None else os.getenv("TELEGRAM_CHAT_ID", "")).strip()

    if not token or not cid:
        return {
            "sent": False,
            "reason": "Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID environment variable",
        }

    resp = requests.post(
        TELEGRAM_API_BASE.format(token=token, method="sendMessage"),
        json={
            "chat_id": cid,
            "text": message_html,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    result: Dict[str, Any] = {"sent": True, "message_ok": True, "document_ok": False}

    if attachment_path and attachment_path.exists():
        suf = attachment_path.suffix.lower()
        if suf == ".html":
            mime_type = "text/html"
            cap = "Interactive Common Sense IBI Briefing (HTML — open in browser)"
        elif suf == ".pdf":
            mime_type = "application/pdf"
            cap = "6-Step IBI Integrated Briefing (PDF)"
        else:
            mime_type = "text/markdown"
            cap = "6-Step IBI Integrated Briefing (MD)"
        with attachment_path.open("rb") as fh:
            doc_resp = requests.post(
                TELEGRAM_API_BASE.format(token=token, method="sendDocument"),
                data={"chat_id": cid, "caption": cap},
                files={"document": (attachment_path.name, fh, mime_type)},
                timeout=timeout,
            )
            doc_resp.raise_for_status()
            result["document_ok"] = True
            result["attachment_name"] = attachment_path.name

    return result


def build_and_send_from_saved_state(
    enable_live_greyoak: bool = True,
    attach_briefing: bool = True,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Load latest_briefing.json + decisions CSV + Primary NSE S1 Unusual Volume (GreyOak backup) and push."""
    _load_local_env()
    briefing_data = (
        json.loads(BRIEFING_JSON_PATH.read_text(encoding="utf-8"))
        if BRIEFING_JSON_PATH.exists()
        else {}
    )
    decisions_df = pd.read_csv(DECISIONS_CSV) if DECISIONS_CSV.exists() else pd.DataFrame()

    # Primary S1: NSE Official Full Bhavcopy Unusual Volume + Delivery
    s1_payload = scan_nse_s1_unusual_volume(enable_live=enable_live_greyoak)
    s1_items = s1_payload.get("items") or []
    # Secondary backup: GreyOak Unusual Volume only when S1 NSE bhavcopies unavailable (e.g. cloud IP block)
    go_payload = fetch_greyoak_unusual_volume(enable_live=enable_live_greyoak) if not s1_items else {"items": []}

    mr = briefing_data.get("macro_regime") or {}
    nifty_bm = next((b for b in mr.get("benchmarks", []) if b.get("name") == "NIFTY 50"), {})
    hunts = hunt_best_daily_stocks(
        footprints=briefing_data.get("footprints") or [],
        decisions_df=decisions_df,
        greyoak_items=go_payload.get("items") or [],
        nse_s1_items=s1_items,
        nifty_1d_pct=nifty_bm.get("change_1d_pct"),
    )
    dashboard_url = os.getenv("STREAMLIT_APP_URL", "").strip() or None
    msg = format_telegram_briefing_html(
        briefing_data=briefing_data,
        decisions_df=decisions_df,
        hunts=hunts,
        dashboard_url=dashboard_url,
    )

    if dry_run:
        return {"sent": False, "dry_run": True, "preview": msg, "hunt_count": len(hunts)}

    att: Optional[Path] = None
    if attach_briefing:
        if BRIEFING_JSON_PATH.exists():
            try:
                from reports.ibi_html import write_ibi_briefing_html

                write_ibi_briefing_html(
                    briefing_data=briefing_data,
                    decisions_df=decisions_df,
                    out_path=LATEST_IBI_HTML,
                    nse_s1_items=s1_items,
                )
            except Exception as exc:
                print(f"[telegram_notifier] HTML briefing generation fallback: {exc}")
        if LATEST_IBI_MD.exists() and not LATEST_IBI_HTML.exists():
            try:
                from reports.ibi_pdf import write_ibi_briefing_pdf

                write_ibi_briefing_pdf(LATEST_IBI_MD.read_text(encoding="utf-8"), LATEST_IBI_PDF)
            except Exception:
                pass
        att = (
            LATEST_IBI_HTML
            if LATEST_IBI_HTML.exists()
            else (LATEST_IBI_PDF if LATEST_IBI_PDF.exists() else (LATEST_IBI_MD if LATEST_IBI_MD.exists() else None))
        )
    out = send_telegram_alert(msg, attachment_path=att)
    out["hunt_count"] = len(hunts)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Send Common Sense IBI Briefing & Alpha Hunt to Telegram")
    parser.add_argument("--no-live-greyoak", action="store_true", help="Use cached GreyOak unusual volume only.")
    parser.add_argument("--no-attach", action="store_true", help="Do not attach latest_ibi_briefing.md.")
    parser.add_argument("--dry-run", action="store_true", help="Print formatted Telegram message without sending.")
    args = parser.parse_args()

    res = build_and_send_from_saved_state(
        enable_live_greyoak=not args.no_live_greyoak,
        attach_briefing=not args.no_attach,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print(res["preview"])
    else:
        print(json.dumps({k: v for k, v in res.items() if k != "preview"}, indent=2))


if __name__ == "__main__":
    main()
