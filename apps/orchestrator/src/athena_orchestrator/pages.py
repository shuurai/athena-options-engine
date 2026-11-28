"""Console pages that follow the design mockups. The cockpit stays in console.py."""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import os
import re
import secrets
import threading
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from html import escape
from pathlib import Path
from urllib.parse import quote

from athena_bots.public_url import control_page_url
from athena_store import news_read
from athena_exec.accounts import active_accounts, trading_mode
from athena_orchestrator.view import current_view
from athena_exec.slots import HKT
from . import runtime
from .cockpit import DASH, sleeve
from .money import CURRENCIES, cash_rows, convert, ledger, marked, report_currency, show
from .control import _amend_fields, _amend_from_form
from athena_settings import load_active
from athena_settings.model import (
    CREDENTIAL_ENV,
    CREDENTIAL_FIELD,
    MODELS,
    AccountEntry,
    AccountSwitches,
    RiskLimits,
    SettingsPayload,
    TacticFlags,
    TriggerLine,
    normalize_provider,
)
from athena_settings.repository import save_settings
from athena_settings.resolve import (
    allowlist_ids,
    bot_token,
    bot_username,
    control_flag,
    deepseek_token,
    itick_key,
    scoring_model,
)
from athena_strategy.classifiers import CLASSIFIER_BADGE, CLASSIFIER_MEANING, CLASSIFIERS, clean_classifiers
from athena_strategy.drafts import AmendError, amend_view, apply_amend, decide
from athena_strategy.tags import tag_color
from athena_strategy.news import dismiss_event, ingest_url
from athena_strategy.pool import clean_symbol
from athena_strategy.types import NEWS_TYPE_BADGE, NEWS_TYPE_MEANING

# R7 uses this for the two degrade paths (VIX card, sync worker). Kept local
# rather than imported so pages stays a leaf module.
log = logging.getLogger("athena")

PROFILE_LIMITS = (
    "max_symbol_pct_nav",
    "cash_reserve_pct",
    "daily_loss_halt_pct",
    "max_contracts_per_symbol",
    "min_rv_pctl_new_short",
    "min_dte_new",
    "max_position_per_symbol",
    "max_orders_per_day",
    "max_short_opt_margin_pct",
    "earnings_blackout_days",
)
FORM_LIMITS = (
    "max_symbol", "cash", "halt", "contracts", "min_rv", "min_dte",
    "position", "max_orders", "margin", "blackout",
)
PROFILES = {
    "defensive": (10, 40, 3, 1, 60, 30, 0, 4, 30, 10),
    "standard": (20, 30, 5, 3, 50, 30, 0, 8, 50, 7),
    "harvest": (25, 25, 5, 2, 45, 30, 0, 8, 45, 7),
    "aggressive": (35, 15, 8, 4, 30, 14, 0, 12, 60, 5),
    "paper": (25, 20, 8, 5, 40, 21, 20000, 6, 35, 7),
}
# Appetite beyond the ten limits. A grade click writes these with the tuple.
# Measurement knobs stay out, so the reading does not change with the grade.
GRADE_KNOBS = {
    "defensive": {
        "dte_min": 30, "dte_target": 45, "dte_max": 60,
        "csp_delta_lo": 0.08, "csp_delta_target": 0.16, "csp_delta_hi": 0.25,
        "cc_delta_target": 0.20, "strangle_delta_target": 0.16,
        "profit_take_pct": 40, "otm_floor_pct": 8, "otm_ceiling_pct": 0,
        "chain_band_pct": 35, "max_bucket": 20, "max_assign": 25,
        "min_cash_after": 25, "assign_delta": 0.20,
    },
    "standard": {
        "dte_min": 30, "dte_target": 35, "dte_max": 45,
        "csp_delta_lo": 0.10, "csp_delta_target": 0.25, "csp_delta_hi": 0.40,
        "cc_delta_target": 0.30, "strangle_delta_target": 0.28,
        "profit_take_pct": 50, "otm_floor_pct": 5, "otm_ceiling_pct": 40,
        "chain_band_pct": 25, "max_bucket": 35, "max_assign": 40,
        "min_cash_after": 15, "assign_delta": 0.30,
    },
    "harvest": {
        "dte_min": 30, "dte_target": 35, "dte_max": 45,
        "csp_delta_lo": 0.15, "csp_delta_target": 0.30, "csp_delta_hi": 0.40,
        "cc_delta_target": 0.35, "strangle_delta_target": 0.30,
        "profit_take_pct": 65, "otm_floor_pct": 4, "otm_ceiling_pct": 20,
        "chain_band_pct": 25, "max_bucket": 30, "max_assign": 35,
        "min_cash_after": 15, "assign_delta": 0.30,
    },
    "aggressive": {
        "dte_min": 14, "dte_target": 21, "dte_max": 35,
        "csp_delta_lo": 0.20, "csp_delta_target": 0.35, "csp_delta_hi": 0.45,
        "cc_delta_target": 0.40, "strangle_delta_target": 0.35,
        "profit_take_pct": 45, "otm_floor_pct": 3, "otm_ceiling_pct": 15,
        "chain_band_pct": 20, "max_bucket": 45, "max_assign": 50,
        "min_cash_after": 8, "assign_delta": 0.40,
    },
}
PREVIEW_FIELDS = ("rv_high_pctl", "rv_low_pctl", "rv_window", "ivr_min_samples")
PROFILE_LABELS = {"harvest": "Harvest"}
PROFILE_COPY = {
    "defensive": "Farthest strike and the most cash.",
    "standard": "The monthly book this starts with.",
    "harvest": "Closer strike, same monthly window.",
    "aggressive": "Shorter dates and more orders.",
    "paper": "Acceptance limits. Approve still applies.",
}


def shown_profile(name: str) -> str:
    """Income is the stored name of the Harvest card."""
    return "harvest" if name == "income" else name


def matched_profile(ten: tuple, posted: dict[str, str]) -> str:
    """The grade whose limits and appetite match. Anything else is custom."""
    name = next((item for item, preset in PROFILES.items() if preset == ten), None)
    if name is None:
        return "custom"
    for key, expected in GRADE_KNOBS.get(name, {}).items():
        raw = posted.get(key, "")
        if raw == "":
            return "custom"
        try:
            got = float(raw) if isinstance(expected, float) else int(float(raw))
        except ValueError:
            return "custom"
        if isinstance(expected, float):
            if abs(got - expected) > 1e-6:
                return "custom"
        elif got != expected:
            return "custom"
    return name
