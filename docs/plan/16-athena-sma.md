# 16 — Athena SMA: Single-Strategy Simplification Proposal

**Status**: **APPROVED (2026-11-28, operator ruling)** — D1–D8 all at recommended defaults + operator amendment A1 (§14). Approval authorizes the phased order in §12, each phase still with its own contract → implementation → verification → independent commit/rollback. Nothing in this record is itself an implementation batch. This booklet plans only; it authorizes **zero implementation, zero migrations, zero deletions** until the operator approves §11 decision points and the phased order in §12.
**Evidence cut**: 2026-11-28, code baseline `21fb6de` (branch `strategy/sma20-sma50-crossover`), booklets 00–15 as current truth.
**Operator directive (2026-11-28)**: Athena has become too complicated — too many strategies, too many distractions. Keep the foundation (Iris, event stream, drafts/approvals, IBKR plumbing, news lens, togglable configs, account controls), remove everything strategy-related that is not the weekly SMA strategy, and rebuild around one machine: **case library → frame comparison → forecast → trade request → approval**.
**Supersedes (upon approval)**: booklet 15's Strategy 3 frozen subset (§22.3 / `s3-shadow-v1`) and its `eval-v1` go/no-go gate. They remain as historical verbatim records; the strategy defined here is a **new contract**, not an amendment smuggled into the old one. N3 canonical news read model (activated `C-20261126-1`) is **kept** — news stays as an information lens only.

---

## 1. Goal and non-goals

### 1.1 One sentence

Turn Athena into a single-purpose tool: **monitor the universe, detect weekly-SMA hill/retest cases, compare each live case frame-by-frame against the finished case library, forecast path and risk, and emit one trade request per signal into the existing approval flow.**

### 1.2 Goals

1. One strategy only: weekly SMA20/SMA50 hill → SMA20 retest → SMA50 target (§2).
2. A **case library** built from history (IBKR weekly data, 2 years per symbol where available) plus every live case as it completes.
3. **Frame-exact comparison**: live case at case-day N is compared against library cases truncated to their first N frames, with library futures rendered as ghost frames (§6).
4. A visual, animated console: strategy panel → per-stock case detail → comparison canvas (§9).
5. Daily run at end of US market day; intraday event stream kept for live day → week-bar → comparison updates (§8).
6. Risk/exposure computed exactly for this strategy (heat, MAE-derived stop, tag caps, beta) and nothing else (§7).
7. Per-account strategy toggle across the 3 accounts; operator intends to use account 3 (§7.4).
8. AI agent retained **strictly** as a verbal recommender on SMA20 entry signals (§5.3).

### 1.3 Non-goals (explicit removal, §4)

- NFR wheel strategies, Strategy 1/2/3 v2 semantics, options tactics (CSP/CC/strangle/rolls), IV-rank/DTE/option-chain strategy logic, Guardian escalation strategy coupling, advisor trade recommendations, simulation engines unrelated to this strategy.
- AI news analysis / AI-based trade recommendations other than §5.3.
- Unrelated risk configuration surface (§7.5).

### 1.4 Kept foundations (do not remove)

- IBKR gateway/client plumbing, pacing, market-data storage (`market_bars`, `calendar_marks`), migrations discipline.
- Canonical news read model + news pages (information lens only; no strategy coupling).
- `strategy_events` + SSE + Iris event-driven graph/animation (P2 deliverable) — reused as the live update fabric.
- Unified drafts / approvals / orders, account isolation, `decide()` gates, Telegram notifications.
- Settings toggle framework, account-level controls, backup/migration/ledger discipline.

---

## 2. Strategy contract (machine rules, `sma-weekly-v1`)

All parameters below are frozen at approval time; changing any of them later requires a new version (`sma-weekly-v2`), never a silent edit.

### 2.1 Inputs and bars

- **Weekly bars** from IBKR (`whatToShow=TRADES`, weekly, `duration=2 Y` where available; fewer accepted with an explicit `history_short` flag).
- SMA on **weekly closes**; a week counts only when **completed** (last expected session done). In-progress week-to-date values are shown on screens as *preview*, never used for state transitions.
- Adjustment: adjusted prices only; every case/frame records `adjustment_basis`; missing adjustment ⇒ `no_data`, never silently raw (inherited from booklet 15 Q8/Q14).
- **Daily bars** (1 year) pulled alongside for: frame granularity (§6), gap/stop realism, and the live day → week-bar build (§8).

### 2.2 State machine (per symbol, no "failure" terminal state)

| State | Enter when (all conditions) | Meaning |
|---|---|---|
| `IDLE` | SMA20 ≤ SMA50, or SMA20 slope ≤ 0 | Watching, no case |
| `WATCH` | SMA20 > SMA50 **and** SMA20 slope > 0 (3-week linear regression) **and** price above SMA20 | Hill forming |
| `SETUP` | First touch from above: weekly low ≤ SMA20 × 1.01 (1% tolerance) | **Case opens**, frames begin |
| `TRIGGERED` | That week closes below SMA20 (bearish confirm) | Entry signal; simulated entry = next week open |
| `IN_TRADE` | Entered, not closed | Updated every trading day (frame) |
| `RE_TEST` | Sub-phase: second rally that fails to reach SMA20, then turns down | Same case, tagged path |
| `GRIND` | Sub-phase: price grinds around SMA20, hill re-forms later | Same case, tagged path |
| `SUCCESS` | Weekly low ≤ SMA50 | Case completes → library |
| `EXTENDED` | > 26 weeks to reach SMA50 | SUCCESS + `LONG` duration label |

- `RE_TEST` and `GRIND` are **sub-phases, not new cases and not failures**. The library records the *path shape* of every case.
- There is no `STOPPED` terminal in the case taxonomy. Risk control (stop-loss) is a **trade-level** decision (§7), separate from case path recording. A case that stops the trade out continues to be tracked to its SMA50 outcome for library purposes, tagged `STOPPED_OUT_THEN_SUCCESS` if applicable — the library learns from the full path, the P&L ledger records what the risk rule did. (Decision point D3.)

### 2.3 Labels

- Duration: `SHORT(<8w)` / `MID(8–16w)` / `LONG(16–26w)` / `EXTENDED(>26w)`.
- Path: `CLEAN_DROP` / `RE_TEST_DROP` / `GRIND_THEN_DROP` / `SLOW_GRIND`.
- Hill: `SHARP_HILL` / `WIDE_HILL` / `DOUBLE_HILL`.
- Environment: `HIGH_VIX(>25)` / `LOW_VIX` / `MARKET_CRASH` / `SECTOR_ROTATION`.
- Narrative (existing symbol tags reused): `AI_SEMIS` / `AI_SOFTWARE` / `MEGA_CAP` / `EV` / `DEFENSE`.
- Touch style: `PIERCE` (one bearish weekly candle) / `STEPS` (multi-week grind down) / `GAP` / `UPPER_WICKS`.

### 2.4 Universe suitability (which symbols "fit" this strategy)

A symbol is `suitable` only when all hard gates pass; each verdict carries reasons and is recomputed on the daily run:

| Gate | Rule (proposed default) | Reason surfaced when failing |
|---|---|---|
| History | ≥ 60 completed weekly bars (2y target, 1.2y minimum) | `history_short` |
| Liquidity | **20-session average dollar volume ≥ $40M** (operator-superseded 2026-11-28, was $500M; §15) | `thin_liquidity` |
| Price | ≥ $5 | `penny` |
| Data health | Gap audit clean on the SMA window (reuse P4 `gap_audit`) | `internal_gap` / `halt` / … |
| Shortability (D1 = short stock) | **IBKR short locate available AND borrow fee < 3% annualized** (operator-specified, §15) | `no_borrow` / `borrow_expensive` |
| Strategy evidence | ≥ 1 historical hill in the pulled window | `no_prior_hill` |
| Earnings proximity (live gate) | **No earnings within 5 trading days** before entering the live Case engine (operator-specified, §15) | `earnings_near` |
| Strategy state (live gate) | Weekly SMA20 > SMA50 AND SMA20 slope(3w) > 0 before a case may open (= §2.2 WATCH precondition; a symbol below its weekly SMA50 is **watch-only**, not active) | `below_sma50` / `slope_down` |

Suitability is a **displayed property**, not a hidden filter: unsuitable symbols remain visible with their reason codes.

---

## 3. Data layer (IBKR + cache)

### 3.1 Pull spec

- Weekly: 2 years per suitable symbol (universe-wide), `endDateTime` after close so the current week is complete only when it actually is.
- Daily: 1 year, same symbols, for frames and the live day→week build.
- Context: VIX weekly/daily, SPY weekly, sector ETF weekly (existing symbol facts map sector), earnings dates into `calendar_marks` (`EARNINGS` kind — currently absent, **new data dependency**).
- Pacing: single long-lived connection + request queue, ≥3 s between historical requests, exponential backoff on failure; pacing violations are the #1 IBKR ban cause.
- Incremental updates: unique key `(symbol, timeframe, date)`; daily run pulls only the tail.

### 3.2 Stored fields (per bar)

Raw OHLCV + derived: SMA10/20/50, SMA20 slope (3w), `(SMA20−SMA50)/SMA50`, distance-to-SMA20 %, distance-to-SMA50 %, ATR14(weekly), weekly return. Context: VIX close, SPY weekly return, sector ETF weekly return, earnings-week flag, dividend-week flag.

### 3.3 Reuse vs new

- **Reuse**: `market_bars` (ib-daily store exists), `trading_calendar.py` (ET sessions), `gap_audit.py`, `weekly.py` (ISO aggregation, completed-week rule) from booklet 15 P4 — these are strategy-agnostic plumbing and stay.
- **New**: weekly bar persistence for the pulled window (today `market_bars` holds daily only), `EARNINGS` calendar marks ingestion, case/frame/features tables (§10).

---

## 4. Simplification plan (do this FIRST, before any new strategy code)

Phase order is deliberate: **remove → stable base → then build**. No new strategy code ships on top of the old strategy pile.

### 4.1 Removal inventory (each line = one independently committable batch, contract-first)

| Area | Action | Notes |
|---|---|---|
| NFR wheel strategies (Strategy 1/2 v1 wheel phases, tactics CSP/CC/strangle/roll) | Remove strategy logic + UI | Keep generic position/draft views |
| Booklet 15 Strategy 3 shadow (`strategy3.py`, `s3-shadow-v1` Iris nodes) | Remove | Superseded by `sma-weekly-v1`; history kept in git |
| Options strategy surface: IV rank, DTE targets, option plans/choices, chain-driven drafts | Remove | `iv_marks`/`chain_marks` tables stay dormant (no migration deletion in simplification batches) |
| Advisor trade recommendations / mock signals | Remove | News lens stays |
| Guardian strategy coupling (escalation into strategies) | Strip to risk-monitor only if kept at all (D6) | Guardian as pure monitor is optional |
| AI news analysis / DSH sentiment strategy inputs | Remove strategy coupling | News display stays; DSH becomes unused → remove |
| Simulation engines unrelated to SMA cases | Remove | SMA case simulation is new code |
| Unrelated risk settings (IV/DTE/strangle/tactic flags) | Remove from settings UI + payload | Migration for payload cleanup only with its own contract |

### 4.2 What remains after simplification (the "base")

Ticker monitoring (prices, news lens), positions/orders/drafts/approvals, account controls, settings toggles, Iris shell with event animation, backups, Telegram. **Zero strategies.** This base is the verified checkpoint before SMA work starts.

### 4.3 Removal safety

- Each removal batch: full test suite + honest test-count delta, no behavior claims without evidence, ledger entry, independent rollback.
- No table drops in simplification batches; orphaned tables are listed in a debt register and dropped (if ever) in a separate migration batch.

---

## 5. New strategy components

### 5.1 Case engine

- **BacktestScanner**: scans the pulled 2-year window per suitable symbol, generates historical cases with full frame sequences and labels. This seeds the library before any live signal is trusted.
- **LiveScanner**: runs at end of US market day: (a) advance open cases (new frame, sub-phase detection, SUCCESS check); (b) detect new `WATCH`/`SETUP`/`TRIGGERED` across the universe; (c) write completed cases into the library.
- Case = directory of record: `meta.json` (labels, versions, params), frame series (DB), features vector series (DB), charts rendered on demand from stored parameters (no PNG hoarding).

### 5.2 Similarity engine (frame-exact, §6)

Runs on the daily run and on-demand from the console. Produces Top-10 with per-case score breakdown, `match_confidence`, and the forecast aggregate (§5.4). Minimum library size gate: similarity outputs stay `insufficient_library` until ≥ 50 completed cases (recommendation; D5).

### 5.3 AI agent (kept, strictly bounded)

- Input: the current case's computed facts (state, similarity Top-10 stats, forecast distribution, risk numbers, red flags) — **never** raw freedom to invent levels.
- Output: a short verbal recommendation on the SMA20 entry signal: what the shape resembles, what the matched cases did, what the risk numbers say, what to watch next. No numeric invention; all numbers quoted from the engine.
- Forbidden: any other strategy advice, news-based trading calls, price targets not derived from the case aggregate.

### 5.4 Forecast

- Primary: from Top-10 matched cases' futures — distribution of time-to-SMA50 (median + IQR), expected RE_TEST/GRIND counts, MAE distribution, R-multiple distribution.
- Secondary (screen fan lines for the next days/weeks): linear extension of SMA slopes + residual bootstrap on the symbol's own weekly returns (5/50/95 percentiles). Displayed as **fan**, never a single line.
- Derived outputs: expected holding period, take-profit zone (SMA50 path, using only values known at each frame), suggested stop from matched-case MAE distribution, expected R weighted by similarity, confidence (`LOW/MID/HIGH` from match count + dispersion).

---

## 6. Frame comparison contract (the core visual asset)

### 6.1 Frame definition

- A **frame = one trading day of a case**, starting at `SETUP` (case-day 0). Each frame stores daily OHLCV + the weekly-SMA context known at that day + normalized feature vector.
- `T0` anchor for alignment = `TRIGGERED` day when it exists; pre-trigger frames numbered negatively. (If the operator prefers anchoring at SETUP, say so — D2.)
- Cases run on **trading-day indices** (case-day N), not calendar dates and not week numbers. "Today is the 4th day of the case" ⇒ live case has 4 frames.

### 6.2 Normalization (cross-symbol comparability)

Per-frame vector, all relative — no dollar amounts:

```
(close − SMA20)/ATR,  (SMA20 − SMA50)/SMA50,
SMA20_slope_3w/ATR,   SMA50_slope_3w/ATR,
volume/SMA20_volume,  (high − low)/ATR,
close_position_in_range,  RSI14
```

### 6.3 Matching

- Compare the live case's frames `0..N` against each library case's frames `0..N` (**overlap only; library futures never influence the match**).
- Per-frame cosine distance; weighted mean with recency weights (recent frames matter more; trigger-adjacent frames double-weighted).
- Optional ±2-frame sliding window to absorb small rhythm offsets (replaces DTW; simpler, day-exact by default).
- Score breakdown exposed per case; `match_confidence` = separation between Top-1 and the rest.

### 6.4 Rendering (ghost-car comparison)

- **Top**: the live case, N frames, full color.
- **Bottom**: Top-10 similar cases, each rendered with **exactly the same N-frame window and the same aspect ratio/scale** as the live card (identical axes normalization so shapes are visually comparable).
- Each library card additionally shows its **future frames (N+1 … completion)** as **dashed/ghosted** lines — the "ghost car" ahead. Ghost opacity fixed (e.g. 35%), visually distinct from the solid past.
- Cards animate on new frames via the existing SSE event fabric; no fake motion — movement only on real events.
- Clicking a library card opens that historical case's full path with its labels and outcome stats.

---

## 7. Risk, exposure, accounts (kept but cut to this strategy)

### 7.1 Per-signal math

```
Notional = entry × qty
Risk     = |entry − stop| × qty        # 1R, stop from matched-case MAE distribution
Heat     = Risk / NAV
BetaNot  = Notional × β(SPY)
qty      = floor((NAV × target_heat) / |entry − stop|)
```

### 7.2 Portfolio caps (proposed defaults, all settings-togglable)

- Per-signal heat default 1% NAV (D4); tag caps: sector ≤ 8–10%, theme ≤ 6–8%, total heat ≤ 20–25%, beta-weighted ≤ 30%.
- Red flags on every request: earnings within N days, VIX > 30, same-tag exposure already present, borrow fee high, gap risk.
- Forecast discounts: `E[R] × VIX factor × earnings factor` (VIX>30 → 0.5, earnings week → 0.7).
- Score for ranking: `E[R] × confidence / Heat × fit`.

### 7.3 TradeRequest (reuses existing drafts/approvals)

Symbol, direction, qty (risk-derived), entry method (GTC limit at pullback level vs market — D1/D3), stop price + type, TP zone (SMA50), Top-3 match summary + conditional stats + expected R + expected duration, before/after portfolio heat/beta, red-flag list. Approve/amend/reject stays exactly as today (every exit its own approval, per prior ruling).

### 7.4 Accounts

- Strategy toggle per account (3 accounts), any subset enabled; operator default: **account 3 only** once available.
- Per-account NAV and heat budgets; account isolation rules unchanged.

### 7.5 Removed risk surface

IV-rank minimums, DTE bands, strangle/tactic parameters, option-margin percentages, roll rules, profit-take percentages of option tactics, and every other non-SMA risk knob.

---

## 8. Daily operating loop and realtime

- **Main run**: after US close (e.g. 17:00 ET, ET-calendar anchored, DST-safe via existing scheduler patterns): pull tails → rebuild week bar → gap audit → advance cases → new signals → similarity → forecast → risk → TradeRequests → notifications.
- **Intraday (kept)**: existing event stream updates the current day → week-to-date bar → preview frame on screens, with forecast fan lines for the coming days. Preview values are visually marked as preview; they never trigger state transitions.
- **Weekly report**: open-case progress, new signals, Top-10 matches, portfolio heat dashboard, completed-case review with conditional-stat drift.

---

## 9. Console / visual spec

1. **Strategy panel** (new Iris page section): one card per symbol currently in `WATCH/SETUP/TRIGGERED/IN_TRADE` — state chip, case-day, predicted time-to-SMA50 (median + IQR), TP zone, risk/heat, expected R, confidence, red flags. Animated state transitions on real events only.
2. **Case detail** (click a card): comparison canvas per §6.4 (live on top, 10 ghost cards below, same ratio), frame scrubber, per-frame numbers drawer, similarity score breakdown, forecast fan chart.
3. **Library browser**: completed cases filterable by labels (path/duration/hill/environment/narrative), each with its frame film and outcome stats.
4. **Suitability list**: every universe symbol with its gate verdicts and reason codes.
5. Empty/honest states everywhere: `insufficient_library`, `no_data`, `adjustment_unavailable`, `no_borrow` — never fabricated values.

---

## 10. Data model (new tables only after ruling; migrations numbered at implementation time, no pre-allocation)

| Table | Contents |
|---|---|
| `sma_cases` | case id, symbol, setup/trigger/close dates, state, labels[], versions (`sma-weekly-v1`, factor version), adjustment_basis, outcome stats |
| `sma_case_frames` | case id, case-day index, daily OHLCV, weekly-SMA context snapshot, normalized vector, preview flag |
| `sma_case_features` | precomputed hill/touch/retest/grind descriptors per case |
| `sma_matches` | daily snapshot: live case → Top-N library case ids, scores, confidence |
| `sma_signals` | TradeRequest payloads linked to existing drafts/orders |
| `sma_universe_verdicts` | daily suitability gates per symbol |

Reuse: `market_bars`, `calendar_marks`, `strategy_events`, drafts/approvals/orders, settings/accounts. News tables untouched.

---

## 11. Decision points for the operator (recommended defaults; answer "use recommendations" to accept all)

| # | Question | Recommended default |
|---|---|---|
| D1 | Instrument: short stock (per the strategy discussion) vs capped-risk put spread? | **Short stock**, borrow fee + shortability gates on; put spread as a later version |
| D2 | Frame anchor: `TRIGGERED` day vs `SETUP` day? | **TRIGGERED** when it exists, pre-trigger frames negative; SETUP anchor fallback before trigger |
| D3 | Entry execution: next-day market vs GTC limit at pullback level? | **GTC limit at pullback level** (your habit), market fallback flag per request |
| D4 | Per-signal heat | **1% NAV**, stop from matched-case MAE distribution |
| D5 | Minimum library before similarity drives signals | **50 completed cases**; below that, signals render `insufficient_library` and no TradeRequest is emitted |
| D6 | Guardian: keep as pure risk monitor or remove? | **Keep as monitor only**, strip all strategy coupling |
| D7 | History depth: 2y as requested, or 2y now + optional 5y backfill later? | **2y now**, 5y as a separate data batch if library < D5 |
| D8 | Does the old `eval-v1`/`s3-shadow-v1` removal need its own sign-off? | Treated as **approved by this booklet's approval** (it is the explicit "forget the old frozen strategy 3" directive) |

---

## 12. Phased order (each phase = contract → implementation → verification → independent commit/rollback)

| Phase | Content | Exit gate |
|---|---|---|
| **S0** | Simplification: §4 removal batches until only the base remains | Base runs with zero strategies; full suite green; honest count deltas |
| **S1** | Data layer: IBKR weekly/daily pull for universe, persistence, earnings marks, suitability verdicts | Live DB has real bars; suitability list visible; read-only dry-run then persisted with backup |
| **S2** | Case engine: BacktestScanner + case/frame/features storage + chart rendering | Historical library built from real data; case film viewable |
| **S3** | LiveScanner daily run + case completion into library + strategy panel | End-of-day run advances real cases; panel shows live states |
| **S4** | Similarity + forecast + ghost-car comparison canvas | Frame-exact Top-10 with ghost futures; forecast aggregates from real matches; `insufficient_library` honesty below D5 |
| **S5** | Risk/exposure + TradeRequest into approvals + per-account toggles (account 3 first) | Full request→approval chain on real signal; zero orders without approval |
| **S6** | AI verbal recommender (§5.3) + weekly report | Verbal output strictly quoting engine numbers |

Hard rules carried forward: no look-ahead (entry = next open / futures never leak into matches), survivorship care in the universe pool, adjusted prices only, no orders without approval, independent rollback per batch, ledger + memory per batch.

---

## 13. Open risks / things you haven't listed (for discussion, not blocking)

1. **Library cold start**: 2 years × ~20–40 symbols yields few dozen cases; D5's 50-case gate may force the 5y backfill (D7) earlier than expected.
2. **Short-specific costs**: borrow recall/fee spikes and buy-ins are real path events; the case engine should record them when short stock is the instrument.
3. **Earnings marks are currently absent** in the live DB — S1 must build this ingestion or earnings red flags stay `unknown`.
4. **Preview discipline**: intraday week-to-date preview must never leak into SMA state transitions (a known failure mode of "live-feeling" tools).
5. **Similarity overfit**: with small libraries, Top-10 confidence will be noisy early; confidence must be displayed, not hidden.
6. **Operational**: IB Gateway scheduling and the two known startup blockers (load_active ordering, backup prune) remain a separate ops round; S1 needs a documented gateway runbook.
7. **Branch**: all SMA work happens on `strategy/sma20-sma50-crossover`; simplification batches S0 are proposed to run on the same branch to keep main stable until S0+S1 land.

---

*Product design reference; confirm implementation details against compliance and operational requirements before execution.*

---

## 14. Approval record (2026-11-28, `C-20261128-2`)

### 14.1 Ruling

Operator: **"Use recommendations and we will just find more stocks suitable to build cases library."**

- **D1–D8: all approved at recommended defaults** (§11): short stock instrument with borrow gates; TRIGGERED frame anchor (SETUP fallback); GTC limit at pullback level with per-request market fallback; 1% NAV per-signal heat with MAE-derived stop; similarity silent below 50 completed cases (`insufficient_library`); Guardian kept as pure monitor; 2-year history first; old `eval-v1` / `s3-shadow-v1` retired by this approval.
- **Amendment A1 (universe expansion for cold start)**: when the completed-case count falls short of D5's 50-case gate, the remedy is **expanding the universe with more suitable symbols** (per §2.4 gates), not lowering the gate and not silently loosening suitability. D7's 5-year backfill remains available as a secondary remedy, but universe expansion is tried first. Universe additions are data-layer work inside S1/S2, each recorded with its suitability verdicts.

### 14.2 What this approval authorizes

1. **S0 simplification** may begin: removal contracts (§4) then implementation batches, on branch `strategy/sma20-sma50-crossover`.
2. Booklet 15's Strategy 3 frozen subset (`§22.3`, `s3-shadow-v1`) and `eval-v1` are **retired as forward contracts**; their records stay verbatim as history. `strategy3.py` and its Iris nodes are removed in S0, not amended.
3. Kept foundations are not negotiable: canonical news read model, SSE/Iris fabric, drafts/approvals/orders, account controls, settings toggles, P4 strategy-agnostic plumbing (calendar / gap audit / weekly aggregation).

### 14.3 What it does not authorize

- No migration numbers pre-allocated; new tables only with their own S-phase contracts.
- No orders without approval; no engine/7799 restarts as a side effect of documentation batches.
- No deletion of `news_events` (N4 remains a separate, unmade ruling).

