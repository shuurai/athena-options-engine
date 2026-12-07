"""SMA case-library parser (§34 S2 batch, ``athena_orchestrator``).

Builds the completed Case library from real weekly bars: walks each symbol's
completed ``ib-weekly`` (or aggregate) weekly closes, runs the §2.2 state machine,
opens a case at ``SETUP`` (first touch of SMA20 from above, 1% tolerance), tags the
path / duration / labels, and closes at ``SUCCESS`` (weekly low ≤ SMA50) or
``EXTENDED`` (> 26 weeks). Each frame stores the weekly OHLCV + SMA context +
``(close − SMA20)/SMA20 × 100`` normalized value.

This is a pure, deterministic transform over stored bars. It persists
``sma_cases`` + ``sma_case_frames`` ONLY; it emits no signal, no match, no order,
no forecast. Completed cases only — the in-progress week never enters (I2).

Frame anchor (§6.1 / D2): ``SETUP`` is case-day 0; when a ``TRIGGERED`` week exists
its frames are numbered relative to setup (pre-trigger negative is NOT modelled
here for the historical library — setup-day 0 is the library's canonical anchor,
matching the mock's 52-week window). This is documented, not hidden.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import psycopg

from athena_orchestrator.sma_bars import load_ib_weekly

# §2.3 duration thresholds (weeks)
_DURATION = [("SHORT", 8), ("MID", 16), ("LONG", 26)]


def _trailing_mean(values: list[Decimal], window: int) -> list[Decimal | None]:
    out: list[Decimal | None] = []
    for i in range(len(values)):
        n = min(window, i + 1)
        out.append(sum(values[i - n + 1 : i + 1], Decimal(0)) / n)
    return out


@dataclass
class WeeklyBar:
    week_start: str  # ISO date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass
class CaseFrame:
    case_day: int
    ts: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    sma20: Decimal | None
    sma50: Decimal | None
    sma200: Decimal | None
    normalized: Decimal | None


@dataclass
class ParsedCase:
    symbol: str
    setup_date: str
    trigger_date: str | None
    close_date: str
    outcome: str
    duration_label: str
    path: str
    frames: list[CaseFrame] = field(default_factory=list)


def _slope3(values: list[Decimal]) -> Decimal:
    """3-point linear-regression slope (per week), §2.2 WATCH gate."""
    if len(values) < 3:
        return Decimal(0)
    ys = values[-3:]
    xs = [Decimal(-1), Decimal(0), Decimal(1)]
    n = Decimal(3)
    sx = sum(xs, Decimal(0))
    sy = sum(ys, Decimal(0))
    sxy = sum((x * y for x, y in zip(xs, ys)), Decimal(0))
    sxx = sum((x * x for x in xs), Decimal(0))
    denom = n * sxx - sx * sx
    if denom == 0:
        return Decimal(0)
    return (n * sxy - sx * sy) / denom


def _smoothed_sma20(values: list[Decimal]) -> list[Decimal | None]:
    return _trailing_mean(values, 20)


def parse_symbol_cases(symbol: str, weekly: list[WeeklyBar]) -> list[ParsedCase]:
    """Run the §2.2 state machine over completed weekly bars, returning cases."""
    if len(weekly) < 60:  # history_short gate (§2.4) — need enough to form SMA50
        return []

    closes = [w.close for w in weekly]
    sma20 = _smoothed_sma20(closes)
    sma50 = _trailing_mean(closes, 50)
    sma200 = _trailing_mean(closes, 200)

    cases: list[ParsedCase] = []
    cur: ParsedCase | None = None

    for i, w in enumerate(weekly):
        s20 = sma20[i]
        s50 = sma50[i]
        if s20 is None or s50 is None:
            continue

        if cur is None:
            # WATCH gate: SMA20 > SMA50 and rising slope and price above SMA20
            slope = _slope3(closes[max(0, i - 2) : i + 1])
            if s20 > s50 and slope > 0 and w.close > s20:
                # SETUP: first touch from above (weekly low <= SMA20 * 1.01)
                if w.low <= s20 * Decimal("1.01"):
                    cur = ParsedCase(
                        symbol=symbol,
                        setup_date=w.week_start,
                        trigger_date=None,
                        close_date="",
                        outcome="IN_PROGRESS",
                        duration_label="",
                        path="",
                    )
                    cur.frames.append(_frame(cur, i, weekly, sma20, sma50, sma200))
                # else: WATCH (hill forming), no case yet
            continue

        # inside a case
        cur.frames.append(_frame(cur, i, weekly, sma20, sma50, sma200))
        # TRIGGERED: close below SMA20 (bearish confirm)
        if cur.trigger_date is None and w.close < s20:
            cur.trigger_date = w.week_start
        # completion: weekly low <= SMA50 -> SUCCESS; or > 26 weeks -> EXTENDED
        weeks_since = (i - _setup_index(cur, weekly)) + 1
        if s50 is not None and w.low <= s50:
            cur.close_date = w.week_start
            cur.outcome = "EXTENDED" if weeks_since > 26 else "SUCCESS"
            cur.duration_label = _duration(weeks_since)
            cur.path = _path(cur, weekly)
            cases.append(cur)
            cur = None
        elif weeks_since > 26:
            cur.close_date = w.week_start
            cur.outcome = "EXTENDED"
            cur.duration_label = "EXTENDED"
            cur.path = _path(cur, weekly)
            cases.append(cur)
            cur = None

    if cur is not None:
        # an open (never-completed) case is NOT written to the completed library;
        # it is discarded here (live cases are tracked by S3 LiveScanner, not the parser).
        pass
    return cases


def _setup_index(case: ParsedCase, weekly: list[WeeklyBar]) -> int:
    for idx, w in enumerate(weekly):
        if w.week_start == case.setup_date:
            return idx
    return 0


def _frame(case, i, weekly, sma20, sma50, sma200) -> CaseFrame:
    w = weekly[i]
    s20 = sma20[i]
    norm = None
    if s20 is not None and s20 != 0:
        norm = (w.close - s20) / s20 * Decimal(100)
    return CaseFrame(
        case_day=i - _setup_index(case, weekly),
        ts=w.week_start,
        open=w.open,
        high=w.high,
        low=w.low,
        close=w.close,
        sma20=s20,
        sma50=sma50[i],
        sma200=sma200[i] if sma200 and i < len(sma200) else None,
        normalized=norm,
    )


def _duration(weeks: int) -> str:
    for label, thr in _DURATION:
        if weeks < thr:
            return label
    return "EXTENDED"


def _path(case: ParsedCase, weekly: list[WeeklyBar]) -> str:
    """Heuristic path label from the frame closes (§2.3)."""
    closes = [f.close for f in case.frames]
    if len(closes) < 3:
        return "CLEAN_DROP"
    # count bearish closes (close < open) as "down weeks"
    down = sum(1 for f in case.frames if f.close < f.open)
    # a re-test = a rally (up week) after the trigger followed by another down
    has_bounce = any(f.close > f.open for f in case.frames if case.trigger_date and f.ts > case.trigger_date)
    if down <= 2 and not has_bounce:
        return "CLEAN_DROP"
    if has_bounce:
        return "RE_TEST_DROP"
    if down >= 10:
        return "SLOW_GRIND"
    return "GRIND_THEN_DROP"


def store_case(conn: psycopg.Connection, case: ParsedCase) -> None:
    conn.execute(
        """
        INSERT INTO sma_cases (case_id, symbol, version, setup_date, trigger_date,
            close_date, outcome, duration_label, path, hill, environment, touch_style,
            adjustment_basis, frames)
        VALUES (%s, %s, 'sma-weekly-v1', %s, %s, %s, %s, %s, %s, %s, %s, %s, 'ib-daily-aggregated', %s)
        ON CONFLICT (case_id) DO UPDATE SET
            outcome = EXCLUDED.outcome, duration_label = EXCLUDED.duration_label,
            path = EXCLUDED.path, frames = EXCLUDED.frames
        """,
        (
            _case_id(case),
            case.symbol,
            case.setup_date,
            case.trigger_date,
            case.close_date,
            case.outcome,
            case.duration_label,
            case.path,
            None,  # hill
            None,  # environment
            None,  # touch_style
            len(case.frames),
        ),
    )
    for f in case.frames:
        conn.execute(
            """
            INSERT INTO sma_case_frames (case_id, case_day, ts, open, high, low, close,
                volume, sma20, sma50, sma200, normalized, preview)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, false)
            ON CONFLICT (case_id, case_day) DO UPDATE SET
                close = EXCLUDED.close, normalized = EXCLUDED.normalized
            """,
            (
                _case_id(case),
                f.case_day,
                f.ts,
                f.open,
                f.high,
                f.low,
                f.close,
                f.sma20,
                f.sma50,
                f.sma200,
                f.normalized,
            ),
        )


def _case_id(case: ParsedCase) -> str:
    # stable, deterministic: SYMBOL·setupDate
    return f"{case.symbol}:{case.setup_date}"


def build_library(conn: psycopg.Connection, symbols: list[str] | None = None) -> dict[str, int]:
    """Parse every SMA universe symbol and persist completed cases.

    Returns {symbol: cases_written}. Idempotent (upsert by case_id).
    """
    from athena_orchestrator.sma_verdicts import universe_symbols

    names = symbols if symbols is not None else universe_symbols()
    summary: dict[str, int] = {}
    for raw in names:
        symbol = str(raw or "").strip().upper()
        if not symbol:
            continue
        try:
            rows = load_ib_weekly(conn, symbol, limit=150)
            weekly = [WeeklyBar(week_start=r[0], open=r[1], high=r[2], low=r[3], close=r[4]) for r in rows]
            cases = parse_symbol_cases(symbol, weekly)
            for c in cases:
                store_case(conn, c)
            summary[symbol] = len(cases)
        except Exception:
            summary[symbol] = 0
    conn.commit()
    return summary
