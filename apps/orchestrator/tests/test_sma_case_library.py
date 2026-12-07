"""SMA case-library parser (§34 S2 batch).

Covers `sma_case_library.py`: runs the §2.2 state machine over completed weekly
bars, opens cases at SETUP, tags path/duration, closes at SUCCESS/EXTENDED, and
emits `sma_cases` + `sma_case_frames` rows. Pure, deterministic, no signals.

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from decimal import Decimal

from athena_orchestrator import sma_case_library as cl


def _bars(n: int, trend: str = "hill-drop") -> list[cl.WeeklyBar]:
    """Build ``n`` weekly bars: a long climb (hill), then a drop. Each bar has a
    flat body (open == close) with a wide low that dips ~10 below close, so the
    SETUP "first touch from above" (low ≤ SMA20×1.01 while close > SMA20) actually
    fires — matching §2.2's real mechanics."""
    bars = []
    start = date(2024, 1, 1)
    for i in range(n):
        d = start + timedelta(weeks=i)
        if i < 60:
            close = Decimal(100 + i * 1.2)
        else:
            close = Decimal(172 - (i - 60) * 1.6)
        bars.append(
            cl.WeeklyBar(
                week_start=d.isoformat(),
                open=close,
                high=close + Decimal("2"),
                low=close - Decimal("10"),
                close=close,
            )
        )
    return bars


class TestParseCases(unittest.TestCase):
    def test_history_short_returns_empty(self):
        bars = _bars(30)
        self.assertEqual(cl.parse_symbol_cases("NVDA", bars), [])

    def test_hill_drop_produces_success_case(self):
        bars = _bars(80)
        cases = cl.parse_symbol_cases("NVDA", bars)
        self.assertTrue(cases, "expected at least one completed case")
        last = cases[-1]
        self.assertEqual(last.symbol, "NVDA")
        self.assertIn(last.outcome, ("SUCCESS", "EXTENDED"))
        self.assertEqual(last.duration_label, "EXTENDED")  # 26+ weeks long-drop
        self.assertTrue(last.frames)

    def test_case_frames_normalized(self):
        bars = _bars(80)
        cases = cl.parse_symbol_cases("NVDA", bars)
        for c in cases:
            for f in c.frames:
                # normalized = (close - sma20)/sma20*100, or None when sma20 missing
                if f.normalized is not None:
                    self.assertIsInstance(f.normalized, Decimal)

    def test_duration_buckets(self):
        self.assertEqual(cl._duration(4), "SHORT")
        self.assertEqual(cl._duration(10), "MID")
        self.assertEqual(cl._duration(20), "LONG")
        self.assertEqual(cl._duration(30), "EXTENDED")

    def test_path_heuristic_clean_drop(self):
        frames = [
            cl.CaseFrame(0, "d", Decimal(100), Decimal(101), Decimal(99), Decimal(100), None, None, None, None),
            cl.CaseFrame(1, "d", Decimal(100), Decimal(101), Decimal(99), Decimal(98), None, None, None, None),
        ]
        case = cl.ParsedCase("X", "d", None, "d", "SUCCESS", "SHORT", "", frames=frames)
        self.assertEqual(cl._path(case, []), "CLEAN_DROP")

    def test_case_id_stable(self):
        case = cl.ParsedCase("NVDA", "2024-01-01", None, "2024-03-01", "SUCCESS", "SHORT", "CLEAN_DROP")
        self.assertEqual(cl._case_id(case), "NVDA:2024-01-01")


class TestStoreCase(unittest.TestCase):
    def test_store_case_upserts(self):
        rows = []

        class _Cur:
            def fetchall(self):
                return []

        class _Conn:
            def execute(self, sql, params=None):
                rows.append((sql, params))
                return _Cur()

            def commit(self):
                pass

        case = cl.ParsedCase(
            "NVDA", "2024-01-01", "2024-01-15", "2024-03-01", "SUCCESS", "MID",
            "RE_TEST_DROP",
            frames=[cl.CaseFrame(0, "2024-01-01", Decimal(100), Decimal(101), Decimal(99), Decimal(100), Decimal(100), Decimal(99), Decimal(98), None)],
        )
        cl.store_case(_Conn(), case)
        # one sma_cases insert + one sma_case_frames insert
        self.assertEqual(len(rows), 2)
        self.assertIn("sma_cases", rows[0][0])
        self.assertIn("sma_case_frames", rows[1][0])


if __name__ == "__main__":
    unittest.main()
