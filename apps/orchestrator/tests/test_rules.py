"""Pure rules. No database and no IB."""

import logging
import os
import unittest
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from athena_exec.accounts import active_accounts, stamp_legacy_accounts, trading_mode
from athena_exec.gate import live_block_reason
from athena_exec.options import choose_expiry, choose_strikes, expiry_band, strike_shortlist
from athena_exec.slots import cash_open, draft_allowed, observe_allowed, slot_state
from athena_marketdata.pricing import Bar
from athena_orchestrator.money import DASH, cash_rows, convert, ledger, marked, report_currency, show
from athena_orchestrator.pages import PROFILES, _position_nlv_stat, sim_targets
from athena_orchestrator.runtime import (
    begin,
    bind_progress,
    cycle_view,
    finish,
    install_activity_log,
    mark,
    note_activity,
    note_loop,
    restore,
    wait,
    wait_remaining,
)
from athena_orchestrator.sim import _add_months, duration_for
from athena_risk import CycleBook, allowed_open, block_reason, block_ticket_reason, book_amount
from athena_settings.model import AISettings, AgentPrompt, IBSlots, RiskLimits, SettingsPayload, standard_payload
from athena_settings.prompts import PREDICTION_NAME, default_agents, range_names, resolved_agents
from athena_settings.repository import SettingsVersion, format_settings, save_settings, set_knob
from athena_settings.resolve import (
    allowlist_ids,
    bot_username,
    control_flag,
    deepseek_token,
    itick_key,
    live_allowlist,
    live_settings,
    pick,
    scoring_model,
)
from athena_strategy.schemas import parse_response
from athena_strategy.classifiers import clean_classifiers
from athena_strategy.draft_facts import format_draft_reason, moneyness
from athena_strategy.pool import clean_symbol, lookup_company, parse_chart, parse_finviz
from athena_strategy.price import price_tags, rsi
from athena_strategy.tags import DIP_BOUGHT, LOWER_RAIL, NEWS_WASH, PRICE_WEAK, PULLBACK, TAG_REGISTRY, VOLUME_SPIKE


def _legacy(prefix: str) -> str:
    return next(
        spec.name
        for spec in TAG_REGISTRY.values()
        if spec.status == "legacy_price_proxy" and spec.name.startswith(prefix)
    )
HKT = ZoneInfo("Asia/Hong_Kong")
TODAY = date(2026, 10, 10)


def _limits(**updates) -> RiskLimits:
    base = dict(
        profile="test",
        max_symbol_pct_nav=20,
        cash_reserve_pct=30,
        daily_loss_halt_pct=5,
        max_contracts_per_symbol=12,
        max_position_per_symbol=0,
        min_rv_pctl_new_short=50,
        min_dte_new=7,
        max_short_opt_margin_pct=50,
        earnings_blackout_days=7,
        max_orders_per_day=10,
    )
    base.update(updates)
    return RiskLimits(**base)


def _open(**kwargs):
    return dict(
        slot="athena",
        draft_status="approved",
        halted=False,
        account_id="PAPER",
        instrument="STK",
        limit_price=Decimal("10"),
    ) | kwargs


class _Cursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self):
        return None if not self.rows else self.rows[0]

    def fetchall(self):
        return list(self.rows)


class _Conn:
    def __init__(self, rows=None):
        self.rows = [] if rows is None else rows
        self.calls = []
        self.committed = False

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        return _Cursor(self.rows)

    def commit(self):
        self.committed = True


class GateTest(unittest.TestCase):
    def test_approved_stock_and_option_open_the_gate(self) -> None:
        self.assertIsNone(live_block_reason(**_open()))
        self.assertIsNone(live_block_reason(**_open(instrument="OPT", limit_price=Decimal("1.25"))))

    def test_each_block_names_its_reason(self) -> None:
        self.assertEqual(live_block_reason(**_open(draft_status="pending")), "draft is not approved")
        self.assertEqual(live_block_reason(**_open(halted=True)), "trading is halted")
        self.assertEqual(live_block_reason(**_open(slot="idle")), "outside athena slot")
        self.assertEqual(live_block_reason(**_open(account_id="")), "account id is empty")
        self.assertEqual(live_block_reason(**_open(instrument="BAG")), "draft has no stock limit contract")
        self.assertEqual(live_block_reason(**_open(limit_price=Decimal("0"))), "draft has no limit price")
        self.assertEqual(live_block_reason(**_open(limit_price=None)), "draft has no limit price")


class RiskTest(unittest.TestCase):
    def test_money_cap_off_uses_the_contract_cap(self) -> None:
        self.assertEqual(allowed_open(_limits(), Decimal("100"), Decimal("100")), 12)

    def test_one_contract_above_the_slack_uses_the_contract_cap(self) -> None:
        limits = _limits(max_position_per_symbol=1000)
        self.assertEqual(allowed_open(limits, Decimal("20"), Decimal("100")), 12)

    def test_no_room_returns_zero(self) -> None:
        limits = _limits(max_position_per_symbol=1000)
        self.assertEqual(allowed_open(limits, Decimal("8"), Decimal("100"), existing=Decimal("1100")), 0)

    def test_room_counts_whole_contracts(self) -> None:
        limits = _limits(max_position_per_symbol=1000, max_contracts_per_symbol=12)
        self.assertEqual(allowed_open(limits, Decimal("2"), Decimal("100")), 5)

    def test_position_cap_uses_book_currency_fx(self) -> None:
        from athena_strategy.drafts import book_position_units

        # USD name on an HKD book: $100 × 1 share → HK$780 at 7.8
        unit, existing, err = book_position_units(
            Decimal("100"), Decimal("0"), "USD", "HKD", {"USD": Decimal("7.8")},
        )
        self.assertIsNone(err)
        self.assertEqual(unit, Decimal("780"))
        self.assertEqual(existing, Decimal("0"))
        limits = _limits(max_position_per_symbol=7800, max_contracts_per_symbol=100)
        # 7800 × 1.1 slack / 780 ≈ 11 shares in book HKD
        self.assertEqual(allowed_open(limits, unit, Decimal(1), existing), 11)

        # Same local $100 without FX would wrongly allow far more against an HKD-sized cap
        self.assertGreater(allowed_open(limits, Decimal("100"), Decimal(1), Decimal(0)), 11)

        missing, _ex, gap = book_position_units(
            Decimal("100"), Decimal("0"), "USD", "HKD", {},
        )
        self.assertIsNone(missing)
        self.assertEqual(gap, "missing fx rate USD")

        same, same_ex, same_err = book_position_units(
            Decimal("50"), Decimal("100"), "HKD", "HKD", {},
        )
        self.assertIsNone(same_err)
        self.assertEqual(same, Decimal("50"))
        self.assertEqual(same_ex, Decimal("100"))

    def test_block_reason_names_each_cap(self) -> None:
        limits = _limits(max_position_per_symbol=1000)
        self.assertEqual(block_reason(0, limits), "contracts must be at least 1")
        self.assertEqual(block_reason(13, limits), "contracts exceed max_contracts_per_symbol")
        self.assertEqual(block_reason(9, limits, orders_today=10), "orders exceed max_orders_per_day")
        self.assertEqual(
            block_reason(1, limits, nav=Decimal("100"), symbol_value=Decimal("30")),
            "symbol exceeds max_symbol_pct_nav",
        )
        self.assertEqual(
            block_reason(
                1, limits, nav=Decimal("100"), cash=Decimal("10"),
                cash_need=Decimal("1"), needs_cash=True,
            ),
            "cash is below cash_reserve_pct",
        )
        # Preemptive cash-only gate is gone: without cash_need, skip the reserve check.
        self.assertIsNone(
            block_reason(1, limits, nav=Decimal("100"), cash=Decimal("10"), needs_cash=True),
        )
        self.assertEqual(
            block_reason(1, limits, nav=Decimal("100"), margin=Decimal("60")),
            "margin exceeds max_short_opt_margin_pct",
        )
        self.assertEqual(block_reason(1, limits, rv_pctl=10), "rv percentile is below min_rv_pctl_new_short")
        self.assertEqual(block_reason(1, limits, dte=3), "dte is below min_dte_new")
        self.assertEqual(block_reason(1, limits, earnings_in_days=2), "earnings blackout")
        self.assertIsNone(block_reason(1, limits, rv_pctl=None, dte=None, nav=None))
        self.assertIsNone(block_reason(1, limits, opening=False, rv_pctl=1, dte=1))

    def test_margin_excess_liquidity_cash_reserve(self) -> None:
        """Negative TotalCashValue is fine when ExcessLiquidity stays above the floor."""
        limits = _limits(cash_reserve_pct=30, max_symbol_pct_nav=100, max_short_opt_margin_pct=100)
        # NAV 581k, cash −621k, EL 250k → small BUY leaves EL ~43% of NAV.
        self.assertIsNone(
            block_reason(
                1, limits,
                nav=Decimal("581000"),
                cash=Decimal("-621000"),
                excess=Decimal("250000"),
                cash_need=Decimal("227"),
                needs_cash=True,
            ),
        )
        # Same book, huge need that would pull post-trade EL under 30%.
        self.assertEqual(
            block_reason(
                1, limits,
                nav=Decimal("581000"),
                cash=Decimal("-621000"),
                excess=Decimal("250000"),
                cash_need=Decimal("100000"),
                needs_cash=True,
            ),
            "cash is below cash_reserve_pct",
        )
        # Missing EL falls back to TotalCashValue (negative → block).
        self.assertEqual(
            block_reason(
                1, limits,
                nav=Decimal("581000"),
                cash=Decimal("-621000"),
                cash_need=Decimal("227"),
                needs_cash=True,
            ),
            "cash is below cash_reserve_pct",
        )
        from athena_strategy.drafts import cash_reserve_math, format_risk_block_detail

        math = cash_reserve_math(
            Decimal("-621000"), Decimal("581000"), Decimal("30"),
            excess=Decimal("250000"), cash_need=Decimal("227"),
        )
        self.assertEqual(math["cash_pct"], Decimal("42.99"))
        detail = format_risk_block_detail(
            tactic="BUY", contracts=1, cash=Decimal("-621000"), nav=Decimal("581000"),
            excess=Decimal("250000"), buffer=Decimal("250000"),
            cash_pct=math["cash_pct"], cash_reserve_pct=Decimal("30"),
            reserve_floor=math["reserve_floor"], shortfall=math["shortfall"],
            cash_need=Decimal("227"), reason="cash is below cash_reserve_pct",
        )
        self.assertIn("EL 42.99%", detail)
        self.assertNotIn("106.815", detail)

    def test_ticket_margin_records_the_estimate(self) -> None:
        leg = {
            "tactic": "OPEN_CSP",
            "contracts": 1,
            "limit": Decimal("1"),
            "put_strike": Decimal("100"),
            "call_strike": None,
            "multiplier": Decimal("100"),
            "orders": 1,
        }
        marks = {
            "nav": Decimal("10000"),
            "cash": Decimal("10000"),
            "margin": Decimal("0"),
            "base": "USD",
            "rates": {},
            "orders_today": 0,
            "price": Decimal("100"),
            "currency": "USD",
        }
        reason = block_ticket_reason(
            [leg],
            _limits(max_short_opt_margin_pct=10, margin_rate=20, cash_reserve_pct=0, max_symbol_pct_nav=100),
            marks,
            Decimal(0),
        )
        self.assertIn("I2: ticket breaches max_short_opt_margin_pct", reason)
        self.assertIn("estimate 2000.00", reason)
        self.assertIn("cap 1000.00", reason)
        wide = _limits(max_orders_per_day=10, cash_reserve_pct=0, max_symbol_pct_nav=100, max_short_opt_margin_pct=100)
        strangle = {
            "tactic": "OPEN_STRANGLE",
            "contracts": 1,
            "limit": Decimal("1"),
            "put_strike": Decimal("1"),
            "call_strike": Decimal("1"),
            "multiplier": Decimal("100"),
            "orders": 2,
        }
        booked = dict(marks, nav=Decimal("1000000"), cash=Decimal("1000000"), orders_today=9, price=Decimal("1"))
        self.assertEqual(
            block_ticket_reason([strangle], wide, booked, Decimal(0)),
            "I2: ticket breaches max_orders_per_day",
        )

    def test_a_missing_rate_or_mark_blocks_the_ticket(self) -> None:
        limits = _limits(
            cash_reserve_pct=0,
            max_symbol_pct_nav=100,
            max_short_opt_margin_pct=100,
            max_bucket_pct_nav=100,
            max_assign_pct_nav=100,
        )
        leg = {
            "tactic": "OPEN_CSP",
            "contracts": 1,
            "limit": Decimal("1"),
            "put_strike": Decimal("1"),
            "call_strike": None,
            "multiplier": Decimal("1"),
            "orders": 1,
            "price": Decimal("10"),
            "delta": None,
        }
        book = CycleBook(
            nav=Decimal("100000"),
            cash=Decimal("100000"),
            margin=Decimal("0"),
            orders={},
            base="HKD",
            currency="HKD",
        )
        self.assertEqual(
            block_ticket_reason([leg], limits, {}, book=book, symbol="ZZT", currency="USD"),
            "missing fx rate USD",
        )
        blank, reason = book_amount(Decimal("30"), "USD", "HKD", {})
        self.assertIsNone(blank)
        self.assertEqual(reason, "missing fx rate USD")
        converted, reason = book_amount(Decimal("30"), "USD", "HKD", {"USD": Decimal("7.8")})
        self.assertEqual(converted, Decimal("234"))
        self.assertIsNone(reason)
        priced = CycleBook(
            nav=Decimal("1000"),
            cash=Decimal("1000"),
            margin=Decimal("0"),
            orders={},
            base="HKD",
            currency="HKD",
            rates={"USD": Decimal("7.8")},
        )
        cap = _limits(
            cash_reserve_pct=0,
            max_symbol_pct_nav=20,
            max_short_opt_margin_pct=100,
            max_bucket_pct_nav=100,
            max_assign_pct_nav=100,
        )
        sized = {**leg, "price": Decimal("30")}
        self.assertEqual(
            block_ticket_reason([sized], cap, {}, book=priced, symbol="ZZT", currency="USD"),
            "cycle symbol cap",
        )
        same = CycleBook(
            nav=Decimal("1000"),
            cash=Decimal("1000"),
            margin=Decimal("0"),
            orders={},
            base="USD",
            currency="USD",
        )
        self.assertIsNone(
            block_ticket_reason([sized], cap, {}, book=same, symbol="ZZT", currency="USD"),
        )
        unmarked = {**leg, "price": None}
        usd = CycleBook(
            nav=Decimal("100000"),
            cash=Decimal("100000"),
            margin=Decimal("0"),
            orders={},
            base="USD",
            currency="USD",
        )
        self.assertEqual(
            block_ticket_reason([unmarked], limits, {}, book=usd, symbol="ZZT", currency="USD"),
            "missing mark",
        )

    def test_max_orders_per_day_is_per_symbol(self) -> None:
        from athena_risk import walk_cycle

        limits = _limits(max_orders_per_day=2, cash_reserve_pct=0, max_symbol_pct_nav=100, max_short_opt_margin_pct=100)
        # Account already has two NVDA orders today; AMD still has room.
        self.assertEqual(
            block_reason(1, limits, orders_today=2),
            "orders exceed max_orders_per_day",
        )
        self.assertIsNone(block_reason(1, limits, orders_today=1))
        book = CycleBook(
            nav=Decimal("1000000"),
            cash=Decimal("1000000"),
            margin=Decimal("0"),
            orders={"NVDA": 2, "AMD": 0},
            base="USD",
            currency="USD",
        )
        leg = {
            "tactic": "OPEN_CSP",
            "contracts": 1,
            "limit": Decimal("1"),
            "put_strike": Decimal("100"),
            "call_strike": None,
            "multiplier": Decimal("100"),
            "orders": 1,
            "price": Decimal("100"),
        }
        judged = walk_cycle(
            [
                {"symbol": "NVDA", "reason": "open", "currency": "USD", "legs": [leg], "draft_ids": ["a"]},
                {"symbol": "AMD", "reason": "open", "currency": "USD", "legs": [leg], "draft_ids": ["b"]},
            ],
            book,
            limits,
        )
        by_symbol = {ticket["symbol"]: reason for ticket, reason, _order in judged}
        self.assertEqual(by_symbol["NVDA"], "cycle orders")
        self.assertIsNone(by_symbol["AMD"])
        self.assertEqual(book.orders["AMD"], 1)
        self.assertEqual(book.orders["NVDA"], 2)

    def test_position_cap_blocks_when_the_open_does_not_fit(self) -> None:
        limits = _limits(max_position_per_symbol=1000)
        reason = block_reason(
            6,
            limits,
            price=Decimal("2"),
            multiplier=Decimal("100"),
        )
        self.assertEqual(reason, "position exceeds max_position_per_symbol")


