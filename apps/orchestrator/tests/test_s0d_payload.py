"""S0d (booklet 16 §16.7) — read-time payload migration contract.

Pins what S0d does and, just as importantly, what it must not touch:

* **R1** old ``settings_versions.payload`` rows carrying retired sections
  (``strategy`` / ``prediction`` / ``advisor`` / ``tactic_flags`` / news wash
  knobs) still load through ``load_active``; the retired keys disappear from
  the next ``save_settings`` write because ``model_dump()`` emits declared
  fields only. No SQL migration, no backfill, no table drop.
* **R1** the three retained values fold out of legacy sections on read:
  ``strategy.otm_*`` → ``risk`` when absent, ``tactic_flags[*].market`` →
  ``symbol_markets``, ``advisor.guidance_symbols`` → ``guidance_symbols``.
* **R2** the declared field set (removed / relocated / kept).
* **R3** ``RiskLimits`` and the account risk-computation surface stay.
* **R4** ``NewsSettings`` keeps only the five source toggles + ``poll_seconds``;
  ``tags_from_events`` is a pure keyword-argument helper.
* **R5** AI / prompt surface stays, the prediction token resolver is gone,
  ``KNOBS`` / ``format_settings`` report only surviving fields.
* **R7/R8** option-chain caching retired; the bounded ``drafts.py`` trim keeps
  amendment validation.
* **R10** static guards + mutation traps: an empty haystack, a removed
  ``extra="ignore"``, or a reintroduced retired attribute must fail.

The static symbol lists double as mutation traps: emptying a haystack makes
these tests fail instead of silently passing a vacuous guard.
"""

from __future__ import annotations

import ast
import inspect
import unittest
from pathlib import Path
from unittest.mock import patch

from athena_settings import model as settings_model
from athena_settings import repository, resolve
from athena_settings.model import (
    GUIDANCE_BASKET,
    NewsSettings,
    RiskLimits,
    SettingsPayload,
    standard_payload,
)
from athena_strategy import drafts, news

ROOT = Path(__file__).resolve().parents[3]
MODEL_SRC = ROOT / "packages/settings/src/athena_settings/model.py"
NEWS_SRC = ROOT / "packages/strategy-nfr/src/athena_strategy/news.py"
SESSION_SRC = ROOT / "apps/exec-ib/src/athena_exec/session.py"
TASKS_SRC = ROOT / "apps/orchestrator/src/athena_orchestrator/tasks.py"
DRAFTS_SRC = ROOT / "packages/strategy-nfr/src/athena_strategy/drafts.py"
PAGES_SRC = ROOT / "apps/orchestrator/src/athena_orchestrator/pages.py"
PROMPTS_SRC = ROOT / "packages/settings/src/athena_settings/prompts.py"
MIG_DIR = ROOT / "packages/store/src/athena_store/migrations"

# R2: the four retired declared sections.
RETIRED_SECTIONS = ("strategy", "prediction", "advisor", "tactic_flags")
# R2: fields that must be kept verbatim.
KEPT_FIELDS = (
    "privilege", "global_currency", "risk", "ib", "news", "ai", "itick",
    "notify", "developer", "watchlist", "data_symbols", "blocked_symbols",
    "agents", "extra_accounts", "account_controls", "retain_local_days",
    "cycle_minutes", "sim_symbols", "trigger_lines",
)
# R2: fields relocated out of retired classes.
RELOCATED_FIELDS = ("symbol_markets", "guidance_symbols")
# R10: tokens that must appear nowhere in production source (not even comments).
FORBIDDEN_TOKENS = (
    "TacticFlags", "GRADE_KNOBS", "PREVIEW_FIELDS",
    "AdvisorSettings", "PredictionSettings", "StrategySettings",
    "_advisor_report", "_posted_advisor", "_advisor_card",
    "settings.strategy", "settings.advisor", "settings.prediction",
    "settings.tactic_flags",
)
# R1: retired keys injected into a legacy stored row.
LEGACY_EXTRA_KEYS = ("strategy", "prediction", "advisor", "tactic_flags")


def _production_files() -> list[Path]:
    return sorted(
        list(ROOT.glob("apps/*/src/**/*.py"))
        + list(ROOT.glob("packages/*/src/**/*.py"))
    )