PHASES = (
    ("P1", "Warning", "Watchlist and IV"),
    ("P2", "Panic", "Strangle bias"),
    ("P3", "Event", "Hold"),
    ("P4", "Repair", "Close or rotate"),
    ("P5", "Euphoria", "Covered-call bias"),
)
ORDER_STATUSES = (
    ("all", "All"),
    ("working", "Working"),
    ("filled", "Filled"),
    ("cancelled", "Cancelled"),
    ("blocked", "Blocked"),
)
HISTORY_STATUSES = (
    ("all", "All"),
    ("filled", "Filled"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("blocked", "Blocked"),
)
PRIVILEGES = {
    "all_orders": "Every open, roll, and close needs Approve. This is the active privilege.",
    "opens_only": "Opens would need Approve. Rolls and closes could run after the risk checks. This choice stays off. Privilege remains all_orders.",
    "auto_within_risk": "Orders could go out when the risk checks pass. This choice stays off. Privilege remains all_orders.",
    "paper_only": "Paper already sends a real order on the paper account. This is not a separate switch. Privilege remains all_orders.",
}


def build(conn, path: str, query: dict) -> dict | None:
    account = _account()
    pages = {
        "/drafts": _drafts,
        "/news": _news,
        "/universe": _universe,
        "/history": _history,
        "/history.csv": _history_csv,
        "/positions": _positions_page,
        "/orders": _orders_page,
        "/book": _book_page,
        "/guard": _guard_page,
        "/iris": _iris_page,
        "/portfolio-analysis": _iris_page,
        "/accounts": _accounts,
        "/risk": _risk,
        "/settings": _settings,
        "/skill": _skill,
    }
    page = pages.get(path)
    if page is None:
        return None
    return page(conn, account, query)


def submit(conn, path: str, form: dict, actor: str, allowlist: set[str]) -> dict | None:
    account = _account()
    if path == "/drafts":
        return _post_draft(conn, account, form, actor, allowlist)
    if path == "/guard":
        return _post_guard(conn, account, form, actor)
    if path == "/news":
        return _post_news(conn, account, form)
    if path == "/universe":
        return _post_universe(conn, account, form, actor)
    if path == "/risk":
        return _post_risk(conn, account, form, actor)
    if path == "/settings":
        return _post_settings(conn, account, form, actor)
    if path == "/accounts":
        return _post_accounts(conn, account, form, actor)
    return None


def _drafts(conn, account: str, query: dict, note: str = "") -> dict:
    if _wants_rows(query):
        status, needle = _decision_choice(query)
        rows, more, nxt = _decision_slice(conn, account, _offset(query), status, needle)
        html = _decision_trs(rows, conn, account)
        if not html and _offset(query) == 0:
            html = '<tr><td colspan="4">No decision is stored yet.</td></tr>'
        return _fragment(html, more, nxt)
    pending = []
    recent = []
    more = False
    nxt = 0
    if account:
        pending = conn.execute(
            """
            SELECT id, symbol, tactic, phase, reason, created_at, contracts,
                   expiry, put_strike, call_strike, put_limit, call_limit, limit_price, multiplier,
                   simulated
            FROM drafts
            WHERE account_id = %s AND status = 'pending'
            ORDER BY created_at
            """,
            (account,),
        ).fetchall()
        recent, more, nxt = _decision_slice(conn, account, 0)
    cards = "".join(_draft_card(conn, account, row, index == 0) for index, row in enumerate(pending))
    if not cards:
        cards = f'<div class="card draft-empty"><div class="sim-idle">{_SIM_IDLE}<p>No draft is waiting.</p></div></div>'
    body_rows = _decision_trs(recent, conn, account) or '<tr><td colspan="4">No decision is stored yet.</td></tr>'
    note_html = f'<p class="note">{escape(note)}</p>' if note else ""
    banner = _draft_banner(conn, account)
    table = (
        '<table class="data"><thead><tr>'
        "<th>When</th><th>Draft</th><th>Action Status</th><th>By</th></tr></thead>"
        f"<tbody>{body_rows}</tbody></table>"
    )
    body = (
        f"{note_html}{banner}"
        '<div class="draft-cols">'
        f'<div class="draft-stack">{cards}</div>'
        '<div class="card fill">'
        '<h2>Recent decisions <a class="more" href="/history">full history →</a></h2>'
        f"{_decision_filters()}"
        f"{_feed('/drafts', nxt, more, table, 'decision-feed')}</div></div>"
    )
    chips = [("info", f"{len(pending)} AWAITING")]
    if account:
        chips.append(("", f"TTL {load_active(conn, account).notify.draft_ttl_minutes}M"))
    return _html(
        "Draft queue",
        "Human gate. Athena proposes; you Approve, Amend, or Reject. Same cards push to Telegram when connected.",
        body,
        chips,
    )


def _decision_choice(query: dict) -> tuple[str, str]:
    status = (query.get("status") or ["all"])[0]
    if status not in {"blocked", "approve", "reject"}:
        status = "all"
    needle = (query.get("q") or [""])[0].strip()[:80]
    return status, needle


def _decision_like(needle: str) -> str:
    cleaned = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{cleaned}%"


def _decision_filters() -> str:
    buttons = [
        ("all", "All"),
        ("blocked", "Blocked"),
        ("approve", "Approved"),
        ("reject", "Rejected"),
    ]
    marks = "".join(
        f'<button type="button" data-status="{key}"{" class=\"on\"" if key == "all" else ""}>{label}</button>'
        for key, label in buttons
    )
    return (
        '<div class="filters" id="decision-filters">'
        '<input class="input" id="decision-keyword" type="search" placeholder="Symbol or reason" '
        'autocomplete="off" spellcheck="false">'
        f"{marks}</div>"
    )


def _decision_slice(conn, account: str, offset: int, status: str = "all", needle: str = "") -> tuple[list, bool, int]:
    """Approvals and blocked drafts, newest first. One list."""
    if not account:
        return [], False, 0
    if status not in {"blocked", "approve", "reject"}:
        status = "all"
    like = _decision_like(needle)
    rows = conn.execute(
        """
        SELECT created_at, draft_id, symbol, tactic, decision, actor, contracts, phase, reason, steps
        FROM (
            SELECT a.created_at, a.draft_id, d.symbol, d.tactic, a.decision, a.actor,
                   d.contracts, COALESCE(d.phase, '') AS phase, COALESCE(a.reason, d.reason, '') AS reason,
                   NULL::jsonb AS steps
            FROM approvals a
            JOIN drafts d ON d.id = a.draft_id
            WHERE a.account_id = %s
            UNION ALL
            SELECT d.created_at, d.id, d.symbol, d.tactic, 'blocked', COALESCE(d.reason, ''),
                   d.contracts, COALESCE(d.phase, ''), COALESCE(d.reason, ''), t.steps
            FROM drafts d
            LEFT JOIN LATERAL (
                SELECT steps FROM decision_trails
                WHERE account_id = d.account_id
                  AND source = 'risk'
                  AND (steps->>'draft_id') = d.id
                ORDER BY logged_at DESC
                LIMIT 1
            ) t ON true
            WHERE d.account_id = %s AND d.status = 'blocked'
        ) events
        WHERE (%s = 'all' OR decision = %s)
          AND (
            %s = ''
            OR symbol ILIKE %s ESCAPE '\\'
            OR tactic ILIKE %s ESCAPE '\\'
            OR actor ILIKE %s ESCAPE '\\'
            OR draft_id ILIKE %s ESCAPE '\\'
            OR reason ILIKE %s ESCAPE '\\'
          )
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
        """,
        (account, account, status, status, needle, like, like, like, like, like, _PAGE + 1, offset),
    ).fetchall()
    more = len(rows) > _PAGE
    shown = rows[:_PAGE]
    return shown, more, offset + len(shown)


def _decision_trs(rows, conn=None, account: str = "") -> str:
    body = []
    for row in rows:
        created = row[0]
        draft_id = row[1]
        symbol = row[2]
        tactic = row[3]
        decision = row[4]
        actor = row[5]
        contracts = row[6] if len(row) > 6 else None
        phase = row[7] if len(row) > 7 else ""
        reason = row[8] if len(row) > 8 else (actor if decision == "blocked" else "")
        steps = row[9] if len(row) > 9 else None
        trail = steps if isinstance(steps, dict) else {}
        label = {"approve": "APPROVED", "reject": "REJECTED", "blocked": "BLOCKED"}.get(decision, str(decision).upper())
        tag = {"approve": "green", "blocked": "amber"}.get(decision, "red")
        short = tactic[5:] if str(tactic).startswith("OPEN_") else tactic
        qty = "" if contracts is None else f" · {escape(_plain_number(contracts))}"
        by = actor or ""
        cash_view = _decision_cash_view(
            conn, account, decision, reason, tactic, contracts, trail, symbol=symbol or "",
        )
        blob = escape(
            json.dumps({
                "title": f"{symbol} {tactic}",
                "draft_id": draft_id or DASH,
                "symbol": symbol or DASH,
                "tactic": tactic or DASH,
                "phase": phase or DASH,
                "qty": DASH if contracts is None else _plain_number(contracts),
                "status": label,
                "reason": reason or by or DASH,
                "by": by or DASH,
                "detail": cash_view["detail"] or reason or by or DASH,
                "cash": cash_view["cash"] or DASH,
                "excess": cash_view.get("excess") or DASH,
                "nav": cash_view["nav"] or DASH,
                "cash_pct": cash_view["cash_pct"] or DASH,
                "cash_reserve_pct": cash_view["cash_reserve_pct"] or DASH,
                "reserve_floor": cash_view["reserve_floor"] or DASH,
                "shortfall": cash_view["shortfall"] or DASH,
                "cash_need": cash_view["cash_need"] or DASH,
                "orders_today": cash_view.get("orders_today") or DASH,
                "max_orders_per_day": cash_view.get("max_orders_per_day") or DASH,
                "limit": trail.get("limit") or DASH,
            }),
            quote=True,
        )
        body.append(
            f'<tr data-cmd="decision-row" data-json="{blob}">'
            f"<td class=\"mono\">{escape(_stamp(created))}</td>"
            f"<td class=\"mono\">{escape(draft_id)} · {escape(symbol)} {escape(short)}{qty}</td>"
            f"<td><span class=\"tag {tag}\">{escape(label)}</span></td>"
            f"<td>{escape(by)}</td>"
            "</tr>"
        )
    return "".join(body)


def _decision_cash_view(
    conn, account: str, decision: str, reason: str, tactic: str, contracts, trail: dict,
    symbol: str = "",
) -> dict:
    """Risk comparison for a decision row. Live-backfills thin trails."""
    from athena_settings import load_active
    from athena_strategy.drafts import (
        _account_cash_marks,
        _orders_today,
        cash_comparison_view,
        is_cash_reserve_reason,
        is_day_orders_reason,
    )

    empty = {
        "cash": "", "excess": "", "nav": "", "cash_pct": "", "cash_reserve_pct": "",
        "reserve_floor": "", "shortfall": "", "cash_need": "",
        "orders_today": "", "max_orders_per_day": "", "detail": "",
    }
    if decision != "blocked":
        items = trail.get("items") if isinstance(trail.get("items"), list) else []
        detail = ""
        if items and isinstance(items[0], dict):
            detail = items[0].get("detail") or ""
        return {**empty, "detail": detail}

    cash = nav = reserve = excess = None
    orders_today = max_orders = None
    thin_cash = not (trail.get("cash") and trail.get("nav") and trail.get("cash_pct"))
    # Only backfill when the trail never stored the frozen pair — never overwrite it.
    thin_orders = trail.get("orders_today") is None and trail.get("max_orders_per_day") is None
    if conn and account:
        if thin_cash and is_cash_reserve_reason(reason):
            cash, nav, reserve, excess = _account_cash_marks(conn, account)
        if thin_orders and is_day_orders_reason(reason):
            try:
                max_orders = load_active(conn, account).risk.max_orders_per_day
            except Exception:
                max_orders = None
            if symbol:
                orders_today = _orders_today(conn, account, symbol)
            # Live counts that no longer explain the block must not paint 2 ≥ 8.
            if (
                orders_today is not None
                and max_orders is not None
                and int(orders_today) < int(max_orders)
            ):
                orders_today = None
                max_orders = None
    return cash_comparison_view(
        tactic=tactic or "",
        contracts=contracts,
        reason=reason or "",
        trail=trail,
        cash=cash,
        nav=nav,
        excess=excess,
        cash_reserve_pct=reserve,
        orders_today=orders_today,
        max_orders_per_day=max_orders,
    )


def _draft_card(conn, account: str, row, hot: bool) -> str:
    draft_id, symbol, tactic, phase, reason, created, contracts, expiry, put_strike, call_strike, put_limit, call_limit, limit_price, multiplier, simulated = row
    settings = load_active(conn, account)
    left = _minutes_left(created, settings.notify.draft_ttl_minutes)
    tags = _symbol_tags(conn, account, symbol)
    badges = _tactic_tag(tactic)
    if simulated:
        badges += '<span class="tag amber">SIM</span>'
    if tactic in {"ROLL", "CLOSE"}:
        badges += '<span class="tag green">MGMT</span>'
    badges += _phase_badge(phase)
    badges += "".join(_driver_tag(item) for item in tags)
    badges += _draft_moneyness_badge(conn, symbol, put_strike, call_strike)
    link = _live_link(conn, draft_id)
    link_html = f'<a class="btn primary" href="{escape(link, quote=True)}">Open control link</a>' if link else ""
    view = amend_view(conn, draft_id)
    amend = _amend_fields(view) if view else ""
    klass = "card draft-hot" if hot else "card"
    hidden = (
        f'<div class="draft-amend" hidden><form method="post" action="/drafts">{amend}'
        f'<input type="hidden" name="draft_id" value="{escape(draft_id, quote=True)}">'
        '<input type="hidden" name="decision" value="amend">'
        '<button class="btn ghost" type="submit">Save amendment</button></form></div>'
        f'<div class="draft-reject" hidden><form method="post" action="/drafts">'
        f'<input type="hidden" name="draft_id" value="{escape(draft_id, quote=True)}">'
        '<input type="hidden" name="decision" value="reject">'
        '<label>Reject reason<input name="reason" required placeholder="Why this draft stops"></label>'
        '<button class="btn danger" type="submit">Reject</button></form></div>'
    )
    return (
        f'<div class="{klass}">'
        f'<div class="badge-row" style="margin-bottom:10px">{badges}'
        f'<span class="mono draft-id">{escape(draft_id)} · expires {left}m</span></div>'
        f'<div class="draft-title">{_draft_title(symbol, tactic, put_strike, call_strike, expiry)}</div>'
        f'<div class="draft-sub">{_draft_sub(conn, symbol, contracts, expiry, put_limit, call_limit, limit_price, settings)}</div>'
        f'<div class="field"><div class="k">Reason</div>'
        f'<div class="v" style="white-space:pre-wrap">{escape(reason) or "—"}</div></div>'
        f'<div class="field"><div class="k">Risk</div><div class="v">{_draft_risk(conn, account, symbol, int(contracts), expiry, tactic, settings, multiplier or "100", put_strike, call_strike)}</div></div>'
        '<div class="row-actions" style="margin-top:14px">'
        f'<form method="post" action="/drafts" data-confirm="Approve {escape(symbol, quote=True)} {escape(tactic, quote=True)}?">'
        f'<input type="hidden" name="draft_id" value="{escape(draft_id, quote=True)}">'
        '<input type="hidden" name="decision" value="approve">'
        '<button class="btn ok" type="submit">Approve</button></form>'
        f"{link_html}"
        '<button class="btn ghost" type="button" data-cmd="draft-amend">Amend</button>'
        '<button class="btn danger" type="button" data-cmd="draft-reject">Reject</button>'
        "</div>"
        f"{hidden}</div>"
    )


def _driver_tag(name: str) -> str:
    color = tag_color(name)
    klass = f"tag {color}".strip()
    return f'<span class="{klass}">{escape(name)}</span>'


def _draft_title(symbol: str, tactic: str, put_strike, call_strike, expiry) -> str:
    parts = [escape(symbol)]
    put = _strike_text(put_strike)
    call = _strike_text(call_strike)
    if tactic == "OPEN_STRANGLE" and put and call:
        parts.append(f"sell {escape(put)}P / {escape(call)}C")
    elif tactic == "OPEN_CSP" and put:
        parts.append(f"sell {escape(put)}P")
    elif tactic == "OPEN_CC" and call:
        parts.append(f"sell {escape(call)}C")
    elif tactic == "ROLL":
        parts.append("roll")
    elif tactic == "CLOSE":
        parts.append("close")
    else:
        parts.append(escape(tactic))
    if isinstance(expiry, date):
        parts.append(escape(f"{expiry.day} {expiry.strftime('%b %Y')}"))
    return " · ".join(parts)


def _draft_sub(conn, symbol: str, contracts, expiry, put_limit, call_limit, limit_price, settings) -> str:
    parts = []
    spot, _change, _tone = _closes(conn, symbol)
    if spot != DASH:
        parts.append(f"Spot {escape(spot)}")
    rank = _rank_text(conn, symbol, settings.strategy.ivr_min_samples)
    if rank != DASH:
        parts.append(f"IVR {escape(rank)}")
    if isinstance(expiry, date):
        parts.append(f"DTE {(expiry - datetime.now(HKT).date()).days}")
    parts.append(f"qty {int(contracts)}")
    credit = _draft_limit(put_limit, call_limit, limit_price)
    if credit:
        parts.append(f'limit <b class="mono">{escape(credit)}</b>')
    return " · ".join(parts)


def _draft_limit(put_limit, call_limit, limit_price) -> str:
    if put_limit is not None and call_limit is not None:
        return f"${Decimal(put_limit) + Decimal(call_limit):.2f}"
    for value in (put_limit, call_limit, limit_price):
        if value is not None:
            return f"${Decimal(value):.2f}"
    return ""


def _draft_moneyness_badge(conn, symbol: str, put_strike, call_strike) -> str:
    from athena_strategy.draft_facts import moneyness
    from athena_strategy.drafts import last_tradeable_price

    strike = put_strike if put_strike is not None else call_strike
    right = "P" if put_strike is not None else ("C" if call_strike is not None else "")
    if strike is None or not right:
        return ""
    spot = last_tradeable_price(conn, symbol)
    label = moneyness(spot, Decimal(strike), right)
    return _moneyness_tag(label)


def _moneyness_tag(label: str | None) -> str:
    if not label:
        return ""
    color = {"ITM": "amber", "OTM": "green", "ATM": "teal"}.get(label, "")
    klass = f"tag {color}".strip()
    return f'<span class="{klass}">{escape(label)}</span>'


def _draft_assignment_risk(conn, symbol: str, expiry, put_strike, call_strike) -> str:
    from athena_strategy.draft_facts import build_fact_lines
    from athena_strategy.drafts import last_tradeable_price

    strike = put_strike if put_strike is not None else call_strike
    right = "P" if put_strike is not None else ("C" if call_strike is not None else "")
    if strike is None or not right:
        return ""
    spot = last_tradeable_price(conn, symbol)
    today = datetime.now(HKT).date()
    lines = build_fact_lines(
        symbol=symbol,
        tactic="",
        spot=spot,
        strike=Decimal(strike),
        right=right,
        expiry=expiry if isinstance(expiry, date) else None,
        today=today,
    )
    # Keep moneyness + assignment lines (skip empty ticket line).
    kept = [line for line in lines if not line.startswith("Ticket ")]
    return " ".join(kept[:3])


def _draft_risk(
    conn,
    account: str,
    symbol: str,
    contracts: int,
    expiry,
    tactic: str,
    settings,
    multiplier: str = "100",
    put_strike=None,
    call_strike=None,
) -> str:
    opening = tactic.startswith("OPEN_")
    limits = settings.risk
    badges = []
    assignment = ""
    if tactic in {"CLOSE", "ROLL"} or (opening and (put_strike is not None or call_strike is not None)):
        assignment = _draft_assignment_risk(conn, symbol, expiry, put_strike, call_strike)
    if opening:
        nav = conn.execute(
            "SELECT last_nav FROM nav_marks WHERE account_id = %s ORDER BY day DESC LIMIT 1",
            (account,),
        ).fetchone()
        mark = conn.execute(
            """
            SELECT cash, excess_liquidity
            FROM account_marks WHERE account_id = %s ORDER BY day DESC LIMIT 1
            """,
            (account,),
        ).fetchone()
        nav_value = None if nav is None or nav[0] is None else Decimal(nav[0])
        cash = None if mark is None or mark[0] is None else Decimal(mark[0])
        excess = None if mark is None or len(mark) < 2 or mark[1] is None else Decimal(mark[1])
        from athena_risk import reserve_buffer

        buffer = reserve_buffer(excess, cash)
        if nav_value and nav_value > 0 and buffer is not None and tactic in {"OPEN_CSP", "OPEN_STRANGLE", "BUY"}:
            ok = buffer / nav_value * Decimal(100) >= limits.cash_reserve_pct
            badges.append(("CASH OK" if ok else "CASH LOW", "green" if ok else "amber"))
        stored = conn.execute(
            "SELECT indicators FROM symbol_phases WHERE account_id = %s AND symbol = %s",
            (account, symbol),
        ).fetchone()
        rank = None if stored is None or not stored[0] else stored[0].get("rv_pctl")
        if rank is not None:
            ok = int(rank) >= limits.min_rv_pctl_new_short
            badges.append((f"RV ≥ {limits.min_rv_pctl_new_short}", "green" if ok else "amber"))
        if isinstance(expiry, date):
            dte = (expiry - datetime.now(HKT).date()).days
            ok = dte >= limits.min_dte_new
            badges.append(("DTE BAND" if ok else f"DTE {dte}", "green" if ok else "amber"))
        if nav_value and nav_value > 0:
            held = conn.execute(
                """
                SELECT quantity, avg_price FROM positions
                WHERE account_id = %s AND symbol = %s
                ORDER BY snapshot_at DESC, id DESC
                LIMIT 1
                """,
                (account, symbol),
            ).fetchone()
            if held is not None:
                share = abs(Decimal(held[0]) * Decimal(held[1])) / nav_value * Decimal(100)
                ok = share <= limits.max_symbol_pct_nav
                badges.append((f"NAME {share:.0f}% NAV", "green" if ok else "amber"))
    if contracts > limits.max_contracts_per_symbol:
        badges.append(("SIZE", "red"))
    elif opening and limits.max_position_per_symbol > 0:
        from athena_risk import allowed_open
        from athena_strategy.drafts import last_tradeable_price, position_in_book

        price = last_tradeable_price(conn, symbol)
        if price is not None:
            unit, existing, err = position_in_book(conn, account, symbol, price, multiplier or "100")
            if err or unit is None or existing is None:
                badges.append(("POSITION", "red"))
            else:
                allowed = allowed_open(limits, unit, Decimal(1), existing)
                if contracts > allowed:
                    badges.append(("POSITION", "red"))
    parts = []
    if badges:
        parts.append("".join(f'<span class="tag {color}">{escape(text)}</span>' for text, color in badges))
    if assignment:
        parts.append(f'<div style="white-space:pre-wrap;margin-top:6px">{escape(assignment)}</div>')
    if not parts:
        return "—"
    return "".join(parts)


def _draft_banner(conn, account: str) -> str:
    settings = load_active(conn, account) if account else None
    if settings is None:
        return ""
    parts = []
    offset = _nearest_offset(conn, list(settings.watchlist), settings)
    if offset is not None:
        parts.append(f"Nearest event T{offset:+d}")
    below = settings.news.wash_sentiment_below
    start = datetime.now(UTC) - timedelta(days=settings.news.wash_window_days)
    densest = ("", 0)
    for symbol in settings.watchlist:
        count = conn.execute(
            news_read.render("""
            SELECT count(*) FROM news_events
            WHERE symbol = %s AND sentiment < %s AND ts >= %s AND dismissed = false
            """),
            (symbol, below, start),
        ).fetchone()[0]
        if count > densest[1]:
            densest = (symbol, count)
    if densest[1]:
        parts.append(f"{densest[0]} {densest[1]} neg / {settings.news.wash_window_days}d")
    if not parts:
        return ""
    return f'<div class="banner">{escape(" · ".join(parts))}</div>'


def _strike_text(value) -> str:
    if value is None:
        return ""
    text = format(Decimal(value), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _news(conn, account: str, query: dict, note: str = "") -> dict:
    settings = load_active(conn, account) if account else None
    symbols = list(settings.watchlist) if settings else []
    below = settings.news.wash_sentiment_below if settings else -0.3
    window = settings.news.wash_window_days if settings else 3
    start = datetime.now(UTC) - timedelta(days=window)
    densest = ("", 0)
    for symbol in symbols:
        count = conn.execute(
            news_read.render("""
            SELECT count(*) FROM news_events
            WHERE symbol = %s AND sentiment < %s AND ts >= %s AND dismissed = false
            """),
            (symbol, below, start),
        ).fetchone()[0]
        if count >= densest[1]:
            densest = (symbol, count)
    average = conn.execute(
        news_read.render("SELECT avg(sentiment) FROM news_events WHERE dismissed = false")
    ).fetchone()[0]
    wash_names = 0
    if account:
        wash_names = conn.execute(
            """
            SELECT count(*) FROM symbol_phases
            WHERE account_id = %s AND tags LIKE %s
            """,
            (account, "%NEWS_WASH%"),
        ).fetchone()[0]
    weeks = _weekly_negatives(conn, below)
    sources = _source_counts(conn)
    stream, more, nxt = _news_rows(conn, _offset(query))
    if _wants_rows(query):
        return _fragment(stream, more, nxt)
    avg_class, avg_text = _sentiment_parts(average)
    name = densest[0] or "—"
    dense_color = ' style="color:var(--ath-halt)"' if densest[1] else ""
    note_html = f'<p class="note">{escape(note)}</p>' if note else ""
    body = (
        f"{note_html}"
        '<div class="grid cols-3">'
        f'<div class="card stat"><div class="label">Most negative</div><div class="value"{dense_color}>{escape(name)}</div>'
        f'<div class="meta">{densest[1]} headlines in {window} days</div></div>'
        f'<div class="card stat"><div class="label">Average sentiment</div><div class="value {avg_class}">{escape(avg_text)}</div>'
        '<div class="meta">Stored scores, false alarms excluded</div></div>'
        f'<div class="card stat"><div class="label">Names in NEWS_WASH</div><div class="value">{wash_names}</div>'
        '<div class="meta">This account</div></div></div>'
        '<div class="grid cols-2">'
        '<div class="card"><h2>Negative headlines · 12 weeks</h2>'
        f'<div class="chart-box chart-h-md"><div class="chart-plot" data-bars="{escape(json.dumps(weeks), quote=True)}"></div></div></div>'
        '<div class="card"><h2>Headlines by source</h2>'
        f'<div class="chart-box chart-h-md"><div class="chart-plot" data-bars="{escape(json.dumps([item[1] for item in sources]), quote=True)}"></div></div>'
        f'<div class="month-row">{"".join(f"<span>{escape(item[0])}</span>" for item in sources)}</div></div></div>'
        '<div class="card fill"><h2>Stream'
        '<button class="more" data-cmd="manual-ingest" type="button">manual ingest →</button></h2>'
        f"{_feed('/news', nxt, more, _news_table(stream))}</div>"
    )
    chip = ("warn", f"{name} NEWS_WASH") if densest[1] else ("", "NO WASH")
    return _html(
        "News intake",
        "Headline density. Manual ingest pulls a page and stores its headline for a watched ticker. A false alarm stays stored and drops out of the wash count.",
        body,
        [chip],
        _REFRESH,
    )


def _sort_th(label: str, key: str) -> str:
    return (
        f'<th><button class="sort" type="button" data-sort="{key}" aria-label="Sort by {escape(label, quote=True)}">'
        f"{escape(label)}"
        '<span class="sort-ico" aria-hidden="true"><svg viewBox="0 0 8 10" width="8" height="10">'
        '<path class="up" d="M4 .6 7.2 4.2H.8Z"/><path class="down" d="M.8 5.8h6.4L4 9.4Z"/>'
        "</svg></span></button></th>"
    )


def _year_band(conn, symbol: str) -> tuple[str, str, str]:
    from athena_marketdata.pricing import year_view

    return year_view(conn, symbol)


def _band_cell(band: str, high_pct: str, low_pct: str) -> str:
    if not high_pct:
        return f'<td class="mono band"><span class="px">{escape(band)}</span></td>'
    if not low_pct:
        gap = escape(high_pct)
    else:
        gap = (
            f'<span class="{_pct_tone(high_pct)}">{escape(high_pct)}</span>/'
            f'<span class="{_pct_tone(low_pct)}">{escape(low_pct)}</span>'
        )
    return (
        '<td class="mono band">'
        f'<span class="px">{escape(band)}</span> '
        f'<span class="px-chg">{gap}</span></td>'
    )


def _pct_tone(text: str) -> str:
    if text.startswith("+"):
        return "chg-up"
    if text.startswith("-"):
        return "chg-down"
    return ""


def _universe(conn, account: str, query: dict, note: str = "") -> dict:
    settings = load_active(conn, account) if account else None
    symbols = list(settings.watchlist) if settings else []
    if account and not _wants_rows(query) and (query.get("partial") or [""])[0] != "symbol":
        from athena_orchestrator.pulse import note_view, watch_symbols

        note_view(watch_symbols(conn, account), account)
    offset = _offset(query)
    page, more, nxt = _window(symbols, offset)
    if (query.get("partial") or [""])[0] == "symbol":
        wanted = (query.get("symbol") or [""])[0].strip().upper()
        if settings is None or wanted not in {item.upper() for item in symbols}:
            return _pool_patch(False, "Symbol is not in the pool.", status=404)
        return _pool_patch(True, "", html=_pool_row(conn, account, settings, wanted), count=len(symbols))
    rows = [_pool_row(conn, account, settings, symbol) for symbol in page]
    body_rows = "".join(rows)
    if not body_rows and offset == 0:
        body_rows = '<tr><td colspan="16">The watchlist is empty.</td></tr>'
    if offset == 0:
        body_rows += '<tr id="pool-empty" hidden><td colspan="16">No symbols match.</td></tr>'
    if _wants_rows(query):
        return _fragment(body_rows, more, nxt)
    classifier_options = "".join(
        f'<option value="{escape(code, quote=True)}">{escape(code)}</option>'
        for code, _badge, _meaning in CLASSIFIERS
    )
    note_html = f'<p class="note">{escape(note)}</p>' if note else ""
    profile = shown_profile(settings.risk.profile) if settings else "standard"
    tone = {
        "defensive": "tone-defensive",
        "standard": "tone-standard",
        "income": "tone-harvest",
        "harvest": "tone-harvest",
        "aggressive": "tone-aggressive",
        "test": "tone-test",
        "paper": "tone-paper",
        "custom": "tone-custom",
    }.get(profile, "")
    ivr_floor = settings.risk.min_rv_pctl_new_short if settings else 50
    pending = 0
    if account:
        pending = conn.execute(
            "SELECT count(*) FROM drafts WHERE account_id = %s AND status = 'pending'",
            (account,),
        ).fetchone()[0]
    draft_value = f'<div class="value" style="color:var(--site-primary)">{pending}</div>' if pending else f'<div class="value">{pending}</div>'
    body = (
        f"{note_html}"
        '<div class="grid cols-3">'
        '<div class="card stat"><div class="label">Screening profile</div>'
        f'<div class="value {tone}">{escape(profile)}</div>'
        f'<div class="meta">IVR≥{ivr_floor}</div></div>'
        '<div class="card stat"><div class="label">Last scan</div>'
        f'<div class="value">{DASH}</div>'
        f'<div class="meta" data-pool-count>{len(symbols)} symbols</div></div>'
        '<div class="card stat"><div class="label">Drafts from scan</div>'
        f"{draft_value}"
        '<div class="meta"><a href="/drafts" style="color:var(--site-primary)">open queue →</a></div></div>'
        "</div>"
        '<div class="card fill"><h2><span>Symbol pool</span>'
        '<span><button class="more" type="button" data-cmd="seed-defaults">seed defaults</button>'
        '<button class="more" type="button" data-cmd="add-symbol">+ add symbol</button></span></h2>'
        '<div class="filters pool-filters">'
        '<input class="input" id="pool-keyword" type="search" placeholder="Keyword" autocomplete="off" spellcheck="false">'
        f'<select class="input" id="pool-classifier"><option value="">All classifiers</option>{classifier_options}</select>'
        "</div>"
        '<div class="scroll-y" data-feed="/universe" data-offset="'
        f'{nxt}" data-more="{"1" if more else "0"}"><table class="data" id="pool-table"><thead><tr>'
        f"{_sort_th('Symbol', 'symbol')}{_sort_th('Price', 'price')}{_sort_th('1D %', 'change')}"
        f"<th>52w</th>{_sort_th('Mkt cap', 'cap')}"
        "<th>Market</th><th>Classifiers</th><th>IVR</th><th>Phase</th>"
        "<th>Intent</th><th>Long</th><th>May buy</th><th>Enabled</th><th>CSP</th><th>CC</th><th>Strangle</th><th></th></tr></thead>"
        f"<tbody>{body_rows}</tbody></table></div></div>"
    )
    return _html(
        "Universe",
        "The pool Athena screens every day for NFR tactics. Only enabled symbols generate drafts. Toggles apply immediately (audited).",
        body,
        [("ok", f"{len(symbols)} IN POOL")],
        _REFRESH,
    )


def _history(conn, account: str, query: dict) -> dict:
    status, needle = _history_choice(query)
    everything = _history_rows(conn, account)
    rows = [item for item in everything if _history_visible(item, status, needle)]
    offset = _offset(query)
    page, more, nxt = _window(rows, offset)
    facts = sleeve(conn, account) if account else None
    premium_class, premium_text, premium_meta = _premium_stat(facts)
    best, worst = _month_stats(facts)
    currency = (facts or {}).get("currency") or "HKD"
    badge = f' <span class="tag">{escape(currency)}</span>'
    table_rows = [_history_tr(item) for item in page]
    body_rows = "".join(table_rows)
    if not body_rows and offset == 0:
        body_rows = _history_empty(everything, status, needle)
    if _wants_rows(query):
        return _fragment(body_rows, more, nxt)
    export = "/history.csv"
    query_text = _history_query(status, needle)
    if query_text:
        export = f"{export}?{query_text}"
    body = (
        '<div class="grid cols-3">'
        f'<div class="card stat"><div class="label">Total premium{badge}</div>'
        f'<div class="value {premium_class}">{escape(premium_text)}</div>'
        f'<div class="meta">{escape(premium_meta)}</div></div>'
        f'<div class="card stat"><div class="label">Best month{badge}</div>'
        f'<div class="value">{escape(best[0])}</div><div class="meta">{escape(best[1])}</div></div>'
        f'<div class="card stat"><div class="label">Worst month{badge}</div>'
        f'<div class="value {worst[2]}">{escape(worst[0])}</div><div class="meta">{escape(worst[1])}</div></div>'
        "</div>"
        '<div class="card fill"><h2>Fills, approvals, and blocks '
        f'<a class="more" id="history-export" data-base="/history.csv" href="{escape(export, quote=True)}">export csv →</a></h2>'
        f"{_history_filters(status, needle)}"
        f'{_feed("/history", nxt, more, _history_table(body_rows), "history-feed")}</div></div>'
    )
    return _html(
        "Trade History",
        "Fills, approvals, and blocked drafts for this account. Open a row for size, cash, fees, and the trail.",
        body,
        _history_chips(everything),
        _REFRESH,
    )


def _history_table(rows: str) -> str:
    return (
        '<table class="data"><thead><tr>'
        "<th>Date</th><th>Symbol</th><th>Tactic</th><th>Phase</th>"
        "<th>P&amp;L</th><th>Detail</th><th>Status</th>"
        f"</tr></thead><tbody>{rows}</tbody></table>"
    )


def _kept_int(form: dict, key: str, default: int) -> int:
    raw = form.get(key)
    if not raw or str(raw[0]).strip() == "":
        return default
    return int(raw[0])


def _kept_float(form: dict, key: str, default: float) -> float:
    raw = form.get(key)
    if not raw or str(raw[0]).strip() == "":
        return float(default)
    return float(raw[0])


def _book_page(conn, account: str, query: dict) -> dict:
    """Read-only concentration. S0c: the position heatmap is data-only."""
    del query
    from athena_risk import panel_enabled

    if not account:
        return _html("Heatmap", "No account is configured.", '<div class="card"><p>No account is configured.</p></div>', [])
    settings = load_active(conn, account)
    from athena_orchestrator.pulse import note_view, watch_symbols

    note_view(watch_symbols(conn, account), account)
    if not panel_enabled():
        return _html("Heatmap", "Charts are off.", '<div class="card"><p>Charts are off.</p></div>', [("info", "panel off")])
    intents = {symbol.upper(): flags.intent for symbol, flags in settings.tactic_flags.items()}
    position_rows = _position_rows(conn, account)
    heatmap = _position_heatmap(position_rows, intents)
    currency = report_currency(conn, account)
    base, _balances, rates = ledger(conn, account)
    live = live_book_script(position_rows, currency, base, rates)
    body = (
        '<div class="book-stack">'
        '<div class="card"><h2>Positions</h2>'
        '<p class="card-lead">Concentration charts retired with the wheel engine (S0c).</p>'
        f"{heatmap}</div>"
        f"{live}"
        "</div>"
    )
    return _html(
        "Heatmap",
        "Read-only book concentration.",
        body,
        [("info", "read only")],
    )


# --- Guardian (booklet 14, R2) -------------------------------------------
# The grading core and the alert store live in guardian_view.py. This page only
# passes in the caller-owned rows/drafts/settings and renders. It never touches
# Engine A, the wheel, or the advisor: guardian tells, the wheel does.


def _guard_inputs(conn, account: str):
    settings = load_active(conn, account) if account else None
    rows = _position_rows(conn, account)
    drafts = _pending_drafts(conn, account)
    return settings, rows, drafts


def _guard_page(conn, account: str, query: dict, note: str = "", status: int = 200) -> dict:
    del query
    from . import guardian_view as gv

    if not account:
        return _html(
            "Guardian",
            "Conformance and escalation.",
            '<div class="card"><p>No account is configured.</p></div>',
            [],
        ) | {"status": 400}
    settings, rows, drafts = _guard_inputs(conn, account)
    store_error = ""
    try:
        snapshot, alerts = gv.sync(conn, account, rows, drafts, settings)
    except Exception as exc:  # migration not applied: still show the live tiers
        store_error = str(exc)
        try:
            snapshot = gv.build_snapshot(conn, account, rows, drafts, settings)
        except Exception:
            return _html(
                "Guardian", "Conformance and escalation.",
                f'<div class="card guard-error"><p>{escape(str(exc))}</p></div>', [],
            ) | {"status": 400}
        alerts = []
    # R3: read-only Scheduled runs card. Degrade to no card when 054 is not
    # applied yet, so a migration gap never breaks the whole page.
    runs_html = ""
    try:
        from . import guardian_runner as gr
        runs_html = gr.render_run_history(gr.load_runs(conn, account))
    except Exception:
        runs_html = ""
    body = gv.render_board(
        snapshot.report, alerts, drafts,
        note=note, store_error=store_error, base_currency=snapshot.base_currency,
        extra_cards=runs_html,
    )
    live = sum(1 for a in alerts if a.state in ("open", "skipped"))
    chips = [("info", "live grading"), ("warn" if live else "ok", f"{live} open alerts")]
    return _html("Guardian", "Positions vs rules, and the one thing to do.", body, chips) | {"status": status}


def _post_guard(conn, account: str, form: dict, actor: str) -> dict:
    from . import guardian_view as gv

    decision = (form.get("decision") or [""])[0]
    raw_id = (form.get("alert_id") or [""])[0]
    try:
        alert_id = int(raw_id)
    except (TypeError, ValueError):
        return _guard_page(conn, account, {}, note="Unknown alert.", status=400)
    moment = datetime.now(UTC)
    if decision == "resolve":
        note_text = (form.get("note") or [""])[0]
        try:
            gv.resolve(conn, account, alert_id, actor, note_text, moment)
            conn.commit()
        except ValueError as exc:
            return _guard_page(conn, account, {}, note=str(exc), status=400)
        return _guard_page(conn, account, {}, note=f"Resolved alert {alert_id}.")
    if decision == "skip":
        reason = (form.get("reason") or [""])[0]
        try:
            gv.skip(conn, account, alert_id, actor, reason, moment)
            conn.commit()
        except ValueError as exc:
            return _guard_page(conn, account, {}, note=str(exc), status=400)
        return _guard_page(conn, account, {}, note=f"Skipped alert {alert_id} for 24h.")
    return _guard_page(conn, account, {}, note="Unknown action.", status=400)


def _symbol_classifiers(conn, account: str, symbol: str) -> list[str]:
    del account
    row = conn.execute(
        "SELECT classifiers FROM symbol_facts WHERE symbol = %s",
        (symbol.upper(),),
    ).fetchone()
    if row is None or not row[0]:
        return []
    return [part.strip() for part in str(row[0]).split(",") if part.strip()]


def _worst_ratio(row: list[float], side: float) -> float:
    if not row or side <= 0:
        return math.inf
    total = sum(row)
    if total <= 0:
        return math.inf
    high = max(row)
    low = min(row)
    side2 = side * side
    return max((side2 * high) / (total * total), (total * total) / (side2 * low))


def _squarify(
    items: list[tuple[float, object]], x: float, y: float, w: float, h: float
) -> list[tuple[float, float, float, float, object]]:
    """Squarified treemap. Larger values are placed first. Rects do not overlap."""
    if w <= 0 or h <= 0 or not items:
        return []
    ranked = sorted(items, key=lambda item: item[0], reverse=True)
    total = sum(value for value, _ref in ranked) or 1.0
    areas = [(value / total) * (w * h) for value, _ref in ranked]
    refs = [ref for _value, ref in ranked]
    out: list[tuple[float, float, float, float, object]] = []
    left, top, width, height = x, y, w, h
    while areas:
        row_areas: list[float] = []
        row_refs: list[object] = []
        index = 0
        while index < len(areas):
            candidate = row_areas + [areas[index]]
            side = min(width, height)
            current = _worst_ratio(row_areas, side) if row_areas else math.inf
            if not row_areas or _worst_ratio(candidate, side) <= current:
                row_areas.append(areas[index])
                row_refs.append(refs[index])
                index += 1
            else:
                break
        row_sum = sum(row_areas) or 1.0
        if width >= height:
            column = row_sum / height if height else 0.0
            cursor = top
            for area, ref in zip(row_areas, row_refs):
                tile_h = (area / row_sum) * height
                out.append((left, cursor, column, tile_h, ref))
                cursor += tile_h
            left += column
            width -= column
        else:
            row_h = row_sum / width if width else 0.0
            cursor = left
            for area, ref in zip(row_areas, row_refs):
                tile_w = (area / row_sum) * width
                out.append((cursor, top, tile_w, row_h, ref))
                cursor += tile_w
            top += row_h
            height -= row_h
        del areas[: len(row_areas)]
        del refs[: len(row_areas)]
    return out


def _lerp_hex(start: str, end: str, amount: float) -> str:
    def channels(color: str) -> list[int]:
        raw = color.lstrip("#")
        return [int(raw[index:index + 2], 16) for index in (0, 2, 4)]

    left, right = channels(start), channels(end)
    mixed = [round(left[index] + (right[index] - left[index]) * amount) for index in range(3)]
    return "#" + "".join(f"{part:02x}" for part in mixed)


def _heat_color(pnl: float | None) -> tuple[str, str]:
    """Grey at no change. Green deepens with profit, red with loss, capped at ±25%."""
    if pnl is None or abs(pnl) < 0.05:
        return _HEAT_GREY, "#c5ced9"
    amount = max(-1.0, min(1.0, pnl / _HEAT_CAP))
    if amount > 0:
        return _lerp_hex("#1e3a2a", "#16c784", amount), "#e7ecf3"
    return _lerp_hex("#3a1c1c", "#f87171", -amount), "#e7ecf3"


def _heat_tile(row: dict) -> dict:
    qty = abs(Decimal(row["qty"]))
    average = Decimal(row["avg"])
    raw_mult = str(row.get("multiplier") or "").strip()
    multiplier = Decimal(raw_mult) if raw_mult else Decimal(1)
    cost = qty * average * multiplier
    market = row.get("market")
    area = abs(Decimal(market)) if market not in (None, 0, Decimal(0)) else cost
    if area <= 0:
        area = Decimal(1)
    pnl = row.get("pnl")
    pct = None
    if pnl is not None and cost > 0:
        pct = float(Decimal(pnl) / cost * Decimal(100))
    name = str(row["symbol"])
    kind = _position_kind(row)
    if row.get("sec_type") == "OPT":
        bits = [name, str(row.get("right") or ""), str(row.get("strike") or "")]
        name = " ".join(bit for bit in bits if bit)
    return {
        "name": name,
        "symbol": str(row["symbol"]),
        "kind": kind,
        "mark": str(row.get("mark") or ""),
        "area": float(area),
        "cost": float(cost),
        "pnl": None if pnl is None else float(pnl),
        "pct": pct,
    }


# S0c: kept with the data-only position heatmap. The bucket labels are pure
# presentation data, not strategy logic.
_INTENT_LABELS = (("income", "Income"), ("both", "Both"), ("accumulate", "Accumulate"))


def _heat_groups(rows: list[dict], intents: dict[str, str]) -> list[dict]:
    buckets: dict[str, list[dict]] = {key: [] for key, _label in _INTENT_LABELS}
    for row in rows:
        tile = _heat_tile(row)
        intent = intents.get(str(row["symbol"]).upper(), "income")
        if intent not in buckets:
            intent = "income"
        buckets[intent].append(tile)
    groups = []
    for key, label in _INTENT_LABELS:
        tiles = buckets[key]
        if not tiles:
            continue
        cost = sum(tile["cost"] for tile in tiles)
        pnl = sum(tile["pnl"] or 0 for tile in tiles)
        groups.append({
            "label": label,
            "tiles": tiles,
            "area": sum(tile["area"] for tile in tiles) or 1.0,
            "pct": (pnl / cost * 100) if cost else 0.0,
        })
    groups.sort(key=lambda group: group["area"], reverse=True)
    return groups


def _fit_label(text: str, width: float, size: int) -> str:
    room = max(1, int(width / (size * 0.62)))
    if len(text) <= room:
        return text
    return text[: max(1, room - 1)] + "…"


def _heat_tip(tile: dict) -> str:
    lines = [tile["name"]]
    if tile["mark"]:
        lines.append(f"Mark {tile['mark']}")
    if tile["pct"] is None:
        lines.append("P&L —")
    else:
        sign = "+" if tile["pct"] > 0 else ""
        lines.append(f"P&L {sign}{tile['pct']:.1f}%")
    return "\n".join(lines)


def _heat_pack(groups: list[dict]) -> str:
    """Tile facts for the browser. It lays these out in the card's real pixel box."""
    packed = []
    for group in groups:
        tiles = []
        for tile in group["tiles"]:
            fill, ink = _heat_color(tile["pct"])
            tiles.append({
                "name": tile["name"],
                "symbol": tile.get("symbol") or "",
                "kind": tile.get("kind") or "",
                "mark": tile["mark"],
                "area": tile["area"],
                "pct": tile["pct"],
                "fill": fill,
                "ink": ink,
            })
        ink = "#8b97a8"
        if group["pct"] > 0.05:
            ink = "#16c784"
        elif group["pct"] < -0.05:
            ink = "#f87171"
        packed.append({
            "label": group["label"],
            "area": group["area"],
            "pct": group["pct"],
            "ink": ink,
            "tiles": tiles,
        })
    return json.dumps(packed, separators=(",", ":")).replace("<", "\\u003c")


def _position_heatmap(rows: list[dict], intents: dict[str, str]) -> str:
    """Nested treemap. Outer blocks are intent. Inner tiles are open positions."""
    groups = _heat_groups(rows, intents)
    if not groups:
        return '<p class="note">No open position.</p>'
    width, height = 960, 420
    parts: list[str] = []
    font = "ui-monospace, monospace"
    for left, top, block_w, block_h, group in _squarify(
        [(group["area"], group) for group in groups], 0, 0, width, height
    ):
        parts.append(
            f'<rect x="{left:.1f}" y="{top:.1f}" width="{block_w:.1f}" height="{block_h:.1f}" '
            f'fill="#10141a" stroke="#3a4350"/>'
        )
        header = 22 if block_h > 70 and block_w > 90 else 0
        if header:
            ink = "#8b97a8"
            if group["pct"] > 0.05:
                ink = "#16c784"
            elif group["pct"] < -0.05:
                ink = "#f87171"
            sign = "+" if group["pct"] > 0 else ""
            parts.append(
                f'<text x="{left + 8:.1f}" y="{top + 15:.1f}" fill="#e7ecf3" font-size="11" '
                f'font-family="{font}">{escape(group["label"])}</text>'
            )
            parts.append(
                f'<text x="{left + block_w - 8:.1f}" y="{top + 15:.1f}" fill="{ink}" font-size="11" '
                f'text-anchor="end" font-family="{font}">{sign}{group["pct"]:.1f}%</text>'
            )
        inner_w = block_w
        inner_h = block_h - header
        if inner_w <= 6 or inner_h <= 6:
            continue
        for tile_x, tile_y, tile_w, tile_h, tile in _squarify(
            [(item["area"], item) for item in group["tiles"]], left, top + header, inner_w, inner_h
        ):
            bg, fg = _heat_color(tile["pct"])
            gap_x, gap_y = tile_x + 2, tile_y + 2
            gap_w, gap_h = max(0.0, tile_w - 4), max(0.0, tile_h - 4)
            stock_attrs = ""
            if tile.get("kind") == "stock" and tile.get("symbol"):
                stock_attrs = f' data-symbol="{escape(tile["symbol"], quote=True)}"'
            parts.append(
                f'<rect x="{gap_x:.1f}" y="{gap_y:.1f}" width="{gap_w:.1f}" height="{gap_h:.1f}" fill="{bg}" '
                f'data-name="{escape(tile["name"], quote=True)}"{stock_attrs}>'
                f'<title>{escape(_heat_tip(tile))}</title></rect>'
            )
            if gap_w <= 32 or gap_h <= 22:
                continue
            size = min(13, max(9, int(gap_w / 7)))
            parts.append(
                f'<text x="{gap_x + 6:.1f}" y="{gap_y + size + 4:.1f}" fill="{fg}" font-size="{size}" '
                f'font-family="{font}">{escape(_fit_label(tile["name"], gap_w - 8, size))}</text>'
            )
            if gap_w <= 60 or gap_h <= 44:
                continue
            cursor = gap_y + size + 4 + size + 2
            if tile["mark"]:
                mark_attrs = ""
                if tile.get("kind") == "stock" and tile.get("symbol"):
                    mark_attrs = f' data-heat-mark="{escape(tile["symbol"], quote=True)}"'
                parts.append(
                    f'<text x="{gap_x + 6:.1f}" y="{cursor:.1f}" fill="{fg}" font-size="{size}" '
                    f'font-family="{font}"{mark_attrs}>{escape(tile["mark"])}</text>'
                )
                cursor += size + 2
            if tile["pct"] is not None:
                sign = "+" if tile["pct"] > 0 else ""
                pct_attrs = ""
                if tile.get("kind") == "stock" and tile.get("symbol"):
                    pct_attrs = f' data-heat-pct="{escape(tile["symbol"], quote=True)}"'
                parts.append(
                    f'<text x="{gap_x + 6:.1f}" y="{cursor:.1f}" fill="{fg}" font-size="{size}" '
                    f'font-family="{font}"{pct_attrs}>Δ {sign}{tile["pct"]:.1f}%</text>'
                )
    return (
        f'<script type="application/json" id="book-heat-data">{_heat_pack(groups)}</script>'
        f'<svg class="book-heat" viewBox="0 0 {width} {height}" role="img">'
        + "".join(parts)
        + "</svg>"
    )


def _iris_page(conn, account: str, query: dict) -> dict:
    if not account:
        return _html("Iris", "No account is configured.", '<div class="card"><p>No account is configured.</p></div>', [])
    settings = load_active(conn, account)
    rows = _position_rows(conn, account)
    # S0c: advisor.today_signals retired; the report renders with no signals.
    day = datetime.now(HKT).date()
    signals: dict = {}
    report = _advisor_report(conn, account, settings, rows, signals, day)
    # R7 (D69): a sibling card, never a third column. Read-only observation.
    from athena_orchestrator.guardian_regime import render_card as _regime_card
    from athena_orchestrator import iris_view

    regime = _regime_card(conn, account)
    snap = iris_view.snapshot(conn, account, settings)
    header = iris_view.render_header(snap)
    graph = iris_view.render_graph(snap)
    guardian = iris_view.render_guardian_band(snap)
    rail = iris_view.render_draft_rail(_pending_drafts(conn, account))
    body = (
        '<div class="iris-page">'
        f"{header}"
        '<div class="iris-grid">'
        '<div class="iris-main">'
        f"{graph}"
        '<div class="iris-evidence"><h2>Strategy 2 evidence</h2>'
        f'<p class="slot-note">Advisor signals and positions are shown as evidence only; actions stay in the single draft rail.</p>'
        f"{report}</div>"
        f"{guardian}"
        f"{regime}"
        "</div>"
        f"{rail}"
        "</div>"
        "</div>"
    )
    enabled = settings.advisor.enabled
    chips = [
        ("info", "EVENTS P2"),
        ("", "ADVISORY" if enabled else "ADVISOR OFF"),
    ]
    return _html(
        "Iris",
        "Athena's eyes. Follow inputs through factors and strategy boundaries into the one existing draft queue. Connectors move only on real run events.",
        body,
        chips,
    )


def _advisor_report(conn, account, settings, rows, signals, day) -> str:
    adv = settings.advisor
    if not adv.enabled:
        return (
            '<div class="card fill"><h2>Advisor report</h2><div class="scroll-y">'
            "<p>Advisor is off. Turn it on in Settings → Advisor.</p>"
            "</div></div>"
        )
    acts = [s for s in signals.values() if s.get("action") in {"take_profit", "trim", "close"}]
    high = max((float(s.get("confidence") or 0.0) for s in acts), default=0.0)
    tone = "red" if high >= adv.close_conf_threshold else ("amber" if high >= adv.trim_conf_threshold else "green")
    label = "RISK OFF" if tone == "red" else ("CAUTION" if tone == "amber" else "RISK ON")
    themes: dict[str, dict] = {}
    semi = {"NVDA", "AVGO", "MRVL", "MU", "TSM", "AMD", "SOXX", "QQQ"}
    for row in rows:
        symbol = row["symbol"]
        signal = signals.get(symbol) or {}
        theme = "Semiconductor/AI" if symbol in semi else "Other"
        entry = themes.setdefault(theme, {"symbols": 0, "actions": 0, "max_conf": 0.0})
        entry["symbols"] += 1
        if signal.get("action") in {"take_profit", "trim", "close"}:
            entry["actions"] += 1
        entry["max_conf"] = max(entry["max_conf"], float(signal.get("confidence") or 0.0))
    theme_rows = []
    for theme, entry in themes.items():
        theme_tone = "red" if entry["max_conf"] >= adv.close_conf_threshold else ("amber" if entry["max_conf"] >= adv.trim_conf_threshold else "green")
        theme_rows.append(
            f'<tr><td>{escape(theme)}</td><td class="mono">{entry["symbols"]}</td>'
            f'<td class="mono">{entry["actions"]}</td>'
            f'<td><span class="tag {theme_tone}">{entry["max_conf"]:.2f}</span></td></tr>'
        )
    theme_html = "".join(theme_rows) or '<tr><td colspan="4">No positions.</td></tr>'
    return (
        '<div class="card fill"><h2>Advisor report</h2><div class="scroll-y">'
        f'<p><span class="tag {tone}">{escape(label)}</span> '
        f'<span class="mono">max conf {high:.2f}</span></p>'
        f'<p>Guidance: {escape(", ".join(adv.guidance_symbols) or "none configured")}</p>'
        f'<table class="data"><thead><tr><th>Theme</th><th>Positions</th><th>Actions</th><th>Max conf</th></tr></thead><tbody>{theme_html}</tbody></table>'
        "</div></div>"
    )


def _pending_drafts(conn, account: str) -> list[dict]:
    found = conn.execute(
        """
        SELECT id, symbol, tactic, reason
        FROM drafts
        WHERE account_id = %s AND status = 'pending'
        ORDER BY created_at DESC
        """,
        (account,),
    ).fetchall()
    return [
        {"id": row[0], "symbol": row[1], "tactic": row[2], "reason": row[3] or ""}
        for row in found
    ]


def _draft_links(drafts: list[dict]) -> str:
    if not drafts:
        return ""
    return " ".join(
        f'<a href="/drafts">{escape(item["id"])}</a>'
        for item in drafts
    )
def _positions_page(conn, account: str, query: dict) -> dict:
    kind = (query.get("kind") or ["all"])[0]
    if kind not in {"all", "stock", "option"}:
        kind = "all"
    rows = _position_rows(conn, account)
    if account and not _wants_rows(query):
        from athena_orchestrator.pulse import note_view, watch_symbols

        note_view(watch_symbols(conn, account), account)
    visible = [row for row in rows if _position_visible(row, kind)]
    offset = _offset(query)
    page, more, nxt = _window(visible, offset)
    filters = "".join(
        f'<a class="{"on" if key == kind else ""}" href="/positions?kind={key}">{label}</a>'
        for key, label in (("all", "All"), ("stock", "Stock"), ("option", "Option"))
    )
    body_rows = "".join(_position_tr(row) for row in page)
    if not body_rows and offset == 0:
        body_rows = '<tr><td colspan="10">No open position.</td></tr>'
    if _wants_rows(query):
        return _fragment(body_rows, more, nxt)
    synced = _position_clock(rows)
    currency = report_currency(conn, account) if account else "HKD"
    base, _balances, rates = ledger(conn, account) if account else ("", {}, {})
    body = (
        '<div class="grid cols-5">'
        f"{_position_nlv_stat(rows, currency, base, rates)}"
        f"{_position_stat('Open', str(len(rows)), 'on this account')}"
        f"{_position_stat('Stock', str(sum(1 for row in rows if row['sec_type'] == 'STK')), 'shares')}"
        f"{_position_stat('Option', str(sum(1 for row in rows if row['sec_type'] == 'OPT')), 'contracts')}"
        f"{_position_pnl_stat(rows, currency, base, rates)}"
        "</div>"
        f"{live_book_script(rows, currency, base, rates)}"
        '<div class="card fill"><h2>Open positions '
        '<button class="more" data-cmd="sync-positions" type="button">Sync from IB</button></h2>'
        f'<div class="filters">{filters}</div>'
        f'{_feed(f"/positions?kind={quote(kind)}", nxt, more, _positions_table(body_rows))}</div></div>'
    )
    chips = [("info", f"{len(rows)} open" if rows else "flat")]
    if synced:
        chips.append(("", f"synced {synced}"))
    return _html(
        "Positions",
        "The latest IBKR book for this account. A stock and an option each get their own row. A flat contract is left off.",
        body,
        chips,
        _REFRESH,
    )


def _positions_table(rows: str) -> str:
    return (
        '<table class="data"><thead><tr>'
        "<th>Symbol</th><th>Type</th><th>Side</th><th>Qty</th><th>Avg</th><th>Mark</th>"
        "<th>Value</th><th>Open P&amp;L</th><th>Expiry</th><th>Strike</th>"
        f"</tr></thead><tbody>{rows}</tbody></table>"
    )


def _position_rows(conn, account: str) -> list[dict]:
    if not account:
        return []
    found = conn.execute(
        """
        SELECT DISTINCT ON (symbol, sec_type, expiry, contract_right, strike)
               symbol, quantity, avg_price, sec_type, expiry, contract_right, strike,
               market_price, currency, multiplier, market_value, unrealized_pnl,
               realized_pnl, snapshot_at, simulated
        FROM positions
        WHERE account_id = %s AND (simulated = false OR %s)
        ORDER BY symbol, sec_type, expiry, contract_right, strike, snapshot_at DESC, id DESC
        """,
        (account, _replaying(conn, account)),
    ).fetchall()
    today = datetime.now(HKT).date()
    from athena_orchestrator.pulse import ib_move
    from athena_strategy.drafts import last_tradeable_price

    closes: dict[str, Decimal | None] = {}
    moves: dict[str, tuple[str, str, str]] = {}
    rows = []
    for symbol, quantity, avg_price, sec_type, expiry, right, strike, mark, currency, multiplier, value, unrealized, realized, snapshot_at, simulated in found:
        qty = Decimal(quantity)
        if qty == 0:
            continue
        mult = Decimal(multiplier or 1)
        sec = sec_type or "STK"
        price = None if mark is None else Decimal(mark)
        stored_close = False
        day_change, day_tone = DASH, ""
        if sec == "STK":
            if symbol not in moves:
                moves[symbol] = ib_move(conn, symbol)
            px_text, day_change, day_tone = moves[symbol]
            if px_text and px_text != DASH:
                try:
                    price = Decimal(px_text.replace(",", ""))
                    stored_close = False
                except (InvalidOperation, ValueError):
                    pass
            elif price is None:
                if symbol not in closes:
                    closes[symbol] = last_tradeable_price(conn, symbol)
                stored = closes[symbol]
                if stored is not None and stored > 0:
                    price = stored
                    stored_close = True
        average = Decimal(avg_price)
        market_value = None if value is None else Decimal(value)
        if sec == "STK" and price is not None:
            market_value = qty * price * mult
        elif market_value is None and price is not None:
            market_value = qty * price * mult
        pnl = None if unrealized is None else Decimal(unrealized)
        if sec == "STK" and price is not None:
            pnl = (price - average) * qty * mult
        elif pnl is None and price is not None:
            pnl = (price - average) * qty * mult
        dte = "" if expiry is None else str((expiry - today).days)
        money = ""
        if sec == "OPT" and strike is not None and right:
            from athena_strategy.draft_facts import moneyness as moneyness_of

            if symbol not in closes:
                closes[symbol] = last_tradeable_price(conn, symbol)
            money = moneyness_of(closes[symbol], Decimal(strike), right) or ""
        rows.append({
            "symbol": symbol,
            "qty": qty,
            "avg": average,
            "sec_type": sec,
            "right": right or "",
            "expiry": "" if expiry is None else expiry.isoformat(),
            "dte": dte,
            "strike": "" if strike is None else _plain_number(strike),
            "moneyness": money,
            "mark": "" if price is None else f"{price:,.2f}",
            "day_change": day_change,
            "day_tone": day_tone,
            "stored_close": stored_close,
            "market": market_value,
            "value": "" if market_value is None else f"{market_value:,.2f}",
            "pnl": pnl,
            "currency": currency or "",
            "mult": _plain_number(mult),
            "multiplier": "" if sec != "OPT" else _plain_number(mult),
            "realized": "" if realized is None else f"{Decimal(realized):,.2f}",
            "synced": "" if snapshot_at is None else snapshot_at.astimezone(HKT).strftime("%Y-%m-%d %H:%M"),
            "simulated": bool(simulated),
        })
    rows.sort(key=lambda row: (row["symbol"], 0 if row["sec_type"] == "STK" else 1, row["expiry"], row["strike"]))
    return rows


def _position_visible(row: dict, kind: str) -> bool:
    if kind == "stock":
        return row["sec_type"] == "STK"
    if kind == "option":
        return row["sec_type"] == "OPT"
    return True


def _position_stat(label: str, value: str, meta: str) -> str:
    return (
        f'<div class="card stat"><div class="label">{label}</div>'
        f'<div class="value">{escape(value)}</div><div class="meta">{escape(meta)}</div></div>'
    )


def _position_nlv_stat(rows: list[dict], currency: str = "USD", base: str = "", rates: dict | None = None) -> str:
    known = [row for row in rows if row["market"] is not None]
    if not rows:
        return _position_stat("NLV", DASH, "flat")
    if not known:
        return _position_stat("NLV", DASH, "no mark yet")
    total, failed = _sum_in(known, "market", currency, base, rates)
    missing = len(rows) - len(known)
    gap = "" if missing == 0 else f" · {missing} unmarked"
    if failed:
        return _position_stat("NLV", DASH, f"no {currency} rate{gap}")
    return (
        '<div class="card stat"><div class="label">NLV</div>'
        f'<div class="value" data-live="nlv">{escape(marked(total, currency))}</div>'
        f'<div class="meta" data-live="nlv-meta">{escape(currency + gap)}</div></div>'
    )


def _position_pnl_stat(rows: list[dict], currency: str = "USD", base: str = "", rates: dict | None = None) -> str:
    known = [row for row in rows if row["pnl"] is not None]
    if not known:
        return _position_stat("Open P&L", DASH, "no mark yet")
    total, failed = _sum_in(known, "pnl", currency, base, rates)
    if failed:
        return _position_stat("Open P&L", DASH, f"no {currency} rate")
    tone = "up" if total > 0 else "down" if total < 0 else ""
    return (
        '<div class="card stat"><div class="label">Open P&amp;L</div>'
        f'<div class="value {tone}" data-live="pnl">{escape(_signed(total))}</div>'
        f'<div class="meta {tone}" data-live="pnl-meta">{escape(currency)}</div></div>'
    )


def _position_live_pack(
    rows: list[dict],
    currency: str,
    base: str,
    rates: dict | None,
    sleeve_nav: float | None = None,
) -> dict:
    """Full open book for browser-side NLV / Open P&L / sleeve ticks."""
    legs = []
    for row in rows:
        mark = None
        raw_mark = str(row.get("mark") or "").replace(",", "").strip()
        if raw_mark and raw_mark != DASH:
            try:
                mark = float(Decimal(raw_mark))
            except (InvalidOperation, ValueError):
                mark = None
        value = None if row.get("market") is None else float(Decimal(row["market"]))
        pnl = None if row.get("pnl") is None else float(Decimal(row["pnl"]))
        legs.append({
            "symbol": row["symbol"],
            "kind": _position_kind(row),
            "qty": float(Decimal(row["qty"])),
            "avg": float(Decimal(row["avg"])),
            "mult": float(Decimal(str(row.get("mult") or "1"))),
            "ccy": (row.get("currency") or "USD").strip() or "USD",
            "mark": mark,
            "value": value,
            "pnl": pnl,
        })
    table = {
        str(code): float(Decimal(rate))
        for code, rate in (rates or {}).items()
    }
    return {
        "currency": currency,
        "base": base or currency,
        "rates": table,
        "sleeve_nav": sleeve_nav,
        "legs": legs,
    }


def live_book_script(
    rows: list[dict],
    currency: str,
    base: str,
    rates: dict | None,
    sleeve_nav: float | None = None,
) -> str:
    """Hidden JSON the console uses to recompute totals on each pulse tick."""
    payload = _position_live_pack(rows, currency, base, rates, sleeve_nav=sleeve_nav)
    text = json.dumps(payload, separators=(",", ":")).replace("<", "\\u003c")
    return f'<script type="application/json" id="live-book">{text}</script>'



def _sum_in(rows: list[dict], field: str, currency: str, base: str, rates: dict | None) -> tuple[Decimal, bool]:
    total = Decimal(0)
    failed = False
    table = rates or {}
    book = base or currency
    for row in rows:
        amount = row.get(field)
        if amount is None:
            continue
        moved = convert(Decimal(amount), row.get("currency") or "USD", currency, book, table)
        if moved is None:
            failed = True
            continue
        total += moved
    return total, failed


def _position_clock(rows: list[dict]) -> str:
    stamps = [row["synced"] for row in rows if row["synced"]]
    return max(stamps) if stamps else ""


def _orders_page(conn, account: str, query: dict) -> dict:
    if account and not _wants_rows(query):
        from athena_orchestrator.pulse import note_view, watch_symbols

        note_view(watch_symbols(conn, account), account)
    status = _orders_choice(query)
    offset = _offset(query)
    rows, more, nxt = _order_window(conn, account, status, offset)
    body_rows = "".join(_order_tr(conn, row) for row in rows)
    if not body_rows and offset == 0:
        empty = "No orders yet." if status == "all" else "No orders for this filter."
        body_rows = f'<tr><td colspan="13">{empty}</td></tr>'
    if _wants_rows(query):
        return _fragment(body_rows, more, nxt)
    marks = "".join(
        f'<button type="button" data-status="{key}"{" class=\"on\"" if key == status else ""}>{label}</button>'
        for key, label in ORDER_STATUSES
    )
    query_text = "" if status == "all" else f"status={quote(status)}"
    body = (
        '<div class="card fill"><h2>Orders</h2>'
        f'<div class="filters" id="orders-filters">{marks}</div>'
        f'{_feed("/orders", nxt, more, _orders_table(body_rows), "orders-feed", query_text)}</div>'
    )
    count = _order_count(conn, account)
    chips = [("info", f"{count} orders" if count else "none")]
    return _html(
        "Orders",
        "Orders on this account, including ones placed in IB. A status change replaces the row. Open a row for each change.",
        body,
        chips,
        _REFRESH,
    )


def order_event(conn, order_id: str) -> dict | None:
    """One row for the live stream. None when the order is gone."""
    row = conn.execute(
        """
        SELECT id, account_id, created_at, symbol, action, contracts, filled_qty, order_type,
               limit_price, stop_price, status, ib_status, ib_order_id, tactic,
               multiplier, expiry, strike, contract_right
        FROM orders
        WHERE id = %s
        """,
        (order_id,),
    ).fetchone()
    if row is None:
        return None
    item = _order_item(row)
    _attach_order_events(conn, [item])
    return {
        "id": item["id"],
        "account": item["account"],
        "bucket": item["bucket"],
        "html": _order_tr(conn, item),
    }


def _orders_choice(query: dict) -> str:
    status = (query.get("status") or ["all"])[0]
    if status not in {key for key, _label in ORDER_STATUSES}:
        return "all"
    return status


def _order_window(conn, account: str, status: str, offset: int) -> tuple[list[dict], bool, int]:
    if not account:
        return [], False, 0
    found = conn.execute(
        """
        SELECT id, account_id, created_at, symbol, action, contracts, filled_qty, order_type,
               limit_price, stop_price, status, ib_status, ib_order_id, tactic,
               multiplier, expiry, strike, contract_right
        FROM orders
        WHERE account_id = %s AND (simulated = false OR %s)
          AND (
            %s = 'all'
            OR (%s = 'blocked' AND status = 'blocked')
            OR (%s = 'filled' AND status <> 'blocked' AND (status = 'filled' OR ib_status = 'Filled'))
            OR (
              %s = 'cancelled' AND status <> 'blocked' AND status <> 'filled' AND ib_status <> 'Filled'
              AND (status = 'cancelled' OR ib_status IN ('Cancelled', 'ApiCancelled', 'Inactive'))
            )
            OR (
              %s = 'working' AND status NOT IN ('blocked', 'filled', 'cancelled')
              AND ib_status NOT IN ('Filled', 'Cancelled', 'ApiCancelled', 'Inactive')
            )
          )
        ORDER BY created_at DESC, id DESC
        LIMIT %s OFFSET %s
        """,
        (account, _replaying(conn, account), status, status, status, status, status, _PAGE + 1, offset),
    ).fetchall()
    more = len(found) > _PAGE
    page = [_order_item(row) for row in found[:_PAGE]]
    _attach_order_events(conn, page)
    return page, more, offset + len(page)


def _order_count(conn, account: str) -> int:
    if not account:
        return 0
    row = conn.execute(
        """
        SELECT count(*) FROM orders
        WHERE account_id = %s AND (simulated = false OR %s)
        """,
        (account, _replaying(conn, account)),
    ).fetchone()
    return int(row[0] if row else 0)


def _order_item(row) -> dict:
    (
        order_id, account, created, symbol, action, contracts, filled, order_type,
        limit_price, stop_price, status, ib_status, ib_order_id, tactic,
        multiplier, expiry, strike, contract_right,
    ) = row
    bucket = order_bucket(status, ib_status)
    when = "" if created is None else created.astimezone(HKT).strftime("%Y-%m-%d %H:%M")
    option = expiry is not None or (strike is not None and Decimal(strike) != 0) or bool(contract_right)
    mult = str(multiplier or ("100" if option else "1"))
    return {
        "id": order_id,
        "account": account,
        "when": when,
        "symbol": symbol,
        "action": action or "",
        "qty": contracts,
        "filled": filled,
        "order_type": order_type or "LMT",
        "limit": limit_price,
        "stop": stop_price,
        "status": ib_status or status or "",
        "bucket": bucket,
        "ib": "" if ib_order_id is None else str(ib_order_id),
        "tactic": tactic or "",
        "kind": "opt" if option else "stk",
        "mult": mult,
        "events": [],
    }


def _attach_order_events(conn, rows: list[dict]) -> None:
    ids = [row["id"] for row in rows if row.get("id")]
    if not ids:
        return
    found = conn.execute(
        """
        SELECT order_id, created_at, ib_status, status, filled_qty, avg_fill
        FROM order_events
        WHERE order_id = ANY(%s)
        ORDER BY id
        """,
        (ids,),
    ).fetchall()
    grouped: dict[str, list[dict]] = {}
    for order_id, created, ib_status, status, filled, average in found:
        when = "" if created is None else created.astimezone(HKT).strftime("%m-%d %H:%M:%S")
        grouped.setdefault(order_id, []).append({
            "time": when,
            "ib": ib_status or "",
            "status": status or "",
            "filled": None if filled is None else format(Decimal(filled), "f"),
            "avg": None if average is None else format(Decimal(average), "f"),
        })
    for row in rows:
        row["events"] = grouped.get(row["id"], [])


def order_bucket(status: str, ib_status: str) -> str:
    live = ib_status or ""
    if status == "blocked":
        return "blocked"
    if status == "filled" or live == "Filled":
        return "filled"
    if status == "cancelled" or live in {"Cancelled", "ApiCancelled", "Inactive"}:
        return "cancelled"
    return "working"


def _order_last(conn, row: dict) -> Decimal | None:
    """Latest underlying print for a stock order. Option rows stay blank."""
    if row.get("kind") != "stk":
        return None
    text, _change, _tone = _closes(conn, row["symbol"])
    if text == DASH:
        return None
    try:
        return Decimal(str(text).replace(",", ""))
    except Exception:
        return None


def _order_gap(limit, last) -> tuple[str, str]:
    """How far the limit sits from the latest print, as a signed percent."""
    if limit is None or last is None or last == 0:
        return DASH, ""
    change = (Decimal(limit) - Decimal(last)) / Decimal(last) * Decimal(100)
    tone = "chg-up" if change > 0 else "chg-down" if change < 0 else ""
    return f"{change:+.2f}%", tone


def _order_cost(qty, limit, last, multiplier) -> str:
    """Predicted cash at the limit, or at last when the order has no limit."""
    unit = limit if limit is not None else last
    if unit is None or qty is None:
        return DASH
    try:
        mult = Decimal(str(multiplier or "1"))
    except Exception:
        mult = Decimal(1)
    if mult <= 0:
        mult = Decimal(1)
    return f"{abs(Decimal(qty) * Decimal(unit) * mult):,.2f}"


def _order_tr(conn, row: dict) -> str:
    tone = {"filled": "green", "cancelled": "amber", "blocked": "red"}.get(row["bucket"], "blue")
    label = (row["status"] or "").upper() or DASH
    tactic = _tactic_tag(row["tactic"].upper()) if row["tactic"] else DASH
    side = (row["action"] or "").upper()
    side_tone = {"BUY": "green", "SELL": "amber"}.get(side, "")
    side_class = f"tag {side_tone}".strip()
    side_badge = f'<span class="{side_class}">{escape(side)}</span>' if side else DASH
    last = _order_last(conn, row)
    gap, gap_tone = _order_gap(row["limit"], last)
    cost = _order_cost(row["qty"], row["limit"], last, row.get("mult"))
    limit_attr = "" if row["limit"] is None else format(Decimal(row["limit"]), "f")
    events = escape(json.dumps(row.get("events") or []), quote=True)
    return (
        f'<tr class="hit" data-cmd="order-row" data-events="{events}"'
        f' data-order="{escape(row["id"], quote=True)}"'
        f' data-symbol="{escape(row["symbol"], quote=True)}"'
        f' data-kind="{escape(row.get("kind") or "stk", quote=True)}"'
        f' data-qty="{escape(format(Decimal(row["qty"]), "f"), quote=True)}"'
        f' data-limit="{escape(limit_attr, quote=True)}"'
        f' data-mult="{escape(str(row.get("mult") or "1"), quote=True)}">'
        f'<td class="mono">{escape(row["when"] or DASH)}</td>'
        f'<td class="mono">{escape(row["symbol"])}</td>'
        f"<td>{side_badge}</td>"
        f'<td class="mono">{escape(_plain_number(row["qty"]))}</td>'
        f'<td class="mono">{escape(_order_amount(row["filled"]))}</td>'
        f'<td>{escape(row["order_type"])}</td>'
        f'<td class="mono">{escape(_order_money(row["limit"]))}</td>'
        f'<td class="mono order-gap{" " + gap_tone if gap_tone else ""}">{escape(gap)}</td>'
        f'<td class="mono order-cost">{escape(cost)}</td>'
        f'<td class="mono">{escape(_order_money(row["stop"]))}</td>'
        f'<td><span class="tag {tone}">{escape(label)}</span></td>'
        f'<td class="mono">{escape(row["ib"] or DASH)}</td>'
        f"<td>{tactic}</td>"
        "</tr>"
    )


def _orders_table(rows: str) -> str:
    return (
        '<table class="data" id="orders-table"><thead><tr>'
        "<th>Time</th><th>Symbol</th><th>Side</th><th>Qty</th><th>Filled</th><th>Type</th>"
        "<th>Limit</th><th>Distance</th><th>Est. cost</th><th>Stop</th>"
        "<th>Status</th><th>IB id</th><th>Tactic</th>"
        f"</tr></thead><tbody>{rows}</tbody></table>"
    )


def _order_money(value) -> str:
    if value is None:
        return DASH
    return f"{Decimal(value):,.2f}"


def _order_amount(value) -> str:
    if value is None:
        return DASH
    return _plain_number(value)


def _position_tr(row: dict) -> str:
    kind = _position_kind(row)
    row["label"] = kind
    side = "long" if row["qty"] > 0 else "short"
    side_tag = "green" if side == "long" else "amber"
    type_tag = {"stock": "", "put": "amber", "call": "teal"}.get(kind, "")
    pnl = row["pnl"]
    pnl_class = "" if pnl is None else "chg-up" if pnl > 0 else "chg-down" if pnl < 0 else ""
    pnl_text = DASH if pnl is None else _signed(pnl)
    ccy = (row.get("currency") or "").strip()
    if pnl is not None and ccy:
        pnl_text = f"{pnl_text} {ccy}"
    attrs = " ".join(
        f'{name}="{escape(str(row[key]), quote=True)}"'
        for name, key in (
            ("data-symbol", "symbol"),
            ("data-kind", "label"),
            ("data-qty", "qty"),
            ("data-avg", "avg"),
            ("data-mark", "mark"),
            ("data-value", "value"),
            ("data-pnl", "pnl"),
            ("data-expiry", "expiry"),
            ("data-dte", "dte"),
            ("data-strike", "strike"),
            ("data-ccy", "currency"),
            ("data-mult", "mult"),
            ("data-realized", "realized"),
            ("data-synced", "synced"),
        )
    )
    qty = _plain_number(abs(row["qty"])) if row["sec_type"] == "OPT" else _plain_number(row["qty"])
    if row["sec_type"] == "OPT" and row["qty"] < 0:
        qty = f"-{qty}"
    average = f'{row["avg"]:,.2f}'
    mark_cell = _position_mark_cell(row)
    return (
        f'<tr data-cmd="position-row" {attrs} style="cursor:pointer">'
        f'<td><b>{escape(row["symbol"])}</b>'
        + (' <span class="tag amber">SIM</span>' if row.get("simulated") else "")
        + (f'<div class="sym-name">{escape(row["currency"])}</div>' if row["currency"] else "")
        + "</td>"
        f'<td><span class="tag {type_tag}">{escape(kind)}</span>'
        + _moneyness_tag(row.get("moneyness") or None)
        + "</td>"
        f'<td><span class="tag {side_tag}">{side}</span></td>'
        f'<td class="mono">{escape(qty)}</td>'
        f'<td class="mono">{escape(average)}</td>'
        f"{mark_cell}"
        f'<td class="mono pos-value">{escape(row["value"] or DASH)}</td>'
        f'<td class="mono pos-pnl {pnl_class}">{escape(pnl_text)}</td>'
        f'<td class="mono">{escape(row["expiry"] or DASH)}'
        + (f'<div class="sym-name">{escape(row["dte"])}d</div>' if row["dte"] else "")
        + "</td>"
        f'<td class="mono">{escape(row["strike"] or DASH)}</td>'
        "</tr>"
    )


def _position_mark_cell(row: dict) -> str:
    """Stock marks match cockpit pulse: last + day %. Options stay a plain mark."""
    mark = row.get("mark") or DASH
    if row.get("sec_type") == "STK" or _position_kind(row) == "stock":
        tone = escape(row.get("day_tone") or "")
        change = escape(row.get("day_change") or DASH)
        return (
            f'<td class="mono pos-mark pulse-px" data-symbol="{escape(row["symbol"], quote=True)}">'
            f'<span class="px">{escape(mark)}</span> '
            f'<span class="px-chg {tone}">{change}</span>'
            + ('<div class="sym-name">close</div>' if row.get("stored_close") else "")
            + "</td>"
        )
    return (
        f'<td class="mono pos-mark">{escape(mark)}'
        + ('<div class="sym-name">close</div>' if row.get("stored_close") else "")
        + "</td>"
    )


def _position_kind(row: dict) -> str:
    if row["sec_type"] == "OPT" and row["right"] == "P":
        return "put"
    if row["sec_type"] == "OPT" and row["right"] == "C":
        return "call"
    if row["sec_type"] == "OPT":
        return "option"
    return "stock"


def _signed(number: Decimal) -> str:
    text = f"{number:,.2f}"
    if number > 0:
        return f"+{text}"
    return text


def _history_csv(conn, account: str, query: dict) -> dict:
    status, needle = _history_choice(query)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "date", "symbol", "tactic", "phase", "side", "qty", "price", "notional",
        "commission", "commission_currency", "status", "actor", "reason", "exec_id", "detail",
    ])
    for item in _history_rows(conn, account):
        if not _history_visible(item, status, needle):
            continue
        writer.writerow([
            item["when"], item["symbol"], item["tactic"], item["phase"],
            item.get("side") or "", item.get("qty") or "", item.get("price") or "",
            item["pnl"], item.get("commission") or "", item.get("commission_currency") or "",
            item["status"], item.get("actor") or "", item.get("reason") or "",
            item.get("exec_id") or "", item.get("detail") or "",
        ])
    return {"status": 200, "kind": "csv", "body": buffer.getvalue(), "title": "", "lead": "", "chips": []}


