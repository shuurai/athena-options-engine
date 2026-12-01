# Athena · Design ideation

Offline HTML mockups for **Athena Options Engine** control surfaces.  
Visual language adapted from `reference/design` (Naviator tokens) — that folder is **gitignored**; copy standards from there locally.

## How to view

Open [`index.html`](./index.html) in a browser (no build step).

## Canvases

| # | Screen | Purpose |
|---|--------|---------|
| 0 | [Design base](./00-m0-design-base/) | Tokens + components + toast/modal/panel/loading demos |
| 1 | [Cockpit overview](./01-cockpit-overview/) | NLV/P&L charts, IB slots, health, watchlist sparklines |
| 2 | [Draft approve](./02-draft-approve/) | HITL draft queue, confirm modals, toasts |
| 3 | [Ephemeral control](./03-ephemeral-control/) | One-time Approve / Amend web page, TTL drain |
| 4 | [Settings](./04-settings-risk/) | IBKR, iTick, news API, AI API, notify, strategy shape |
| 11 | [Risk control](./11-risk-control/) | Risk profiles plus limits and approval privilege |
| 5 | [NFR phase board](./05-nfr-phase-board/) | Phase rail, IVR chart, phase distribution |
| 14 | [Strategy](./14-strategy/) | Editable system and execution prompts. Intent is per symbol on Universe |
| 13 | [AI audit](./13-ai-audit/) | Latency, tokens, call meta, and the JSON response |
| 6 | [Telegram link](./06-telegram-connect/) | Settings page: login widget or one-time start link |
| 7 | [News wash](./07-news-wash/) | Density/source charts, event modals, manual ingest |
| 8 | [History](./08-history/) | 6-month ledger, filters, row modals, CSV export |
| 12 | [Positions](./12-positions/) | IBKR stock and option book, filters, row detail |
| 9 | [Universe](./09-universe/) | Symbol pool, tactic toggles, screening profile |
| 10 | [Accounts](./10-accounts/) | Switch active IB account, per-account toggles |
| 15 | [A · SMA cockpit](./15-sma-cockpit/) | Live case board: shape sparklines, state chips, path sub-phases, secondary rail |
| 16 | [B · Current week](./16-sma-current-week/) | 2y adjusted weekly bars, SMA20/50, WTD preview, qualitative entry band, data states |
| 17 | [C · Comparison](./17-sma-comparison/) | **Core asset.** Ghost-car frame comparison, scrubber, forecast fan, score breakdown |
| 18 | [D · Case library](./18-sma-library/) | Six facet families, on-demand frame film, overlay, weekly drift, cold start |
| 19 | [E · Universe](./19-sma-universe/) | Extends /universe: tier, scope, verdict, reason codes, unknown ≠ false |
| 20 | [F · Trade request](./20-sma-trade-request/) | Risk-derived qty, heat dashboard, approval gate, bounded verbal AI note |

Each canvas: `index.html` (visual) + `spec.md` (structure & copy).

## Athena SMA · round-1 mocks (booklet 16 §24)

Six new critical screens (A–F) for the single `sma-weekly-v1` strategy, canvases **15–20**.
Authority: [`docs/plan/16-athena-sma.md` §24](../docs/plan/16-athena-sma.md) — status
`CONSOLIDATED, NOT APPROVED`. These are **design ideation fixtures, not implementation**;
S1–S6 phase gates are unaffected, and canvases 01–14 are retained foundations and untouched.

**What the round makes visible**

- **Shape first, numbers second** (P0): the price-path shape is the primary object; numbers are a
  secondary annotation rail. `RE_TEST` / `GRIND` path sub-phases are first-class visual tags.
- **Ghost-car comparison** (screen C): live case on top, Top-10 library cards below on **exactly
  one canonical `viewBox` and one fixed ATR-relative domain**, with future frames drawn as dashed
  ~35% ghosts. A vertical "zipper" marks case-day `N`; the legend carries an anti-look-ahead statement.
- **Honest states everywhere**: `insufficient_library`, `no_data`, `adjustment_unavailable`,
  `history_short`, `below_sma50`, `data_mismatch`, `unknown`. Cold start and empty states are
  first-class designed screens, not afterthoughts.
