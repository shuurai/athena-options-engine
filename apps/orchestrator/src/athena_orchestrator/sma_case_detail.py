"""SMA case detail (click-into-stock) renderer (§34 UI pass, ``athena_orchestrator``).

Surfaces the already-computed SMA data for one symbol onto a detail screen:
  * the live case 52-week window (reuses the dashboard renderer),
  * the info stat grid (time-to-SMA50, expected R, MAE stop, confidence,
    match confidence, earnings, red flags),
  * the Top-10 similar cases (from sma_matches),
  * the PENDING signal (from sma_signals),
  * the §5.3 verbal note.

Read-only. No fixtures — every number is a stored value, or an honest empty state.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from html import escape

import psycopg

from athena_orchestrator import sma_dashboard, sma_verbal
from athena_orchestrator.sma_universe import normalized_universe


def live_case(conn: psycopg.Connection, symbol: str) -> dict | None:
    row = conn.execute(
        """
        SELECT case_id, symbol, setup_date, trigger_date, close_date, outcome,
               duration_label, path, frames
        FROM sma_cases
        WHERE symbol = %s AND outcome = 'IN_PROGRESS'
        ORDER BY setup_date DESC
        LIMIT 1
        """,
        (symbol.upper(),),
    ).fetchone()
    if row is None:
        return None
    return {
        "case_id": row[0], "symbol": row[1], "setup_date": row[2],
        "trigger_date": row[3], "close_date": row[4], "outcome": row[5],
        "duration_label": row[6], "path": row[7], "frames": row[8],
    }


def top10_matches(conn: psycopg.Connection, live_case_id: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT rank, lib_case_id, score
        FROM sma_matches
        WHERE live_case_id = %s
        ORDER BY rank ASC
        LIMIT 10
        """,
        (live_case_id,),
    ).fetchall()
    return [{"rank": r[0], "case_id": r[1], "score": float(r[2])} for r in rows]


def forecast_row(conn: psycopg.Connection, live_case_id: str) -> dict | None:
    row = conn.execute(
        """
        SELECT t2sma50_median, t2sma50_iqr, expected_r, mae_stop, confidence
        FROM sma_forecast
        WHERE live_case_id = %s
        ORDER BY as_of DESC
        LIMIT 1
        """,
        (live_case_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "t2sma50_median": row[0], "t2sma50_iqr": row[1], "expected_r": row[2],
        "mae_stop": row[3], "confidence": row[4],
    }


def signal_row(conn: psycopg.Connection, symbol: str) -> dict | None:
    row = conn.execute(
        """
        SELECT signal_id, direction, entry, stop, tp_zone, qty, heat,
               expected_r, red_flags, status
        FROM sma_signals
        WHERE symbol = %s
        ORDER BY computed_at DESC
        LIMIT 1
        """,
        (symbol.upper(),),
    ).fetchone()
    if row is None:
        return None
    return {
        "signal_id": row[0], "direction": row[1], "entry": row[2], "stop": row[3],
        "tp_zone": row[4], "qty": row[5], "heat": row[6], "expected_r": row[7],
        "red_flags": row[8], "status": row[9],
    }


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, Decimal):
        return f"{v:.2f}"
    return str(v)