_COPY_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">'
    '<rect x="9" y="9" width="12" height="12" rx="1"/>'
    '<path d="M5 15V5a1 1 0 0 1 1-1h10"/></svg>'
)


def _accounts(conn, account: str, query: dict, note: str = "") -> dict:
    paper = os.environ.get("ATHENA_IB_PAPER_ACCOUNT_ID", "").strip()
    live = [part.strip() for part in os.environ.get("ATHENA_IB_ACCOUNT_IDS", "").split(",") if part.strip()]
    labels = _account_labels(conn, account)
    session_ids = set(active_accounts())
    books = [(labels.get(paper, "Paper"), "PAPER", paper)] if paper else []
    books += [(labels.get(item, "Live"), "LIVE", item) for item in live]
    known = {book_id for _name, _mode, book_id in books}
    if account:
        current = load_active(conn, account)
        for entry in current.extra_accounts:
            if entry.account_id in known:
                continue
            books.append((entry.label or entry.account_id, "PAPER", entry.account_id))
            known.add(entry.account_id)
    cards = []
    rows = []
    panels = []
    for index, (name, mode, book_id) in enumerate(books):
        facts = _book_facts(conn, book_id)
        active = book_id == account
        panel_id = f"book-panel-{index}"
        held = _controls_for(conn, account, book_id)
        if held is None:
            sync_on = book_id in session_ids
            trading_on = book_id in session_ids
        else:
            _owner, book_settings = held
            sync_on = control_flag(book_settings, book_id, "sync", book_id in session_ids)
            trading_on = control_flag(book_settings, book_id, "trading", book_id in session_ids)
        cards.append(_account_card(name, mode, book_id, active, facts, panel_id))
        rows.append(_account_control_row(name, mode, book_id, facts, sync_on, trading_on))
        panels.append(_book_panel(book_id, mode, facts, panel_id, conn))
    grid = "".join(cards) or '<div class="card"><p>No account id is configured.</p></div>'
    table = "".join(rows) or "<tr><td colspan=\"5\">No account id is configured.</td></tr>"
    note_html = f'<p class="note">{escape(note)}</p>' if note else ""
    body = (
        f"{note_html}"
        f'<div class="grid cols-3" id="acctGrid">{grid}</div>'
        '<div class="card fill">'
        '<h2>Account controls <button class="more" type="button" data-cmd="add-account">+ add account</button></h2>'
        '<div class="scroll-y"><table class="data"><thead><tr>'
        "<th>Account</th><th>Mode</th><th>Sync</th><th>Trading</th><th>Last mark</th>"
        f"</tr></thead><tbody>{table}</tbody></table></div></div>"
        f"{''.join(panels)}"
    )
    chips = [("info", f"{len(books)} CONFIGURED")]
    if account:
        chips.append(("ok", "VIEWING"))
    return _html(
        "Accounts",
        "Every listed live account runs its own cycle. Choosing a card only changes these pages.",
        body,
        chips,
    )


