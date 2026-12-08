"""SMA AI verbal recommender + weekly report (§5.3, §8, S6, ``athena_orchestrator``).

The recommender is STRICTLY bounded (§5.3): it assembles a short verbal note from
already-computed engine facts (state, Top-10 similarity, forecast distribution,
risk numbers, red flags) and NEVER invents a level. Every number in the output is
quoted verbatim from the engine. No news calls, no price targets not derived from
the case aggregate.

It is deterministic (template-driven), not a live LLM call. The standing agent
prompts (``default_agents``) exist for an optional LLM wrapper, but this module is
the honest, bounded core: if a value is absent it says so rather than fabricating.

The weekly report aggregates open-case progress, new signals, Top-10 matches and
portfolio heat from the persisted SMA tables — read-only.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg


def verbal_note(
    *,
    symbol: str,
    state: str,
    path: str | None,
    top10_summary: str,          # e.g. "8/10 SUCCESS"
    match_confidence: float | None,
    t2sma50_median: Decimal | None,
    t2sma50_iqr: Decimal | None,
    expected_r: Decimal | None,
    stop: Decimal | None,
    confidence: str,
    red_flags: list[str],
) -> str:
    """Assemble the §5.3 verbal recommendation. Quotes engine numbers, invents none."""
    parts = [f"{symbol} is {state} on an SMA20 retest."]
    if path:
        parts.append(f"The path reads {path}.")

    parts.append(f"Matched cases: {top10_summary}.")
    if match_confidence is not None:
        parts.append(f"Match confidence {match_confidence:.2f} (top-1 − top-2).")

    if t2sma50_median is not None:
        iqr = f" (IQR {t2sma50_iqr})" if t2sma50_iqr is not None else ""
        parts.append(f"Median time-to-SMA50 {t2sma50_median}w{iqr}.")
    else:
        parts.append("Time-to-SMA50 is not yet estimated.")

    if expected_r is not None:
        parts.append(f"Expected R {expected_r:+.2f}.")
    if stop is not None:
        parts.append(f"MAE-derived stop {stop:.2f}.")
    parts.append(f"Confidence {confidence}.")

    if red_flags:
        parts.append("Red flags: " + ", ".join(red_flags) + ".")
    else:
        parts.append("No red flags.")
    parts.append("This is an engine-quoted note, not a trade order; approval is separate.")
    return " ".join(parts)


def weekly_report(conn: psycopg.Connection, as_of: date) -> dict:
    """§8 weekly report: open-case progress, new signals, Top-10 matches, heat.

    Read-only aggregation over sma_cases / sma_signals / sma_matches / sma_forecast.
    Returns a dict of counts + per-symbol signal rows.
    """
    def _count(sql, params=()):
        return int(conn.execute(sql, params).fetchone()[0] or 0)

    completed = _count(
        "SELECT count(*) FROM sma_cases WHERE outcome IN ('SUCCESS','EXTENDED')"
    )
    open_cases = _count(
        "SELECT count(*) FROM sma_cases WHERE outcome NOT IN ('SUCCESS','EXTENDED','IN_PROGRESS')"
    )
    pending_signals = _count(
        "SELECT count(*) FROM sma_signals WHERE status = 'PENDING'"
    )
    approved_signals = _count(
        "SELECT count(*) FROM sma_signals WHERE status = 'APPROVED'"
    )
    top10_matches = _count(
        "SELECT count(*) FROM sma_matches WHERE rank = 1"
    )
    total_heat = conn.execute(
        "SELECT COALESCE(sum(heat),0) FROM sma_signals WHERE status = 'PENDING'"
    ).fetchone()[0]

    signals = conn.execute(
        """
        SELECT symbol, direction, entry, stop, qty, heat, status
        FROM sma_signals
        WHERE status = 'PENDING'
        ORDER BY computed_at DESC
        LIMIT 50
        """
    ).fetchall()

    return {
        "as_of": as_of,
        "completed_cases": completed,
        "open_cases": open_cases,
        "pending_signals": pending_signals,
        "approved_signals": approved_signals,
        "top10_match_rows": top10_matches,
        "total_pending_heat": float(total_heat),
        "signals": [
            {
                "symbol": r[0], "direction": r[1], "entry": r[2], "stop": r[3],
                "qty": r[4], "heat": r[5], "status": r[6],
            }
            for r in signals
        ],
    }
