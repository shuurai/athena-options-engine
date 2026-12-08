"""SMA case detail (click-into-stock) UI pass (§34).

Covers `sma_case_detail.py`: renders the case detail from real sma_cases /
sma_matches / sma_forecast / sma_signals, links the dashboard rows to /case, and
registers the /case route. Read-only, no fixtures.

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from athena_orchestrator import sma_case_detail as cd


class _Cur:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


class TestLiveCase(unittest.TestCase):
    def test_no_case_returns_none(self):
        class _Conn:
            def execute(self, sql, params=()):
                return _Cur([])

        self.assertIsNone(cd.live_case(_Conn(), "NVDA"))

    def test_live_case_maps(self):
        class _Conn:
            def execute(self, sql, params=()):
                return _Cur([("NVDA:2026-01-01", "NVDA", date(2026, 1, 1),
                              date(2026, 1, 15), None, "IN_PROGRESS", "", "RE_TEST_DROP", 20)])

        case = cd.live_case(_Conn(), "NVDA")
        self.assertEqual(case["case_id"], "NVDA:2026-01-01")
        self.assertEqual(case["path"], "RE_TEST_DROP")
        self.assertEqual(case["outcome"], "IN_PROGRESS")

    def test_top10_sorted(self):
        class _Conn:
            def execute(self, sql, params=()):
                return _Cur([(1, "C1", 0.9), (2, "C2", 0.8)])

        matches = cd.top10_matches(_Conn(), "LIVE")
        self.assertEqual([m["rank"] for m in matches], [1, 2])
        self.assertEqual(matches[0]["case_id"], "C1")


class TestRender(unittest.TestCase):
    def _conn(self, *, case=None, matches=(), fc=None, sig=None):
        class _Conn:
            def execute(self, sql, params=()):
                s = sql.lower()
                if "from sma_cases" in s and "outcome = 'in_progress'" in s:
                    return _Cur([case] if case else [])
                if "from sma_matches" in s:
                    return _Cur(matches)
                if "from sma_forecast" in s:
                    return _Cur([fc] if fc else [])
                if "from sma_signals" in s and "where symbol" in s:
                    return _Cur([sig] if sig else [])
                if "from market_bars" in s:
                    return _Cur([])  # no weekly bars → empty chart
                return _Cur([])

        return _Conn()

    def test_render_no_case_no_bars(self):
        # no live case, no bars → still renders a valid page with honest empties
        html = cd.render_case_detail(self._conn(), "NVDA")
        self.assertIn('class="case-detail"', html)
        self.assertIn("NVDA", html)

    def test_render_with_signal_and_verbal(self):
        case = ("NVDA:2026-01-01", "NVDA", date(2026, 1, 1), date(2026, 1, 15),
                None, "IN_PROGRESS", "", "RE_TEST_DROP", 20)
        matches = [(1, "C1", Decimal("0.9")), (2, "C2", Decimal("0.8"))]
        fc = (Decimal("6"), Decimal("5"), Decimal("1.8"), Decimal("59"), "MID")
        sig = ("NVDA:2026-01-01:NVDA", "SHORT", Decimal("50"), Decimal("59"),
               Decimal("40"), 200, Decimal("0.01"), Decimal("1.8"),
               ["EARNINGS_NEAR"], "PENDING")
        html = cd.render_case_detail(self._conn(case=case, matches=matches, fc=fc, sig=sig), "NVDA")
        self.assertIn("RE_TEST_DROP", html)
        self.assertIn("VERBAL NOTE", html)
        self.assertIn("PENDING", html)
        self.assertIn("#1", html)  # top-10 rank


if __name__ == "__main__":
    unittest.main()
