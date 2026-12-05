"""SMA universe suitability verdicts (§22 R9, ``athena_orchestrator``).

Computes and persists one daily row per symbol into ``sma_universe_verdicts``.
Verdict computation is data-only: it reads ``market_bars`` (``ib-weekly`` /
``ib-daily``) and the frozen tier config, computes trailing SMA20/SMA50 and the
3-week SMA20 slope, and records suitability + reason codes. It emits NO signal,
NO order, NO TradeRequest, and does NOT build the Case library (§22.3 / §34.5).

Unsuitable symbols stay visible with reason codes (§2.4). Values IB cannot supply
(borrow fee, short locate) are recorded as ``None``/``unknown``, never guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import psycopg

from athena_orchestrator.sma_universe import normalized_universe, scanner_universe, WATCH_ONLY_BELOW_SMA50


def trailing_mean(values: list[Decimal], window: int) -> list[Decimal | None]:
    """Trailing mean with a partial window for the first ``window-1`` values, so an
    SMA exists from the first bar (mirrors the mock's honest warm-up)."""
    out: list[Decimal | None] = []
    for i in range(len(values)):
        n = min(window, i + 1)
        window_sum = sum(values[i - n + 1 : i + 1], Decimal(0))
        out.append(window_sum / n)
    return out


def sma_slope_3w(sma20: list[Decimal | None]) -> Decimal | None:
    """Slope of SMA20 over the last 3 available values (points per week)."""
    vals = [v for v in sma20 if v is not None]
    if len(vals) < 2:
        return None
    a, b = vals[-2], vals[-1]
    return b - a


def _below_sma50(closes: list[Decimal]) -> bool:
    if len(closes) < 50:
        return False
    sma50 = sum(closes[-50:], Decimal(0)) / 50
    return closes[-1] < sma50


def compute_verdict(
    symbol: str,
    tier: str,
    scope: str,
    weight: float,
    closes: list[Decimal],
    weekly_count: int,
    daily_count: int,
    adjustment_basis: str | None,
    *,
    adv_usd: Decimal | None = None,
    borrow_fee_pct: Decimal | None = None,
    short_locate: bool | None = None,
    earnings_next: date | None = None,
    earnings_near: bool = False,
) -> dict:
    """Assemble one verdict row. ``closes`` is the weekly adjusted-close series
    (oldest first). Suitability follows the §2.4 gates that can be evaluated from
    bars alone; liquidity/borrow/earnings gaps are recorded as reason codes too.
    """
    reasons: list[str] = []
    if weekly_count < 104:
        reasons.append("history_short")
    if scope == "watch_only":
        reasons.append("watch_only")
    if symbol in WATCH_ONLY_BELOW_SMA50 or _below_sma50(closes):
        reasons.append("below_sma50")
    if adjustment_basis is None:
        reasons.append("adjustment_unavailable")
    if borrow_fee_pct is not None and borrow_fee_pct >= 3.0:
        reasons.append("borrow_expensive")
    if short_locate is False:
        reasons.append("no_borrow")
    if earnings_near:
        reasons.append("earnings_near")

    sma20 = trailing_mean(closes, 20)
    sma50 = trailing_mean(closes, 50)
    suitable = scope == "active" and not reasons

    return {
        "symbol": symbol,
        "tier": tier,
        "scope": scope,
        "suitable": suitable,
        "reasons": reasons,
        "score_weight": weight,
        "weekly_bars": weekly_count,
        "daily_bars": daily_count,
        "adjustment_basis": adjustment_basis,
        "sma20": sma20[-1] if sma20 and sma20[-1] is not None else None,
        "sma50": sma50[-1] if sma50 and sma50[-1] is not None else None,
        "sma20_slope3w": sma_slope_3w(sma20),
        "adv_usd": adv_usd,
        "borrow_fee_pct": borrow_fee_pct,
        "short_locate": short_locate,
        "earnings_next": earnings_next,
    }


def store_verdict(conn: psycopg.Connection, verdict: dict, as_of: date) -> None:
    """Upsert one verdict row keyed by (symbol, as_of)."""
    conn.execute(
        """
        INSERT INTO sma_universe_verdicts (
            symbol, as_of, tier, scope, suitable, reasons, score_weight,
            weekly_bars, daily_bars, adjustment_basis,
            sma20, sma50, sma20_slope3w,
            adv_usd, borrow_fee_pct, short_locate, earnings_next
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (symbol, as_of) DO UPDATE SET
            tier = EXCLUDED.tier, scope = EXCLUDED.scope, suitable = EXCLUDED.suitable,
            reasons = EXCLUDED.reasons, score_weight = EXCLUDED.score_weight,
            weekly_bars = EXCLUDED.weekly_bars, daily_bars = EXCLUDED.daily_bars,
            adjustment_basis = EXCLUDED.adjustment_basis,
            sma20 = EXCLUDED.sma20, sma50 = EXCLUDED.sma50,
            sma20_slope3w = EXCLUDED.sma20_slope3w,
            adv_usd = EXCLUDED.adv_usd, borrow_fee_pct = EXCLUDED.borrow_fee_pct,
            short_locate = EXCLUDED.short_locate, earnings_next = EXCLUDED.earnings_next
        """,
        (
            verdict["symbol"],
            as_of,
            verdict["tier"],
            verdict["scope"],
            verdict["suitable"],
            verdict["reasons"],
            verdict["score_weight"],
            verdict["weekly_bars"],
            verdict["daily_bars"],
            verdict["adjustment_basis"],
            verdict["sma20"],
            verdict["sma50"],
            verdict["sma20_slope3w"],
            verdict["adv_usd"],
            verdict["borrow_fee_pct"],
            verdict["short_locate"],
            verdict["earnings_next"],
        ),
    )


def universe_symbols() -> list[str]:
    """All deduped universe symbols (every tier), alias-normalized."""
    return list(normalized_universe().keys())


def active_symbols() -> list[str]:
    """Scanner universe (Tier 1+2+3), alias-normalized (§15.2 rule 1)."""
    return scanner_universe()
