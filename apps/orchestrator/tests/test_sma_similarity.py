"""SMA similarity + forecast (§5.2/§5.4/§6).

Covers `sma_similarity.py`: recency-weighted cosine similarity, the
``insufficient_library`` gate (≥ 50 cases, D5), the Top-N ranking + confidence,
and the forecast aggregate. No signals, no orders.

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from athena_orchestrator import sma_similarity as sim


class TestMath(unittest.TestCase):
    def test_cosine_identical_is_one(self):
        self.assertAlmostEqual(sim._cosine([1, 2, 3], [1, 2, 3]), 1.0, places=6)

    def test_cosine_orthogonal_is_zero(self):
        self.assertAlmostEqual(sim._cosine([1, 0], [0, 1]), 0.0, places=6)

    def test_cosine_zero_vector_is_zero(self):
        self.assertEqual(sim._cosine([0, 0], [1, 1]), 0.0)

    def test_recency_weights_rise(self):
        self.assertEqual(sim._recency_weights(3), [1, 2, 3])

    def test_weighted_cosine_identical_one(self):
        self.assertAlmostEqual(sim.weighted_cosine_similarity([1, 2, 3], [1, 2, 3]), 1.0, places=6)

    def test_weighted_cosine_ignores_extra_future(self):
        # overlap only: lib longer than live, only live's window matters
        s = sim.weighted_cosine_similarity([1, 2], [1, 2, 99, 99])
        self.assertAlmostEqual(s, 1.0, places=6)

    def test_median_and_iqr(self):
        self.assertEqual(sim._median([1, 2, 3, 4, 5]), 3.0)
        self.assertEqual(sim._median([1, 2, 3, 4]), 2.5)
        # crude index-based quartile: s[n//4] and s[3n//4]
        self.assertEqual(sim._iqr([1, 2, 3, 4]), 2.0)
        self.assertEqual(sim._iqr([1, 2, 3, 4, 5, 6, 7, 8]), 4.0)


class TestConfidence(unittest.TestCase):
    def test_low_when_no_separation(self):
        self.assertEqual(sim._confidence(None, 10), "LOW")

    def test_high_when_clear_separation_and_many_matches(self):
        self.assertEqual(sim._confidence(0.2, 10), "HIGH")

    def test_mid_when_moderate(self):
        self.assertEqual(sim._confidence(0.1, 5), "MID")


class _Cur:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class TestMatcher(unittest.TestCase):
    def _conn(self, case_ids, frames_by_id, duration_by_id):
        class _Conn:
            def __init__(self):
                self._ids = case_ids

            def execute(self, sql, params=None):
                s = sql
                if "FROM sma_cases WHERE outcome" in s and "GROUP BY" not in s:
                    return _Cur(self._ids)
                if "FROM sma_case_frames" in s:
                    cid = params[0]
                    return _Cur([(v,) for v in frames_by_id.get(cid, [])])
                if "duration_label" in s and "GROUP BY" not in s:
                    cid = params[0]
                    return _Cur([(duration_by_id.get(cid),)])
                if "GROUP BY outcome" in s:
                    return _Cur([("SUCCESS", 8), ("EXTENDED", 2)])
                return _Cur([])

        return _Conn()

    def test_insufficient_library_below_gate(self):
        ids = [f"C{i}" for i in range(10)]
        conn = self._conn(ids, {}, {})
        result = sim.match_case(conn, "LIVE", [1.0, 2.0], 2)
        self.assertEqual(result["status"], "insufficient_library")

    def test_match_returns_top_and_confidence(self):
        ids = [f"C{i}" for i in range(60)]
        frames = {f"C{i}": [float(i) % 7 + 1.0 for _ in range(3)] for i in range(60)}
        duration = {f"C{i}": "MID" for i in range(60)}
        conn = self._conn(ids, frames, duration)
        result = sim.match_case(conn, "LIVE", [1.0, 2.0, 3.0], 3)
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["matches"])
        self.assertLessEqual(len(result["matches"]), 10)
        # sorted descending
        scores = [s for _, s in result["matches"]]
        self.assertEqual(scores, sorted(scores, reverse=True))


class TestForecast(unittest.TestCase):
    def test_forecast_insufficient_when_no_matches(self):
        self.assertEqual(sim.forecast(None, "LIVE", date(2026, 1, 1), {"status": "insufficient_library", "matches": [], "confidence": None})["status"], "insufficient_library")

    def test_confidence_buckets(self):
        self.assertEqual(sim._confidence(0.0, 5), "LOW")
        self.assertEqual(sim._confidence(0.05, 2), "MID")
        self.assertEqual(sim._confidence(0.15, 9), "HIGH")


if __name__ == "__main__":
    unittest.main()