def _legacy_row(*, risk_without_wing: bool = False) -> dict:
    """An old jsonb row: declared fields plus four retired sections."""
    data = standard_payload().model_dump()
    if risk_without_wing:
        risk = dict(data["risk"])
        risk.pop("otm_floor_pct", None)
        risk.pop("otm_ceiling_pct", None)
        data["risk"] = risk
    data["strategy"] = {
        "otm_floor_pct": 7,
        "otm_ceiling_pct": 33,
        "regime_index": "SPY",
        "ivr_min_samples": 20,
        "dte_min": 21,
    }
    data["prediction"] = {
        "api_token": "legacy-secret",
        "horizons": [1, 3, 5],
        "timeout_seconds": 30,
    }
    data["advisor"] = {
        "enabled": True,
        "guidance_symbols": ["SPY", "QQQ", "IWM", "EEM", "SMH", "NVDA"],
        "close_conf_threshold": 0.65,
        "trim_conf_threshold": 0.55,
    }
    data["tactic_flags"] = {
        "KULR": {"market": "us", "csp": True, "cc": False},
        "MRAM": {"market": "hk", "csp": False},
        "bad": {"market": "xx"},
    }
    data["news"] = dict(data["news"]) | {
        "wash_min_negative": 9,
        "wash_window_days": 5,
        "wash_sentiment_below": -0.7,
        "fed_window_days": 11,
        "earnings_near_days": 12,
    }
    return data


class _Cur:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row

    def fetchall(self):
        return [self.row] if self.row is not None else []


class _LegacyConn:
    """Fake psycopg connection backed by one legacy active settings row."""

    def __init__(self, payload: dict):
        self.payload = payload
        self.inserts: list[tuple[str, tuple]] = []
        self.committed = False

    def execute(self, sql, params=None):
        flat = " ".join(sql.split())
        if "coalesce(max(id)" in flat:
            return _Cur((7,))
        if flat.startswith("INSERT INTO settings_versions"):
            self.inserts.append(("settings_versions", params))
            return _Cur(None)
        if flat.startswith("INSERT INTO settings_audits"):
            self.inserts.append(("settings_audits", params))
            return _Cur(None)
        if flat.startswith("UPDATE settings_versions"):
            return _Cur(None)
        if flat.startswith("SELECT") and "active" in flat:
            return _Cur((1, "seed", "Standard profile", self.payload))
        return _Cur(None)

    def commit(self):
        self.committed = True


def _payload_from_version(version) -> SettingsPayload:
    data = version.model_dump()
    return SettingsPayload.model_validate(
        {key: data[key] for key in SettingsPayload.model_fields}
    )


class TestDeclaredFieldContract(unittest.TestCase):
    """R2: removed, relocated, kept. R1: extra="ignore" is explicit."""

    def test_retired_sections_are_absent(self):
        for section in RETIRED_SECTIONS:
            self.assertNotIn(section, SettingsPayload.model_fields)

    def test_kept_fields_are_present(self):
        for field in KEPT_FIELDS:
            self.assertIn(field, SettingsPayload.model_fields)

    def test_relocated_fields_are_present(self):
        for field in RELOCATED_FIELDS:
            self.assertIn(field, SettingsPayload.model_fields)

    def test_extra_ignore_is_explicitly_declared(self):
        self.assertEqual(SettingsPayload.model_config.get("extra"), "ignore")

    def test_guidance_basket_is_the_default(self):
        self.assertEqual(list(standard_payload().guidance_symbols), list(GUIDANCE_BASKET))

    def test_symbol_markets_defaults_empty(self):
        self.assertEqual(standard_payload().symbol_markets, {})

    def test_risk_limits_is_still_a_declared_field(self):
        self.assertIs(SettingsPayload.model_fields["risk"].annotation, RiskLimits)

    def test_guard_haystacks_are_not_empty(self):
        """Mutation trap: emptying a haystack fakes a green gate."""
        for name, haystack in (
            ("RETIRED_SECTIONS", RETIRED_SECTIONS),
            ("KEPT_FIELDS", KEPT_FIELDS),
            ("RELOCATED_FIELDS", RELOCATED_FIELDS),
            ("FORBIDDEN_TOKENS", FORBIDDEN_TOKENS),
            ("LEGACY_EXTRA_KEYS", LEGACY_EXTRA_KEYS),
        ):
            self.assertTrue(haystack, f"{name} is empty — vacuous guard")


