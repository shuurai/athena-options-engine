# 19 · Universe suitability & verdicts (E)

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen E, P1, §2.4 / §9.4 / §15 / §22 R9. Round-1 mock, `C-20261130-2`. **Ideation fixture — not live account data.**

## Job to be done
"Which symbols fit the strategy today, and why not the others?"

## Structure & copy
- A gate banner states this screen **extends the existing `/universe` route — no new route in S1** (§22.3 / R9).
- **Hard filters** shown as four tags: `ADV ≥ $40M`, `IBKR short locate + borrow fee < 3% annualized`, `no earnings within 5 trading days`, `weekly SMA20 > SMA50 AND SMA20 slope(3w) > 0`.
- Operator caution list `SMTC · SITM · MSTR · CRWV · NBIS · BMNR` appears as `below_sma50` / watch, with the note that it is **enforced mechanically by the live gate**, not a hand-maintained UI blacklist (§15.2 #5).
- **Pool table**: symbol, tier, scope, verdict, reason codes, ADV, borrow fee, locate, earnings, weekly bars. **Every symbol stays visible** with a verdict and reason codes; unsuitable rows are **never silently filtered out**.
- Scope filter (`all / active / watch_only / optional`) is explicit: when it hides rows, a banner states exactly how many are out of view and that they still exist with their reason codes.
- Tier-4 `WATCH_ONLY` and Tier-5 `0.5× RECORDED, NOT APPLIED` are explicit badges, never applied silently.
- `unknown` borrow fee / short locate / earnings values render as *unknown* (italic, muted) — **never `false` as a guess**, never a blank cell (§22 R6–R7 / R9).
- Honest-values card explains `adjustment_unavailable ⇒ no_data`, `history_short`, `below_sma50`, `earnings_near` (I1).

## Interactions
- Scope chips filter the table with a visible hidden-row count and an honesty banner.
- "the four gates" → `Athena.panel`; "unknown ≠ false" → toast.

## Invariants honoured
I1 honest states · I11 account isolation (not a per-symbol concern here, but no account id is hard-coded) · I12 togglable config retained · I13 single strategy · I14 realtime fabric retained.

## Deliberately absent
No new route; no hand-maintained blacklist; no silent filtering; no `false`-as-a-guess for unknown values; no applied `0.5×` scoring; no mobile layout (G7).

## Fixtures
`AthenaSMA.fixtures.universe` — 12 rows: 4 suitable, 6 Tier-4 watch_only, 1 Tier-5 optional, 1 `adjustment_unavailable`. `104/252` weekly bars indicate 2y of data is still accumulating.
