"""SMA weekly-bar persistence (§22 R1/R2/R3, ``athena_orchestrator``).

Weekly bars reuse ``market_bars`` with ``source='ib-weekly'``, ``ts`` = Monday
00:00 UTC of the ISO week (``weekly_bars().week_start``). No new bars table, no
``ALTER TABLE`` (R1).

The writer takes IBKR weekly OHLCV tuples ``(week_start, open, high, low, close,
volume, adjustment_basis)`` and upserts them in place. Adjustment honesty (R3) is
the caller's duty — this module records ``adjustment_basis`` as a declared fact
and NEVER invents one. Completed weeks only (R2): the caller filters to
``complete=True`` before writing.

This module does NOT speak to IB itself: pulling and scaling happen in the
scan/pull layer, so this stays a thin, testable persistence primitive.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

import psycopg

UTC = timezone.utc

_SOURCE = "ib-weekly"


@dataclass(frozen=True)
class WeeklyRow:
    week_start: str  # ISO date 'YYYY-MM-DD'
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    adjustment_basis: str | None


def _ts(iso_date: str) -> datetime:
    year, month, day = (int(p) for p in iso_date.split("-"))
    return datetime(year, month, day, tzinfo=UTC)


def store_ib_weekly(conn: psycopg.Connection, symbol: str, rows: list[WeeklyRow]) -> int:
    """Upsert ``ib-weekly`` rows for one symbol. Same week + source updates in place.

    Returns the number of rows written (not counted rows). ``symbol`` is uppercased.
    """
    written = 0
    symbol = symbol.upper()
    for row in rows:
        conn.execute(
            """
            INSERT INTO market_bars (symbol, ts, open, high, low, close, volume, source)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'ib-weekly')
            ON CONFLICT (symbol, ts, source) DO UPDATE SET
                open = EXCLUDED.open,
                high = EXCLUDED.high,
                low = EXCLUDED.low,
                close = EXCLUDED.close,
                volume = EXCLUDED.volume
            """,
            (
                symbol,
                _ts(row.week_start),
                row.open,
                row.high,
                row.low,
                row.close,
                row.volume,
            ),
        )
        written += 1
    return written


def load_ib_weekly(
    conn: psycopg.Connection, symbol: str, limit: int = 52
) -> list[tuple[str, Decimal, Decimal, Decimal, Decimal, Decimal]]:
    """Completed ``ib-weekly`` bars, oldest first, at most ``limit`` weeks.

    Returns ``(week_start_iso, open, high, low, close, volume)`` tuples.
    """
    conn.execute(
        """
        SELECT ts::date, open, high, low, close, volume
        FROM market_bars
        WHERE symbol = %s AND source = 'ib-weekly'
        ORDER BY ts DESC
        LIMIT %s
        """,
        (symbol.upper(), limit),
    )
    rows = conn.fetchall()
    rows.reverse()
    return [
        (row[0].isoformat(), Decimal(row[1]), Decimal(row[2]), Decimal(row[3]), Decimal(row[4]), Decimal(row[5]))
        for row in rows
    ]