class OptionsAndSlotsTest(unittest.TestCase):
    def test_expiry_is_nearest_35_and_at_least_21(self) -> None:
        expiries = ["20261020", "20261114", "20261218", "bad"]
        picked = choose_expiry(expiries, TODAY)
        self.assertEqual(picked, date(2026, 11, 14))
        self.assertIsNone(choose_expiry(["20261015"], TODAY))
        band = expiry_band(expiries, TODAY)
        self.assertEqual(band[0], date(2026, 11, 14))

    def test_puts_are_at_or_below_and_calls_at_or_above(self) -> None:
        strikes = [150, 160, 170, 180, 190, 200, 210, 220]
        underlying = Decimal("180")
        puts = strike_shortlist(strikes, underlying, "P", width=4, otm_pct=10, inside=False)
        calls = strike_shortlist(strikes, underlying, "C", width=4, otm_pct=10, inside=False)
        self.assertTrue(puts)
        self.assertTrue(all(strike <= underlying * Decimal("0.9") for strike in puts))
        self.assertTrue(all(strike >= underlying * Decimal("1.1") for strike in calls))
        near = strike_shortlist(strikes, underlying, "P", width=4, otm_pct=25)
        self.assertIn(Decimal("170"), near)
        self.assertNotIn(Decimal("100"), near)
        pair = choose_strikes(strikes, underlying)
        self.assertIsNotNone(pair)
        self.assertLessEqual(pair[0], underlying * Decimal("0.9"))
        self.assertGreaterEqual(pair[1], underlying * Decimal("1.1"))
        self.assertIsNone(choose_strikes([180], underlying))

    def test_a_third_quote_waits_for_a_free_line(self) -> None:
        import threading
        import time

        from athena_exec.broker import set_subscription_limit, subscription

        self.assertEqual(IBSlots().concurrent_subscriptions, 2)
        set_subscription_limit(2)
        inside: list[int] = []
        release = threading.Event()

        def occupy() -> None:
            with subscription():
                inside.append(1)
                release.wait(2)

        threads = [threading.Thread(target=occupy) for _ in range(2)]
        try:
            for thread in threads:
                thread.start()
            deadline = time.time() + 1
            while len(inside) < 2 and time.time() < deadline:
                time.sleep(0.01)
            self.assertEqual(len(inside), 2)
            third_in = threading.Event()

            def third() -> None:
                with subscription():
                    third_in.set()

            extra = threading.Thread(target=third)
            extra.start()
            time.sleep(0.15)
            self.assertFalse(third_in.is_set())
            release.set()
            extra.join(2)
            self.assertTrue(third_in.is_set())
        finally:
            release.set()
            for thread in threads:
                thread.join(2)
            set_subscription_limit(2)

    def test_a_closed_market_skips_the_live_quote(self) -> None:
        morning = datetime(2026, 10, 13, 10, 10, tzinfo=HKT)
        self.assertFalse(cash_open("QCOM", morning))
        self.assertTrue(cash_open("700", morning))
        lunch = datetime(2026, 10, 13, 12, 30, tzinfo=HKT)
        self.assertFalse(cash_open("QCOM", lunch))
        self.assertFalse(cash_open("700", lunch))
        evening = datetime(2026, 10, 13, 22, 0, tzinfo=HKT)
        self.assertTrue(cash_open("QCOM", evening))
        self.assertFalse(cash_open("700", evening))
        saturday_tail = datetime(2026, 10, 17, 2, 0, tzinfo=HKT)
        self.assertTrue(cash_open("QCOM", saturday_tail))
        self.assertFalse(cash_open("700", saturday_tail))
        saturday = datetime(2026, 10, 17, 10, 0, tzinfo=HKT)
        self.assertFalse(cash_open("QCOM", saturday))
        self.assertFalse(cash_open("700", saturday))
        self.assertFalse(cash_open("RY", morning, "ca"))
        self.assertTrue(cash_open("RY", evening, "ca"))

    def test_positions_wait_for_that_accounts_prices(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import Mock

        from athena_exec.broker import IbBroker

        contract = SimpleNamespace(
            conId=7, symbol="ZZT", multiplier="100", secType="OPT", strike=90,
            right="P", currency="USD", lastTradeDateOrContractMonth="20261218",
        )
        book = SimpleNamespace(
            contract=contract, position=-1, averageCost=150, marketPrice=0,
            marketValue=-150, unrealizedPNL=40, realizedPNL=0, account="U1",
        )
        held = SimpleNamespace(account="U1", contract=contract, position=-1, avgCost=150)
        ib = Mock()
        ib.portfolio.return_value = [book]
        ib.positions.return_value = [held]
        broker = IbBroker()
        broker._ib = ib
        rows = broker.positions("U1")
        ib.reqAccountUpdates.assert_called_once_with("U1")
        ib.portfolio.assert_called_with("U1")
        self.assertEqual(rows[0].market_price, Decimal("1.50"))
        self.assertEqual(rows[0].market_value, Decimal("-150"))
        self.assertEqual(rows[0].unrealized_pnl, Decimal("40"))
        self.assertEqual(rows[0].avg_price, Decimal("1.50"))
        ib.reqAccountUpdates.side_effect = TimeoutError()
        ib.portfolio.return_value = []
        late = broker.positions("U1")
        self.assertEqual(late[0].quantity, Decimal("-1"))
        self.assertIsNone(late[0].market_price)

    def test_a_stock_order_can_be_market_limit_or_stop(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import Mock

        from athena_exec.broker import IbBroker
        from athena_settings.prompts import AGENT_ORDER, RUN_ORDER, TRADE_NAME, default_agents

        self.assertIn(TRADE_NAME, default_agents())
        self.assertNotIn(TRADE_NAME, RUN_ORDER)
        self.assertNotIn(TRADE_NAME, AGENT_ORDER)
        broker = IbBroker()
        broker.readonly = False
        ib = Mock()
        trade = SimpleNamespace(order=SimpleNamespace(orderId=44), orderStatus=SimpleNamespace(status="Submitted"), log=[])
        ib.qualifyContracts.return_value = [SimpleNamespace()]
        ib.placeOrder.return_value = trade
        broker._ib = ib
        self.assertEqual(broker.place_market("U1", "ZZT", "BUY", 10), 44)
        market = ib.placeOrder.call_args[0][1]
        self.assertEqual(market.orderType, "MKT")
        self.assertEqual(market.tif, "DAY")
        self.assertEqual(broker.place_limit("U1", "ZZT", "BUY", 1, Decimal("9"), "GTC"), 44)
        self.assertEqual(ib.placeOrder.call_args[0][1].tif, "GTC")
        self.assertEqual(broker.place_stop_limit("U1", "ZZT", "SELL", 4, Decimal("12.4"), Decimal("12.1")), 44)
        stopped = ib.placeOrder.call_args[0][1]
        self.assertEqual(stopped.orderType, "STP LMT")
        self.assertEqual(stopped.lmtPrice, 12.4)
        self.assertEqual(stopped.auxPrice, 12.1)

    def test_one_empty_history_quiets_the_symbol(self) -> None:
        from athena_exec.broker import IbBroker

        broker = IbBroker()
        self.assertFalse(broker.history_quiet("T"))
        broker.note_history_gap("T", 162)
        self.assertTrue(broker.history_quiet("T"))
        broker.note_history_gap("QCOM", 200)
        self.assertFalse(broker.history_quiet("QCOM"))

    def test_stock_venue_maps_canada_germany_and_defaults_us(self) -> None:
        from athena_exec.broker import IbBroker, stock_contract, stock_venue
        from athena_exec.slots import cash_open, symbol_market

        self.assertEqual(stock_venue("VNP"), ("SMART", "USD"))
        self.assertEqual(stock_venue("VNP", "ca"), ("SMART", "CAD"))
        self.assertEqual(stock_venue("1810"), ("SEHK", "HKD"))
        self.assertEqual(stock_venue("IFX", "de"), ("SMART", "EUR"))
        self.assertEqual(symbol_market("IFX", "de"), "de")
        ca = stock_contract("VNP", "ca")
        self.assertEqual(ca.currency, "CAD")
        self.assertEqual(ca.primaryExchange, "TSE")
        us = stock_contract("IFX")
        self.assertEqual(us.currency, "USD")
        self.assertEqual(us.primaryExchange, "")
        de = stock_contract("IFX", "de")
        self.assertEqual(de.currency, "EUR")
        self.assertEqual(de.primaryExchange, "IBIS")
        self.assertEqual(de.exchange, "SMART")
        berlin = ZoneInfo("Europe/Berlin")
        noon = datetime(2026, 10, 15, 12, 0, tzinfo=berlin)
        night = datetime(2026, 10, 15, 20, 0, tzinfo=berlin)
        self.assertTrue(cash_open("IFX", noon, "de"))
        self.assertFalse(cash_open("IFX", night, "de"))
        broker = IbBroker()
        broker.set_markets({"IFX": "us", "VNP": "us"})
        broker.note_unknown_stock("IFX")
        broker.note_unknown_stock("VNP")
        self.assertTrue(broker.unknown_stock("IFX"))
        self.assertTrue(broker.unknown_stock("VNP"))
        broker.set_markets({"IFX": "us", "VNP": "us"})
        self.assertTrue(broker.unknown_stock("IFX"))
        self.assertTrue(broker.unknown_stock("VNP"))
        broker.set_markets({"IFX": "us", "VNP": "ca"})
        self.assertTrue(broker.unknown_stock("IFX"))
        self.assertFalse(broker.unknown_stock("VNP"))
        broker.set_markets({"IFX": "de", "VNP": "ca"})
        self.assertFalse(broker.unknown_stock("IFX"))
        self.assertFalse(broker.option_chain("IFX"))

    def test_history_162_and_head_day_parsing(self) -> None:
        from athena_exec.broker import _as_head_day, _history_162_kind
        from athena_orchestrator.backfill import second_span

        self.assertEqual(_history_162_kind("HMDS query returned no data"), "no_data")
        self.assertEqual(_history_162_kind("No market data permissions for ISLAND STK"), "permission")
        self.assertEqual(_history_162_kind("something else"), "other")
        self.assertEqual(_as_head_day(datetime(2024, 3, 15, 9, 30, tzinfo=timezone.utc)), date(2024, 3, 15))
        self.assertEqual(_as_head_day("20240315"), date(2024, 3, 15))
        self.assertEqual(_as_head_day("2024-03-15"), date(2024, 3, 15))
        self.assertIsNone(_as_head_day(""))
        self.assertIsNone(second_span(date(2024, 3, 15), date(2024, 3, 15)))
        self.assertEqual(second_span(date(2024, 6, 15), date(2024, 3, 15)), "92 D")
        self.assertEqual(second_span(date(2024, 6, 15), None), "1 Y")

    def test_slot_clock(self) -> None:
        slots = IBSlots()
        monday = date(2026, 10, 5)
        self.assertEqual(slot_state(datetime(monday.year, monday.month, monday.day, 10, 0, tzinfo=HKT), slots), "athena")
        self.assertEqual(slot_state(datetime(2026, 10, 5, 20, 0, tzinfo=HKT), slots), "mobile")
        self.assertEqual(slot_state(datetime(2026, 10, 5, 12, 30, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 10, 10, 10, 0, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 10, 5, 22, 0, tzinfo=HKT), slots), "athena")
        self.assertEqual(slot_state(datetime(2026, 10, 6, 2, 0, tzinfo=HKT), slots), "athena")
        self.assertEqual(slot_state(datetime(2026, 10, 5, 2, 0, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 10, 10, 2, 0, tzinfo=HKT), slots), "athena")
        self.assertEqual(slot_state(datetime(2026, 10, 11, 2, 0, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 10, 31, 2, 0, tzinfo=HKT), slots), "athena")
        self.assertEqual(slot_state(datetime(2026, 10, 31, 4, 30, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 11, 1, 2, 0, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 11, 2, 22, 0, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 11, 2, 22, 30, tzinfo=HKT), slots), "athena")
        self.assertEqual(slot_state(datetime(2026, 11, 3, 4, 30, tzinfo=HKT), slots), "athena")
        self.assertEqual(slot_state(datetime(2026, 11, 3, 5, 0, tzinfo=HKT), slots), "idle")
        self.assertEqual(slot_state(datetime(2026, 11, 2, 10, 0, tzinfo=HKT), slots), "athena")
        custom = IBSlots(athena_slots="HKT 09:30-12:00, 13:00-16:00, 21:00-03:00")
        self.assertEqual(slot_state(datetime(2026, 11, 2, 21, 45, tzinfo=HKT), custom), "athena")
        afternoon = datetime(2026, 10, 5, 17, 0, tzinfo=HKT)
        self.assertTrue(observe_allowed(afternoon, slots, "always"))
        self.assertFalse(draft_allowed(afternoon, slots, "athena"))
        self.assertFalse(observe_allowed(datetime(2026, 10, 10, 12, 0, tzinfo=HKT), slots, "always"))
        paper = PROFILES["paper"]
        self.assertEqual(paper, (25, 20, 8, 5, 40, 21, 20000, 6, 35, 7))
        self.assertEqual(next(name for name, preset in PROFILES.items() if preset == paper), "paper")
        changed = paper[:7] + (50,) + paper[8:]
        self.assertIsNone(next((name for name, preset in PROFILES.items() if preset == changed), None))
        # S0d (booklet 16 §16.7 R3/R6): the strategy-grade appetite knobs are
        # gone. Profile matching now compares only the ten stored risk limits.
        from athena_orchestrator.pages import matched_profile

        self.assertEqual(list(PROFILES), ["defensive", "standard", "harvest", "aggressive", "paper"])
        for name, preset in PROFILES.items():
            self.assertEqual(matched_profile(preset), name)
        changed_ten = tuple(value + 1 for value in PROFILES["defensive"])
        self.assertEqual(matched_profile(changed_ten), "custom")
        self.assertEqual(matched_profile(PROFILES["paper"]), "paper")
        self.assertNotIn(7, {preset[5] for name, preset in PROFILES.items() if name != "paper"})

    def test_a_deadlocked_bar_write_is_tried_again(self) -> None:
        from psycopg.errors import DeadlockDetected

        from athena_marketdata.pricing import run_bar_write

        class Conn:
            def __init__(self) -> None:
                self.writes = 0
                self.commits = 0
                self.rollbacks = 0

            def commit(self) -> None:
                self.commits += 1

            def rollback(self) -> None:
                self.rollbacks += 1

        conn = Conn()

        def write() -> None:
            conn.writes += 1
            if conn.writes == 1:
                raise DeadlockDetected()

        self.assertTrue(run_bar_write(conn, write))
        self.assertEqual(conn.writes, 2)
        self.assertEqual(conn.commits, 1)
        self.assertEqual(conn.rollbacks, 1)

    def test_filled_is_only_an_athena_order(self) -> None:
        from athena_bots.telegram import fill_text

        own = fill_text(
            "U1", "SKHY", "MANUAL", "BUY", "draft_1", "151.5",
            shares=10, multiplier="1", commission="1.25", commission_currency="USD",
        )
        self.assertTrue(own.startswith("Filled BUY SKHY MANUAL"))
        self.assertIn("10 @ 151.50", own)
        self.assertIn("Cost $1,515", own)
        self.assertIn("Fee 1.25 USD", own)
        self.assertIn("Draft draft_1", own)
        external = fill_text("U1", "SKHY", "EXTERNAL", "BOT", "", "152.12", 100)
        self.assertEqual(
            external,
            "External buy SKHY\n100 @ 152.12\nCost $15,212\nAccount U1",
        )
        self.assertNotIn("Filled", external)
        sold = fill_text("U1", "SKHY", "EXTERNAL", "SLD", "", "10", 5)
        self.assertTrue(sold.startswith("External sell SKHY"))
        self.assertIn("Credit $50", sold)
        option = fill_text(
            "U1", "NVDA", "OPEN_CSP", "SELL", "draft_p", "2.15",
            shares=1, multiplier="100", commission="0.65", commission_currency="USD", sec_type="OPT",
        )
        self.assertIn("1 @ 2.15", option)
        self.assertIn("Credit $215", option)
        self.assertIn("Multiplier 100", option)
        self.assertIn("Fee 0.65 USD", option)

    def test_a_strike_from_another_class_is_not_quoted(self) -> None:
        from athena_exec.broker import _class_strikes

        class Contract:
            def __init__(self, strike, trading_class):
                self.strike = strike
                self.tradingClass = trading_class

        class Detail:
            def __init__(self, contract):
                self.contract = contract

        strikes = _class_strikes([
            Detail(Contract(200.0, "NVDA")),
            Detail(Contract(203.0, "NVDA1")),
            Detail(Contract(205.0, "NVDA")),
        ], "NVDA")
        self.assertEqual(strikes, [200.0, 205.0])


class DraftFactsTest(unittest.TestCase):
    def test_moneyness_band_and_sides(self) -> None:
        self.assertEqual(moneyness(Decimal("100"), Decimal("100"), "P"), "ATM")
        self.assertEqual(moneyness(Decimal("100.5"), Decimal("100"), "P"), "ATM")
        self.assertEqual(moneyness(Decimal("98"), Decimal("100"), "P"), "ITM")
        self.assertEqual(moneyness(Decimal("102"), Decimal("100"), "P"), "OTM")
        self.assertEqual(moneyness(Decimal("102"), Decimal("100"), "C"), "ITM")
        self.assertEqual(moneyness(Decimal("98"), Decimal("100"), "C"), "OTM")
        self.assertIsNone(moneyness(None, Decimal("100"), "P"))

    def test_format_draft_reason_adds_counsel(self) -> None:
        self.assertEqual(format_draft_reason("Close now.", "Take shares"), "Close now.\n\nCounsel: Take shares")
        self.assertEqual(format_draft_reason("Close now.", ""), "Close now.")


class MoneyAndSettingsTest(unittest.TestCase):
    def test_convert_uses_the_stored_rate(self) -> None:
        rates = {"USD": Decimal("7.8")}
        self.assertEqual(convert(Decimal("10"), "USD", "HKD", "HKD", rates), Decimal("78"))
        self.assertEqual(convert(Decimal("10"), "HKD", "HKD", "HKD", rates), Decimal("10"))
        self.assertIsNone(convert(Decimal("10"), "EUR", "HKD", "HKD", rates))
        self.assertEqual(show(None, "EUR"), DASH)
        self.assertEqual(marked(Decimal("-12.5"), "USD"), "−$12.50")
        self.assertEqual(marked(Decimal("1000"), "JPY"), "¥1,000")
        rows = cash_rows({"USD": Decimal("-1.5"), "HKD": Decimal("10")})
        self.assertEqual(rows[0][0], "HKD")
        self.assertEqual(rows[1][1], "−1.50")

    def test_ledger_and_report_currency(self) -> None:
        conn = _Conn(rows=[("USD", {"USD": "3.5"}, {"USD": "1"})])
        base, cash, rates = ledger(conn, "ZZTEST")
        self.assertEqual(base, "USD")
        self.assertEqual(cash["USD"], Decimal("3.5"))
        self.assertEqual(rates["USD"], Decimal("1"))
        empty = _Conn()
        self.assertEqual(ledger(empty, "ZZTEST"), ("", {}, {}))
        self.assertEqual(report_currency(empty, ""), "HKD")

    def test_pick_inherits_env_and_empty_string_wins(self) -> None:
        with patch.dict(os.environ, {"ATHENA_TEST_TOKEN": "from-env"}):
            self.assertEqual(pick(None, "ATHENA_TEST_TOKEN"), "from-env")
            self.assertEqual(pick("", "ATHENA_TEST_TOKEN"), "")
            self.assertEqual(pick(" saved ", "ATHENA_TEST_TOKEN"), "saved")
        settings = standard_payload()
        self.assertEqual(scoring_model(settings), "deepseek-flash")
        renamed = settings.model_copy(update={"ai": settings.ai.model_copy(update={"model": "deepseek-chat"})})
        self.assertEqual(scoring_model(renamed), "deepseek-chat")
        with patch.dict(os.environ, {"TELEGRAM_BOT_USERNAME": "@athena_test"}):
            self.assertEqual(bot_username(settings), "athena_test")
        cleared = settings.model_copy(
            update={"notify": settings.notify.model_copy(update={"bot_username": ""})}
        )
        self.assertEqual(bot_username(cleared), "")
        self.assertEqual(itick_key(settings), pick(settings.itick.api_key, "ITICK_API_KEY"))
        self.assertEqual(deepseek_token(settings), "")
        listed = settings.model_copy(update={"notify": settings.notify.model_copy(update={"telegram_user_ids": "1, 2"})})
        self.assertEqual(allowlist_ids(listed), {"1", "2"})
        self.assertTrue(control_flag(settings, "MISSING", "trading", True))

    def test_provider_credential_and_reasoning(self) -> None:
        legacy = AISettings.model_validate({"provider": "DIRECT"})
        self.assertEqual(legacy.provider, "DEEPSEEK")
        self.assertEqual(AISettings.model_validate({"provider": "KIMI API"}).provider, "KIMI")
        base = standard_payload()
        with patch.dict(
            os.environ,
            {
                "DEEPSEEK_TOKEN": "deep",
                "OPENROUTER_API_KEY": "open",
                "ANTHROPIC_API_KEY": "claude",
                "MOONSHOT_API_KEY": "kimi",
            },
        ):
            expected = {
                "DEEPSEEK": "deep",
                "OPENROUTER": "open",
                "CLAUDE": "claude",
                "KIMI": "kimi",
                "DSH": "",
            }
            for provider, token in expected.items():
                probe = base.model_copy(update={"ai": base.ai.model_copy(update={"provider": provider})})
                self.assertEqual(deepseek_token(probe), token)
        cleared = base.model_copy(
            update={"ai": base.ai.model_copy(update={"provider": "DEEPSEEK", "deepseek_token": ""})}
        )
        self.assertEqual(deepseek_token(cleared), "")
        # S0c: ai_client.request_body retired; AI request bodies belong to §5.3.
        self.assertTrue(default_agents()["Consolidator"].reasoning)
        self.assertFalse(default_agents()["Location"].reasoning)
        stored = standard_payload()
        stored.agents["Consolidator"] = AgentPrompt(system="Keep this.", execution="Run this.")
        self.assertTrue(resolved_agents(stored)["Consolidator"].reasoning)

    def test_a_normal_save_cannot_change_privilege(self) -> None:
        current = standard_payload()
        version = SettingsVersion(id=1, author="seed", note="n", **current.model_dump())
        changed = current.model_copy(update={"privilege": "opens_only"})
        with patch("athena_settings.repository.load_active", return_value=version):
            with self.assertRaises(ValueError) as caught:
                save_settings(object(), "ZZTEST", changed, "tester", "try")
        self.assertEqual(str(caught.exception), "privilege stays all_orders")
        with self.assertRaises(ValueError) as knob:
            set_knob(object(), "ZZTEST", "privilege", "opens_only", "tester")
        self.assertEqual(str(knob.exception), "privilege stays all_orders")
        text = format_settings(version)
        self.assertIn("privilege all_orders", text)

    def test_accounts_follow_the_mode(self) -> None:
        with patch.dict(os.environ, {"ATHENA_TRADING_MODE": "approve_gated_live", "ATHENA_IB_ACCOUNT_IDS": "A, B"}):
            self.assertEqual(trading_mode(), "live")
            self.assertEqual(active_accounts(), ["A", "B"])
        with patch.dict(os.environ, {"ATHENA_TRADING_MODE": "paper", "ATHENA_IB_PAPER_ACCOUNT_ID": "PAPER1"}):
            self.assertEqual(active_accounts(), ["PAPER1"])
        with patch.dict(os.environ, {"ATHENA_TRADING_MODE": "paper", "ATHENA_IB_PAPER_ACCOUNT_ID": ""}):
            self.assertEqual(stamp_legacy_accounts(object()), 0)
        conn = _Conn()
        conn.rows = []

        class _Result:
            rowcount = 1

        class _Writer(_Conn):
            def execute(self, sql, params=None):
                self.calls.append((sql, params))
                return _Result()

        writer = _Writer()
        with patch.dict(os.environ, {"ATHENA_IB_PAPER_ACCOUNT_ID": "PAPER1"}):
            updated = stamp_legacy_accounts(writer)
        self.assertEqual(updated, 8)
        self.assertTrue(writer.committed)
        with patch("athena_settings.resolve.active_accounts", return_value=[]):
            self.assertIsNone(live_settings(object()))
        with patch.dict(os.environ, {"TELEGRAM_ALLOWLIST_USER_IDS": "9"}), patch(
            "athena_settings.resolve.live_settings", return_value=None
        ):
            self.assertEqual(live_allowlist(object()), {"9"})


class PoolAndIvTest(unittest.TestCase):
    def test_classifiers_and_symbols(self) -> None:
        self.assertEqual(clean_classifiers("semis, not_a_code, SEMIS; mag7"), "SEMIS,MAG7")
        self.assertEqual(clean_symbol(" nvda "), "NVDA")
        self.assertEqual(clean_symbol("700"), "700")
        with self.assertRaises(ValueError):
            clean_symbol("..")
        with self.assertRaises(ValueError):
            clean_symbol("HAS SPACE")

    def test_finviz_and_chart_parsers(self) -> None:
        html = (
            "<title>NVDA - NVIDIA Corp Stock Price</title>"
            ">Market Cap</div></td><td><b>5.5T</b></td>"
            ">Price</div></td><td><b>180.25</b></td>"
            ">Prev Close</div></td><td><b>179.10</b></td>"
            '<a href="screener.ashx?v=111&f=sec_technology">Technology</a>'
            '<a href="screener.ashx?v=111&f=ind_semis">Semiconductors</a>'
        )
        parsed = parse_finviz(html)
        self.assertEqual(parsed["name"], "NVIDIA Corp")
        self.assertEqual(parsed["market_cap"], Decimal("5500000000000"))
        self.assertEqual(parsed["price"], Decimal("180.25"))
        self.assertEqual(parsed["sector"], "Technology")
        chart = parse_chart(
            {"chart": {"result": [{"meta": {"longName": "Nokia", "regularMarketPrice": 4.2, "previousClose": 4.1}}]}}
        )
        self.assertEqual(chart["name"], "Nokia")
        self.assertIsNone(chart["market_cap"])
        self.assertEqual(parse_chart({})["name"], "")

    def test_lookup_uses_the_page_then_the_chart(self) -> None:
        page = "<title>NOK - Nokia Stock Price</title>>Price</div></td><td><b>4.20</b></td>"
        with patch("athena_strategy.pool._get", return_value=page):
            found = lookup_company("NOK")
        self.assertEqual(found["name"], "Nokia")
        body = '{"chart":{"result":[{"meta":{"shortName":"Tencent","regularMarketPrice":380}}]}}'
        with patch("athena_strategy.pool._get", return_value=body):
            hk = lookup_company("700")
        self.assertEqual(hk["name"], "Tencent")

class SimMathAndRuntimeTest(unittest.TestCase):
    def test_duration_and_month_add(self) -> None:
        start = date(2026, 9, 10)
        span = (date.today() - (start - timedelta(days=400))).days + 2
        years = min(5, max(1, (max(span, 1) + 364) // 365))
        self.assertEqual(duration_for(start), f"{years} Y")
        self.assertEqual(_add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(_add_months(date(2024, 1, 31), 1), date(2024, 2, 29))
        self.assertEqual(_add_months(date(2026, 11, 10), 3), date(2027, 2, 10))
        self.assertEqual(
            sim_targets(["nvda", "MRVL", "nvda", "bad symbol"], ["NVDA", "MRVL"], ["AAPL"]),
            ["NVDA", "MRVL"],
        )
        self.assertEqual(sim_targets(["AAPL"], ["NVDA"], ["AAPL"]), ["AAPL"])

    def test_cycle_view_moves_from_running_to_waiting(self) -> None:
        bind_progress(None, None)
        note_loop(60)
        begin(4)
        running = cycle_view()
        self.assertEqual(running["state"], "running")
        self.assertEqual(running["cycle"], 4)
        self.assertEqual(running["step"], "Session")
        mark(1, "running", "bars")
        finish(1, "2 bars")
        wait(0)
        waiting = cycle_view()
        self.assertEqual(waiting["state"], "waiting")
        self.assertEqual(waiting["remaining"], 0)
        self.assertEqual(waiting["roll"][1]["detail"], "2 bars")
        self.assertEqual(waiting["activity"], [])

    def test_cycle_progress_restores_from_cache(self) -> None:
        cache: dict = {}

        def save(payload: dict) -> None:
            cache.clear()
            cache.update(payload)

        def load() -> dict | None:
            return dict(cache) if cache else None

        bind_progress(save, load)
        note_loop(120)
        begin(7)
        finish(0, "session=ok")
        finish(1, "bars=3")
        wait(90)
        saved = dict(cache)
        self.assertEqual(saved["cycle"], 7)
        self.assertEqual(saved["state"], "waiting")
        bind_progress(None, None)
        begin(1)
        self.assertEqual(cycle_view()["cycle"], 1)
        bind_progress(save, lambda: dict(saved))
        restored = restore()
        self.assertIsNotNone(restored)
        view = cycle_view()
        self.assertEqual(view["cycle"], 7)
        self.assertEqual(view["state"], "waiting")
        self.assertEqual(view["roll"][0]["detail"], "session=ok")
        self.assertEqual(view["roll"][1]["detail"], "bars=3")
        self.assertGreater(wait_remaining(), 0)
        bind_progress(None, None)

    def test_a_running_step_keeps_recent_log_lines(self) -> None:
        import logging

        bind_progress(None, None)
        begin(5)
        note_activity("news yahoo NVDA")
        install_activity_log()
        news = logging.getLogger("athena.news")
        news.setLevel(logging.INFO)
        news.info("news yahoo QCOM")
        broker = logging.getLogger("ib_insync.wrapper")
        broker.setLevel(logging.INFO)
        broker.info("position: skipped")
        running = cycle_view()
        self.assertEqual(running["state"], "running")
        self.assertTrue(any(line.endswith("news yahoo NVDA") for line in running["activity"]))
        self.assertTrue(any(line.endswith("news yahoo QCOM") for line in running["activity"]))
        self.assertFalse(any("position:" in line for line in running["activity"]))
        wait(0)
        self.assertEqual(cycle_view()["activity"], [])


class PayloadTest(unittest.TestCase):
    def test_standard_payload_keeps_privilege(self) -> None:
        payload = standard_payload()
        self.assertEqual(payload.privilege, "all_orders")
        self.assertEqual(payload.risk.profile, "standard")
        self.assertIn("NVDA", payload.watchlist)
        with self.assertRaises(Exception):
            SettingsPayload.model_validate({"privilege": "nope", "risk": payload.risk.model_dump()})


def _book_row(market, currency: str = "USD") -> dict:
    return {"market": market, "currency": currency}


class OrdersPageTest(unittest.TestCase):
    def test_orders_sits_in_core_logic(self) -> None:
        from athena_orchestrator.console import NAV_GROUPS

        core = dict(NAV_GROUPS)["Core logic"]
        self.assertIn(("/orders", "Orders"), core)
        self.assertLess(core.index(("/positions", "Positions")), core.index(("/orders", "Orders")))

    def test_the_order_watch_uses_the_next_client_id(self) -> None:
        from athena_exec.clients import client_id
        from athena_exec.order_watch import order_client_id

        with patch.dict("os.environ", {"IB_CLIENT_ID": "2"}, clear=False):
            os.environ.pop("IB_ORDER_CLIENT_ID", None)
            self.assertEqual(client_id("session"), 2)
            self.assertEqual(client_id("orders"), 3)
            self.assertEqual(order_client_id(), 3)
            self.assertEqual(client_id("probe"), 4)
            self.assertEqual(client_id("pulse"), 5)
            self.assertEqual(client_id("telegram"), 22)
        with patch.dict("os.environ", {"IB_ORDER_CLIENT_ID": "9", "IB_CLIENT_ID": "2"}, clear=False):
            self.assertEqual(order_client_id(), 9)
            self.assertEqual(client_id("probe"), 4)


class PulseStreamTest(unittest.TestCase):
    def test_a_changed_print_moves_and_the_same_print_does_not(self) -> None:
        from athena_orchestrator.pulse import format_tick, note_print

        seen: dict[str, Decimal] = {}
        self.assertTrue(note_print(seen, "skhy", Decimal("10.50")))
        self.assertFalse(note_print(seen, "SKHY", Decimal("10.5")))
        up = format_tick("SKHY", Decimal("10.50"), Decimal("10"), market="us")
        self.assertEqual(up["price"], "10.50")
        self.assertEqual(up["change"], "+5.00%")
        self.assertEqual(up["tone"], "chg-up")
        self.assertEqual(up["type"], "price")
        self.assertEqual(up["market"], "us")
        self.assertEqual(up["last"], 10.5)
        self.assertEqual(up["change_pct"], 5.0)
        self.assertEqual(up["currency"], "USD")
        self.assertTrue(up["ts"].endswith("Z"))
        down = format_tick("SKHY", Decimal("9"), Decimal("10"), market="hk")
        self.assertEqual(down["tone"], "chg-down")
        self.assertEqual(down["change"], "-10.00%")
        self.assertEqual(down["currency"], "HKD")
        self.assertEqual(down["change_pct"], -10.0)
        flat = format_tick("SKHY", Decimal("10"), None, market="ca")
        self.assertEqual(flat["change"], "—")
        self.assertEqual(flat["tone"], "")
        self.assertIsNone(flat["change_pct"])
        self.assertEqual(flat["currency"], "CAD")

    def test_price_events_route_is_on_the_developer_api(self) -> None:
        import inspect

        from athena_orchestrator import console

        source = inspect.getsource(console)
        self.assertIn('/api/v1/events/prices', source)
        self.assertIn("_send_price_events", source)
        self.assertIn("lease_price_stream", source)

    def test_the_pulse_ivr_line_starts_at_the_left(self) -> None:
        from athena_orchestrator.console import _watch_html

        html = _watch_html([{
            "symbol": "SKHY",
            "price": "10.00",
            "change": "—",
            "tone": "",
            "band": "—",
            "high_pct": "",
            "low_pct": "",
            "iv": [12, 40],
            "rank": "12",
            "phase_class": "",
            "phase": "—",
            "tags": [],
            "side": [],
            "strikes": [],
            "dte": "—",
            "status": [],
        }])
        self.assertIn('data-fit="left"', html)
        self.assertIn("SKHY", html)

    def test_pulse_option_legs_are_expiry_right_strike_badges(self) -> None:
        from athena_orchestrator.cockpit import _watch_row, option_badge
        from athena_orchestrator.console import _watch_html

        expiry = date(2026, 11, 20)
        short_put = option_badge(expiry, "P", Decimal("210"), -1)
        long_call = option_badge(expiry, "C", Decimal("250"), 2)
        self.assertEqual(short_put, {"t": "20'NOV P 210", "cls": "red"})
        self.assertEqual(long_call, {"t": "20'NOV C 250", "cls": "green"})
        self.assertIsNone(option_badge(expiry, "P", Decimal("210"), 0))

        positions = [
            (Decimal("-1"), "OPT", expiry, "P", Decimal("210"), None),
            (Decimal("2"), "OPT", expiry, "C", Decimal("250"), None),
        ]
        row = _watch_row(
            "NVDA", None, "180.00", "—", "", "—", "", "", [], None,
            positions, (expiry, Decimal("200"), Decimal("220")), False, date(2026, 10, 14),
        )
        self.assertEqual(
            row["strikes"],
            [
                {"t": "20'NOV C 250", "cls": "green"},
                {"t": "20'NOV P 210", "cls": "red"},
            ],
        )
        html = _watch_html([row])
        self.assertIn('class="tag red">20&#x27;NOV P 210</span>', html)
        self.assertIn('class="tag green">20&#x27;NOV C 250</span>', html)
        # Plan strikes alone do not fill the option column.
        plan_only = _watch_row(
            "FLAT", None, "10.00", "—", "", "—", "", "", [], None,
            [], (expiry, Decimal("9"), Decimal("11")), False, date(2026, 10, 14),
        )
        self.assertEqual(plan_only["strikes"], [])
        self.assertEqual(plan_only["dte"], str((expiry - date(2026, 10, 14)).days))

    def test_the_cockpit_log_column_spans_both_chart_rows(self) -> None:
        from athena_orchestrator.console import _cockpit_body

        class IB:
            athena_slots = ""
            mobile_slots = ""

        class Settings:
            ib = IB()

        facts = {
            "currency": "HKD", "account": "ZZTEST", "nav": "—", "change": "—",
            "premium": "—", "premium_meta": "", "cash_pct": "", "cash": "—",
            "cash_meta": "", "pending": 0, "ttl": "", "nlv_labels": [], "months": [],
        }
        health = {"state": "ok", "ok": 5, "checks": []}
        html = _cockpit_body(facts, [], health, [], Settings(), None, "", "")
        self.assertIn('class="grid share cockpit-board"', html)
        self.assertIn('class="card log-trail"', html)
        self.assertIn('id="log-roll"', html)
        board = html.split('class="grid share cockpit-board"', 1)[1].split('<div class="card fill">', 1)[0]
        self.assertLess(board.find("sleeve nlv"), board.find("log-trail"))
        self.assertLess(board.find("log-trail"), board.find("ib session schedule"))
        self.assertLess(board.find("monthly premium"), board.find("System health"))

    def test_the_log_trail_drops_lines_that_no_longer_fit(self) -> None:
        from athena_orchestrator.runtime import _TRAIL, install_log_trail, trail_recent

        install_log_trail()
        _TRAIL.clear()
        logger = logging.getLogger("cockpit.test")
        logger.setLevel(logging.INFO)
        for index in range(150):
            logger.info("line %s", index)
        logger.warning("careful")
        recent = [line for line in trail_recent() if line["name"] == "cockpit.test"]
        self.assertLessEqual(len(trail_recent()), 120)
        self.assertEqual(recent[-1]["level"], "WARNING")
        self.assertEqual(recent[-1]["message"], "careful")
        self.assertNotIn("line 0", [line["message"] for line in recent])

    def test_a_sent_order_keeps_one_result_toast(self) -> None:
        from athena_orchestrator.console import _CLIENT_JS

        self.assertNotIn('toast("Sending"', _CLIENT_JS)
        self.assertIn('task.kind === "trade" && task.status !== "running"', _CLIENT_JS)
        self.assertIn("watchedTasks.has(id)", _CLIENT_JS)
        self.assertIn('class="status-tgl on" data-trade-gtc', _CLIENT_JS)
        self.assertIn('tif: gtcOn() ? "GTC" : "DAY"', _CLIENT_JS)
        from athena_orchestrator.tasks import trade_tif

        self.assertEqual(trade_tif(""), "GTC")
        self.assertEqual(trade_tif("day"), "DAY")

    def test_a_reset_connection_is_logged_and_released(self) -> None:
        from athena_orchestrator.httpd import QuietHandler

        class Closed(QuietHandler):
            def handle_one_request(self) -> None:
                self.path = "/api/logs"
                raise ConnectionResetError(54, "Connection reset by peer")

        probe = Closed.__new__(Closed)
        probe.client_address = ("127.0.0.1", 50964)
        with self.assertLogs("athena.http", level="INFO") as caught:
            probe.handle()
        self.assertTrue(probe.close_connection)
        self.assertIn("client closed 127.0.0.1 /api/logs", caught.output[0])

        class Broken(QuietHandler):
            def handle_one_request(self) -> None:
                raise RuntimeError("bad request")

        with self.assertRaises(RuntimeError):
            Broken.__new__(Broken).handle()


class PositionNlvTest(unittest.TestCase):
    def test_one_currency_sums_signed_market_values(self) -> None:
        card = _position_nlv_stat([
            _book_row(Decimal("22937")),
            _book_row(Decimal("-310")),
        ])
        self.assertIn("$22,627.00", card)
        self.assertIn("USD", card)

    def test_mixed_currencies_convert_into_the_settings_currency(self) -> None:
        card = _position_nlv_stat(
            [
                _book_row(Decimal("100"), "USD"),
                _book_row(Decimal("780"), "HKD"),
            ],
            "HKD",
            "HKD",
            {"USD": Decimal("7.8")},
        )
        self.assertIn("$1,560.00", card)
        self.assertIn("HKD", card)
        self.assertNotIn("mixed", card)

    def test_open_pnl_row_shows_native_currency(self) -> None:
        from athena_orchestrator.pages import _position_tr

        html = _position_tr({
            "symbol": "NVDA",
            "qty": Decimal("10"),
            "avg": Decimal("100"),
            "sec_type": "STK",
            "right": "",
            "expiry": "",
            "dte": "",
            "strike": "",
            "mark": "110.00",
            "day_change": "+2.50%",
            "day_tone": "chg-up",
            "stored_close": False,
            "market": Decimal("1100"),
            "value": "1,100.00",
            "pnl": Decimal("100"),
            "currency": "USD",
            "mult": "1",
            "multiplier": "",
            "realized": "",
            "synced": "",
            "simulated": False,
        })
        self.assertIn('class="mono pos-pnl chg-up">+100.00 USD</td>', html)
        self.assertIn('class="mono pos-mark pulse-px"', html)
        self.assertIn('<span class="px">110.00</span>', html)
        self.assertIn('<span class="px-chg chg-up">+2.50%</span>', html)
        self.assertIn('data-mult="1"', html)
        short = _position_tr({
            "symbol": "0700",
            "qty": Decimal("-100"),
            "avg": Decimal("300"),
            "sec_type": "STK",
            "right": "",
            "expiry": "",
            "dte": "",
            "strike": "",
            "mark": "310.00",
            "stored_close": False,
            "market": Decimal("-31000"),
            "value": "-31,000.00",
            "pnl": Decimal("-1000"),
            "currency": "HKD",
            "mult": "1",
            "multiplier": "",
            "realized": "",
            "synced": "",
            "simulated": False,
        })
        self.assertIn('class="mono pos-pnl chg-down">-1,000.00 HKD</td>', short)

    def test_live_book_pack_and_position_hooks(self) -> None:
        from athena_orchestrator.console import _CLIENT_JS, _EXTRA_CSS
        from athena_orchestrator.pages import (
            _position_live_pack,
            _position_nlv_stat,
            _position_pnl_stat,
            live_book_script,
        )

        rows = [{
            "symbol": "NVDA",
            "qty": Decimal("10"),
            "avg": Decimal("100"),
            "sec_type": "STK",
            "right": "",
            "expiry": "",
            "dte": "",
            "strike": "",
            "mark": "110.00",
            "stored_close": False,
            "market": Decimal("1100"),
            "value": "1,100.00",
            "pnl": Decimal("100"),
            "currency": "USD",
            "mult": "1",
            "multiplier": "",
            "realized": "",
            "synced": "",
            "simulated": False,
        }]
        pack = _position_live_pack(rows, "HKD", "HKD", {"USD": Decimal("7.8")}, sleeve_nav=100000.0)
        self.assertEqual(pack["currency"], "HKD")
        self.assertEqual(pack["sleeve_nav"], 100000.0)
        self.assertEqual(pack["rates"]["USD"], 7.8)
        self.assertEqual(pack["legs"][0]["kind"], "stock")
        self.assertEqual(pack["legs"][0]["value"], 1100.0)
        script = live_book_script(rows, "HKD", "HKD", {"USD": Decimal("7.8")}, sleeve_nav=100000.0)
        self.assertIn('id="live-book"', script)
        self.assertIn('"sleeve_nav":100000.0', script)
        nlv = _position_nlv_stat(rows, "HKD", "HKD", {"USD": Decimal("7.8")})
        self.assertIn('data-live="nlv"', nlv)
        pnl = _position_pnl_stat(rows, "HKD", "HKD", {"USD": Decimal("7.8")})
        self.assertIn('data-live="pnl"', pnl)
        self.assertIn("paintLiveTotals", _CLIENT_JS)
        self.assertIn("updateLiveBookLeg", _CLIENT_JS)
        self.assertIn("hasLiveBook", _CLIENT_JS)
        self.assertIn("flashStat", _CLIENT_JS)
        self.assertIn(".card.stat.pulse-hit", _EXTRA_CSS)
        self.assertIn('mark.querySelector(".px")', _CLIENT_JS)
        self.assertIn('mark.querySelector(".px-chg")', _CLIENT_JS)
        self.assertIn(':not(.pos-mark)', _CLIENT_JS)

    def test_pulse_watch_includes_held_stocks(self) -> None:
        from athena_orchestrator.pulse import held_stock_symbols, watch_symbols, working_order_symbols
        from athena_settings.model import standard_payload

        class Conn:
            def __init__(self):
                self.calls = []

            def execute(self, sql, params=None):
                self.calls.append((sql, params))
                class Rows:
                    def fetchall(self_inner):
                        if "FROM positions" in sql:
                            return [("NVDA",), ("AAPL",)]
                        if "FROM orders" in sql:
                            return [("AMD",)]
                        return []
                return Rows()

        conn = Conn()
        self.assertEqual(held_stock_symbols(conn, "U1"), ["NVDA", "AAPL"])
        self.assertEqual(working_order_symbols(conn, "U1"), ["AMD"])
        settings = standard_payload().model_copy(
            update={"watchlist": ["TSLA", "META"], "blocked_symbols": ["META"]},
        )
        with patch("athena_settings.load_active", return_value=settings):
            # Disabled pool names stay on the pulse list so universe rows can update.
            self.assertEqual(watch_symbols(conn, "U1"), ["TSLA", "META", "NVDA", "AAPL", "AMD"])

    def test_universe_pool_row_has_live_price_hooks(self) -> None:
        from athena_orchestrator.console import _CLIENT_JS, _EXTRA_CSS
        from athena_orchestrator.pages import _change_sort_value, _pool_row, _universe
        from athena_settings.model import standard_payload

        self.assertEqual(_change_sort_value("+1.25%"), "1.25")
        self.assertEqual(_change_sort_value("-0.50%"), "-0.50")
        self.assertEqual(_change_sort_value(DASH), "")
        settings = standard_payload().model_copy(update={"blocked_symbols": ["ZZT"]})
        with patch("athena_orchestrator.pages._closes", return_value=("10.00", "+1.00%", "chg-up")), patch(
            "athena_orchestrator.pages._year_band", return_value=(DASH, DASH, DASH)
        ), patch(
            "athena_orchestrator.pages._phase_row", return_value=("", "", "")
        ), patch(
            "athena_orchestrator.pages._pool_profile", return_value=("", None, "", "")
        ), patch(
            "athena_orchestrator.pages._rank_text", return_value=DASH
        ):
            html = _pool_row(object(), "ZZTEST", settings, "ZZT")
        self.assertIn('class="mono pool-px"', html)
        self.assertIn('class="mono pool-chg chg-up"', html)
        self.assertIn('data-symbol="ZZT"', html)
        self.assertIn('data-change="1.00"', html)
        self.assertIn('style="opacity:.45"', html)
        self.assertIn("function paintPoolTick", _CLIENT_JS)
        self.assertIn("pulse-hit", _CLIENT_JS)
        self.assertIn('data-change', _CLIENT_JS)
        self.assertIn('sortKey === "change"', _CLIENT_JS)
        self.assertIn("tr.pulse-hit .pool-px", _EXTRA_CSS)
        self.assertIn('getElementById("pool-table")', _CLIENT_JS)
        class _Pending:
            def fetchone(self):
                return (0,)

        class _Conn:
            def execute(self, *_args, **_kwargs):
                return _Pending()

        with patch("athena_orchestrator.pages.load_active", return_value=settings), patch(
            "athena_orchestrator.pulse.watch_symbols", return_value=["ZZT"],
        ), patch(
            "athena_orchestrator.pulse.note_view",
        ), patch(
            "athena_orchestrator.pages._pool_row", return_value='<tr data-symbol="ZZT"></tr>',
        ):
            page = _universe(_Conn(), "ZZTEST", {})
        self.assertIn('data-sort="symbol"', page["body"])
        self.assertIn('data-sort="price"', page["body"])
        self.assertIn('data-sort="change"', page["body"])
        self.assertIn('data-sort="cap"', page["body"])

    def test_order_gap_and_cost_from_limit_and_last(self) -> None:
        from athena_orchestrator.pages import _order_cost, _order_gap

        text, tone = _order_gap(Decimal("105"), Decimal("100"))
        self.assertEqual(text, "+5.00%")
        self.assertEqual(tone, "chg-up")
        below, down = _order_gap(Decimal("95"), Decimal("100"))
        self.assertEqual(below, "-5.00%")
        self.assertEqual(down, "chg-down")
        self.assertEqual(_order_gap(None, Decimal("100")), (DASH, ""))
        self.assertEqual(_order_cost(10, Decimal("12.5"), None, "1"), "125.00")
        self.assertEqual(_order_cost(2, Decimal("1.5"), None, "100"), "300.00")
        self.assertEqual(_order_cost(10, None, Decimal("20"), "1"), "200.00")

    def test_order_row_has_live_price_hooks(self) -> None:
        from athena_orchestrator.console import _CLIENT_JS
        from athena_orchestrator.pages import _order_tr, _orders_table

        row = {
            "id": "ord_zz",
            "account": "U1",
            "when": "2026-10-14 12:00",
            "symbol": "ZZT",
            "action": "BUY",
            "qty": 10,
            "filled": None,
            "order_type": "LMT",
            "limit": Decimal("100"),
            "stop": None,
            "status": "Submitted",
            "bucket": "working",
            "ib": "1",
            "tactic": "MANUAL",
            "kind": "stk",
            "mult": "1",
        }
        with patch("athena_orchestrator.pages._closes", return_value=("98.00", "-1.00%", "chg-down")):
            html = _order_tr(object(), row)
        self.assertIn('class="mono order-gap chg-up"', html)
        self.assertIn("+2.04%", html)
        self.assertIn('class="mono order-cost">1,000.00</td>', html)
        self.assertIn('data-symbol="ZZT"', html)
        self.assertIn('data-kind="stk"', html)
        table = _orders_table("")
        self.assertIn(">Distance<", table)
        self.assertIn(">Est. cost<", table)
        self.assertIn("function paintOrderTick", _CLIENT_JS)
        self.assertIn('getElementById("orders-feed")', _CLIENT_JS)

    def test_open_pnl_converts_and_colors_the_subtitle(self) -> None:
        from athena_orchestrator.pages import _position_pnl_stat

        card = _position_pnl_stat(
            [
                {"pnl": Decimal("10"), "currency": "USD"},
                {"pnl": Decimal("-7.8"), "currency": "HKD"},
            ],
            "HKD",
            "HKD",
            {"USD": Decimal("7.8")},
        )
        self.assertIn("+70.20", card)
        self.assertIn('class="value up"', card)
        self.assertIn('class="meta up"', card)
        self.assertNotIn("mixed", card)
        down = _position_pnl_stat(
            [{"pnl": Decimal("-5"), "currency": "HKD"}],
            "HKD",
            "HKD",
            {},
        )
        self.assertIn("-5.00", down)
        self.assertIn('class="value down"', down)
        self.assertIn('class="meta down"', down)

    def test_a_missing_fx_rate_stays_blank(self) -> None:
        card = _position_nlv_stat(
            [_book_row(Decimal("10"), "USD"), _book_row(Decimal("10"), "HKD")],
            "HKD",
            "HKD",
            {},
        )
        self.assertIn(DASH, card)
        self.assertIn("no HKD rate", card)
        self.assertNotIn("mixed", card)

    def test_a_flat_book_and_a_missing_mark_stay_blank(self) -> None:
        self.assertIn(DASH, _position_nlv_stat([]))
        card = _position_nlv_stat([_book_row(None), _book_row(Decimal("10"))])
        self.assertIn("$10.00", card)
        self.assertIn("1 unmarked", card)


class ViewAndCycleTest(unittest.TestCase):
    def tearDown(self) -> None:
        from athena_orchestrator.view import bind_view

        bind_view(None)
        wait(0)

    def test_the_pulse_keeps_enabled_names_for_this_account(self) -> None:
        from athena_orchestrator.pulse import enabled_symbols
        from athena_settings.model import standard_payload

        settings = standard_payload().model_copy(update={
            "watchlist": ["AAA", "BBB", "CCC"],
            "blocked_symbols": ["BBB"],
        })
        self.assertEqual(enabled_symbols(settings), ["AAA", "CCC"])

    def test_a_cycle_copy_keeps_only_enabled_names(self) -> None:
        from athena_settings.model import cycle_book, open_symbols, standard_payload

        settings = standard_payload().model_copy(update={
            "watchlist": ["AAA", "BBB"],
            "blocked_symbols": ["BBB"],
        })
        scoped = cycle_book(settings)
        self.assertEqual(scoped.watchlist, ["AAA"])
        self.assertEqual(settings.watchlist, ["AAA", "BBB"])
        self.assertIsNot(scoped, settings)
        self.assertEqual(open_symbols(settings, ["AAA", "BBB", "CCC"]), ["AAA", "CCC"])

    def test_the_view_menu_switches_listed_accounts(self) -> None:
        from unittest.mock import patch

        from athena_orchestrator.console import _nav_entries, _view_switch
        from athena_orchestrator.view import bind_view

        groups = dict(_nav_entries())
        self.assertEqual(next(iter(groups)), "View")
        self.assertEqual(groups["View"], ())
        self.assertIn(("/accounts", "Accounts"), groups["Configs"])
        self.assertNotIn(("/accounts", "Accounts"), groups["Core logic"])
        # S0c: the strategy-era pages are gone from the menu in every mode.
        for gone in ("/simulation", "/phase", "/audit", "/orchestration", "/prediction", "/volatility"):
            self.assertNotIn(gone, [href for href, _label in groups["Configs"]])
            self.assertNotIn(gone, [href for href, _label in groups["Core logic"]])
        with (
            patch("athena_exec.accounts.active_accounts", return_value=["U1", "U2"]),
            patch("athena_orchestrator.view.active_accounts", return_value=["U1", "U2"]),
        ):
            bind_view("athena_view=U2")
            html = _view_switch(None)
        self.assertIn('data-view-pick', html)
        self.assertIn('value="U2" selected', html)
        self.assertIn(">U1<", html)

    def test_the_view_cookie_selects_a_listed_account(self) -> None:
        from unittest.mock import patch

        from athena_orchestrator.view import bind_view, current_view

        with patch("athena_orchestrator.view.active_accounts", return_value=["A", "B"]):
            bind_view(None)
            self.assertEqual(current_view(), "A")
            bind_view("athena_view=B")
            self.assertEqual(current_view(), "B")
            bind_view("other=1; athena_view=NOPE")
            self.assertEqual(current_view(), "A")

    def test_view_this_book_replaces_the_current_button(self) -> None:
        from athena_orchestrator.pages import _account_card

        facts = {"nlv": "1", "cash": "1", "positions": 0}
        other = _account_card("Live", "LIVE", "U2", False, facts, "p")
        self.assertIn("View this book", other)
        self.assertIn('data-cmd="view-account"', other)
        self.assertNotIn("Current", other)
        viewing = _account_card("Live", "LIVE", "U1", True, facts, "p")
        self.assertIn("VIEWING", viewing)
        self.assertIn(">Viewing<", viewing)

    def test_a_session_switch_is_stored_on_that_account(self) -> None:
        from unittest.mock import patch

        from athena_orchestrator.pages import _controls_for

        with (
            patch("athena_orchestrator.pages.active_accounts", return_value=["A", "B"]),
            patch("athena_orchestrator.pages.load_active", side_effect=lambda _conn, owner: owner),
        ):
            self.assertEqual(_controls_for(None, "A", "B"), ("B", "B"))
            self.assertEqual(_controls_for(None, "A", "EXTRA"), ("A", "A"))

    def test_the_data_cycle_syncs_every_account_without_strategy_calls(self) -> None:
        """S0c: accounts -> bars -> news -> drafts expiry -> backup (5 steps)."""
        from unittest.mock import MagicMock, patch

        from athena_orchestrator.paper import run_paper_cycle
        from athena_settings.model import standard_payload
        from athena_settings.repository import SettingsVersion

        def version() -> SettingsVersion:
            data = standard_payload().model_dump()
            data.update(id=1, author="t", note="t")
            return SettingsVersion.model_validate(data)

        book_a = version()
        book_b = version()

        def load(_conn, account: str):
            return book_a if account == "A" else book_b

        snap = MagicMock()
        snap.name = "athena.json"
        seen: list[tuple] = []

        def spy(index: int, status: str, detail: str = "") -> None:
            seen.append((index, status, detail))
            mark(index, status, detail)

        with (
            patch("athena_orchestrator.paper.active_accounts", return_value=["A", "B"]),
            patch("athena_orchestrator.paper.mark", side_effect=spy),
            patch("athena_orchestrator.paper.seed_standard_if_empty"),
            patch("athena_orchestrator.paper.load_active", side_effect=load),
            patch("athena_orchestrator.paper.run_session", return_value=[]),
            patch("athena_orchestrator.paper.write_watchlist_bars", return_value=0),
            patch("athena_orchestrator.paper.ingest_news", return_value=0),
            patch("athena_orchestrator.paper.expire_pending", return_value=[]),
            patch("athena_orchestrator.paper.write_snapshot", return_value=snap),
            patch("athena_orchestrator.paper.prune_snapshots", return_value=0),
            patch("athena_orchestrator.paper.sync_snapshot", return_value=None),
        ):
            run_paper_cycle(MagicMock())
        self.assertIn((0, "running", "session A"), seen)
        self.assertIn((0, "running", "session B"), seen)
        steps = [(index, status) for index, status, _detail in seen]
        self.assertIn((1, "running"), steps)
        self.assertIn((2, "running"), steps)
        self.assertIn((3, "running"), steps)
        self.assertIn((4, "running"), steps)
        self.assertEqual(set(index for index, _ in steps), {0, 1, 2, 3, 4})
        self.assertTrue(all(index < 5 for index, _status, _detail in seen))


class _FakeMarksConn:
    """Minimal conn for cash-reserve backfill in decision rows."""

    def execute(self, sql, params=None):
        self.sql = " ".join(sql.split())
        self.params = params
        return self

    def fetchone(self):
        if "nav_marks" in getattr(self, "sql", ""):
            return (Decimal("1000"),)
        if "account_marks" in getattr(self, "sql", ""):
            return (Decimal("100"),)
        if "settings" in getattr(self, "sql", "") or "settings_versions" in getattr(self, "sql", ""):
            return None
        return None


class BlockedDraftsTest(unittest.TestCase):
    def test_blocked_rows_stay_off_approve(self) -> None:
        from datetime import UTC, datetime

        from athena_orchestrator.pages import _decision_trs

        html = _decision_trs([
            (datetime(2026, 10, 13, 8, 3, tzinfo=UTC), "draft_a", "SKHY", "ROLL", "blocked", "cycle margin"),
            (datetime(2026, 10, 13, 8, 4, tzinfo=UTC), "draft_b", "INTC", "OPEN_CC", "approve", "ada"),
        ])
        self.assertIn("SKHY", html)
        self.assertIn("cycle margin", html)
        self.assertIn(">BLOCKED<", html)
        self.assertIn(">APPROVED<", html)
        self.assertIn("CC", html)
        self.assertNotIn("Approve", html)
        self.assertNotIn("Blocked ·", html)
        self.assertEqual(_decision_trs([]), "")

    def test_the_drafts_badge_counts_pending(self) -> None:
        from unittest.mock import patch

        from athena_orchestrator.console import _nav_badges

        seen = []

        class Conn:
            def execute(self, sql, params=None):
                seen.append(" ".join(sql.split()))
                return self

            def fetchone(self):
                return (0,)

        with (
            patch("athena_orchestrator.console._account", return_value="U1"),
            patch("athena_orchestrator.sim.progress", return_value={"status": "idle", "total": 0, "day": 0}),
        ):
            badges = _nav_badges(Conn())
        draft_sql = next(sql for sql in seen if "FROM drafts" in sql)
        self.assertIn("status = 'pending'", draft_sql)
        self.assertNotIn("created_at", draft_sql)
        self.assertNotIn("/drafts", badges)

    def test_blocked_rows_load_one_page(self) -> None:
        import json
        from datetime import UTC, datetime

        from athena_orchestrator.pages import _PAGE, _decision_slice, _drafts

        stamp = datetime(2026, 10, 13, 8, 3, tzinfo=UTC)
        stored = [(stamp, "draft_a", "SKHY", "ROLL", "blocked", "cycle margin")] * (_PAGE + 1)

        class Conn:
            def execute(self, sql, params=None):
                self.sql = sql
                self.params = params
                return self

            def fetchall(self):
                return stored

        conn = Conn()
        rows, more, nxt = _decision_slice(conn, "U1", 0)
        self.assertIn("status = 'blocked'", " ".join(conn.sql.split()))
        self.assertEqual(conn.params[10], _PAGE + 1)
        self.assertEqual(len(rows), _PAGE)
        self.assertTrue(more)
        self.assertEqual(nxt, _PAGE)
        page = _drafts(conn, "U1", {"partial": ["rows"], "offset": ["50"]})
        payload = json.loads(page["body"])
        self.assertIn("SKHY", payload["html"])
        self.assertIn(">BLOCKED<", payload["html"])
        self.assertIn('data-cmd="decision-row"', payload["html"])
        self.assertTrue(payload["more"])
        self.assertNotIn("Approve", payload["html"])
        self.assertNotIn("Blocked ·", payload["html"])

    def test_decision_filters_narrow_the_list(self) -> None:
        from athena_orchestrator.pages import _decision_choice, _decision_slice, _drafts

        self.assertEqual(_decision_choice({"status": ["nope"], "q": ["  SKHY  "]}), ("all", "SKHY"))
        self.assertEqual(_decision_choice({"status": ["blocked"]}), ("blocked", ""))

        class Conn:
            def execute(self, sql, params=None):
                self.sql = " ".join(sql.split())
                self.params = params
                return self

            def fetchall(self):
                return []

        conn = Conn()
        _decision_slice(conn, "U1", 0, "blocked", "margin%")
        self.assertIn("decision = %s", conn.sql)
        self.assertEqual(conn.params[2], "blocked")
        self.assertIn("%margin\\%%", conn.params)
        page = _drafts(None, "", {})
        self.assertIn('data-status="blocked"', page["body"])
        self.assertIn('id="decision-keyword"', page["body"])
        self.assertIn('class="on"', page["body"])
        self.assertIn(">Approved<", page["body"])

    def test_history_filters_keep_fills_and_a_symbol(self) -> None:
        from athena_orchestrator.pages import _history, _history_visible

        filled = {"status": "filled", "symbol": "SKHY", "tactic": "OPEN_CSP", "reason": "dip", "actor": "ada"}
        rejected = {"status": "rejected", "symbol": "NVDA", "tactic": "ROLL", "reason": "no", "actor": "ada"}
        blocked = {"status": "blocked", "symbol": "INTC", "tactic": "BUY", "reason": "cash is below cash_reserve_pct", "actor": ""}
        self.assertTrue(_history_visible(filled, "filled", ""))
        self.assertFalse(_history_visible(rejected, "filled", ""))
        self.assertTrue(_history_visible(blocked, "blocked", ""))
        self.assertFalse(_history_visible(filled, "blocked", ""))
        self.assertTrue(_history_visible(filled, "all", "skhy"))
        self.assertFalse(_history_visible(filled, "all", "nvda"))
        page = _history(None, "", {})
        self.assertIn("Open a row for size, cash, fees", page["lead"])
        self.assertIn('data-status="filled"', page["body"])
        self.assertIn('data-status="approved"', page["body"])
        self.assertIn('data-status="rejected"', page["body"])
        self.assertIn('data-status="blocked"', page["body"])
        self.assertIn("No fills, approvals, or blocks yet.", page["body"])
        self.assertIn('id="history-keyword"', page["body"])
        self.assertIn(">Detail<", page["body"])

    def test_history_detail_summarizes_fill_cost_and_fee(self) -> None:
        from athena_orchestrator.console import _CLIENT_JS
        from athena_orchestrator.pages import (
            _fill_cash,
            _fill_multiplier,
            _history_detail,
            _history_item,
            _history_tr,
        )

        when = datetime(2026, 10, 14, 4, 0, tzinfo=timezone.utc)
        item = _history_item(
            when, "ZZT", "MANUAL", "P2", "filled", Decimal("-1000"), "ada", "buy dip",
            side="BUY", qty=10, price=Decimal("100"), multiplier="1",
            commission=Decimal("1.25"), commission_currency="USD", exec_id="exec1", sec_type="STK",
        )
        self.assertEqual(item["detail"], "BUY 10 @ 100.00 · cost $1,000 · fee 1.25 USD")
        self.assertEqual(_history_detail({"status": "approved", "reason": "ok", "actor": "ada"}), "ok")
        html = _history_tr(item)
        self.assertIn('class="mono hist-detail"', html)
        self.assertIn("data-json=", html)
        self.assertIn("fee 1.25 USD", html)
        self.assertIn('cmd === "history-row"', _CLIENT_JS)
        self.assertIn('cmd === "decision-row"', _CLIENT_JS)
        self.assertIn("Notional", _CLIENT_JS)
        self.assertIn("Cash need", _CLIENT_JS)
        # Stock EXTERNAL must not apply option ×100 (182 @ 8.75 = 1,592.50).
        self.assertEqual(_fill_multiplier("100", "STK"), "1")
        self.assertEqual(_fill_multiplier("", "OPT"), "100")
        cash = _fill_cash(Decimal("8.75"), 182, "BUY", "100", "STK")
        self.assertEqual(cash, Decimal("-1592.50"))
        stock = _history_item(
            when, "RDW", "EXTERNAL", "", "filled", cash, "", "",
            side="BUY", qty=182, price=Decimal("8.75"), multiplier="100",
            commission=Decimal("1.00"), commission_currency="USD", sec_type="STK",
        )
        self.assertEqual(stock["multiplier"], "1")
        self.assertEqual(stock["detail"], "BUY 182 @ 8.75 · cost $1,592.50 · fee 1.00 USD")
        self.assertIn("−$1,592.50", _history_tr(stock))
        opt = _fill_cash(Decimal("1.25"), 2, "SELL", "100", "OPT")
        self.assertEqual(opt, Decimal("250.00"))

    def test_history_includes_blocked_drafts(self) -> None:
        from datetime import UTC, datetime

        from athena_orchestrator.pages import _history_detail, _history_item, _history_tr

        when = datetime(2026, 10, 14, 5, 0, tzinfo=UTC)
        item = _history_item(
            when, "INTC", "BUY", "P2", "blocked", None, "", "cash is below cash_reserve_pct",
            qty=12, draft_id="draft_ab12",
            cash="910", nav="5000", cash_pct="-5.8", cash_reserve_pct="30",
            cash_need="1200", reserve_floor="1500", shortfall="1790",
        )
        self.assertIn("cash -5.8% (-290)", item["detail"])
        self.assertIn("< reserve 30%", item["detail"])
        self.assertIn("floor 1,500", item["detail"])
        self.assertIn("short 1,790", item["detail"])
        self.assertIn("BUY 12", _history_detail(item))
        html = _history_tr(item)
        self.assertIn(">BLOCKED<", html)
        self.assertIn("draft_ab12", html)
        self.assertIn("tag amber", html)
        self.assertIn("reserve_floor", html)

    def test_decision_row_json_has_contracts(self) -> None:
        from datetime import UTC, datetime

        from athena_orchestrator.pages import _decision_trs

        html = _decision_trs([
            (
                datetime(2026, 10, 14, 8, 0, tzinfo=UTC),
                "draft_x1", "INTC", "BUY", "blocked", "cash is below cash_reserve_pct",
                12, "P2", "cash is below cash_reserve_pct",
                {"cash": "1000", "nav": "5000", "cash_pct": "20", "cash_reserve_pct": "30", "cash_need": "1200",
                 "items": [{"detail": "BUY 12 · cash 20% NAV (below 30%) · need ~$1,200"}]},
            ),
        ])
        self.assertIn('data-cmd="decision-row"', html)
        self.assertIn("· 12", html)
        self.assertIn("cash_need", html)
        self.assertIn("1200", html)

    def test_risk_block_trail_and_cash_reserve_math(self) -> None:
        from athena_orchestrator.console import _CLIENT_JS
        from athena_orchestrator.pages import _decision_trs
        from athena_strategy.drafts import cash_comparison_view, cash_reserve_math, format_risk_block_detail, risk_block_steps

        steps = risk_block_steps(
            draft_id="draft_r1",
            symbol="INTC",
            tactic="BUY",
            contracts=12,
            reason="cash is below cash_reserve_pct",
            cash=Decimal("910"),
            nav=Decimal("5000"),
            cash_reserve_pct=Decimal("30"),
            cash_need=Decimal("1200"),
        )
        self.assertEqual(steps["reason"], "cash is below cash_reserve_pct")
        self.assertEqual(steps["contracts"], 12)
        self.assertIn("items", steps)
        self.assertIn("cash", steps)
        # Post-trade: buffer 910 − need 1200 = −290; floor 1500; shortfall 1790.
        self.assertEqual(steps["reserve_floor"], "1500")
        self.assertEqual(steps["shortfall"], "1790")
        self.assertEqual(steps["cash_pct"], "-5.8")
        self.assertIn("floor 1,500", steps["items"][0]["detail"])
        self.assertIn("short 1,790", steps["items"][0]["detail"])
        math = cash_reserve_math(
            Decimal("910"), Decimal("5000"), Decimal("30"), cash_need=Decimal("1200"),
        )
        self.assertEqual(math["reserve_floor"], Decimal("1500"))
        self.assertEqual(math["shortfall"], Decimal("1790"))
        self.assertEqual(math["cash_pct"], Decimal("-5.80"))
        detail = format_risk_block_detail(
            tactic="BUY", contracts=12, cash=Decimal("910"), nav=Decimal("5000"),
            cash_pct=math["cash_pct"], cash_reserve_pct=Decimal("30"),
            reserve_floor=math["reserve_floor"], shortfall=math["shortfall"],
            cash_need=Decimal("1200"), reason="cash is below cash_reserve_pct",
        )
        self.assertIn("BUY 12", detail)
        self.assertIn("cash -5.8% (-290)", detail)
        self.assertIn("< reserve 30%", detail)
        self.assertIn("floor 1,500 on NAV 5,000", detail)
        self.assertIn("short 1,790", detail)
        self.assertIn("1,200", detail)
        thin = cash_comparison_view(
            tactic="BUY", contracts=1, reason="cash is below cash_reserve_pct",
            trail={}, cash=Decimal("100"), nav=Decimal("1000"), cash_reserve_pct=Decimal("30"),
        )
        self.assertEqual(thin["reserve_floor"], "300")
        self.assertEqual(thin["shortfall"], "200")
        self.assertIn("cash 10% (100)", thin["detail"])
        el_view = cash_comparison_view(
            tactic="BUY", contracts=1, reason="cash is below cash_reserve_pct",
            trail={}, cash=Decimal("-621000"), nav=Decimal("581000"),
            excess=Decimal("100000"), cash_reserve_pct=Decimal("30"),
            cash_need=Decimal("227"),
        )
        self.assertIn("EL ", el_view["detail"])
        self.assertEqual(el_view["excess"], "100000")
        from datetime import UTC, datetime
        from unittest.mock import patch

        with patch(
            "athena_strategy.drafts._account_cash_marks",
            return_value=(Decimal("100"), Decimal("1000"), Decimal("30"), None),
        ):
            html = _decision_trs([
                (
                    datetime(2026, 10, 14, 8, 0, tzinfo=UTC),
                    "draft_thin", "NVDA", "BUY", "blocked", "cash is below cash_reserve_pct",
                    1, "P1", "cash is below cash_reserve_pct", {},
                ),
            ], _FakeMarksConn(), "U1")
        self.assertIn("reserve_floor", html)
        self.assertIn("300", html)
        self.assertIn("shortfall", html)
        self.assertIn("Reserve floor", _CLIENT_JS)
        self.assertIn("Shortfall", _CLIENT_JS)
        self.assertIn("Excess liquidity", _CLIENT_JS)
        self.assertIn("EL % of NAV", _CLIENT_JS)
        self.assertIn("Orders today", _CLIENT_JS)
        self.assertIn("Max orders/day", _CLIENT_JS)

    def test_day_orders_block_detail_shows_counts(self) -> None:
        from athena_orchestrator.pages import _decision_cash_view
        from athena_strategy.drafts import cash_comparison_view, format_risk_block_detail, risk_block_steps

        detail = format_risk_block_detail(
            tactic="CLOSE", contracts=1, reason="orders exceed max_orders_per_day",
            orders_today=10, max_orders_per_day=10,
        )
        self.assertEqual(detail, "CLOSE 1 · orders today 10 ≥ max 10/day")
        steps = risk_block_steps(
            draft_id="draft_ord",
            symbol="SKHY",
            tactic="CLOSE",
            contracts=1,
            reason="orders exceed max_orders_per_day",
            orders_today=10,
            max_orders_per_day=6,
        )
        self.assertEqual(steps["orders_today"], 10)
        self.assertEqual(steps["max_orders_per_day"], 6)
        self.assertIn("orders today 10 ≥ max 6/day", steps["items"][0]["detail"])
        view = cash_comparison_view(
            tactic="CLOSE", contracts=1, reason="orders exceed max_orders_per_day",
            trail={}, orders_today=3, max_orders_per_day=2,
        )
        self.assertEqual(view["orders_today"], "3")
        self.assertEqual(view["max_orders_per_day"], "2")
        self.assertIn("orders today 3 ≥ max 2/day", view["detail"])
        # Impossible inequality is never printed.
        impossible = format_risk_block_detail(
            tactic="CLOSE", contracts=1, reason="orders exceed max_orders_per_day",
            orders_today=2, max_orders_per_day=8,
        )
        self.assertNotIn("2 ≥ max 8", impossible)
        self.assertIn("orders exceed max_orders_per_day", impossible)
        # Frozen trail survives a later live count of 2 with max 8.
        frozen = risk_block_steps(
            draft_id="draft_dd8a5a",
            symbol="SKHY",
            tactic="CLOSE",
            contracts=1,
            reason="orders exceed max_orders_per_day",
            orders_today=10,
            max_orders_per_day=8,
        )
        from unittest.mock import patch

        with (
            patch("athena_strategy.drafts._orders_today", return_value=2),
            patch(
                "athena_settings.load_active",
                return_value=type("S", (), {"risk": type("R", (), {"max_orders_per_day": 8})()})(),
            ),
        ):
            kept = _decision_cash_view(
                object(), "U1", "blocked", "orders exceed max_orders_per_day", "CLOSE", 1, frozen, "SKHY",
            )
        self.assertEqual(kept["orders_today"], "10")
        self.assertEqual(kept["max_orders_per_day"], "8")
        self.assertIn("orders today 10 ≥ max 8/day", kept["detail"])
        self.assertNotIn("orders today 2 ≥ max 8/day", kept["detail"])
        contracts = format_risk_block_detail(
            tactic="BUY", contracts=13, reason="contracts exceed max_contracts_per_symbol",
            max_contracts_per_symbol=12,
        )
        self.assertIn("contracts 13 > max 12", contracts)

    def test_fill_commission_ignores_ib_unset(self) -> None:
        from types import SimpleNamespace

        from athena_exec.broker import _fill_commission

        self.assertIsNone(_fill_commission(None))
        self.assertEqual(_fill_commission(SimpleNamespace(commission=1.25)), Decimal("1.25"))
        self.assertIsNone(_fill_commission(SimpleNamespace(commission=1e308)))
