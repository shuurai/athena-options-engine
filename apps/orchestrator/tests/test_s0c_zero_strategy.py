"""S0c (booklet 16 §16.6) — the zero-strategy base: static guards + traps.

Pins what S0c removes and what it must not touch:

* the 14 deleted strategy modules, plus S0b's ``dsh`` bridge and S0a's
  ``strategy3``, are absent and **no production file imports any of them**
  (neither top-level nor lazy — R2);
* ``paper.py`` is a 5-step data/monitor cycle with no strategy emits (R4);
* the route map, POST dispatch and nav hold no strategy-era pages, while every
  kept page is still routed (R5/R6);
* the approval base, canonical news read model and deterministic universe
  lookup stay intact (R3/R7/R8).

The symbol lists double as static mutation traps: emptying a haystack makes
these tests fail instead of silently passing a vacuous guard (§16.6 R9/R10).
"""

from __future__ import annotations

import ast
import inspect
import unittest
from pathlib import Path

from athena_orchestrator import runtime
from athena_store import news_read

ROOT = Path(__file__).resolve().parents[3]
STRATEGY_SRC = ROOT / "packages/strategy-nfr/src/athena_strategy"
PAGES_SRC = ROOT / "apps/orchestrator/src/athena_orchestrator/pages.py"
CONSOLE_SRC = ROOT / "apps/orchestrator/src/athena_orchestrator/console.py"
PAPER_SRC = ROOT / "apps/orchestrator/src/athena_orchestrator/paper.py"
POOL_SRC = ROOT / "packages/strategy-nfr/src/athena_strategy/pool.py"
DRAFTS_SRC = ROOT / "packages/strategy-nfr/src/athena_strategy/drafts.py"
READ_SRC = ROOT / "packages/store/src/athena_store/news_read.py"
TELEGRAM_SRC = ROOT / "apps/bots/src/athena_bots/telegram.py"

# R1: the effective delete set (13 unique §16.2 targets + the S0b bridge).
DELETED_MODULES = (
    "agents", "wheel", "phases", "screener", "indicators", "iv", "budget",
    "manage", "mock", "simbars", "forecast", "advisor", "legacy_tactics",
    "ai_client",
)
# Already retired by S0b / S0a; also forbidden as imports.
EARLIER_RETIRED = ("dsh", "strategy3")
FORBIDDEN_IMPORTS = frozenset(DELETED_MODULES) | frozenset(EARLIER_RETIRED)

RETIRED_ROUTES = (
    "/simulation", "/phase", "/volatility", "/audit", "/prediction",
    "/orchestration", "/strategy",
)
KEPT_ROUTES = (
    "/drafts", "/news", "/universe", "/history", "/history.csv",
    "/positions", "/orders", "/book", "/guard", "/iris",
    "/portfolio-analysis", "/accounts", "/risk", "/settings", "/skill",
)
STRATEGY_EMITS = (
    "evaluate_watchlist", "run_observe", "run_signaled", "manage_book",
    "run_advisor", "record_iv_marks", "prepare_mock_orders",
    "apply_cycle_budget", "notify_draft", "issue_link", "slot_split_enabled",
)
SURVIVING_MODULES = frozenset({
    "__init__", "classifiers", "draft_facts", "drafts", "gap_audit", "news",
    "pool", "price", "regime", "schemas", "tags", "trading_calendar", "types",
    "weekly",
})


def _production_files() -> list[Path]:
    return sorted(
        list(ROOT.glob("apps/*/src/**/*.py"))
        + list(ROOT.glob("packages/*/src/**/*.py"))
    )


def _forbidden_imports(text: str) -> list[str]:
    """Every import of a retired strategy module, including lazy imports."""
    tree = ast.parse(text)
    hits: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            parts = node.module.split(".")
            if parts[0] != "athena_strategy":
                continue
            if len(parts) > 1 and parts[1] in FORBIDDEN_IMPORTS:
                hits.append(f"{node.module} @ line {node.lineno}")
            elif len(parts) == 1:
                for alias in node.names:
                    if alias.name in FORBIDDEN_IMPORTS:
                        hits.append(f"from athena_strategy import {alias.name} @ line {node.lineno}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "athena_strategy" and len(parts) > 1 and parts[1] in FORBIDDEN_IMPORTS:
                    hits.append(f"import {alias.name} @ line {node.lineno}")
    return hits


def _assignment(tree: ast.Module, name: str) -> ast.expr:
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        ):
            return node.value
    raise AssertionError(f"no assignment named {name!r}")