def _account_labels(conn, account: str) -> dict[str, str]:
    if not account:
        return {}
    current = load_active(conn, account)
    return {entry.account_id: entry.label for entry in current.extra_accounts if entry.label}


def _post_accounts(conn, account: str, form: dict, actor: str) -> dict:
    if not account:
        return _accounts(conn, account, {}, "No account is configured.") | {"status": 400}
    if (form.get("action") or [""])[0] == "toggle":
        return _toggle_account(conn, account, form, actor)
    account_id = (form.get("account_id") or [""])[0].strip()
    label = (form.get("label") or [""])[0].strip()
    if not account_id or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for char in account_id):
        return _accounts(conn, account, {}, "Use letters, numbers, or a dash.") | {"status": 400}
    if len(account_id) > 32 or len(label) > 40:
        return _accounts(conn, account, {}, "That id or label is too long.") | {"status": 400}
    current = load_active(conn, account)
    payload = SettingsPayload.model_validate(current.model_dump())
    label = label or account_id
    updated = []
    replaced = False
    for entry in payload.extra_accounts:
        if entry.account_id.upper() == account_id.upper():
            updated.append(AccountEntry(account_id=account_id, label=label))
            replaced = True
        else:
            updated.append(entry)
    if not replaced:
        updated.append(AccountEntry(account_id=account_id, label=label))
    payload.extra_accounts = updated
    payload.privilege = current.privilege
    try:
        save_settings(conn, account, payload, f"console:{actor}", f"add account {account_id}")
    except ValueError as exc:
        return _accounts(conn, account, {}, str(exc)) | {"status": 400}
    paper = os.environ.get("ATHENA_IB_PAPER_ACCOUNT_ID", "").strip()
    live = [part.strip() for part in os.environ.get("ATHENA_IB_ACCOUNT_IDS", "").split(",") if part.strip()]
    if account_id in {paper, *live, account}:
        note = f"Saved the label {label}."
    else:
        note = f"Added {label}. Paper mode, sync off."
    return _accounts(conn, account, {}, note)


def threshold_preview(field: str, old: int, new: int, before: list[str], after: list[str]) -> str:
    high_before = before.count("RV_HIGH")
    high_after = after.count("RV_HIGH")
    low_before = before.count("RV_LOW")
    low_after = after.count("RV_LOW")
    changed = sum(1 for left, right in zip(before, after) if left != right)
    return "\n".join((
        f"{field}: {old} → {new}",
        f"RV_HIGH: {high_before} → {high_after}",
        f"RV_LOW: {low_before} → {low_after}",
        f"Symbols changed: {changed}",
    ))


def settings_note(profile: str, before, after) -> str:
    """Name only the blocks that differ. A profile click that also moves a strategy knob lists both."""
    parts = []
    if before.risk.model_dump() != after.risk.model_dump():
        parts.append(f"risk {profile}")
    names = [
        name for name in type(after.strategy).model_fields
        if getattr(before.strategy, name) != getattr(after.strategy, name)
    ]
    if names:
        parts.append("strategy " + " ".join(names))
    return " + ".join(parts) if parts else f"risk {profile}"


def _preview_thresholds(conn, current, form: dict) -> dict:
    """S0c: the volatility threshold preview retired with the wheel engine."""
    del conn, current, form
    return {
        "status": 200,
        "kind": "json",
        "body": json.dumps({"ok": False, "text": "Threshold preview was retired with the wheel engine (S0c)."}),
    }


def _book_base(conn, account: str) -> str:
    """IB account base used by risk and strategy. Not Settings display currency."""
    if not account:
        return ""
    row = conn.execute(
        """
        SELECT base_currency FROM account_marks
        WHERE account_id = %s ORDER BY day DESC LIMIT 1
        """,
        (account,),
    ).fetchone()
    return str(row[0]) if row and row[0] else ""


def _position_cap_help(book_base: str) -> str:
    label = book_base or "IB base"
    return (
        f"Notional in book currency ({label}). One unit is latest price × multiplier, "
        "FX-converted into that base. A total within 10% still fits. When one unit is "
        "already above this, the contract limit is used. Zero turns this off."
    )


def _risk(conn, account: str, query: dict, note: str = "") -> dict:
    if not account:
        return _html("Risk & Strategy", "No account is configured.", '<div class="card"><p>No account is configured.</p></div>', [])
    current = load_active(conn, account)
    risk = current.risk
    strategy = current.strategy
    book_base = _book_base(conn, account)
    display = current.global_currency or "—"
    limits_help = (
        f"Book base from IB is {book_base or 'unknown'}. "
        f"Cash, NAV, margin, excess liquidity, and max position use this. "
        f"Cash reserve compares excess liquidity (or TotalCashValue when EL is missing) to NAV after the trade. "
        f"Settings Currency ({display}) is display only."
    )
    cards = []
    viewing = shown_profile(risk.profile)
    for name, values in PROFILES.items():
        on = " on" if viewing == name else ""
        knobs = GRADE_KNOBS.get(name)
        grade = ""
        if knobs:
            grade = f' data-grade="{escape(json.dumps(knobs), quote=True)}"'
        label = PROFILE_LABELS.get(name, name)
        cards.append(
            f'<button class="profile{on}" type="button" data-limits="{",".join(str(item) for item in values)}"{grade}>'
            f'<div class="name">{escape(label)}</div><div class="desc">{PROFILE_COPY[name]}</div></button>'
        )
    priv = []
    for name, copy in PRIVILEGES.items():
        on = " on" if name == "all_orders" else ""
        title = "Raise automation privilege?" if name in {"opens_only", "auto_within_risk"} else name
        priv.append(
            f'<button class="{on}" type="button" data-cmd="privilege" data-title="{escape(title, quote=True)}" '
            f'data-help="{escape(copy, quote=True)}">{name}</button>'
        )
    versions = _version_rows(conn, account)
    note_html = f'<p class="note">{escape(note)}</p>' if note else ""
    body = (
        f"{note_html}"
        '<div class="strategy-scroll">'
        f'<div class="profiles">{"".join(cards)}</div>'
        '<form id="risk-form" method="post" action="/risk" class="risk-cols">'
        '<div class="card risk-span-5" id="strategy-card"><h2>Strategy</h2>'
        '<p class="card-lead">NFR tactic shape. Size and halt limits are above. Volatility knobs are on the reading card.</p>'
        '<div class="form-grid three">'
        f"{_limit('IVR high', 'ivr_high', strategy.ivr_high, 'A line on the phase chart. It does not tag a symbol.')}"
        f"{_limit('Screener top N', 'screener_top_n', strategy.screener_top_n, 'How many ranked strikes each table shows.')}"
        f"{_limit('CSP delta low', 'csp_delta_lo', strategy.csp_delta_lo, 'Puts quieter than this stay off the cash-secured put table.', step='0.01')}"
        f"{_limit('CSP delta target', 'csp_delta_target', strategy.csp_delta_target, 'The cash-secured put table prefers this delta.', step='0.01')}"
        f"{_limit('CSP delta high', 'csp_delta_hi', strategy.csp_delta_hi, 'Puts busier than this stay off the cash-secured put table.', step='0.01')}"
        f"{_limit('CC delta target', 'cc_delta_target', strategy.cc_delta_target, 'Covered calls are ordered by strike, then by distance to this delta.', step='0.01')}"
        f"{_limit('CC rail position', 'cc_rail_pos', strategy.cc_rail_pos, 'Sell a covered call when price is at least this far up the 63-session channel. Location may also tag the upper rail.', step='0.01')}"
        f"{_limit('DTE min', 'dte_min', strategy.dte_min, 'Shortest expiry the chain menu will offer.')}"
        f"{_limit('DTE target', 'dte_target', strategy.dte_target, 'Expiry the chain menu prefers.')}"
        f"{_limit('DTE max', 'dte_max', strategy.dte_max, 'Longest expiry the chain menu will offer.')}"
        f"{_limit('Profit take %', 'profit_take_pct', strategy.profit_take_pct, 'Close a short when this percent of the credit is captured.')}"
        "</div></div>"
        '<div class="card risk-span-2"><h2>Limits'
        '<span><button class="help-q" type="button" data-cmd="help-q" aria-label="About book currency" '
        f'data-help="{escape(limits_help, quote=True)}">?</button></span></h2>'
        '<div class="form-grid">'
        f"{_limit('Max symbol % NAV', 'max_symbol', risk.max_symbol_pct_nav, 'Share of net liquidation one underlying may use. A new open above this is blocked.')}"
        f"{_limit('Cash reserve %', 'cash', risk.cash_reserve_pct, 'Excess liquidity that must remain after a buy or cash-secured open, as a percent of net liquidation. Uses IB ExcessLiquidity on margin; falls back to TotalCashValue when EL is missing.')}"
        f"{_limit('Daily loss halt %', 'halt', risk.daily_loss_halt_pct, 'Trading pauses when today drops this percent from the first mark. Zero turns this off.')}"
        f"{_limit('Max contracts / symbol', 'contracts', risk.max_contracts_per_symbol, 'Most contracts one symbol may use. A draft above this is blocked.')}"
        f"{_limit('Max position / symbol', 'position', risk.max_position_per_symbol, _position_cap_help(book_base))}"
        f"{_limit('Max orders / day', 'max_orders', risk.max_orders_per_day, 'Per symbol. New orders for a name stop for the day after this many on that name. A profile that differs here is custom.')}"
        f"{_limit('Min DTE new', 'min_dte', risk.min_dte_new, 'A new open is blocked when days to expiry are below this.')}"
        f"{_limit('Seller margin budget %', 'margin', risk.max_short_opt_margin_pct, 'Short-option margin may not exceed this percent of net liquidation.')}"
        f"{_limit('Earnings blackout days', 'blackout', risk.earnings_blackout_days, 'No new open within this many days of earnings.')}"
        f"{_limit('Max bucket % NAV', 'max_bucket', risk.max_bucket_pct_nav, 'Capital in one classifier bucket may not exceed this share of net liquidation. A name sits in every bucket it carries.')}"
        f"{_limit('Max assignment % NAV', 'max_assign', risk.max_assign_pct_nav, 'Short puts that are likely to be assigned may not exceed this share of net liquidation.')}"
        f"{_limit('Min cash after assignment %', 'min_cash_after', risk.min_cash_after_assign_pct, 'Cash left after those likely assignments, as a percent of net liquidation.')}"
        f"{_limit('Assignment delta', 'assign_delta', risk.assign_delta, 'A short put counts as a likely assignment when its absolute delta is at least this. Delta is a proxy, not a probability.', step='0.01')}"
        f"{_limit('OTM floor %', 'otm_floor_pct', risk.otm_floor_pct, 'The narrowest distance the volatility width may use.')}"
        f"{_limit('OTM ceiling %', 'otm_ceiling_pct', risk.otm_ceiling_pct, 'The widest distance the volatility width may use. Zero removes the cap so the width follows realized vol.')}"
        f"{_limit('RV band high %', 'rv_band_high_pct', risk.rv_band_high_pct, 'Realized vol at or above this uses the high RV multiple.')}"
        f"{_limit('RV band mid %', 'rv_band_mid_pct', risk.rv_band_mid_pct, 'Realized vol at or above this, and below the high band, uses the mid RV multiple.')}"
        f"{_limit('Wing factor', 'wing_z', risk.wing_z, 'Scales the distance. 0.50 is about a 0.28 delta. An assumption, not a measurement.', step='0.01')}"
        f"{_limit('Max spread %', 'max_spread_pct', risk.max_spread_pct, 'A quoted strike wider than this, as a percent of the mid, stays off the menu. Zero keeps every quoted strike.')}"
        "</div></div>"
        '<div class="risk-stack risk-span-1">'
        '<div class="card"><h2>Approval privilege'
        '<span>'
        '<button class="help-q" type="button" data-cmd="help-q" aria-label="About privilege" '
        'data-help="Privilege stays all_orders. The other choices are visible and do not write.">?</button>'
        '<button class="more" type="button" data-cmd="view-book" data-panel="risk-versions" data-title="Risk versions" data-wide>version history →</button>'
        '</span></h2>'
        f'<div class="seg stack">{"".join(priv)}</div>'
        f'<template id="risk-versions">{versions}</template></div>'
        f"{_conflict_card(risk.strict_conflict)}"
        f"{_reset_card()}"
        "</div></form>"
        "</div>"
    )
    chips = [("info", shown_profile(risk.profile).upper()), ("", f"V{current.id}")]
    if book_base:
        chips.append(("ok", f"BOOK {book_base}"))
    else:
        chips.append(("", "BOOK —"))
    return _html(
        "Risk & Strategy",
        "Pick a profile to fill the limits, then save. Strategy knobs are on this page. Privilege does not change.",
        body,
        chips,
    )


def _advisor_card(current) -> str:
    adv = current.advisor
    symbols = ", ".join(adv.guidance_symbols)
    return (
        '<div class="card"><h2>Advisor</h2><div class="scroll-y">'
        '<p class="card-lead">Take-profit and trim signals for the book. Drafts stay pending until you Approve.</p>'
        f"{_switch('Enabled', 'advisor_enabled', adv.enabled, 'When on, each cycle writes an advisor signal for every held symbol.')}"
        f"{_field('Guidance symbols', 'Comma-separated symbols the advisor reads as market guidance.', f'<input class=\"input\" name=\"guidance_symbols\" value=\"{escape(symbols)}\" placeholder=\"SPY, QQQ, IWM, EEM, SMH, NVDA\">')}"
        f"{_limit('Close confidence', 'advisor_close_conf', adv.close_conf_threshold, 'A signal at or above this can stage a close.', '0.01')}"
        f"{_limit('Trim confidence', 'advisor_trim_conf', adv.trim_conf_threshold, 'A signal at or above this can stage a trim, or a take-profit close.', '0.01')}"
        f"{_limit('Max confidence', 'advisor_max_conf', adv.max_conf, 'Confidence is capped at this value.', '0.01')}"
        f"{_limit('Profit-take relief', 'advisor_relief', adv.profit_take_relief_pct, 'Points subtracted from the short-option profit-take threshold when the advisor acts. The threshold does not go below 20.')}"
        "</div></div>"
    )


def _posted_advisor(form: dict, relief: int) -> tuple[dict, str]:
    try:
        close_conf = float((form.get("advisor_close_conf") or [""])[0])
        trim_conf = float((form.get("advisor_trim_conf") or [""])[0])
        max_conf = float((form.get("advisor_max_conf") or [""])[0])
    except ValueError:
        return {}, "Advisor confidence must be a number."
    for label, value in (("Close confidence", close_conf), ("Trim confidence", trim_conf), ("Max confidence", max_conf)):
        if not 0 <= value <= 1:
            return {}, f"{label} must be 0 to 1."
    if not trim_conf <= close_conf <= max_conf:
        return {}, "Trim confidence must be at or below close confidence, and close confidence at or below max confidence."
    symbols: list[str] = []
    raw = (form.get("guidance_symbols") or [""])[0]
    for part in raw.replace(";", ",").split(","):
        symbol = part.strip().upper()
        if not symbol:
            continue
        if not symbol.isalnum() or len(symbol) > 12:
            return {}, "Guidance symbols must be ticker letters and numbers."
        if symbol not in symbols:
            symbols.append(symbol)
    return {
        "enabled": _checked(form, "advisor_enabled"),
        "guidance_symbols": symbols,
        "close_conf_threshold": close_conf,
        "trim_conf_threshold": trim_conf,
        "profit_take_relief_pct": relief,
        "max_conf": max_conf,
    }, ""