- **Preview discipline**: the week-to-date bar is visually distinct and never changes state.
- **Colour semantics (U6)**: price uses the CN convention 涨红 / 跌绿 via new
  `--ath-price-up` / `--ath-price-down` tokens; strategy P&L gets a separate palette
  (`--ath-pnl-gain` / `--ath-pnl-loss`) so "green" never means both "price fell" and "made money".
  Existing `--ath-up` / `--ath-down` are untouched.
- **Bounded AI**: screen F carries a short, subordinate **verbal** note on the SMA20 entry signal
  only; news is an information lens with no trading affordance.

**Shared primitives (additive, registered)**

- [`shared/sma.css`](./shared/sma.css) — fixture bar, state chip, path tag, case card, frame canvas,
  ghost legend, scrubber, fan chart, honest state, weekly bars, colour map, AI note, news lens,
  approval gate, reduced-motion path.
- [`shared/sma.js`](./shared/sma.js) — `AthenaSMA.frame()` (identical axes), `spark()`, `fan()`,
  `weekly()`, and deterministic `fixtures`. Exposed as `window.AthenaSMA`.
- Tokens added to [`tokens/tokens.css`](./tokens/tokens.css) only; canvases 01–14 and
  `console.css` / `athena.js` are unchanged.

Every SMA canvas shows an **`IDEATION FIXTURE — not live account data`** bar so mock numbers are
never mistaken for engine output.

## Interaction layer

[`shared/athena.js`](./shared/athena.js) provides:

- `Athena.toast(title, sub, kind)` — ok / err / info / warn
- `Athena.modal({ title, body, footer })` — sharp-corner dialog
- `Athena.panel({ title, body })` — right slide-in
- `Athena.confirmAction(title, body, onConfirm)` — gated confirms (halt / approve / privilege)
- `Athena.simulateLoading(el, done, ms)` — shimmer + spinner
- `Athena.sparkline(el, values, opts)` / `Athena.bars(el, values, opts)` — inline SVG charts
- `Athena.DATA` — 6-month fixtures (NLV weekly, premium, P&L, IVR, trades, win rate)
- `Athena.historyRows(n)` — generated fill ledger

Buttons with `data-action="approve|reject|halt|save|ops|backup|amend|link"` toast automatically; `approve` and `halt` open confirm modals first.

## Rules

