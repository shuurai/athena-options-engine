# 20 · Trade request, portfolio risk & AI verbal note (F)

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen F, P1, §7 / §5.3 / §9.5 / §8. Round-1 mock, `C-20261130-2`. **Ideation fixture — not live account data.**

## Job to be done
"Do I take this trade, at what size, with what heat, and what does the AI say?"

## Structure & copy
- **Human approval gate banner**: zero orders without approval, no auto-approve, every exit its own approval, AI note is advisory only.
- **TradeRequest card** (§7.3): direction (short stock), **risk-derived qty** (`420 sh` from 1% NAV heat + ATR stop), entry method (GTC limit at pullback + per-request **market fallback OFF** flag), stop (`−2.1 × ATR`, MAE-derived), TP zone (SMA50 path — a zone, not a "must break" level), Top-3 match summary with conditional stats + expected R + duration, before → after heat & beta, and the full red-flag list.
- **Approve / Amend / Reject** — approval flow **unchanged**; Approve and Reject both pass through `Athena.confirmAction` (gated confirm), Amend opens a per-request-fields panel. No `data-action` auto-approve.
- **Portfolio heat dashboard** (§7.2): 1% NAV per signal, sector / theme / total / beta current-vs-cap bars, and **per-account strategy toggles** across 3 accounts (ACC-3 default). Account ids are **masked / configurable**, never hard-coded product truth; a note clarifies an account can run more than one matrix (I11 / §7.4 / §16.3).
- **AI verbal recommender** (§5.3 / I8 / U7): a short, clearly labelled, **visually subordinate** note on the SMA20 entry signal only, quoting engine numbers (match scores, median time-to-SMA50, expected R, MID confidence, earnings flag). Explicit bound statement: no numeric invention, no news-based trading calls, no underived price target, never a decision button.
- **News lens** (I9): information-only items with `· information only` appended to the heading. No strategy coupling, no "trade this news" affordance. Retained foundations (canonical news, SSE/Iris, drafts/approvals/orders, account isolation, togglable config) are noted in the copy.
- U6 colormap showing the separate strategy-P&L palette versus price direction.

## Interactions
- Approve / Reject → gated confirm → toast. Amend → panel.
- Per-account toggles flip with an audited toast.
- Two explainer panels / toasts (risk-derived qty, AI bounds).

## Honest states
Red flags (`EARNINGS_NEAR`, `BORROW_FEE_0.8%`, `LIBRARY_MID_CONF`) are shown, not hidden. `MID` confidence is displayed next to the Top-3 summary (I7).

## Invariants honoured
I1 honest states · I7 confidence shown · I8 AI strictly verbal & bounded · I9 news = information lens only · I10 human approval gate · I11 account isolation · I12 togglable config · I13 single strategy · I14 realtime fabric retained.

## Deliberately absent
No auto-approve; no news-based trading call; no invented AI number; no "SMA50 must break" badge; no hard-coded account id; no legacy IVR / DTE / wheel / advisor surface; no mobile layout (G7).

## Fixtures
Illustrative NVDA TradeRequest, 3 masked accounts, heat caps and 3 news items. No live settings or orders are touched.
