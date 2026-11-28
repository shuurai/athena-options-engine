"""One data/monitor cycle: accounts → bars → news → drafts expiry → backup.

S0c (booklet 16 §16.2): the wheel / options strategy engine is gone. This cycle
emits **no** strategy drafts and imports no strategy module beyond the approval
base (``expire_pending``) and the information-lens news intake (``ingest_news``).
Orders still require an approval; ``run_session`` only settles approved orders.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import psycopg

from athena_exec import run_session
from athena_exec.accounts import active_accounts
from athena_marketdata import write_watchlist_bars
from athena_settings import cycle_book, load_active, seed_standard_if_empty, standard_payload
from athena_settings.resolve import control_flag, itick_key
from athena_store.backup import prune_snapshots, write_snapshot
from athena_store.s3 import sync_snapshot
from athena_bots import notify_expired, notify_fill
from athena_strategy.drafts import expire_pending
from athena_strategy.news import ingest_news
from athena_orchestrator.runtime import finish, mark

log = logging.getLogger("athena")


def extra_sync_ids(settings, account: str, session_ids: set[str]) -> list[str]:
    """Books to sync on this connection. An account with its own turn is left out."""
    found = []
    for entry in settings.extra_accounts:
        other = entry.account_id
        if not other or other == account or other in session_ids:
            continue
        if control_flag(settings, other, "sync", False):
            found.append(other)
    return found


def run_paper_cycle(conn: psycopg.Connection) -> None:
    """Refresh stored facts for every active account. No strategy emits."""
    mark(0, "running", "ib session")
    accounts = active_accounts()
    books = []
    for account in accounts:
        seed_standard_if_empty(conn, account)
        books.append((account, cycle_book(load_active(conn, account))))

    if books:
        session_ids = {account for account, _settings in books}
        for account, settings in books:
            mark(0, "running", f"session {account}")
            _live_session(conn, settings, account, session_ids)
        watchlist = _union_watchlist(books)
        settings = books[0][1]
        finish(0, "session=ok")
    else:
        log.info("ib_session=idle no account")
        settings = standard_payload()
        watchlist = list(settings.watchlist)
        finish(0, "session=idle")

    _shared_market(conn, watchlist, settings.itick.base_url, settings)

    expired = 0
    for account, settings in books:
        mark(3, "running", f"expiry {account}")
        expired += _expire(conn, account, settings)
    finish(3, f"expired={expired}")

    _backup(conn, books)


def _union_watchlist(books: list) -> list[str]:
    watchlist: list[str] = []
    for _account, settings in books:
        for symbol in settings.watchlist:
            if symbol not in watchlist:
                watchlist.append(symbol)
    return watchlist


def _live_session(conn, settings, account: str, session_ids: set[str]) -> None:
    """Sync IB and settle approved orders. Never creates a draft or an order."""
    trading_on = control_flag(settings, account, "trading", True)
    sync_on = control_flag(settings, account, "sync", True)
    noticed = run_session(
        conn,
        settings,
        account,
        sync=sync_on,
        trading=trading_on,
        also_sync=extra_sync_ids(settings, account, session_ids),
    )
    for notice in noticed:
        account_id, symbol, tactic, action, draft_id, price = notice[:6]
        shares = notice[6] if len(notice) > 6 else None
        multiplier = notice[7] if len(notice) > 7 else None
        commission = notice[8] if len(notice) > 8 else None
        commission_ccy = notice[9] if len(notice) > 9 else ""
        sec_type = notice[10] if len(notice) > 10 else ""
        log.info("fill notice symbol=%s price=%s qty=%s", symbol, price, shares)
        try:
            notify_fill(
                account_id, symbol, tactic, action, draft_id, price, shares,
                multiplier, commission, commission_ccy, sec_type,
            )
        except RuntimeError as exc:
            log.error("%s", exc)


def _shared_market(conn, watchlist: list[str], base_url: str, settings) -> None:
    """Bars and headline intake only. Both are data, not strategy emits."""
    mark(1, "running")
    written = write_watchlist_bars(conn, watchlist, base_url, itick_key(settings))
    log.info("bars=%s", written)
    finish(1, f"bars={written}")
    mark(2, "running")
    try:
        stored = ingest_news(conn, watchlist, settings)
        log.info("news=%s", stored)
        finish(2, f"news={stored}")
    except Exception as exc:
        log.error("news intake failed: %s", exc)
        finish(2, "news failed")


def _expire(conn, account: str, settings) -> int:
    """Expire stale pending drafts. The approval/order gate is unchanged."""
    ttl = settings.notify.draft_ttl_minutes
    expired = 0
    for draft_id, symbol, tactic, draft_account in expire_pending(conn, account, ttl):
        expired += 1
        log.info("draft expired id=%s symbol=%s", draft_id, symbol)
        try:
            notify_expired(draft_id, symbol, tactic, draft_account)
        except RuntimeError as exc:
            log.error("%s", exc)
    return expired


def _backup(conn, books: list) -> None:
    mark(4, "running")
    directory = Path(os.environ.get("ATHENA_LOCAL_BACKUP_DIR", "var/backups"))
    path = write_snapshot(conn, directory)
    retain = books[0][1].retain_local_days if books else 14
    removed = prune_snapshots(directory, retain)
    log.info("backup=%s pruned=%s", path.name, removed)
    finish(4, f"backup={path.name} pruned={removed}")
    try:
        key = sync_snapshot(path)
    except Exception as exc:
        log.error("s3 sync failed: %s", exc)
        return
    if key:
        log.info("s3=%s", key)
