"""Tests for Telegram Mobile Notifier and GitHub Actions Workflow configuration."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd

from stage3_decision.alpha_hunter import AlphaHuntCandidate
from utils.telegram_notifier import (
    build_and_send_from_saved_state,
    format_telegram_briefing_html,
    send_telegram_alert,
)

ROOT = Path(__file__).resolve().parent.parent


def test_telegram_formatter_escapes_html_and_adds_greyoak_links():
    briefing = {
        "briefing_date": "2026-12-17",
        "macro_regime": {
            "regime_label": "SELECTIVE / MIXED",
            "regime_gate_status": "SELECTIVE",
            "session_type": "post_close",
        },
        "flows": {"cash_trade_date": "16-Dec-2026", "fii_net_cr": 1984.41, "dii_net_cr": -426.36},
    }
    hunts = [
        AlphaHuntCandidate(
            rank=1,
            symbol="ARE&M",
            greyoak_url="https://greyoakcapital.com/stocks/ARE&M",
            hunt_archetype="Coiled Spring",
            conviction_tier="HIGH CONVICTION HUNT",
            cap_tier="MID",
            sector="Auto",
            price=1200.0,
            ret_1d_pct=2.4,
            ret_5d_pct=4.5,
            rvol_1d=2.3,
            delivery_pct=62.0,
            rs_nifty_5d=3.1,
            dist_200dma_pct=3.5,
            rr_ratio=2.1,
            why_hunt_today="RVOL 2.3x & Delivery > 60%",
            asymmetric_edge="R:R 2.1:1",
            what_could_go_wrong="Selective market",
            source_origin="IBI Footprint",
        )
    ]
    df = pd.DataFrame(
        [
            {"Stock": "DATAPATTNS", "Signal_Classification": "EARLY ACCUMULATION"},
            {"Stock": "BEL", "Signal_Classification": "CONFIRMED MOMENTUM"},
        ]
    )
    msg = format_telegram_briefing_html(
        briefing_data=briefing,
        decisions_df=df,
        hunts=hunts,
        dashboard_url="https://example.streamlit.app",
    )
    assert len(msg) <= 4096
    assert "ARE&amp;M" in msg
    assert "https://www.screener.in/company/DATAPATTNS/consolidated/" in msg
    assert "https://gocharting.com/terminal?ticker=NSE:ARE%26M" in msg
    assert "https://www.nseindia.com/get-quotes/equity?symbol=ARE%26M" in msg
    assert "https://example.streamlit.app" in msg


def test_send_telegram_alert_handles_missing_credentials_safely(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    res = send_telegram_alert("<b>test</b>")
    assert res["sent"] is False
    assert "Missing" in res["reason"]


def test_send_telegram_alert_posts_message_and_document(tmp_path):
    doc = tmp_path / "latest_ibi_briefing.md"
    doc.write_text("# Briefing", encoding="utf-8")

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    with patch("utils.telegram_notifier.requests.post", return_value=mock_resp) as post_mock:
        res = send_telegram_alert(
            "<b>IBI</b>",
            bot_token="123:ABC",
            chat_id="999",
            attachment_path=doc,
        )
    assert res["sent"] is True
    assert res["message_ok"] is True
    assert res["document_ok"] is True
    assert post_mock.call_count == 2


def test_dry_run_from_saved_state_and_workflow_files_exist():
    dry = build_and_send_from_saved_state(enable_live_greyoak=False, dry_run=True)
    assert dry["dry_run"] is True
    assert len(dry["preview"]) > 50

    req_txt = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "beautifulsoup4" in req_txt
    assert "yfinance" in req_txt

    wf_path = ROOT / ".github" / "workflows" / "daily_ibi_briefing.yml"
    assert wf_path.exists()
    wf_txt = wf_path.read_text(encoding="utf-8")
    assert 'cron: "20 3 * * 1-5"' in wf_txt
    assert 'cron: "0 9 * * 1-5"' in wf_txt
    assert 'cron: "25 10 * * 1-5"' in wf_txt
    assert "TELEGRAM_BOT_TOKEN" in wf_txt
    assert "TELEGRAM_CHAT_ID" in wf_txt
    assert "latest_ibi_briefing.html" in wf_txt


def test_telegram_sends_html_briefing_with_text_html_mime(tmp_path, monkeypatch):
    html_doc = tmp_path / "latest_ibi_briefing.html"
    html_doc.write_text("<!DOCTYPE html><html><body>OK</body></html>", encoding="utf-8")

    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    with patch("utils.telegram_notifier.requests.post", return_value=mock_resp) as post_mock:
        res = send_telegram_alert(
            "<b>IBI</b>",
            bot_token="123:ABC",
            chat_id="999",
            attachment_path=html_doc,
        )
    assert res["document_ok"] is True
    assert res["attachment_name"] == "latest_ibi_briefing.html"
    doc_call_files = post_mock.call_args_list[1].kwargs["files"]
    assert doc_call_files["document"][0] == "latest_ibi_briefing.html"
    assert doc_call_files["document"][2] == "text/html"

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:ABC")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "999")
    monkeypatch.setattr("utils.telegram_notifier.LATEST_IBI_HTML", html_doc)
    with patch("utils.telegram_notifier.requests.post", return_value=mock_resp) as post_mock2:
        res2 = build_and_send_from_saved_state(enable_live_greyoak=False, attach_briefing=True, dry_run=False)
    assert res2["document_ok"] is True
    assert res2["attachment_name"] == "latest_ibi_briefing.html"
    assert post_mock2.call_args_list[1].kwargs["files"]["document"][0] == "latest_ibi_briefing.html"
