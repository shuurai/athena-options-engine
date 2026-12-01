# 15 · SMA Cockpit / live case board (A)

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen A, P0. Round-1 mock, `C-20261130-2`. **Ideation fixture — not live account data.**

## Job to be done
"What is happening across my live cases right now?" One card per symbol currently in `WATCH` / `SETUP` / `TRIGGERED` / `IN_TRADE`. `IDLE` symbols get **no card** (they belong on screen E) — no wall of noise.

## Structure & copy
- Topbar: title, `6 OPEN CASES`, `LAST RUN 16:05 ET`, `EVENT FABRIC LIVE`.
- Fixture honesty bar (G8): "IDEATION FIXTURE — not live account data · no engine calls · booklet 16 §24".
- Three stat cards: open cases / compact mode (`> 12` cards, G2), library readiness `34 / 50`, portfolio heat used.
- **Grouped by state** (G2 working default): TRIGGERED → SETUP → IN_TRADE → WATCH, each with a group rule line.
- Per card, top-down hierarchy (§24.4 A): (1) symbol + **state chip with text label**; (2) miniature hill / retest **shape sparkline** (primary visual); (3) case-day `N` + **path sub-phase tag** (`RE_TEST` / `GRIND` / `CLEAN_DROP`) + `LOW/MID/HIGH` confidence; (4) **secondary numeric rail**: median + IQR time-to-SMA50, TP zone, expected R / heat; (5) red-flag reason chips.
- Colour & line semantics legend with U6 colormap and a "why two palettes?" panel (G4).
- Fixture-state switch: `active board` ↔ `no open cases`.

## Interactions
- Click a card → toast, then screen C carrying `?sym=…&day=…` (cross-canvas linkage).
- "why two palettes?" → `Athena.panel` explaining CN 涨红跌绿 + separate P&L palette.

## Honest states
`NO_OPEN_CASES` is a **first-class designed state** (G9 / U4), not a blank grid: last daily-run timestamp, next after-close run, and an explicit note that IDLE symbols live on screen E.

## Invariants honoured
I1 honest states · I4 shape first · I6 animation on real SSE/Iris events only (there is **no idle motion** in this canvas) · I7 confidence shown · I14 realtime fabric retained. Cockpit sparklines inherit the per-week vertical ruler from `AthenaSMA.frame()` (§27 / R1), so week progress reads the same here as on the comparison canvas.

## Deliberately absent
No IVR / DTE / option-chain / wheel / advisor / Strategy 1–3 language; no "SMA50 must break" pass/fail badge; no fabricated value; no autoplay animation; no mobile layout (G7, desktop-first this round).

## Fixtures
6 cases from `AthenaSMA.fixtures.cases` (NVDA, CRWD, SMCI, PLTR, MU, APP). Library `34/50`, heat `2.1%`. All numbers are illustrative mock values.

## Case-frame layers (§28 / R2, `C-20261130-5`)
Every card sparkline now carries three layers from `AthenaSMA.frame()` — weekly OHLC bars
(red 涨 / green 跌, CN convention U6), a first-class cyan SMA20 line at `y = 0`, and a violet
SMA50 curve — all in the same canonical ATR space, so a wick reaching SMA20 means that week's
low touched it. One **card frames** helper with three `aria-pressed` chips sits above the
board, outside the re-rendered region; `AthenaSMA.initLayers()` stores visibility as a
`body.hide-*` class so all card frames follow a single click. Bars cover observed weeks only;
future stays a dashed ghost. No price-space candles, no SVG text.

## Percentage normalisation (§29 / R3, `C-20261201-1`)
Card frames now plot **% distance from SMA20** on a fixed `−25% … +40%` domain with a taller
`viewBox="0 0 300 150"`, so a $20 stock and a $500 stock are directly comparable. The bar stack
is a hurdle **above** the white SMA20 line (peak ≈ +30%); only 2–3 weeks of the retest cut through
its top. SMA50 is a long, slow **orange** wave ~15–19% below and is not reached in-window
(crossed 10–20 weeks later). SMA20 is **white**, SMA50 **orange** (Finviz); the colour legend
below names both. The §28 toggle helper and the CN 涨红/跌绿 bar colours are unchanged.

## SMA20 hurdle stays on top (§30 / R3a, `C-20261201-2`)
The cyan/violet wording above is historical (§29 already made SMA20 white and SMA50
orange). This batch fixes what §29 did not: in `frame()` the white SMA20 line is now
emitted **after** the bars group, so a retest bar is visibly bisected by one continuous
white line instead of burying it, and its stroke is 2px so it survives at sparkline size.
Non-retest bars keep a `≥ +1.5%` wick gap above the line; only the 2–3 retest weeks cut
through its top. The descent is steeper and the cut shallower (`−0.8 / −1.6`). Every card
sparkline here now reads as a bar hurdle above the white line with the orange SMA50 well
below. The §28 toggle helper is unchanged.

## Real SMA20/SMA50 curves, 52 weeks (§31 / R4, `C-20261201-3`)
The §29/§30 wording above is superseded in geometry. The cockpit card sparklines now plot
**% change from week 0** over a **52-week** window, and SMA20 (white) / SMA50 (orange) are
**real moving-average curves** the weekly price **cuts through** — SMA20 on the pullbacks,
SMA50 on the deep correction. The old flat zero-line SMA20 and the "SMA50 zone band" are gone.
Colour legend, §28 toggle and CN 涨红/跌绿 bars unchanged.