class TestLegacyPayloadCompatibility(unittest.TestCase):
    """R1: old rows load, retired keys vanish on the next save, values fold."""

    def test_legacy_row_loads_without_error(self):
        payload = SettingsPayload.model_validate(_legacy_row())
        self.assertEqual(payload.privilege, "all_orders")
        for key in LEGACY_EXTRA_KEYS:
            self.assertNotIn(key, payload.model_dump())

    def test_load_active_accepts_legacy_row(self):
        version = repository.load_active(_LegacyConn(_legacy_row()), "U1")
        payload = _payload_from_version(version)
        self.assertEqual(payload.privilege, "all_orders")
        for key in LEGACY_EXTRA_KEYS:
            self.assertNotIn(key, payload.model_dump())

    def test_legacy_wash_knobs_are_ignored_not_rejected(self):
        payload = SettingsPayload.model_validate(_legacy_row())
        self.assertEqual(payload.news.poll_seconds, 60)
        self.assertEqual(
            set(NewsSettings.model_fields),
            {"yahoo", "finviz", "fed_calendar", "msn", "manual_forward", "poll_seconds"},
        )

    def test_legacy_tactic_market_folds_into_symbol_markets(self):
        payload = SettingsPayload.model_validate(_legacy_row())
        self.assertEqual(payload.symbol_markets["KULR"], "us")
        self.assertEqual(payload.symbol_markets["MRAM"], "hk")
        # An unknown market is not smuggled through.
        self.assertNotIn("BAD", payload.symbol_markets)

    def test_legacy_advisor_basket_folds_into_guidance_symbols(self):
        payload = SettingsPayload.model_validate(_legacy_row())
        self.assertEqual(payload.guidance_symbols, list(GUIDANCE_BASKET))

    def test_legacy_strategy_wing_folds_into_risk_when_absent(self):
        payload = SettingsPayload.model_validate(_legacy_row(risk_without_wing=True))
        self.assertEqual(payload.risk.otm_floor_pct, 7)
        self.assertEqual(payload.risk.otm_ceiling_pct, 33)

    def test_legacy_strategy_wing_does_not_override_existing_risk(self):
        payload = SettingsPayload.model_validate(_legacy_row())
        # standard_payload() already declares the wing; the legacy value is ignored.
        self.assertEqual(payload.risk.otm_floor_pct, 3)
        self.assertEqual(payload.risk.otm_ceiling_pct, 40)

    def test_explicit_symbol_markets_win_over_legacy_flags(self):
        data = _legacy_row()
        data["symbol_markets"] = {"KULR": "ca"}
        payload = SettingsPayload.model_validate(data)
        self.assertEqual(payload.symbol_markets["KULR"], "ca")

    def test_explicit_guidance_symbols_win_over_legacy_advisor(self):
        data = _legacy_row()
        data["guidance_symbols"] = ["NVDA"]
        payload = SettingsPayload.model_validate(data)
        self.assertEqual(payload.guidance_symbols, ["NVDA"])

    def test_validation_does_not_mutate_the_stored_row(self):
        data = _legacy_row()
        snapshot = {key: data[key] for key in LEGACY_EXTRA_KEYS}
        SettingsPayload.model_validate(data)
        self.assertEqual({key: data[key] for key in LEGACY_EXTRA_KEYS}, snapshot)

    def test_save_settings_writes_only_declared_fields(self):
        conn = _LegacyConn(_legacy_row())
        version = repository.load_active(conn, "U1")
        payload = _payload_from_version(version)
        # A realistic operator edit so the audit diff is non-empty.
        payload = payload.model_copy(
            update={"news": payload.news.model_copy(update={"poll_seconds": 90})}
        )
        new_id, changes = repository.save_settings(conn, "U1", payload, "tester", "S0d round-trip")
        # The fake conn's SELECT coalesce(max(id),0)+1 returns 7 directly.
        self.assertEqual(new_id, 7)
        self.assertIn("news.poll_seconds", changes)
        versions = [p for name, p in conn.inserts if name == "settings_versions"]
        self.assertEqual(len(versions), 1)
        written = versions[0][3].obj  # psycopg Jsonb wrapper
        for key in LEGACY_EXTRA_KEYS:
            self.assertNotIn(key, written)
        for key in ("wash_min_negative", "wash_window_days", "wash_sentiment_below"):
            self.assertNotIn(key, written["news"])
        self.assertEqual(written["news"]["poll_seconds"], 90)
        self.assertTrue(conn.committed)

    def test_seed_standard_is_migration_free(self):
        """No new SQL migration accompanies the payload migration (R1/R10).
        S1 C-20261204-1 added 058 sma_universe_verdicts — unrelated to the payload."""
        migrations = list(MIG_DIR.glob("*.sql"))
        self.assertEqual(len(migrations), 54)
        self.assertFalse(list(MIG_DIR.glob("059*")))


