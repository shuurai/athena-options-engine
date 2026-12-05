"""S1 data-layer contract: weekly-bar persistence + universe verdicts (§34 / §22 R8/R9).

Covers the first implementation batch of `C-20261204-1`:
  * `sma_universe.py` — frozen tier config, alias normalisation, scanner universe;
  * `sma_bars.py` — `ib-weekly` persistence reusing `market_bars` (no new bars table);
  * `sma_verdicts.py` — trailing SMA20/SMA50 + slope, suitability gating + reason codes.

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from athena_orchestrator import sma_bars, sma_universe, sma_verdicts


def _closes(n: int, start: int = 100) -> list[Decimal]:
    return [Decimal(start + i) for i in range(n)]


class TestUniverseConfig(unittest.TestCase):
    def test_version_frozen(self):
        self.assertEqual(sma_universe.SMA_VERSION, "sma-weekly-v1")

    def test_sq_alias_normalised_to_xyz(self):
        symbols = sma_universe.normalized_universe()
        self.assertIn("XYZ", symbols)
        self.assertNotIn("SQ", symbols)

    def test_scanner_universe_is_t123_only(self):
        active = sma_universe.scanner_universe()
        # t4 / t5 symbols must NOT appear; t1/t2/t3 representatives must.
        for name in ("MSTR", "NIO", "COIN", "UNP", "GE", "BA"):
            self.assertNotIn(name, active)
        for name in ("NVDA", "CRWD", "MSFT", "XYZ", "APP"):
            self.assertIn(name, active)

    def test_t5_weight_recorded_as_half(self):
        normed = sma_universe.normalized_universe()
        self.assertEqual(normed["UNP"]["weight"], Decimal("0.5"))
        self.assertIn("t5", normed["UNP"]["tags"])

    def test_core_book_marked(self):
        normed = sma_universe.normalized_universe()
        self.assertTrue(normed["TSLA"]["core"])
        self.assertIn("t4", normed["TSLA"]["tags"])


class TestBarsPersistence(unittest.TestCase):
    def test_weekly_ts_is_monday_utc(self):
        ts = sma_bars._ts("2026-11-30")
        self.assertEqual(ts.weekday(), 0)  # Monday
        self.assertEqual(ts.utcoffset().total_seconds(), 0)

    def test_store_load_roundtrip(self):
        class _Cur:
            def fetchall(self):
                return [(date(2026, 11, 30), 10, 12, 8, 11, 100)]

        executed = []

        class _Conn:
            def execute(self, sql, params=None):
                executed.append((sql, params))
                return _Cur()

            def fetchall(self):
                return _Cur().fetchall()

        conn = _Conn()
        row = sma_bars.WeeklyRow(
            week_start="2026-11-30", open=Decimal(10), high=Decimal(12),
            low=Decimal(8), close=Decimal(11), volume=Decimal(100),
            adjustment_basis=None,
        )
        written = sma_bars.store_ib_weekly(conn, "nvda", [row])
        self.assertEqual(written, 1)
        self.assertIn("source", executed[0][0])
        self.assertIn("'ib-weekly'", executed[0][0])
        # symbol uppercased
        self.assertEqual(executed[0][1][0], "NVDA")

        loaded = sma_bars.load_ib_weekly(conn, "NVDA", limit=52)
        self.assertEqual(loaded[0][0], "2026-11-30")
        self.assertEqual(loaded[0][4], Decimal(11))


class TestVerdicts(unittest.TestCase):
    def test_trailing_mean_partial_window(self):
        # 5 closes, SMA20 partial → first value = close[0], second = mean of 2, …
        closes = _closes(5, 100)
        sma = sma_verdicts.trailing_mean(closes, 20)
        self.assertIsNotNone(sma[0])
        self.assertEqual(sma[0], Decimal(100))
        self.assertEqual(sma[1], Decimal("100.5"))

    def test_sma_slope_3w(self):
        sma20 = [Decimal(10), Decimal(11), Decimal(14)]
        self.assertEqual(sma_verdicts.sma_slope_3w(sma20), Decimal(3))

    def test_below_sma50_gate(self):
        # rising series: latest is above its 50-week mean → not below
        rising = _closes(60, 100)
        self.assertFalse(sma_verdicts._below_sma50(rising))
        # falling series: latest far below → below_sma50
        falling = [Decimal(200 - i) for i in range(60)]
        self.assertTrue(sma_verdicts._below_sma50(falling))

    def test_active_suitable_when_clean(self):
        closes = _closes(120, 100)
        v = sma_verdicts.compute_verdict(
            "NVDA", "t2", "active", 1.0, closes,
            weekly_count=120, daily_count=520, adjustment_basis="ib-adjusted-last-scaled",
        )
        self.assertTrue(v["suitable"])
        self.assertEqual(v["reasons"], [])
        self.assertIsNotNone(v["sma20"])
        self.assertIsNotNone(v["sma50"])

    def test_adjustment_unavailable_marks_unsuitable(self):
        closes = _closes(120, 100)
        v = sma_verdicts.compute_verdict(
            "TSLA", "t4", "watch_only", 1.0, closes,
            weekly_count=120, daily_count=520, adjustment_basis=None,
        )
        self.assertFalse(v["suitable"])
        self.assertIn("adjustment_unavailable", v["reasons"])
        self.assertIn("watch_only", v["reasons"])

    def test_history_short_gate(self):
        v = sma_verdicts.compute_verdict(
            "CRWD", "t1", "active", 1.0, _closes(30, 100),
            weekly_count=30, daily_count=150, adjustment_basis="ib-adjusted-last-scaled",
        )
        self.assertFalse(v["suitable"])
        self.assertIn("history_short", v["reasons"])

    def test_borrow_expensive_gate(self):
        v = sma_verdicts.compute_verdict(
            "PANW", "t1", "active", 1.0, _closes(120, 100),
            weekly_count=120, daily_count=520, adjustment_basis="ib-adjusted-last-scaled",
            borrow_fee_pct=Decimal("4.2"),
        )
        self.assertFalse(v["suitable"])
        self.assertIn("borrow_expensive", v["reasons"])

    def test_earnings_near_gate(self):
        v = sma_verdicts.compute_verdict(
            "MDB", "t1", "active", 1.0, _closes(120, 100),
            weekly_count=120, daily_count=520, adjustment_basis="ib-adjusted-last-scaled",
            earnings_near=True,
        )
        self.assertFalse(v["suitable"])
        self.assertIn("earnings_near", v["reasons"])


if __name__ == "__main__":
    unittest.main()
