"""S0e (booklet 16 §16.8) — zero-strategy acceptance: static guards + traps.

The last S0 batch. It adds no capability; it proves the zero-strategy base
and pins the orphan-table debt register:

* Iris has **zero** ``column="strategy"`` nodes (§16.2 gate). The five
  strategy-era nodes and their edges were removed in S0e; the SSE / event
  fabric, ``GRAPH_VERSION`` and ``snapshot()`` stay byte-for-byte (§16.3.2).
* The live data/monitor cycle imports no retired strategy module and emits
  no strategy call; ``runtime.STEPS`` is still the 5 data steps.
* No table drop, no new migration, ``backup.TABLES`` still snapshots the
  orphan tables; every orphan is registered in booklet 16 §21.
* ``news_read`` canonical read model untouched; only its stale "17 readers"
  docstring copy was corrected to the honest 12-site census.
* S1+ has **not** auto-started (§16.4 / §16.8 R8).

The symbol lists double as static mutation traps: emptying a haystack,
reintroducing a strategy node, or adding a ``DROP TABLE`` must fail.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from athena_orchestrator import iris_view, runtime
from athena_settings.model import standard_payload
from athena_store import news_read

ROOT = Path(__file__).resolve().parents[3]
IRIS_SRC = ROOT / "apps/orchestrator/src/athena_orchestrator/iris_view.py"
PAPER_SRC = ROOT / "apps/orchestrator/src/athena_orchestrator/paper.py"
NEWS_READ_SRC = ROOT / "packages/store/src/athena_store/news_read.py"
MIG_DIR = ROOT / "packages/store/src/athena_store/migrations"
BOOKLET = ROOT / "docs/plan/16-athena-sma.md"

# §16.8 R3: the exact zero-strategy graph.
REMOVED_NODES = (
    "option_plans", "premium_ratio", "advisor_score", "strategy_1", "strategy_2",
)
KEPT_NODES = frozenset({
    "news", "calendar", "daily_bars", "price_ticks", "vix", "positions",
    "news_sentiment", "event_tags", "price_location", "realized_vol",
    "regime_context", "drafts", "approval", "orders", "operator_direct",
})
KEPT_EDGES = frozenset({
    "news-sentiment", "calendar-tags", "daily-location", "ticks-location",
    "daily-rv", "vix-regime", "drafts-approval", "approval-orders",
    "direct-orders",
})
# §16.8 R6: live cycle = the data/monitor path, not the retained UI helpers.
LIVE_CYCLE_FILES = (
    "apps/orchestrator/src/athena_orchestrator/paper.py",
    "apps/orchestrator/src/athena_orchestrator/loop.py",
    "apps/orchestrator/src/athena_orchestrator/runtime.py",
    "apps/orchestrator/src/athena_orchestrator/pulse.py",
    "apps/orchestrator/src/athena_orchestrator/tasks.py",
    "apps/exec-ib/src/athena_exec/session.py",
)
RETIRED_MODULES = frozenset({
    "agents", "wheel", "phases", "screener", "indicators", "iv", "budget",
    "manage", "mock", "simbars", "forecast", "advisor", "legacy_tactics",
    "ai_client", "dsh", "strategy3",
})
STRATEGY_EMITS = (
    "evaluate_watchlist", "run_observe", "run_signaled", "manage_book",
    "run_advisor", "record_iv_marks", "prepare_mock_orders",
    "apply_cycle_budget", "notify_draft", "slot_split_enabled",
)
# §21 debt register: tables with zero live writers (no table drops).
ORPHAN_TABLES = (
    "iv_marks", "chain_marks", "option_plans", "option_choices",
    "mock_signals", "advisor_signals", "rv_marks", "forecast_marks",
)
# Symbol-phases still has retained writers; registered as no-strategy-consumer.
SEMI_ORPHAN_TABLES = ("symbol_phases",)
# S1+ capability that must NOT exist yet (§16.4 / §16.8 R8).
S1_MODULES = (
    "case_library.py", "live_scanner.py", "sma_engine.py", "sma_weekly.py",
    "similarity.py", "ghost_frame.py", "trade_request.py",
)


class _Cur:
    def fetchone(self):
        return None

    def fetchall(self):
        return []


class _Conn:
    def execute(self, sql, params=None):
        return _Cur()


def _snap():
    return iris_view.snapshot(_Conn(), "U1", standard_payload())


def _retired_imports(text: str) -> list[str]:
    tree = ast.parse(text)
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            parts = node.module.split(".")
            if parts[0] != "athena_strategy":
                continue
            if len(parts) > 1 and parts[1] in RETIRED_MODULES:
                hits.append(f"{node.module} @ line {node.lineno}")
            elif len(parts) == 1:
                for alias in node.names:
                    if alias.name in RETIRED_MODULES:
                        hits.append(f"from athena_strategy import {alias.name} @ line {node.lineno}")
    return hits


class TestIrisHasNoStrategyNodes(unittest.TestCase):
    """§16.2 gate, enforced by §16.8 R1/R3."""

    def test_zero_strategy_column_nodes(self):
        self.assertEqual([n.node_id for n in iris_view.NODES if n.column == "strategy"], [])

    def test_removed_nodes_are_absent(self):
        ids = {n.node_id for n in iris_view.NODES}
        for name in REMOVED_NODES:
            self.assertNotIn(name, ids)

    def test_node_set_is_exactly_the_zero_strategy_base(self):
        self.assertEqual({n.node_id for n in iris_view.NODES}, KEPT_NODES)
        self.assertEqual(len(iris_view.NODES), 15)

    def test_edge_set_is_exactly_the_retained_flows(self):
        self.assertEqual({e.edge_id for e in iris_view.EDGES}, KEPT_EDGES)
        self.assertEqual(len(iris_view.EDGES), 9)

    def test_every_edge_endpoint_is_real(self):
        ids = {n.node_id for n in iris_view.NODES}
        for edge in iris_view.EDGES:
            self.assertIn(edge.source, ids)
            self.assertIn(edge.target, ids)

    def test_node_states_have_no_removed_keys_and_cover_every_node(self):
        states = iris_view._node_states(_snap())
        for name in REMOVED_NODES:
            self.assertNotIn(name, states)
        self.assertEqual({n.node_id for n in iris_view.NODES} - set(states), set())

    def test_rendered_graph_is_strategy_free(self):
        graph = iris_view.render_graph(_snap())
        self.assertNotIn('data-column="strategy"', graph)
        for name in REMOVED_NODES:
            self.assertNotIn(f'id="node-{name}"', graph)
            self.assertNotIn(f'data-node-id="{name}"', graph)
        self.assertEqual(graph.count('data-graph-role="node"'), 15)
        self.assertEqual(graph.count('data-graph-role="edge"'), 9)
        self.assertIn('data-graph-version="iris-p2-events-v1"', graph)

    def test_event_transport_contract_is_unchanged(self):
        from athena_store import strategy_events

        self.assertEqual(iris_view.GRAPH_VERSION, "iris-p2-events-v1")
        self.assertEqual(strategy_events.GRAPH_VERSION, iris_view.GRAPH_VERSION)

    def test_sse_and_snapshot_sources_are_untouched_by_node_removal(self):
        text = IRIS_SRC.read_text(encoding="utf-8")
        for retained in (
            "def snapshot(", "def render_graph(", "def render_header(",
            "def render_guardian_band(", "def render_draft_rail(",
            'GRAPH_VERSION = "iris-p2-events-v1"',
        ):
            self.assertIn(retained, text)
        self.assertNotIn('column="strategy"', text)


class TestLiveCycleIsStrategyFree(unittest.TestCase):
    """§16.2 gate: grep proves no strategy modules imported from live cycle."""

    def test_runtime_has_exactly_five_data_steps(self):
        self.assertEqual(runtime.STEPS, ("Session", "Bars", "News", "Drafts", "Backup"))

    def test_live_cycle_has_zero_retired_imports(self):
        files = [ROOT / rel for rel in LIVE_CYCLE_FILES]
        self.assertTrue(all(path.exists() for path in files), "live-cycle haystack is incomplete")
        hits: dict[str, list[str]] = {}
        for path in files:
            found = _retired_imports(path.read_text(encoding="utf-8"))
            if found:
                hits[path.name] = found
        self.assertEqual(hits, {}, f"retired strategy imports in live cycle: {hits}")

    def test_paper_cycle_has_no_strategy_emits(self):
        text = PAPER_SRC.read_text(encoding="utf-8")
        for emit in STRATEGY_EMITS:
            self.assertNotIn(emit, text)

    def test_paper_keeps_the_retained_approval_and_news_imports(self):
        text = PAPER_SRC.read_text(encoding="utf-8")
        self.assertIn("from athena_strategy.drafts import expire_pending", text)
        self.assertIn("from athena_strategy.news import ingest_news", text)


class TestOrphanDebtRegister(unittest.TestCase):
    """§16.8 R4: no table drops, no new migration, register only."""

    def test_migration_count_is_54_and_no_drop_table(self):
        migrations = list(MIG_DIR.glob("*.sql"))
        # S1 C-20261204-1 added 058 sma_universe_verdicts (additive).
        self.assertEqual(len(migrations), 55)
        for path in migrations:
            self.assertNotIn("DROP TABLE", path.read_text(encoding="utf-8").upper(), path.name)

    def test_backup_manifest_is_unchanged_and_keeps_its_orphan_rows(self):
        """§16.8 R4: no manifest trim. Four orphans were already listed; the
        other four were never in it, so no change is needed either way."""
        from athena_store.backup import TABLES

        self.assertEqual(TABLES, (
            "settings_versions", "market_bars", "drafts", "approvals", "fills",
            "control_links", "symbol_phases", "orders", "positions", "halts",
            "nav_marks", "account_marks", "news_events", "news_articles",
            "news_article_symbols", "news_legacy_event_map", "calendar_marks",
            "settings_audits", "option_plans", "option_choices", "iv_marks",
            "mock_signals", "symbol_facts",
        ))
        for table in ("option_plans", "option_choices", "iv_marks", "mock_signals", "symbol_phases"):
            self.assertIn(table, TABLES, f"{table} dropped from backup manifest")

    def test_every_orphan_is_registered_in_booklet_21(self):
        doc = BOOKLET.read_text(encoding="utf-8")
        section = doc.split("## 21.", 1)[1] if "## 21." in doc else ""
        self.assertTrue(section, "booklet 16 §21 debt register is missing")
        for table in ORPHAN_TABLES + SEMI_ORPHAN_TABLES:
            self.assertIn(f"`{table}`", section, f"{table} not registered in §21")

    def test_orphan_tables_have_no_live_writers(self):
        src = sorted(
            list(ROOT.glob("apps/*/src/**/*.py"))
            + list(ROOT.glob("packages/*/src/**/*.py"))
        )
        for table in ORPHAN_TABLES:
            writers = [
                path.name
                for path in src
                if f"INSERT INTO {table}" in path.read_text(encoding="utf-8")
                or f"UPDATE {table}" in path.read_text(encoding="utf-8")
            ]
            self.assertEqual(writers, [], f"{table} unexpectedly has a live writer: {writers}")


class TestCanonicalNewsAndS0Closeout(unittest.TestCase):
    """§16.8 R5/R8: read model untouched, S1+ has not auto-started."""

    def test_news_read_source_is_still_canonical(self):
        self.assertEqual(news_read.SOURCE, news_read.CANONICAL)
        self.assertIn("WITH news_events AS (", news_read.CANONICAL_CTE)

    def test_stale_17_reader_copy_is_corrected(self):
        text = NEWS_READ_SRC.read_text(encoding="utf-8")
        self.assertIn("12 surviving readers", text)
        self.assertIn("12-site census", text)
        self.assertNotIn("all 17 wrappers are complete and verified here", text)
        self.assertNotIn("One switch (``SOURCE``) controls all 17 readers", text)

    def test_reader_census_is_still_twelve(self):
        from test_news_p3_n3 import EXPECTED_SITES, READER_FILES

        self.assertEqual(EXPECTED_SITES, 12)
        self.assertEqual(sum(READER_FILES.values()), 12)

    def test_s1_capability_modules_do_not_exist(self):
        for name in S1_MODULES:
            self.assertFalse(
                (ROOT / "apps/orchestrator/src/athena_orchestrator" / name).exists(), name
            )
            self.assertFalse(
                (ROOT / "packages/strategy-nfr/src/athena_strategy" / name).exists(), name
            )

    def test_guard_haystacks_are_not_empty(self):
        """Mutation trap: emptying a haystack fakes a green gate."""
        for name, haystack in (
            ("REMOVED_NODES", REMOVED_NODES),
            ("KEPT_NODES", KEPT_NODES),
            ("KEPT_EDGES", KEPT_EDGES),
            ("LIVE_CYCLE_FILES", LIVE_CYCLE_FILES),
            ("RETIRED_MODULES", RETIRED_MODULES),
            ("STRATEGY_EMITS", STRATEGY_EMITS),
            ("ORPHAN_TABLES", ORPHAN_TABLES),
            ("S1_MODULES", S1_MODULES),
        ):
            self.assertTrue(haystack, f"{name} is empty — vacuous guard")


if __name__ == "__main__":
    unittest.main()