class TestRiskSurfaceUntouched(unittest.TestCase):
    """R3: the account risk-computation layer is not a strategy knob."""

    def test_option_flavoured_risk_fields_still_exist(self):
        for field in (
            "min_rv_pctl_new_short", "min_dte_new", "max_short_opt_margin_pct",
            "otm_floor_pct", "otm_ceiling_pct", "max_contracts_per_symbol",
        ):
            self.assertIn(field, RiskLimits.model_fields)

    def test_risk_package_still_exposes_the_gate(self):
        from athena_risk import block_reason, block_ticket_reason

        self.assertTrue(callable(block_reason))
        self.assertTrue(callable(block_ticket_reason))

    def test_standard_payload_still_builds_only_risk_limits(self):
        payload = standard_payload()
        self.assertIsInstance(payload.risk, RiskLimits)
        self.assertEqual(payload.risk.profile, "standard")


class TestNewsSettingsTrim(unittest.TestCase):
    """R4: five wash knobs gone, five source toggles + poll_seconds kept."""

    def test_wash_knobs_are_absent(self):
        for knob in (
            "wash_min_negative", "wash_window_days", "wash_sentiment_below",
            "fed_window_days", "earnings_near_days",
        ):
            self.assertNotIn(knob, NewsSettings.model_fields)

    def test_source_toggles_are_present(self):
        for toggle in ("yahoo", "finviz", "fed_calendar", "msn", "manual_forward", "poll_seconds"):
            self.assertIn(toggle, NewsSettings.model_fields)

    def test_documented_constants_exist(self):
        for name in (
            "EARNINGS_LOOKAHEAD_DAYS", "FED_LOOKAHEAD_DAYS",
            "NEWS_WASH_WINDOW_DAYS", "NEWS_WASH_SENTIMENT_BELOW",
            "NEWS_WASH_MIN_NEGATIVE",
        ):
            self.assertTrue(hasattr(news, name), name)

    def test_tags_from_events_is_pure_keyword_helper(self):
        sig = inspect.signature(news.tags_from_events)
        self.assertEqual(list(sig.parameters)[:3], ["conn", "symbol", "today"])
        for name in (
            "window_days", "sentiment_below", "min_negative",
            "fed_window_days", "earnings_near_days",
        ):
            self.assertEqual(sig.parameters[name].kind, inspect.Parameter.KEYWORD_ONLY, name)
        self.assertNotIn("settings", sig.parameters)

    def test_news_module_has_exactly_one_reader_call(self):
        text = NEWS_SRC.read_text(encoding="utf-8")
        self.assertEqual(text.count("news_read.render("), 1)