class TestDeletedModules(unittest.TestCase):
    def test_all_14_files_are_absent(self):
        for name in DELETED_MODULES:
            with self.subTest(module=name):
                self.assertFalse((STRATEGY_SRC / f"{name}.py").exists(), name)

    def test_surviving_package_is_exactly_the_zero_strategy_base(self):
        names = {path.stem for path in STRATEGY_SRC.glob("*.py")}
        self.assertEqual(names, SURVIVING_MODULES)

    def test_production_tree_has_zero_retired_strategy_imports(self):
        files = _production_files()
        self.assertGreaterEqual(len(files), 70, "production walk must not be vacuous")
        hits: dict[str, list[str]] = {}
        for path in files:
            found = _forbidden_imports(path.read_text(encoding="utf-8"))
            if found:
                hits[str(path.relative_to(ROOT))] = found
        self.assertEqual(hits, {}, f"retired strategy imports remain: {hits}")

    def test_guard_haystack_is_not_empty(self):
        """Static mutation trap: emptying the census would fake a green gate."""
        self.assertEqual(len(DELETED_MODULES), 14)
        self.assertEqual(len(set(DELETED_MODULES)), 14)
        self.assertEqual(len(FORBIDDEN_IMPORTS), 16)

    def test_retired_payload_sections_are_absent(self):
        """S0d (§16.7 R10): the four retired declared settings sections are
        gone from SettingsPayload. Zero-strategy also means zero strategy
        config fields stored in settings_versions.payload."""
        from athena_settings.model import SettingsPayload

        for section in ("strategy", "prediction", "advisor", "tactic_flags"):
            self.assertNotIn(section, SettingsPayload.model_fields)
        for retained in ("symbol_markets", "guidance_symbols"):
            self.assertIn(retained, SettingsPayload.model_fields)


class TestDataCycle(unittest.TestCase):
    def test_runtime_has_exactly_five_data_steps(self):
        self.assertEqual(
            runtime.STEPS, ("Session", "Bars", "News", "Drafts", "Backup")
        )

    def test_paper_cycle_has_no_strategy_emits(self):
        text = PAPER_SRC.read_text(encoding="utf-8")
        self.assertEqual(len(STRATEGY_EMITS), 11, "emit haystack must not be empty")
        for gone in STRATEGY_EMITS:
            with self.subTest(symbol=gone):
                self.assertNotIn(gone, text)

    def test_replay_data_infrastructure_is_retained(self):
        # R1/R5: sim.py owns sim_runs / sim_bars and has no strategy imports.
        sim = ROOT / "apps/orchestrator/src/athena_orchestrator/sim.py"
        self.assertTrue(sim.exists())
        self.assertEqual(_forbidden_imports(sim.read_text(encoding="utf-8")), [])


