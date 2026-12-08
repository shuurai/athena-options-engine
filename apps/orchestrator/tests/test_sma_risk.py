"""SMA risk/exposure + TradeRequest signals (§7, S5).

Covers `sma_risk.py`: MAE-derived stop, position sizing (§7.1), and the PENDING
signal payload. Zero orders without approval.

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from decimal import Decimal

from athena_orchestrator import sma_risk as rk


class TestMaeStop(unittest.TestCase):
    def test_empty_is_none(self):
        self.assertIsNone(rk.mae_stop([]))

    def test_percentile(self):
        # 90th percentile of 1..10 is ~9
        dd = [Decimal(i) for i in range(1, 11)]
        self.assertEqual(rk.mae_stop(dd), Decimal(9))

    def test_monotonic(self):
        dd = [Decimal(2), Decimal(5), Decimal(8)]
        self.assertEqual(rk.mae_stop(dd, Decimal("0.5")), Decimal(5))


class TestSizing(unittest.TestCase):
    def test_qty_floor(self):
        qty, notional, risk, heat = rk.size_position(
            nav=Decimal("100000"), entry=Decimal("50"), stop=Decimal("55")
        )
        # spread = 5; raw = 100000*0.01/5 = 200; qty=200; risk=1000; heat=0.01
        self.assertEqual(qty, 200)
        self.assertEqual(notional, Decimal(10000))
        self.assertEqual(risk, Decimal(1000))
        self.assertAlmostEqual(float(heat), 0.01, places=6)

    def test_zero_spread_is_zero(self):
        qty, notional, risk, heat = rk.size_position(
            nav=Decimal("100000"), entry=Decimal("50"), stop=Decimal("50")
        )
        self.assertEqual(qty, 0)
        self.assertEqual(risk, Decimal(0))

    def test_tiny_qty_rounds_to_zero(self):
        qty, *_ = rk.size_position(
            nav=Decimal("100"), entry=Decimal("200"), stop=Decimal("201")
        )
        # raw = 100*0.01/1 = 1 → qty 1 actually; use a smaller nav to floor to 0
        qty2, *_ = rk.size_position(
            nav=Decimal("10"), entry=Decimal("200"), stop=Decimal("201")
        )
        self.assertEqual(qty2, 0)


class TestSignal(unittest.TestCase):
    def _input(self):
        return rk.SignalInput(
            live_case_id="NVDA:2026-01-01",
            symbol="NVDA",
            entry=Decimal("50"),
            stops=[Decimal(1), Decimal(3), Decimal(5), Decimal(7), Decimal(9)],  # depths
            nav=Decimal("120000"),
            tp_zone=Decimal("40"),
            expected_r=Decimal("1.8"),
            expected_dur="MID",
            top3_matches=[{"case_id": "C1", "score": 0.9}],
            red_flags=["EARNINGS_NEAR"],
        )

    def test_build_signal(self):
        sig = rk.build_signal(self._input())
        self.assertIsNotNone(sig)
        self.assertEqual(sig["direction"], "SHORT")
        self.assertEqual(sig["entry_method"], "GTC_LIMIT")
        self.assertEqual(sig["status"], "PENDING")
        # short: stop (entry + mae) > entry > tp_zone (SMA50)
        self.assertEqual(sig["stop"], Decimal("59"))  # 50 + 9 (90th pct depth)
        self.assertGreater(sig["stop"], sig["entry"])
        self.assertGreater(sig["entry"], sig["tp_zone"])

    def test_no_stops_returns_none(self):
        inp = self._input()
        inp.stops = []
        self.assertIsNone(rk.build_signal(inp))

    def test_store_signal_upserts(self):
        rows = []

        class _Conn:
            def execute(self, sql, params=None):
                rows.append((sql, params))
                return None

            def fetchall(self):
                return ()

            def fetchone(self):
                return None

        sig = rk.build_signal(self._input())
        rk.store_signal(_Conn(), sig)
        self.assertEqual(len(rows), 1)
        self.assertIn("sma_signals", rows[0][0])
        self.assertEqual(rows[0][1][0], "NVDA:2026-01-01:NVDA")


if __name__ == "__main__":
    unittest.main()