def _settings(conn, account: str, query: dict, note: str = "") -> dict:
    if not account:
        return _html("Settings", "No account is configured.", '<div class="card"><p>No account is configured.</p></div>', [])
    current = load_active(conn, account)
    news = current.news
    mode = trading_mode().upper()
    token_ready = bool(bot_token(current))
    note_html = f'<p class="note">{escape(note)}</p>' if note else ""
    body = (
        f"{note_html}"
        '<form id="settings-form" method="post" action="/settings" class="fill">'
        '<button type="submit" hidden></button>'
        '<div class="settings-cols"><div class="settings-col">'
        f"{_book_card()}"
        '<div class="card"><h2>Global currency</h2>'
        f"{_field('Currency', 'Display currency for net liquidation, premium, and cash. Ticker prices stay in the market currency.', f'<select class=\"input\" name=\"global_currency\">{_currency_options(current.global_currency)}</select>')}"
        "</div>"
        '<div class="card"><h2>IB</h2><div class="scroll-y">'
        f"{_row('Gateway host', _tag(_env('IB_GATEWAY_HOST', '127.0.0.1')), 'Address of the logged-in Gateway. It stays in the environment.')}"
        f"{_row('Gateway port', _tag(_env('IB_GATEWAY_PORT', '4002')), '4002 is paper. 4001 is live. Athena does not switch the port.')}"
        f"{_row('Client id', _tag(_env('IB_CLIENT_ID', '1')), 'Session uses this id. Orders use the next id. Probes use the one after that. The watchlist uses the one after the probes.')}"
        f"{_row('Trading mode', _tag(mode, 'amber'), 'Paper or live, from the environment. The other book stays stored and hidden.')}"
        f"{_limit('Cycle minutes', 'cycle_minutes', current.cycle_minutes, 'Minutes between cycles. A wait already running keeps its clock. The next wait uses this.')}"
        f"{_limit('Concurrent subscriptions', 'concurrent_subscriptions', current.ib.concurrent_subscriptions, 'How many IB quotes may be open at once. Further quotes wait.')}"
        '<p class="slot-note">Host, port, and client id stay on the logged-in Gateway. Slot windows are on the cockpit.</p></div></div>'
        '<div class="card"><h2>AI</h2><div class="scroll-y">'
        f"{_field('Provider', 'Provider for AI calls. The model list follows the selected provider.', f'<select class=\"input\" name=\"ai_provider\">{_ai_provider_options(current.ai.provider)}</select>')}"
        f"{_field('Model', 'The model sent with each AI call. The list follows the provider.', f'<select class=\"input\" name=\"model\">{_model_options(current)}</select>')}"
        f'<script type="application/json" id="ai-models">{json.dumps({key: list(names) for key, names in MODELS.items()})}</script>'
        f'<div id="credential-block"{"" if current.ai.provider != "DSH" else " hidden"}>'
        f"{_field('Credential token', 'The middle stays hidden. Clear the field to remove the token.', _credential_input(current))}"
        f'<p class="slot-note" id="credential-help">{escape(_credential_help(current.ai.provider))}</p>'
        f'<script type="application/json" id="credential-masks">{json.dumps(_credential_masks(current))}</script>'
        "</div></div></div></div>"
        '<div class="settings-col">'
        f"{_sim_card(conn, current)}"
        '<div class="card"><h2>Market data</h2><div class="scroll-y">'
        '<p class="card-lead">iTick for live quotes. IB is used for history and orders inside Athena slots.</p>'
        f"{_field('iTick URL', 'Base URL for live quotes.', f'<input class=\"input\" name=\"itick_url\" required value=\"{escape(current.itick.base_url)}\">')}"
        f'<div class="settings-field">{_masked_secret("itick_key", itick_key(current), "iTick API token")}</div>'
        '<button class="btn" type="submit" name="action" value="clear-itick" data-explicit>Clear token</button>'
        f"{_row('Watchlist', _tag(str(len(current.watchlist))), 'How many symbols the universe is watching.')}</div></div>"
        f"{_advisor_card(current)}"
        "</div>"
        '<div class="settings-col">'
        '<div class="card"><h2>Notify</h2><div class="scroll-y">'
        f"{_limit('Draft TTL minutes', 'draft_ttl', current.notify.draft_ttl_minutes, 'How long a pending draft and its control link stay open.')}"
        f"{_telegram_block(current, token_ready)}"
        f"{_row('Bot token', _tag('SET', 'green') if token_ready else _tag('EMPTY'), 'Whether a Telegram bot token is stored or inherited.')}"
        f"{_field('Bot username', 'Telegram bot name without the @. Used to build the link.', f'<input class=\"input\" name=\"bot_username\" value=\"{escape(bot_username(current))}\" placeholder=\"athena_hk_bot\">')}"
        f"{_field('Bot token', 'Leave blank to keep the current bot token. Clear bot token removes it.', '<input class=\"input\" name=\"bot_token\" type=\"password\" autocomplete=\"off\" placeholder=\"Leave blank to keep\">')}"
        '<button class="btn" type="submit" name="action" value="clear-bot" data-explicit>Clear bot token</button></div></div>'
        f"{_developer_card(current)}"
        '<div class="card"><h2>News</h2><div class="scroll-y">'
        f"{_switch('Yahoo', 'yahoo', news.yahoo, 'Pull Yahoo headlines for the watchlist.')}"
        f"{_switch('Finviz', 'finviz', news.finviz, 'Pull Finviz headlines for the watchlist.')}"
        f"{_switch('Fed calendar', 'fed_calendar', news.fed_calendar, 'Watch the Fed calendar for nearby events.')}"
        f"{_switch('MSN', 'msn', news.msn, 'Pull MSN headlines. Off unless you turn it on.')}"
        f"{_switch('Manual forward', 'manual_forward', news.manual_forward, 'Accept a page you paste in.')}"
        f"{_limit('Poll seconds', 'poll_seconds', news.poll_seconds, 'How often the news sources are checked.')}"
        f"{_limit('Wash count', 'wash_min_negative', news.wash_min_negative, 'How many negative headlines count as a wash.')}"
        f"{_limit('Wash window days', 'wash_window_days', news.wash_window_days, 'Those headlines must fall inside this many days.')}</div></div>"
        "</div></div>"
        "</form>"
        # §27: second aligned three-column band. Both cards own their POST
        # forms, so they must stay outside #settings-form (no nested forms,
        # no `action` hidden fields leaking into autosave FormData).
        '<div class="settings-cols settings-extras">'
        f'<div class="settings-col">{_trigger_lines_card(current)}</div>'
        f'<div class="settings-col">{_vix_card(conn, account)}</div>'
        '<div class="settings-col"></div>'
        "</div>"
    )
    return _html(
        "Settings",
        "Changes save on their own. A blank secret keeps the current one.",
        body,
        [],
    )


def _post_draft(conn, account: str, form: dict, actor: str, allowlist: set[str]) -> dict:
    draft_id = (form.get("draft_id") or [""])[0]
    decision = (form.get("decision") or [""])[0]
    try:
        if decision == "amend":
            apply_amend(conn, draft_id, _amend_from_form(form))
            conn.commit()
            note = f"Amended {draft_id}"
        elif decision == "approve":
            decide(conn, draft_id, "approve", actor, allowlist)
            note = f"Approved {draft_id}"
        elif decision == "reject":
            decide(conn, draft_id, "reject", actor, allowlist, (form.get("reason") or [""])[0])
            note = f"Rejected {draft_id}"
        else:
            note = "Unknown action"
            return _drafts(conn, account, {}, note) | {"status": 400}
    except (PermissionError, ValueError, AmendError) as exc:
        failed = _drafts(conn, account, {}, str(exc))
        failed["status"] = 400
        return failed
    return _drafts(conn, account, {}, note)


def _post_news(conn, account: str, form: dict) -> dict:
    action = (form.get("action") or [""])[0]
    if action == "dismiss":
        fingerprint = (form.get("fingerprint") or [""])[0]
        ok = dismiss_event(conn, fingerprint)
        return _news(conn, account, {}, "Marked false alarm." if ok else "That headline was already excluded.")
    if action == "ingest_url":
        settings = load_active(conn, account) if account else None
        symbols = list(settings.watchlist) if settings else []
        try:
            note = ingest_url(conn, (form.get("url") or [""])[0], symbols)
        except ValueError as exc:
            return _news(conn, account, {}, str(exc)) | {"status": 400}
        return _news(conn, account, {}, note)
    failed = _news(conn, account, {}, "Unknown action")
    failed["status"] = 400
    return failed


def _pool_patch(ok: bool, message: str, html: str = "", removed: bool = False, count: int = 0, status: int = 200) -> dict:
    return {
        "status": status,
        "kind": "json",
        "body": json.dumps({"ok": ok, "message": message, "html": html, "removed": removed, "count": count}),
        "title": "",
        "lead": "",
        "chips": [],
    }


def _pool_row(conn, account: str, settings, symbol: str) -> str:
    last, change, tone = _closes(conn, symbol)
    band, high_pct, low_pct = _year_band(conn, symbol)
    phase, _tags, _tactic = _phase_row(conn, account, symbol)
    name, cap, classifiers, thesis = _pool_profile(conn, account, symbol)
    rank = _rank_text(conn, symbol, settings.strategy.ivr_min_samples)
    enabled = symbol.upper() not in {item.upper() for item in settings.blocked_symbols}
    flags = settings.tactic_flags.get(symbol.upper(), TacticFlags())
    faded = "" if enabled else ' style="opacity:.45"'
    phase_html = f'<span class="tag">{escape(phase)}</span>' if phase else DASH
    price_sort = "" if last == DASH else last
    cap_sort = "" if cap is None else format(Decimal(cap), "f")
    change_sort = _change_sort_value(change)
    return (
        f"<tr{faded}"
        f' data-symbol="{escape(symbol, quote=True)}"'
        f' data-name="{escape(name, quote=True)}"'
        f' data-price="{escape(price_sort, quote=True)}"'
        f' data-change="{escape(change_sort, quote=True)}"'
        f' data-cap="{escape(cap_sort, quote=True)}"'
        f' data-classifiers="{escape(classifiers, quote=True)}">'
        f'<td><span class="sym-line"><span class="pool-spin sim-spin" aria-hidden="true"></span>'
        f"<span><b>{escape(symbol)}</b><div class=\"sym-name\">{escape(name) if name else DASH}</div></span></span></td>"
        f'<td class="mono pool-px" style="font-weight:600">{escape(last)}</td>'
        f'<td class="mono pool-chg {tone}">{escape(change)}</td>'
        f"{_band_cell(band, high_pct, low_pct)}"
        f"<td class=\"mono\" style=\"color:var(--site-text-3)\">{escape(_cap_text(cap))}</td>"
        f"<td>{_market_select(symbol, flags.market or '')}</td>"
        f"<td>{_classifier_badges(classifiers)}</td>"
        f"<td class=\"mono\">{escape(rank)}</td>"
        f"<td>{phase_html}</td>"
        f"<td>{_intent_select(symbol, flags.intent)}</td>"
        f"<td>{_toggle(symbol, 'long', flags.long)}</td>"
        f"<td>{_toggle(symbol, 'may_buy', flags.may_buy is True or (flags.may_buy is None and flags.long and flags.intent != 'income'))}</td>"
        f"<td>{_toggle(symbol, 'enabled', enabled, green=True)}</td>"
        f"<td>{_toggle(symbol, 'csp', flags.csp)}</td>"
        f"<td>{_toggle(symbol, 'cc', flags.cc)}</td>"
        f"<td>{_toggle(symbol, 'strangle', flags.strangle)}</td>"
        f"<td class=\"pool-actions\">{_edit_symbol(symbol, name, cap, classifiers, thesis, last, change, rank, phase)}{_trade_symbol(symbol, last, account)}{_sync_symbol(symbol)}{_remove_symbol(symbol)}</td>"
        "</tr>"
    )


def _seed_universe(conn, account: str, payload: SettingsPayload, actor: str) -> dict:
    """Add the paper universe. Names already in this pool stay, in their current order."""
    from athena_settings.model import UNIVERSE_SEED

    have = {item.upper() for item in payload.watchlist}
    added = [symbol for symbol in UNIVERSE_SEED if symbol not in have]
    if not added:
        return _universe(conn, account, {}, "The pool already has the seed symbols.")
    from athena_exec.slots import symbol_market

    payload.watchlist.extend(added)
    for symbol in added:
        flags = payload.tactic_flags.get(symbol, TacticFlags())
        if not flags.market:
            payload.tactic_flags[symbol] = flags.model_copy(
                update={"market": symbol_market(symbol)}
            )
    try:
        save_settings(conn, account, payload, f"console:{actor}", f"universe seed {len(added)}")
    except ValueError as exc:
        return _universe(conn, account, {}, str(exc)) | {"status": 400}
    return _universe(conn, account, {}, f"Added {len(added)} seed symbols.")


def _post_universe(conn, account: str, form: dict, actor: str) -> dict:
    partial = (form.get("partial") or [""])[0] == "row"

    def fail(message: str) -> dict:
        if partial:
            return _pool_patch(False, message, status=400)
        return _universe(conn, account, {}, message) | {"status": 400}

    def done(message: str, removed: bool = False) -> dict:
        if not partial:
            return _universe(conn, account, {}, message)
        current = load_active(conn, account)
        html = "" if removed else _pool_row(conn, account, current, symbol)
        return _pool_patch(True, message, html=html, removed=removed, count=len(current.watchlist))

    if not account:
        return fail("No account is configured.")
    current = load_active(conn, account)
    payload = SettingsPayload.model_validate(current.model_dump())
    symbol = (form.get("symbol") or [""])[0].strip().upper()
    action = (form.get("action") or [""])[0]
    field = (form.get("field") or [""])[0]
    if action == "trade" and not symbol:
        return fail("Symbol is required.")
    if action == "trade":
        return _trade_send(account, current, actor, symbol, form)
    if action == "seed":
        return _seed_universe(conn, account, payload, actor)
    if not symbol:
        return fail("Symbol is required.")
    if action == "facts":
        return _save_pool_facts(conn, account, symbol, form)
    if action == "add":
        try:
            symbol = clean_symbol(symbol)
        except ValueError as exc:
            return fail(str(exc))
        if symbol in {item.upper() for item in payload.watchlist}:
            return fail(f"{symbol} is already in the pool.")
        payload.watchlist.append(symbol)
        kind = (form.get("market") or [""])[0].strip().lower()
        if kind not in {"us", "hk", "ca", "de"}:
            from athena_exec.slots import symbol_market

            kind = symbol_market(symbol)
        flags = payload.tactic_flags.get(symbol, TacticFlags())
        payload.tactic_flags[symbol] = flags.model_copy(update={"market": kind})
        try:
            save_settings(conn, account, payload, f"console:{actor}", f"universe add {symbol}")
        except ValueError as exc:
            return fail(str(exc))
        return done(f"Added {symbol}.")
    elif action == "remove":
        payload.watchlist = [item for item in payload.watchlist if item.upper() != symbol]
        payload.blocked_symbols = [item for item in payload.blocked_symbols if item.upper() != symbol]
        payload.tactic_flags.pop(symbol, None)
        removed = True
    elif action == "toggle" and field == "enabled":
        blocked = {item.upper() for item in payload.blocked_symbols}
        if symbol in blocked:
            payload.blocked_symbols = [item for item in payload.blocked_symbols if item.upper() != symbol]
        else:
            payload.blocked_symbols.append(symbol)
        removed = False
    elif action == "market":
        market = (form.get("market") or [""])[0].strip().lower()
        if market not in {"us", "hk", "ca", "de"}:
            return fail("Market must be US, HK, or CA.")
        flags = payload.tactic_flags.get(symbol, TacticFlags())
        payload.tactic_flags[symbol] = flags.model_copy(update={"market": market})
        removed = False
    elif action == "intent":
        intent = (form.get("intent") or [""])[0]
        if intent not in {"income", "both", "accumulate"}:
            return fail("Intent must be Income, Both, or Accumulate.")
        flags = payload.tactic_flags.get(symbol, TacticFlags())
        payload.tactic_flags[symbol] = flags.model_copy(update={"intent": intent})
        removed = False
    elif action == "toggle" and field == "may_buy":
        flags = payload.tactic_flags.get(symbol, TacticFlags())
        allowed = flags.may_buy is True or (flags.may_buy is None and flags.long and flags.intent != "income")
        payload.tactic_flags[symbol] = flags.model_copy(update={"may_buy": not allowed})
        removed = False
    elif action == "toggle" and field in {"csp", "cc", "strangle", "long"}:
        flags = payload.tactic_flags.get(symbol, TacticFlags())
        payload.tactic_flags[symbol] = flags.model_copy(update={field: not getattr(flags, field)})
        removed = False
    else:
        return fail("Unknown action")
    try:
        save_settings(conn, account, payload, f"console:{actor}", f"universe {action} {symbol}")
    except ValueError as exc:
        return fail(str(exc))
    return done(f"Saved {action} {symbol}.", removed)


def _post_risk(conn, account: str, form: dict, actor: str) -> dict:
    if not account:
        return _risk(conn, account, {}, "No account is configured.") | {"status": 400}
    current = load_active(conn, account)
    if (form.get("action") or [""])[0] == "preview":
        return _preview_thresholds(conn, current, form)
    try:
        values = (
            int((form.get("max_symbol") or ["0"])[0]),
            int((form.get("cash") or ["0"])[0]),
            int((form.get("halt") or ["0"])[0]),
            int((form.get("contracts") or ["0"])[0]),
            int((form.get("min_rv") or ["0"])[0]),
            int((form.get("min_dte") or ["0"])[0]),
        )
        margin = int((form.get("margin") or ["0"])[0])
        blackout = int((form.get("blackout") or ["0"])[0])
        position = int((form.get("position") or ["0"])[0])
        orders = int((form.get("max_orders") or ["10"])[0])
    except ValueError:
        return _risk(conn, account, {}, "Limits must be whole numbers.") | {"status": 400}
    if position < 0:
        return _risk(conn, account, {}, "Max position must be zero or more.") | {"status": 400}
    try:
        bucket_cap = _kept_int(form, "max_bucket", current.risk.max_bucket_pct_nav)
        assign_cap = _kept_int(form, "max_assign", current.risk.max_assign_pct_nav)
        cash_after = _kept_int(form, "min_cash_after", current.risk.min_cash_after_assign_pct)
        assign_delta = _kept_float(form, "assign_delta", current.risk.assign_delta)
    except ValueError:
        return _risk(conn, account, {}, "Budget limits must be numbers.") | {"status": 400}
    if not 0 <= bucket_cap <= 100 or not 0 <= assign_cap <= 100 or not 0 <= cash_after <= 100:
        return _risk(conn, account, {}, "Budget percents must be 0 to 100.") | {"status": 400}
    if not 0.01 <= assign_delta <= 0.9:
        return _risk(conn, account, {}, "Assignment delta must be 0.01 to 0.9.") | {"status": 400}
    try:
        wing_floor = _kept_int(form, "otm_floor_pct", current.risk.otm_floor_pct)
        wing_ceiling = _kept_int(form, "otm_ceiling_pct", current.risk.otm_ceiling_pct)
        band_high = _kept_int(form, "rv_band_high_pct", current.risk.rv_band_high_pct)
        band_mid = _kept_int(form, "rv_band_mid_pct", current.risk.rv_band_mid_pct)
        wing_z = _kept_float(form, "wing_z", current.risk.wing_z)
        max_spread = _kept_int(form, "max_spread_pct", current.risk.max_spread_pct)
    except ValueError:
        return _risk(conn, account, {}, "Wing limits must be numbers.") | {"status": 400}
    if not 0 <= max_spread <= 100:
        return _risk(conn, account, {}, "Max spread must be 0 to 100.") | {"status": 400}
    if not 1 <= wing_floor <= 30:
        return _risk(conn, account, {}, "OTM floor must be 1 to 30.") | {"status": 400}
    if not 0 <= wing_ceiling <= 80:
        return _risk(conn, account, {}, "OTM ceiling must be 0 to 80.") | {"status": 400}
    if wing_ceiling and wing_floor >= wing_ceiling:
        return _risk(conn, account, {}, "OTM floor must be below the ceiling.") | {"status": 400}
    if not 1 <= band_mid < band_high <= 200:
        return _risk(conn, account, {}, "RV mid band must be below the high band, and both must be 1 to 200.") | {"status": 400}
    if not 0.1 <= wing_z <= 1.5:
        return _risk(conn, account, {}, "Wing factor must be 0.1 to 1.5.") | {"status": 400}
    symbol, cash, halt, contracts, rv_floor, dte = values
    posted = {key: (form.get(key) or [""])[0] for key in set().union(*GRADE_KNOBS.values())}
    profile = matched_profile(
        (symbol, cash, halt, contracts, rv_floor, dte, position, orders, margin, blackout),
        posted,
    )
    payload = SettingsPayload.model_validate(current.model_dump())
    payload.risk = RiskLimits(
        profile=profile,  # type: ignore[arg-type]
        max_symbol_pct_nav=symbol,
        cash_reserve_pct=cash,
        daily_loss_halt_pct=halt,
        max_contracts_per_symbol=contracts,
        max_position_per_symbol=position,
        min_rv_pctl_new_short=rv_floor,
        min_dte_new=dte,
        max_short_opt_margin_pct=margin,
        earnings_blackout_days=blackout,
        max_orders_per_day=orders,
        margin_rate=current.risk.margin_rate,
        strict_conflict=_checked(form, "strict_conflict"),
        max_bucket_pct_nav=bucket_cap,
        max_assign_pct_nav=assign_cap,
        min_cash_after_assign_pct=cash_after,
        assign_delta=assign_delta,
        otm_floor_pct=wing_floor,
        otm_ceiling_pct=wing_ceiling,
        rv_band_high_pct=band_high,
        rv_band_mid_pct=band_mid,
        wing_z=wing_z,
        max_spread_pct=max_spread,
    )
    payload.privilege = current.privilege
    strategy_ranges = {
        "profit_take_pct": (1, 100),
        "ivr_high": (1, 100),
        "chain_band_pct": (1, 80),
        "screener_top_n": (1, 10),
        "dte_min": (1, 90),
        "dte_target": (1, 120),
        "dte_max": (1, 180),
    }
    try:
        strategy_numbers = {key: int((form.get(key) or [""])[0]) for key in strategy_ranges}
    except ValueError:
        return _risk(conn, account, {}, "Strategy knobs must be whole numbers.") | {"status": 400}
    for key, (low, high) in strategy_ranges.items():
        if not low <= strategy_numbers[key] <= high:
            return _risk(conn, account, {}, f"{key} must be {low} to {high}.") | {"status": 400}
    if not strategy_numbers["dte_min"] <= strategy_numbers["dte_target"] <= strategy_numbers["dte_max"]:
        return _risk(conn, account, {}, "DTE min, target, and max must stay in order.") | {"status": 400}
    float_ranges = {
        "csp_delta_lo": (0.01, 0.9),
        "csp_delta_target": (0.01, 0.9),
        "csp_delta_hi": (0.01, 0.9),
        "cc_delta_target": (0.01, 0.9),
        "cc_rail_pos": (0.5, 0.99),
        "strangle_delta_target": (0.01, 0.9),
        "iv_rv_multiple_hi": (0.5, 5),
        "iv_rv_multiple_mid": (0.5, 5),
        "iv_rv_multiple_lo": (0.5, 5),
    }
    try:
        strategy_floats = {key: float((form.get(key) or [""])[0]) for key in float_ranges}
    except ValueError:
        return _risk(conn, account, {}, "Delta and multiple knobs must be numbers.") | {"status": 400}
    for key, (low, high) in float_ranges.items():
        if not low <= strategy_floats[key] <= high:
            return _risk(conn, account, {}, f"{key} must be {low} to {high}.") | {"status": 400}
    if not strategy_floats["csp_delta_lo"] <= strategy_floats["csp_delta_target"] <= strategy_floats["csp_delta_hi"]:
        return _risk(conn, account, {}, "CSP delta low, target, and high must stay in order.") | {"status": 400}
    try:
        ivr_min_samples = _kept_int(form, "ivr_min_samples", payload.strategy.ivr_min_samples)
        rv_window = _kept_int(form, "rv_window", payload.strategy.rv_window)
        rv_high_pctl = _kept_int(form, "rv_high_pctl", payload.strategy.rv_high_pctl)
        rv_low_pctl = _kept_int(form, "rv_low_pctl", payload.strategy.rv_low_pctl)
    except ValueError:
        return _risk(conn, account, {}, "Volatility knobs must be whole numbers.") | {"status": 400}
    if not 1 <= ivr_min_samples <= 252:
        return _risk(conn, account, {}, "Min samples must be 1 to 252.") | {"status": 400}
    if not 2 <= rv_window <= 60:
        return _risk(conn, account, {}, "RV window must be 2 to 60.") | {"status": 400}
    if not 1 <= rv_low_pctl < rv_high_pctl <= 100:
        return _risk(conn, account, {}, "RV low must be below RV high, and both must be 1 to 100.") | {"status": 400}
    payload.strategy = payload.strategy.model_copy(
        update={
            "ivr_high": strategy_numbers["ivr_high"],
            "chain_band_pct": strategy_numbers["chain_band_pct"],
            "otm_floor_pct": wing_floor,
            "otm_ceiling_pct": wing_ceiling,
            "screener_top_n": strategy_numbers["screener_top_n"],
            "profit_take_pct": strategy_numbers["profit_take_pct"],
            "dte_min": strategy_numbers["dte_min"],
            "dte_target": strategy_numbers["dte_target"],
            "dte_max": strategy_numbers["dte_max"],
            "ivr_min_samples": ivr_min_samples,
            "rv_window": rv_window,
            "rv_high_pctl": rv_high_pctl,
            "rv_low_pctl": rv_low_pctl,
            **strategy_floats,
        }
    )
    payload.privilege = current.privilege
    try:
        new_id, _changes = save_settings(conn, account, payload, f"console:{actor}", settings_note(profile, current, payload))
    except ValueError as exc:
        return _risk(conn, account, {}, str(exc)) | {"status": 400}
    return _risk(conn, account, {}, f"Saved version {new_id}. Privilege stays {payload.privilege}.")


def _trigger_lines_card(current) -> str:
    """D90: operator add/remove table. Lives outside the main settings form.

    §29: icon-only delete buttons (same `btn ghost icon-btn` convention as the
    rest of the console) and a single-row add form; see _EXTRA_CSS.
    """
    def _direction(op: str) -> str:
        return "below" if op == "<" else "above"

    def _remove_label(line) -> str:
        level = format(Decimal(str(line.level)).normalize(), "f")
        return escape(f"Remove {line.symbol} {_direction(line.op)} {level}", quote=True)

    x_icon = (
        '<svg viewBox="0 0 12 12" aria-hidden="true">'
        '<path d="M3 3l6 6M9 3L3 9" fill="none" stroke="currentColor" '
        'stroke-width="1.4"/></svg>'
    )
    rows = "".join(
        "<tr>"
        f"<td>{escape(line.symbol)}</td>"
        f"<td>{escape(_direction(line.op))}</td>"
        f'<td class="mono">{escape(format(Decimal(str(line.level)).normalize(), "f"))}</td>'
        "<td>"
        '<form method="post" action="/settings" class="trigger-remove">'
        '<input type="hidden" name="action" value="trigger_remove">'
        f'<input type="hidden" name="trigger_index" value="{index}">'
        f'<button class="btn ghost icon-btn trigger-x" type="submit" '
        f'aria-label="{_remove_label(line)}" title="Remove line">{x_icon}</button>'
        "</form>"
        "</td></tr>"
        for index, line in enumerate(current.trigger_lines)
    )
    if not rows:
        rows = '<tr><td colspan="4">No trigger lines yet.</td></tr>'
    return (
        '<div class="card"><h2>Trigger lines</h2>'
        '<p class="card-lead">Operator price lines. A crossed line opens a red Guardian '
        'alert with a 5-minute nag and an inline Resolve. Only symbols with stored '
        'market data can fire (D84).</p>'
        '<table class="data"><thead><tr><th>Symbol</th><th>When price is</th>'
        f'<th>Level</th><th></th></tr></thead><tbody>{rows}</tbody></table>'
        '<form method="post" action="/settings" class="trigger-add">'
        '<input type="hidden" name="action" value="trigger_add">'
        '<input class="input" name="trigger_symbol" placeholder="NVDA" required>'
        '<select class="input" name="trigger_op">'
        '<option value="&lt;">below</option><option value="&gt;">above</option></select>'
        '<input class="input" name="trigger_level" type="number" min="0" step="any" '
        'placeholder="118" required>'
        '<button class="btn" type="submit">Add line</button>'
        "</form></div>"
    )


def _vix_card(conn, account: str) -> str:
    """D111: automatic data-only history plus an on-demand catch-up button.

    The four series live in ``SettingsPayload.data_symbols``, isolated from the
    tradable watchlist. This card remains outside the main settings form.

    §28: the three derived states are card-level conclusions, not per-series
    values, so they live in a compact right-aligned block below the table —
    English-only, matching the rest of /settings.
    """
    from athena_marketdata import vixfeed

    levels: dict = {}
    series: list = []
    try:
        levels = vixfeed.latest_levels(conn)
        series = vixfeed.vix_closes(conn, "VIX", vixfeed.SLOPE_WINDOW)
    except Exception as exc:  # noqa: BLE001 - /settings must render without R7
        log.info("vix card skipped: %s", exc.__class__.__name__)

    def cell(value) -> str:
        if value is None:
            return '<span class="tag amber">unknown</span>'
        return f'<span class="mono">{escape(str(value))}</span>'

    rows = "".join(
        f"<tr><td>{escape(symbol)}</td><td>{cell(levels.get(symbol))}</td></tr>"
        for symbol in vixfeed.VIX_SYMBOLS
    )
    slope = vixfeed.slope_state(series)
    term = vixfeed.term_state(levels)
    state = vixfeed.vix_state(series)
    stamp = ""
    if series:
        stamp = f"Newest close {series[-1][0]} · {len(series)} sessions stored."
    stamp_note = f'<p class="slot-note">{escape(stamp)}</p>' if stamp else ""
    derived = (
        '<div class="vix-derived-wrap">'
        '<p class="slot-note">Derived from the closes above</p>'
        '<dl class="vix-derived">'
        f"<dt>State</dt><dd>{cell(state)}</dd>"
        f"<dt>Slope</dt><dd>{cell(slope)}</dd>"
        f"<dt>Term</dt><dd>{cell(term)}</dd>"
        "</dl></div>"
    )
    return (
        '<div class="card"><h2>VIX data</h2>'
        '<p class="card-lead">VIX and its term structure use read-only IB daily history. '
        "History syncs automatically at engine start; this button runs the same path on "
        "demand. New rows use source <code>ib-daily</code>; legacy <code>ib-vix</code> "
        "rows remain a fallback. Run C reads the latest completed closes at 12:30 ET.</p>"
        '<table class="data"><thead><tr><th>Series</th><th>Latest close</th>'
        f"</tr></thead><tbody>{rows}</tbody></table>"
        '<div class="vix-foot">'
        '<div class="vix-foot-main">'
        f"{stamp_note}"
        '<form method="post" action="/settings">'
        '<input type="hidden" name="action" value="sync_vix">'
        '<button class="btn" type="submit">Sync VIX Data</button>'
        "</form></div>"
        f"{derived}"
        "</div></div>"
    )