---

## 15. Ticker universe (operator-supplied, 2026-11-28, `C-20261128-3`)

This is the working universe for the weekly SMA20 > SMA50 mean-reversion short scanner. It operationalizes amendment A1 (§14.1): the cold-start remedy is a concrete, tiered symbol pool. Tier membership is configuration; the §2.4 hard gates still decide daily `suitable` verdicts per symbol.

### 15.1 The pool

| Group | Symbols |
|---|---|
| **Core book** (already in live/paper rotation) | OKTA, U, MSFT, MU, TSLA, TWLO, SNOW |
| **Tier 1 — High-beta software / AI software** (best fit for hill + SMA20 retest) | CRWD, PANW, ZS, NET, DDOG, MDB, GTLB, TEAM, WDAY, HUBS, NOW, CRM, ADBE, INTU, SHOP, SQ/XYZ, PLTR, APP, RBLX, TTWO, ROKU, SPOT, DOCU, VEEV, FSLY, ESTC (+ core-book SNOW, OKTA, TWLO, U) |
| **Tier 2 — Semis / AI hardware** (higher beta, wider stops, earnings-sensitive) | NVDA, AMD, AVGO, MRVL, MPWR, TSM, INTC, SNDK, STX, WDC, LITE, COHR, MXL, SMTC, SITM, SWKS, QCOM, TXN, ADI, ON, MCHP, NXPI, ARM (+ core-book MU) |
| **Tier 3 — Mega-cap tech / Mag7-style** (slower, cleaner hills, ballast shorts) | AAPL, GOOGL, AMZN, META, NFLX, ORCL, IBM, CSCO, ANET, DELL, SMCI, STX (+ core-book MSFT, Tier-1 CRM) |
| **Tier 4 — High-beta narrative / EV / space / crypto-adjacent** (watch-only until §15.2 gate) | RIVN, LCID, NIO, XPEV, LI, RKLB, ASTS, LUNR, CBRS, COIN, MSTR, BMNR, HOOD, SOFI, NU, IONQ, CRWV, NBIS (+ core-book TSLA) |
| **Tier 5 — Non-tech ballast** (optional cross-sector diversification) | UNP, GE, CAT, BA, VLO, MPC, PSX, DINO, ANF, ELF, CROX, SN, ABNB, DAL, RCL, LLY, MRNA |

Aliases to normalize in the symbol master: `SQ` → `XYZ` (Block); `SNDK/STX/WDC` storage trio kept as separate symbols; duplicates across groups resolve to one symbol with multiple tier tags (tier tags feed the narrative/label system in §2.3).

### 15.2 Loading rules (operator-specified)

