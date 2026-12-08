"""SMA risk/exposure + TradeRequest signals (§7, S5, ``athena_orchestrator``).

Computes the per-signal risk math (§7.1) from the matched-case MAE distribution,
sizes the position (1% NAV heat, D4), and emits an ``sma_signals`` payload linked
to a draft id (status PENDING) — never an order, never without approval.

MAE (maximum adverse excursion) = the worst drawdown from entry within a matched
library case's observed frames; the suggested stop is derived from that
distribution. Direction is SHORT only (this strategy's instrument, D1).

This module writes ``sma_signals`` ONLY. It does not place orders, does not call
``decide()``, and does not touch drafts/approvals directly (the S5 approval chain
links after the signal row exists).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import psycopg

DEFAULT_HEAT = Decimal("0.01")  # 1% NAV (D4)


@dataclass
class SignalInput:
    live_case_id: str
    symbol: str
    entry: Decimal
    stops: list[Decimal]           # MAE-derived adverse-excursion DEPTHS (distance), ascending
    nav: Decimal
    tp_zone: Decimal
    expected_r: Decimal | None
    expected_dur: str | None
    top3_matches: list[dict]       # [{case_id, score}]
    red_flags: list[str]
    beta: Decimal | None = None   # beta(SPY), optional


def mae_stop(drawdowns: list[Decimal], percentile: Decimal = Decimal("0.9")) -> Decimal | None:
    """MAE-derived stop = the given percentile of matched-case adverse excursions.

    ``drawdowns`` are positive numbers (depth of adverse excursion from entry).
    Uses (n-1)*percentile index (nearest-rank, the standard percentile). Returns
    None when the list is empty (honest, never a guessed level).
    """
    if not drawdowns:
        return None
    s = sorted(drawdowns)
    n = len(s)
    idx = min(n - 1, int(round((n - 1) * float(percentile))))
    return s[idx]


def size_position(nav: Decimal, entry: Decimal, stop: Decimal, target_heat: Decimal = DEFAULT_HEAT) -> tuple[int, Decimal, Decimal, Decimal]:
    """§7.1: qty = floor((NAV × heat) / |entry − stop|); notional = entry × qty;
    risk = |entry − stop| × qty; heat = risk / NAV."""
    spread = abs(entry - stop)
    if spread <= 0 or nav <= 0:
        return 0, Decimal(0), Decimal(0), Decimal(0)
    raw_qty = (nav * target_heat) / spread
    qty = int(raw_qty)  # floor toward zero for a short works via int()
    if qty == 0:
        return 0, Decimal(0), Decimal(0), Decimal(0)
    notional = entry * qty
    risk = spread * qty
    heat = risk / nav
    return qty, notional, risk, heat


def build_signal(inp: SignalInput) -> dict | None:
    """Assemble a signal payload. Returns None when the MAE stop is unavailable
    (insufficient matched cases) — never a fabricated stop.

    Stop PRICE for a short = entry + MAE adverse-excursion depth (price rises
    against the short). TP (SMA50) is below entry.
    """
    mae_depth = mae_stop(inp.stops)
    if mae_depth is None:
        return None
    stop = inp.entry + mae_depth  # short: stop above entry
    qty, notional, risk, heat = size_position(inp.nav, inp.entry, stop)
    beta_notional = (notional * inp.beta) if inp.beta is not None else None
    return {
        "live_case_id": inp.live_case_id,
        "symbol": inp.symbol,
        "direction": "SHORT",
        "entry": inp.entry,
        "stop": stop,
        "tp_zone": inp.tp_zone,
        "qty": qty,
        "notional": notional,
        "risk": risk,
        "heat": heat,
        "beta_notional": beta_notional,
        "entry_method": "GTC_LIMIT",
        "top3_matches": json.dumps(inp.top3_matches),
        "expected_r": inp.expected_r,
        "expected_dur": inp.expected_dur,
        "red_flags": inp.red_flags,
        "status": "PENDING",
    }


def store_signal(conn: psycopg.Connection, sig: dict) -> None:
    """Upsert one PENDING signal row keyed by (live_case_id, symbol)."""
    signal_id = f"{sig['live_case_id']}:{sig['symbol']}"
    conn.execute(
        """
        INSERT INTO sma_signals (signal_id, live_case_id, symbol, direction, entry,
            stop, tp_zone, qty, notional, risk, heat, beta_notional, entry_method,
            top3_matches, expected_r, expected_dur, red_flags, draft_id, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, %s)
        ON CONFLICT (live_case_id, symbol) DO UPDATE SET
            entry = EXCLUDED.entry, stop = EXCLUDED.stop, qty = EXCLUDED.qty,
            risk = EXCLUDED.risk, heat = EXCLUDED.heat, status = EXCLUDED.status,
            expected_r = EXCLUDED.expected_r
        """,
        (
            signal_id,
            sig["live_case_id"],
            sig["symbol"],
            sig["direction"],
            sig["entry"],
            sig["stop"],
            sig["tp_zone"],
            sig["qty"],
            sig["notional"],
            sig["risk"],
            sig["heat"],
            sig["beta_notional"],
            sig["entry_method"],
            sig["top3_matches"],
            sig["expected_r"],
            sig["expected_dur"],
            sig["red_flags"],
            sig["status"],
        ),
    )


def matched_case_drawdowns(conn: psycopg.Connection, matched_ids: list[str]) -> list[Decimal]:
    """For each matched case, the worst adverse excursion from entry = max(entry − low)
    across its frames (a short's pain as price rises). Positive numbers."""
    if not matched_ids:
        return []
    ids = ",".join(f"'{i}'" for i in matched_ids)
    rows = conn.execute(
        f"""
        SELECT case_id, low, close FROM sma_case_frames
        WHERE case_id IN ({ids}) AND case_day >= 0
        ORDER BY case_id, case_day
        """
    ).fetchall()
    by_case: dict[str, list[Decimal]] = {}
    for case_id, low, close in rows:
        by_case.setdefault(case_id, []).append(Decimal(low))
    # entry ≈ first frame's close; adverse = max(entry − low) within the case
    drawdowns: list[Decimal] = []
    for case_id, lows in by_case.items():
        # entry unknown here; use first close as entry proxy
        first_close = None
        for case_id2, low, close in rows:
            if case_id2 == case_id and first_close is None:
                first_close = Decimal(close)
                break
        if first_close is None:
            continue
        worst = max((Decimal(0), first_close - min(lows)))
        if worst > 0:
            drawdowns.append(worst)
    return sorted(drawdowns)