def _post_sync_vix(conn, account: str) -> dict:
    """Spawn the D111 history catch-up and answer without blocking the request."""
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        return _settings(
            conn, account, {}, "DATABASE_URL is not set, so VIX cannot be synced."
        ) | {"status": 400}
    threading.Thread(
        target=_sync_vix, args=(database_url,), daemon=True, name="vix-sync"
    ).start()
    return _settings(
        conn, account, {},
        "VIX sync started. Give it a minute, then refresh.",
    )


_VIX_SYNC_LOCK = threading.Lock()


def _sync_vix(database_url: str) -> None:
    """D111: manual catch-up through the same read-only IB history path."""
    if not _VIX_SYNC_LOCK.acquire(blocking=False):
        log.info("vix sync skipped: already running")
        return
    try:
        import asyncio

        try:
            asyncio.get_event_loop()
        except RuntimeError:
            asyncio.set_event_loop(asyncio.new_event_loop())
        from athena_exec.broker import IbBroker
        from athena_exec.clients import client_id
        from athena_orchestrator.backfill import _stored_or_pull, configured_data_symbols
        from athena_orchestrator.tasks import _IB_LOCK
        from athena_store import connect as store_connect

        symbols = configured_data_symbols(database_url)
        if not symbols:
            log.info("vix sync skipped: no data symbols configured")
            return
        host = os.environ.get("IB_GATEWAY_HOST", "127.0.0.1")
        port = int(os.environ.get("IB_GATEWAY_PORT", "4002"))
        broker = IbBroker()
        with _IB_LOCK:
            if not broker.connect(host, port, client_id("probe"), True):
                log.info("vix sync skipped: gateway down")
                return
            completed = 0
            try:
                with store_connect(database_url) as conn:
                    for symbol in symbols:
                        try:
                            count, mode = _stored_or_pull(conn, broker, symbol)
                        except Exception as exc:  # noqa: BLE001 - isolate one contract
                            conn.rollback()
                            log.info("vix sync %s failed: %s", symbol, exc.__class__.__name__)
                            continue
                        conn.commit()
                        completed += 1
                        log.info("vix sync symbol=%s bars=%s mode=%s", symbol, count, mode)
            finally:
                broker.disconnect()
        log.info("vix sync completed %s/%s series", completed, len(symbols))
    finally:
        _VIX_SYNC_LOCK.release()


def _post_trigger_line(conn, account: str, payload, form: dict, actor: str, action: str) -> dict:
    """D90: add/remove one line via save_settings(), so settings_audits records it."""
    def fail(message: str) -> dict:
        return _settings(conn, account, {}, message) | {"status": 400}

    lines = list(payload.trigger_lines)
    if action == "trigger_remove":
        try:
            index = int((form.get("trigger_index") or [""])[0])
        except ValueError:
            return fail("That line could not be found.")
        if not 0 <= index < len(lines):
            return fail("That line could not be found.")
        removed = lines.pop(index)
        note = f"trigger remove {removed.symbol} {removed.op} {removed.level}"
    else:
        try:
            symbol = clean_symbol((form.get("trigger_symbol") or [""])[0])
            op = (form.get("trigger_op") or [""])[0].strip()
            level = float((form.get("trigger_level") or [""])[0].strip())
            line = TriggerLine(symbol=symbol, op=op, level=level)
        except ValueError:
            return fail("Use a ticker, a direction (below/above) and a positive level.")
        if any(item.symbol == line.symbol and item.op == line.op
               and Decimal(str(item.level)) == Decimal(str(line.level)) for item in lines):
            return fail("That line is already configured.")
        lines.append(line)
        note = f"trigger add {line.symbol} {line.op} {line.level}"
    payload.trigger_lines = lines
    return _save_live(conn, account, payload, actor, note)


def _post_settings(conn, account: str, form: dict, actor: str) -> dict:
    if not account:
        return _settings(conn, account, {}, "No account is configured.") | {"status": 400}
    current = load_active(conn, account)
    payload = SettingsPayload.model_validate(current.model_dump())
    action = (form.get("action") or [""])[0]
    # D90: a trigger-only form must not be asked for the dozen numeric
    # knobs that the main settings form posts. Handle it early.
    if action in {"trigger_add", "trigger_remove"}:
        return _post_trigger_line(conn, account, payload, form, actor, action)
    # D102/D108: a manual, on-demand VIX pull. Same reason as D90 above — this
    # form posts one button, not the dozen numeric knobs, so it must short-circuit
    # before the knob validation below. It writes market_bars, not settings.
    if action == "sync_vix":
        return _post_sync_vix(conn, account)
    if action == "link":
        from athena_bots.telegram import issue_link_code

        code, expires = issue_link_code()
        runtime.link_code = code
        runtime.link_expires_at = expires
        return _settings(conn, account, {}, "Open the Telegram link within 10 minutes.")
    if action == "unlink":
        payload.notify = payload.notify.model_copy(update={"telegram_user_ids": ""})
        return _save_live(conn, account, payload, actor, "unlinked telegram")
    if action in {"clear-deepseek", "clear-credential"}:
        field = CREDENTIAL_FIELD.get(normalize_provider((form.get("ai_provider") or [payload.ai.provider])[0]))
        if field:
            payload.ai = payload.ai.model_copy(update={field: ""})
        return _save_live(conn, account, payload, actor, "cleared credential token")
    if action == "clear-itick":
        payload.itick = payload.itick.model_copy(update={"api_key": ""})
        return _save_live(conn, account, payload, actor, "cleared itick token")
    if action == "clear-bot":
        payload.notify = payload.notify.model_copy(update={"bot_token": ""})
        return _save_live(conn, account, payload, actor, "cleared bot token")
    if action == "generate-api-key":
        payload.developer = payload.developer.model_copy(update={"api_key": secrets.token_urlsafe(24)})
        return _save_live(conn, account, payload, actor, "generated api key")
    if action == "clear-api-key":
        payload.developer = payload.developer.model_copy(update={"api_key": ""})
        return _save_live(conn, account, payload, actor, "cleared api key")
    ranges = {
        "wash_min_negative": (1, 20),
        "wash_window_days": (1, 14),
        "poll_seconds": (15, 600),
        "draft_ttl": (15, 240),
        "cycle_minutes": (1, 60),
        "advisor_relief": (0, 80),
    }
    try:
        numbers = {key: int((form.get(key) or [""])[0]) for key in ranges}
    except ValueError:
        return _settings(conn, account, {}, "Knobs must be whole numbers.") | {"status": 400}
    for key, (low, high) in ranges.items():
        if not low <= numbers[key] <= high:
            return _settings(conn, account, {}, f"{key} must be {low} to {high}.") | {"status": 400}
    posted_currency = (form.get("global_currency") or [""])[0].strip().upper()
    if posted_currency not in CURRENCIES:
        return _settings(conn, account, {}, "Choose a currency from the list.") | {"status": 400}
    url = (form.get("itick_url") or [""])[0].strip()
    model = (form.get("model") or [""])[0].strip()
    if not url.startswith("http"):
        return _settings(conn, account, {}, "iTick URL must start with http.") | {"status": 400}
    if not model or any(char in model for char in "\n\r "):
        return _settings(conn, account, {}, "Model name is required.") | {"status": 400}
    itick_update = {"base_url": url}
    posted_key = (form.get("itick_key") or [""])[0].strip()
    if posted_key and "•" not in posted_key:
        itick_update["api_key"] = posted_key
    notify_update = {
        "draft_ttl_minutes": numbers["draft_ttl"],
        "bot_username": (form.get("bot_username") or [""])[0].strip().lstrip("@"),
    }
    posted_bot = (form.get("bot_token") or [""])[0].strip()
    if posted_bot:
        notify_update["bot_token"] = posted_bot
    provider = normalize_provider((form.get("ai_provider") or ["DSH"])[0])
    if provider not in MODELS:
        return _settings(conn, account, {}, "Choose a provider from the list.") | {"status": 400}
    if model not in MODELS[provider]:
        model = MODELS[provider][0]
    payload.itick = payload.itick.model_copy(update=itick_update)
    ai_update = {"model": model, "provider": provider}
    field = CREDENTIAL_FIELD.get(provider)
    if field and "credential_token" in form:
        posted_token = (form.get("credential_token") or [""])[0].strip()
        if "•" not in posted_token:
            ai_update[field] = posted_token
    payload.ai = payload.ai.model_copy(update=ai_update)
    payload.news = payload.news.model_copy(
        update={
            "yahoo": _checked(form, "yahoo"),
            "finviz": _checked(form, "finviz"),
            "fed_calendar": _checked(form, "fed_calendar"),
            "msn": _checked(form, "msn"),
            "manual_forward": _checked(form, "manual_forward"),
            "poll_seconds": numbers["poll_seconds"],
            "wash_min_negative": numbers["wash_min_negative"],
            "wash_window_days": numbers["wash_window_days"],
        }
    )
    payload.notify = payload.notify.model_copy(update=notify_update)
    advisor_update, advisor_error = _posted_advisor(form, numbers["advisor_relief"])
    if advisor_error:
        return _settings(conn, account, {}, advisor_error) | {"status": 400}
    payload.advisor = payload.advisor.model_copy(update=advisor_update)
    raw_lines = (form.get("concurrent_subscriptions") or [""])[0].strip()
    if raw_lines:
        try:
            lines = int(raw_lines)
        except ValueError:
            return _settings(conn, account, {}, "Concurrent subscriptions must be a whole number.") | {"status": 400}
        if not 1 <= lines <= 50:
            return _settings(conn, account, {}, "Concurrent subscriptions must be 1 to 50.") | {"status": 400}
        payload.ib = payload.ib.model_copy(update={"concurrent_subscriptions": lines})
    payload.global_currency = posted_currency
    payload.cycle_minutes = numbers["cycle_minutes"]
    payload.privilege = current.privilege
    payload.sim_symbols = sim_targets(
        form.get("sim_symbol", []),
        current.watchlist,
        current.sim_symbols,
    )
    return _save_live(conn, account, payload, actor, "saved settings")


def _market_select(symbol: str, market: str) -> str:
    from athena_exec.slots import symbol_market

    chosen = symbol_market(symbol, market)
    options = []
    for value, label in (("us", "US"), ("hk", "HK"), ("ca", "CA"), ("de", "DE")):
        selected = " selected" if chosen == value else ""
        options.append(f'<option value="{value}"{selected}>{label}</option>')
    return (
        '<form method="post" action="/universe">'
        f'<input type="hidden" name="symbol" value="{escape(symbol, quote=True)}">'
        '<input type="hidden" name="action" value="market">'
        f'<select class="input intent" name="market" aria-label="Market for {escape(symbol, quote=True)}">'
        f'{"".join(options)}</select></form>'
    )


def _intent_select(symbol: str, intent: str) -> str:
    options = []
    for value, label in (("income", "Income"), ("both", "Both"), ("accumulate", "Accumulate")):
        selected = " selected" if intent == value else ""
        options.append(f'<option value="{value}"{selected}>{label}</option>')
    return (
        '<form method="post" action="/universe">'
        f'<input type="hidden" name="symbol" value="{escape(symbol, quote=True)}">'
        '<input type="hidden" name="action" value="intent">'
        f'<select class="input intent" name="intent" aria-label="Intent for {escape(symbol, quote=True)}">'
        f'{"".join(options)}</select></form>'
    )


_PAGE = 50
_REFRESH = (
    '<button class="btn ghost icon-btn" type="button" data-cmd="refresh-list" aria-label="Refresh">'
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'
    '<path d="M21 12a9 9 0 1 1-2.6-6.3"/><path d="M21 3v6h-6"/></svg></button>'
)


def _offset(query: dict) -> int:
    raw = (query.get("offset") or ["0"])[0]
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


def _wants_rows(query: dict) -> bool:
    return (query.get("partial") or [""])[0] == "rows"


def _window(items: list, offset: int) -> tuple[list, bool, int]:
    chunk = items[offset:offset + _PAGE]
    return chunk, offset + _PAGE < len(items), offset + len(chunk)


def _fragment(html: str, more: bool, nxt: int) -> dict:
    return {
        "status": 200,
        "kind": "json",
        "body": json.dumps({"html": html, "more": more, "next": nxt}),
        "title": "",
        "lead": "",
        "chips": [],
    }


def _feed(path: str, nxt: int, more: bool, inner: str, box_id: str = "", query: str = "") -> str:
    flag = "1" if more else "0"
    ident = f' id="{escape(box_id, quote=True)}"' if box_id else ""
    extra = f' data-query="{escape(query, quote=True)}"' if query else ""
    return (
        f'<div class="scroll-y"{ident} data-feed="{escape(path, quote=True)}" '
        f'data-offset="{nxt}" data-more="{flag}"{extra}>{inner}</div>'
    )


def _html(title: str, lead: str, body: str, chips: list[tuple[str, str]], actions: str = "") -> dict:
    return {"status": 200, "kind": "html", "title": title, "lead": lead, "body": body, "chips": chips, "actions": actions}


def _account() -> str:
    return current_view()


def _minutes_left(created: datetime, ttl: int) -> int:
    elapsed = (datetime.now(created.tzinfo or UTC) - created).total_seconds() / 60
    return max(0, int(ttl - elapsed))


def _symbol_tags(conn, account: str, symbol: str) -> list[str]:
    row = conn.execute(
        "SELECT tags FROM symbol_phases WHERE account_id = %s AND symbol = %s",
        (account, symbol),
    ).fetchone()
    if row is None or not row[0]:
        return []
    return [part for part in row[0].split(",") if part and part not in {"P1", "P2", "P3", "P4", "P5"}]


def _live_link(conn, draft_id: str) -> str:
    row = conn.execute(
        """
        SELECT token FROM control_links
        WHERE draft_id = %s AND used_at IS NULL AND expires_at > now()
        ORDER BY expires_at DESC
        LIMIT 1
        """,
        (draft_id,),
    ).fetchone()
    if row is None:
        return ""
    return control_page_url(row[0])


def _nearest_offset(conn, symbols: list[str], settings: SettingsPayload) -> int | None:
    """S0c: phases.calendar_offset retired; same pure query, local to the page."""
    today = datetime.now(HKT).date()
    found = []
    for symbol in symbols:
        rows = conn.execute(
            """
            SELECT event_date FROM calendar_marks
            WHERE (kind = 'EARNINGS' AND symbol = %s) OR (kind = 'FED' AND symbol = '')
            """,
            (symbol,),
        ).fetchall()
        for (event_day,) in rows:
            offset = (today - event_day).days
            if settings.strategy.p1_from <= offset <= settings.strategy.p5_to:
                found.append(offset)
    if not found:
        return None
    return min(found, key=lambda days: (abs(days), days))


def _phase_row(conn, account: str, symbol: str) -> tuple[str, str, str]:
    if not account:
        return "", "", ""
    row = conn.execute(
        "SELECT phase, tags, tactic FROM symbol_phases WHERE account_id = %s AND symbol = %s",
        (account, symbol),
    ).fetchone()
    if row is None:
        return "", "", ""
    return row[0], row[1] or "", row[2] or ""


def _rank_text(conn, symbol: str, minimum: int) -> str:
    """S0c: iv.py retired; the rank column shows a dash."""
    del conn, symbol, minimum
    return DASH


def _weekly_negatives(conn, below: float) -> list[int]:
    rows = conn.execute(
        news_read.render("""
        SELECT date_trunc('week', ts) AS week, count(*)
        FROM news_events
        WHERE sentiment < %s AND dismissed = false AND ts >= now() - interval '12 weeks'
        GROUP BY week
        ORDER BY week
        """),
        (below,),
    ).fetchall()
    counts = {row[0].date(): row[1] for row in rows}
    today = datetime.now(UTC).date()
    monday = today - timedelta(days=today.weekday())
    weeks = []
    for index in range(11, -1, -1):
        week = monday - timedelta(weeks=index)
        weeks.append(int(counts.get(week, 0)))
    return weeks


def _source_counts(conn) -> list[tuple[str, int]]:
    rows = conn.execute(
        news_read.render("""
        SELECT source, count(*) FROM news_events
        WHERE dismissed = false
        GROUP BY source
        ORDER BY count(*) DESC, source
        """)
    ).fetchall()
    if not rows:
        return [("none", 0)]
    return [(row[0], row[1]) for row in rows]


def _sentiment_parts(value) -> tuple[str, str]:
    if value is None:
        return "", DASH
    score = Decimal(value)
    if score < 0:
        return "chg-down", f"−{abs(score):.2f}"
    if score > 0:
        return "chg-up", f"+{score:.2f}"
    return "", "0.00"


def _type_badge(event_type: str) -> str:
    code = (event_type or "GENERIC").upper()
    badge = NEWS_TYPE_BADGE.get(code, "")
    meaning = NEWS_TYPE_MEANING.get(code, "Outside the news type glossary.")
    klass = f"tag {badge}".strip()
    return f'<span class="{klass}" title="{escape(meaning, quote=True)}">{escape(code)}</span>'


def _news_table(rows: str) -> str:
    return (
        "<table class=\"data\"><thead><tr>"
        "<th>When</th><th>Symbol</th><th>Source</th><th>Type</th><th>Sentiment</th><th>Headline</th><th></th>"
        f"</tr></thead><tbody>{rows}</tbody></table>"
    )


def _news_rows(conn, offset: int) -> tuple[str, bool, int]:
    rows = conn.execute(
        news_read.render("""
        SELECT fingerprint, ts, symbol, source, event_type, sentiment, title, dismissed
        FROM news_events
        ORDER BY ts DESC
        LIMIT %s OFFSET %s
        """),
        (_PAGE + 1, offset),
    ).fetchall()
    more = len(rows) > _PAGE
    shown = rows[:_PAGE]
    body = []
    for fingerprint, ts, symbol, source, event_type, sentiment, title, dismissed in shown:
        action = "Excluded" if dismissed else (
            '<form method="post" action="/news">'
            f'<input type="hidden" name="fingerprint" value="{escape(fingerprint, quote=True)}">'
            '<input type="hidden" name="action" value="dismiss">'
            '<button class="btn ghost" type="submit">False alarm</button></form>'
        )
        tone, score = _sentiment_parts(sentiment)
        body.append(
            "<tr>"
            f"<td class=\"mono news-when\">{escape(_stamp(ts))}</td>"
            f"<td>{escape(symbol)}</td>"
            f"<td><span class=\"tag\">{escape(source)}</span></td>"
            f"<td>{_type_badge(event_type)}</td>"
            f"<td class=\"mono {tone}\">{escape(score)}</td>"
            f"<td class=\"news-title\">{escape(title)}</td>"
            f"<td>{action}</td></tr>"
        )
    inner = "".join(body)
    if not inner and offset == 0:
        inner = "<tr><td colspan=\"7\">No headline is stored.</td></tr>"
    return inner, more, offset + len(shown)


_SIM_IDLE = """<svg viewBox="0 0 96 96" fill="none" aria-hidden="true">
<path d="M58 18a26 26 0 1 0 6 51 18 18 0 1 1-6-51z" fill="#8eb0f5"/>
<circle cx="24" cy="28" r="1.5" fill="#6b96f2"/>
<circle cx="18" cy="40" r="1" fill="#6b96f2" opacity=".65"/>
<path d="M72 26h8M76 22v8" stroke="#e7eefc" stroke-width="1.4" stroke-linecap="round"/>
<path d="M28 58h9l-9 8h9" stroke="#9aa6b2" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M42 48h7l-7 6h7" stroke="#b7c2d0" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M54 40h5l-5 5h5" stroke="#d5dee8" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M16 80h64" stroke="#2a3340" stroke-width="1.5" stroke-linecap="round"/>
<path d="M46 72v16M41 76h10M41 84h10" stroke="#7d8794" stroke-width="1.4" stroke-linecap="round"/>
</svg>"""


def _replaying(conn, account: str) -> bool:
    if not account:
        return False
    found = conn.execute(
        """
        SELECT 1 FROM sim_runs
        WHERE account_id = %s AND status IN ('downloading', 'active', 'halted')
        LIMIT 1
        """,
        (account,),
    ).fetchone()
    return found is not None


def _change_sort_value(change: str) -> str:
    """Numeric 1D% for client sort. Empty when the cell is a dash."""
    text = (change or "").strip()
    if not text or text == DASH:
        return ""
    if text.endswith("%"):
        text = text[:-1]
    text = text.lstrip("+")
    try:
        return format(Decimal(text), "f")
    except Exception:
        return ""


def _closes(conn, symbol: str) -> tuple[str, str, str]:
    """S0c: replay closes retired with simbars.py; live quotes only."""
    from athena_marketdata.pricing import quote_pair

    last, previous = quote_pair(conn, symbol)
    if last is None:
        return DASH, DASH, ""
    if previous is None or previous == 0:
        return f"{last:.2f}", DASH, ""
    change = (last - previous) / previous * Decimal(100)
    tone = "chg-up" if change > 0 else "chg-down" if change < 0 else ""
    return f"{last:.2f}", f"{change:+.2f}%", tone


def _pool_profile(conn, account: str, symbol: str) -> tuple[str, Decimal | None, str, str]:
    del account
    fact = conn.execute(
        "SELECT name, market_cap, classifiers, thesis FROM symbol_facts WHERE symbol = %s",
        (symbol,),
    ).fetchone()
    if fact is None:
        return "", None, "", ""
    name = fact[0] or ""
    cap = fact[1]
    classifiers = fact[2] or ""
    thesis = fact[3] or ""
    return name, cap, classifiers, thesis


def _save_pool_facts(conn, account: str, symbol: str, form: dict) -> dict:
    partial = (form.get("partial") or [""])[0] == "row"
    name = " ".join((form.get("name") or [""])[0].split())[:80]
    thesis = " ".join((form.get("thesis") or [""])[0].split())[:240]
    classifiers = clean_classifiers((form.get("classifiers") or [""])[0])
    try:
        cap = _parse_cap((form.get("market_cap") or [""])[0])
    except ValueError:
        message = "Market cap needs a number, such as 5.31T or 188.2B."
        if partial:
            return _pool_patch(False, message, status=400)
        return _universe(conn, account, {}, message) | {"status": 400}
    conn.execute(
        """
        INSERT INTO symbol_facts (symbol, name, market_cap, classifiers, thesis)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (symbol) DO UPDATE
        SET name = EXCLUDED.name,
            market_cap = EXCLUDED.market_cap,
            classifiers = EXCLUDED.classifiers,
            thesis = EXCLUDED.thesis,
            updated_at = now()
        """,
        (symbol, name, cap, classifiers, thesis),
    )
    conn.execute(
        """
        INSERT INTO symbol_phases (account_id, symbol, phase, tags, tactic, classifiers, thesis)
        VALUES (%s, %s, 'P1', '', 'HOLD', %s, %s)
        ON CONFLICT (account_id, symbol) DO UPDATE
        SET classifiers = EXCLUDED.classifiers, thesis = EXCLUDED.thesis, updated_at = now()
        """,
        (account, symbol, classifiers, thesis),
    )
    conn.execute(
        """
        UPDATE symbol_phases
        SET classifiers = %s, thesis = %s, updated_at = now()
        WHERE symbol = %s AND account_id <> %s
        """,
        (classifiers, thesis, symbol, account),
    )
    conn.commit()
    message = f"Saved {symbol}."
    if partial:
        current = load_active(conn, account)
        return _pool_patch(
            True,
            message,
            html=_pool_row(conn, account, current, symbol),
            count=len(current.watchlist),
        )
    return _universe(conn, account, {}, message)


def _sync_symbol(symbol: str) -> str:
    return (
        '<button class="btn ghost" type="button" data-cmd="sync-symbol" '
        f'data-symbol="{escape(symbol, quote=True)}" style="padding:4px 10px;font-size:11px">Sync</button>'
    )


def _remove_symbol(symbol: str) -> str:
    return (
        '<form method="post" action="/universe" style="display:inline"'
        f' data-confirm="Remove {escape(symbol, quote=True)} from the pool?">'
        f'<input type="hidden" name="symbol" value="{escape(symbol, quote=True)}">'
        '<input type="hidden" name="action" value="remove">'
        '<button class="btn ghost" type="submit" style="padding:4px 10px;font-size:11px">Remove</button>'
        "</form>"
    )


def _classifier_badges(raw: str) -> str:
    parts = [part for part in (raw or "").split(",") if part]
    if not parts:
        return DASH
    badges = []
    for part in parts:
        tone = CLASSIFIER_BADGE.get(part, "")
        meaning = CLASSIFIER_MEANING.get(part, "")
        title = f' title="{escape(meaning, quote=True)}"' if meaning else ""
        badges.append(f'<span class="tag {tone}"{title}>{escape(part)}</span>')
    return "".join(badges)


def _parse_cap(raw: str) -> Decimal | None:
    text = raw.strip().replace(",", "").replace("$", "")
    if not text:
        return None
    scales = {"K": Decimal("1e3"), "M": Decimal("1e6"), "B": Decimal("1e9"), "T": Decimal("1e12")}
    suffix = text[-1].upper()
    if suffix in scales:
        return Decimal(text[:-1]) * scales[suffix]
    return Decimal(text)


def _cap_text(value) -> str:
    if value is None:
        return DASH
    amount = Decimal(value)
    for unit, scale in (("T", Decimal("1e12")), ("B", Decimal("1e9")), ("M", Decimal("1e6"))):
        if abs(amount) >= scale:
            shown = f"{amount / scale:.2f}".rstrip("0").rstrip(".")
            return f"{shown}{unit}"
    return f"{amount:,.0f}"


def _trade_symbol(symbol: str, price: str, account: str) -> str:
    return (
        '<button class="btn ghost" type="button" data-cmd="trade-symbol" style="padding:4px 10px;font-size:11px"'
        f' data-symbol="{escape(symbol, quote=True)}"'
        f' data-price="{escape(price, quote=True)}"'
        f' data-account="{escape(account, quote=True)}">Trade</button>'
    )


