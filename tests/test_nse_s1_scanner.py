"""Tests for Primary S1 NSE Full-Market Unusual Volume & Delivery Scanner."""

from __future__ import annotations

from stage1_discovery.nse_unusual_scanner import (
    nse_quote_url,
    parse_bhavcopy_eq_rows,
    scan_nse_s1_unusual_volume,
    screener_url,
    tradingview_url,
)
from stage3_decision.alpha_hunter import hunt_best_daily_stocks


def _csv_day(dt_lbl: str, rows: list[tuple]) -> str:
    hdr = "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n"
    lines = [hdr]
    for sym, srs, prev_c, op, hi, lo, cl, qty, turn_lacs, d_qty, d_per in rows:
        lines.append(
            f"{sym}, {srs}, {dt_lbl}, {prev_c}, {op}, {hi}, {lo}, {cl}, {cl}, {cl}, {qty}, {turn_lacs}, 500, {d_qty}, {d_per}\n"
        )
    return "".join(lines)


def test_nse_s1_bhavcopy_scanner_computes_rvol_delivery_and_filters_traps():
    day_prev = _csv_day(
        "17-Dec-2026",
        [
            ("CIPLA", "EQ", 1500, 1500, 1520, 1490, 1510, 1000000, 15100.0, 450000, 45.0),
            ("PENNY", "EQ", 18, 18, 19, 17.5, 18.5, 100000, 18.5, 40000, 40.0),
            ("T2TCO", "BE", 200, 200, 205, 198, 202, 50000, 101.0, "-", "-"),
        ],
    )
    day_curr = _csv_day(
        "18-Dec-2026",
        [
            ("CIPLA", "EQ", 1510, 1515, 1590, 1510, 1580, 3500000, 55300.0, 2100000, 60.0),
            ("PENNY", "EQ", 18.5, 18.5, 20.0, 18.5, 19.8, 300000, 59.4, 150000, 50.0),
            ("T2TCO", "BE", 202, 202, 212, 200, 210, 150000, 315.0, "-", "-"),
        ],
    )
    sessions = [
        ("2026-12-18", parse_bhavcopy_eq_rows(day_curr, "2026-12-18")),
        ("2026-12-17", parse_bhavcopy_eq_rows(day_prev, "2026-12-17")),
    ]
    res = scan_nse_s1_unusual_volume(sessions=sessions, min_rvol=1.8)
    by_sym = {x.symbol: x for x in res["items"]}

    assert "CIPLA" in by_sym
    c = by_sym["CIPLA"]
    assert c.is_quality_eligible is True
    assert c.rvol == 3.5
    assert c.delivery_pct == 60.0
    assert c.delivery_dev_pp == 15.0
    assert c.turnover_cr == 553.0
    assert c.screener_url == screener_url("CIPLA")
    assert c.tradingview_url == tradingview_url("CIPLA")
    assert c.nse_url == nse_quote_url("CIPLA")

    # PENNY (< Rs 50 & < Rs 2 Cr) and T2TCO (BE) must be flagged excluded
    assert by_sym["PENNY"].is_quality_eligible is False
    assert by_sym["T2TCO"].is_quality_eligible is False

    # Alpha Hunter picks CIPLA via NSE S1 Bhavcopy
    hunts = hunt_best_daily_stocks(footprints=[], nse_s1_items=res["items"])
    assert [h.symbol for h in hunts] == ["CIPLA"]
    assert "NSE S1 Bhavcopy" in hunts[0].source_origin