- Realistic trading copy and numbers (ideation fixtures — not live account data).
- Use [`tokens/tokens.css`](./tokens/tokens.css); register new colors there first.
- Angled UI: sharp corners (2–6px), clipped accents, dark console default.
- IB account id is **masked / configurable** in UI — never treat one hard-coded account as product truth.
- **SMA Dashboard (canvas 21) is self-contained (§32 / R5).** It repurposes the engine `Iris` page as a one-row-per-stock monitoring board: `2fr/1fr` grid, left = 52-week rolling window (weekly bars + four MAs), right = most-similar library case. Four moving averages in Finviz colours — **SMA10 blue `#4da3ff`, SMA20 purple `#c084fc`, SMA50 orange `#ff8f1f`, SMA200 yellow `#facc15`** (this supersedes the white-SMA20 of §29/§31). The bottom `COLOR & LINE SEMANTICS` legend is English-only with no explanatory paragraph; every chip is a clickable `<button>` that toggles its layer across **all rows** via one `hide-*` class on the board. It is **not** fed by `inline_assets.py` (that pipeline covers canvases 15–20) — it is a fresh, self-contained canvas with its own inline CSS/JS and its own 260-week synthetic series (208-week warm-up so SMA200 is honest).
- SMA canvases (15–20): price direction follows the **CN convention 涨红 / 跌绿**; strategy P&L uses the separate `--ath-pnl-*` palette. Reuse `shared/sma.css` + `shared/sma.js`; **no new framework, build step or dependency**.
- SMA canvases (15–20) are **standalone**: `shared/console.css`, `shared/sma.css`, `tokens/tokens.css`, `shared/athena.js`, `shared/sma.js` and the logo are inlined as a verified snapshot so each `index.html` renders from an isolated artifact-card root, `file://`, or a static server. The files under `shared/` / `tokens/` remain the **single source of truth** — after editing any of them, run `python3 shared/inline_assets.py` to regenerate, then `python3 shared/inline_assets.py --check` to verify (`apps/orchestrator/tests/test_sma_standalone.py` guards this). Canvases 01–14 keep the relative-asset pattern.
- Every SMA canvas carries an **`IDEATION FIXTURE — not live account data`** bar (G8).
- Case frames carry a **per-week vertical ruler** (§27 / R1): one faint hairline per week slot, every 4th marginally brighter, drawn behind all shapes with no SVG text or numbers. `AthenaSMA.frame()` emits it; `weekly()` / `fan()` deliberately do not. The HTML axis-label legend explains it (`1 line = 1 week`).
- Case frames carry **three toggleable layers** (§28 / R2): weekly OHLC bars in the same ATR space (a wick reaching SMA20 = the week's low touched it), a first-class cyan SMA20 line at `y = 0`, and a violet SMA50 curve. `frame()` always emits all three; visibility is CSS-driven by a single `body.hide-bars|hide-sma20|hide-sma50` class, so `AthenaSMA.initLayers()` gives each frame-bearing screen (15–18) exactly one helper that governs the live frame, ghost cards and panel bodies with no re-render. Screens 19–20 have no case frames and deliberately carry no helper. Bars are CN-coloured 涨红 / 跌绿 (U6), observed weeks only — the future stays a dashed ghost line (I2). The price-space 2y weekly chart on screen 16 is unchanged.
  - **Superseded in units/colour by §29 / R3:** the ATR axis is now **percentage distance from SMA20** (`(value − SMA20)/SMA20 × 100`) on a fixed `−25% … +40%` domain with `viewBox="0 0 300 150"`; **SMA20 = white, SMA50 = orange** (Finviz, `#ffffff` / `#ff8f1f`), T0 = yellow. The bar stack is a hurdle ABOVE the line and only 2–3 retest weeks cut through its top; SMA50 is a long slow wave ~15–19% below, crossed 10–20 weeks later and therefore never reached inside the frame. The §28 toggle mechanism is untouched. **ATR remains the unit for risk maths** (stops / sizing, §7.1) — percentage is a display normaliser only.
- **The SMA20 hurdle is never occluded (§30 / R3a):** SVG paints in document order, so `frame()` emits the white SMA20 line **after** `<g class="sma-bars">` (before the observed path), as one continuous 2px solid line. A retest bar is then visibly bisected by it. Non-retest bars (open and close both above the line) have their wick low floored at **`>= +1.5%`**, leaving a visible gap; only the 2–3 designated retest weeks may cut through. The `PATH` descent is steep (`22 → 14 → 5`) and the pierce shallow, so bars do not linger on the line. The screen-16 **price-space** 2y weekly chart is a separate coordinate system and was the worst offender: `weeklyFixture()` puts SMA20 at `close − 11 ± 0.6` and SMA50 at `close − 20 ± 0.8`, leaving **≥10.3px** below every candle body and ≥16.5px between the MAs (an earlier `close − 6.5` pass still grazed the candles). `weekly()` still draws the MAs over the candles so they stay visible. Guards measure the **emitted SVG in pixels**, not fixture price units — price units are meaningless against an auto-scaled domain. The WTD PREVIEW bar stays hollow/dashed and is deliberately painted last (I3).
- **SMA20 and SMA50 are real moving-average curves that price cuts through (§31 / R4):** the whole "flat zero-line SMA20 + unreachable SMA50" model of §29/§30 is superseded. The vertical axis is now **percent change from week 0** (`(close / close[0] − 1) × 100`), `−15% … +40%`, `viewBox 300×150`, **`TOTAL = 52` weeks**. `frame()` emits SMA20 (white) and SMA50 (orange) as `path` curves computed from a 60-week-warmed trailing mean, so the weekly price **cuts through** SMA20 on the pullbacks (~11 crossings) and **through SMA50** on the deep correction (2 crossings, down + recovery). The §29 "SMA50 zone band" rect and the flat SMA20 `<line>` are removed; SMA50 is a first-class crossing line. Finviz colours (SMA20 white `#ffffff`, SMA50 orange `#ff8f1f`, T0 yellow) and the §28 toggle / CN 涨红/跌绿 bars are unchanged. ATR remains the risk-maths unit only.
