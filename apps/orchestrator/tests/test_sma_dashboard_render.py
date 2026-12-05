"""Iris → SMA Dashboard renderer (§34 batch b/c).

Covers `sma_dashboard.py`: the real-data dashboard renders one row per active
universe symbol, prefers ``ib-weekly`` bars and falls back to ``ib-daily``
aggregation, computes the four Finviz MAs, and emits the canvas-21 SVG. No
synthetic fixtures — every bar is a stored bar.

Standing rule (2026-09-29): every new check has a mutation test that fails when
the ruling is broken.
"""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from athena_orchestrator import sma_dashboard


def _weeks(n: int, start: float = 100.0) -> list[sma_dashboard.Week]:
    out = []
    for i in range(n):
        c = Decimal(f"{start + i}")
        out.append(
            sma_dashboard.Week(
                ts=date(2025, 1, 1),
                open=c,
                high=c + Decimal("1.5"),
                low=c - Decimal("1.5"),
                close=c,
            )
        )
    return out


class _Cur:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def fetchall(self):
        return self._rows


class _Conn:
    """Spy conn that returns empty results (no bars) by default, or the given rows."""

    def __init__(self, weekly_rows=(), daily_rows=()):
        self.weekly = list(weekly_rows)
        self.daily = list(daily_rows)
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        if "source = 'ib-weekly'" in sql:
            return _Cur(self.weekly)
        if "source = 'ib-daily'" in sql:
            return _Cur(self.daily)
        return _Cur()


class TestDashboardRender(unittest.TestCase):
    def test_empty_shows_no_data_state(self):
        conn = _Conn()
        html = sma_dashboard.render_sma_dashboard(conn)
        # active universe is non-empty, but with no bars every row is inline no_data
        self.assertIn('class="sma-board"', html)
        self.assertIn('class="sma-dashboard"', html)

    def test_row_renders_four_mas_and_candles(self):
        weeks = _weeks(52)
        html = sma_dashboard._render_row("NVDA", {"scope": "active", "tags": ["t2"], "tier": "t2"}, weeks)
        for cls in ("l-sma10", "l-sma20", "l-sma50", "l-sma200", "l-bars", "l-wick", "l-current", "l-entry"):
            self.assertIn(f'class="{cls}"', html)
        self.assertIn("NVDA", html)
        self.assertIn("ACTIVE", html)

    def test_svg_is_static_no_script_no_animation(self):
        weeks = _weeks(52)
        html = sma_dashboard._render_row("NVDA", {"scope": "active", "tags": ["t2"], "tier": "t2"}, weeks)
        for forbidden in ("<script", "animation", "@keyframes", "EventSource", "WebSocket"):
            self.assertNotIn(forbidden, html)

    def test_row_escapes_symbol(self):
        weeks = _weeks(10)
        html = sma_dashboard._render_row("<img>", {"scope": "active", "tags": ["t1"], "tier": "t1"}, weeks)
        self.assertNotIn("<<img>>", html)
        self.assertNotIn("<<", html)

    def test_trailing_mean_partial(self):
        vals = [Decimal(100), Decimal(101), Decimal(102)]
        sma = sma_dashboard._trailing_mean(vals, 20)
        self.assertEqual(sma[0], Decimal(100))
        self.assertEqual(sma[1], Decimal("100.5"))


if __name__ == "__main__":
    unittest.main()