def _trade_send(account: str, settings, actor: str, symbol: str, form: dict) -> dict:
    from athena_orchestrator.tasks import begin_trade, trade_tif
    from athena_strategy.pool import clean_symbol

    if symbol not in {item.upper() for item in settings.watchlist}:
        return _pool_patch(False, f"{symbol} is not in this universe.", status=400)
    try:
        symbol = clean_symbol(symbol)
        quantity = int((form.get("quantity") or ["0"])[0])
        side = (form.get("side") or [""])[0].strip().upper()
        order_type = (form.get("order") or [""])[0].strip().upper()
        limit_price = _posted_price(form, "limit")
        stop_price = _posted_price(form, "stop")
        task = begin_trade(
            os.environ.get("DATABASE_URL", "").strip(),
            account,
            actor,
            symbol,
            side,
            quantity,
            order_type,
            limit_price,
            stop_price,
            trade_tif((form.get("tif") or ["GTC"])[0]),
        )
    except (ValueError, InvalidOperation) as exc:
        return _pool_patch(False, str(exc) or "The order was not sent.", status=400)
    body = {"ok": True, "message": "Sending to IB", "task": task}
    return {"status": 200, "kind": "json", "body": json.dumps(body), "title": "", "lead": "", "chips": []}


def _posted_price(form: dict, name: str) -> Decimal | None:
    raw = (form.get(name) or [""])[0].strip()
    if not raw:
        return None
    return Decimal(raw)


def _edit_symbol(symbol: str, name: str, cap, classifiers: str, thesis: str, price: str, change: str, rank: str, phase: str) -> str:
    cap_text = "" if cap is None else _cap_text(cap)
    return (
        '<button class="btn ghost" type="button" data-cmd="edit-symbol" style="padding:4px 10px;font-size:11px"'
        f' data-symbol="{escape(symbol, quote=True)}"'
        f' data-name="{escape(name, quote=True)}"'
        f' data-cap="{escape(cap_text, quote=True)}"'
        f' data-classifiers="{escape(classifiers, quote=True)}"'
        f' data-thesis="{escape(thesis, quote=True)}"'
        f' data-price="{escape(price, quote=True)}"'
        f' data-change="{escape(change, quote=True)}"'
        f' data-ivr="{escape(rank, quote=True)}"'
        f' data-phase="{escape(phase or DASH, quote=True)}">Edit</button>'
    )


def _toggle(symbol: str, field: str, on: bool, green: bool = False) -> str:
    state = " on" if on else ""
    tone = " green" if green else ""
    label = {"enabled": "Enabled", "long": "Long", "may_buy": "May buy"}.get(field, field.upper())
    return (
        '<form method="post" action="/universe" style="display:inline">'
        f'<input type="hidden" name="symbol" value="{escape(symbol, quote=True)}">'
        '<input type="hidden" name="action" value="toggle">'
        f'<input type="hidden" name="field" value="{field}">'
        f'<button class="pool-tgl{tone}{state}" type="submit" aria-label="{escape(label, quote=True)}"></button>'
        "</form>"
    )


def _history_choice(query: dict) -> tuple[str, str]:
    status = (query.get("status") or ["all"])[0]
    if status not in {key for key, _label in HISTORY_STATUSES if key != "all"}:
        status = "all"
    needle = (query.get("q") or [""])[0].strip()[:80]
    return status, needle


def _history_query(status: str, needle: str) -> str:
    parts = []
    if status != "all":
        parts.append(f"status={quote(status)}")
    if needle:
        parts.append(f"q={quote(needle)}")
    return "&".join(parts)


def _history_filters(status: str, needle: str) -> str:
    marks = "".join(
        f'<button type="button" data-status="{key}"{" class=\"on\"" if key == status else ""}>{label}</button>'
        for key, label in HISTORY_STATUSES
    )
    return (
        '<div class="filters" id="history-filters">'
        f'<input class="input" id="history-keyword" type="search" placeholder="Symbol or reason" '
        f'value="{escape(needle, quote=True)}" autocomplete="off" spellcheck="false">'
        f"{marks}</div>"
    )


def _history_empty(everything: list, status: str, needle: str) -> str:
    if not everything and status == "all" and not needle:
        text = "No fills, approvals, or blocks yet."
    else:
        text = "No fills, approvals, or blocks for this filter."
    return f'<tr><td colspan="7">{text}</td></tr>'


def _history_rows(conn, account: str) -> list[dict]:
    if not account:
        return []
    replay = _replaying(conn, account)
    fills = conn.execute(
        """
        SELECT f.created_at, f.symbol, f.tactic, COALESCE(d.phase, ''), f.draft_id,
               f.price, f.contracts, COALESCE(NULLIF(f.side, ''), o.action, ''),
               COALESCE(
                   NULLIF(o.multiplier, ''),
                   CASE WHEN COALESCE(NULLIF(f.sec_type, ''), 'STK') = 'OPT' THEN '100' ELSE '1' END
               ),
               COALESCE(a.actor, ''), COALESCE(a.reason, ''), COALESCE(d.reason, ''),
               f.commission, COALESCE(f.commission_currency, ''), COALESCE(f.exec_id, ''),
               COALESCE(NULLIF(f.sec_type, ''), 'STK')
        FROM fills f
        LEFT JOIN drafts d ON d.id = f.draft_id
        LEFT JOIN LATERAL (
            SELECT action, multiplier FROM orders
            WHERE draft_id = f.draft_id AND account_id = f.account_id
            ORDER BY id
            LIMIT 1
        ) o ON true
        LEFT JOIN LATERAL (
            SELECT actor, reason FROM approvals
            WHERE draft_id = f.draft_id AND account_id = f.account_id AND decision = 'approve'
            ORDER BY id DESC
            LIMIT 1
        ) a ON true
        WHERE f.account_id = %s AND (f.simulated = false OR %s)
        """,
        (account, replay),
    ).fetchall()
    filled_drafts = set()
    rows = []
    for (
        created, symbol, tactic, phase, draft_id, price, contracts, action, multiplier,
        actor, approval_reason, draft_reason, commission, commission_ccy, exec_id, sec_type,
    ) in fills:
        if draft_id:
            filled_drafts.add(draft_id)
        rows.append(
            _history_item(
                created,
                symbol,
                tactic,
                phase,
                "filled",
                _fill_cash(price, contracts, action, multiplier, sec_type or "STK"),
                actor,
                approval_reason or draft_reason,
                side=action or "",
                qty=contracts,
                price=price,
                multiplier=_fill_multiplier(multiplier, sec_type or "STK"),
                commission=commission,
                commission_currency=commission_ccy or "",
                exec_id=exec_id or "",
                sec_type=sec_type or "STK",
                draft_id=draft_id or "",
            )
        )
    approvals = conn.execute(
        """
        SELECT a.created_at, d.symbol, d.tactic, d.phase, a.draft_id, a.decision, a.actor, a.reason, d.reason
        FROM approvals a
        JOIN drafts d ON d.id = a.draft_id
        WHERE a.account_id = %s
        """,
        (account,),
    ).fetchall()
    for created, symbol, tactic, phase, draft_id, decision, actor, reason, draft_reason in approvals:
        if decision == "approve" and draft_id in filled_drafts:
            continue
        if decision not in {"approve", "reject"}:
            continue
        rows.append(
            _history_item(
                created,
                symbol,
                tactic,
                phase,
                "rejected" if decision == "reject" else "approved",
                None,
                actor,
                reason or draft_reason,
                draft_id=draft_id or "",
            )
        )
    blocked = conn.execute(
        """
        SELECT d.created_at, d.symbol, d.tactic, COALESCE(d.phase, ''), d.id, d.contracts,
               COALESCE(d.reason, ''), COALESCE(d.limit_price::text, ''),
               COALESCE(d.put_strike::text, ''), COALESCE(d.call_strike::text, ''),
               COALESCE(d.multiplier, '100'),
               t.steps
        FROM drafts d
        LEFT JOIN LATERAL (
            SELECT steps FROM decision_trails
            WHERE account_id = d.account_id
              AND source = 'risk'
              AND (steps->>'draft_id') = d.id
            ORDER BY logged_at DESC
            LIMIT 1
        ) t ON true
        WHERE d.account_id = %s AND d.status = 'blocked' AND (d.simulated = false OR %s)
        """,
        (account, replay),
    ).fetchall()
    for (
        created, symbol, tactic, phase, draft_id, contracts, reason,
        limit_price, put_strike, call_strike, multiplier, steps,
    ) in blocked:
        trail = steps if isinstance(steps, dict) else {}
        cash_view = _decision_cash_view(
            conn, account, "blocked", reason, tactic, contracts, trail, symbol=symbol or "",
        )
        rows.append(
            _history_item(
                created,
                symbol,
                tactic,
                phase,
                "blocked",
                None,
                "",
                reason,
                qty=contracts,
                multiplier=multiplier or "",
                draft_id=draft_id or "",
                limit=limit_price or trail.get("limit") or "",
                put_strike=put_strike or trail.get("put_strike") or "",
                call_strike=call_strike or trail.get("call_strike") or "",
                cash=cash_view["cash"],
                excess=cash_view.get("excess") or "",
                nav=cash_view["nav"],
                cash_pct=cash_view["cash_pct"],
                cash_reserve_pct=cash_view["cash_reserve_pct"],
                cash_need=cash_view["cash_need"],
                reserve_floor=cash_view["reserve_floor"],
                shortfall=cash_view["shortfall"],
                orders_today=cash_view.get("orders_today") or "",
                max_orders_per_day=cash_view.get("max_orders_per_day") or "",
                detail_override=cash_view["detail"],
            )
        )
    rows.sort(key=lambda item: item["sort"], reverse=True)
    return rows


def _history_item(
    created,
    symbol,
    tactic,
    phase,
    status,
    pnl,
    actor,
    reason,
    *,
    side: str = "",
    qty=None,
    price=None,
    multiplier: str = "",
    commission=None,
    commission_currency: str = "",
    exec_id: str = "",
    sec_type: str = "",
    draft_id: str = "",
    limit: str = "",
    put_strike: str = "",
    call_strike: str = "",
    cash: str = "",
    excess: str = "",
    nav: str = "",
    cash_pct: str = "",
    cash_reserve_pct: str = "",
    cash_need: str = "",
    reserve_floor: str = "",
    shortfall: str = "",
    orders_today: str = "",
    max_orders_per_day: str = "",
    detail_override: str = "",
) -> dict:
    local = created.astimezone(HKT)
    kind = sec_type or ""
    mult = _fill_multiplier(multiplier, kind) if status == "filled" else (multiplier or "")
    shown_pnl = pnl
    if status == "filled" and side and qty is not None and price is not None:
        # Correct stock fills that were sized with option ×100.
        recomputed = _fill_cash(price, qty, side, multiplier, kind)
        if recomputed is not None:
            shown_pnl = recomputed
    item = {
        "when": local.strftime("%Y-%m-%d"),
        "clock": local.strftime("%m-%d %H:%M"),
        "symbol": symbol,
        "tactic": tactic,
        "phase": phase or "",
        "status": status,
        "pnl": shown_pnl,
        "actor": actor or "",
        "reason": reason or "",
        "side": (side or "").upper(),
        "qty": qty,
        "price": price,
        "multiplier": mult,
        "commission": commission,
        "commission_currency": commission_currency or "",
        "exec_id": exec_id or "",
        "sec_type": kind,
        "draft_id": draft_id or "",
        "limit": limit or "",
        "put_strike": put_strike or "",
        "call_strike": call_strike or "",
        "cash": cash or "",
        "excess": excess or "",
        "nav": nav or "",
        "cash_pct": cash_pct or "",
        "cash_reserve_pct": cash_reserve_pct or "",
        "cash_need": cash_need or "",
        "reserve_floor": reserve_floor or "",
        "shortfall": shortfall or "",
        "orders_today": orders_today or "",
        "max_orders_per_day": max_orders_per_day or "",
        "sort": created,
    }
    item["detail"] = detail_override or _history_detail(item)
    return item


def _history_detail(item: dict) -> str:
    """One-line audit summary. Fills show size, cost, and fee when known."""
    if item["status"] == "blocked":
        from athena_strategy.drafts import is_cash_reserve_reason

        if is_cash_reserve_reason(item.get("reason") or "") and item.get("cash_pct") and item.get("cash_reserve_pct"):
            from athena_strategy.drafts import format_risk_block_detail

            return format_risk_block_detail(
                tactic=item.get("tactic") or "",
                contracts=int(item["qty"] or 0),
                cash=item.get("cash") or None,
                excess=item.get("excess") or None,
                nav=item.get("nav") or None,
                cash_pct=item.get("cash_pct") or None,
                cash_reserve_pct=item.get("cash_reserve_pct") or None,
                reserve_floor=item.get("reserve_floor") or None,
                shortfall=item.get("shortfall") or None,
                cash_need=item.get("cash_need") or None,
                reason=item.get("reason") or "",
            )
        short = item["tactic"][5:] if str(item.get("tactic") or "").startswith("OPEN_") else (item.get("tactic") or "")
        qty = item.get("qty")
        head = " ".join(bit for bit in (short, None if qty is None else _plain_number(qty)) if bit)
        reason = (item.get("reason") or "").strip()
        if head and reason:
            return f"{head} · {reason}"
        return head or reason or (item.get("actor") or "").strip()
    if item["status"] != "filled":
        return (item.get("reason") or item.get("actor") or "").strip()
    parts: list[str] = []
    side = (item.get("side") or "").upper()
    qty = item.get("qty")
    price = item.get("price")
    head = " ".join(
        bit for bit in (
            side,
            None if qty is None else _plain_number(qty),
            None if price is None else f"@ {_order_money(price)}",
        ) if bit
    )
    if head:
        parts.append(head)
    cash = item.get("pnl")
    if cash is not None:
        label = "credit" if cash > 0 else "cost" if cash < 0 else "flat"
        parts.append(f"{label} ${_cash_text(abs(cash))}")
    fee = item.get("commission")
    if fee is not None:
        ccy = (item.get("commission_currency") or "").strip()
        fee_text = f"fee {_order_money(abs(Decimal(fee)))}"
        if ccy:
            fee_text = f"{fee_text} {ccy}"
        parts.append(fee_text)
    return " · ".join(parts)


def _history_visible(item: dict, status: str, needle: str = "") -> bool:
    if status != "all" and item["status"] != status:
        return False
    if not needle:
        return True
    hay = " ".join((
        item["symbol"],
        item["tactic"],
        item.get("reason") or "",
        item.get("detail") or "",
        item.get("side") or "",
        item.get("actor") or "",
    )).lower()
    return needle.lower() in hay


def _history_tr(item: dict) -> str:
    status = {
        "filled": "FILLED", "rejected": "REJECTED", "approved": "APPROVED", "blocked": "BLOCKED",
    }[item["status"]]
    tag = {
        "filled": "tag green", "rejected": "tag red", "approved": "tag", "blocked": "tag amber",
    }[item["status"]]
    pnl = "—" if item["pnl"] is None else _pnl_text(item["pnl"])
    pnl_class = "mono" if item["pnl"] is None else ("pnl-pos" if item["pnl"] > 0 else "pnl-neg" if item["pnl"] < 0 else "mono")
    by = f"{item['actor']} {item['clock']} HKT" if item["actor"] else "—"
    title = f"{item['symbol']} {item['tactic']} {item['when']}"
    detail = item.get("detail") or ""
    fee = item.get("commission")
    fee_text = DASH
    if fee is not None:
        fee_text = _order_money(abs(Decimal(fee)))
        ccy = (item.get("commission_currency") or "").strip()
        if ccy:
            fee_text = f"{fee_text} {ccy}"
    blob = escape(
        json.dumps({
            "title": title,
            "phase": item["phase"] or DASH,
            "tactic": item.get("tactic") or DASH,
            "status": status,
            "pnl": pnl,
            "side": item.get("side") or DASH,
            "qty": DASH if item.get("qty") is None else _plain_number(item["qty"]),
            "price": DASH if item.get("price") is None else _order_money(item["price"]),
            "notional": pnl,
            "fee": fee_text,
            "multiplier": item.get("multiplier") or DASH,
            "sec_type": item.get("sec_type") or DASH,
            "exec_id": item.get("exec_id") or DASH,
            "draft_id": item.get("draft_id") or DASH,
            "limit": item.get("limit") or DASH,
            "put_strike": item.get("put_strike") or DASH,
            "call_strike": item.get("call_strike") or DASH,
            "cash": item.get("cash") or DASH,
            "excess": item.get("excess") or DASH,
            "nav": item.get("nav") or DASH,
            "cash_pct": item.get("cash_pct") or DASH,
            "cash_reserve_pct": item.get("cash_reserve_pct") or DASH,
            "reserve_floor": item.get("reserve_floor") or DASH,
            "shortfall": item.get("shortfall") or DASH,
            "cash_need": item.get("cash_need") or DASH,
            "orders_today": item.get("orders_today") or DASH,
            "max_orders_per_day": item.get("max_orders_per_day") or DASH,
            "by": by,
            "reason": item.get("reason") or DASH,
            "detail": detail or DASH,
        }),
        quote=True,
    )
    shown = detail or DASH
    return (
        f'<tr data-cmd="history-row" data-json="{blob}">'
        f'<td class="mono">{escape(item["when"])}</td>'
        f"<td><b>{escape(item['symbol'])}</b></td>"
        f"<td>{_tactic_tag(item['tactic'])}</td>"
        f"<td>{_phase_tag(item['phase'])}</td>"
        f'<td class="{pnl_class}">{escape(pnl)}</td>'
        f'<td class="mono hist-detail">{escape(shown)}</td>'
        f'<td><span class="{tag}">{status}</span></td></tr>'
    )


def _tactic_tag(tactic: str) -> str:
    text = tactic.upper()
    if "STRANGLE" in text:
        color = "violet"
    elif "CSP" in text:
        color = "green"
    elif text.endswith("_CC") or text == "CC" or "OPEN_CC" in text:
        color = "blue"
    else:
        color = ""
    klass = f"tag {color}".strip()
    return f'<span class="{klass}">{escape(tactic)}</span>'


def _phase_badge(phase: str) -> str:
    if not phase:
        return DASH
    titles = {name: title for name, title, _detail in PHASES}
    label = f"{phase} {titles[phase].upper()}" if phase in titles else phase
    color = "blue" if phase == "P2" else ""
    klass = f"tag {color}".strip()
    return f'<span class="{klass}">{escape(label)}</span>'


def _phase_tag(phase: str) -> str:
    if not phase:
        return "—"
    return f'<span class="tag">{escape(phase)}</span>'


def _fill_multiplier(multiplier, sec_type: str = "STK") -> str:
    """Contract multiplier for cash. Stocks are always 1; options default to 100."""
    kind = (sec_type or "STK").upper()
    if kind != "OPT":
        return "1"
    raw = str(multiplier or "").strip()
    return raw if raw else "100"


def _fill_cash(price, contracts, action, multiplier, sec_type: str = "STK") -> Decimal | None:
    if action not in {"SELL", "BUY"}:
        return None
    mult = Decimal(_fill_multiplier(multiplier, sec_type))
    signed = Decimal(price) * Decimal(contracts) * mult
    if action == "BUY":
        return -signed
    return signed


def _pnl_text(amount: Decimal) -> str:
    shown = _cash_text(abs(amount))
    if amount > 0:
        return f"+${shown}"
    if amount < 0:
        return f"−${shown}"
    return "$0"


def _cash_text(amount: Decimal) -> str:
    if amount == amount.to_integral():
        return f"{int(amount):,}"
    return f"{amount:,.2f}"


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _history_chips(rows: list[dict]) -> list[tuple[str, str]]:
    filled = sum(1 for item in rows if item["status"] == "filled")
    rejected = sum(1 for item in rows if item["status"] == "rejected")
    blocked = sum(1 for item in rows if item["status"] == "blocked")
    chips = [("ok", f"{filled} FILLED"), ("", f"{rejected} REJECTED")]
    if blocked:
        chips.append(("", f"{blocked} BLOCKED"))
    if not rows:
        return chips
    start = min(item["sort"] for item in rows).astimezone(HKT)
    end = max(item["sort"] for item in rows).astimezone(HKT)
    if start.year == end.year:
        span = f"{_MONTHS[start.month - 1]} → {_MONTHS[end.month - 1]} {end.year}"
    else:
        span = f"{_MONTHS[start.month - 1]} {start.year} → {_MONTHS[end.month - 1]} {end.year}"
    chips.append(("info", span.upper()))
    return chips


def _premium_stat(facts: dict | None) -> tuple[str, str, str]:
    if not facts or facts["premium"] == DASH:
        return "", DASH, "No fills in six months"
    return "up", facts["premium"], facts["premium_meta"]


def _month_stats(facts: dict | None) -> tuple[tuple[str, str], tuple[str, str, str]]:
    empty = (DASH, "No fills in six months")
    if not facts:
        return empty, (*empty, "")
    scored = [item for item in facts["months"] if item["trades"]]
    if not scored:
        return empty, (*empty, "")
    best = max(scored, key=lambda item: item["net"])
    worst = min(scored, key=lambda item: item["net"])
    worst_class = "down" if worst["net"] < 0 else ""
    currency = facts.get("currency") or "HKD"
    return (_month_value(best, currency), _month_meta(best)), (_month_value(worst, currency), _month_meta(worst), worst_class)


def _month_value(month: dict, currency: str) -> str:
    net = Decimal(str(month["net"]))
    return f"{month['name']} {marked(net, currency)}"


def _month_meta(month: dict) -> str:
    trades = month["trades"]
    word = "trade" if trades == 1 else "trades"
    return f"{trades} {word}"


def _account_card(name: str, mode: str, book_id: str, active: bool, facts: dict, panel_id: str) -> str:
    badge = '<span class="tag blue">VIEWING</span>' if active else ""
    if active:
        switch = '<button class="btn ghost" type="button" disabled>Viewing</button>'
    else:
        switch = (
            f'<button class="btn ghost" type="button" data-cmd="view-account" '
            f'data-account="{escape(book_id, quote=True)}">View this book</button>'
        )
    title = f"{name} sleeve"
    return (
        f'<div class="acct{" active" if active else ""}"><div class="a-head"><div>'
        f'<div class="a-name">{escape(name)}</div>'
        f'<div class="a-id">{escape(book_id)}'
        f'<button class="copy-plain" type="button" data-copy="{escape(book_id, quote=True)}" title="Copy">{_COPY_SVG}</button>'
        f"</div></div>{badge}</div>"
        '<div class="a-stats">'
        f'<div class="a-stat"><div class="l">NLV</div><div class="v">{escape(facts["nlv"])}</div></div>'
        f'<div class="a-stat"><div class="l">Cash</div><div class="v">{escape(facts["cash"])}</div></div>'
        f'<div class="a-stat"><div class="l">Positions</div><div class="v">{facts["positions"]}</div></div>'
        f'<div class="a-stat"><div class="l">Mode</div><div class="v" style="font-size:12px">{escape(mode)}</div></div>'
        "</div>"
        '<div class="row-actions">'
        f"{switch}"
        f'<button class="btn ghost" type="button" data-cmd="view-book" data-panel="{panel_id}" data-title="{escape(title, quote=True)}">View</button>'
        "</div></div>"
    )


def _account_control_row(name: str, mode: str, book_id: str, facts: dict, sync_on: bool, trading_on: bool) -> str:
    return (
        "<tr>"
        f"<td><b>{escape(name)}</b> <span class=\"mono\" style=\"font-size:10.5px;color:var(--site-text-4)\">{escape(book_id)}</span></td>"
        f"<td><span class=\"tag\">{escape(mode)}</span></td>"
        f"<td>{_switch_button(book_id, 'sync', sync_on, 'Sync')}</td>"
        f"<td>{_switch_button(book_id, 'trading', trading_on, 'Trading')}</td>"
        f"<td class=\"mono\">{escape(facts['last'])}</td>"
        "</tr>"
    )


def _switch_button(book_id: str, field: str, on: bool, label: str) -> str:
    state = " on" if on else ""
    return (
        f'<button class="status-tgl{state}" type="button" data-cmd="account-toggle" '
        f'data-account="{escape(book_id, quote=True)}" data-field="{field}" aria-pressed="{str(on).lower()}" '
        f'aria-label="{label}"></button>'
    )


def _controls_for(conn, viewed: str, book_id: str):
    """Session accounts keep Sync and Trading on their own row."""
    owner = book_id if book_id in set(active_accounts()) else viewed
    if not owner:
        return None
    try:
        return owner, load_active(conn, owner)
    except RuntimeError:
        return None


def _toggle_account(conn, account: str, form: dict, actor: str) -> dict:
    account_id = (form.get("account_id") or [""])[0].strip()
    field = (form.get("field") or [""])[0]
    if field not in {"sync", "trading"} or not account_id:
        return {"status": 400, "kind": "json", "body": '{"error":"unknown toggle"}'}
    held = _controls_for(conn, account, account_id)
    if held is None:
        return {"status": 400, "kind": "json", "body": '{"error":"no settings for that account"}'}
    owner, current = held
    session = account_id in set(active_accounts())
    previous = control_flag(current, account_id, field, session)
    updated = not previous
    payload = SettingsPayload.model_validate(current.model_dump())
    entry = payload.account_controls.get(account_id) or AccountSwitches()
    payload.account_controls[account_id] = entry.model_copy(update={field: updated})
    payload.privilege = current.privilege
    try:
        save_settings(conn, owner, payload, f"console:{actor}", f"{field} {account_id}")
    except ValueError as exc:
        return {"status": 400, "kind": "json", "body": json.dumps({"error": str(exc)})}
    if field == "sync":
        detail = "Marks refresh on the next cycle." if updated else "Stored marks stay as they are."
    elif updated and session:
        detail = "Approve is still required before an order."
    elif updated:
        detail = f"Saved. This Gateway session trades {account}."
    else:
        detail = "New drafts stay parked. Queued orders stay parked."
    return {
        "status": 200,
        "kind": "json",
        "body": json.dumps({"account_id": account_id, "field": field, "on": updated, "detail": detail}),
    }


def _book_facts(conn, book_id: str) -> dict:
    nav = conn.execute(
        "SELECT day, last_nav FROM nav_marks WHERE account_id = %s ORDER BY day DESC LIMIT 1",
        (book_id,),
    ).fetchone()
    cash = conn.execute(
        """
        SELECT day, cash FROM account_marks
        WHERE account_id = %s AND cash IS NOT NULL
        ORDER BY day DESC LIMIT 1
        """,
        (book_id,),
    ).fetchone()
    positions = conn.execute(
        """
        SELECT count(*) FROM (
            SELECT DISTINCT ON (symbol) quantity
            FROM positions
            WHERE account_id = %s
            ORDER BY symbol, snapshot_at DESC, id DESC
        ) latest
        WHERE quantity <> 0
        """,
        (book_id,),
    ).fetchone()[0]
    currency = report_currency(conn, _account())
    base, balances, rates = ledger(conn, book_id)
    source = base or "HKD"
    nlv_amount = None if nav is None else convert(Decimal(nav[1]), source, currency, source, rates)
    cash_amount = None if cash is None else convert(Decimal(cash[1]), source, currency, source, rates)
    marks = [row[0] for row in (nav, cash) if row is not None]
    return {
        "nlv": show(nlv_amount, currency) if nlv_amount is not None else DASH,
        "cash": show(cash_amount, currency) if cash_amount is not None else DASH,
        "cash_rows": cash_rows(balances),
        "positions": positions,
        "synced": bool(marks),
        "last": max(marks).isoformat() if marks else DASH,
    }


