"""Iris → SMA Dashboard renderer (§34 batch b, ``athena_orchestrator``).

Replaces the Iris graph page with the real-data SMA dashboard (canvas 21 layout):
one row per monitored symbol, a 52-week window with four Finviz moving averages
(SMA10/20/50/200) over weekly candles, plus the current/entry price lines.

Data source is REAL: ``market_bars`` ``ib-weekly`` rows when present, otherwise
weekly bars aggregated from ``ib-daily`` via the tested ``weekly_bars()`` helper.
Verdicts come from ``sma_universe_verdicts``. There are NO synthetic fixtures and
NO static series — every bar is an actual stored bar.

Similarity / forecast stay honest-empty (``insufficient_library`` / ``no_data``)
until later phases land them (§34.4 item 4).

This module only READS. It persists nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from html import escape

import psycopg

from athena_orchestrator.sma_universe import normalized_universe

# Finviz MA colours (canvas 21 / §32 R5)
SMA10_C = "#4da3ff"
SMA20_C = "#c084fc"
SMA50_C = "#ff8f1f"
SMA200_C = "#facc15"
UP = "#f04a5a"
DOWN = "#2ecc8f"


def _trailing_mean(values: list[Decimal], window: int) -> list[Decimal | None]:
    out: list[Decimal | None] = []
    for i in range(len(values)):
        n = min(window, i + 1)
        out.append(sum(values[i - n + 1 : i + 1], Decimal(0)) / n)
    return out


def _ma_numeric(values: list[Decimal], window: int) -> Decimal | None:
    if len(values) < window:
        return None
    return sum(values[-window:], Decimal(0)) / window


@dataclass
class Week:
    ts: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


def _weekly_from_daily(
    conn: psycopg.Connection, symbol: str, limit: int = 52
) -> list[Week]:
    """Aggregate stored ``ib-daily`` rows into completed ISO weeks, oldest first.

    Reuses ``weekly_bars()`` so holiday/partial-week logic (§22 R2) is shared.
    """
    from athena_strategy.weekly import weekly_bars

    rows = conn.execute(
        """
        SELECT ts::date, open, high, low, close, volume
        FROM market_bars
        WHERE symbol = %s AND source = 'ib-daily'
        ORDER BY ts ASC
        """,
        (symbol.upper(),),
    ).fetchall()
    if not rows:
        return []
    daily = [(r[0], Decimal(r[1]), Decimal(r[2]), Decimal(r[3]), Decimal(r[4]), Decimal(r[5])) for r in rows]
    as_of = daily[-1][0]
    weeks = weekly_bars(daily, as_of=as_of)
    weeks = [w for w in weeks if w.complete]
    weeks = weeks[-limit:]
    return [
        Week(ts=w.week_start, open=w.open, high=w.high, low=w.low, close=w.close)
        for w in weeks
    ]


def _weekly_rows(conn: psycopg.Connection, symbol: str, limit: int = 52) -> list[Week]:
    """Prefer stored ``ib-weekly`` (SMA source of truth); fall back to daily aggregate."""
    from athena_orchestrator.sma_bars import load_ib_weekly

    rows = load_ib_weekly(conn, symbol, limit=limit)
    if rows:
        return [Week(ts=date.fromisoformat(r[0]), open=r[1], high=r[2], low=r[3], close=r[4]) for r in rows]
    return _weekly_from_daily(conn, symbol, limit=limit)


def render_sma_dashboard(conn: psycopg.Connection) -> str:
    """Render the full SMA dashboard HTML body for the configured universe."""
    universe = normalized_universe()
    active = [sym for sym, rec in universe.items() if rec["scope"] == "active"]
    # Sort deterministically: active first, then by symbol.
    monitored = sorted(active)

    rows_html = []
    for sym in monitored:
        weeks = _weekly_rows(conn, sym, limit=52)
        rows_html.append(_render_row(sym, universe[sym], weeks))

    body = (
        _SMA_CSS
        + '<div class="sma-dashboard">'
        f'<div class="sma-board">{ "".join(rows_html) or _empty_state() }</div>'
        "</div>"
    )
    return body


def _empty_state() -> str:
    return (
        '<div class="sma-empty">'
        '<div class="h-code">NO DATA</div>'
        '<div class="h-title">No universe symbols have weekly bars yet.</div>'
        '<div class="h-desc">Run the backfill to load daily bars, then the weekly '
        "importer to build 52-week windows (§34).</div>"
        "</div>"
    )


_SMA_CSS = """
<style>
.sma-dashboard{font-family:ui-monospace,'SF Mono',Menlo,Consolas,monospace;}
.sma-board{display:flex;flex-direction:column;gap:12px;}
.sma-row{display:grid;grid-template-columns:1fr;gap:8px;background:#10141c;border:1px solid #1e2632;border-radius:6px;padding:12px 14px;}
.sma-row .row-head{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;flex-wrap:wrap;}
.sma-row .row-id{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}
.row-sym{font:600 14px ui-monospace,Menlo,monospace;color:#e6edf3;letter-spacing:.02em;text-decoration:none;}
.row-sym:hover{color:#4da3ff;}
.row-state{font:10px ui-monospace,Menlo,monospace;letter-spacing:.06em;text-transform:uppercase;padding:2px 8px;border:1px solid #2a3444;background:#121826;color:#8b98a9;clip-path:polygon(3px 0,100% 0,100% calc(100% - 3px),calc(100% - 3px) 100%,0 100%,0 3px);}
.row-tier{font:10px ui-monospace,Menlo,monospace;color:#5b6878;}
.row-price{margin-left:auto;text-align:right;font:13px ui-monospace,Menlo,monospace;color:#b8c2cf;}
.chart{width:100%;}
.chart svg{display:block;width:100%;height:auto;}
.grid-line{stroke:#1a212b;stroke-width:1;}
.l-week{stroke:#141c26;stroke-width:1;}
.l-bars{fill:#f04a5a;}
.l-bars.down{fill:#2ecc8f;}
.l-wick{stroke:#f04a5a;stroke-width:1;opacity:.8;}
.l-wick.down{stroke:#2ecc8f;}
.l-sma10{fill:none;stroke:#4da3ff;stroke-width:1.4;}
.l-sma20{fill:none;stroke:#c084fc;stroke-width:1.6;}
.l-sma50{fill:none;stroke:#ff8f1f;stroke-width:1.6;}
.l-sma200{fill:none;stroke:#facc15;stroke-width:1.2;opacity:.9;}
.l-current{stroke:#e6edf3;stroke-width:1.2;stroke-dasharray:6 3;}
.l-entry{stroke:#2dd4bf;stroke-width:1.2;stroke-dasharray:4 4;}
.l-current-label{fill:#e6edf3;font:7px ui-monospace,Menlo,monospace;}
.l-entry-label{fill:#2dd4bf;font:7px ui-monospace,Menlo,monospace;}
.sma-empty,.sma-empty-inline{border:1px dashed #2a3444;background:#0b0e13;padding:14px;text-align:center;color:#8b98a9;font-size:12px;}
.sma-empty .h-code{font:700 13px ui-monospace,Menlo,monospace;color:#fbbf24;letter-spacing:.04em;}
.sma-empty .h-title{font-size:14px;color:#e6edf3;margin:8px 0 6px;}
.sma-empty .h-desc{color:#8b98a9;font-size:12px;}
</style>
"""


def _render_row(symbol: str, rec: dict, weeks: list[Week]) -> str:
    if not weeks:
        return _render_row_empty(symbol, rec)

    closes = [w.close for w in weeks]
    sma10 = _trailing_mean(closes, 10)
    sma20 = _trailing_mean(closes, 20)
    sma50 = _trailing_mean(closes, 50)
    sma200 = _trailing_mean(closes, 200)
    last = closes[-1]
    sma20_last = sma20[-1] if sma20 else None
    entry = sma20_last if sma20_last is not None else None

    tiers = ",".join(rec["tags"]) or rec["tier"]
    state_label = rec["scope"].upper()

    svg = _row_svg(weeks, sma10, sma20, sma50, sma200, entry, last)

    return (
        '<div class="sma-row">'
        '<div class="win">'
        '<div class="row-head">'
        '<div class="row-id">'
        f'<a class="row-sym" href="/case?symbol={escape(symbol)}">{escape(symbol)}</a>'
        f'<span class="row-state">{state_label}</span>'
        f'<span class="row-tier">{escape(tiers)}</span>'
        "</div>"
        f'<span class="row-price">{_fmt(last)}</span>'
        "</div>"
        f'<div class="chart">{svg}</div>'
        "</div>"
        "</div>"
    )


def _render_row_empty(symbol: str, rec: dict) -> str:
    return (
        '<div class="sma-row">'
        '<div class="win">'
        '<div class="row-head">'
        '<div class="row-id">'
        f'<a class="row-sym" href="/case?symbol={escape(symbol)}">{escape(symbol)}</a>'
        f'<span class="row-state">{rec["scope"].upper()}</span>'
        "</div>"
        '<span class="row-price">—</span>'
        "</div>"
        '<div class="sma-empty-inline">no_data</div>'
        "</div>"
        "</div>"
    )


def _fmt(v: Decimal | None) -> str:
    if v is None:
        return "—"
    return f"{v:.2f}"


def _row_svg(weeks, sma10, sma20, sma50, sma200, entry, last) -> str:
    W, H, L, R, T, B = 620, 190, 42, 12, 12, 20
    closes = [w.close for w in weeks]
    highs = [w.high for w in weeks]
    lows = [w.low for w in weeks]
    opens = [w.open for w in weeks]
    allvals = closes + highs + lows
    sma200_f = [v for v in sma200 if v is not None]
    lo = float(min(allvals + (sma200_f or allvals))) - 1
    hi = float(max(allvals)) + 1

    def px(i):
        return L + (i / (len(closes) - 1)) * (W - L - R)

    def py(v):
        return T + ((hi - float(v)) / (hi - lo)) * (H - T - B)

    def line_pts(arr):
        pts = []
        for i, v in enumerate(arr):
            if v is None:
                continue
            pts.append((("M" if not pts else "L") + f"{px(i):.1f},{py(v):.1f}"))
        return "".join(pts)

    s = [f'<svg viewBox="0 0 {W} {H}" class="sma-svg" role="img" aria-label="52-week window">']
    # horizontal grid
    for gv in (hi, (hi + lo) / 2, lo):
        s.append(f'<line class="grid-line" x1="{L}" y1="{py(gv):.1f}" x2="{W - R}" y2="{py(gv):.1f}"/>')
    # per-week vertical grid
    for i in range(len(closes)):
        s.append(f'<line class="l-week" x1="{px(i):.1f}" y1="{T}" x2="{px(i):.1f}" y2="{H - B}"/>')
    # candles
    bw = (W - L - R) / len(closes) * 0.6
    for i, c in enumerate(closes):
        up = c >= opens[i]
        cls = "l-bars" if up else "l-bars down"
        wick = "l-wick" if up else "l-wick down"
        cx = px(i)
        s.append(f'<line class="{wick}" x1="{cx:.1f}" y1="{py(highs[i]):.1f}" x2="{cx:.1f}" y2="{py(lows[i]):.1f}"/>')
        y0 = py(max(opens[i], c))
        y1 = py(min(opens[i], c))
        s.append(f'<rect class="{cls}" x="{px(i) - bw / 2:.1f}" y="{y0:.1f}" width="{bw:.1f}" height="{max(1.5, y1 - y0):.1f}" opacity=".85"/>')
    # MAs after bars
    for cls, arr in (("l-sma200", sma200), ("l-sma50", sma50), ("l-sma20", sma20), ("l-sma10", sma10)):
        if any(v is not None for v in arr):
            s.append(f'<path class="{cls}" d="{line_pts(arr)}"/>')
    # current + entry price lines
    if last is not None:
        cy = py(last)
        label = f'<text class="l-current-label" x="{L - 3}" y="{cy - 3:.1f}" text-anchor="end">{_fmt(last)}</text>'
        s.append(f'<line class="l-current" x1="{L}" y1="{cy:.1f}" x2="{W - R}" y2="{cy:.1f}"/>')
        s.append(label)
    if entry is not None and entry != last:
        ey = py(entry)
        higher_is_current = last >= entry
        ent_label_y = ey + 8 if higher_is_current else ey - 3
        s.append(f'<line class="l-entry" x1="{L}" y1="{ey:.1f}" x2="{W - R}" y2="{ey:.1f}"/>')
        s.append(f'<text class="l-entry-label" x="{L - 3}" y="{ent_label_y:.1f}" text-anchor="end">{_fmt(entry)}</text>')
    s.append("</svg>")
    return "".join(s)