class TestRoutesAndNav(unittest.TestCase):
    def _route_keys(self) -> list[str]:
        text = PAGES_SRC.read_text(encoding="utf-8")
        tree = ast.parse(text)
        build = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "build"
        )
        mapping = _assignment(ast.Module(body=[build], type_ignores=[]), "pages")
        assert isinstance(mapping, ast.Dict)
        return [key.value for key in mapping.keys if isinstance(key, ast.Constant)]

    def test_route_map_is_strategy_free(self):
        keys = self._route_keys()
        self.assertEqual(len(RETIRED_ROUTES), 7, "route haystack must not be empty")
        self.assertEqual(len(KEPT_ROUTES), 15)
        self.assertEqual(set(keys) & set(RETIRED_ROUTES), set())
        self.assertEqual(set(KEPT_ROUTES) - set(keys), set())

    def test_submit_has_no_strategy_post_routes(self):
        text = PAGES_SRC.read_text(encoding="utf-8")
        tree = ast.parse(text)
        submit = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "submit"
        )
        body = ast.get_source_segment(text, submit) or ""
        for gone in RETIRED_ROUTES:
            with self.subTest(route=gone):
                self.assertNotIn(f'path == "{gone}"', body)

    def test_nav_groups_hold_no_strategy_pages(self):
        tree = ast.parse(CONSOLE_SRC.read_text(encoding="utf-8"))
        nav = _assignment(tree, "NAV_GROUPS")
        strings = [
            node.value for node in ast.walk(nav)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        for gone in RETIRED_ROUTES:
            with self.subTest(route=gone):
                self.assertNotIn(gone, strings)


class TestKeptFoundations(unittest.TestCase):
    def test_public_approval_api_is_intact(self):
        import athena_strategy

        for name in (
            "AmendError", "amend_view", "decide", "draft_facts",
            "ensure_paper_draft", "issue_link", "use_link",
        ):
            with self.subTest(name=name):
                self.assertIn(name, athena_strategy.__all__)

    def test_telegram_keeps_the_decide_gate_and_news_crud(self):
        text = TELEGRAM_SRC.read_text(encoding="utf-8")
        self.assertIn("from athena_strategy import decide, draft_facts", text)
        self.assertIn("from athena_strategy.news import store_manual", text)

    def test_drafts_has_no_deleted_module_calls(self):
        """R3: no attribute access on a retired module and no retired import.

        S0c's own explanatory comments name the old symbols, so this is an
        AST check, not a substring check.
        """
        text = DRAFTS_SRC.read_text(encoding="utf-8")
        tree = ast.parse(text)
        used = {
            node.value.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
        }
        self.assertEqual(used & set(DELETED_MODULES), set())
        self.assertEqual(_forbidden_imports(text), [])

    def test_pool_store_profile_is_deterministic(self):
        from athena_strategy import pool

        params = list(inspect.signature(pool.store_profile).parameters)
        self.assertEqual(params[:4], ["conn", "account", "symbol", "facts"])
        text = POOL_SRC.read_text(encoding="utf-8")
        for gone in ("classify_symbol", "record_call", "ai_calls", "ai_client"):
            with self.subTest(symbol=gone):
                self.assertNotIn(gone, text)

    def test_canonical_news_read_model_is_untouched(self):
        self.assertEqual(news_read.SOURCE, news_read.CANONICAL)
        self.assertTrue(news_read.CANONICAL_CTE.startswith("WITH news_events AS ("))
        self.assertEqual(len(news_read.LEGACY_COLUMNS), 9)
        self.assertIn("ORDER BY ts, sentiment", READ_SRC.read_text(encoding="utf-8"))

    def test_reader_census_is_honest_and_has_no_retired_paths(self):
        from apps.orchestrator.tests.test_news_p3_n3 import EXPECTED_SITES, READER_FILES

        self.assertEqual(EXPECTED_SITES, 12)
        self.assertEqual(len(READER_FILES), 6)
        for rel in READER_FILES:
            with self.subTest(reader=rel):
                self.assertTrue((ROOT / rel).exists(), rel)
                self.assertFalse(rel.endswith(tuple(f"{name}.py" for name in DELETED_MODULES)))


class TestKeptPagesRender(unittest.TestCase):
    """R6/R10: every kept page renders strategy-free, not blank.

    The empty-rows fake caught a real S0c regression: ``_INTENT_LABELS`` was
    deleted with the strategy helpers but the data-only ``/book`` heatmap still
    needs it. This smoke makes that class of break fail in CI.
    """

    def test_all_15_kept_routes_render(self):
        import sys
        from contextlib import ExitStack
        from unittest.mock import patch

        from athena_orchestrator import pages
        from athena_settings.model import standard_payload
        from athena_settings.repository import SettingsVersion

        active = SettingsVersion(
            **standard_payload().model_dump(), id=7, author="smoke", note=""
        )

        class _Cur:
            def fetchall(self):
                return []

            def fetchone(self):
                return (0,) * 12

            @property
            def rowcount(self):
                return 0

        class _Conn:
            def execute(self, sql, params=None):
                return _Cur()

            def commit(self):
                pass

            def rollback(self):
                pass

            def transaction(self):
                class _Tx:
                    def __enter__(self_):
                        return self_

                    def __exit__(self_, *_args):
                        return False

                return _Tx()

        with ExitStack() as stack:
            stack.enter_context(patch.object(pages, "_account", return_value="U1"))
            for name, module in list(sys.modules.items()):
                if module is None or not name.startswith(("athena_orchestrator", "athena_settings")):
                    continue
                if callable(getattr(module, "load_active", None)):
                    stack.enter_context(
                        patch.object(module, "load_active", return_value=active)
                    )
            stack.enter_context(
                patch("athena_orchestrator.guardian_regime.latest_label", return_value=None)
            )
            for route in KEPT_ROUTES:
                with self.subTest(route=route):
                    built = pages.build(_Conn(), route, {})
                    self.assertIsNotNone(built, route)
                    self.assertTrue(built.get("body"), f"{route} rendered blank")


if __name__ == "__main__":
    unittest.main()