def _book_panel(book_id: str, mode: str, facts: dict, panel_id: str, conn) -> str:
    drafts = conn.execute(
        """
        SELECT id, symbol, tactic, status FROM drafts
        WHERE account_id = %s
        ORDER BY created_at DESC LIMIT 12
        """,
        (book_id,),
    ).fetchall()
    positions = conn.execute(
        """
        SELECT symbol, quantity, sec_type FROM (
            SELECT DISTINCT ON (symbol, sec_type) symbol, quantity, sec_type
            FROM positions
            WHERE account_id = %s
            ORDER BY symbol, sec_type, snapshot_at DESC, id DESC
        ) latest
        WHERE quantity <> 0
        """,
        (book_id,),
    ).fetchall()
    halt = conn.execute(
        """
        SELECT reason, active FROM halts
        WHERE account_id = %s
        ORDER BY created_at DESC LIMIT 1
        """,
        (book_id,),
    ).fetchone()
    draft_rows = "".join(
        f"<tr><td class=\"mono\">{escape(item[0])}</td><td>{escape(item[1])}</td><td>{escape(item[2])}</td><td>{escape(item[3])}</td></tr>"
        for item in drafts
    ) or "<tr><td colspan=\"4\">No drafts.</td></tr>"
    position_rows = "".join(
        f"<tr><td>{escape(item[0])}</td><td class=\"mono\">{escape(str(item[1]))}</td><td>{escape(item[2] or '')}</td></tr>"
        for item in positions
    ) or "<tr><td colspan=\"3\">No positions.</td></tr>"
    halt_text = "None" if halt is None or not halt[1] else halt[0]
    return (
        f'<template id="{panel_id}">'
        f'<div class="field"><div class="k">Account</div><div class="v mono">{escape(book_id)}'
        f'<button class="copy-plain" type="button" data-copy="{escape(book_id, quote=True)}" title="Copy">{_COPY_SVG}</button></div></div>'
        f'<div class="field"><div class="k">NLV</div><div class="v mono">{escape(facts["nlv"])}</div></div>'
        f"{_cash_fields(facts)}"
        f'<div class="field"><div class="k">Positions</div><div class="v">{facts["positions"]}</div></div>'
        f'<div class="field"><div class="k">Mode</div><div class="v">{escape(mode)}</div></div>'
        f'<div class="field"><div class="k">Halt</div><div class="v">{escape(halt_text)}</div></div>'
        "<h2>Drafts</h2><table class=\"data\"><thead><tr><th>Id</th><th>Symbol</th><th>Tactic</th><th>Status</th></tr></thead>"
        f"<tbody>{draft_rows}</tbody></table>"
        "<h2>Positions</h2><table class=\"data\"><thead><tr><th>Symbol</th><th>Qty</th><th>Type</th></tr></thead>"
        f"<tbody>{position_rows}</tbody></table></template>"
    )


def _cash_fields(facts: dict) -> str:
    rows = facts.get("cash_rows") or []
    if not rows:
        return f'<div class="field"><div class="k">Cash</div><div class="v mono">{escape(facts["cash"])}</div></div>'
    return "".join(
        f'<div class="field"><div class="k">Cash {escape(code)}</div><div class="v mono">{escape(text)}</div></div>'
        for code, text in rows
    )


def _ai_provider_options(current: str) -> str:
    labels = (
        ("DSH", "DSH"),
        ("DEEPSEEK", "DEEPSEEK"),
        ("OPENROUTER", "OPENROUTER"),
        ("CLAUDE", "CLAUDE"),
        ("KIMI", "KIMI API"),
    )
    return "".join(
        f'<option value="{name}"{" selected" if name == current else ""}>{label}</option>'
        for name, label in labels
    )


def _model_options(current) -> str:
    names = MODELS.get(current.ai.provider, MODELS["DSH"])
    selected = scoring_model(current)
    if selected not in names:
        selected = names[0]
    return "".join(
        f'<option value="{escape(name, quote=True)}"{" selected" if name == selected else ""}>{escape(name)}</option>'
        for name in names
    )


def _credential_help(provider: str) -> str:
    env = CREDENTIAL_ENV.get(provider, "")
    if not env:
        return ""
    return f"Clear the field to remove the token. With nothing saved, Athena uses {env}."


def _credential_masks(current) -> dict[str, str]:
    masks = {}
    for provider in CREDENTIAL_FIELD:
        probe = current.model_copy(update={"ai": current.ai.model_copy(update={"provider": provider})})
        token = deepseek_token(probe)
        masks[provider] = _mask_center(token) if token else ""
    return masks


def _credential_input(current) -> str:
    shown = ""
    if current.ai.provider != "DSH":
        token = deepseek_token(current)
        shown = _mask_center(token) if token else ""
    value = escape(shown, quote=True)
    return (
        f'<input class="input" name="credential_token" type="text" autocomplete="off" '
        f'spellcheck="false" value="{value}">'
    )


def _masked_secret(name: str, token: str, aria: str) -> str:
    """One masked token field. Empty when nothing is stored."""
    shown = _mask_center(token) if token else ""
    value = escape(shown, quote=True)
    label = escape(aria, quote=True)
    return (
        f'<input class="input secret-mask" name="{escape(name, quote=True)}" type="text" '
        f'autocomplete="off" spellcheck="false" aria-label="{label}" '
        f'placeholder="Token" value="{value}">'
    )


def _currency_options(current: str) -> str:
    return "".join(
        f'<option value="{code}"{" selected" if code == current else ""}>{code}</option>'
        for code in CURRENCIES
    )


def _plain_number(value) -> str:
    number = Decimal(value)
    if number == number.to_integral():
        return f"{int(number):,}"
    text = f"{number:,.2f}"
    return text.rstrip("0").rstrip(".")


def _version_rows(conn, account: str) -> str:
    rows = conn.execute(
        """
        SELECT v.id, v.note, v.author, a.changes
        FROM settings_versions v
        LEFT JOIN settings_audits a ON a.settings_id = v.id AND a.account_id = v.account_id
        WHERE v.account_id = %s
        ORDER BY v.id DESC
        LIMIT 8
        """,
        (account,),
    ).fetchall()
    body = []
    for version_id, note, author, changes in rows:
        body.append(
            "<tr>"
            f"<td class=\"mono\">v{version_id}</td>"
            f"<td>{escape(note)}</td>"
            f"<td>{escape(author)}</td>"
            f"<td class=\"mono diff\">{escape(changes or '')}</td>"
            "</tr>"
        )
    inner = "".join(body) or "<tr><td colspan=\"4\">No version is stored.</td></tr>"
    return (
        "<table class=\"data\"><thead><tr><th>Version</th><th>Note</th><th>Author</th><th>Diff</th></tr></thead>"
        f"<tbody>{inner}</tbody></table>"
    )


def _q_btn(label: str, note: str) -> str:
    return (
        '<button class="help-q" type="button" data-cmd="help-q" '
        f'aria-label="About {escape(label, quote=True)}" '
        f'data-help="{escape(note, quote=True)}">?</button>'
    )


def _q(label: str, note: str) -> str:
    return f"{escape(label)}{_q_btn(label, note)}"


def _field(label: str, note: str, control: str) -> str:
    return f'<div class="settings-field"><label>{_q(label, note)}</label>{control}</div>'


def _limit(label: str, name: str, value: int | float, note: str = "", step: str = "1", preview: bool = False) -> str:
    title = _q(label, note) if note else escape(label)
    shown = value
    if isinstance(value, float):
        shown = f"{value:.4f}".rstrip("0").rstrip(".")
    marker = ' data-preview="threshold"' if preview else ""
    return (
        f'<div class="settings-field"><label>{title}</label>'
        f'<input class="input" name="{name}" type="number" min="0" step="{step}" required value="{shown}"{marker}>'
        "</div>"
    )


def _tag(text: str, kind: str = "") -> str:
    classes = "tag"
    if kind in {"green", "amber", "blue", "teal", "red", "violet"}:
        classes = f"tag {kind}"
    return f'<span class="{classes}">{escape(text)}</span>'


def _row(label: str, value: str, note: str = "") -> str:
    title = _q(label, note) if note else escape(label)
    return f'<div class="toggle-row"><div>{title}</div>{value}</div>'


_EYE_SVG = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">'
    '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/>'
    '<circle cx="12" cy="12" r="3"/></svg>'
)


def _developer_card(current) -> str:
    key = (current.developer.api_key or "").strip()
    if key:
        shown = (
            '<div class="key-row">'
            f'<input class="input" name="developer_api_key" type="password" readonly autocomplete="off" value="{escape(key, quote=True)}">'
            f'<button class="key-plain" type="button" data-cmd="reveal-key" aria-label="Reveal key">{_EYE_SVG}</button>'
            f'<button class="key-plain" type="button" data-copy="{escape(key, quote=True)}" title="Copy">{_COPY_SVG}</button>'
            "</div>"
            '<button class="btn" type="submit" name="action" value="generate-api-key" data-explicit>Regenerate key</button>'
            '<button class="btn ghost" type="submit" name="action" value="clear-api-key" data-explicit>Clear key</button>'
        )
    else:
        shown = '<p class="slot-note">No key yet.</p>'
    button = "" if key else '<button class="btn" type="submit" name="action" value="generate-api-key" data-explicit>Generate key</button>'
    return (
        '<div class="card"><h2>Developer</h2><div class="scroll-y">'
        f"{_field('API key', 'Secret for the local price API. Reveal shows it. Copy puts it on the clipboard.', shown)}"
        f"{button}"
        "</div></div>"
    )


def _mask_center(value: str) -> str:
    count = len(value)
    if count < 2:
        return value
    hidden = count // 2
    front = (count - hidden) // 2
    back = count - hidden - front
    return value[:front] + ("•" * hidden) + value[-back:]


def _skill(conn, account: str, query: dict, note: str = "") -> dict:
    key = ""
    if account:
        try:
            key = (load_active(conn, account).developer.api_key or "").strip()
        except RuntimeError:
            key = ""
    if key:
        secret = (
            '<div class="key-row">'
            f'<span class="mono" data-secret="{escape(key, quote=True)}" data-mask="{escape(_mask_center(key), quote=True)}" data-hidden="1">{escape(_mask_center(key))}</span>'
            f'<button class="key-plain" type="button" data-cmd="reveal-key" aria-label="Reveal key">{_EYE_SVG}</button>'
            f'<button class="key-plain" type="button" data-copy="{escape(key, quote=True)}" title="Copy">{_COPY_SVG}</button>'
            "</div>"
        )
    else:
        secret = '<p>No key yet. Generate one on <a href="/settings">Settings</a>.</p>'
    side = (
        '<div class="card skill-doc">'
        "<h2>Developer API</h2>"
        "<p>This page is the contract for another program, such as fanit-cli, running on this machine. "
        "The console is local. Send the Developer key. Bars and company calls return a task id — poll until done or failed. "
        "Price changes also stream on one SSE connection. These calls read IB. They do not place orders.</p>"
        f"{_row('Key', secret, 'The Developer key for this account. Generate it on Settings.')}"
        f"{_row('Base', _tag('http://127.0.0.1:8788'), 'The local console address.')}"
        f"{_row('Auth', _tag('Authorization: Bearer <key>'), 'Send this header on every call, including the price stream.')}"
        + "</div>"
        '<div class="card skill-doc"><h2>Rules</h2><ul>'
        "<li>bar is 1 min, 5 mins, 15 mins, 30 mins, 1 hour, or 1 day. duration is an IB span such as 30 D or 1 Y.</li>"
        "<li>Up to 20 symbols. Gateway down makes the whole task failed.</li>"
        "<li>A symbol IB cannot find is status failed inside a done task, with error set.</li>"
        "<li>Price events use the same watch set as the cockpit (universe, open stocks, working stock orders). "
        "A name only emits while its cash session is open and within the IB quote cap. "
        "Browser EventSource cannot set Bearer — use curl, fanit-cli, or fetch with the header.</li>"
        "</ul></div>"
        + _skill_try()
    )
    body = f'<div class="skill-cols"><div class="skill-side">{side}</div><div class="skill-requests">{_skill_rest()}</div></div>'
    chips = [("ok", "KEY SET")] if key else [("warn", "NO KEY")]
    return _html("Skill", "How another app reads prices from Athena.", body, chips)


_JSON_TOKEN = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?"
    r"|\b(?:true|false|null)\b"
    r"|[{}\[\],:]"
)


def _paint_json(text: str) -> str:
    try:
        json.loads(text)
    except json.JSONDecodeError:
        return escape(text)
    parts = []
    pos = 0
    for match in _JSON_TOKEN.finditer(text):
        parts.append(escape(text[pos : match.start()]))
        token = match.group()
        pos = match.end()
        if token.startswith('"'):
            kind = "jk" if text[pos:].lstrip().startswith(":") else "js"
        elif token in "{}[],:":
            kind = "jp"
        elif token in {"true", "false", "null"}:
            kind = "jb"
        else:
            kind = "jn"
        parts.append(f'<span class="{kind}">{escape(token)}</span>')
    parts.append(escape(text[pos:]))
    return "".join(parts)


_SKILL_PLAY = (
    (
        "bars",
        "Bars",
        "POST",
        "/api/v1/bars",
        """{
  "symbols": ["NVDA", "IGV", "700"],
  "bar": "1 day",
  "duration": "30 D"
}""",
    ),
    (
        "day",
        "Day",
        "POST",
        "/api/v1/day",
        """{
  "symbols": ["NVDA"],
  "day": "2026-10-09"
}""",
    ),
    (
        "option",
        "Option",
        "POST",
        "/api/v1/option",
        """{
  "symbols": [{
    "symbol": "NVDA",
    "expiry": "20261120",
    "strike": 180,
    "right": "P"
  }],
  "bar": "1 day",
  "duration": "5 D"
}""",
    ),
    (
        "company",
        "Company",
        "POST",
        "/api/v1/company",
        """{
  "symbols": ["NVDA", "700"]
}""",
    ),
    ("task", "Task", "GET", "/api/v1/tasks/{task_id}", "ab12cd34ef56"),
)


def _skill_try() -> str:
    options = "".join(
        f'<option value="{escape(key, quote=True)}">{escape(label)}</option>'
        for key, label, _method, _path, _body in _SKILL_PLAY
    )
    samples = {
        key: {"method": method, "path": path, "body": body}
        for key, _label, method, path, body in _SKILL_PLAY
    }
    first = _SKILL_PLAY[0][4]
    first_url = "http://127.0.0.1:8788" + _SKILL_PLAY[0][3]
    curl = escape(
        "curl -s -X POST http://127.0.0.1:8788/api/v1/bars \\\n"
        "  -H 'Authorization: Bearer <key>' \\\n"
        "  -H 'Content-Type: application/json' \\\n"
        "  -d '{\"symbols\":[\"NVDA\"],\"bar\":\"1 day\",\"duration\":\"5 D\"}'\n\n"
        "curl -s -X POST http://127.0.0.1:8788/api/v1/day \\\n"
        "  -H 'Authorization: Bearer <key>' \\\n"
        "  -H 'Content-Type: application/json' \\\n"
        "  -d '{\"symbols\":[\"NVDA\"],\"day\":\"2026-10-09\"}'\n\n"
        "curl -s http://127.0.0.1:8788/api/v1/tasks/<task_id> \\\n"
        "  -H 'Authorization: Bearer <key>'\n\n"
        "curl -N -s http://127.0.0.1:8788/api/v1/events/prices \\\n"
        "  -H 'Authorization: Bearer <key>'"
    )
    blob = json.dumps(samples).replace("<", "\\u003c")
    return (
        '<div class="card skill-doc">'
        "<h2>Try</h2>"
        '<div class="skill-try">'
        '<div class="seg">'
        '<button type="button" class="on" data-skill-tab="curl">Curl Sample</button>'
        '<button type="button" data-skill-tab="play">Playground</button>'
        "</div>"
        f'<div data-skill-panel="curl"><pre class="json">{curl}</pre></div>'
        '<div data-skill-panel="play" hidden>'
        '<label class="skill-play-label">Request'
        f'<select id="skill-play-kind">{options}</select></label>'
        '<label class="skill-play-label">URL'
        f'<input id="skill-play-url" readonly value="{escape(first_url, quote=True)}"></label>'
        '<label class="skill-play-label">Body'
        f'<textarea id="skill-play-body" spellcheck="false">{escape(first)}</textarea></label>'
        '<button class="btn primary" type="button" id="skill-play-send">Submit</button>'
        '<pre class="json" id="skill-play-out">Response shows here.</pre>'
        "</div>"
        f'<script type="application/json" id="skill-play-samples">{blob}</script>'
        "</div></div>"
    )


def _skill_call(method: str, path: str) -> str:
    kind = "amber" if method == "POST" else "green"
    return f'<div class="skill-call">{_tag(method, kind)}<span class="mono">http://127.0.0.1:8788{path}</span></div>'


def _skill_rest() -> str:
    posts = [
        (
            "Bars",
            "/api/v1/bars",
            "Stock and ETF candles for a window. A string is a US stock or ETF. A numeric symbol such as 700 is a Hong Kong stock. bar and duration are optional.",
            """{
  "symbols": ["NVDA", "IGV", "700"],
  "bar": "1 day",
  "duration": "30 D"
}""",
        ),
        (
            "Day",
            "/api/v1/day",
            "One session for the same symbols as Bars. day is required, YYYY-MM-DD. A missing session is failed on that symbol.",
            """{
  "symbols": ["NVDA"],
  "day": "2026-10-09"
}""",
        ),
        (
            "Option",
            "/api/v1/option",
            "Option candles. Each symbol is an object with expiry YYYYMMDD, strike, and right C or P. US history is the CBOE print. A 1 day request is folded from hourly prints.",
            """{
  "symbols": [{
    "symbol": "NVDA",
    "expiry": "20261120",
    "strike": 180,
    "right": "P"
  }],
  "bar": "1 day",
  "duration": "5 D"
}""",
        ),
        (
            "Company",
            "/api/v1/company",
            "Name, exchange, currency, and market cap when Athena has it. Same symbol strings as Bars.",
            """{
  "symbols": ["NVDA", "700"]
}""",
        ),
    ]
    parts = []
    for title, path, note, sample in posts:
        parts.append(
            '<div class="card skill-doc">'
            f"<h2>{escape(title)}</h2>"
            f"{_skill_call('POST', path)}"
            f"<p>{escape(note)}</p>"
            f"<pre class=\"json\">{_paint_json(sample)}</pre>"
            "</div>"
        )
    parts.append(
        '<div class="card skill-doc"><h2>Task</h2>'
        + _skill_call("GET", "/api/v1/tasks/{task_id}")
        + "<p>Every POST above answers with this at once. It is not the prices.</p>"
        + f"<pre class=\"json\">{_paint_json('''{\n  \"ok\": true,\n  \"task_id\": \"ab12cd34ef56\",\n  \"status\": \"running\"\n}''')}</pre>"
        + "<p>Poll the same URL. Bars, Day, and Option put latest and bars on each symbol. latest is the close of the newest bar.</p>"
        + f"<pre class=\"json\">{_paint_json('''{\n  \"ok\": true,\n  \"task_id\": \"ab12cd34ef56\",\n  \"status\": \"done\",\n  \"result\": {\n    \"symbols\": [{\n      \"symbol\": \"NVDA\",\n      \"sec_type\": \"STK\",\n      \"status\": \"done\",\n      \"latest\": 181.0,\n      \"bars\": [{\"date\": \"2026-10-09\", \"time\": \"2026-10-09\", \"open\": 180.1, \"high\": 182.4, \"low\": 179.2, \"close\": 181.0, \"volume\": 1000}],\n      \"error\": \"\"\n    }]\n  },\n  \"error\": \"\"\n}''')}</pre>"
        + "<p>Company uses the same GET. The symbol object looks like this instead.</p>"
        + f"<pre class=\"json\">{_paint_json('''{\n  \"symbol\": \"NVDA\",\n  \"sec_type\": \"STK\",\n  \"status\": \"done\",\n  \"name\": \"NVIDIA Corp\",\n  \"market_cap\": 5530000000000,\n  \"exchange\": \"SMART\",\n  \"primary_exchange\": \"NASDAQ\",\n  \"currency\": \"USD\",\n  \"error\": \"\"\n}''')}</pre>"
        + "</div>"
    )
    parts.append(
        '<div class="card skill-doc"><h2>Price events</h2>'
        + _skill_call("GET", "/api/v1/events/prices")
        + "<p>Server-Sent Events. Keep one connection open. Each price change is one "
        "<span class=\"mono\">data:</span> line — no per-symbol subscribe and no task poll. "
        "The connection keeps the pulse lease alive. A bad key returns JSON 401 before the stream starts.</p>"
        + f"<pre class=\"json\">{_paint_json('''{\n  \"type\": \"price\",\n  \"symbol\": \"NVDA\",\n  \"market\": \"us\",\n  \"price\": \"181.25\",\n  \"last\": 181.25,\n  \"change\": \"+1.25%\",\n  \"change_pct\": 1.25,\n  \"currency\": \"USD\",\n  \"ts\": \"2026-10-14T14:32:01Z\",\n  \"tone\": \"chg-up\"\n}''')}</pre>"
        + "<p><span class=\"mono\">last</span> and <span class=\"mono\">change_pct</span> are numbers. "
        "<span class=\"mono\">price</span> / <span class=\"mono\">change</span> / <span class=\"mono\">tone</span> "
        "match the console display. Keepalives are SSE comments every 15s.</p>"
        + "</div>"
    )
    return "".join(parts)


def _book_card() -> str:
    return (
        '<div class="card danger"><h2><span>Book'
        + _q_btn("Book", "Liquidate deletes simulated positions and sends one limit close for each real position. The confirm modal is the consent. Flush wipes this account after you type I CONFIRM and wait out the countdown.")
        + "</span></h2>"
        '<div class="row-actions">'
        '<button class="btn danger" type="button" data-cmd="liquidate">Liquidate All</button>'
        '<button class="btn danger" type="button" data-cmd="flush">Flush All</button>'
        "</div></div>"
    )


_SIM_SYMBOL = re.compile(r"^[A-Z0-9.]{1,16}$")


def sim_targets(posted: list[str], watchlist: list[str], kept: list[str]) -> list[str]:
    """Replay names from the form. A new name must already be in the universe."""
    allowed = {item.strip().upper() for item in watchlist if item.strip()}
    allowed.update(item.strip().upper() for item in kept if item.strip())
    picked: list[str] = []
    for raw in posted:
        symbol = raw.strip().upper()
        if not symbol or symbol in picked or symbol not in allowed or _SIM_SYMBOL.fullmatch(symbol) is None:
            continue
        picked.append(symbol)
    return picked


def _sim_card(conn, current) -> str:
    watchlist = [item.strip().upper() for item in current.watchlist if item.strip()]
    names = _symbol_names(conn, watchlist)
    universe = json.dumps(
        [{"symbol": symbol, "name": names.get(symbol, "")} for symbol in watchlist],
        ensure_ascii=True,
    )
    picks = []
    for symbol in current.sim_symbols:
        text = symbol.strip().upper()
        if not text:
            continue
        picks.append(
            f'<span class="sim-pick"><b>{escape(text)}</b>'
            f'<button class="sim-x" type="button" aria-label="Remove {escape(text, quote=True)}">'
            '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M3 3l6 6M9 3L3 9" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>'
            "</button>"
            f'<input type="hidden" name="sim_symbol" value="{escape(text, quote=True)}"></span>'
        )
    empty = "" if picks else '<p class="sim-empty">None selected.</p>'
    return (
        '<div class="card"><h2><span>Simulation'
        + _q_btn(
            "Simulation",
            "These names start as the replay defaults. Find a symbol from the universe to add it. The delete icon removes it.",
        )
        + "</span></h2>"
        '<div class="sim-find">'
        '<input class="input" id="sim-find" type="search" placeholder="Find a universe symbol" autocomplete="off" spellcheck="false">'
        '<div class="sim-menu" hidden></div></div>'
        f'<div class="sim-picks" id="sim-picks">{"".join(picks)}{empty}</div>'
        f'<script type="application/json" id="sim-universe">{universe}</script></div>'
    )


def _symbol_names(conn, symbols: list[str]) -> dict[str, str]:
    if not symbols:
        return {}
    rows = conn.execute(
        "SELECT symbol, name FROM symbol_facts WHERE symbol = ANY(%s)",
        (symbols,),
    ).fetchall()
    return {row[0]: row[1] or "" for row in rows}


def _conflict_card(on: bool) -> str:
    note = (
        "On: any short blocks every new open on that symbol. "
        "Off: a short put may sit beside shares and a covered call."
    )
    checked = " checked" if on else ""
    badge = _tag("ON", "green") if on else _tag("OFF")
    return (
        '<div class="card"><h2>Strict conflict'
        f'{_q_btn("Strict conflict", note)}</h2>'
        '<div class="toggle-row"><div class="toggle-end">'
        '<input type="hidden" name="strict_conflict" value="0">'
        f'<input type="checkbox" name="strict_conflict" value="1"{checked}>'
        f"{badge}</div></div></div>"
    )


def _reset_card() -> str:
    return (
        '<div class="card"><h2>Reset to Default</h2>'
        '<p class="card-lead">Put every appetite number back to the selected grade.</p>'
        '<button class="btn" type="button" data-reset-grade>Reset to Default</button></div>'
    )


def _switch(label: str, name: str, on: bool, note: str = "") -> str:
    checked = " checked" if on else ""
    badge = _tag("ON", "green") if on else _tag("OFF")
    title = _q(label, note) if note else escape(label)
    return (
        f'<div class="toggle-row"><div>{title}</div><div class="toggle-end">'
        f'<input type="hidden" name="{name}" value="0">'
        f'<input type="checkbox" name="{name}" value="1"{checked}>'
        f"{badge}</div></div>"
    )


def _checked(form: dict, name: str) -> bool:
    return (form.get(name) or ["0"])[-1] == "1"


def _telegram_block(current, token_ready: bool) -> str:
    from athena_bots.telegram import polling

    users = sorted(allowlist_ids(current))
    name = bot_username(current)
    live = polling
    if users:
        bot = f"@{name}" if name else "bot name not set"
        poll = _tag("ON", "green") if token_ready and live else _tag("OFF")
        return (
            f"{_row('Bot', _tag(bot), 'Telegram bot that receives drafts and fill notices.')}"
            f"{_row('Linked id', _tag(', '.join(users)), 'Telegram user ids allowed to approve.')}"
            f"{_row('Polling', poll, 'Whether the bot is waiting for replies.')}"
            '<button class="btn" type="submit" name="action" value="unlink" data-explicit>Unlink</button>'
        )
    link = ""
    expires = runtime.link_expires_at
    if runtime.link_code and expires is not None and expires > datetime.now(UTC):
        if name:
            href = f"https://t.me/{quote(name)}?start={quote(runtime.link_code)}"
            link = f'<p class="slot-note"><a href="{escape(href)}">{escape(href)}</a></p>'
        else:
            link = '<p class="slot-note">Set the bot username, then use Link again.</p>'
    return f"{_row('Telegram', _tag('NOT LINKED'), 'No Telegram user is linked yet. Link sends a one-time code.')}" + '<button class="btn" type="submit" name="action" value="link" data-explicit>Link</button>' + link


def _save_live(conn, account: str, payload, actor: str, note: str, page=_settings) -> dict:
    try:
        new_id, _changes = save_settings(conn, account, payload, f"console:{actor}", note)
    except ValueError as exc:
        return page(conn, account, {}, str(exc)) | {"status": 400}
    database_url = os.environ.get("DATABASE_URL", "").strip()
    if database_url:
        from athena_bots.telegram import ensure_polling

        ensure_polling(database_url)
        threading.Thread(
            target=_quote_display_rates, args=(database_url,), daemon=True, name="fx-rates"
        ).start()
    return page(conn, account, {}, f"Saved version {new_id}.")


def _quote_display_rates(database_url: str) -> None:
    from athena_exec.session import refresh_display_rates

    refresh_display_rates(database_url)


def _env(name: str, default: str) -> str:
    return os.environ.get(name, "").strip() or default


def _stamp(value: datetime) -> str:
    local = value.astimezone(HKT)
    return local.strftime("%m-%d %H:%M")
