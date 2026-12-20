"""GreyOak Capital-inspired UI styling, Market Movers Filter Engine & Quick Research Card.

Design tokens derived from greyoakcapital.com:
- Fonts: Inter (UI), DM Serif Display (editorial titles), JetBrains Mono (tabular numerals)
- Light/Dark surfaces: Slate (#f8fafc / #0f172b), Emerald (#00bb7f), Amber (#f99c00), Red (#e40014), Indigo/Blue (#1447e6)
- Pure presentation + interactive filtering layer; never alters Stage 1/2/3 trading logic.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from stage1_discovery.greyoak_movers import GREYOAK_UNUSUAL_URL, greyoak_stock_url
from stage1_discovery.nse_unusual_scanner import (
    gocharting_url,
    nse_quote_url,
    screener_url,
    tradingview_url,
)
from stage3_decision.tve_framework import assess_tve_for_stock


def greyoak_link_column(label: str = "GreyOak") -> Any:
    """Return a Streamlit LinkColumn rendering https://greyoakcapital.com/stocks/<SYM> as <SYM>."""
    return st.column_config.LinkColumn(
        label,
        help="Open stock details on GreyOak Capital",
        display_text=r"https://greyoakcapital\.com/stocks/(.+)",
    )


def research_link_columns() -> Dict[str, Any]:
    """Return Streamlit LinkColumn configurations for Screener, GoCharting, NSE, and GreyOak."""
    return {
        "Screener": st.column_config.LinkColumn(
            "Screener",
            help="Fundamentals, ROCE & Quarterly Shareholding on Screener.in",
            display_text=r"https://www\.screener\.in/company/([^/]+)/.*",
        ),
        "Chart": st.column_config.LinkColumn(
            "GoChart",
            help="Interactive Pivot & Support/Resistance chart on GoCharting",
            display_text="GoChart ↗",
        ),
        "NSE": st.column_config.LinkColumn(
            "NSE",
            help="Official NSE quote, delivery & corporate filings",
            display_text="NSE ↗",
        ),
        "GreyOak": greyoak_link_column("GreyOak"),
    }


def attach_research_links(df: pd.DataFrame, symbol_col: str = "symbol") -> pd.DataFrame:
    """Attach Screener, GoCharting Chart, and NSE Official hyperlink columns."""
    if df.empty or symbol_col not in df.columns:
        return df
    out = df.copy()
    syms = out[symbol_col].astype(str)
    if "Screener" not in out.columns:
        out.insert(1, "Screener", syms.map(screener_url))
    if "Chart" not in out.columns:
        out.insert(2, "Chart", syms.map(gocharting_url))
    if "NSE" not in out.columns:
        out.insert(3, "NSE", syms.map(nse_quote_url))
    return out


def attach_greyoak_links(df: pd.DataFrame, symbol_col: str = "symbol") -> pd.DataFrame:
    """Add a GreyOak hyperlink column next to symbol_col without mutating the source dataframe."""
    if df.empty or symbol_col not in df.columns:
        return df
    out = df.copy()
    links = out[symbol_col].astype(str).map(greyoak_stock_url)
    if "GreyOak" not in out.columns:
        out.insert(1, "GreyOak", links)
    else:
        out["GreyOak"] = links
    return out


