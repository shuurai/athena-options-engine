"""INIT then IDLE. Runs the data/monitor cycle (S0c). Only approved orders go to IB."""

from __future__ import annotations

import asyncio
import logging
import os
import threading

from athena_bots import start_telegram_polling
from athena_exec.accounts import active_accounts, stamp_legacy_accounts, trading_mode
from athena_exec.session import refresh_display_rates
from athena_exec.ops import consume_restart
from athena_orchestrator.backfill import start_history_backfill
from athena_orchestrator.sma_weekly_backfill import start_sma_weekly_backfill as start_sma_weekly_backfill
from athena_orchestrator.console import start_console_server
from athena_orchestrator.control import allowlist_from_env, start_control_server
from athena_orchestrator.guardian_nag import (
    install_guardian_callbacks,
    start_guardian_nag,
    stop_guardian_nag,
)
from athena_orchestrator.guardian_runner import (
    start_guardian_scheduler,
    stop_guardian_scheduler,
)
from athena_orchestrator.guardian_regime import (
    start_regime_scheduler,
    stop_regime_scheduler,
)
from athena_orchestrator.iris_reconcile import (
    start_iris_reconciler,
    stop_iris_reconciler,
)
from athena_orchestrator.paper import run_paper_cycle
from athena_orchestrator.runtime import (
    begin_running,
    begin_waiting,
    bind_database,
    note_loop,
    note_telegram,
    restore,
    wait_remaining,
)
from athena_orchestrator.tunnel import start_tunnel, stop_tunnel
from athena_settings import load_active, seed_standard_if_empty
from athena_store import apply_migrations, connect

log = logging.getLogger("athena")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return int(raw)


def _cycle_sleep(database_url: str, fallback: int) -> int:
    """Minutes from Settings, in seconds. The env value is only a fallback."""
    with connect(database_url) as conn:
        accounts = active_accounts()
        if not accounts:
            return fallback
        try:
            minutes = load_active(conn, accounts[0]).cycle_minutes
        except RuntimeError:
            return fallback
    return max(1, minutes) * 60


async def _sleep_interruptible(seconds: int) -> bool:
    """Sleep in one-second slices. True when an ops restart was requested."""
    waited = 0
    while waited < seconds:
        if consume_restart():
            return True
        step = min(1, seconds - waited)
        await asyncio.sleep(step)
        waited += step
    return False


async def run_loop() -> None:
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is not set. Copy .env.example to .env.")

    fallback = _env_int("ATHENA_LOOP_SECONDS", 300)
    cycles = _env_int("ATHENA_LOOP_CYCLES", 0)
    sleep_seconds = _cycle_sleep(database_url, fallback)

    log.info("state=INIT")
    with connect(database_url) as conn:
        applied = apply_migrations(conn)
        if applied:
            log.info("migrations=%s", ",".join(applied))
        stamped = stamp_legacy_accounts(conn)
        if stamped:
            log.info("stamped_accounts=%s", stamped)
        accounts = active_accounts()
        for account in accounts:
            if seed_standard_if_empty(conn, account):
                log.info("settings_seed account=%s profile=standard", account)

    bind_database(database_url)
    cached = restore()
    if cached:
        log.info(
            "cycle resume state=%s cycle=%s remaining=%ss",
            cached.get("state"),
            cached.get("cycle"),
            wait_remaining(),
        )

    accounts = active_accounts()
    log.info("state=IDLE mode=%s accounts=%s", trading_mode(), ",".join(accounts) or "none")
    if not accounts:
        log.info("no account configured for this mode")

    control_port = os.environ.get("ATHENA_CONTROL_PORT", "")
    if control_port:
        server = start_control_server(database_url, int(control_port), allowlist_from_env())
        threading.Thread(target=server.serve_forever, daemon=True).start()
        log.info("control_port=%s", control_port)
        public = start_tunnel(int(control_port))
        if public:
            log.info("control_url=%s", public)

    console_port = _env_int("ATHENA_CONSOLE_PORT", 8788)
    console = start_console_server(database_url, console_port, allowlist_from_env())
    threading.Thread(target=console.serve_forever, daemon=True).start()
    log.info("console_port=%s", console_port)
    start_history_backfill(database_url)
    start_sma_weekly_backfill(database_url)
    from athena_exec.order_watch import start_order_watch

    start_order_watch(database_url)
    start_guardian_scheduler(database_url)
    log.info("guardian scheduler started (R3, A/B ET-anchored)")
    # R7 (D71): Run C is a separate daemon on the same pure schedule module.
    # EXECUTED_RUNS stays ("A", "B") so the two threads never claim each other's slot.
    start_regime_scheduler(database_url)
    log.info("regime scheduler started (R7, C at 12:30 ET)")
    # V2-P2: derive missing observation events from persisted domain rows.
    start_iris_reconciler(database_url)
    log.info("iris reconciler started (V2-P2, 60s, derivable events only)")
    # R4 (D81): the callback registry must be installed BEFORE polling starts,
    # so an inline Resolve arriving on the first update is already routable.
    install_guardian_callbacks(database_url)
    start_guardian_nag(database_url)
    log.info("guardian nag started (R4, fixed 300s, state-layer uniqueness)")
    threading.Thread(
        target=refresh_display_rates, args=(database_url,), daemon=True, name="fx-rates"
    ).start()

    if os.environ.get("TELEGRAM_MODE", "polling") == "polling":
        start_telegram_polling(database_url)
        note_telegram(True)
        log.info("telegram polling")

    def cycle() -> None:
        try:
            with connect(database_url) as conn:
                run_paper_cycle(conn)
        except Exception:
            log.exception("cycle failed")

    completed = await _bootstrap_cycle(cached, sleep_seconds, cycle)
    if completed is None:
        log.info("ops restart")
        stop_tunnel()
        stop_guardian_scheduler()
        stop_regime_scheduler()
        stop_iris_reconciler()
        stop_guardian_nag()
        return
    while cycles == 0 or completed < cycles:
        if await _sleep_interruptible(sleep_seconds):
            log.info("ops restart")
            stop_tunnel()
            stop_guardian_scheduler()
            stop_regime_scheduler()
            stop_iris_reconciler()
            stop_guardian_nag()
            return
        completed += 1
        begin_running(completed)
        cycle()
        sleep_seconds = _cycle_sleep(database_url, fallback)
        note_loop(sleep_seconds)
        begin_waiting(sleep_seconds)
        log.info("health ok cycle=%s state=IDLE", completed)


async def _bootstrap_cycle(cached: dict | None, sleep_seconds: int, cycle) -> int | None:
    """Continue a cached wait, re-run an interrupted cycle, or start at #1.

    Returns None when an ops restart interrupts the resumed wait.
    """
    state = "" if cached is None else str(cached.get("state") or "")
    prior = 0 if cached is None else int(cached.get("cycle") or 0)

    if state == "waiting" and prior > 0:
        remaining = wait_remaining()
        if await _sleep_interruptible(remaining):
            return None
        completed = prior + 1
        note_loop(sleep_seconds)
        begin_running(completed)
        cycle()
        begin_waiting(sleep_seconds)
        log.info("health ok cycle=%s state=IDLE", completed)
        return completed

    if state == "running" and prior > 0:
        completed = prior
        note_loop(sleep_seconds)
        begin_running(completed)
        cycle()
        begin_waiting(sleep_seconds)
        log.info("health ok cycle=%s state=IDLE", completed)
        return completed

    note_loop(sleep_seconds)
    completed = 1
    begin_running(completed)
    cycle()
    begin_waiting(sleep_seconds)
    return completed