1. **Scanner universe at start = Tier 1 + Tier 2 + Tier 3** (~70 tickers after dedup). Sufficient for ~3–4 clean setups/year without overfitting.
2. **Tier 4 = `watch-only`** until the Case library has **≥ 100 completed cases** (separate, stricter gate than D5's 50-case similarity gate). Rationale: their beta is too fat for 1R sizing before the MAE distribution is known. Watch-only means: data pulled, frames computed, **no TradeRequests**.
3. **Tier 5 optional**; when enabled, weight them **0.5× in the scoring function** (they rarely produce the 20–30% moves this strategy models; their role is stopping Total Heat from being ~90% tech).
4. **Hard filters before any ticker enters the live Case engine** (§2.4, operator values): ADV ≥ $40M; IBKR short locate available + borrow fee < 3% annualized; no earnings within 5 trading days; weekly SMA20 > SMA50 and SMA20 slope(3w) > 0.
5. **Operator caution (recorded as a standing rule)**: names already below their weekly SMA50 or in freefall — called out: **SMTC, SITM, MSTR, CRWV, NBIS, BMNR** — belong in Tier 4 watch, not Tier 1/2 active, regardless of their listed tier. The strategy needs the hill above SMA50 first. Enforcement is mechanical via the `below_sma50` live gate (§2.4), not via hand-maintained list edits.

### 15.3 Consequences for the plan

- §2.4 liquidity and shortability gates superseded as marked in the table; earnings-proximity and strategy-state live gates added there.
- S1 (data layer) sizes its IBKR pull for **~70 active + ~18 watch-only symbols** (weekly 2y + daily 1y each), pacing budget accordingly (~90 symbols × 2 timeframes at ≥3 s/request ≈ 9–10 min minimum per full cycle; incremental daily tails are far cheaper).
- D5 unchanged (50 completed cases before similarity drives signals); the Tier-4 100-case gate is additive.
- Universe expansion under A1 is now concrete: if the library still falls short, add symbols from Tier 5 first (0.5× scoring), then reassess D7's 5-year backfill.

---

## 16. S0 removal contract (2026-11-28, `C-20261128-4`)

**Status**: frozen for execution. Every batch below is **contract → implementation → verification → independent commit/rollback**. No batch deletes data/tables; no batch restarts 7799/engine; no batch changes the canonical news read model.

### 16.1 Evidence (read-only survey, 2026-11-28)

- `packages/strategy-nfr/src/athena_strategy/`: 30 modules, ~10,956 lines. Strategy core = `agents.py`(1255) / `drafts.py`(2150) / `wheel.py`(1007) / `news.py`(620) / `dsh.py`(528) / `indicators.py`(515) / `manage.py`(508) / `advisor.py`(452) / `strategy3.py`(658) / `forecast.py` / `phases.py` / `budget.py` / `screener.py` / `iv.py` / `mock.py` / `simbars.py` / `pool.py` / `regime.py` / `screener.py` / `tags.py` / `types.py` / `classifiers.py` / `legacy_tactics.py` / `draft_facts.py` / `price.py` / `schemas.py` / `simbars.py`.
- **Keep (strategy-agnostic)**: `trading_calendar.py`(134), `gap_audit.py`(149), `weekly.py`(99) — explicitly kept in §1.4. `weekly.py` imports only `trading_calendar`.
- **Keep (approval base)**: `drafts.py` — `decide()` / `amend_view()` / `apply_amend()` / `expire_pending()` / `issue_link()` / `use_link()` are the approval/order gate reused by §7.3. Its wheel-tactic / option-plan / IV-rank internals are removed **inside S0d** as a surgical edit, not by deleting the module.
- **Main couplings**: `paper.py:run_paper_cycle()` imports `evaluate_watchlist`, `run_observe`, `run_signaled`, `slot_split_enabled`, `record_iv_marks`, `prepare_mock_orders`, `apply_cycle_budget`, `manage_book`, `ingest_news`; `loop.py` installs `dsh.set_score_listener`; `pages.py` has ~30 strategy imports and 22 GET routes; `console.py`/`guardian_view.py` import `advisor.today_signals`; `cockpit.py` imports `iv_rank`; `pulse.py`/`pages.py` import `simbars`; `telegram.py` imports `decide`, `draft_facts`, `news.store_manual`.
- **Strategy 3 shadow is fully isolated** to `strategy3.py`, `iris_view.py` (import + 2 nodes + 3 edges + 3 snapshot keys + `_p4_recompute` half + node state lines), and `test_strategy3_p4.py` (its last 2 of 5 test classes). ⇒ chosen as S0a (safest first).

### 16.2 Batch order (leaf → core → UI → acceptance)

| Batch | Scope | Key files | Verification gate |
|---|---|---|---|
| **S0a** | Remove Strategy 3 shadow | `strategy3.py` delete; `iris_view.py` surgical (remove `shadow_history` import, nodes `weekly_sma`/`strategy_3`, edges, `strategy3_*` keys, `_p4_recompute` shadow half, node-state lines); **split** `test_strategy3_p4.py` → `test_sma_plumbing_p4.py` keeps the 3 plumbing classes verbatim (calendar/gap/weekly), drops shadow + Iris-wiring classes; update `test_iris_p1.py` node/edge assertions | Full suite green with honest count delta; zero `strategy3` refs; zero `s3-shadow` refs |
| **S0b** | News strategy analysis / DSH / AI news coupling | `dsh.py` delete; `news.py` keep CRUD/dismiss (`ingest_url`, `store_manual`, `dismiss_event`) + drop wash/ingest strategy inputs; `loop.py` drop `set_score_listener`; settings `NewsSettings` strategy knobs (wash/earnings/sentiment) removed; AI news-analysis code path removed (AI kept only for §5.3 later) | News page + canonical read model unchanged; `news_read` AST suite green; no DSH refs |
| **S0c** | Wheel / options strategy engine + cycle simplification | delete `agents.py`, `wheel.py`, `phases.py`, `screener.py`, `indicators.py`, `iv.py`, `budget.py`, `manage.py`, `mock.py`, `simbars.py`, `forecast.py`, `advisor.py`, `legacy_tactics.py`, `screener.py`; **rewrite** `paper.py` into a data/monitor cycle (accounts → bars → drafts expiry → backup; no strategy emits), `loop.py` to match; strip `pulse.py`, `sim.py`, `cockpit.py`, `guardian_view.py`, `telegram.py` strategy calls; remove pages routes `/simulation /phase /volatility /audit /prediction /orchestration /strategy` (+ their POSTs) and their render functions; **keep** `/drafts /news /universe /history /history.csv /positions /orders /book /guard /iris /portfolio-analysis /accounts /risk /settings /skill`, `strategy_events` SSE, drafts rail | Zero strategy imports in loop/paper/pulse; route smoke on kept pages; drafts approve/amend/reject + account isolation regression; no orders without approval |
| **S0d** | Settings + risk surface | remove `StrategySettings`, `AdvisorSettings`, option/IV/DTE/tactic flags, `NewsSettings` remaining strategy knobs; **keep** account controls, watchlist, ib, notify, retain_local_days and any toggle framework; add per-account SMA strategy toggle + SMA risk fields only in S5 (not now); surgical trim of `drafts.py` internals | Settings load/seed/persist round-trip; `test_settings_layout` aligned; payload migration with its own contract |
| **S0e** | Zero-strategy acceptance | debt register of orphan tables (`iv_marks`, `chain_marks`, `option_plans`, `option_choices`, `mock_signals`, `advisor_signals`, …) — **no table drops**; final audit | Full suite green; `grep` proves no strategy modules imported from live cycle; Iris has no strategy nodes; ledger + memory |

### 16.3 Invariants for every batch

1. Canonical news (`news_read.SOURCE = CANONICAL`) untouched; `news_events` never deleted (N4 still unmade).
2. `strategy_events` + SSE + Iris event animation untouched (the live-update fabric for §5/§6).
3. Unified drafts / approvals / orders, `decide()` gate, account isolation untouched.
4. No migration / no table drops in S0; orphaned tables listed, not deleted.
5. Honest test-count deltas (removed tests = removed behavior, not hidden failures); every batch records `git diff --check`, ledger machine check, wheel.
6. Booklet 15 §29–§33 history verbatim; S0 supersedes the *forward* contracts only.

### 16.4 What S0 explicitly does NOT do

- No new SMA code, no new tables, no new Iris nodes, no IBKR changes — those are S1+.
- No `eval-v1` re-run, no N3 changes, no N4.

### 16.5 S0b interpretation rulings (2026-11-28, pre-implementation)

The §16.2 batch table above stays frozen. Read-only survey of the real dependency
graph found three places where its terse wording is ambiguous or conflicts with its
own verification gate; these rulings are recorded **before** any S0b edit and are
enforced by §18.

- **R1 — `dsh.py` delete vs. live imports.** `dsh.py` is not only the DSH news
  scorer: it also holds the generic multi-provider chat client used by
  `agents.py` (`chat`), `pool.py` (`classify_symbol`) and `test_rules.py`
  (`request_body`). `agents.py` is deleted in **S0c**, not S0b. Ruling: delete
  `dsh.py` as a module, relocate **only** the provider-neutral chat primitives
  into a new `ai_client.py` (a rename+trim, no new capability), and **drop, not
  relocate**, every news-analysis function: `enrich_sentiment`, `parse_scores`,
  `read_article`, `parse_article`, `_prompt`, `_article_prompt`,
  `set_score_listener` / `_hear` / `_score_listener`. `ai_client.py` is a
  temporary bridge; S0c removes its last consumer.
- **R2 — "keep `ingest_url`" vs. "AI news-analysis code path removed".**
  `ingest_url` is listed as CRUD to keep, but its only implementation is an AI
  `read_article` call. Ruling: keep `ingest_url` as an operator-triggered CRUD
  function but make it deterministic and AI-free — fetch the public page, match a
  watched ticker in the title/body, classify with the existing `score_title`, and
  store via `_insert_event`. `_post_news` no longer passes model/provider/token.
  The modal copy in `console.py` is corrected to stop claiming DSH writes the event.
- **R3 — wash settings vs. "News page unchanged" / "AST suite green".**
  `pages._news` (verification gate: news page unchanged) reads
  `wash_sentiment_below` / `wash_window_days`, and `tags_from_events` supplies
  `news.py`'s single `news_read.render()` site (verification gate: 17-site AST
  suite green) and reads all three wash knobs. Removing `NewsSettings` wash knobs
  in S0b would force a news-page rewrite and a 17→16 AST change. Ruling: S0b
  removes the **ingest-side strategy inputs** — the `enrich_sentiment` call and
  the `tags_from_events` loop inside `ingest_news` — but leaves the settings
  fields, `tags_from_events` and the `/news` render unchanged (the sole edit is
  correcting one now-false DSH sentence in the page description). Full knob
  removal is already assigned to **S0d** ("`NewsSettings` remaining strategy
  knobs"); `NEWS_WASH` strategy consumption dies with `phases.py` / `wheel.py` /
  `agents.py` / `advisor.py` in **S0c**. Hard-coding a private wash threshold is
  rejected — operator requirement: "Everything else that is togglable we should
  keep because they are good configurations".
- **R4 — "no DSH refs" definition.** Verified as: zero `athena_strategy.dsh`
  imports, zero `dsh.py` file, zero `enrich_sentiment` / `read_article` /
  `parse_scores` / `set_score_listener` / `DSH_BIN` reads in the console and
  settings UI, and zero DSH news-analysis functions anywhere. The literal
  provider label `"DSH"` remains in `AISettings` / `MODELS` /
  `normalize_provider` / `_ai_provider_options` because §16.2 S0d preserves the
  AI settings surface for §5.3; it is a configuration value, not the removed
  news-analysis path. `runtime.STEPS` (`"DSH"` progress step) and
  `prompts.py` NEWS_WASH copy are left to S0c, which rewrites the cycle and
  deletes the prompt consumers.
- **R5 — honest test delta.** Removing `dsh.py` retires exactly two static
  assertions that read the file (`test_news_p3.test_dsh_dual_writes_sentiment`,
  `test_news_p3_n3.test_dsh_sentiment_writer_is_not_wrapped`). No other reader
  test changes; `EXPECTED_SITES` stays 17.

### 16.6 S0c interpretation rulings (2026-11-28, pre-implementation)

The §16.2 S0c row stays frozen. A read-only survey of the real dependency graph
found that the 13 delete targets are **not leaves**: `drafts.py` (the approval
base), six retained pages in `pages.py`, `console.py`, `pulse.py`, `cockpit.py`,
`guardian_view.py`, `price.py`, `pool.py`, `__init__.py` and six test files all
import them. Deleting the modules verbatim would raise `ImportError` on the very
pages the verification gate promises to smoke. These rulings are recorded
**before** any S0c edit and are enforced by §19.

- **R1 — effective delete set = 14 files, not 13.** §16.2 lists `screener.py`
  twice; the unique set is `agents.py`, `wheel.py`, `phases.py`, `screener.py`,
  `indicators.py`, `iv.py`, `budget.py`, `manage.py`, `mock.py`, `simbars.py`,
  `forecast.py`, `advisor.py`, `legacy_tactics.py` (13). S0c also retires
  `ai_client.py`, the temporary S0b bridge whose last consumers
  (`agents.py`, `pool.py`, `test_rules.py`) are all gone after S0c — this
  fulfils the last sentence of §16.5 R1. `sim.py` is **not** in the delete set:
  it has zero strategy imports and owns `sim_runs` / `sim_bars`; it stays as
  orphan data infrastructure. No table is dropped (S0e debt register).
- **R2 — "strip strategy calls" is defined as zero imports, everywhere.**
  In production code (`apps/` + `packages/strategy-nfr/`) there must be zero
  top-level **and zero lazy** imports of any of the 14 deleted modules. Where a
  retained function needs a pure helper from a deleted module, S0c either
  (a) relocates a minimal pure equivalent locally, or (b) returns a neutral
  value. No new strategy capability is added. This is stronger than the §16.2
  gate ("zero strategy imports in loop/paper/pulse") and subsumes it.
- **R3 — `drafts.py` import-safety trim, not S0d's semantic trim.** The 10 lazy
  imports to delete targets are rewritten to strategy-free equivalents; the
  public approval API (`ensure_paper_draft`, `expire_pending`, `draft_facts`,
  `issue_link`, `apply_amend`, `amend_view`, `use_link`, `decide`) and the
  `decide()` gate / account isolation are **byte-for-byte untouched**. S0d
  still owns the "surgical trim of `drafts.py` internals" (option/IV/tactic
  semantics + settings fields). Concretely:
  `_tactic_on` → local `may_buy` equivalent using `TacticFlags`;
  `_guard_inputs` / `last_tradeable_price` → `date.today()` / marketdata price
  (no replay cursor); `_stored_iv_rank` → `None`; `propose` `outside_table` →
  no off-table gating; `_note_risk_block` `write_risk_block` → local SQL note;
  `_listed` / `amend_view` screener menu → no listed choices / empty menu.
- **R4 — cycle rewrite.** `paper.py` becomes a data/monitor cycle:
  `accounts → IB session → bars → news intake → drafts expiry → backup`, with
  **no strategy emits** (no `evaluate_watchlist`, no agents/wheel/manage/
  advisor/budget/IV/mock calls, no draft notification links). `ingest_news`
  stays because S0b made it a pure information-lens intake, not a strategy
  emit; the §16.2 arrow lists the strategy-free operations and does not
  prohibit news. `runtime.STEPS` = `("Session", "Bars", "News", "Drafts",
  "Backup")` (5 steps); the `"DSH"` / `"IV"` / `"Phases"` steps die here, which
  closes the S0b deferral. `loop.py` keeps every daemon (guardian, regime,
  Iris reconciler, telegram, control, console, order watch, FX) and its
  `run_paper_cycle` wrapper; only its docstring is updated. `prompts.py`'s
  NEWS_WASH sentence is deleted with its last consumers.
- **R5 — routes / console.** Remove the 7 routes `/simulation /phase
  /volatility /audit /prediction /orchestration /strategy`, their POST
  dispatch in `pages.submit()`, their render functions and the strategy-only
  helpers they alone use. `console.py` drops the 6 nav entries, the `/audit`
  and `/simulation` badges, the cockpit `nfr board` link and the `/simulation`
  JS nav-badge updater. The simulation control endpoints / POST actions /
  settings sim-picker card stay: they import only `sim.py`, which has zero
  strategy imports and owns orphan tables, so their removal belongs to S0d
  (settings surface) and S0e (debt register), not to this batch. Kept routes:
  `/ /drafts /news /universe /history /history.csv /positions /orders /book
  /guard /iris /portfolio-analysis /accounts /risk /settings /skill`, plus
  `strategy_events` SSE and the drafts rail. `.advisor-reason` CSS stays
  (P7 proved `iris_view.render_draft_rail()` still emits it live).
- **R6 — retained pages render strategy-free, not blank.** `/book` keeps the
  data-only position heatmap and drops the RV/yield scatter + bucket/assignment
  cards (they needed `indicators` / `budget`). `/iris` passes `signals = {}`
  and keeps the report shell. `/risk` keeps profile/risk/account cards, drops
  the volatility card and returns a disabled JSON for the threshold preview.
  `/universe` drops the AI `price` suggestion action (kept the manual `trade`
  action, which is the order base) and shows `—` for the retired IV-rank
  column. `/drafts /news /history /positions /orders /accounts /settings
  /skill /guard` keep their structure. Orphan-table reads (`iv_marks`,
  `option_plans`, `symbol_phases`, `advisor_signals`) are SQL only and are
  listed, not dropped, in the S0e debt register.
- **R7 — universe lookup becomes deterministic.** `pool.store_profile` no
  longer calls the AI classifier and no longer writes an `ai_calls` row; it
  stores the public name / market cap / price pair and leaves `classifiers` /
  `thesis` blank. Its signature is kept for `tasks.py` / `fill_symbol` call-site
  compatibility; model/provider/token arguments become inert. `AISettings`
  stays as a togglable config surface for §5.3 (§16.5 R4).
- **R8 — canonical news invariant, with an honest reader count.** `news.py`
  `tags_from_events`, the `/news` render, all `NewsSettings` wash knobs,
  `news_read.SOURCE = CANONICAL`, the canonical CTE, `render()` / `score_sql()`
  and `news_events` are **byte-for-byte untouched**; `NEWS_WASH` strategy
  consumption dies only because its consumers are deleted, and the read-model
  side stays S0d's job (§16.5 R3). But `test_news_p3_n3.py`'s
  `READER_FILES` hard-codes three reader paths inside deleted modules
  (`advisor.py` 1, `agents.py` 2, `indicators.py` 1) and the retired
  `/audit` render held one more `pages.py` site. Ruling: the AST suite's
  `READER_FILES` is updated to the 6 surviving reader files and
  `EXPECTED_SITES` becomes **12** (honest −5 = 4 deleted strategy readers + 1
  retired audit-page reader). Every surviving reader stays wrapped;
  `guardian_regime._NEWS_SQL` is still counted by name. The two tests that
  pinned `indicators.py` as the sole `score_sql` consumer are retired —
  `score_sql()` itself stays in the untouched read model. This is a change to
  the *reader census*, not to the canonical read model, and is reported as an
  honest test delta. S0b's "17 unchanged" gate applied only while those
  strategy modules still existed; S0c deletes them.
- **R9 — honest test delta.** `test_wheel.py` and `test_screener.py` retire
  whole (every test imports a deleted module). `test_rules.py` and
  `test_workflows.py` are split: strategy-chain / AI / replay / IV / wheel
  tests retire, while approvals, account isolation, `decide()`, no-orders-
  without-approval, SSE/Iris, settings and money regressions stay.
  `test_iris_p1.py` / `test_d111_vix.py` drop their `advisor.today_signals`
  patches. A new `test_s0c_zero_strategy.py` adds static guards (no deleted
  modules, no strategy imports in production, 5-step cycle, kept-route map)
  plus mutation traps. Every removed test is reported as removed behavior,
  never as a hidden failure.
- **R10 — verification gate.** Full suite green with an honest count delta;
  `news_read` AST suite green with `EXPECTED_SITES = 12` (R8); route smoke on
  every kept page; `compileall`; `uv lock --check`; `git diff --check`; wheel
  with no deleted module; ledger machine check; 2/2 mutation traps fail when
  broken and restore byte-identically; residual grep proves zero deleted-module
  imports in production code.

### 16.7 S0d interpretation rulings (2026-11-28, pre-implementation)

The §16.2 S0d row stays frozen. It is the only S0 batch whose verification gate
demands **"payload migration with its own contract"**, because declared
`SettingsPayload` fields are stored as jsonb in `settings_versions.payload`. A
read-only survey of the real dependency graph found five places where the terse
row conflicts with §16.3 invariants or with earlier S0 rulings. These rulings are
recorded **before** any S0d edit and are enforced by §20.

- **R1 — payload migration is read-time and migration-free.** No SQL migration,
  no table drop, no backfill, no engine restart (§16.3.4). `SettingsPayload`
  declares `model_config = ConfigDict(extra="ignore")` explicitly so the
  contract is visible and testable: an old stored row carrying retired sections
  (`strategy`, `prediction`, `advisor`, `tactic_flags`, wash knobs) still loads
  through `load_active()`, and the retired keys simply disappear on the next
  `save_settings()` because `model_dump()` emits declared fields only. A single
  `model_validator(mode="before")` named `_migrate_legacy_payload` replaces the
  old `_keep_stored_wing`: it (a) copies a legacy `strategy.otm_floor_pct` /
  `otm_ceiling_pct` into the retained `risk` wing when absent, (b) folds
  legacy `tactic_flags[*].market` into the new `symbol_markets`, and (c) folds
  legacy `advisor.guidance_symbols` into the new top-level `guidance_symbols`.
  All three folds are **read-time, one-way, and never write on load**; a row is
  rewritten only when an operator saves. `SettingsVersion`, `_payload_of`,
  `_diff` and `save_settings` need no semantic change. A new
  `test_s0d_payload.py` pins the load / seed / persist round-trip, old-payload
  compatibility, retired-key absence, and mutation traps.

- **R2 — declared field set: removed, relocated, kept.** Removed from
  `SettingsPayload`: `strategy`, `prediction`, `advisor`, `tactic_flags`.
  Removed classes: `StrategySettings`, `PredictionSettings`,
  `AdvisorSettings`, `TacticFlags`. Relocated (retained toggles, not new
  capability): `Market = Literal["us","hk","ca","de"]` with
  `symbol_markets: dict[str, Market]` (was `TacticFlags.market`), and
  `guidance_symbols: list[str]` (was `AdvisorSettings.guidance_symbols`, the
  D110 basket — §16.5 R4 / S0c §16.6 R7 keep this config surface for §5.3).
  **Kept verbatim**: `privilege`, `global_currency`, `risk`, `ib`, `ai`,
  `itick`, `notify`, `developer`, `agents` / `AgentPrompt` / `prompts.py` /
  `sync_standing_agents` (S0c §16.6 R7 already ruled this surface stays),
  `watchlist`, `data_symbols`, `blocked_symbols`, `extra_accounts`,
  `account_controls`, `retain_local_days`, `cycle_minutes`, `trigger_lines`,
  `sim_symbols`. No per-account SMA toggle and no SMA risk fields are added —
  those are S5 (§16.2). `standard_payload()` / `paper_payload()` still construct
  `RiskLimits` only.

- **R3 — "option/IV/DTE/tactic flags" means the strategy knobs, not the risk
  computation layer.** `RiskLimits` stays **byte-for-byte**, and
  `packages/risk/src/athena_risk/__init__.py` is untouched.
  `block_reason` / `block_ticket_reason` / `walk_cycle` / `_cycle_reason`,
  guardian grading and the `decide()` approval gate all read those fields;
  deleting them would rewrite the risk package, break §16.3.3, and force a
  rewrite of stored payloads. The `/risk` page keeps its ten limits + wing
  fields (they are account risk controls and togglable configurations, per the
  operator requirement quoted in §16.5 R3), but loses the strategy-grade
  appetite table `GRADE_KNOBS`, `matched_profile`'s knob comparison, the
  "Strategy" card and all strategy-knob POST parsing. The retired
  option-flavoured `RiskLimits` fields are **registered as S0e debt** to be
  retired together with `athena_risk` when S5 defines the SMA risk surface.

- **R4 — `NewsSettings` remaining strategy knobs.** Remove
  `wash_min_negative`, `wash_window_days`, `wash_sentiment_below`,
  `fed_window_days`, `earnings_near_days`. Keep the five source toggles
  (`yahoo`, `finviz`, `fed_calendar`, `msn`, `manual_forward`) and
  `poll_seconds` — these are information-lens intake controls, not strategy
  knobs. `news.py`: `tags_from_events` keeps its single `news_read.render()`
  site (the canonical reader census stays **12**, §16.3.1) but becomes a pure
  helper with explicit keyword parameters instead of `NewsSettings` reads;
  `ingest_news` uses documented module constants `EARNINGS_LOOKAHEAD_DAYS` /
  `FED_LOOKAHEAD_DAYS` for the calendar intake window. §16.5 R3 rejected
  *hard-coding a private threshold in order to pretend a toggle still exists*;
  here the whole knob is retired by this ruling and the remaining deterministic
  data-intake window is a named constant, not a hidden threshold. `/settings`
  drops the two wash fields; `/drafts` banner and `_weekly_negatives` use their
  explicit values.

- **R5 — AI / prompt surface kept; forecast + advisor config retired.**
  `AISettings`, `MODELS`, `normalize_provider`, `resolve.deepseek_token` /
  `scoring_model`, `prompts.py`, `agents`, `AgentPrompt` and
  `sync_standing_agents` all stay (§16.5 R4, S0c §16.6 R7, §5.3).
  `PredictionSettings` and `resolve.prediction_token` retire with the already
  removed `/prediction` route. `AdvisorSettings` retires; its D110 basket
  relocates to `guidance_symbols` (R2) and gets a small retained
  "Market guidance" card in `/settings`. `KNOBS` shrinks to surviving
  sections (`max_contracts`, `poll_seconds`, `draft_ttl`); `format_settings`
  and the Telegram `/settings` help text stop naming `roll_dte`,
  `profit_take_pct` and `wash_min_negative`.

- **R6 — settings / risk / universe UI trim.** `/settings`: advisor card →
  guidance card, wash knobs removed, sim-picker and AI / IB / notify /
  developer / trigger-lines / VIX cards unchanged. `/risk`: "Strategy" card,
  `GRADE_KNOBS`, `PROFILE_LABELS` grade appetite and `PREVIEW_FIELDS` removed;
  `settings_note` diffs `risk` only; profile matching compares the ten stored
  limits. `console.applyGrade` drops the `data-grade` knob fill but keeps the
  ten-limit fill. `/universe`: tactic toggle columns (`Intent`, `Long`,
  `May buy`, `CSP`, `CC`, `Strangle`) and their POST actions retire; the
  market override stays and moves to `symbol_markets`. `pages._pool_row`,
  `_nearest_offset`, `_rank_text`, `cockpit` / `console` / `backfill`
  `settings.strategy.*` reads become strategy-free constants or explicit
  parameters. `_INTENT_LABELS` stays as pure presentation data for the
  retained data-only position heatmap (S0c route-smoke regression). Iris's
  "Strategy 2 evidence" advisor card and `_advisor_report` retire with the
  advisor config — S0c already fed them an empty `signals` dict — and the
  three `test_iris_p1.py` copy assertions retire with them (honest delta).

- **R7 — option chain caching retires with the option strategy.**
  `session.py` no longer calls `_cache_strangles` / `_record_chain_marks` in
  `run_session`, and `cache_symbol_chain`, `record_chain_snapshot`,
  `chain_names`, `_stored_rv` and their option-plan SQL go with them;
  `tasks._run_simulate` drops the `cache_symbol_chain` step. `options.py`
  stays as a pure math module with no live callers (S0e debt, no table drop).
  Chain/IV orphan tables remain for the S0e debt register.

- **R8 — `drafts.py` "surgical trim" is bounded.** §16.1 calls for removing its
  wheel-tactic / option-plan / IV-rank internals. S0c already made the module
  import-safe; S0d removes the remaining `TacticFlags` coupling (`_tactic_on`
  becomes a strategy-free pure rule) and the dead `_stored_iv_rank` stub. The
  `_listed` / `_apply_listed` / `_amend_cap` strike-menu helpers still back
  `apply_amend` / `amend_view` validation and are **registered as S0e debt**
  rather than deleted here: removing them in S0d would silently drop amendment
  validation, which §16.3.3 forbids. The public
  approval API (`decide`, `draft_facts`, `amend_view`, `apply_amend`,
  `issue_link`, `use_link`, `expire_pending`, `cash_comparison_view`,
  `format_risk_block_detail`, `last_tradeable_price`) and the account-isolation
  / risk / cash math stay byte-for-byte (§16.3.3). The now-dead
  `ensure_paper_draft → propose → stage_draft` emitter graph is **registered
  as S0e debt**: removing it in S0d would retire the real-Postgres workflow
  regressions that prove account isolation, which is S0e's acceptance job, not
  S0d's payload job. No live cycle imports it (proved in §19).

- **R9 — simulation replay surface stays; §19's "sim-picker card" note is
  superseded.** §16.6 R1 kept `sim.py` as orphan data infrastructure. The
  replay controls (`sim_symbols`, `SIM_SYMBOLS`, `_sim_card`, `sim_targets`,
  `/api/simulation`, `sim-halt` / `sim-resume` / `sim-reset`, JS polling,
  `tasks.begin_simulate`) form one coherent data-infrastructure unit that has
  zero strategy imports. Removing only the card would leave the rest
  unconfigurable; removing all of it is S0e's orphan-table cleanup. Ruling:
  **keep it all in S0d**, correct the §19 "Next" line's planning note here
  (delivery records stay verbatim), and register the whole replay surface as
  S0e debt.

- **R10 — honest test delta and verification gate.** `test_settings_layout.py`
  is aligned (its stale `def _prediction_page` split marker is corrected and
  its "no new Settings field" assertion becomes "no new migration + retained
  `guidance_symbols`"). `test_guidance_basket.py` switches from
  `AdvisorSettings()` to `standard_payload().guidance_symbols` and from
  `_posted_advisor` / `_advisor_card` to their retained replacements; the two
  `docs/athena/04` / `13` rows are updated to the new field name.
  `test_rules.py` and `test_workflows.py` drop retired strategy / tactic /
  prediction assertions; `test_workflows.py` keeps its `decide()` / account
  isolation / no-orders-without-approval regressions. New
  `test_s0d_payload.py` adds the payload-contract guards + mutation traps;
  `test_s0c_zero_strategy.py` gains an assertion that the four retired
  sections are absent from `SettingsPayload.model_fields`. Verification:
  full suite green with an honest count delta, `test_settings_layout` aligned,
  `news_read` AST suite still `EXPECTED_SITES = 12`, all 15 kept routes
  smoke-render, compileall, `uv lock --check`, `git diff --check`, wheel,
  ledger machine check, 2/2 mutation traps failing when broken and restoring
  byte-identically, and a residual grep proving zero `.strategy` /
  `.advisor` / `.prediction` / `.tactic_flags` / `TacticFlags` /
  `GRADE_KNOBS` references in `apps/*/src` + `packages/*/src`.

### 16.8 S0e interpretation rulings (2026-11-28, pre-implementation)

The §16.2 S0e row stays frozen. S0e is the **acceptance** batch: it adds no
capability, it proves the zero-strategy base and registers the orphan debt. A
read-only survey (2026-11-28) found five places where the terse row conflicts
with the code S0a–S0d actually left behind. These rulings are recorded
**before** any S0e edit and are enforced by §21.

- **R1 — §16.2's "Iris has no strategy nodes" gate is currently violated.**
  `iris_view.NODES` still contains two `column="strategy"` nodes —
  `strategy_1` ("V2-S1 · NFR Wheel") and `strategy_2` ("V2-S2 · Advisor /
  Manage") — drawn with `data-status="configured"` and the copy "current
  opening path" / "current management path". Both engines were deleted in
  S0c (`agents` / `wheel` / `advisor` / `manage`) and S0d retired the advisor
  config. S0a only removed the `strategy_3` shadow nodes. A zero-strategy
  base cannot render deleted engines as configured and active, so S0a–S0d
  left a **truthfulness regression** that this acceptance batch must fix.
  Ruling: remove the two `column="strategy"` nodes and every edge with a
  `strategy_1` / `strategy_2` endpoint, and remove the three strategy-only
  observation nodes that exist solely to feed them (`option_plans` input,
  `premium_ratio` and `advisor_score` factors) plus their edges. The result
  is zero `column="strategy"` nodes, satisfying the frozen gate literally.

- **R2 — the SSE / Iris event fabric stays byte-for-byte (§16.3.2).**
  `GRAPH_VERSION = "iris-p2-events-v1"` in `iris_view.py` and
  `packages/store/src/athena_store/strategy_events.py`, the event store,
  the SSE route, `console.py` JS polling and `render_graph`'s generic
  `data-node-id` lookup are transport, not a node list: no live emitter
  targets the removed ids in a zero-strategy base, so no animation code
  changes. `snapshot()` stays verbatim — its `iv_marks` / `advisor_signals`
  counts become read-only orphan-table reads registered in §21 (no table
  drop). No **new** Iris node, edge, table or IBKR change (§16.4); those are
  S1+ work. `render_graph`'s copy note stays.

- **R3 — exact node / edge delta (removal only).** Removed nodes:
  `option_plans`, `premium_ratio`, `advisor_score`, `strategy_1`,
  `strategy_2` (5 of 20). Removed edges: the 9 with a `strategy_1` /
  `strategy_2` endpoint plus `options-premium`, `positions-score`,
  `premium-advisor`, `score-advisor` — i.e. every edge touching a removed
  node. Kept nodes (15): `news`, `calendar`, `daily_bars`, `price_ticks`,
  `vix`, `positions` (inputs); `news_sentiment`, `event_tags`,
  `price_location`, `realized_vol`, `regime_context` (read-only observation
  factors); `drafts`, `approval`, `orders` (actions); `operator_direct`
  (direct). Kept edges (9) are all data/observation/approval/execution/
  direct flows with both endpoints in the kept set. `_node_states` drops the
  five removed keys; its remaining `snap[...]` reads are unchanged.

- **R4 — orphan-table debt register, no table drops.** §21 lists every table
  with zero live writers (`iv_marks`, `chain_marks`, `option_plans`,
  `option_choices`, `mock_signals`, `advisor_signals`, `rv_marks`,
  `forecast_marks`, `symbol_phases`, …) with its creating migration and the
  batch that orphaned it. No `DROP TABLE`, no new migration, no backfill, no
  engine restart, and `backup.TABLES` is **not** trimmed: it still snapshots
  those tables until S1+ defines the SMA data model (§16.3.4). A static
  guard pins the migration count at 53 and proves no `DROP TABLE` exists in
  `migrations/`.

- **R5 — `news_read.py` stale copy is copy-only debt, now closed.** Its
  docstring still says "all 17 wrappers" / "17 readers" / `indicators.py`
  (S0c §19 registered this). S0e corrects the three lines to the honest
  census of 12 sites across 6 files. The read-model code (`SOURCE`,
  `CANONICAL_CTE`, `render()`, `score_sql()`) stays byte-for-byte untouched
  (§16.3.1, §16.6 R8).

- **R6 — "no strategy modules imported from live cycle" is a scoped static
  grep.** Live cycle = `paper.py`, `loop.py`, `runtime.py`,
  `athena_exec/session.py`, `pulse.py`, `tasks.py`, `console.py`. The guard
  proves zero imports of the 14 S0c-deleted modules + `dsh` / `strategy3`
  (S0c's whole-tree guard already covers `apps/*/src` + `packages/*/src`),
  zero strategy emits in `paper.py`, and `runtime.STEPS` still the 5 data
  steps. Surviving `athena_strategy.drafts` / `.news` / `.pool` imports are
  the retained approval base and information lens, not strategy modules.

- **R7 — honest test delta and new guards.** `test_iris_p1.py` drops its
  three removed-node `_node_states` assertions (honest retirement, not a
  hidden failure). New `test_s0e_acceptance.py` pins: zero
  `column="strategy"` nodes, zero removed node/edge ids, every edge endpoint
  real, Iris graph renders strategy-free, zero retired imports in the live
  cycle, `runtime.STEPS` 5 data steps, migration count 53 with no
  `DROP TABLE`, `backup.TABLES` unchanged, `news_read` census still 12, and
  the §21 debt register completeness. Mutation traps: emptying a haystack,
  reintroducing a strategy node, or adding a `DROP TABLE` must fail.

- **R8 — verification gate and S0 closeout.** Full suite green with an
  honest count delta; `news_read` AST suite `EXPECTED_SITES = 12`; all 15
  kept routes smoke-render; compileall; `uv lock --check`; `git diff --check`;
  wheel 14 modules; ledger machine check; 2/2 mutation traps failing when
  broken and restoring byte-identically; residual grep proving zero retired
  settings tokens and zero deleted-module imports in production. S0e is the
  **last** S0 batch: §12 phases S1–S6 (data layer, Case engine, LiveScanner,
  similarity canvas, risk/TradeRequest, AI/weekly) each need their own
  contract and operator approval — **nothing auto-starts** (§16.4, P6
  precedent).

---

---

## 17. S0a delivery record (2026-11-28, `C-20261128-5`)

**Status**: ✅ S0a shipped on `strategy/sma20-sma50-crossover`. Strategy 3 shadow fully removed; zero strategy3 / s3-shadow references remain in production or test code.

| Item | Result |
|---|---|
| Removed | `packages/strategy-nfr/src/athena_strategy/strategy3.py` (658 lines, `s3-shadow-v1`); Iris nodes `weekly_sma` / `strategy_3`, edges `daily-weekly` / `weekly-strategy3` / `strategy3-drafts`, snapshot keys `strategy3_week/candidates/scanned`, the shadow half of `_p4_recompute`, and its two node-state lines |
| Kept | P4 plumbing `trading_calendar.py` / `gap_audit.py` / `weekly.py`; `_p4_recompute` reduced to a **read-only daily gap audit** (market_bars only); `daily_gap_*` keys + header note; `GRAPH_VERSION` unchanged (`iris-p2-events-v1`); SSE/Iris fabric, drafts/approvals/orders, canonical news untouched |
| Tests | `test_strategy3_p4.py` split → `test_sma_plumbing_p4.py` keeps 21 plumbing tests verbatim (calendar/gap/weekly classes), drops shadow truth-table + Iris-wiring classes; `test_iris_p1.py` drops 2 node-state assertions |
| Verification | Full suite **1026/1026 OK (skipped=2)** — honest delta −29 (= removed strategy behavior, no hidden failures); compileall OK; `uv lock --check` 29 packages; `git diff --check` clean; wheel (`athena_strategy_nfr`) contains no `strategy3` and still includes the 3 kept plumbing modules; zero `strategy3` / `s3-shadow` / `strategy3_*` references in `apps/` + `packages/` |
| Rollback | `git revert <sha>` restores module + Iris wiring + tests; no migration involved |
| Next | **S0b** — DSH / news strategy analysis / AI news coupling removal per §16.2 |

---

## 18. S0b delivery record (2026-11-28, `C-20261128-6`)

**Status**: ✅ S0b shipped on `strategy/sma20-sma50-crossover`. DSH news scoring,
AI article reading and the ingest-side wash-tag loop are gone; the news page,
canonical read model and 17-site reader suite are unchanged.

| Item | Result |
|---|---|
| Contract first | §16.5 R1–R5 written **before** any edit, resolving three conflicts between the frozen §16.2 row and its own verification gates |
| Deleted | `packages/strategy-nfr/src/athena_strategy/dsh.py` (528 lines); the `enrich_sentiment` call and `tags_from_events` loop in `ingest_news`; `loop.py` `set_score_listener` import + call + now-orphaned `mark` import; `pages._settings` `DSH_BIN` read + `DSH binary` row; `pages._post_news` model/provider/token arguments; 2 static assertions that read `dsh.py` |
| Dropped, not relocated | `enrich_sentiment`, `parse_scores`, `read_article`, `parse_article`, `_prompt`, `_article_prompt`, `set_score_listener` / `_hear` / `_score_listener`, `_complete` / `_missing` |
| Added | `ai_client.py` — provider-neutral chat primitives only (rename + trim of the generic half of `dsh.py`, no new capability); `test_s0b_news.py` — 6 tests including a static mutation trap |
| Kept | `ingest_url` / `store_manual` / `dismiss_event`; `ingest_news` as pure headline intake + canonical dual-write; `tags_from_events` and all `NewsSettings` wash knobs (S0c / S0d own their removal); `/news` render structure (one stale DSH sentence corrected); `news_read.SOURCE = CANONICAL`; `EXPECTED_SITES = 17`; SSE / Iris, drafts / approvals / orders, account isolation |
| `ingest_url` new semantics | Deterministic, AI-free CRUD: fetch public page → match a watched ticker in title/body → `score_title` for sentiment / event type → `_insert_event`. Signature reduced to `(conn, url, symbols)`. |
| Explicitly deferred | No migration, no table drop, no canonical read-model change, no cycle rewrite (`runtime.STEPS` "DSH" step and `prompts.py` NEWS_WASH copy → S0c), no `NewsSettings` change (→ S0d), no 7799 / engine restart. The local DSH chat backend inside `ai_client.py` is temporary AI infrastructure; S0c removes its last consumer (`agents.py`). |
| Verification | Full suite **1030/1030 OK (skipped=2)** — honest delta from 1026 = −2 retired static assertions + 6 new S0b tests; `news_read` AST suite 46/46 with `EXPECTED_SITES = 17`; 2/2 mutation traps failed when broken and restored byte-identically; compileall OK; `uv lock --check` 29 packages; `git diff --check` clean; wheel has no `dsh.py`, contains `ai_client.py` + the 3 P4 plumbing modules (28 modules); ledger machine check 143/143 |
| R4 residual grep | Zero `athena_strategy.dsh` imports, zero `dsh.py`, zero `enrich_sentiment` / `read_article` / `parse_scores` / `set_score_listener` / `DSH_SRC` in production code. Remaining hits are the S0b guard's own symbol list and the literal `"DSH"` provider label in `AISettings` / `MODELS` / `normalize_provider` (kept for §5.3) plus `ai_client.py`'s local chat backend. |
| Rollback | `git revert <sha>` restores `dsh.py`, the ingest calls, the listener wiring, the two static assertions and deletes `ai_client.py` / `test_s0b_news.py`; no migration involved |
| Next | **S0c** — wheel / options strategy engine + cycle rewrite + route cuts (§16.2) |


---

## 19. S0c delivery record (2026-11-28, `C-20261128-7`)

**Status**: ✅ S0c shipped on `strategy/sma20-sma50-crossover`. The wheel / options
strategy engine is gone. The runtime is a zero-strategy base: a 5-step data/monitor
cycle, a strategy-free route map, 14 surviving strategy modules and zero
deleted-module imports anywhere in production.

| Item | Result |
|---|---|
| Contract first | §16.6 R1–R10 written **before** any edit, resolving the frozen §16.2 "delete 13 leaves" assumption against the real dependency graph (14 effective files + 10 consumers). R5 and R8 were revised during the read-only survey: `sim.py` is replay data infrastructure (kept), and the 17-site reader census drops to an honest 12. |
| Deleted | 14 files: `agents.py`, `wheel.py`, `phases.py`, `screener.py`, `indicators.py`, `iv.py`, `budget.py`, `manage.py`, `mock.py`, `simbars.py`, `forecast.py`, `advisor.py`, `legacy_tactics.py`, `ai_client.py` (the temporary S0b bridge). `dsh.py` / `strategy3.py` were already retired in S0b / S0a. `price.tags_from_prices()` went with its only consumer. |
| Kept | `drafts.py` approval base (`decide()` gate / account isolation byte-for-byte untouched); `news.py` + `news_read.py` canonical read model; `pool.py`, `price.py`, `regime.py`, `schemas.py`, `tags.py`, `classifiers.py`, `types.py`, `draft_facts.py`; P4 plumbing `trading_calendar.py` / `gap_audit.py` / `weekly.py`; `sim.py` replay data infrastructure; SSE / Iris; drafts / approvals / orders; account controls, guardian, accounts, risk / settings / skill; togglable configs. |
| Cycle rewrite | `paper.py` → `accounts → IB session → bars → news intake → drafts expiry → backup` with **no strategy emits**; `runtime.STEPS = ("Session", "Bars", "News", "Drafts", "Backup")` (5 steps); `loop.py` keeps every daemon (docstring only); `prompts.py` NEWS_WASH sentence removed. |
| Routes / console | 7 retired (`/simulation /phase /volatility /audit /prediction /orchestration /strategy`) with their POST dispatch, ~35 strategy-only helpers and 6 nav entries; 15 kept routes render strategy-free. Simulation control endpoints / POST actions / settings sim-picker card stay (S0d/S0e). |
| Deterministic surfaces | `pool.store_profile` no longer calls an AI classifier or writes an `ai_calls` row; `drafts.py`'s 10 lazy imports replaced by local pure equivalents; `pulse.py` / `cockpit.py` / `guardian_view.py` / `pages.py` / `console.py` stripped of strategy calls. |
| Bug found by route smoke | `/book` raised `NameError` on `_INTENT_LABELS`, deleted with the strategy helpers but still needed by the retained data-only position heatmap. Restored as a pure presentation constant and pinned by `test_s0c_zero_strategy.TestKeptPagesRender`. |
| Canonical news invariant | `news.py`, `news_read.SOURCE = CANONICAL`, canonical CTE, `render()` / `score_sql()`, `news_events` and all wash knobs untouched. Only the **reader census** changed: 17 → 12 sites across 6 surviving files (R8). |
| Honest test delta | Full suite **967/967 OK (skipped=1)** from 1030/1030 (skipped=2) = **−63**: −80 retired strategy behavior (`test_screener.py` 18, `test_rules.py` 38, `test_iris_p1.py` 11, `test_guardian_r7.py` 6, `test_guidance_basket.py` 5, `test_news_p3_n3.py` 2) + 17 new S0c guards. `test_wheel.py` / `test_workflows.py` contribute 0 "Ran" tests at HEAD (module-level `setUpModule` skip); deleting `test_wheel.py` retires one of the two skips. `news_read` AST suite 46 → 44 with `EXPECTED_SITES = 12`. |
| Verification | Full suite 967/967; AST suite 44/44; S0b + S0c focused 23/23; all 15 kept routes smoke-render; compileall OK; `uv lock --check` 29; `git diff --check` clean; wheel 14 modules with zero deleted modules; residual grep zero deleted-module imports in `apps/*/src` + `packages/*/src`; 2/2 mutation traps failed when broken and restored byte-identically; ledger machine check 144/144. |
| Explicitly not done | No migration, no table drop, no engine / 7799 restart. Orphan tables (`iv_marks`, `chain_marks`, `option_plans`, `option_choices`, `mock_signals`, `advisor_signals`, `symbol_phases`, …) left for the S0e debt register. `news_read.py`'s docstring still says "17 readers" / "indicators.py" — copy-only S0d debt; the read-model code is untouched per R8. |
| Rollback | `git revert <sha>` restores the 14 modules, the 8-step cycle, the 7 routes and the retired tests, and deletes `test_s0c_zero_strategy.py`; no migration involved. |
| Next | **S0d** — settings / prompts surface trim (strategy fields, `NewsSettings` wash knobs, sim-picker card, stale read-model copy) per §16.2. |

---

## 20. S0d delivery record (2026-11-28, `C-20261128-8`)

**Status**: ✅ S0d shipped on `strategy/sma20-sma50-crossover`. The declared
settings payload is now strategy-free, with a read-time migration contract that
needs no SQL migration, no backfill and no engine restart. §16.2's S0d row stays
frozen; §16.7 R1–R10 were written **before** any edit and R6/R8 were revised
during implementation (advisor evidence card retirement; bounded `drafts.py`
trim preserving amendment validation).

| Item | Result |
|---|---|
| Contract first | §16.7 R1–R10 written pre-implementation: read-time `extra="ignore"` payload migration; declared field set; `RiskLimits` / `athena_risk` untouched; `NewsSettings` trim; AI/prompt surface kept; settings/risk/universe UI trim; option-chain caching retired; bounded `drafts.py` trim; simulation replay surface kept (§19 "sim-picker card" note superseded); honest test delta + verification gate. |
| Payload migration (R1) | `SettingsPayload.model_config = ConfigDict(extra="ignore")`; one `model_validator(mode="before")` named `_migrate_legacy_payload` folds legacy `strategy.otm_floor_pct` / `otm_ceiling_pct` into `risk` when absent, `tactic_flags[*].market` into `symbol_markets`, and `advisor.guidance_symbols` into `guidance_symbols`. All folds are read-time, one-way, never write on load. Old rows still load through `load_active()`; retired keys vanish on the next `save_settings()` because `model_dump()` emits declared fields only. No SQL migration, no table drop, no backfill, no engine restart. |
| Removed (R2) | `StrategySettings`, `PredictionSettings`, `AdvisorSettings`, `TacticFlags` classes; declared fields `strategy`, `prediction`, `advisor`, `tactic_flags`; `resolve.prediction_token`; `NewsSettings` five strategy knobs (`wash_min_negative`, `wash_window_days`, `wash_sentiment_below`, `fed_window_days`, `earnings_near_days`). |
| Relocated / kept (R2) | `Market = Literal["us","hk","ca","de"]` + `symbol_markets` (was `tactic_flags[*].market`); `GUIDANCE_BASKET` + `guidance_symbols` (D110 basket, was `advisor.guidance_symbols`). Kept verbatim: `privilege`, `global_currency`, `risk`, `ib`, `ai`, `itick`, `notify`, `developer`, `agents` / `AgentPrompt` / `prompts.py` / `sync_standing_agents`, `watchlist`, `data_symbols`, `blocked_symbols`, `extra_accounts`, `account_controls`, `retain_local_days`, `cycle_minutes`, `trigger_lines`, `sim_symbols`. `standard_payload()` / `paper_payload()` still build `RiskLimits` only. No SMA toggle / SMA risk fields added (S5). |
| Risk layer (R3) | `RiskLimits` and `packages/risk/src/athena_risk/__init__.py` byte-for-byte untouched. Option-flavoured risk fields registered as S0e debt (retire with `athena_risk` when S5 defines the SMA risk surface). `/risk` keeps its ten limits + wing; strategy-grade appetite table, threshold preview and "Strategy" card removed; `matched_profile` compares ten stored limits only. |
| News (R4) | `tags_from_events()` is a pure keyword-argument helper; documented module constants `EARNINGS_LOOKAHEAD_DAYS` / `FED_LOOKAHEAD_DAYS` / `NEWS_WASH_WINDOW_DAYS` / `NEWS_WASH_SENTIMENT_BELOW` / `NEWS_WASH_MIN_NEGATIVE`. Canonical reader census stays **12**; `news.py` has exactly one `news_read.render(` site; `news_read.py` untouched. |
| Config / copy (R5) | `KNOBS` shrinks to `max_contracts` / `poll_seconds` / `draft_ttl`; `format_settings` and Telegram `/settings` help report only surviving fields. AI resolvers, prompts and standing agents stay. |
| UI trim (R6) | `/settings`: advisor card → "Market guidance" card; wash inputs removed. `/risk`: strategy card / grade appetite / preview fields / `data-grade` JS fill removed. `/universe`: six tactic toggle columns + POST actions retired; market override moves to `symbol_markets` (retained `enabled` toggle + `market` action stay). Iris "Strategy 2 evidence" card and `_advisor_report` retired with their three copy assertions. `docs/athena/04` / `13` guidance rows updated to `guidance_symbols` (R10). |
| Chain caching (R7) | `session.py` no longer calls `_cache_strangles` / `_record_chain_marks`; `cache_symbol_chain` / `record_chain_snapshot` / `chain_names` / `_stored_rv` / `_store_choices` block removed; `tasks._run_simulate` drops the chain step. `options.py` stays as a pure math module (S0e debt). |
| Bounded `drafts.py` trim (R8) | `_tactic_on` becomes a strategy-free pure rule (BUY keeps its env gate); dead `_stored_iv_rank` stub removed. `_listed` / `_apply_listed` / `_amend_cap` **kept** because they still back `apply_amend` / `amend_view` validation (§16.3.3); registered as S0e debt together with the dead `ensure_paper_draft → propose → stage_draft` emitter graph. Public approval API / account isolation / risk math untouched. |
| Simulation replay (R9) | `sim_symbols`, `SIM_SYMBOLS`, `_sim_card`, `sim_targets`, `/api/simulation`, halt/resume/reset, JS polling and `tasks.begin_simulate` all kept as one coherent data-infrastructure unit; whole surface registered as S0e debt. |
| Honest test delta | Full suite **1010/1010 OK (skipped=1)** from 967/967 (skipped=1) = **+43**: +42 new `test_s0d_payload.py` guards, +1 new `test_s0c_zero_strategy` retired-sections guard, +1 new `test_guidance_basket` constant guard, −1 retired `test_iris_p1` advisor-report copy test. The two retired `_store_choices` chain-quote regressions in `test_workflows.py` are DB-gated (module-level skip) and contribute 0 "Ran" tests, so they do not move the count. `test_guidance_basket` / `test_rules` / `test_workflows` / `test_iris_p1` / `test_settings_layout` synced per §16.7 R10. `news_read` AST suite **44/44** with `EXPECTED_SITES = 12`. |
| Verification | Full suite 1010/1010 (skipped=1); AST suite 44/44; S0b+S0c+S0d focused 66/66; all 15 kept routes smoke-render; compileall OK; `uv lock --check` 29 packages; `git diff --check` clean; wheel (`athena_strategy_nfr`) 14 modules with zero retired modules; strict residual grep zero `settings.strategy` / `settings.advisor` / `settings.prediction` / `settings.tactic_flags` / `TacticFlags` / `GRADE_KNOBS` / `PREVIEW_FIELDS` / retired class names / advisor helpers in `apps/*/src` + `packages/*/src`; 2/2 mutation traps failed when broken and restored byte-identically (SHA-256 match); ledger machine check 145/145. |
| Explicitly not done | No migration, no table drop, no engine / 7799 restart. S0e debt register covers: orphan tables (`iv_marks`, `chain_marks`, `option_plans`, `option_choices`, `mock_signals`, `advisor_signals`, `symbol_phases`, …), option-flavoured `RiskLimits` fields, `options.py`, simulation replay surface, `drafts.py` strike-menu helpers + dead emitter graph, `news_read.py` "17 readers" docstring copy, and the remaining historical advisor sections in `docs/athena/04` / `13`. |
| Rollback | `git revert <sha>` restores the retired settings classes / fields, advisor + strategy cards, tactic toggle columns, option-chain caching and the retired tests, and deletes `test_s0d_payload.py`; no migration involved. |
| Next | **S0e** — zero-strategy acceptance: orphan-table debt register (no table drops), final audit, full suite green, grep proof, ledger + memory. |

---

## 21. S0e debt register and delivery record (2026-11-28, `C-20261128-9`)

### 21.1 Orphan-table debt register (no table drops)

Survey method: list every `CREATE TABLE` in `packages/store/src/athena_store/migrations/`,
then grep `apps/*/src` + `packages/*/src` for `INSERT INTO <table>` / `UPDATE <table>`.
A table with **zero live writers** but surviving readers / backup entries is
registered below. **No `DROP TABLE`, no new migration, no backfill, no engine
restart** (§16.3.4 / §16.8 R4). `backup.TABLES` is deliberately **not** trimmed:
it still snapshots the four orphan tables it already listed (`option_plans`,
`option_choices`, `iv_marks`, `mock_signals`). `chain_marks`,
`advisor_signals`, `rv_marks` and `forecast_marks` were never in the manifest,
so no manifest change is needed either. Nothing is dropped until S1+ defines
the SMA data model.

| Table | Created by | Last live writer | Orphaned by | Remaining reads | Disposition |
|---|---|---|---|---|---|
| `iv_marks` | `011_iv_marks.sql` (+`028_iv_method.sql`) | `iv.py` (deleted S0c) | S0c | `iris_view.snapshot` count | Keep; drop with S1+ data model |
| `chain_marks` | `035_chain_marks.sql` | `session.py` chain caching (retired S0d) | S0d | none | Keep |
| `option_plans` | `009_option_plans.sql` (+`010_option_multiplier.sql`) | `session.py` chain caching (retired S0d) | S0d | `cockpit.screen_bar` plan lookup (always empty), `backup.TABLES` | Keep |
| `option_choices` | `014_option_choices.sql` (+`025`, `037`) | `session._store_choices` (deleted S0d) | S0d | `backup.TABLES` | Keep |
| `mock_signals` | `012_mock_signals.sql` | `mock.py` (deleted S0c) | S0c | `backup.TABLES` | Keep |
| `advisor_signals` | `051_advisor_signals.sql` | `advisor.py` (deleted S0c) | S0c | `iris_view.snapshot` count; `athena_risk/guardian.py` docstring | Keep |
| `rv_marks` | `036_rv_marks.sql` | `iv.py` / `sim.py` RV path (deleted S0c) | S0c | none | Keep |
| `forecast_marks` | `048_forecast_marks.sql` | `forecast.py` (deleted S0c) | S0c | none | Keep |
| `symbol_phases` | `002_paper.sql` | **still live**: `pool.store_profile`, `drafts.py`, `pages._save_pool_facts` | — (no strategy consumer) | cockpit / pages / snapshot | **Not** orphaned; retained account-level phase rows. Registered because §19 listed it: no writer was removed, so no action. |

Also registered (code / config debt, not tables):

| Item | Orphaned by | Disposition |
|---|---|---|
| Option-flavoured `RiskLimits` fields (`min_rv_pctl_new_short`, `min_dte_new`, `max_short_opt_margin_pct`, `otm_floor_pct`, `otm_ceiling_pct`, `wing_z`, `max_spread_pct`, …) | S0d (§16.7 R3) | Retire with `athena_risk` when S5 defines the SMA risk surface. |
| `options.py` (pure math, zero live callers) | S0d (§16.7 R7) | Delete in S1+ when the SMA case engine owns pricing. |
| Simulation replay surface (`sim_symbols`, `SIM_SYMBOLS`, `_sim_card`, `sim_targets`, `/api/simulation`, halt/resume/reset, JS polling, `tasks.begin_simulate`) | S0d (§16.7 R9) | Replace with SMA case-library replay in S2/S4. |
| `drafts.py` strike-menu helpers (`_listed`, `_apply_listed`, `_amend_cap`) and dead `ensure_paper_draft → propose → stage_draft` emitter graph | S0d (§16.8 R8 / §16.7 R8) | Remove with the S5 TradeRequest + approval rewrite. |
| `cockpit.screen_bar` `option_plans` plan lookup (always empty) | S0d | Remove with the S1+ console rewrite. |
| Historical advisor sections in `docs/athena/04-settings-and-risk.md` / `13-portfolio-advisor.md` | S0d (§16.7 R6/R10 updated only the two `guidance_symbols` rows) | Rewrite in the S1+ documentation pass; historical decision records stay verbatim. |
| `test_news_p3_n3.py` / `test_news_p3_backfill.py` docstrings still describing "17 wrappers" / `indicators.py` | S0c (§16.6 R8) | Historical test-suite records of the dark-launch batch; deliberately left verbatim. Only `news_read.py`'s own docstring was corrected in S0e (§16.8 R5). |

### 21.2 S0 closeout

S0e is the **last** S0 batch. §12 phases S1–S6 (data layer → Case engine →
LiveScanner → similarity/frame canvas → risk/TradeRequest/approval → AI/weekly)
each require their own contract and operator approval (§16.4, §16.8 R8, P6
precedent). **Nothing auto-starts.** `test_s0e_acceptance` pins that no S1+
capability module exists yet.

### 21.3 S0e delivery record (`C-20261128-9`)

**Status**: ✅ S0e shipped on `strategy/sma20-sma50-crossover`. The zero-strategy
base is accepted; the orphan debt is registered, nothing is dropped, and no S1+
capability has auto-started. §16.2's S0e row stays frozen; §16.8 R1–R8 were
written **before** any edit, including the survey finding that §16.2's own
"Iris has no strategy nodes" gate was still violated.

| Item | Result |
|---|---|
| Contract first | §16.8 R1–R8 written pre-implementation after a read-only survey of all 40 created tables, their live writers, `iris_view.NODES` / `EDGES`, the 7 live-cycle modules, `backup.TABLES`, `news_read.py` docstring and the migration count. |
| Gate violation found and fixed (R1/R3) | `iris_view.NODES` still drew `strategy_1` ("V2-S1 · NFR Wheel") and `strategy_2` ("V2-S2 · Advisor / Manage") as `configured / current opening path`, though S0c deleted both engines and S0d retired the advisor config. Removed 5 strategy-era nodes (`option_plans`, `premium_ratio`, `advisor_score`, `strategy_1`, `strategy_2`) and 11 edges; kept 15 nodes / 9 edges (data → observation, drafts → approval → orders, operator-direct). Zero `column="strategy"` nodes. |
| Event fabric untouched (R2) | `GRAPH_VERSION = "iris-p2-events-v1"` in `iris_view.py` + `strategy_events.py`, event store, SSE route, `console.py` JS, `render_graph`'s generic `data-node-id` lookup and `snapshot()` all byte-for-byte. No new node, edge, table, migration or IBKR change (§16.4). |
| Orphan debt (R4 / §21.1) | 8 tables with zero live writers registered with creating migration, orphaning batch and remaining reads; `symbol_phases` explicitly **not** orphaned (retained writers). Plus 7 code/config debt items. **No `DROP TABLE`, no new migration, no backfill, no engine restart**; `backup.TABLES` unchanged (4 orphans were already listed, 4 never were). |
| Canonical news (R5) | `news_read.py` docstring's "17 readers" / "all 17 wrappers" / `indicators.py` copy corrected to the honest 12-site census; the activation-batch 17-site parity sweep is preserved as history. `SOURCE = CANONICAL`, CTE, `render()`, `score_sql()` byte-for-byte untouched; AST suite still `EXPECTED_SITES = 12`. Test-suite docstrings from the dark-launch batch stay verbatim. |
| Live cycle (R6) | Zero retired-module imports in `paper.py` / `loop.py` / `runtime.py` / `pulse.py` / `tasks.py` / `session.py`; zero strategy emits in `paper.py`; `runtime.STEPS` still `("Session","Bars","News","Drafts","Backup")`; retained `athena_strategy.drafts` / `.news` approval+news imports intact. |
| Honest test delta | Full suite **1032/1032 OK (skipped=1)** from 1010/1010 (skipped=1) = **+22**: exactly the 22 new `test_s0e_acceptance.py` guards. `test_iris_p1.test_node_states_are_honest_for_empty_data` retired 3 removed-node copy assertions and gained 5 absence assertions **within the same test** — no `Ran` change, no hidden failure. `news_read` AST suite **44/44** with `EXPECTED_SITES = 12`; S0* focused **88/88**; all 15 kept routes smoke-render (18/18 `test_s0c_zero_strategy`). |
| Verification | Full suite 1032/1032; AST 44/44; focused S0* 88/88; 15/15 route smoke; compileall OK; `uv lock --check` 29 packages; `git diff --check` clean; wheel (`athena_strategy_nfr`) 14 modules with zero retired modules; strict residual grep ZERO retired settings tokens / retired class names / advisor helpers / `strategy_1` / `strategy_2` / `V2-S1` / `V2-S2` in `apps/*/src` + `packages/*/src`; 2/2 mutation traps failed when broken (3 failures / 1 failure) and restored byte-identically (SHA-256 match); ledger machine check 146/146. |
| Explicitly not done | No table drop, no trim of `backup.TABLES`, no new Iris node/edge, no S1+ capability (pinned by `test_s0e_acceptance.TestCanonicalNewsAndS0Closeout.test_s1_capability_modules_do_not_exist`), no engine / 7799 restart. |
| Rollback | `git revert <sha>` restores the 5 Iris nodes, 11 edges and their `_node_states` entries, the `news_read.py` docstring, and deletes `test_s0e_acceptance.py`; no migration involved. |
| Next | **S1–S6** per §12, each with its own contract + operator approval. Nothing auto-starts. |

---

## 22. S1 data-layer contract (2026-11-29, pre-implementation, `C-20261129-1`)

> **Status: CONSOLIDATED, NOT APPROVED.** Written doc-first after a read-only
> survey on 2026-11-29 from the `s0/zero-strategy-baseline` tag (`5b1546a`).
> §12's S1 row stays frozen. §16.8 R8 and §21.2 require an explicit operator
> confirmation **before** any S1 implementation; **nothing auto-starts**.
> This section is a contract plus dispositions only — **zero code, zero
> migration, zero IBKR call, zero table change, zero deletion, zero engine
> restart**. The only files changed by this batch are documentation and
> ledgers.

### 22.1 Read-only survey evidence (2026-11-29)

| # | Finding | Consequence for S1 |
|---|---|---|
| E1 | Branch `strategy/sma20-sma50-crossover`: local HEAD == `origin/...` == tag `s0/zero-strategy-baseline` == `5b1546a`; ahead/behind `0 0`; worktree has only the excluded `?? .cursor/` and `?? docs/partnerships/`. S0 gates re-verified: 1032/1032 suite, ledger 146/146, `git diff --check` clean. | Clean rollback base for every S1+ batch; no pending push. |
| E2 | `migrations/` has **53** SQL files, highest `057_news_canonical.sql`; zero `DROP TABLE`. `apply_migrations()` discovers `sorted(*.sql)` and records the filename in `schema_migrations.version`. `packages/store/pyproject.toml` has a per-file `[tool.hatch.build.targets.wheel.force-include]` entry for each of the 53. | S1's one new table needs exactly **one** migration numbered `058+` (no pre-allocation, §10) **plus one** force-include line. |
| E3 | `market_bars` = `(symbol text, ts timestamptz, OHLCV numeric, source text)`, `UNIQUE (symbol, ts, source)`. `pricing.daily_bars()` filters `source IN ('ib-daily','ib-delayed')`; all other pricing helpers filter `ib-daily` / `ib-delayed` too. D111 already used an extra inert source (`ib-vix`) with zero schema change. `market_bars` is already in `backup.TABLES`. | A `source='ib-weekly'` row set needs **no new table and no schema change**, stays invisible to the existing rails, and is backed up automatically. |
| E4 | `broker.historical(contract, duration, bar_size, end)` hardcodes `whatToShow="TRADES"`, `useRTH=True`, `formatDate=1`; `history_span(symbol, "1 Y")` returns `(day, O,H,L,C,V)` tuples with error-162 handling; `daily_history()` is only `"60 D"`. **No weekly `barSizeSetting` call exists anywhere.** | S1 adds a narrow weekly pull method; it does not rewrite the existing broker methods used by the live cycle. |
| E5 | `weekly.weekly_bars(daily, as_of, adjustment_basis)` aggregates ISO weeks from daily sessions and flags `complete`; its docstring states `adjustment_basis` is a **caller-declared fact** and `None` ⇒ `no_data` + `adjustment_unavailable`. `trading_calendar.py` / `gap_audit.py` intact (P4 plumbing, §3.3). | IBKR weekly rows are authoritative; `weekly_bars()` is a cross-check / live preview builder, never an overwrite. Adjustment must be declared, never assumed. |
| E6 | **`EARNINGS` marks already exist.** `news.ingest_news()` → `_earnings()` (Nasdaq `api/calendar/earnings`, forward `EARNINGS_LOOKAHEAD_DAYS = 7`) → `_save_marks(conn, "EARNINGS", symbol, ...)` → `calendar_marks`, called every cycle from `paper.py`. This contradicts §3.1's "currently absent, new data dependency" and §13 risk #3. It only covers `settings.watchlist` (37 names), **not** the ~90-name SMA universe. | S1 does **not** build a new earnings source. It extends the existing ingestion to the SMA universe (paced) and honestly records that **historical earnings over the 2y window are unavailable** from a forward-only feed. |
| E7 | `symbol_facts` (018 + 027/044/049) has `classifiers` / `thesis` free text, **no sector→ETF column**. `pool.py` scrapes a `sector` string into `classifiers`. | §3.1's "existing symbol facts map sector" is not a usable join. S1 pulls VIX + SPY context and records `sector_etf = unknown`; it does not fabricate a mapping. |
| E8 | `SettingsPayload` has `watchlist` (live seed 37), `data_symbols` (4 VIX series, D111), `symbol_markets`, `guidance_symbols`. D92: the watchlist also drives chains / agents / drafts. §16.7 R3 deliberately deferred all SMA settings fields to S5. | The SMA universe must stay **isolated** from `watchlist`; adding ~90 tickers to the live cycle would flood it. Tier config therefore lives in a frozen versioned module, not in Settings. |
| E9 | Three S0-era guards will fail the moment S1 lands: `test_news_p3_n3.TestNoSchemaChange.test_no_058_migration` (pins `058*` absent + count 53), `test_pyproject_has_no_new_force_include` (pins no `058_`), and `test_s0e_acceptance.TestCanonicalNewsAndS0Closeout.test_s1_capability_modules_do_not_exist` (`S1_MODULES`). | These are **live guards, not docstrings**. The implementation batch must retire/replace them honestly with a count delta — never bypassed or deleted silently. |
| E10 | `docs/athena/04-settings-and-risk.md` §2 / §2c and `docs/athena/13-portfolio-advisor.md` §Cycle / §Pages / §Store still describe the advisor engine deleted in S0c; S0d only updated the two `guidance_symbols` rows. | Fold into this batch's documentation pass (§22.6). Historical decision records stay verbatim under a retirement banner. |

### 22.2 Planning gaps the original proposal missed

Recorded here so they are closed by contract, not discovered mid-implementation:

1. **Adjustment is not proven by `TRADES`.** §2.1 demands "adjusted prices only" and an `adjustment_basis` per case/frame, but IBKR `TRADES` with `useRTH=True` is unadjusted. S1 needs a two-pull design (R3), not a single `historical()` call.
2. **Earnings marks are already produced — but for the wrong symbol set.** The plan treats `EARNINGS` as a new dependency; the real gap is universe coverage and the **absence of historical** earnings for case labels (R6).
3. **No sector ETF mapping exists** as a join (E7), so §3.1's sector context cannot be built without a separate mapping batch.
4. **The pacing budget in §15.3 is underestimated.** It assumed 2 requests per symbol (~9–10 min). The honest design is 3 requests per symbol (weekly `TRADES`, weekly `ADJUSTED_LAST`, daily `1 Y`) plus context symbols: ~95 × 3 ≈ 285 requests → **≥14–15 min at 3 s**, longer with exponential backoff (R5).
5. **The zero-strategy acceptance guards are now a blocker, not a protection** (E9). A doc-only contract cannot leave them in place once S1 is approved.
6. **The trading universe and the SMA universe are different things.** §15's tiers must not be loaded into `watchlist` (E8); conflating them would silently change the live cycle's behavior.

### 22.3 Frozen boundary

- **Frozen and unchanged**: §2 (`sma-weekly-v1`), §3 (data layer), §10 (table list), §11 (D1–D8 + A1), §12 (S1 row), §15 (tiers / hard filters), §16.3 invariants, §16.4, §21.1 debt register.
- **S1 delivers exactly**: (a) frozen tier config, (b) IBKR weekly 2y + daily 1y pull with pacing and incremental tails, (c) weekly/daily persistence, (d) VIX + SPY context, (e) `EARNINGS` marks for the SMA universe (forward marks only), (f) one new table `sma_universe_verdicts` with daily suitability verdicts, (g) a read-only suitability display on the **existing** `/universe` route, (h) a documented IB Gateway runbook (§13 #6), (i) read-only dry-run → backup → persist (§12 exit gate).
- **S1 explicitly does NOT**: create `sma_cases` / `sma_case_frames` / `sma_case_features` / `sma_matches` / `sma_signals` (S2–S5); build the Case library, similarity, forecast, ghost frames or TradeRequests; emit signals or place orders; add SMA settings toggles or risk fields (S5); add Iris nodes, edges, new routes or SSE channels; retire option-flavoured `RiskLimits` fields; drop any orphan table or trim `backup.TABLES`; touch canonical news (`news_read.SOURCE = CANONICAL`), `strategy_events` / SSE, drafts / approvals / orders, `decide()` or account isolation (§16.3); restart the engine or 7799 (§14.3).
- **One new table, one new migration**, numbered `058+` at implementation time (§10: no pre-allocation).

### 22.4 Interpretation rulings (R1–R10, recommended defaults — confirm as a block)

- **R1 — weekly bars reuse `market_bars`, zero schema change.** Write IBKR weekly OHLCV with `source='ib-weekly'`, `ts` = Monday 00:00 UTC of the ISO week (`weekly_bars().week_start`). `UNIQUE (symbol, ts, source)` already is the `(symbol, timeframe, date)` key of §3.1. `pricing.*` filters keep these rows inert to the existing rails; `backup.TABLES` already includes `market_bars`. No `sma_bars` table, no `ALTER TABLE`.
- **R2 — IBKR weekly closes are the single source of truth for SMA.** `weekly_bars()` (P4) aggregates stored daily bars only to (i) build the live week-to-date **preview** (§8, visually marked, never a state transition) and (ii) cross-check the IBKR weekly row. A divergence beyond a declared tolerance raises `data_mismatch` and is surfaced; it **never silently overwrites** the IBKR row. Completed weeks only (§2.1).
- **R3 — adjustment honesty via two pulls.** S1 requests `TRADES` (full OHLCV) and `ADJUSTED_LAST` (adjusted close) for the same weekly window, then scales `open/high/low` by `adjusted_close / raw_close` per week and uses the **adjusted close series** for SMA10/20/50 and slope. `adjustment_basis = 'ib-adjusted-last-scaled'` is recorded per row. If `ADJUSTED_LAST` is unavailable (entitlement / error 162 / empty), the symbol is marked `adjustment_unavailable` + `no_data` and **never enters a case** — no raw prices disguised as adjusted (§2.1, §9). `broker.historical()` gains a narrow optional `what` parameter; its existing callers stay byte-for-byte.
- **R4 — daily bars reuse tested writers.** `history_span(symbol, "1 Y")` → `pricing.store_ib_daily()` (`ON CONFLICT (symbol, ts, source) DO UPDATE`). Incremental runs pull only the tail. VIX context reuses `data_symbols` / `index_history`; SPY weekly uses the same weekly pull. No new writer path.
- **R5 — pacing is a hard gate, not a suggestion.** One long-lived connection + request queue, ≥3 s between historical requests, exponential backoff on 162/timeout, per-symbol failure isolation (one bad symbol never aborts the run). Recomputed budget: ~95 symbols × 3 pulls ≈ 285 requests → **≥14–15 min** per full cycle; incremental daily tails ≈ 95 requests ≈ 5 min. The run is scheduled after US close (§8), never intraday. Runbook documents Gateway start, client-id slot, entitlement checks for `ADJUSTED_LAST`, and the ban-avoidance pacing rule.
- **R6 — earnings: reuse, extend, stay honest.** Reuse `news._earnings()` / `_save_marks()`; pass the SMA universe (paced, forward 7 days) so the §15.2 "no earnings within 5 trading days" gate has real marks for every scanned symbol. **Historical earnings over the 2-year case window are `unknown`** — the Nasdaq feed is forward-only; verdicts record `earnings_history = 'unknown'` and no case label may consume a fabricated date. No new source, no new table, no new dependency (§3.1 / §13 #3 corrected by E6).
- **R7 — missing sector context is an honest empty.** Verdicts carry `sector_etf = NULL` / `unknown` until a separate mapping batch defines it; `SPY` weekly return and `VIX` close still provide the environment axes (§3.2). No free-text `classifiers` string is coerced into a sector ETF (E7).
- **R8 — tier config is a frozen versioned module, not a Settings field.** New `sma_universe.py` holds §15's tiers, `SQ → XYZ` alias, dedup, tier tags, `watch_only` / `0.5×` metadata and `SMA_VERSION = "sma-weekly-v1"`. Rationale: §2.1 says changing a frozen parameter requires `sma-weekly-v2`, §16.7 R3 defers SMA settings to S5, and D92 forbids loading the universe into `watchlist` (E8). Module names (`sma_universe.py`, `sma_bars.py`, `sma_verdicts.py`) are deliberately **not** in `test_s0e_acceptance.S1_MODULES`; the obsolete guard is retired in §22.7, not evaded.
- **R9 — verdicts on one table, displayed on an existing route.**
  ```sql
  CREATE TABLE sma_universe_verdicts (
      symbol            text NOT NULL,
      as_of             date NOT NULL,
      tier              text NOT NULL,          -- core/t1/t2/t3/t4/t5
      scope             text NOT NULL,          -- active/watch_only/optional
      suitable          boolean NOT NULL,
      reasons           text[] NOT NULL DEFAULT '{}',  -- §2.4 + §15.2 codes
      score_weight      numeric NOT NULL DEFAULT 1.0,  -- 0.5 for t5 when enabled
      weekly_bars       integer NOT NULL DEFAULT 0,
      daily_bars        integer NOT NULL DEFAULT 0,
      adjustment_basis  text,
      sma20             numeric, sma50 numeric, sma20_slope3w numeric,
      adv_usd           numeric, borrow_fee_pct numeric, short_locate boolean,
      earnings_next     date,
      computed_at       timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (symbol, as_of)
  );
  ```
  Unsuitable symbols stay **visible with reason codes** (§2.4): `history_short`, `thin_liquidity`, `penny`, `internal_gap` / `halt`, `no_borrow` / `borrow_expensive`, `no_prior_hill`, `earnings_near`, `below_sma50` / `slope_down`, `adjustment_unavailable`. Tier 4 stays `watch_only` until 100 completed cases (§15.2); Tier 5's `0.5×` is **recorded, not applied** until S4. Rendering extends the existing `/universe` page — **no new route, no new Iris node**. Borrow / short-locate values that IBKR cannot supply are `unknown`, never `false`-as-a-guess.
- **R10 — dry-run → backup → persist, in that order.** (1) read-only dry-run report: planned symbol count, request budget, per-symbol bar counts, adjustment availability, verdict preview, zero writes; (2) operator review; (3) `backup` snapshot (existing `backup.TABLES`, which already covers `market_bars` / `calendar_marks`); (4) persisted run. No engine / 7799 restart as a side effect (§14.3). No `DROP TABLE`, no trim of `backup.TABLES`, no backfill of orphan tables (§16.3.4 / §16.8 R4).

### 22.5 Disposition per §21.1 debt item

Every registered item gets an explicit S1 answer. **S1 retires exactly one** code item; the rest stay inert and are re-assessed only when a later phase owns the replacement surface (per the operator's "start S1, do not spend another batch on removal" decision).

| §21.1 item | S1 action | Re-assess at |
|---|---|---|
| `iv_marks` | Keep. No drop, no backfill, no trim. | S2 (case/feature engine defines the replacement) |
| `chain_marks` | Keep. | S2 |
| `option_plans` | Keep the table. **S1 removes the always-empty `cockpit.screen_bar` plan lookup** (see code item below). | S5 (TradeRequest rewrite) |
| `option_choices` | Keep. | S5 |
| `mock_signals` | Keep. | S2 |
| `advisor_signals` | Keep. Its `iris_view.snapshot` count stays a read-only orphan read. | S6 doc closeout |
| `rv_marks` | Keep. | S2 |
| `forecast_marks` | Keep. | S4 (forecast replaces it) |
| `symbol_phases` | **Not debt** — retained writers (`pool` / `drafts` / `pages`). No action. | — |
| Option-flavoured `RiskLimits` fields | Keep. No live payload migration in S1. | S5 `athena_risk` / risk-surface rewrite |
| `options.py` (pure math, zero callers) | Keep. S1 has no pricing need. | S2 (case engine owns pricing) |
| Simulation replay surface | Keep. | S2 / S4 (case-library replay) |
| `drafts.py` strike-menu helpers + dead emitter graph | Keep. | S5 TradeRequest + approval rewrite |
| `cockpit.screen_bar` `option_plans` lookup | **RETIRED IN S1** — the only debt this phase removes, as part of the `/universe` verdict display pass. Its result is always empty. | — |
| Historical advisor sections in `docs/athena/04` / `13` | **CLOSED IN THIS BATCH** (`C-20261129-1`) — retirement banners added, history verbatim (§22.6). | — |
| `test_news_p3_n3.py` / `test_news_p3_backfill.py` docstrings ("17 wrappers") | Keep verbatim as dark-launch history. **But** `test_news_p3_n3.TestNoSchemaChange` and `test_s0e_acceptance.S1_MODULES` are live guards, not docstrings — retired honestly in the S1 implementation batch (§22.7). | S1 implementation |

### 22.6 Documentation pass (`C-20261129-1`)

- `docs/athena/04-settings-and-risk.md` and `docs/athena/13-portfolio-advisor.md` receive a **retirement banner** near the top stating: the advisor / wheel engines were deleted in S0c, their config retired in S0d, no code reads `advisor.*`, and the only surviving field is top-level `guidance_symbols` (`SPY, QQQ, IWM, EEM, SMH, NVDA`). **All existing text stays verbatim** (§21.1: historical decision records are not rewritten).
- `docs/plan/00-plan-order.md` booklet-16 row next pointer moves from "下一步 S1（需新契约与操作者批准）" to this §22 consolidated contract.
- `CHANGELOG.md`, `logs/2026-11-29.md`, `.workbuddy/memory/2026-11-29.md` record the batch.

> **Superseded by `C-20261129-2` (2026-11-29, additive note — the bullet above stays verbatim as history).** The operation described in the second bullet moved the next pointer *within the old 2,064-character booklet-16 index row*. That entire old plan order has since been **simplified**: `docs/plan/00-plan-order.md` is now a slim, Booklet-16-only plan order, and the old master plan (including that long index row) is preserved byte-exactly in `docs/plan/00-plan-order-archive.md`. Booklets 01–15 carry archival banners. The current pointer now lives in `00-plan-order.md` §2. No ruling, contract or phase gate in this booklet changed.

### 22.7 Verification gate for the **implementation** batch (not this doc batch)

- Full suite green from **1032/1032** with an **honest** delta: the three S0-era guards in E9 must be retired/replaced with an explicit count change and a note, never deleted silently or left failing.
- New `test_s1_data_layer.py`: frozen tier config + alias/dedup, `ib-weekly` persistence shape, `ADJUSTED_LAST` scaling arithmetic, `adjustment_unavailable` honesty, completed-week rule, pacing queue ≥3 s, incremental tail, `EARNINGS` universe coverage, verdict reason codes, Tier-4 `watch_only`, Tier-5 `0.5×` recorded-not-applied, zero new routes/nodes, zero `DROP TABLE`, `backup.TABLES` unchanged, no orders. Mutation traps (empty haystack / fake adjusted basis / fabricated borrow) must fail and restore byte-identically (SHA-256).
- `news_read` AST suite still **44/44** with `EXPECTED_SITES = 12`; all **15** kept routes smoke-render; compileall; `uv lock --check` (29 packages); `git diff --check`; wheel contains **54** migrations with the new `058*` `force-include` line; ledger machine check; strict residual grep; `2/2` mutation traps.
- Real Postgres dry-run evidence: zero writes before backup, then real weekly + daily rows, verdict rows with reason codes, and `adjustment_unavailable` / `no_data` honesty for any symbol IBKR cannot adjust. Zero orders, zero engine restart.
- One independent commit / rollback per batch, excluding `.cursor/` and `docs/partnerships/` (§16.3.5). Ledger + memory per batch.

### 22.8 Approval gate and rollback

- **Operator confirmation is required before any S1 implementation** (§14, §16.8 R8, §21.2, P6 precedent; doc-first discipline). Confirming §22 authorises **S1 only** — S2–S6 each still need their own contract and approval. Nothing auto-starts.
- Once confirmed, S1 implementation is a separate batch with its own pre-implementation check, delivery record (§23), verification and independent commit. If the operator rejects a ruling, the contract is amended **before** code, never patched in code.
- Rollback for this doc batch: `git revert <sha>` restores the four documentation files and deletes `logs/2026-11-29.md`'s entry; **no migration, no code, no data** involved. Rollback baseline for all S1+ work remains the annotated tag `s0/zero-strategy-baseline` (`5b1546a`).

---

## 24. Key UX requirements — critical screens (2026-11-30, pre-mock, `C-20261130-1`)

> **Status: CONSOLIDATED, NOT APPROVED.** Written doc-first on 2026-11-30 at HEAD
> `ebfc1cb` on `strategy/sma20-sma50-crossover`, after a read-only survey of
> §§1–10, §12, §15, §22 and the repo's actual design surface (`design/README.md`,
> `design/index.html`, `design/shared/console.css`, `design/shared/athena.js`,
> `design/tokens/tokens.css`, `design/*/spec.md`).
>
> The operator asked to design UI/UX mocks for the **new critical screens** and to
> **start with key UX requirements for review and approval before any implementation**.
> This section is that requirements contract. It is **doc-only**: **zero mocks,
> zero HTML, zero PNG, zero production code, zero routes, zero Iris nodes/edges,
> zero SSE channels, zero migrations, zero tables, zero IBKR calls, zero settings
> fields, zero token edits, zero engine restart**. Nothing auto-starts.
>
> **§23 is reserved** for the S1 implementation delivery record (§22.8); this
> section is numbered **§24** so that reservation is not consumed. §12's phase
> order is unchanged: approving §24 authorises **mock drawing only**, not S1–S6
> implementation.

### 24.1 Why a UX contract first

The technical build (§12 S1–S6) is further out. Locking the UX contract now is
what makes the eventual build follow the intended product instead of the other
way round. §9 already defines the console surfaces in outline; §24 makes them
reviewable: screen inventory, per-screen information hierarchy, cross-screen
invariants, honest states, the animation contract, the design-system fit,
proactive planning gaps, and an explicit approval checklist.

Authority, all read-only this batch: §1.2 (goals / visual animated console),
§2 (`sma-weekly-v1` state machine, `RE_TEST` / `GRIND` path sub-phases, suitability
gates), §5.3–5.4 (bounded AI, forecast fan), §6 (frame-exact comparison /
ghost-car rendering), §7 (risk, TradeRequest, accounts), §8 (daily loop, realtime,
preview), §9 (console / visual spec), §15 (tiered universe), §22 R1–R10 (data-layer
honesty, `unknown` values, no new route in S1), §1.4 / §16.3 (kept foundations).

### 24.2 Governing principle (P0) — shape first, numbers second

**Athena SMA is a visual shape-comparison instrument, not a numeric scoring tool.**
The primary object on screen is the *shape of the price path* — hill forming above
SMA20, the SMA20 retest, the second rally that fails (`RE_TEST`), the grind around
the line (`GRIND`), and the path down to the SMA50 zone. Numbers are a secondary
annotation layer on top of that shape.

Consequences, binding on every screen below:

- The **decision** is "does this shape resemble the shapes that worked before",
  expressed through frame-exact comparison and ghost futures — never a rigid
  numeric threshold comparison or a pass/fail badge on a level.
- Path sub-phases (`RE_TEST`, `GRIND`, `CLEAN_DROP`, …) are **first-class visual
  elements** (tags on the path, distinct line treatment), not a footnote.
- No screen presents a single numeric verdict as *the* answer. Confidence and
  dispersion are always shown alongside, never hidden (§5.4 / §13 #5).
- A forecast is a **fan** (5/50/95 percentiles) or a **distribution** (median +
  IQR), never a single line (§8).

### 24.3 Screen inventory — six new critical screens

These are the **new** SMA surfaces. Canvases 01–13 in `design/` are the retained
foundations (ops home, drafts/approvals, accounts, settings, news, history,
positions, risk-control UI, AI audit) and are **not redesigned** in this round.

| # | Screen | Job to be done | Anchors | Priority |
|---|---|---|---|---|
| **A** | **SMA Cockpit / live case board** | "What is happening across my live cases right now?" | §9.1, §8, §1.2 | P0 |
| **B** | **Current-week analysis & entry likelihood** | "Where is this symbol in its weekly hill/retest, and is a case likely to open?" | §2.1–2.4, §3, §8 | P0 |
| **C** | **Case comparison canvas (ghost-car)** | "Does this live case's shape resemble the cases that worked?" — **the core asset** | §6, §9.2, §5.4 | P0 |
| **D** | **Case library browser** | "What did past cases look like, and what did they do?" | §5.1–5.2, §9.3, §2.3 | P1 |
| **E** | **Universe suitability & verdicts** | "Which symbols fit the strategy today, and why not the others?" | §2.4, §9.4, §15, §22 R9 | P1 |
| **F** | **Trade request, portfolio risk & AI verbal note** | "Do I take this trade, at what size, with what heat, and what does the AI say?" | §7, §5.3, §9.5, §8 | P1 |

### 24.4 Per-screen key UX requirements

**A · SMA Cockpit / live case board**

- One card per symbol currently in `WATCH` / `SETUP` / `TRIGGERED` / `IN_TRADE`.
  `IDLE` symbols get **no card** (they belong on screen E) — no wall of noise.
- Information hierarchy, top-down: (1) symbol + **state chip** (text label, not
  colour-only); (2) a **miniature hill / retest shape sparkline** — the primary
  visual; (3) case-day `N` + **path sub-phase tag** (`RE_TEST` / `GRIND` /
  `CLEAN_DROP` / …); (4) a secondary numeric rail: median + IQR time-to-SMA50,
  TP zone, expected R, heat, `LOW/MID/HIGH` confidence, red-flag chips.
- Primary interaction: click a card → screen C, carrying the symbol and case-day.
- Realtime: state transitions and sparkline extension animate **only on a real
  SSE/Iris event**; no idle looping motion (§6.4, §9.1).
- Honest empty: `no open cases` with the last daily-run timestamp — never a blank grid.
- Must **never** appear: IVR / DTE / option-chain / wheel / advisor / Strategy 1–3
  language; a "SMA50 must break" pass/fail badge; any fabricated value.

**B · Current-week analysis & entry likelihood**

- Per symbol: 2y adjusted **weekly** bars with SMA20 / SMA50 lines; the hill and
  the retest path are the hero, not the numeric distance-to-line.
- The **current week-to-date bar is a PREVIEW**: visually distinct (dashed /
  ghosted) with an explicit "preview — not a completed week" label. It **never**
  triggers a state change in the UI; the state chip only changes after a completed
  weekly bar and the after-close daily run (§2.1, §8, §13 #4).
- Entry likelihood is a **qualitative band** ("watch / setup forming / triggered")
  with the driving reason codes beside it — **never a fabricated percentage**.
- `adjustment_basis` is visible. `history_short`, `adjustment_unavailable`,
  `data_mismatch` are explicit states, not silently dropped (§22 R2–R3).
- Timestamps carry a timezone and a "week of" label; weekly bars are ISO weeks
  anchored to ET sessions, stored at Monday 00:00 UTC (§22 R1) — the UI must not
  imply a Sunday or local-time week start.
- Must **never**: render week-to-date values as completed-week facts, or show raw
  `TRADES` prices disguised as adjusted (§2.1, §22 R3).

**C · Case comparison canvas (ghost-car) — the core asset**

- **Top**: the live case, `N` frames, full colour, **solid** lines.
- **Below**: Top-10 library cases, each rendered with **exactly the same `N`-frame
  window, aspect ratio and axis normalization** as the live card, so shapes are
  visually comparable (§6.4). Cross-symbol comparison uses ATR / percentage-
  relative vectors, **no dollar amounts on the comparison axes** (§6.2).
- Each library card additionally shows its **future frames `N+1 … completion` as
  dashed / ghosted lines at a fixed opacity (~35%)** — the "GTA ghost car" ahead —
  visually unmistakable from the solid observed past.
- A **persistent legend** states: solid = observed, dashed = library future, and
  an on-screen anti-look-ahead statement: library futures are a **forecast aid
  only and never influence the match** (§6.3, §12).
- **Frame scrubber** over case-day indices; pre-trigger frames are negative when
  the `TRIGGERED` anchor exists, with a SETUP-anchor fallback (D2, §6.1).
- **Per-frame numbers drawer**: normalized vector, weekly-SMA context snapshot,
  `preview` flag — opened on demand, never replacing the shape.
- **Similarity score breakdown** per case (per-frame distance, recency weights,
  trigger-adjacent double weight) plus `match_confidence` = Top-1 separation;
  always displayed, not hidden (§6.3).
- **Forecast fan chart**: 5/50/95 percentile fan for coming days/weeks, never a
  single line; plus median + IQR time-to-SMA50, expected `RE_TEST` / `GRIND`
  counts, MAE distribution, R-multiple distribution, expected holding period,
  MAE-derived stop, `LOW/MID/HIGH` confidence (§5.4, §8).
- Click a library card → that historical case's **full path** with labels and
  outcome stats (→ screen D).
- Animate on new frames via the existing SSE event fabric only; no fake motion.
- Honest degraded states: below **50 completed cases** the canvas shows
  `insufficient_library` with progress toward the gate and **no fabricated Top-10**
  (D5); `no_data` / `adjustment_unavailable` cases are omitted **with the reason
  shown**, never faked.

**D · Case library browser**

- Filter by all label families in §2.3: path, duration, hill, environment,
  narrative, touch style. Multi-select, with counts per facet.
- Each case: frame film rendered **on demand from stored parameters** (no PNG
  hoarding, §5.1), labels, outcome stats, `adjustment_basis`.
- Compare/overlay: select cases to overlay on a common normalized axis.
- Weekly-report view: completed-case review with **conditional-stat drift** (§8).
- First-class **cold-start** state: library count + progress toward the 50-case
  similarity gate and the Tier-4 100-case gate, both visible (D5, §15.2, A1).

**E · Universe suitability & verdicts**

- **Extends the existing `/universe` route** — no new route in S1 (§22.3 / R9).
- **Every** symbol stays visible with `tier` (core/t1…t5), `scope`
  (active/watch_only/optional), the `suitable` verdict, and **reason codes**.
  Unsuitable symbols are **never silently filtered out** (§2.4, §22 R9).
- Tier-4 `watch_only` until 100 completed cases, Tier-5 `0.5×` **recorded-not-
  applied** (per §22 R9) shown as explicit badges, never applied silently or
  implied to be live.
- `unknown` borrow / short-locate / sector-ETF values are shown as **unknown**,
  never `false`-as-a-guess (§22 R6–R7, R9).
- The operator caution list (`SMTC`, `SITM`, `MSTR`, `CRWV`, `NBIS`, `BMNR`)
  appears as `below_sma50` / watch, enforced **mechanically** by the live gate —
  no hand-maintained blacklist in the UI (§15.2 #5).

**F · Trade request, portfolio risk & AI verbal note**

- TradeRequest card (§7.3): symbol, direction (short stock), **risk-derived qty**,
  entry method (GTC limit at pullback + per-request market fallback flag), stop
  price + type, TP zone (SMA50 path), **Top-3 match summary** with conditional
  stats + expected R + expected duration, **before/after portfolio heat & beta**,
  full red-flag list.
- Approval flow **unchanged**: approve / amend / reject, zero orders without
  approval, every exit its own approval (§7.3, §12, §14.3). No auto-approve.
- Portfolio heat dashboard (§7.2): 1% NAV per-signal, sector / theme / total /
  beta caps, current-vs-cap bars, per-account NAV & heat budgets, and the
  **per-account strategy toggle** across the 3 accounts (account 3 default).
  Account id **masked / configurable**, never a hard-coded product truth (§7.4,
  `design/README.md`).
- **AI verbal recommender** (§5.3, S6): a short, clearly-labelled **verbal note on
  the SMA20 entry signal only**, quoting engine numbers. Visually **subordinate**
  (a side note, never a decision button). Forbidden: numeric invention, news-based
  trading calls, price targets not derived from the case aggregate.
- **News lens**: information-only panel, no strategy coupling, no "trade this
  news" affordance (§1.3, §1.4).

### 24.5 Cross-screen invariants (binding on all six)

| # | Invariant | Source |
|---|---|---|
| I1 | **Honest states everywhere**: `insufficient_library`, `no_data`, `adjustment_unavailable`, `no_borrow`, `data_mismatch`, `unknown`, `history_short`, `below_sma50`, `earnings_near`. Never a fabricated value, never an unexplained infinite spinner. | §9.5, §22 |
| I2 | **No look-ahead**: library futures are rendering aids only, never part of the match; ghost always dashed; entry = next open. | §6.3, §12 |
| I3 | **Preview discipline**: week-to-date / intraday preview visually marked, never triggers a state transition. | §2.1, §8, §13 #4 |
| I4 | **Shape first, numbers second** (P0 above). | §2.2, §6 |
| I5 | **Normalized comparability**: ATR / percentage-relative vectors; no dollar amounts on comparison axes. | §6.2 |
| I6 | **Animation on real events only** via SSE/Iris; no fake motion, no autoplay loops. | §6.4, §8, §9.1 |
| I7 | **Confidence displayed, not hidden**: `match_confidence`, dispersion, `LOW/MID/HIGH`. | §5.4, §13 #5 |
| I8 | **AI strictly verbal & bounded** (§5.3). | §5.3, S6 |
| I9 | **News = information lens only**. | §1.3, §1.4 |
| I10 | **Human approval gate**: no orders without approval, no auto-approve. | §7.3, §12, §14.3 |
| I11 | **Account isolation**: per-account toggle, masked / configurable account id. | §7.4, §16.3 |
| I12 | **Togglable config retained**; no forced-on strategy, no legacy strategy UI. | §1.3, §1.4, §7.5 |
| I13 | **Single strategy**: zero IVR / DTE / option-plan / wheel / advisor / Strategy 1–3 surface. | §1.3, §4, §7.5 |
| I14 | **Realtime event updates retained** as the live update fabric. | §1.4, §8 |

### 24.6 Animation & realtime contract

"Very visual / animated" (operator brief) is satisfied by **event-driven motion**,
not by continuous decoration: state-chip transitions, sparkline/frame extension,
ghost-card reflow on a new frame, fan-chart re-render on a new daily run — all
driven by the existing `strategy_events` + SSE + Iris fabric (§1.4). Every moving
element must be traceable to a real event or a user action (scrubber, filter,
click). A reduced-motion preference is respected (see G5).

### 24.7 Design-system fit (repo reality — stack-agnostic requirements)

The repo ships **offline static HTML mocks**, not a React/Next.js/Tailwind/shadcn
app: each canvas is `design/<NN>-<screen>/index.html` + `spec.md`, sharing
`design/shared/console.css`, `design/shared/athena.js` and
`design/tokens/tokens.css`. Angled dark Cursor-inspired UI, sharp 2–6px corners,
clipped accents, mono accents. `design/README.md` is explicit: **product truth for
behaviour lives in `docs/athena/`; these screens are ideation fixtures**.

Therefore the eventual mocks **must**:

- Reuse the existing token / component system and register **any new colour in
  `tokens/tokens.css` first** (no one-off hex in a screen).
- Reuse `Athena.toast`, `modal`, `panel`, `confirmAction`, `simulateLoading`,
  `sparkline`, `bars`, `Athena.DATA`, `historyRows`.
- Add new primitives as **registered components**, not one-offs: ghost-frame path
  renderer, forecast fan chart, frame scrubber, normalized-comparison axes,
  state chip, path-sub-phase tag.
- Use new canvas numbers (15+) and cite this §24 in each new `spec.md`.
- **Not** introduce a new framework, build step, or dependency.
- Leave canvases 01–13 (retained foundations) untouched.

### 24.8 Planning gaps — things not yet specified (proactive, not blocking)

Recorded so the mock batch answers them by contract rather than discovering them
mid-drawing. Each has a recommended default in §24.9.

- **G1 · Navigation / IA.** §9 says "new Iris page section" but defines no nav
  model between A–F, nor where the SMA workspace sits relative to the ops home.
- **G2 · Card density.** No rule for how many live cases the board shows before
  grouping or a compact mode is needed.
- **G3 · Ghost constants.** §6.4 gives "e.g. 35%" but does not freeze opacity,
  dash pattern or the "identical axes" normalization constant.
- **G4 · Colour semantics conflict.** The repo tokens `--ath-up:#16c784` (green) /
  `--ath-down:#ea3943` (red) follow the **US** convention; for a Chinese-user
  trading console the CN convention is **涨红 / 跌绿** (up red, down green). Using
  the existing tokens unchanged would render price direction backwards for the
  operator. Strategy P&L needs a separate palette so "down" is not simultaneously
  "green = good" and "green = price fell".
- **G5 · Accessibility.** State chips must not be colour-only; dashed ghost lines
  must be distinguishable without colour; a reduced-motion path is needed for the
  very animated panels.
- **G6 · Time / timezone labels.** Weekly bars are ISO weeks anchored to ET
  sessions, stored Monday 00:00 UTC (§22 R1); no screen-level rule for date,
  "week of", or timezone labels exists.
- **G7 · Responsive / mobile.** `console.css` is a fixed 216px-sidebar desktop
  grid; no requirement for mobile or narrow viewports has been given.
- **G8 · Fixture honesty.** `design/README.md` allows realistic fake numbers, but
  §9.5 forbids fabricated values in the real product. New canvases need a visible
  **"IDEATION FIXTURE — not live account data"** marker so mock numbers are never
  mistaken for engine output — especially for honest-state screens.
- **G9 · Cold-start as the common case.** With D5's 50-case gate, "0 completed
  cases" is likely the most-seen state for weeks. Empty states must be
  **first-class screens**, not afterthoughts.
- **G10 · Weekly report delivery.** §8 defines a weekly report but not whether it
  is a screen, a notification, or both; no new channel has been authorised.

### 24.9 Rulings for the operator (U1–U8, recommended defaults — confirm as a block)

- **U1 — Screen inventory = A–F** (§24.3), priorities P0 = A / B / C, P1 = D / E / F.
  Canvases 01–13 stay as retained foundations.
- **U2 — P0 principle = shape first, numbers second** (§24.2). Path sub-phases are
  first-class visual elements. No numeric pass/fail verdict on a level; the
  decision is shape resemblance via frame comparison.
- **U3 — Ghost-car rendering** = live card on top + Top-10 identical-window cards
  below + dashed ~35% future frames + persistent solid/dashed legend + on-screen
  anti-look-ahead statement. Freeze opacity / dash / axis constants in
  `tokens/tokens.css` before drawing (closes G3).
- **U4 — Cold start** = `insufficient_library` below 50 completed cases; honest
  states and empty states are **first-class, designed screens** (closes G9, I1).
- **U5 — Design system** = existing offline static HTML mocks + tokens / console /
  athena.js, new registered primitives, new canvas numbers 15+, each `spec.md`
  citing §24. **No new framework** (closes G1 partially, G8).
- **U6 — Colour semantics** = add **new** `--ath-price-up` / `--ath-price-down`
  tokens following the **CN convention (涨红 / 跌绿)** for price bars, keep the
  existing `--ath-up` / `--ath-down` untouched until separately ruled, and give
  strategy P&L its own palette (closes G4). **No token file is edited in this
  doc batch** — this ruling governs the mock batch only.
- **U7 — AI recommender** = bounded verbal note on screen F only, quoting engine
  numbers, visually subordinate; news = information lens only (I8, I9).
- **U8 — Scope of this approval** = approving §24 authorises **mock drawing only**.
  S1–S6 implementation still follows §12 with its own per-phase contract and
  approval; nothing auto-starts.

**G1 / G2 / G5 / G6 / G7 / G10** are recorded as open, with working defaults for
the mock batch: single "SMA" workspace with six sections and the ops home kept as
the landing page (G1); group-by-state with a compact mode (G2); text labels +
patterns + reduced-motion (G5); ET date + "week of" + explicit timezone (G6);
desktop-first, **no mobile mock in this round** (G7); one weekly-report screen plus
a digest notification, no new channel (G10). The operator may override any of them
at approval.

### 24.10 What this batch explicitly does NOT do

- Zero mocks, zero `index.html`, zero `spec.md`, zero PNG/SVG asset, zero rendered
  or printable artifact.
- Zero production code, zero routes, zero Iris nodes/edges, zero SSE channels,
  zero migrations, zero tables, zero IBKR calls, zero settings fields, zero token
  edits, zero engine / 7799 restart.
- Zero changes to canvases 01–13; zero edits to §2 / §3 / §10 / §11 / §12 / §15 /
  §16.3 / §16.4 / §21.1 / §22 (all frozen boundaries stay verbatim).
- Zero changes to canonical news, SSE/Iris fabric, drafts/approvals/orders,
  account isolation, `decide()`.
- `.cursor/` and `docs/partnerships/` remain excluded from the commit.

### 24.11 Approval gate, next batch, rollback

- **Operator review and approval of §24 is required before any mock is drawn.**
  This is the review gate the operator explicitly requested ("start with key UX
  requirements and let me review and approve before going to implementation").
- On approval, the **mock-drawing batch** is a separate batch with its own
  pre-drawing check, delivery record, verification and independent commit. Mocks
  are **design fixtures**, not implementation; §12's S1–S6 phase gates are
  unaffected and each phase still needs its own contract + approval (§16.8 R8,
  §21.2, §22.8).
- If a ruling is rejected, §24 is amended **before** any drawing, never patched
  into a mock.
- Rollback for this doc batch: `git revert <sha>` restores the documentation files
  and removes the ledger entry; **no migration, no code, no data**. S1+ rollback
  baseline remains the annotated tag `s0/zero-strategy-baseline` (`5b1546a`).

## 25. Round-1 UX mock delivery record (2026-11-30, `C-20261130-2`)

> **Status: DELIVERED as design ideation fixtures.** This is a separate batch from the
> §24 requirements contract. The operator's instruction — "Just start a round of mocks
> first else its impossible to see what is decided and planned" — moved the review from
> a text-only approval gate to a **visible round-1 board**. §24 remains
> `CONSOLIDATED, NOT APPROVED`; its rulings U1–U8 are used as the **working basis** for
> these mocks, not as an approved implementation contract.

### 25.1 What was drawn

Six canvases, screens A–F (§24.3), numbers **15–20**, each `index.html` + `spec.md`
citing §24. Canvases 01–14 are retained foundations and are untouched.

| # | Screen | Canvas | Lines (html + spec) | Priority |
|---|---|---|---|---|
| A | SMA cockpit / live case board | `design/15-sma-cockpit/` | 170 + 31 | P0 |
| B | Current-week analysis & entry likelihood | `design/16-sma-current-week/` | 229 + 32 | P0 |
| C | Case comparison (ghost-car) — core asset | `design/17-sma-comparison/` | 237 + 37 | P0 |
| D | Case library browser | `design/18-sma-library/` | 190 + 32 | P1 |
| E | Universe suitability & verdicts | `design/19-sma-universe/` | 162 + 29 | P1 |
| F | Trade request, risk & AI verbal note | `design/20-sma-trade-request/` | 167 + 32 | P1 |

### 25.2 Shared primitives (additive, registered)

- `design/tokens/tokens.css` — +15 lines, additive only: `--ath-price-up` / `--ath-price-down`
  (CN 涨红 / 跌绿), `--ath-pnl-gain` / `--ath-pnl-loss` (separate P&L palette), `--ath-observed`,
  `--ath-ghost`, `--ath-sma20`, `--ath-sma50`, `--ath-trigger`. Existing `--ath-up` / `--ath-down`
  are untouched, so canvases 01–14 are unaffected.
- `design/shared/sma.css` (215 lines) — additive component layer; `console.css` untouched.
- `design/shared/sma.js` (283 lines) — `window.AthenaSMA` with `frame()` / `spark()` / `fan()` /
  `weekly()` and deterministic `fixtures`; `athena.js` untouched.
- `design/index.html` (+49) — new "Athena SMA · round-1 mocks" section with six cards.
- `design/README.md` (+46) — six table rows, a round-1 section, and two SMA rules.

### 25.3 Invariants demonstrated

- **Identical axes (§6.4 / G3)**: every comparison frame renders on `viewBox="0 0 300 110"` with
  one fixed ATR-relative domain (−2.6 … +3.2) and a fixed 24-frame window — verified across the
  live card, all ten ghost cards and the full-path overlay: **one distinct viewBox**.
- **Legible labels (G5)**: `frame()` emits **no SVG `<text>`**; axis / zone / sub-phase labels are
  HTML (`.sma-axislabels`). A 300-unit viewBox scaled into a wide card magnifies 9px SVG text into
  oversized, unreadable labels — caught by a headless-Chrome visual review and fixed in this batch
  (also screen-reader readable, not colour-only).
- **Ghost-car**: dashed `5 4` at `opacity: .35`, a vertical zipper at case-day `N`, a persistent
  solid/dashed legend, and an on-screen anti-look-ahead statement (I2).
- **Preview discipline**: the WTD bar is hollow / dashed, labelled, and never changes state (I3).
- **Honest + cold-start states**: `NO_OPEN_CASES`, `INSUFFICIENT_LIBRARY` (34/50 and 34/100 gates),
  `HISTORY_SHORT`, `ADJUSTMENT_UNAVAILABLE`, `DATA_MISMATCH`, `NO_DATA`, `NO_MATCHING_CASES` — all
  first-class, none fabricated (I1 / G9 / U4).
- **Shape first**: the shape sparkline / frame is the primary visual; the numeric rail is secondary
  (P0 / I4). Path sub-phases (`RE_TEST`, `GRIND`, …) are rendered as first-class tags.
- **Colour semantics**: price follows CN 涨红 / 跌绿, strategy P&L uses a separate palette; a legend
  and a "why two palettes?" panel make the split explicit (G4 / U6).
- **Bounded AI**: the screen-F note is verbal, visually subordinate, quotes engine numbers only and
  is never a decision button (I8 / U7). The news lens is information-only (I9).
- **Approval gate**: approve / reject pass through gated confirms; no auto-approve (I10).

### 25.4 What this batch does NOT do

- **No production code**: zero routes, zero Iris nodes/edges, zero SSE channels, zero migrations,
  zero tables, zero IBKR calls, zero settings fields, zero engine restart.
- **No change to §24 status** (`CONSOLIDATED, NOT APPROVED`) and **no change to §12 S1–S6 gates**.
- Canvases 01–14, `console.css`, `athena.js` untouched; `.cursor/` and `docs/partnerships/` excluded.
- No new framework, build step or dependency — offline static HTML only.

### 25.5 Verification

```
node --check (6 inline scripts)                    6/6 OK
fake-DOM execution (athena.js + sma.js + inline)   6/6 OK; SVG rendered on A–D
identical-axes invariant                           12 frames → 1 distinct viewBox "0 0 300 110" PASS
CSS class coverage (6 canvases)                    unresolved literal classes = 0
                                                   (2 `cls` hits are JS string interpolations, not CSS)
nav targets                                        6/6 index.html resolve
headless-Chrome render                             6/6 PNG produced; visual review of A / B / C / E
visual defects found & fixed                       oversized SVG frame labels → HTML .sma-axislabels;
                                                   clipped weekly PREVIEW label; duplicate WATCH_ONLY badge
```

### 25.6 Rollback

`git revert <sha>` removes canvases 15–20, `sma.css`, `sma.js`, the additive tokens and the
hub / README / ledger rows; **no migration, no code, no data**. S1+ rollback baseline remains the
annotated tag `s0/zero-strategy-baseline` (`5b1546a`).

---

## 26. Standalone rendering repair for round-1 mocks (2026-11-30, `C-20261130-3`)

> **Status: DELIVERED — design fixtures only.** This batch repairs **how the six round-1 mocks
> render**. It changes no UX decision: §24 remains `CONSOLIDATED, NOT APPROVED`, §12 S1–S6 gates
> are untouched, and **zero production code, routes, Iris nodes/edges, SSE channels, migrations,
> tables, IBKR calls, settings fields or engine restart** were introduced. §23 stays reserved for
> the S1 implementation delivery record (§22.8).

### 26.1 Operator-reported defect and root cause

Operator report: *"Your screens are not rendering nicely. In a mess please load them properly"*.
The §25.5 headless-Chrome check rendered canvases from the **full `design/` tree**, where
relative assets resolve — so the defect was invisible to that check.

WorkBuddy's artifact-card preview serves each HTML file in an **isolated root containing only
that `index.html`**. Canvases 15–20 referenced `../shared/console.css`, `../shared/sma.css`,
`../shared/athena.js` and `../shared/sma.js`; `console.css` additionally performed
`@import url("../tokens/tokens.css")` and `background: url("../logo/03-strangle.svg")`. In an
isolated root all six resolve to nothing, so the pages came up **unstyled, with no SVG charts**.
The hub `design/index.html` was unaffected because its CSS is already inline — which is why only
the six screens looked broken.

**Lesson:** a render check is only as good as the root it runs from. Fixture honesty (G8) now
extends to *delivery* honesty: a mock must render from the root the operator actually opens.
This is the §24.8 G8 working default made concrete, not a new product decision.

### 26.2 Fix — verified inline snapshot, canonical sources unchanged

New generator `design/shared/inline_assets.py` writes a **verified inline snapshot** of the
canonical shared assets into each of the six `index.html` files:

- Sources of truth remain `design/tokens/tokens.css`, `design/shared/console.css`,
  `design/shared/sma.css`, `design/shared/athena.js`, `design/shared/sma.js` and
  `design/logo/03-strangle.svg`. **None is edited by this batch.**
- `tokens.css` is inlined first, then `console.css` with its `@import` stripped, then `sma.css`.
- The logo URL becomes a `data:image/svg+xml;base64,…` URI, so no external file is needed.
- `athena.js` + `sma.js` are inlined as two `<script>` blocks. The generator refuses to inline
  any blob containing `</style` or `</script` (fail-closed, not silent corruption).
- Each region is bracketed by `SMA-INLINE-CSS:BEGIN/END` and `SMA-INLINE-JS:BEGIN/END`
  markers carrying a 16-char SHA-256 digest over all six canonical assets —
  `81cd7d94f1e6c195` at delivery. Changing any canonical asset changes the digest and
  `--check` rejects the stale snapshot.

```
python3 design/shared/inline_assets.py            # regenerate snapshots
python3 design/shared/inline_assets.py --check   # verify, no writes
```

Viewing needs **no build step and no dependency**: each canvas is now self-contained and renders
from an isolated card root, `file://`, or a static server. Canvases 01–14 and the hub keep their
existing relative-asset pattern and are untouched.

### 26.3 Guards and mutation traps

`apps/orchestrator/tests/test_sma_standalone.py` (+13 tests) pins the invariant, following the
standing 2026-09-29 rule that **every new check gets a mutation test**:

- all six canvases exist; **zero** `href="../shared/`, `src="../shared/`, `@import`, or
  `url("../logo/` remain;
- both inline marker pairs appear **exactly once** per canvas;
- tokens (`--ath-price-up`), console (`--site-canvas:`), SMA CSS (`.sma-ghost`), both globals
  (`window.Athena` / `window.AthenaSMA`) and the base64 logo are present;
- `python3 design/shared/inline_assets.py --check` returns 0 and `VERIFIED: 6 canvases`.

Mutation traps prove each guard **fails when broken**: reintroducing a CSS link, reintroducing a
`<script src>`, deleting either inline region, duplicating a marker, or staling the digest all
make `verify()` return false. One end-to-end trap mutates a real canvas on disk, asserts
`--check` exits non-zero with `DRIFT`, then restores the file **byte-identically**.

### 26.4 Verification (the root that actually failed)

Six temporary isolated roots were built, **each containing exactly one `index.html`** and no
`shared/`, `tokens/` or `logo/` directory. Headless Chrome rendered each from `file://`.

```
generator --check                                  6/6 OK · VERIFIED: 6 canvases · digest 81cd7d94f1e6c195
isolated single-file root, file:// (6 canvases)    6/6 PNG produced (130,840 … 273,617 bytes)
visual review of the isolated renders              6/6 fully styled: sidebar, cards, SVG charts,
                                                   dashed ghost futures, legible HTML axis labels
                                                   A cockpit / B current week / C ghost-car /
                                                   D library / E universe / F trade request
right-edge glyph on B                             intentional hollow + dashed WTD PREVIEW bar (I3),
                                                   confirmed by 4x zoom — not clipped text
unittest discover -p "test_*.py"                  1055/1055 OK (skipped=1)  [1042 + 13]
node scripts/check-changelog.mjs                  151/151
git diff --check                                  clean
production code / routes / Iris / SSE / migrations/tables / IBKR calls   0 / 0 / 0 / 0 / 0 / 0
```

The pre-existing §25 visual fixes hold under the new root: `frame()` still emits **no SVG
`<text>`** (HTML `.sma-axislabels`), the weekly `PREVIEW` label is complete, and screen E has no
duplicate `WATCH_ONLY` badge.

### 26.5 What this batch does NOT do

- No change to §24 status, U1–U8 rulings, I1–I14 invariants, or §12 S1–S6 gates. **No
  implementation is authorised by this repair.**
- No production code, routes, Iris nodes/edges, SSE channels, migrations, tables, IBKR calls,
  settings fields, token edits, or engine restart.
- Canvases 01–14, `design/index.html`, `console.css`, `athena.js`, `sma.css`, `sma.js`,
  `tokens.css` and the logo are **not modified** — only the six canvas `index.html` files gain
  inline regions. `.cursor/` and `docs/partnerships/` stay excluded from the commit.
- No new framework, build step, dependency, or runtime fetch. Nothing auto-starts.

### 26.6 Rollback

`git revert <sha>` removes `design/shared/inline_assets.py`,
`apps/orchestrator/tests/test_sma_standalone.py`, the six inline regions and the ledger/pointer
rows; the canvases fall back to the §25 relative-asset form (correct in the full `design/` tree,
broken in isolated artifact-card roots). **No migration, no code, no data, no runtime state.**
S1+ rollback baseline remains the annotated tag `s0/zero-strategy-baseline` (`5b1546a`).

---

## 27. Per-week frame ruler (2026-11-30, `C-20261130-4`)

> **Status: DESIGN DECISION RECORDED — implementation follows this section.**
> Design-fixture refinement only. §24 remains `CONSOLIDATED, NOT APPROVED`, §12 S1–S6
> gates unchanged, **zero production code / routes / Iris / SSE / migrations / tables /
> IBKR calls / settings fields / engine restart**. §23 stays reserved for S1.

### 27.1 Operator request

> "On the grid frames, I want to see vertical faint lines for each week frame so its a
> bit more intuitive to compare how many frames (weeks) have progressed."

"Grid frames" = the frame cards in the screen-C comparison grid (and every other
`AthenaSMA.frame()` consumer: B path reading, C live / Top-10 ghosts / full-path overlay,
D case cards / overlay, A cockpit sparklines). A frame slot is one week of the case path.

### 27.2 Ruling R1 — one hairline per week slot, on every frame

- `frame()` emits **one vertical line at each of the 24 fixed frame slots** (`TOTAL = 24`,
  `x(i)`), spanning the plot area `y = padT … h − padB`, drawn **behind** all shapes
  (before horizontal grid, SMA20 guide, SMA50 band, sub-phase bands, observed, ghost,
  T0, zipper).
- **Faint**: dark slate `#1b2430`, `stroke-width: 1`, `vector-effect="non-scaling-stroke"`
  so it stays a 1px hairline even when the 300-unit viewBox is stretched to a wide card.
  It never competes with the solid observed path or the dashed ghost (P0 shape-first).
- **Counting aid (R1a)**: every 4th slot (`i % 4 === 0`) is a marginally stronger
  `#2b3746` line — a 4-week "major" so week progress can be counted in groups of four
  without adding any numbers. Still faint; this is a ruler, not a data series.
- **Identical on every frame**: no per-card opt-out. Live and all ten ghost cards must
  share the *same* ruler, otherwise the §6.4 / §25.3 identical-axes comparison breaks —
  the exact invariant this feature exists to serve. `spark()` inherits it via `frame()`.

### 27.3 Explicitly NOT done

- **No SVG `<text>` / no numeric week labels.** §24.7 / §25.3 forbid SVG text (it scales
  with the viewBox); the HTML `.sma-axislabels` legend carries one new neutral entry
  (`│ 1 line = 1 week · brighter = 4 weeks`) instead. No numbers are added to the chart.
- No change to `TOTAL`, `GEO`, `DOMAIN`, `viewBox`, the ATR-relative domain, the ATR
  normalisation, the zipper, T0, ghost constants, or any colour semantics.
- No new framework, build step, dependency, animation, or realtime behaviour. The ruler
  is static geometry — **no look-ahead**, no state change, no data encoded.
- `weekly()` (2y bar chart, 64 bars) and `fan()` are untouched: their bars / labels
  already mark weeks; a 64-line ruler would be noise.
- Canvases 01–14, hub, `console.css`, `athena.js`, `tokens.css` unchanged. `.cursor/` and
  `docs/partnerships/` excluded. §24 status and S1–S6 gates untouched.

### 27.4 Delivery mechanics

Canonical sources of truth stay `design/shared/sma.js` + `design/shared/sma.css`.
After editing them, `python3 design/shared/inline_assets.py` regenerates the six inline
snapshots (new digest); `--check` and `test_sma_standalone.py` guard against drift.
A new `test_sma_week_ruler.py` counts the emitted lines through a Node/`vm` harness and
carries mutation traps (break the loop, break the 4-week cadence, drop non-scaling-stroke
→ the guard must fail, with byte-identical restore of any on-disk mutation).

### 27.5 Rollback

`git revert <sha>` removes §27, the ruler CSS/JS, the six regenerated snapshots, the
legend entries, spec/README notes, the test and the ledger rows. **No migration, no code,
no data, no runtime state.** S1+ baseline remains `s0/zero-strategy-baseline` (`5b1546a`).

### 27.6 Verification

```
generator --check (before regeneration)              6/6 DRIFT · exit 1   [drift guard fired]
generator regenerate                                 6/6 inlined · new digest 5023f22db8284952
generator --check (after)                            6/6 OK · VERIFIED: 6 canvases
Node/vm harness: frame()                             24 week lines, majors at 0/4/8/12/16/20,
                                                    non-scaling-stroke, x 26.0→292.0 uniform pitch
Node/vm harness: spark()                             24 lines, byte-identical to frame() [no opt-out]
week-ruler guard (test_sma_week_ruler.py)            19/19 OK (7 geometry, 2 CSS, 3 snapshot,
                                                    6 mutation traps incl. on-disk byte-identical restore)
isolated single-file root, file:// headless Chrome   6/6 PNG produced
visual review                                       C live frame + Top-10 ghost cards: faint, countable,
                                                    shape dominant; D case cards, B path reading,
                                                    A cockpit sparklines all clean; E / F byte-identical
                                                    to pre-change renders (no regression)
unittest discover -p "test_*.py"                  1074/1074 OK (skipped=1)  [1055 + 19]
node scripts/check-changelog.mjs                  152/152
git diff --check                                  clean
production code / routes / Iris / SSE / migrations/tables / IBKR calls   0 / 0 / 0 / 0 / 0 / 0
```

**Ruling R1 delivered.** §24 status remains `CONSOLIDATED, NOT APPROVED`; S1–S6 gates
unchanged; no implementation authorised by this batch.

---

## 28. Case-frame layers: week bars + SMA20 + SMA50 with toggles (2026-11-30, `C-20261130-5`)

> **Status: DESIGN DECISION RECORDED — implementation follows this section.**
> Design-fixture refinement only. §24 remains `CONSOLIDATED, NOT APPROVED`, §12 S1–S6
> gates unchanged, **zero production code / routes / Iris / SSE / migrations / tables /
> IBKR calls / settings fields / engine restart**. §23 stays reserved for S1.

### 28.1 Operator request

> "On each of these case frames, i need to see the week trade bars. I need to see the
> SMA20 line and the SMA50 line all 3 things with a little helper to toggle on off ui
> elements. Just a line doesn't mean anything as I can't see if `week price` is touching
> sma 20 line."

### 28.2 The problem this fixes

§25/§27 frames draw **one normalised line** — `(close − SMA20) / ATR`. The SMA20 sits at
`y = 0`, but a weekly **low** touching SMA20 is invisible: only the close is drawn. Yet
"the weekly low retests SMA20, the close holds above" **is the entry signal** the whole
strategy is built on (§2, `RE_TEST` / `GRIND`). A single line therefore cannot express the
one thing the operator most needs to see. Weekly OHLC bars carry the low, so the touch
becomes literal.

### 28.3 Ruling R2 — three toggleable layers, in the same canonical ATR space

Every `AthenaSMA.frame()` gains three layers, all mapped into the **existing** canonical
`viewBox="0 0 300 110"` and ATR-relative domain (so §6.4 identical axes and I5 "no dollar
amounts" both survive):

1. **WEEK BARS** — per-week OHLC mapped to `(value − SMA20) / ATR`: a wick from the week's
   high to low, a body from open to close. **A wick reaching `y = 0` means the week's low
   touched SMA20; a body straddling `0` means the close crossed it.** That is the whole
   point of the layer. Colours follow CN 涨红 / 跌绿 (U6) via `--ath-price-up` /
   `--ath-price-down`.
2. **SMA20 line** — the `y = 0` reference promoted from a faint guide to a first-class
   cyan line (`--ath-sma20`), so it reads as a moving average rather than a gridline.
3. **SMA50 line** — a real curve at `(SMA50 − SMA20) / ATR` (violet, `--ath-sma50`),
   derived deterministically from the case path; the existing SMA50 zone band joins the
   same toggle group.

All three are **ON by default**. The toggle helper is **one control per screen, global
across every frame on that screen** — partial toggling (live card off, ghosts on) would
break the §6.4 comparison the canvas exists for.

> **Amended by §29 (`C-20261201-1`, 2026-12-01).** The geometry above is superseded: the
> normaliser becomes **percentage** `(value − SMA20) / SMA20 × 100` on a much wider fixed
> domain `−25% … +40%` and a taller `viewBox="0 0 300 150"`; SMA20 is **white** and SMA50 is
> **orange** (Finviz). The *toggle mechanism, the three class groups and observed-only bars
> are unchanged* — only the units, the domain, the fixture geometry and two colours move.
> R2's ruling text above is kept verbatim as the record of that batch.

### 28.4 Honesty and anti-look-ahead

- Bars are drawn **only for observed weeks**. The future stays a dashed ghost **line** —
  no fabricated future bars (I2). Nothing about the match changes.
- Bars are **fixture-derived** from the same deterministic case path, not live data; the
  `IDEATION FIXTURE` bar stays on every canvas (G8). The derivation is stated in the spec.
- No SVG `<text>`, no numbers, no dollar values, no new axis. The HTML axis-label legend
  and the toggle chips carry the meaning (G5).

### 28.5 Explicitly NOT done

- **No switch to price-space candles.** Case frames stay normalised so the live case and
  all ten ghost cards remain directly comparable across symbols (§6.4 / I5). A price-space
  chart already exists where it belongs — screen B's 2y weekly hero (`weekly()`).
- No change to `TOTAL`, `GEO`, `DOMAIN`, `viewBox`, ATR normalisation, the week ruler
  (§27), zipper, T0, ghost constants, or the sub-phase bands' meaning.
- No new framework, build step, dependency, animation, or realtime behaviour; no
  production code; §24 status and S1–S6 gates untouched; canvases 01–14 and
  `console.css` / `athena.js` / `tokens.css` unchanged; `.cursor/` and
  `docs/partnerships/` excluded.

### 28.6 Delivery mechanics

`frame()` always emits all three layers with distinct classes (`sma-bars`, `sma-sma20`,
`sma-sma50`); visibility is CSS-driven (`body.hide-bars|hide-sma20|hide-sma50`), so a
toggle affects every frame on the screen — including dynamically re-rendered ghost cards
and `Athena.panel` bodies — with no re-render and no per-frame state. `AthenaSMA.initLayers()`
wires the chips and is guarded by `typeof document !== "undefined"` so the Node/vm guard
harness still runs `sma.js` headlessly. Canonical sources stay `design/shared/sma.js` +
`design/shared/sma.css`; `python3 design/shared/inline_assets.py` regenerates the six
inline snapshots. New `test_sma_frame_layers.py` measures emitted SVG through the Node/vm
harness and carries mutation traps (drop bars, drop SMA20/SMA50, break the
observed-only rule, break the toggle wiring → the guard must fail, with byte-identical
restore of any on-disk mutation).

### 28.7 Rollback

`git revert <sha>` removes §28, the three layers' CSS/JS, the layer helper markup, the six
regenerated snapshots, the spec/README notes, the test and the ledger rows. **No migration,
no code, no data, no runtime state.** S1+ baseline remains `s0/zero-strategy-baseline`
(`5b1546a`).

### 28.8 Verification

Measured at the end of `C-20261130-5` (full detail in `logs/2026-11-30.md`):

| Check | Result |
| --- | --- |
| `inline_assets.py --check` before regeneration | `6/6 DRIFT · exit 1` — drift guard fires as designed, not a defect |
| `inline_assets.py` regeneration | `6/6 inlined · digest 5023f22db8284952 → 75cc95a23a1ab225` |
| `inline_assets.py --check` after regeneration | `6/6 OK · VERIFIED: 6 canvases` |
| `node --check design/shared/sma.js` | OK — including the DOM-guarded `initLayers()` |
| Node/vm harness `frame()` | 7 observed weeks → 7 wicks + 7 bodies, 0 future bars; SMA20 at `y1=y2=56.3`, `x 26.0→292.0`, `non-scaling-stroke`; SMA50 path 7 points / 6 `L` segments, `y 83.1–87.5`, entirely below the zero line and inside the domain; bars drawn before `sma-area` / `sma-observed` / `sma-ghost`; zero SVG `<text>`, zero `$` |
| Node/vm harness `spark()` | 6 wicks + 6 bodies + SMA20 + SMA50 — no per-card opt-out, identical axes hold |
| `test_sma_frame_layers.py` | 33/33 OK (7 bars + 6 line/domain + 5 toggle + 1 spark + 7 helper + 7 mutation traps) |
| Full suite (`.venv/bin/python -m unittest discover -s apps/orchestrator/tests -p "test_*.py"`) | **1107/1107 OK (skipped=1)** — 1074 + 33; no regression in `test_sma_standalone` (13) or `test_sma_week_ruler` (19) |
| Isolated single-file roots over `file://`, headless Chrome | 6/6 PNG; A/B/C/D show all three layers plus a legible helper; E/F fully styled with no dead control |
| Interactive check (screen D overlay, injected click) | All ON: both panel frames show red/green bars + cyan SMA20 + violet SMA50. After clicking WEEK BARS: bars disappear on **both** frames and the background cards, SMA20/SMA50 remain, chip becomes un-pressed (dim empty box) — one class on `<body>` governs everything |
| `node scripts/check-changelog.mjs` | 153/153 (index ↔ log closed both ways) |
| `git diff --check` | clean |
| Production code / routes / Iris nodes / SSE / migrations / tables / IBKR / token edits / engine restart | 0 / 0 / 0 / 0 / 0 / 0 / 0 / 0 |

`.cursor/` and `docs/partnerships/` remain excluded. §24 stays `CONSOLIDATED, NOT APPROVED`;
this batch is a design-fixture refinement and does **not** authorise S1 implementation.

---

## 29. Percentage normalisation, wider domain, Finviz MA colours (2026-12-01, `C-20261201-1`)

### 29.1 Operator request

> "In your examples, you don't have to make the bars completely touching the sma 20. When
> sma 20 is a hurdle, it means the week bars are a even bigger hurdle above the sma 20 line
> not touching the line only near the 2-3 weeks of the drop of the price bar usually then
> cut through on the top bit of the sma20 hurdle. The sma50, is a longer more ranged wave,
> less wavy than sma 20 and only gets crossed by price 10-20 weeks later after crossing
> sma 20. For sma 20 line, please use white. For sma50, please use orange we want to follow
> finviz coloring. And hence the max and min zone of the graph should be much wider to be
> reflected in the diagram. This is important because we should use a percentage so that
> when we compare different stocks the diagram are more normalized? If you get what I mean."

### 29.2 What was wrong with `C-20261130-5`

Three separate errors, one of them conceptual:

1. **Bars were drawn straddling SMA20 as the normal case.** With the old ATR domain
   (`−2.6 … +3.2`) the fixture hill topped out at ~+2.7 ATR and the retest dipped to
   −0.7 ATR, so every frame looked like price hovering *on* the line. That is the opposite
   of the strategy: SMA20 is a **hurdle underneath**, the bar stack is a **bigger hurdle
   above it**, and only the 2–3 week retest drops far enough to cut through the *top* of
   the line.
2. **The vertical domain was too tight to express the geometry.** A 5.8-ATR span could not
   separate "bars 30% above the line" from "SMA50 ~17% below it", so the two hurdles
   collapsed into one band and SMA50 read as decoration rather than a distant, later event.
3. **The normaliser made cross-symbol reading hard.** ATR units are volatility-honest but
   not legible: nobody reads "＋2.4 ×ATR" as "the price is about 28% above its 20-week
   average". §24 already permits "ATR / percentage-relative vectors", so percentage is
   inside the existing contract — it just needed pinning.

### 29.3 Ruling R3

1. **Percentage normaliser.** Every case frame plots `(value − SMA20) / SMA20 × 100`.
   `0` = the SMA20 hurdle. SMA20 becomes a straight white line at `y = 0` **by
   construction**; the shape of price is what varies, not the axis.
2. **Much wider fixed domain: `−25% … +40%`**, identical on every frame (live, all ghost
   cards, panel overlays, cockpit sparks). §6.4 identical axes still holds — it is now a
   wider identical window, not a tighter one. The frame viewBox grows `300 × 110` →
   `300 × 150` so the extra range is actually rendered rather than squeezed.
3. **Hurdle geometry is part of the fixture contract.** The bar stack sits **above** SMA20
   for the bulk of the window (peak ≈ +30%); **only 2–3 weeks** of the retest descend and
   cut through the **top** of the line (body low between `−3%` and `0`); price never
   collapses deep below in-frame.
4. **SMA50 is a long, slow, low-curvature wave**, drifting roughly `−15% → −19%` across the
   24 weeks, amplitude ≤ ~1%. **Price does not approach it inside the window.** The SMA50
   cross is a **10–20 week later** event and is deliberately *outside* the frame — that is
   what makes the two lines mean different things rather than being two similar averages.
5. **Finviz MA colours.** SMA20 = **white** `#ffffff`; SMA50 = **orange** `#ff8f1f`. The T0
   trigger anchor moves to **yellow** `#eab308` so a thin orange MA and an orange trigger
   line are never confused. Price bars keep the CN convention 涨红 / 跌绿 (U6) — unchanged.

### 29.4 Honesty

- **Percentage normalises by price level, not volatility.** A +30% band is a different
  volatility regime for a utility than for a small cap. The price-space 2y weekly chart on
  screen 16 stays the **volatility-honest** view (real dollars, real bars, ADJ basis); the
  case frame is a *shape* comparator, and the legend must not imply calibrated probability.
- **"Less wavy than SMA20" is expressed as wavelength, not as a second wiggly line.** SMA20
  is the zero reference, so its own wiggle is removed by construction. SMA50 therefore
  carries the "long and smooth" property: one slow drift across 24 weeks, low curvature, no
  short-period oscillation.
- Still **zero SVG `<text>`**, still **no dollar amounts** on the comparison axes (§6.2 /
  I5 — a percentage is not a currency amount), still **observed-only bars** with the future
  as a dashed ghost (I2).
- **Open consistency item, explicitly not silently "fixed".** The round-1 fixture mock for
  time-to-SMA50 still reads `6w / 4–9w` on screen C and `6w (4–9w)`-style values on the
  cockpit card rails, while R3 now describes the SMA50 cross as a **10–20 week later**
  event. Those duration mocks came from §24 and are trade-economics fixtures, not diagram
  geometry; changing them is a separate ruling and is **not done in this batch**. They are
  flagged here so a reviewer does not mistake them for a calibrated forecast.

### 29.5 Explicitly NOT done

- No change to `weekly()` (screen 16's price-space hero) beyond inheriting the new MA
  colours. It keeps real price, real weekly bars and the WTD preview bar.
- No change to the engine's ATR-based risk maths (§7.1). ATR stays the sizing/stop unit;
  percentage is a **display** normaliser only, and that separation is intentional.
- No new data, no new table, no production code, no routes, no Iris/SSE change, no engine
  restart, no token removal (only the two SMA MA colours and the trigger colour are edited).
- No per-card domain override: a tighter window on one card would break §6.4 and is
  explicitly forbidden.

### 29.6 Delivery mechanics

`DOMAIN = { min: -25, max: 40 }`, `GEO = { w: 300, h: 150, padL: 30, padR: 10, padT: 14,
padB: 22 }`. Fixtures are re-expressed in percent (`PATH` = one canonical 24-week shape with
hill → 2-week pierce → second rally → roll-over), and `LIB` futures decay toward the SMA20
hurdle without reaching SMA50. `frame()` keeps emitting the same three class groups
(`sma-bars`, `sma-sma20`, `sma-sma50`), so the §28 toggle mechanism and `initLayers()` are
untouched. `test_sma_frame_layers.py` is rewritten around percent assertions plus new
geometry guards (bar stack above the line, exactly 2–3 piercing weeks, SMA50 never reached)
and carries mutation traps for each.

### 29.7 Rollback

`git revert <sha>` restores the ATR domain, the 110-unit viewBox, the cyan/violet MA colours
and the old fixtures. **No migration, no code, no data, no runtime state.** S1+ baseline
remains `s0/zero-strategy-baseline` (`5b1546a`).

### 29.8 Verification

Measured at the end of `C-20261201-1` (full detail in `logs/2026-12-01.md`):

| Check | Result |
| --- | --- |
| `inline_assets.py` regeneration | `6/6 inlined · digest 75cc95a23a1ab225 → 90a7202c0505862d` |
| `inline_assets.py --check` | `6/6 OK · VERIFIED: 6 canvases` |
| `node --check design/shared/sma.js` + all 18 inline `<script>` blocks | OK / `INLINE_JS_OK` |
| Node/vm harness, canonical live case | `viewBox 0 0 300 150`, `DOMAIN −25 … +40`; SMA20 `y1=y2=84.2` = **0%**, `x 30→290`; 17 observed weeks → 17 wicks + 17 bodies; **15 bodies above the line / exactly 2 pierce (lows −1.2, −2.4) / 0 deep**; peak `+30.0%` |
| Node/vm harness, SMA50 | 17-point curve `−14.9 … −17.0%`, total range **2.11 points**, **1 direction change**, min price-to-SMA50 gap **14.28 points** — a long slow wave, never reached in-window |
| `test_sma_frame_layers.py` (rewritten) | **52/52 OK** — 6 percent contract + 7 bars + 7 hurdle geometry + 8 SMA20/SMA50 + 5 toggle + 1 spark + 8 helper/legend + 10 mutation traps |
| `test_sma_week_ruler.py` (updated for the taller viewBox) | 19/19 OK — `y1=14 / y2=128`, `x 30.0→290.0` |
| `test_sma_standalone.py` | 13/13 OK |
| Full suite (`.venv/bin/python -m unittest discover -s apps/orchestrator/tests -p "test_*.py"`) | **1126/1126 OK (skipped=1)** — 1107 + 19 new guards |
| Isolated single-file roots over `file://`, headless Chrome | 6/6 PNG; A/B/C/D show the hurdle geometry, white SMA20, orange SMA50 and the percent legend; E/F fully styled with zero regression |
| Interactive check (screen D overlay, injected click) | Both frames show bars above the white line, orange SMA50 low, `+40% / SMA20 = 0% / −25%`, and three toggle chips with white/orange swatches |
| Stale-copy sweep | `×ATR` / `ATR-relative` = 0 in all four frame screens; ATR retained **only** in risk maths (`−2.1 × ATR`, ATR-based stop) as intended |
| `node scripts/check-changelog.mjs` | 154/154 |
| `git diff --check` | clean |
| Production code / routes / Iris nodes / SSE / migrations / tables / IBKR / engine restart | 0 / 0 / 0 / 0 / 0 / 0 / 0 |

`.cursor/` and `docs/partnerships/` remain excluded. §24 stays `CONSOLIDATED, NOT APPROVED`;
this batch is a design-fixture refinement and does **not** authorise S1 implementation.

> **Amended by §30 (`C-20261201-2`, 2026-12-01).** The percentage normaliser, wide
> domain, Finviz colours and the bar-stack-as-hurdle *fixture data* above are all kept.
> What §29 did **not** do — and what §30 / R3a corrects — is the *paint order* (SMA20
> must be emitted after the bars so it is never occluded), a visible wick gap for
> non-retest bars, and the screen-B price-space 2y weekly chart, whose MA lines still
> wove through the candles. §29's verification block remains a truthful record of what
> was measured at the time; §30.7 holds the corrected measurements.

---

## 30. Bars must not cover the SMA20 hurdle (2026-12-01, `C-20261201-2`)

### 30.1 Operator challenge

> "Where did you do `Hurdle geometry rewritten:`? In a lot of the diagrams like NVDA i am
> still seeing the bar overlapped or covering the sma20 line."

### 30.2 Honest answer — what `C-20261201-1` actually changed, and what it did not

"Hurdle geometry rewritten" was a line in the **chat summary**, not a file or a section
heading. The change itself lived in `design/shared/sma.js`:

| Where | What changed in §29 |
| --- | --- |
| `GEO` / `DOMAIN` (top of file) | `300×110 → 300×150`, `−2.6…+3.2 ATR → −25%…+40% percent` |
| `PATH` (fixture, ~line 283) | one canonical 24-week percent shape: hill → 2-week pierce → second rally |
| `frame()` OHLC loop (~lines 124–146) | wick / body lengths rescaled from ATR fractions to percent points |

That is a **fixture data change only**. It moved the *numbers* so the bar stack peaks at
+30% and two weeks dip to −1.2% / −2.4%. It did **not** change three things that make bars
look like they sit on the line, and the operator is right:

1. **Paint order in `frame()`.** The white SMA20 `<line>` was emitted **before**
   `<g class="sma-bars">`. SVG paints in document order, so every bar or wick that reaches
   the line is drawn **on top of it** and literally covers it. On the small cockpit sparkline
   and the "Path reading" card, the white line reads as broken / buried where the descent
   bars land.
2. **Wick lows were unbounded.** Each bar's wick extends `1.6–3.6` percentage points below
   its body. With `−25…+40` squeezed into a short card, a bar closing at `+3%` has a wick
   reaching `−0.6%`, so several *non-retest* bars still graze/cross the line. The §29 guard
   only bounded the count of such touches (≤4) — it never required a visible gap.
3. **Screen B's 2y price-space weekly chart (defaults to NVDA).** `weeklyFixture()` sets
   `sma20 = close − 4 ± 1.2` while a weekly bar body spans up to ~3.4 price units, and
   `weekly()` paints the white SMA20 path **over** the candles. The white line therefore
   weaves straight through the red/green bars for the whole 2 years — the single most
   visible instance of the complaint, and it was never in scope of §29's case-frame work.

### 30.3 Ruling R3a

1. **The hurdle is never occluded.** In `frame()`, SMA20 is emitted **after** the bars group
   (before the observed path). A piercing bar is then visibly *bisected* by a continuous
   white line — the "cut through the top of the hurdle" — instead of hiding it. Stroke
   `1.6 → 2.0px` so it survives at sparkline size.
2. **A visible gap for non-retest bars.** A bar whose close is above the hurdle keeps its
   wick low at **≥ +1.5%** (a deliberate floor, ~2.6px at full frame height). Only bars
   whose close is `≤ 0` — the 2 designated retest weeks — may extend below the line.
   These are ideation fixtures, so shaping the OHLC to express the strategy's hurdle is
   legitimate; it is not real market data being altered.
3. **The cut is shallow and the descent steeper.** `PATH` retest goes
   `22 → 14 → 5 → −0.8 → −1.6 → 1 …` instead of lingering at `17 → 10 → 3 → −1.2 → −2.4`.
   Fewer bars hover near zero, and both piercing bars are shallow (no deep break).
4. **Screen B's price-space hero becomes a real hurdle too.** `weeklyFixture()` moves
   SMA20 to `close − 11 ± 0.6` and SMA50 to `close − 20 ± 0.8`. SMA20 sits clearly below
   the weekly candle bodies (a support/hurdle) and SMA50 sits clearly below SMA20 (the
   longer, later wave) — neither line weaves through the price bars. `weekly()` keeps
   drawing the MAs over the candles so they stay visible.
   The gap is **measured on the emitted SVG in pixels**, not in price units, because
   price units are meaningless against an auto-scaled domain. Two widths were tried
   before this one landed: §29's original `close − 4` put the white line *through* the
   candles (measurable min gap 0.24 units ≈ 0.5px), and the first R3a pass
   `close − 6.5` still grazed them (min 1.09 units). Only `close − 11` clears every
   body, giving **≥10.3px** at the tightest candle and ≈21.8px at the median.
5. **Unchanged:** percentage normaliser, `−25…+40` domain, `300×150` viewBox, white/orange
   MA colours, CN 涨红/跌绿 bars, observed-only bars, dashed ghost futures, the §28
   toggle mechanism, `initLayers()`, and all six standalone snapshots.

### 30.4 Explicitly NOT done

No production code, no engine/risk-maths change (ATR stays the stop unit), no new data or
fixture for the trade-duration mocks (§29.4 open item still open), no change to §24's
approval state, no per-frame domain override, no new framework or dependency.

### 30.5 Delivery mechanics

`frame()`: move the `sma-sma20` line emission below the `sma-bars` group; floor `bl` at
`1.5` when `bc > 0`. `PATH`: steepen the descent and shallow the two pierce weeks.
`weeklyFixture()`: widen the two MA gaps to `close − 11 ± 0.6` / `close − 20 ± 0.8`.
`sma.css`: `.sma-sma20` stroke `2.0`.
`test_sma_frame_layers.py` gains a paint-order guard, a wick-gap guard and a
price-space-gap guard, each with a mutation trap. The price-space guard measures the
**emitted `weekly()` SVG in pixels** (not fixture price units), so it fails on what the
operator can actually see. All six inline snapshots regenerated.

### 30.6 Rollback

`git revert <sha>` restores the §29 paint order, unbounded wicks, the old `PATH` descent
and the old `weeklyFixture()` gaps. **No migration, no code, no data, no runtime state.**
S1+ baseline remains `s0/zero-strategy-baseline` (`5b1546a`).

### 30.7 Verification

Measured at the end of `C-20261201-2`; full detail in `logs/2026-12-01.md`.

**Case frame, canonical NVDA path (17 observed weeks) — emitted SVG parsed back to %:**

| Measure | Value | Ruling |
| --- | --- | --- |
| bars with body low above SMA20 | 14 / 17 (82%) | ✓ ≥ 80%, "stack is the bigger hurdle" |
| bars piercing the line | 3 (weeks 14–16: −0.82 / −1.85 / −1.62) | ✓ 2–3, contiguous, late |
| deepest body penetration | −1.85% | ✓ no deep break (limit −5%) |
| peak of the hill | +30.0% | ✓ reads as a hurdle, not a wiggle |
| lowest non-retest wick | +1.51% | ✓ ≥ +1.5% floor holds |
| SMA50 range over 24 weeks | 2.74 pts | ✓ long/slow, ≤ 6 |
| price − SMA50 minimum gap | > 8 pts | ✓ SMA50 never reached in-window |
| SMA20 painted after bars, once, solid | yes | ✓ never occluded, one continuous line |

**Screen B price-space weekly chart (64 weeks) — emitted SVG in pixels:**

| Measure | Before §29 | First R3a (`−6.5`) | Delivered (`−11`) |
| --- | --- | --- | --- |
| min candle-bottom → SMA20 | ≈0.5px | ≈2.3px (grazed) | **10.29px** |
| p05 | — | — | 12.16px |
| median | — | — | 21.82px |
| min SMA20 → SMA50 | — | — | **16.54px** |
| MAs painted after the 64 candles | yes | yes | yes |

**Suites:** `test_sma_frame_layers` 65 · `test_sma_week_ruler` 19 ·
`test_sma_standalone` 13 — **97/97 OK**; full orchestrator suite **1139/1139 OK
(skipped=1)**; `node scripts/check-changelog.mjs` **155/155**; inline digest
`6d7b97935b05a11c`, `--check` 6/6 OK; `node --check` on both shared JS files,
`py_compile`, `git diff --check` all clean. All six screens re-rendered from isolated
single-file roots over `file://` and inspected (NVDA cockpit, Screen B 2y weekly at 2×
isolation, Screen B path reading, Screen C live frame + 10 ghosts, Screen D thumbnails +
overlay, E/F zero regression). `.cursor/` and `docs/partnerships/` remain excluded; §24
stays `CONSOLIDATED, NOT APPROVED`; this batch does **not** authorise S1 implementation.

> **Amended by §31 (`C-20261201-3`, 2026-12-01).** The paint-order and never-occluded
> mechanics of §30 survive, but its geometry is superseded: SMA20 is no longer a flat
> zero-line and SMA50 is no longer a wave the price never reaches. On the §31 "% change
> from week 0" axis over 52 weeks, both are **real moving-average curves the price cuts
> through**. §30's price-space `close − 11 / − 20` widening is also superseded by real
> trailing means. §30.7 remains a truthful record of what was measured at the time.

---

## 31. Real SMA20 and SMA50 lines that price cuts through (2026-12-01, `C-20261201-3`)

### 31.1 Operator request

> "The diagrams are still not updating correctly in the mock. I want to see a line that
> is SMA 20, and a line that is SMA 50, and weekly bars that are hurdling on top of the
> SMA 20 hurdle. I think you need to start create synthetic bars for 52 weeks, where the
> bars goes up and down in hurdles. The sma20 should be cut through by the actual week
> prices. Finally sma50 should be cut through by the week prices too. … See the screenshot
> example. The purple line is SMA20. Orange is SMA50. The faint yellow line is SMA200
> which we disregard atm."

### 31.2 What was wrong

§29 made the vertical axis **percent distance from SMA20** (`(value − SMA20)/SMA20 × 100`),
which forces SMA20 to be the **flat zero line** and turns SMA50 into a wave ~15% below that
price **never reaches in-window** (the "10–20 weeks later" fiction). That is exactly the
opposite of a real moving-average chart: on the operator's screenshot, SMA20 is a **wavy
line** and both SMA20 and SMA50 are **cut through** by price at different points. The
normaliser choice itself caused the defect, so R3's display unit must be superseded, not
patched.

### 31.3 Ruling R4

1. **Normalise by week-0 close, not by SMA20.** The vertical axis becomes **percent change
   from the first displayed week** (`(close / close[0] − 1) × 100`), so week 0 reads `0%`
   and every frame for every symbol starts at the same origin — still a percentage, still
   cross-symbol comparable, but SMA20 is no longer pinned flat.
2. **SMA20 and SMA50 are real moving averages of the close series**, drawn as curves: SMA20 =
   20-week trailing mean, SMA50 = 50-week trailing mean, both computed with a 60-week warm-up
   so they are honest from week 0 (a 50-week MA cannot exist before 50 weeks otherwise).
3. **52 weeks.** The frame window and the canonical fixture move from 24 to 52 weeks, one bar
   per week, so the hurdle staircase and both MA crossings are visible in one view.
4. **Hurdle geometry.** The synthetic close path climbs in a staircase of higher rallies and
   pullbacks (peaks ≈ `+3 / +9 / +18 / +28 / +34%`), each pullback **cuts through SMA20**
   (≈ 11 crossings), then a deep correction **cuts through SMA50** (weeks ~43–49, trough
   `−11.8%`), and price recovers back **above** SMA50. SMA50 is the slower, longer, lower
   line — `less wavy` — exactly as the operator described earlier.
5. **Colour.** SMA20 **white**, SMA50 **orange** (Finviz, unchanged from §29); the operator's
   screenshot uses purple for SMA20 because that tool's palette differs — Finviz colouring
   stays the source of truth unless changed explicitly.
6. **Paint order.** Both MA lines are emitted **after** the bars group (and the observed path),
   so a price bar that crosses an MA is visibly bisected by a continuous line, never hidden
   behind it (§30's paint-order ruling is preserved).
7. **Remove the SMA50 "zone band".** The §29 rectangle that marked an unreachable "SMA50 zone
   (later event)" no longer exists; SMA50 is now a first-class crossing line. The §28
   toggle stays: bars / SMA20 / SMA50, one helper per frame screen.
8. **Domain.** `−15% … +40%` with grid at `[30, 15, 0, −10]`, `viewBox 300×150` (unchanged).
9. **Unchanged.** Identical axes across live / ghosts / overlay / cockpit (§6.4), no SVG
   `<text>` on comparison frames, no dollar amounts (I5), CN 涨红/跌绿 bars (U6), dashed
   35%-opacity ghost futures (I2), observed-only bars, the §27 per-week ruler (now 52 lines),
   the §28 `initLayers()` mechanism, ATR retained only for risk maths.

### 31.4 Explicitly NOT done

No production code, no engine/risk-maths change, no change to the trade-duration mocks
(§29.4 open item still open), no change to §24's approval state, no per-frame domain override,
no new framework or dependency, no SMA200.

### 31.5 Delivery mechanics

`sma.js`: `TOTAL` 24 → 52; `DOMAIN` → `{min:−15, max:40}`; a deterministic 52-week generator
(warm-up + hurdle legs + wobble) replaces the flat-zero `PATH` fixture; `frame()` emits SMA20
and SMA50 as `path` curves from real trailing means and drops the `sma-sma50-zone` rect;
`spark()` / `fan()` / `weekly()` / fixtures all follow. `sma.css`: SMA20/SMA50 become curve
strokes; remove `.sma-sma50-zone`. Screens 15/16/17/18: axis labels change from
`+40% / SMA20 = 0% / −25%` to percent-change-from-week-0 with a white/orange MA legend, and
the `SMA50 zone (later event)` copy is removed. `test_sma_frame_layers.py` and
`test_sma_week_ruler.py` are rewritten for 52 weeks and crossing behaviour. All six inline
snapshots regenerated.

### 31.6 Rollback

`git revert <sha>` restores §30's percent-vs-SMA20 normaliser, the 24-week window, the flat
zero-line SMA20 and the unreachable SMA50 wave + zone band. **No migration, no code, no data,
no runtime state.** S1+ baseline remains `s0/zero-strategy-baseline` (`5b1546a`).

### 31.7 Verification

Measured at the end of `C-20261201-3`; full detail in `logs/2026-12-01.md`.

**Canonical NVDA case (52 weeks), emitted SVG parsed back to %:**

| Measure | Value | Ruling |
| --- | --- | --- |
| week 0 | 0.00% | ✓ `% change from week 0` |
| close peak / trough | +32.75% / −12.82% | ✓ hurdle peak ≥ +30, deep cut ≤ −10 |
| price crosses SMA20 | 11 | ✓ ≥ 8 (pullbacks cut the 20-week MA) |
| price crosses SMA50 | 2 (down + recovery) | ✓ 1–4 (deep correction only) |
| weeks below SMA50 | 6 | ✓ ≥ 3 |
| SMA50 vs SMA20 max | +9.99 vs +18.28 | ✓ SMA50 lower/slower |
| SMA50 / SMA20 / close range | 13.36 / 20.06 / 45.57 pts | ✓ less wavy in order |
| SMA20/SMA50 are `<path>` curves | yes, 52 pts each | ✓ not flat lines |
| SMA50 zone band / flat SMA20 line | removed / removed | ✓ §29 band gone |
| paint order | bars → SMA50 → SMA20 → observed | ✓ §30 preserved |

**Screen B 2y price-space weekly (DOM):** 122 bars, price crosses SMA20 10× and SMA50 1×,
both MAs curved, `w-band` removed. **Screen C liveFrame (DOM):** 52 bars, both MAs curved
(SMA20 y 59–100.6, SMA50 y 76.2–103.9 below it), rendered bars cross SMA20 4× / SMA50 2×.

**Suites:** `test_sma_frame_layers` 47 · `test_sma_week_ruler` 19 · `test_sma_standalone` 13 —
**79/79 OK**; full orchestrator suite **1117/1117 OK (skipped=1)**; `check-changelog.mjs`
**156/156**; inline digest `1d4a9d8075c32692`, `--check` 6/6 OK; `node --check`, `py_compile`,
`git diff --check` clean. Six screens re-rendered standalone and inspected. `.cursor/` and
`docs/partnerships/` remain excluded; §24 stays `CONSOLIDATED, NOT APPROVED`; this batch does
**not** authorise S1 implementation.

> **Amended by §31 (`C-20261201-3`, 2026-12-01).** §30's "SMA20 painted after the bars" and
> "never occluded" mechanics survive, but the underlying model is superseded: SMA20 is no
> longer a flat zero-line and SMA50 is no longer a line the price never reaches. Both are
> now **real moving-average curves** on a **% change from week 0** axis over **52 weeks**,
> and the price **cuts through both**. §30's price-space `close − 11 / − 20` widening is also
> superseded by real trailing means. §30.7 remains a truthful record of what was measured at
> the time; §31.7 holds the corrected measurements.

---

## 32. SMA Dashboard — the Iris page becomes the monitoring board (2026-12-01, `C-20261201-4`)

### 32.1 Operator request

> "I know the ideation you did is called Cockpit. But i don't want to touch Cockpit today in
> Athena engine — the cockpit in ATHENA is good for its purpose. The page `Iris`, however, i
> want to use as the new `SMA Dashboard` which is what you have ideated for SMA cockpit.
> 1. This page should list all stocks toggled to be included for monitoring for SMA strategy.
> 2. I see how you have separated triggered, setup, and different states in different layers…
> 3. Instead i want one row per stock. In each row, show the last 52 weeks, rolling window in a
>    2/3 column span. The 1/3 column on the right, leave it for the most similar found case from
>    library. 4. Its good to have a legends block at the bottom `COLOR & LINE SEMANTICS`, but
>    please remove [the long paragraph]… And please don't use chinese suddenly in the legends.
>    Lets add more colors in legends blue for SMA 10. Each legend should be clickable, and when
>    clicked it will toggle (show/hide) the corresponding line in all of the rows.
> 5. Additionally, follow finviz colors. Purple is SMA20, Orange is SMA50, Yellow is SMA200."

### 32.2 Intent

The operator wants a **new dashboard screen** (the engine's `Iris` route becomes the SMA
Dashboard) that shows, **one row per monitored stock**, a 52-week rolling window with the
moving-average lines overlaid, plus a **most-similar library case** in the right third. This
is the operational monitoring board — not the cockpit (left untouched), not the comparison
workspace. It is ideation first: a round-1 mock, review-before-implementation, exactly like
§24/§25.

### 32.3 Ruling R5

1. **One row per stock.** Each row = one monitored symbol, in a `2fr / 1fr` grid: the left
   two-thirds is the **52-week rolling window** (weekly bars + MA lines), the right third is
   the **most-similar library case** (case id, symbol, date, similarity score, outcome, path,
   and a mini ghost sparkline).
2. **Four moving averages** on every row's window: **SMA10, SMA20, SMA50, SMA200**, computed
   as real trailing means with a 208-week warm-up so SMA200 is honest over the 52-week window.
   The weekly price **cuts through** them on pullbacks and the deep correction.
3. **Finviz colours** (supersede §29/§31's white-SMA20): **SMA10 blue, SMA20 purple, SMA50
   orange, SMA200 yellow**. Weekly bars stay CN 涨红/跌绿.
4. **Legend block `COLOR & LINE SEMANTICS`** at the bottom, in English only, no explanatory
   paragraph. Every legend chip is a real `<button>` with `aria-pressed`; clicking it toggles
   the corresponding line (bars / SMA10 / SMA20 / SMA50 / SMA200) **in all rows at once** via a
   single class on the board container — same `body.hide-*`-style mechanism as §28, generalised
   to five layers and scoped per-screen.
5. **Unchanged / out of scope:** the engine cockpit, the comparison/library/trade-request
   canvases, §24's approval state, ATR risk maths. No production code, no engine route change.

### 32.4 Explicitly NOT done

No engine route/`Iris` code change (mock only), no change to the cockpit or canvases 15–20,
no SMA10/SMA200 back-port into the existing case-frame mocks, no production data, no
framework or dependency.

### 32.5 Delivery mechanics

New self-contained canvas `design/21-sma-dashboard/index.html` + `spec.md` with its own inline
CSS/JS (it is NOT fed by `inline_assets.py` — it is a fresh, self-contained board and does not
reuse the case-frame `frame()` primitive). A deterministic 260-week synthetic series per symbol
(208-week warm-up + 52-week recent), four trailing means, a `chartSVG()` for the rolling window,
a `miniSVG()` for the library match, and a five-layer toggle wired to the board root.

### 32.6 Rollback

`git revert <sha>` removes the new canvas and doc section. No engine, data, or runtime change.

### 32.7 Verification

Measured at the end of `C-20261201-4`; detail in `logs/2026-12-01.md`.

**Dashboard canvas (headless Chrome, DOM + live click):**

| Measure | Value |
| --- | --- |
| rows injected | 8 (NVDA, CRWD, SMCI, MU, PLTR, APP, MSTR, UNP) |
| weekly bars per row | 52 (8×52 = 416 rects) |
| MA paths per row | SMA10 / SMA20 / SMA50 / SMA200 = 1 each (all 52-pt curves) |
| most-similar card per row | 1 (id, score, outcome, path, mini ghost) |
| legend toggles | bars / SMA10 / SMA20 / SMA50 / SMA200 — click hides that layer in **all 8 rows**, `aria-pressed` flips, restore works |
| colours | SMA10 `#4da3ff` blue · SMA20 `#c084fc` purple · SMA50 `#ff8f1f` orange · SMA200 `#facc15` yellow |
| NaN / undefined in SVG | 0 |
| Chinese in the page | 0 (legend is English-only, long paragraph removed) |
| JS errors | 0 |

`.cursor/` and `docs/partnerships/` remain excluded; §24 stays `CONSOLIDATED, NOT APPROVED`;
this batch is ideation only and does **not** authorise the engine `Iris` change or S1.

### 32.8 Amend — operator feedback rounds (same day, `C-20261201-4`)

The operator reviewed the round-1 board and issued successive refinements. Historical R5 text
above is kept verbatim; this section records the net result of those rounds (latest last):

1. **Right column becomes a 12–20 week case slice** (not the full 52w). `LIB` carries a
   case-relative `triggerIdx` + `weeks`; `miniSVG` slices the tail of the series. Frames
   already "happened" are coloured, later frames are greyed as future.
2. **Left column gains a matched window.** `matchWindow(lib, stock)` is the single source of
   truth for both charts: `cutoff` = last coloured case frame, `startIdx = 51 − cutoff`. The
   left draws a translucent band + solid `start` line from `startIdx` to the dashed `today`
   line, so `[startIdx, today]` holds exactly `cutoff + 1` frames — the **same count** as the
   right's coloured frames. The `trigger` week (pink) remains marked for triggered/in-trade
   rows; `future (not happened)` stays greyed on the right.
3. **Right column renders at the left's per-frame width.** The right case slice is padded
   with greyed future-projection frames to a fixed **26 frames** (half of the left's 52), so
   each frame's rendered width matches the left across the 2fr/1fr split — without showing
   all 52 weeks. A case longer than 52 weeks is invalid and must not be admitted.
4. **Right column shares the left's rendering scale.** The right chart uses the left's
   viewBox height (190) + vertical margins + horizontal grid and a width (`302`) chosen so
   its per-unit scale equals the left's — making chart height, faint frame lines, and the
   four SMA lines pixel-identical across both columns.
5. **Left column adds horizontal price guidance (dashed).** A dashed `current price` line at
   the latest close and a dashed `entry price` line at the short entry level (the SMA20
   hurdle). Before setup the entry line is a *guidance*; for `SETUP` / `IN_TRADE` it is the
   actual entry. Both are dashed to stay legible among the many lines; the `start` marker is
   recoloured slate so the white `current` line stays unambiguous. Each line carries a
   matching price label on the left — the higher line labelled above, the lower below.
6. **Entry realism + entry-day marker.** For `IN_TRADE`, the `entry price` is the
   trigger-week close (a realistic spread from current), not the current SMA20. A
   **down-pointing arrow** at the top of the `trigger` line marks the short entry day
   (triggered/in-trade rows only).

Also superseded earlier in R5's own text: the right third no longer shows "path … and a mini
ghost sparkline" (it is a full OHLC case slice with all four MAs); the case id is the badge and
the symbol is the white title; similarity/outcome are positioned top-right/bottom-right. See
`logs/2026-12-01.md` for per-round verification numbers.

---

## 33. Stock detail — click-into-stock (2026-12-02, `C-20261202-6`)

The operator's next surface after the dashboard: **clicking a stock opens its case detail**.
This is screen C (§24.4) re-ideated with an explicit three-part layout, reusing the
first-mockup case-frame diagrams. New self-contained canvas `design/22-sma-detail/`.

1. **Top diagram** — the live case (`frame()`, solid observed) beside the **forecast fan**
   (`fan()`, 5/50/95 — never a single line), both reusing the round-1 `frame()`/`fan()`
   primitives (52-week `% change from week 0`, SMA20 white + SMA50 orange, CN 涨红/跌绿 bars,
   `T0` trigger, `RE_TEST` sub-phase band).
2. **Info section** — a stat grid: time-to-SMA50 (median + IQR), expected holding period,
   take-profit zone (SMA50), entry, MAE-derived stop, expected R, confidence, match confidence,
   top-10 success rate, heat, **next earnings**, R-multiple, plus red flags.
3. **Top-10 similar grid** — ten library cases, **most similar first**, each reusing the same
   `frame()` diagram (observed solid + dashed ~35% ghost future + zipper at case-day N).

Reuse note: canvas 22 is self-contained (like canvas 21) but its `frame()`/`fan()` geometry,
domain and colours are copied verbatim from `design/shared/sma.js`, so the comparison shapes
stay identical to the first mockup. Screens C (canvas 17) and this round-2 detail share the
same visual primitive; canvas 22 is the operator-preferred three-part layout.

### 33.1 Amend — operator review (2026-12-03, `C-20261203-1`)

1. **Forecast merges into the live case.** The separate `fan()` panel is removed; the live
   case goes **full width**, and the forecast is drawn **inside** it as the observed blue
   price line continued **dashed** forward (12 extra week slots). This is an operator
   simplification of §5.4's "fan, never a single line" — recorded, not hidden.
2. **Top-10 grid is 2 columns** so each similar case renders large and legible (matching the
   dashboard's right-column case card).

### 33.2 Amend — diagrams replaced with canvas 21 (2026-12-03, `C-20261203-2`)

The operator rejected the round-1 case-frame diagrams (2-MA, `% change from week 0`). Canvas 22
now uses **the exact `21-sma-dashboard` diagrams** — the shared `series()` / `windowChart()`
renderer with **four Finviz MAs** (SMA10/20/50/200) over weekly OHLC candles. The top diagram is
the 52-week hero (today/trigger/matched window/current/entry lines); each Top-10 card is a
`miniSVG` case slice with greyed future frames. The forecast is now canvas 21's **greyed future**
frames, not a dashed line.

---

## 34. Iris → SMA Dashboard (real data) — implementation contract (2026-12-04, `C-20261204-1`)

**Status: CONSOLIDATED, NOT APPROVED.** Written doc-first, per the standing rule (update the
doc → get confirmation → then implement). This section fixes the concrete scope of replacing
the live Iris page with the real-data SMA Dashboard. It does **not** itself authorise code;
implementation begins only after operator confirmation of this contract.

### 34.1 Operator intent (verbatim intent, not quoted text)

> "Can we start building it then?" → **Wire Iris → the dashboards** (canvas 21 + 22), using
> **real engine data**, and **replace the existing Iris page outright**.

Three decisions were collected and are binding below:
1. Scope = wire Iris to the SMA Dashboard + stock detail (production change).
2. Data = **real engine data** (weekly bars + universe + computed MAs), not the mock fixtures.
3. Iris fate = **replace the existing Iris page outright** (graph / guardian band / regime card
   / draft rail are superseded by the SMA dashboard).

### 34.2 What "real data" means — grounded in the code as it exists today

- `market_bars` (schema `002_paper.sql`) already holds `(symbol, ts, open/high/low/close,
  volume, source)` with `UNIQUE (symbol, ts, source)`. `ib-daily` rows are flowing.
- **No `ib-weekly` rows exist** and there is **no Case library / similarity / forecast**. Those
  are S1/S2 scope and are **not** delivered by this contract's first implementation batch.
- §22 R1 already fixes weekly persistence: write `source='ib-weekly'`, `ts` = Monday 00:00 UTC
  (§3.1 key). §22 R9 already computes `sma20`/`sma50`/`sma20_slope3w` in `sma_universe_verdicts`.
- The current Iris is `pages._iris_page` → `iris_view.snapshot()` / `render_graph()` /
  `render_guardian_band()` + a `guardian_regime` card + `render_draft_rail()`.

### 34.3 Boundary change — one deliberate escalation over §22

§22.3 froze S1 with "no Iris nodes, no new routes". This contract **escalates that one clause**:
S1 now may render a **read-only SMA dashboard** on the existing `/iris` route, because the
operator has ordered Iris to become the dashboard. Everything else in §22.3 stays frozen —
notably **no `sma_cases` / similarity / forecast / signals / TradeRequests**, and **no S5
settings/risk fields**.

### 34.4 Scope of the first implementation batch (S1+D)

1. **Weekly-bar persistence** (§22 R1/R2/R3): write `ib-weekly` rows (TRADES + ADJUSTED_LAST
   scaling), reuse `market_bars`, no schema change for bars.
2. **Universe + verdicts** (§22 R8/R9): `sma_universe.py` frozen tiers; one new table
   `sma_universe_verdicts`; compute `sma20`/`sma50` (and `sma20_slope3w`) per active symbol.
3. **Dashboard route = `/iris`**. Replace `_iris_page` with an SMA-dashboard renderer that
   reads real `market_bars` (`ib-weekly`) + `sma_universe_verdicts`, computes the four MAs
   (SMA10/20/50/200) over the trailing 52 weeks, and emits the canvas-21 layout (one row per
   monitored symbol, 2fr/1fr, Finviz MA colours, CN 涨红/跌绿 candles, per-week grid, today /
   trigger / matched-window / current-price / entry-price lines). **No static fixtures.**
4. **Stock detail (canvas 22)** — click a symbol → a read-only case detail rendering the same
   52-week real window + the info stat grid. Similarity / Top-10 / forecast stay **honest
   empty** (`insufficient_library` / `no_data`) until S2+ lands them (they are **not** faked).
5. **Retire the old Iris** content honestly: the graph / guardian band / regime card / draft
   rail are removed from `/iris` (replaced by the dashboard). Their underlying data reads are
   **not** deleted from the codebase unless a later phase owns that; the ledger records the
   removal as a UI surface change, not a data-path deletion.

### 34.5 Explicitly NOT in this batch

No similarity engine, no `sma_cases`/`sma_case_frames`/`sma_matches` tables, no forecast, no
ghost futures, no signals, no TradeRequests, no orders, no S5 settings/risk fields, no orders
without approval, no engine/7799 restart side effect (§14.3), no change to `news` canonical
read model, no change to drafts/approvals/orders/account isolation.

### 34.6 Delivery mechanics

Independent batches, each **contract → implementation → verification → independent
commit/rollback**: (a) weekly-bar pull + verdicts (S1 data layer), (b) `/iris` route swap +
dashboard renderer, (c) click-in stock detail. Dry-run → backup → persist (§22 R10) before any
write. New table numbered `058+` at implementation time (no pre-allocation).

### 34.7 Rollback

Each batch reverts independently. Reverting the route swap restores `_iris_page` verbatim.
No data deletion; `market_bars` rows are additive and inert to existing rails.

### 34.8 Verification

`check-changelog.mjs` closure; full pytest suite green with an honest count delta; headless DOM
on the `/iris` route asserts real symbols (from `sma_universe_verdicts`), 52 real bars, four
MAs, and zero mock-fixture leakage; `git diff --check`; ledger + memory per batch.

`C-20261204-1` pending operator confirmation.