def inject_greyoak_css(theme: str = "Light") -> None:
    """Inject GreyOak-inspired typography, card surfaces, pill badges, and tabular numerals."""
    is_dark = theme.lower() == "dark"
    bg = "#0b1120" if is_dark else "#f8fafc"
    surface = "#111827" if is_dark else "#ffffff"
    surface_alt = "#1e293b" if is_dark else "#f1f5f9"
    border = "#1e293b" if is_dark else "#e2e8f0"
    ink = "#f1f5f9" if is_dark else "#0f172b"
    muted = "#94a3b8" if is_dark else "#62748e"
    emerald = "#00d294" if is_dark else "#009767"
    emerald_bg = "rgba(0, 210, 148, 0.14)" if is_dark else "#ecfdf5"
    amber = "#fcbb00" if is_dark else "#dd7400"
    amber_bg = "rgba(252, 187, 0, 0.14)" if is_dark else "#fffbeb"
    red = "#ff667f" if is_dark else "#e40014"
    red_bg = "rgba(255, 35, 87, 0.14)" if is_dark else "#fef2f2"
    blue = "#54a2ff" if is_dark else "#1447e6"

    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=DM+Serif+Display&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

        .stApp {{
            background-color: {bg};
            color: {ink};
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
        }}
        h1, .go-editorial {{
            font-family: 'DM Serif Display', Georgia, serif !important;
            letter-spacing: -0.02em;
            color: {ink};
        }}
        h2, h3, h4 {{
            font-family: 'Inter', sans-serif !important;
            font-weight: 600;
            color: {ink};
        }}
        div[data-testid="stMetric"] {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 12px;
            padding: 14px 16px;
            box-shadow: 0 1px 3px rgba(15, 23, 43, 0.05);
        }}
        div[data-testid="stMetricValue"] {{
            font-family: 'JetBrains Mono', monospace !important;
            font-size: 1.45rem !important;
            font-weight: 600;
            color: {ink};
        }}
        div[data-testid="stMetricLabel"] {{
            color: {muted};
            font-size: 0.80rem;
            font-weight: 500;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }}
        .go-topbar {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
            padding: 13px 18px;
            background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
            color: #f8fafc;
            border: 1px solid #1e293b;
            border-bottom: 3px solid #2563eb;
            border-radius: 12px;
            margin-bottom: 12px;
        }}
        .go-topbar .go-muted {{
            color: #cbd5e1;
        }}
        .go-brand-tag {{
            font-size: 0.78rem;
            font-weight: 600;
            color: #ffffff;
            background: #1e40af;
            padding: 4px 10px;
            border-radius: 999px;
            border: 1px solid #3b82f6;
        }}
        .go-card {{
            background: {surface};
            border: 1px solid {border};
            border-radius: 12px;
            padding: 16px 18px;
            margin-bottom: 12px;
        }}
        .ibi-sec-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(128px, 1fr));
            gap: 8px;
            margin: 6px 0 12px 0;
        }}
        .ibi-sec-tile {{
            border-radius: 8px;
            padding: 8px 10px;
            border: 1px solid {border};
        }}
        .ibi-sec-bull2 {{ background: #ecfdf5; border-color: #a7f3d0; color: #065f46; }}
        .ibi-sec-bull1 {{ background: #f0fdf4; border-color: #bbf7d0; color: #166534; }}
        .ibi-sec-flat  {{ background: {surface_alt}; border-color: {border}; color: {ink}; }}
        .ibi-sec-bear1 {{ background: #fff7ed; border-color: #fed7aa; color: #9a3412; }}
        .ibi-sec-bear2 {{ background: #fef2f2; border-color: #fecaca; color: #991b1b; }}
        .ibi-p5grid {{
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: 10px;
            margin: 8px 0 14px 0;
        }}
        @media (max-width: 1180px) {{ .ibi-p5grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
        @media (max-width: 680px)  {{ .ibi-p5grid {{ grid-template-columns: 1fr; }} }}
        .ibi-pcard {{
            background: {surface};
            border: 1px solid {border};
            border-top: 3px solid #2563eb;
            border-radius: 10px;
            padding: 10px 12px;
            display: flex;
            flex-direction: column;
            gap: 4px;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        }}
        .ibi-bar-row {{
            display: grid;
            grid-template-columns: 105px 1fr 110px;
            gap: 8px;
            align-items: center;
            font-size: 12px;
            margin-bottom: 6px;
        }}
        .ibi-bar-track {{
            background: {surface_alt};
            height: 9px;
            border-radius: 999px;
            overflow: hidden;
        }}
        .ibi-bar-fill {{ height: 100%; border-radius: 999px; }}
        .go-pill {{
            display: inline-block;
            padding: 3px 10px;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 600;
            font-family: 'JetBrains Mono', monospace;
            margin-right: 6px;
        }}
        .go-pill-green {{ background: {emerald_bg}; color: {emerald}; }}
        .go-pill-amber {{ background: {amber_bg}; color: {amber}; }}
        .go-pill-red {{ background: {red_bg}; color: {red}; }}
        .go-pill-slate {{ background: {surface_alt}; color: {ink}; border: 1px solid {border}; }}
        .go-mono {{ font-family: 'JetBrains Mono', monospace; }}
        .go-muted {{ color: {muted}; font-size: 0.85rem; }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def pill_tone_for_classification(cls_name: str) -> str:
    up = (cls_name or "").upper()
    if any(k in up for k in ("EARLY ACCUMULATION", "CONFIRMED MOMENTUM", "BROAD RISK-ON", "BUY", "OPEN")):
        return "go-pill-green"
    if any(k in up for k in ("DISTRIBUTION", "SHOCK", "RISK-OFF", "AVOID", "SUSPENDED", "FADING")):
        return "go-pill-red"
    if any(k in up for k in ("ABSORPTION", "WATCH", "SELECTIVE", "LATE", "WAIT")):
        return "go-pill-amber"
    return "go-pill-slate"


MOVER_MODES: List[str] = [
    "All IBI Signals",
    "Early Accumulation",
    "Possible Absorption",
    "Pre-Catalyst Watch",
    "Confirmed Momentum",
    "Unusual Volume (2x+)",
    "Top Gainers",
    "Top Losers",
    "Gap Up (>1%)",
    "Price + Volume Surge",
    "20D Resistance Watch",
    "Distribution Warning",
]


def compute_mover_counts(fp_df: pd.DataFrame) -> Dict[str, int]:
    """Compute live instrument counts for every GreyOak-style mover mode."""
    if fp_df.empty:
        return {m: 0 for m in MOVER_MODES}

    def _col(name: str, default: float = 0.0) -> pd.Series:
        if name in fp_df.columns:
            return pd.to_numeric(fp_df[name], errors="coerce").fillna(default)
        return pd.Series(default, index=fp_df.index)

    r1 = _col("ret_1d_pct")
    vr = _col("vol_ratio_1d")
    gp = _col("gap_pct")
    px = _col("latest_price")
    res20 = _col("resistance_20d")
    cls = fp_df["classification"].astype(str) if "classification" in fp_df.columns else pd.Series("", index=fp_df.index)

    return {
        "All IBI Signals": int(len(fp_df)),
        "Early Accumulation": int((cls == "EARLY ACCUMULATION").sum()),
        "Possible Absorption": int((cls == "POSSIBLE ABSORPTION").sum()),
        "Pre-Catalyst Watch": int((cls == "PRE-CATALYST WATCH").sum()),
        "Confirmed Momentum": int((cls == "CONFIRMED MOMENTUM").sum()),
        "Unusual Volume (2x+)": int((vr >= 2.0).sum()),
        "Top Gainers": int((r1 > 0).sum()),
        "Top Losers": int((r1 < 0).sum()),
        "Gap Up (>1%)": int((gp >= 1.0).sum()),
        "Price + Volume Surge": int(((r1 >= 1.5) & (vr >= 1.5)).sum()),
        "20D Resistance Watch": int(((res20 > 0) & (px >= res20 * 0.985)).sum()),
        "Distribution Warning": int((cls == "DISTRIBUTION WARNING").sum()),
    }


def filter_movers_dataframe(
    fp_df: pd.DataFrame,
    mode: str = "All IBI Signals",
    period: str = "1D",
    universe: str = "All stocks",
    sector: str = "All sectors",
) -> pd.DataFrame:
    """Apply GreyOak Market Movers mode, period sorting, universe, and sector filters."""
    if fp_df.empty:
        return fp_df

    df = fp_df.copy()

    # Universe pill filter
    if universe == "Large caps" and "cap_tier" in df.columns:
        df = df[df["cap_tier"] == "LARGE"]
    elif universe == "Mid caps" and "cap_tier" in df.columns:
        df = df[df["cap_tier"] == "MID"]
    elif universe == "Small caps" and "cap_tier" in df.columns:
        df = df[df["cap_tier"] == "SMALL"]

    if sector != "All sectors" and "sector_name" in df.columns:
        df = df[df["sector_name"] == sector]

    if df.empty:
        return df

    ret_col = {"1D": "ret_1d_pct", "3D": "ret_3d_pct", "5D": "ret_5d_pct", "10D": "ret_10d_pct"}.get(period, "ret_1d_pct")
    if ret_col not in df.columns:
        ret_col = "ret_1d_pct"

    r_sel = pd.to_numeric(df[ret_col], errors="coerce") if ret_col in df.columns else pd.Series(0.0, index=df.index)
    r1 = pd.to_numeric(df.get("ret_1d_pct"), errors="coerce")
    vr = pd.to_numeric(df.get("vol_ratio_1d"), errors="coerce")
    gp = pd.to_numeric(df.get("gap_pct"), errors="coerce")
    px = pd.to_numeric(df.get("latest_price"), errors="coerce")
    res20 = pd.to_numeric(df.get("resistance_20d"), errors="coerce")
    cls = df["classification"].astype(str) if "classification" in df.columns else pd.Series("", index=df.index)

    if mode == "Early Accumulation":
        df = df[cls == "EARLY ACCUMULATION"]
    elif mode == "Possible Absorption":
        df = df[cls == "POSSIBLE ABSORPTION"]
    elif mode == "Pre-Catalyst Watch":
        df = df[cls == "PRE-CATALYST WATCH"]
    elif mode == "Confirmed Momentum":
        df = df[cls == "CONFIRMED MOMENTUM"]
    elif mode == "Unusual Volume (2x+)":
        df = df[vr >= 2.0].sort_values(by="vol_ratio_1d", ascending=False, na_position="last")
    elif mode == "Top Gainers":
        df = df[r_sel > 0].assign(_sort=r_sel[r_sel > 0]).sort_values(by="_sort", ascending=False).drop(columns=["_sort"])
    elif mode == "Top Losers":
        df = df[r_sel < 0].assign(_sort=r_sel[r_sel < 0]).sort_values(by="_sort", ascending=True).drop(columns=["_sort"])
    elif mode == "Gap Up (>1%)":
        df = df[gp >= 1.0].sort_values(by="gap_pct", ascending=False, na_position="last")
    elif mode == "Price + Volume Surge":
        df = df[(r1 >= 1.5) & (vr >= 1.5)].sort_values(by="vol_ratio_1d", ascending=False, na_position="last")
    elif mode == "20D Resistance Watch":
        df = df[(res20 > 0) & (px >= res20 * 0.985)]
    elif mode == "Distribution Warning":
        df = df[cls == "DISTRIBUTION WARNING"]
    else:
        df = df.sort_values(by="vol_ratio_1d", ascending=False, na_position="last")

    return df.reset_index(drop=True)


def columns_for_view(fp_df: pd.DataFrame, view: str = "Overview") -> List[str]:
    """Return modular GreyOak table columns for Overview / Performance / Activity / Technical views."""
    mapping = {
        "Overview": [
            "symbol", "cap_tier", "sector_name", "latest_price", "ret_1d_pct",
            "vol_ratio_1d", "delivery_pct", "rs_nifty_5d", "classification", "evidence_quality",
        ],
        "Performance": [
            "symbol", "cap_tier", "latest_price", "ret_1d_pct", "ret_3d_pct",
            "ret_5d_pct", "ret_10d_pct", "rs_nifty_5d", "rs_sector_5d", "classification",
        ],
        "Activity & Delivery": [
            "symbol", "vol_ratio_1d", "vol_ratio_3d", "vol_ratio_5d", "turnover_1d_cr",
            "delivery_pct", "delivery_baseline_pct", "delivery_qty_ratio", "up_down_vol_ratio_5d",
            "close_location_in_range", "absorption_hypothesis",
        ],
        "Technical & 200 DMA": [
            "symbol", "latest_price", "dist_200dma_pct", "gap_pct", "support_20d",
            "resistance_20d", "fno_oi_buildup", "disclosed_deal_note", "earliest_signal_date", "classification",
        ],
    }
    cols = mapping.get(view, mapping["Overview"])
    avail = [c for c in cols if c in fp_df.columns]
    for extra in ("NSE", "Chart", "Screener"):
        if extra in fp_df.columns and extra not in avail:
            avail.insert(1, extra)
    if "GreyOak" in fp_df.columns and "GreyOak" not in avail:
        avail.append("GreyOak")
    return avail


def compute_floor_pivots(ohlcv_df: pd.DataFrame, pivot_tf: str = "Weekly") -> List[Dict[str, Any]]:
    """Compute stepped Standard Floor Pivot levels (P, R1..R3, S1..S3) per Weekly or Daily bucket."""
    if ohlcv_df is None or len(ohlcv_df) < 2:
        return []
    df = ohlcv_df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df = df.sort_index()

    if pivot_tf.lower().startswith("week"):
        periods = df.index.to_period("W-FRI")
    else:
        periods = df.index.to_period("D")

    df["_period"] = periods
    grouped = (
        df.groupby("_period", sort=True)
        .agg(
            start_dt=("Open", lambda s: s.index[0]),
            end_dt=("Close", lambda s: s.index[-1]),
            High=("High", "max"),
            Low=("Low", "min"),
            Close=("Close", "last"),
        )
        .reset_index()
    )
    if len(grouped) < 2:
        return []

    segments: List[Dict[str, Any]] = []
    for i in range(1, len(grouped)):
        prev = grouped.iloc[i - 1]
        cur = grouped.iloc[i]
        h = float(prev["High"])
        l = float(prev["Low"])
        c = float(prev["Close"])
        rng = h - l
        p = (h + l + c) / 3.0
        r1 = 2.0 * p - l
        s1 = 2.0 * p - h
        r2 = p + rng
        s2 = p - rng
        r3 = h + 2.0 * (p - l)
        s3 = l - 2.0 * (h - p)
        segments.append(
            {
                "x0": cur["start_dt"],
                "x1": cur["end_dt"],
                "P": round(p, 2),
                "R1": round(r1, 2),
                "R2": round(r2, 2),
                "R3": round(r3, 2),
                "S1": round(s1, 2),
                "S2": round(s2, 2),
                "S3": round(s3, 2),
            }
        )
    return segments


def build_gocharting_pivot_figure(
    symbol: str,
    ohlcv_df: pd.DataFrame,
    pivot_tf: str = "Weekly",
    lookback_bars: int = 45,
) -> go.Figure:
    """Build a clean GoCharting-style chart with stepped Magenta Pivot (P), Amber R1-R3/S1-S3, and Volume."""
    df = ohlcv_df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    tail = df.tail(lookback_bars)

    pivots = compute_floor_pivots(df, pivot_tf=pivot_tf)
    min_x = tail.index[0]
    vis_pivots = [seg for seg in pivots if seg["x1"] >= min_x]

    last = tail.iloc[-1]
    prev_c = float(tail["Close"].iloc[-2]) if len(tail) >= 2 else float(last["Open"])
    chg = float(last["Close"]) - prev_c
    chg_pct = (chg / prev_c * 100.0) if prev_c > 0 else 0.0
    vol_val = float(last["Volume"])
    vol_lbl = f"{vol_val / 1e5:.2f}L" if vol_val >= 1e5 else f"{vol_val:,.0f}"

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        row_heights=[0.78, 0.22],
        vertical_spacing=0.02,
    )

    fig.add_trace(
        go.Candlestick(
            x=tail.index,
            open=tail["Open"],
            high=tail["High"],
            low=tail["Low"],
            close=tail["Close"],
            name=symbol,
            increasing_line_color="#089981",
            increasing_fillcolor="#089981",
            decreasing_line_color="#f23645",
            decreasing_fillcolor="#f23645",
        ),
        row=1,
        col=1,
    )

    bar_colors = [
        "rgba(8, 153, 129, 0.40)" if float(c) >= float(o) else "rgba(242, 54, 69, 0.40)"
        for o, c in zip(tail["Open"], tail["Close"])
    ]
    fig.add_trace(
        go.Bar(x=tail.index, y=tail["Volume"], name="Volume", marker_color=bar_colors),
        row=2,
        col=1,
    )

    # Stepped horizontal Pivot (Magenta) and Support/Resistance (Amber) lines
    for seg in vis_pivots:
        x0 = max(seg["x0"], min_x)
        x1 = seg["x1"]
        # Central Pivot P in bold magenta
        fig.add_shape(
            type="line",
            x0=x0,
            x1=x1,
            y0=seg["P"],
            y1=seg["P"],
            line=dict(color="#e600e6", width=2.2),
            row=1,
            col=1,
        )
        for lvl in ("R1", "R2", "R3", "S1", "S2", "S3"):
            val = seg[lvl]
            fig.add_shape(
                type="line",
                x0=x0,
                x1=x1,
                y0=val,
                y1=val,
                line=dict(color="#d97706", width=1.1),
                row=1,
                col=1,
            )
            fig.add_annotation(
                x=x0,
                y=val,
                text=lvl,
                showarrow=False,
                xanchor="left",
                yanchor="bottom",
                font=dict(size=9, color="#b45309"),
                row=1,
                col=1,
            )

    # Current close dotted green reference line + right-axis price callouts
    cur_c = float(last["Close"])
    fig.add_hline(y=cur_c, line_dash="dot", line_color="#089981", line_width=1.2, row=1, col=1)
    if vis_pivots:
        cur_p = vis_pivots[-1]
        for lbl, val, bg in (
            (f"{cur_c:.2f}", cur_c, "#089981"),
            (f"P {cur_p['P']:.2f}", cur_p["P"], "#d946ef"),
            (f"R1 {cur_p['R1']:.2f}", cur_p["R1"], "#d97706"),
            (f"S1 {cur_p['S1']:.2f}", cur_p["S1"], "#b45309"),
        ):
            fig.add_annotation(
                x=1.0,
                xref="x domain",
                y=val,
                text=lbl,
                showarrow=False,
                xanchor="left",
                font=dict(size=10, color="#ffffff"),
                bgcolor=bg,
                borderpad=2,
                row=1,
                col=1,
            )

    title_txt = (
        f"<b>{symbol}</b> ({pivot_tf} Floor Pivots) &nbsp; "
        f"O:{float(last['Open']):.2f} H:{float(last['High']):.2f} L:{float(last['Low']):.2f} C:{cur_c:.2f} "
        f"V:{vol_lbl} ({chg:+.2f}, {chg_pct:+.2f}%)"
    )
    fig.update_layout(
        title=dict(text=title_txt, font=dict(size=12, color="#0f172b"), x=0.01),
        height=440,
        margin=dict(l=12, r=72, t=40, b=14),
        plot_bgcolor="#ffffff",
        paper_bgcolor="#ffffff",
        xaxis_rangeslider_visible=False,
        showlegend=False,
    )
    fig.update_xaxes(showgrid=True, gridcolor="#f1f5f9")
    fig.update_yaxes(side="right", showgrid=True, gridcolor="#f1f5f9")
    return fig


def render_quick_research_card(
    fp_row: Dict[str, Any],
    decision_row: Optional[Dict[str, Any]] = None,
    daily_df: Optional[pd.DataFrame] = None,
    session_bars: Optional[List[Any]] = None,
) -> None:
    """Render a GreyOak-style Quick Research Card for the selected NSE stock."""
    sym = str(fp_row.get("symbol", ""))
    cls_val = str(fp_row.get("classification", "INSUFFICIENT EVIDENCE"))
    tone = pill_tone_for_classification(cls_val)
    cap_tier = fp_row.get("cap_tier", "N/A")
    sector = fp_row.get("sector_name", "N/A")
    px = fp_row.get("latest_price")
    r1 = fp_row.get("ret_1d_pct")
    vr = fp_row.get("vol_ratio_1d")
    deliv = fp_row.get("delivery_pct")
    dma200 = fp_row.get("dist_200dma_pct")

    px_s = f"Rs {float(px):,.2f}" if px is not None and not pd.isna(px) else "N/A"
    r1_s = f"{float(r1):+.2f}%" if r1 is not None and not pd.isna(r1) else "N/A"
    vr_s = f"{float(vr):.2f}x" if vr is not None and not pd.isna(vr) else "N/A"
    del_s = f"{float(deliv):.1f}%" if deliv is not None and not pd.isna(deliv) else "Unavailable"
    dma_s = f"{float(dma200):+.1f}%" if dma200 is not None and not pd.isna(dma200) else "N/A"

    go_url = greyoak_stock_url(sym)
    sc_url = screener_url(sym)
    gc_url = gocharting_url(sym)
    tv_url = tradingview_url(sym)
    ns_url = nse_quote_url(sym)

    st.markdown(
        f"""
        <div class="go-card">
          <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
            <div>
              <a href="{gc_url}" target="_blank" style="font-size:1.25rem; font-weight:700; text-decoration:none; color:inherit;">{sym} ↗</a>
              <span class="go-pill go-pill-slate">{cap_tier}</span>
              <span class="go-pill go-pill-slate">{sector}</span>
              <span class="go-pill {tone}">{cls_val}</span>
              <a href="{gc_url}" target="_blank" class="go-brand-tag" style="text-decoration:none;">GoCharting ↗</a>
              <a href="{sc_url}" target="_blank" class="go-brand-tag" style="text-decoration:none;">Screener ↗</a>
              <a href="{ns_url}" target="_blank" class="go-brand-tag" style="text-decoration:none;">NSE Official ↗</a>
              <a href="{tv_url}" target="_blank" class="go-brand-tag" style="text-decoration:none;">TradingView ↗</a>
            </div>
            <div class="go-mono" style="font-size:1.1rem; font-weight:600;">
              {px_s} &nbsp;|&nbsp; 1D {r1_s} &nbsp;|&nbsp; RVOL {vr_s} &nbsp;|&nbsp; Deliv {del_s} &nbsp;|&nbsp; 200DMA {dma_s}
            </div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c_left, c_right = st.columns([3, 2])
    with c_left:
        if daily_df is not None and not daily_df.empty:
            chart_tabs = st.tabs(["35D Candlestick & Volume (Existing)", "📊 GoCharting-Style Pivot & S/R Chart"])
            with chart_tabs[0]:
                fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32], vertical_spacing=0.04)
                tail = daily_df.tail(35)
                fig.add_trace(
                    go.Candlestick(
                        x=tail.index,
                        open=tail["Open"],
                        high=tail["High"],
                        low=tail["Low"],
                        close=tail["Close"],
                        name=sym,
                        increasing_line_color="#00bb7f",
                        decreasing_line_color="#e40014",
                    ),
                    row=1,
                    col=1,
                )
                fig.add_trace(
                    go.Bar(x=tail.index, y=tail["Volume"], name="Volume", marker_color="#54a2ff"),
                    row=2,
                    col=1,
                )
                fig.update_layout(height=360, margin=dict(l=10, r=10, t=24, b=10), xaxis_rangeslider_visible=False, showlegend=False)
                st.plotly_chart(fig, width="stretch")
            with chart_tabs[1]:
                piv_tf = st.radio(
                    "Pivot Timeframe",
                    ["Weekly", "Daily"],
                    horizontal=True,
                    key=f"gochart_piv_tf_{sym}",
                )
                piv_fig = build_gocharting_pivot_figure(sym, daily_df, pivot_tf=piv_tf, lookback_bars=45)
                st.plotly_chart(piv_fig, width="stretch")

    with c_right:
        st.markdown("**Earliest-Signal Chronology**")
        chron_df = pd.DataFrame(
            [
                {"Signal": "First Unusual Volume", "Date": fp_row.get("first_volume_signal_date") or "—"},
                {"Signal": "First Delivery Signal", "Date": fp_row.get("first_delivery_signal_date") or "—"},
                {"Signal": "First Relative Strength", "Date": fp_row.get("first_rs_signal_date") or "—"},
                {"Signal": "First Bulk/Block Deal", "Date": fp_row.get("first_deal_date") or "—"},
                {"Signal": "First Catalyst / News", "Date": fp_row.get("first_news_date") or "—"},
            ]
        )
        st.dataframe(chron_df, width="stretch", hide_index=True)

        sup = fp_row.get("supporting_evidence") or []
        con = fp_row.get("contradicting_evidence") or []
        if sup:
            st.markdown("**Supporting Evidence:** " + " • ".join(str(x) for x in sup[:3]))
        if con:
            st.markdown("**Contradicting / Risks:** " + " • ".join(str(x) for x in con[:3]))
        if decision_row:
            st.caption(
                f"Decision: {decision_row.get('Decision')} | Opening Stance: {decision_row.get('Opening_Stance')} | "
                f"Entry: {decision_row.get('Entry_Trigger')} | SL: {decision_row.get('Stop_Loss')} | Target: {decision_row.get('Target')}"
            )

    if session_bars:
        st.markdown("**Last 3 Sessions Tape**")
        st.dataframe(pd.DataFrame([vars(b) for b in session_bars]), width="stretch", hide_index=True)

    if daily_df is not None and len(daily_df) >= 10:
        tve = assess_tve_for_stock(sym, daily_df, footprint=fp_row, decision_row=decision_row)
        if tve is not None:
            st.markdown("**TVE Swing Rules (Trend, Value Area, Liquidity & Position Size)**")
            tc1, tc2, tc3, tc4 = st.columns(4)
            tc1.caption(f"**TVE Class:** {tve.tve_classification}")
            tc2.caption(f"**Readiness:** {tve.entry_readiness}")
            tc3.caption(f"**HTF Trend:** M:{tve.monthly_trend} | W:{tve.weekly_trend}")
            tc4.caption(f"**Liquidity:** {tve.liquidity_status} (20D Avg Rs {tve.avg_turnover_20d_cr:.2f} Cr)")
            vz_txt = ", ".join(tve.value_zones_nearby) if tve.value_zones_nearby else "None nearby (Wait for pullback)"
            ps_txt = (
                f" | **1% Risk Size (Rs 1L):** {tve.position_plan.quantity} sh (Rs {tve.position_plan.investment_inr:,.0f}, SL Rs {tve.position_plan.stop_loss:.2f})"
                if tve.position_plan
                else ""
            )
            st.caption(f"**Value Zones:** {vz_txt}{ps_txt}")


def render_ibi_sector_heatmap(sectors: List[Dict[str, Any]]) -> None:
    """Render HTML-report-style color-coded 1D/5D Sector Heatmap tiles inside Streamlit."""
    import html as _html

    if not sectors:
        return
    tiles: List[str] = []
    for s in sectors:
        name = _html.escape(str(s.get("name", "")).replace("NIFTY ", ""))
        try:
            c1 = float(s["change_1d_pct"]) if s.get("change_1d_pct") is not None else None
        except Exception:
            c1 = None
        try:
            c5 = float(s["ret_5d_pct"]) if s.get("ret_5d_pct") is not None else None
        except Exception:
            c5 = None
        if c1 is None:
            cls = "ibi-sec-flat"
        elif c1 >= 1.25:
            cls = "ibi-sec-bull2"
        elif c1 > 0.15:
            cls = "ibi-sec-bull1"
        elif c1 <= -1.25:
            cls = "ibi-sec-bear2"
        elif c1 < -0.15:
            cls = "ibi-sec-bear1"
        else:
            cls = "ibi-sec-flat"
        c1_txt = f"{c1:+.2f}%" if c1 is not None else "N/A"
        c5_txt = f"{c5:+.2f}%" if c5 is not None else "N/A"
        tiles.append(
            f'<div class="ibi-sec-tile {cls}">'
            f'<div style="font-weight:700;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{name}</div>'
            f'<div style="font-size:13px;font-weight:800;">1D {c1_txt}</div>'
            f'<div style="font-size:10.5px;opacity:0.85;">5D {c5_txt}</div>'
            f"</div>"
        )
    st.markdown(f'<div class="ibi-sec-grid">{"".join(tiles)}</div>', unsafe_allow_html=True)


def render_ibi_flow_visuals(flows: Dict[str, Any], posture_summary: str = "") -> None:
    """Render side-by-side HTML-report-style FII/DII Cash and Derivatives OI bar cards."""
    import html as _html

    if not isinstance(flows, dict) or not flows:
        return

    def _fval(x: Any) -> Optional[float]:
        try:
            return float(x) if x is not None else None
        except Exception:
            return None

    fii_net = _fval(flows.get("fii_net_cr"))
    dii_net = _fval(flows.get("dii_net_cr"))
    comb_net = _fval(flows.get("combined_net_cr"))
    max_abs = max([abs(v) for v in (fii_net, dii_net, comb_net) if v is not None] + [1.0])

    bar_rows = []
    for lbl, v in [("FII / FPI Net", fii_net), ("DII Net", dii_net), ("Combined Net", comb_net)]:
        if v is None:
            pct, col, txt = 0.0, "#94a3b8", "Unavailable"
        else:
            pct = min(100.0, max(3.0, abs(v) / max_abs * 100.0))
            col = "#059669" if v >= 0 else "#dc2626"
            txt = f"{'+' if v > 0 else ('-' if v < 0 else '')}₹{abs(v):,.2f} Cr"
        bar_rows.append(
            f'<div class="ibi-bar-row">'
            f'<div style="font-weight:600;">{_html.escape(lbl)}</div>'
            f'<div class="ibi-bar-track"><div class="ibi-bar-fill" style="width:{pct:.1f}%;background:{col};"></div></div>'
            f'<div style="text-align:right;font-weight:700;color:{col};">{_html.escape(txt)}</div>'
            f"</div>"
        )

    deriv = flows.get("derivatives_oi") or {}
    idx_fut = deriv.get("index_futures") or {}
    stk_fut = deriv.get("stock_futures") or {}
    oi_rows = []
    for p in ["FII", "DII", "Proprietary", "Clients"]:
        iv = _fval((idx_fut.get(p) or {}).get("net"))
        sv = _fval((stk_fut.get(p) or {}).get("net"))
        if iv is None and sv is None:
            continue
        iv_s = f"{int(round(iv)):+,}" if iv is not None else "N/A"
        sv_s = f"{int(round(sv)):+,}" if sv is not None else "N/A"
        ic = "#059669" if (iv or 0) >= 0 else "#dc2626"
        sc = "#0284c7" if (sv or 0) >= 0 else "#d97706"
        oi_rows.append(
            f'<div style="display:flex;justify-content:space-between;padding:4px 8px;margin-bottom:4px;'
            f'border-radius:6px;background:rgba(148,163,184,0.08);font-size:12px;">'
            f'<span><b>{_html.escape(p)}</b></span>'
            f'<span>Idx <b style="color:{ic};">{_html.escape(iv_s)}</b> · Stk <b style="color:{sc};">{_html.escape(sv_s)}</b></span>'
            f"</div>"
        )

    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            f'<div class="go-card"><div style="font-weight:700;margin-bottom:8px;">FII / DII Cash Flow ({_html.escape(str(flows.get("cash_trade_date", "")))} · {_html.escape(str(flows.get("cash_data_status", "Provisional")))})</div>'
            + "".join(bar_rows)
            + "</div>",
            unsafe_allow_html=True,
        )
    with c2:
        oi_body = "".join(oi_rows) if oi_rows else '<div class="go-muted">Derivatives participant OI unavailable.</div>'
        st.markdown(
            f'<div class="go-card"><div style="font-weight:700;margin-bottom:8px;">Participant Futures Net OI (Contracts)</div>'
            + oi_body
            + "</div>",
            unsafe_allow_html=True,
        )
    if posture_summary:
        st.caption(f"**Institutional Posture Note:** {posture_summary}")


def render_ibi_top5_cards(decisions_df: pd.DataFrame, footprints: List[Dict[str, Any]]) -> None:
    """Render Top 5 Priority Spotlight cards with GoCharting/Screener/NSE links."""
    import html as _html

    if decisions_df is None or decisions_df.empty or "Stock" not in decisions_df.columns:
        return
    fp_map = {str(fp.get("symbol", "")).upper(): fp for fp in (footprints or []) if fp.get("symbol")}
    non_avoid = decisions_df[decisions_df["Decision"].astype(str).str.upper() != "AVOID"] if "Decision" in decisions_df.columns else decisions_df
    top5 = (non_avoid if not non_avoid.empty else decisions_df).head(5)

    cards: List[str] = []
    for i, (_, row) in enumerate(top5.iterrows(), 1):
        sym = str(row.get("Stock", "")).upper()
        fp = fp_map.get(sym, {})
        dec = str(row.get("Decision", "WATCH")).upper()
        tone = pill_tone_for_classification(dec)
        vol_r = fp.get("vol_ratio_1d", row.get("Pre_5D_Vol"))
        deliv = fp.get("delivery_pct")
        ret1 = fp.get("ret_1d_pct")
        ret1_s = f"{float(ret1):+.2f}%" if ret1 is not None else "N/A"
        vol_s = f"{float(vol_r):.2f}x" if vol_r is not None and pd.notna(vol_r) else "N/A"
        deliv_s = f"{float(deliv):.1f}%" if deliv is not None else "N/A"
        cat_txt = _html.escape(str(row.get("Catalyst_Description") or row.get("Catalyst") or "")[:95])
        entry_v = row.get("Entry_Trigger")
        sl_v = row.get("Stop_Loss")
        tgt_v = row.get("Target")
        plan = (
            f"Entry ₹{float(entry_v):,.1f} · SL ₹{float(sl_v):,.1f} · Tgt ₹{float(tgt_v):,.1f}"
            if pd.notna(entry_v) and pd.notna(sl_v) and pd.notna(tgt_v)
            else "Check Setup"
        )
        cards.append(
            f'<div class="ibi-pcard">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">'
            f'  <span><b style="color:#2563eb;">#{i}</b> <b>{_html.escape(sym)}</b> <span style="font-size:10px;opacity:0.7;">{_html.escape(str(row.get("Cap_Tier", "")))}</span></span>'
            f'  <span class="go-pill {tone}">{_html.escape(dec)}</span>'
            f"</div>"
            f'<div style="font-size:11.5px;">1D <b>{_html.escape(ret1_s)}</b> · Vol <b>{_html.escape(vol_s)}</b> · Deliv <b>{_html.escape(deliv_s)}</b></div>'
            f'<div style="font-size:11px;opacity:0.85;">{_html.escape(plan)}</div>'
            f'<div style="font-size:11px;opacity:0.75;">{cat_txt}</div>'
            f'<div style="font-size:11px;font-weight:600;display:flex;gap:8px;margin-top:auto;">'
            f'  <a href="{_html.escape(gocharting_url(sym))}" target="_blank">GoChart</a>'
            f'  <a href="{_html.escape(screener_url(sym))}" target="_blank">Screener</a>'
            f'  <a href="{_html.escape(nse_quote_url(sym))}" target="_blank">NSE</a>'
            f"</div>"
            f"</div>"
        )
    st.markdown(f'<div class="ibi-p5grid">{"".join(cards)}</div>', unsafe_allow_html=True)

