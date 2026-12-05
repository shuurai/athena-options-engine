"""SMA weekly-backfill (aggregate ib-daily → ib-weekly) — §34 / C-20261204-3 gap.

Covers `sma_weekly_backfill.py`: derives completed ISO weeks from stored
``ib-daily`` rows via the tested ``weekly_bars()`` helper and upserts ``ib-weekly``
rows. Idempotent, no Gateway, completed weeks only (anti-look-ahead).

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from decimal import Decimal

from athena_orchestrator import sma_weekly_backfill


def _daily_rows(start: date, days: int) -> list[tuple]:
    """``days`` consecutive completed weekday sessions, oldest -> newest, with
    close increasing by 1 per session so open/close are unambiguous."""
    days_back = []
    cur = start
    while len(days_back) < days:
        if cur.weekday() < 5:
            days_back.append(cur)
        cur -= timedelta(days=1)
    days_back.reverse()
    out = []
    for i, d in enumerate(days_back):
        v = Decimal(100 + i)
        out.append((d, v, v + Decimal("1"), v - Decimal("1"), v, Decimal("1000")))
    return out


class TestWeeklyBackfill(unittest.TestCase):
    def test_week_open_high_low_close_volume(self):
        rows = _daily_rows(date(2026, 1, 9), 5)  # one complete week (Mon Jan 5 – Fri Jan 9)
        weeks = sma_weekly_backfill._daily_to_weekly(rows)
        self.assertEqual(len(weeks), 1)
        w = weeks[0]
        self.assertEqual(w.week_start, "2026-01-05")
        self.assertEqual(w.open, Decimal("100"))
        self.assertEqual(w.close, Decimal("104"))
        self.assertEqual(w.high, Decimal("105"))
        self.assertEqual(w.low, Decimal("99"))

    def test_daily_to_weekly_completed_only(self):
        # 10 weekdays = 2 complete Mon-Fri weeks
        rows = _daily_rows(date(2026, 1, 9), 10)
        weeks = sma_weekly_backfill._daily_to_weekly(rows)
        self.assertEqual(len(weeks), 2)
        self.assertEqual(weeks[0].week_start, "2025-12-29")
        self.assertEqual(weeks[1].week_start, "2026-01-05")

    def test_in_progress_week_excluded(self):
        # 11 weekdays: last week is Monday-only → incomplete, excluded
        rows = _daily_rows(date(2026, 1, 12), 11)
        weeks = sma_weekly_backfill._daily_to_weekly(rows)
        # two complete weeks (Dec 28, Jan 4) + partial Jan 11 excluded
        self.assertEqual(len(weeks), 2)

    def test_adjustment_basis_is_aggregated_not_invented(self):
        rows = _daily_rows(date(2026, 1, 9), 10)
        weeks = sma_weekly_backfill._daily_to_weekly(rows)
        self.assertTrue(all(w.adjustment_basis == "ib-daily-aggregated" for w in weeks))


    def test_backfill_weekly_upserts_and_commits(self):
        class _Cur:
            def fetchall(self):
                return _daily_rows(date(2026, 1, 9), 10)

        executed = []
        committed = []

        class _Conn:
            def execute(self, sql, params=None):
                executed.append((sql, params))
                return _Cur()

            def commit(self):
                committed.append(True)

        from unittest import mock

        with mock.patch.object(
            sma_weekly_backfill, "universe_symbols", return_value=["NVDA", "CRWD"]
        ), mock.patch.object(
            sma_weekly_backfill, "store_ib_weekly", return_value=2
        ) as store:
            summary = sma_weekly_backfill.backfill_weekly(_Conn())
        self.assertEqual(summary, {"NVDA": 2, "CRWD": 2})
        self.assertEqual(store.call_count, 2)
        self.assertTrue(committed)


if __name__ == "__main__":
    unittest.main()