def render_case_detail(conn: psycopg.Connection, symbol: str) -> str:
    sym = symbol.upper()
    universe = normalized_universe()
    meta = universe.get(sym, {"scope": "active", "tier": "", "tags": [], "weight": 1.0})

    case = live_case(conn, sym)
    matches = top10_matches(conn, case["case_id"]) if case else []
    fc = forecast_row(conn, case["case_id"]) if case else None
    sig = signal_row(conn, sym)

    # top chart: reuse the dashboard 52-week window
    weeks = sma_dashboard._weekly_rows(conn, sym, limit=52)
    chart = sma_dashboard._render_row(sym, meta, weeks) if weeks else '<div class="sma-empty-inline">no_data</div>'

    # info grid
    stats = []
    stats.append(("State", (case or {}).get("outcome", "IDLE") if case else "WATCH"))
    stats.append(("Path", (case or {}).get("path") or "—"))
    stats.append(("Time to SMA50", _fmt(fc["t2sma50_median"]) + "w" if fc and fc["t2sma50_median"] is not None else "—"))
    stats.append(("Expected R", _fmt(fc["expected_r"]) if fc else "—"))
    stats.append(("MAE stop", _fmt(fc["mae_stop"]) if fc else "—"))
    stats.append(("Confidence", (fc or {}).get("confidence", "—") if fc else "—"))
    stats.append(("Match confidence", f"{matches[0]['score']:.2f}" if matches else "—"))
    stats.append(("Top-10 success", "—"))

    signal_html = ""
    if sig:
        flags = ", ".join(sig["red_flags"]) if sig["red_flags"] else "none"
        signal_html = (
            '<div class="sig-card">'
            f'<span class="sig-status">{escape(sig["status"])}</span>'
            f'<span class="sig-row">{escape(sig["direction"])} {escape(sym)} '
            f'entry {_fmt(sig["entry"])} · stop {_fmt(sig["stop"])} · qty {sig["qty"]} · heat {_fmt(sig["heat"])}</span>'
            f'<span class="sig-flags">red flags: {escape(flags)}</span>'
            "</div>"
        )

    note = sma_verbal.verbal_note(
        symbol=sym,
        state=(case or {}).get("outcome", "WATCH"),
        path=(case or {}).get("path"),
        top10_summary=f"{len(matches)}/10 shown",
        match_confidence=(matches[0]["score"] if matches else None),
        t2sma50_median=(fc["t2sma50_median"] if fc else None),
        t2sma50_iqr=(fc["t2sma50_iqr"] if fc else None),
        expected_r=(fc["expected_r"] if fc else None),
        stop=(fc["mae_stop"] if fc else None),
        confidence=(fc or {}).get("confidence", "LOW"),
        red_flags=(sig["red_flags"] if sig else []),
    )

    stat_grid = "".join(
        f'<div class="stat"><div class="k">{escape(k)}</div><div class="v">{escape(v)}</div></div>'
        for k, v in stats
    )
    top10_html = "".join(
        f'<div class="match-row"><span class="m-rank">#{r["rank"]}</span>'
        f'<span class="m-id">{escape(r["case_id"])}</span>'
        f'<span class="m-score">{r["score"]:.2f}</span></div>'
        for r in matches
    ) or '<div class="sma-empty-inline">insufficient_library</div>'

    body = (
        _CASE_CSS
        + f'<div class="case-detail"><a class="back" href="/iris">← Dashboard</a>'
        + f'<div class="case-title">{escape(sym)}<span class="case-sub">{escape(meta.get("tier",""))}</span></div>'
        + f'<div class="chart">{chart}</div>'
        + f'<div class="case-grid"><div class="panel"><h3>Signal &amp; forecast</h3><div class="stats">{stat_grid}</div>{signal_html}</div>'
        + f'<div class="panel"><h3>Top 10 similar</h3><div class="matches">{top10_html}</div></div></div>'
        + f'<div class="ai-note"><span class="ai-label">VERBAL NOTE (engine-quoted)</span>{escape(note)}</div>'
        + "</div>"
    )
    return body


_CASE_CSS = """
<style>
.case-detail{font-family:ui-monospace,'SF Mono',Menlo,Consolas,monospace;color:#e6edf3;}
.case-detail .back{font:11px ui-monospace,Menlo,monospace;color:#8b98a9;text-decoration:none;display:block;margin-bottom:12px;}
.case-title{font:700 20px ui-monospace,Menlo,monospace;margin-bottom:4px;}
.case-title .case-sub{font:11px ui-monospace,Menlo,monospace;color:#5b6878;margin-left:10px;font-weight:400;}
.case-grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:14px 0;}
.panel{background:#10141c;border:1px solid #1e2632;border-radius:6px;padding:14px 16px;}
.panel h3{margin:0 0 10px;font:700 12px ui-monospace,Menlo,monospace;letter-spacing:.08em;text-transform:uppercase;color:#b8c2cf;}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;}
.stat .k{font:9px ui-monospace,Menlo,monospace;color:#5b6878;text-transform:uppercase;letter-spacing:.06em;}
.stat .v{font:600 14px ui-monospace,Menlo,monospace;color:#e6edf3;margin-top:3px;}
.sig-card{margin-top:12px;padding:10px 12px;border:1px solid #2a3444;background:#121826;display:flex;flex-direction:column;gap:6px;}
.sig-status{font:10px ui-monospace,Menlo,monospace;color:#fbbf24;letter-spacing:.06em;}
.sig-row{font:12px ui-monospace,Menlo,monospace;color:#e6edf3;}
.sig-flags{font:10px ui-monospace,Menlo,monospace;color:#fcd34d;}
.matches{display:flex;flex-direction:column;gap:6px;}
.match-row{display:flex;align-items:center;gap:12px;padding:8px 10px;background:#121826;border:1px solid #1e2632;border-radius:4px;}
.m-rank{font:10px ui-monospace,Menlo,monospace;color:#8b98a9;}
.m-id{flex:1;font:12px ui-monospace,Menlo,monospace;color:#e6edf3;}
.m-score{font:12px ui-monospace,Menlo,monospace;color:#93c5fd;}
.ai-note{border-left:2px solid #a78bfa;background:#141127;padding:12px 14px;margin-top:14px;font-size:13px;color:#b8c2cf;line-height:1.6;}
.ai-label{display:block;font:9.5px ui-monospace,Menlo,monospace;color:#c4b5fd;text-transform:uppercase;letter-spacing:.08em;margin-bottom:6px;}
.sma-empty-inline{color:#8b98a9;font-size:12px;padding:10px;border:1px dashed #2a3444;background:#0b0e13;}
@media(max-width:960px){.case-grid{grid-template-columns:1fr;}.stats{grid-template-columns:repeat(2,1fr);}}
</style>
"""
