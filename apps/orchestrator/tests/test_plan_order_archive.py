"""C-20261129-2: the plan order is Booklet-16-only; old history is archived verbatim.

The old NFR / wheel / Advisor / Guardian plan (13 steps, D1-D111 decision
ledger, migration-number registry, implementation debt) no longer has forward
authority. It was copied byte-exactly into ``00-plan-order-archive.md`` and
booklets 01-15 were marked archived. These guards make the split verifiable:
history must still exist, the live plan order must stay slim, and every old
booklet must carry the archival banner.
"""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PLAN_DIR = ROOT / "docs" / "plan"
LIVE = PLAN_DIR / "00-plan-order.md"
ARCHIVE = PLAN_DIR / "00-plan-order-archive.md"
BOOKLET16 = PLAN_DIR / "16-athena-sma.md"

BANNER = "已归档 — 2026-11-29，`C-20261129-2`"

OLD_BOOKLETS = (
    "01-price-single-source.md",
    "02-safety-invariants.md",
    "03-audit-discernibility.md",
    "04-indicator-tags.md",
    "05-screener-metrics.md",
    "06-wheel-state-machine.md",
    "07-enablement-acceptance.md",
    "08-portfolio-diagnostics.md",
    "09-risk-control-ui.md",
    "10-implementation-gaps.md",
    "11-draft-reasoning-counsel.md",
    "12-germany-equity-ifx.md",
    "13-portfolio-advisor.md",
    "14-guardian-escalation.md",
    "15-athena-v2-iris.md",
)

# Historical decision-record strings that the retargeted D110 / D111 guards
# now read from the archive. They must NOT reappear in the live plan order.
HISTORY_MARKERS = (
    "D1–D111 / 112 个节点全部有裁定",
    "54 条：50 取推荐",
    "已解除（2026-11-24，D110",
    "§30 Guidance 篮子修正（第十五轮 D110",
    "## 12. 迁移号登记",
)

LIVE_MARKERS = (
    "16-athena-sma.md",
    "00-plan-order-archive.md",
    "sma-weekly-v1",
    "C-20261129-2",
    "§22",
    "S0",
    "S6",
)


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class TestArchivePreservesHistory(unittest.TestCase):
    def test_archive_file_exists_and_is_not_empty(self):
        self.assertTrue(ARCHIVE.is_file())
        self.assertGreater(len(_text(ARCHIVE).splitlines()), 500)

    def test_archive_is_marked_as_verbatim_history(self):
        doc = _text(ARCHIVE)
        self.assertIn("ARCHIVED", doc)
        self.assertIn("byte-exact, verbatim", doc)
        self.assertIn("history, not a forward contract", doc)
        self.assertIn("16-athena-sma.md", doc)

    def test_all_historical_decision_markers_survive_in_the_archive(self):
        doc = _text(ARCHIVE)
        for marker in HISTORY_MARKERS:
            with self.subTest(marker=marker):
                self.assertIn(marker, doc)

    def test_original_historical_h1_is_preserved(self):
        self.assertIn(
            "# Athena 信号入场改造 · 主计划（Plan Order）",
            _text(ARCHIVE),
        )


class TestLivePlanOrderIsBooklet16Only(unittest.TestCase):
    def test_live_plan_order_points_only_at_the_current_strategy(self):
        doc = _text(LIVE)
        for marker in LIVE_MARKERS:
            with self.subTest(marker=marker):
                self.assertIn(marker, doc)

    def test_old_decision_ledger_does_not_leak_back_into_the_live_plan(self):
        doc = _text(LIVE)
        for marker in HISTORY_MARKERS:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, doc)

    def test_live_plan_order_has_no_old_dependency_graph(self):
        self.assertNotIn("```mermaid", _text(LIVE))

    def test_current_strategy_booklet_keeps_its_contract_sections(self):
        """C-20261129-2 only appends an additive supersession note; no ruling
        or section of the current strategy booklet is removed."""
        doc = _text(BOOKLET16)
        self.assertIn("## 22. S1 data-layer contract", doc)
        self.assertIn("### 21.1 Orphan-table debt register", doc)
        self.assertIn("Superseded by `C-20261129-2`", doc)


class TestOldBookletsAreMarkedArchived(unittest.TestCase):
    def test_every_old_booklet_carries_the_archival_banner(self):
        for name in OLD_BOOKLETS:
            with self.subTest(booklet=name):
                path = PLAN_DIR / name
                self.assertTrue(path.is_file(), name)
                self.assertIn(BANNER, _text(path))

    def test_haystacks_are_not_empty(self):
        """Mutation trap: emptying a haystack fakes a green gate."""
        self.assertEqual(len(OLD_BOOKLETS), 15)
        self.assertTrue(HISTORY_MARKERS)
        self.assertTrue(LIVE_MARKERS)
        self.assertTrue(BANNER)
        self.assertTrue(_text(ARCHIVE))
        self.assertTrue(_text(LIVE))


if __name__ == "__main__":
    unittest.main()
