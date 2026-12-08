"""SMA AI verbal recommender + weekly report (§5.3, §8, S6).

Covers `sma_verbal.py`: the bounded verbal note (quotes engine numbers, invents
none) and the read-only weekly report aggregation. No LLM call, no orders.

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from athena_orchestrator import sma_verbal as sv


class TestVerbalNote(unittest.TestCase):
    def _args(self, **over):
        base = dict(
            symbol="NVDA",
            state="TRIGGERED",
            path="RE_TEST_DROP",
            top10_summary="8/10 SUCCESS",
            match_confidence=0.91,
            t2sma50_median=Decimal("6"),
            t2sma50_iqr=Decimal("5"),
            expected_r=Decimal("1.8"),
            stop=Decimal("59"),
            confidence="MID",
            red_flags=["EARNINGS_NEAR"],
        )
        base.update(over)
        return base

    def test_quotes_engine_numbers(self):
        note = sv.verbal_note(**self._args())
        self.assertIn("NVDA is TRIGGERED", note)
        self.assertIn("8/10 SUCCESS", note)
        self.assertIn("0.91", note)
        self.assertIn("6w", note)
        self.assertIn("+1.80", note)
        self.assertIn("59.00", note)

    def test_missing_values_stated_not_fabricated(self):
        note = sv.verbal_note(**self._args(t2sma50_median=None, t2sma50_iqr=None))
        self.assertIn("not yet estimated", note)
        self.assertNotIn("Median time-to-SMA50", note)

    def test_no_red_flags(self):
        note = sv.verbal_note(**self._args(red_flags=[]))
        self.assertIn("No red flags", note)

    def test_never_claims_order(self):
        note = sv.verbal_note(**self._args())
        self.assertIn("not a trade order", note)
        self.assertIn("approval is separate", note)


class _Cur:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


class TestWeeklyReport(unittest.TestCase):
    def test_aggregates_counts(self):
        class _Conn:
            def execute(self, sql, params=()):
                s = sql.lower()
                if "count(*) from sma_cases where outcome in ('success','extended')" in s:
                    return _Cur([(42,)])
                if "count(*) from sma_cases where outcome not in" in s:
                    return _Cur([(7,)])
                if "count(*) from sma_signals where status = 'pending'" in s:
                    return _Cur([(3,)])
                if "count(*) from sma_signals where status = 'approved'" in s:
                    return _Cur([(1,)])
                if "count(*) from sma_matches where rank = 1" in s:
                    return _Cur([(10,)])
                if "sum(heat)" in s:
                    return _Cur([(Decimal("0.03"),)])
                if "from sma_signals" in s and "order by" in s:
                    return _Cur([])
                return _Cur([(0,)])

        rep = sv.weekly_report(_Conn(), date(2026, 1, 1))
        self.assertEqual(rep["completed_cases"], 42)
        self.assertEqual(rep["open_cases"], 7)
        self.assertEqual(rep["pending_signals"], 3)
        self.assertEqual(rep["approved_signals"], 1)
        self.assertEqual(rep["top10_match_rows"], 10)
        self.assertAlmostEqual(rep["total_pending_heat"], 0.03)


if __name__ == "__main__":
    unittest.main()