class TestSurvivingConfigAndCopy(unittest.TestCase):
    """R5: AI / prompts kept, prediction token gone, knobs report survivors."""

    def test_prediction_token_resolver_is_gone(self):
        self.assertFalse(hasattr(resolve, "prediction_token"))

    def test_ai_resolvers_stay(self):
        for name in ("deepseek_token", "scoring_model", "bot_token", "allowlist_ids"):
            self.assertTrue(hasattr(resolve, name), name)

    def test_prompt_surface_stays(self):
        self.assertTrue(PROMPTS_SRC.exists())
        self.assertIn("dir_conf is calibrated P(r > 0) in [0, 1]", PROMPTS_SRC.read_text(encoding="utf-8"))

    def test_knobs_are_only_surviving_sections(self):
        self.assertEqual(
            set(repository.KNOBS), {"max_contracts", "poll_seconds", "draft_ttl"}
        )
        for section, _field, _low, _high in repository.KNOBS.values():
            self.assertIn(section, SettingsPayload.model_fields)

    def test_format_settings_reports_only_surviving_fields(self):
        version = repository.SettingsVersion(
            id=1, author="seed", note="n", **standard_payload().model_dump()
        )
        text = repository.format_settings(version)
        self.assertIn("privilege all_orders", text)
        self.assertIn("poll_seconds 60", text)
        for retired in ("roll_dte", "profit_take", "wash_min", "strategy", "advisor"):
            self.assertNotIn(retired, text)

    def test_telegram_help_no_longer_names_retired_knobs(self):
        text = (ROOT / "apps/bots/src/athena_bots/telegram.py").read_text(encoding="utf-8")
        self.assertIn("/settings max_contracts 3", text)
        self.assertNotIn("/settings roll_dte", text)


class TestBoundedTrims(unittest.TestCase):
    """R7/R8: chain caching gone, amendment validation still backed."""

    def test_session_has_no_option_chain_caching_calls(self):
        text = SESSION_SRC.read_text(encoding="utf-8")
        for symbol in ("_cache_strangles", "_record_chain_marks", "cache_symbol_chain"):
            # Only the explanatory S0d comment may name them; no call site.
            self.assertNotIn(f"{symbol}(", text)

    def test_tasks_has_no_chain_caching(self):
        text = TASKS_SRC.read_text(encoding="utf-8")
        self.assertNotIn("cache_symbol_chain", text)

    def test_drafts_keeps_amendment_validation_helpers(self):
        for name in ("_listed", "_apply_listed", "_amend_cap"):
            self.assertTrue(hasattr(drafts, name), name)

    def test_drafts_tactic_gate_is_strategy_free(self):
        self.assertNotIn("TacticFlags", DRAFTS_SRC.read_text(encoding="utf-8"))
        with patch.dict("os.environ", {"ATHENA_MAY_BUY": "on"}):
            self.assertTrue(drafts._tactic_on(standard_payload(), "NVDA", "BUY"))
            self.assertTrue(drafts._tactic_on(standard_payload(), "NVDA", "OPEN_CSP"))


class TestStaticGuards(unittest.TestCase):
    """R10: zero retired settings references anywhere in production source."""

    def test_forbidden_tokens_are_absent_from_production_source(self):
        files = _production_files()
        self.assertTrue(files, "production haystack is empty — vacuous guard")
        for path in files:
            text = path.read_text(encoding="utf-8")
            for token in FORBIDDEN_TOKENS:
                self.assertNotIn(token, text, f"{token} found in {path}")

    def test_no_retired_settings_attribute_access(self):
        """AST guard: no ``.strategy`` / ``.advisor`` / ``.prediction`` /
        ``.tactic_flags`` attribute in production (CSS strings/log names do
        not count — they are not ast.Attribute nodes)."""
        retired = {"strategy", "advisor", "prediction", "tactic_flags"}
        hits: list[str] = []
        for path in _production_files():
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in retired:
                    hits.append(f"{path.name}:{node.lineno} .{node.attr}")
        self.assertEqual(hits, [])

    def test_extra_ignore_source_trap(self):
        """Mutation trap: removing the explicit config breaks the contract."""
        text = MODEL_SRC.read_text(encoding="utf-8")
        self.assertIn("model_config = ConfigDict(extra=\"ignore\")", text)
        self.assertIn("def _migrate_legacy_payload(cls, data)", text)
        self.assertIn("@model_validator(mode=\"before\")", text)

    def test_pages_has_no_strategy_card_or_grade_table(self):
        text = PAGES_SRC.read_text(encoding="utf-8")
        for token in ("<h2>Strategy</h2>", "data-grade", "Strategy 2 evidence", "Advisor report"):
            self.assertNotIn(token, text)


if __name__ == "__main__":
    unittest.main()
