"""SMA weekly-bar backfill (§22 R1/R2, §34 — fills the C-20261204-3 gap).

Derives ``ib-weekly`` rows from the already-stored ``ib-daily`` bars using the
tested ``weekly_bars()`` aggregation (P4). This is the *aggregate* path of R2 —
the SMA source of truth for 52-week windows until/unless an ``ib-weekly`` broker
pull (R1's two-pull ADJUSTED_LAST design) is added separately.

Contrast with ``backfill._run()`` (which pulls *daily* bars for the watchlist):
this exporter walks the **SMA universe** (``sma_universe.py``) and derives weekly
bars from whatever ``ib-daily`` rows already exist — no IB Gateway connection, no
pacing, no network. It is idempotent: ``store_ib_weekly`` upserts in place.

It persists completed weeks only (``weekly_bars().complete``), so the in-progress
week never enters the 52-week window (anti-look-ahead, §2.1 / §22 R2).
"""

from __future__ import annotations

import logging
from datetime import date

import psycopg

from athena_orchestrator.sma_bars import WeeklyRow, store_ib_weekly
from athena_orchestrator.sma_verdicts import universe_symbols

log = logging.getLogger("athena.sma-weekly")


def _ib_daily_rows(conn: psycopg.Connection, symbol: str) -> list[tuple]:
    return conn.execute(
        """
        SELECT ts::date, open, high, low, close, volume
        FROM market_bars
        WHERE symbol = %s AND source = 'ib-daily'
        ORDER BY ts ASC
        """,
        (symbol.upper(),),
    ).fetchall()


def _daily_to_weekly(rows: list[tuple]) -> list[WeeklyRow]:
    from athena_strategy.weekly import weekly_bars
    from decimal import Decimal

    daily = [(r[0], Decimal(r[1]), Decimal(r[2]), Decimal(r[3]), Decimal(r[4]), Decimal(r[5])) for r in rows]
    if not daily:
        return []
    as_of = daily[-1][0]
    weeks = weekly_bars(daily, as_of=as_of)
    out: list[WeeklyRow] = []
    for w in weeks:
        if not w.complete:
            continue
        out.append(
            WeeklyRow(
                week_start=w.week_start.isoformat(),
                open=w.open,
                high=w.high,
                low=w.low,
                close=w.close,
                volume=w.volume,
                # aggregation path -> basis is 'ib-daily-aggregated', never invented
                adjustment_basis="ib-daily-aggregated",
            )
        )
    return out


def backfill_weekly(conn: psycopg.Connection, symbols: list[str] | None = None) -> dict:
    """Derive + upsert ``ib-weekly`` rows for every SMA universe symbol.

    Returns {symbol: weeks_written}. Uses only already-committed ``ib-daily`` rows.
    """
    names = symbols if symbols is not None else universe_symbols()
    summary: dict[str, int] = {}
    for raw in names:
        symbol = str(raw or "").strip().upper()
        if not symbol:
            continue
        try:
            daily = _ib_daily_rows(conn, symbol)
            weekly = _daily_to_weekly(daily)
            written = store_ib_weekly(conn, symbol, weekly)
            summary[symbol] = written
            if written:
                log.info("sma weekly symbol=%s weeks=%s", symbol, written)
        except Exception as exc:
            log.info("sma weekly symbol=%s error=%s", symbol, exc.__class__.__name__)
            summary[symbol] = 0
    conn.commit()
    return summary


def start_sma_weekly_backfill(database_url: str) -> None:
    """Entry point mirroring ``backfill.start_history_backfill`` — a daemon thread
    that derives weekly bars and returns. No Gateway needed."""
    import threading

    def _run():
        from athena_store import connect

        with connect(database_url) as conn:
            summary = backfill_weekly(conn)
            total = sum(summary.values())
            log.info("sma weekly backfill symbols=%s weeks=%s", len(summary), total)

    threading.Thread(target=_run, daemon=True, name="sma-weekly-backfill").start()
