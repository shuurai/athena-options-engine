# 16 · Current-week analysis & entry likelihood (B)

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen B, P0. Round-1 mock, `C-20261130-2`. **Ideation fixture — not live account data.**

## Job to be done
"Where is this symbol in its weekly hill / retest, and is a case likely to open?" The 2-year adjusted weekly path is the hero, not the numeric distance to a line.

## Structure & copy
- Fixture honesty bar; symbol selector (NVDA / CRWD / SMCI) and fixture-state selector.
- **2y adjusted weekly chart**: weekly bars with SMA20 / SMA50 lines and the SMA50 zone band; the hill and retest path are visible. Up bars are **red**, down bars **green** (CN convention, U6) with a colormap legend.
- **Week-to-date PREVIEW bar**: hollow / dashed, explicitly labelled `WTD PREVIEW — NOT A COMPLETED WEEK`, plus a persistent `PREVIEW NEVER CHANGES STATE` statement.
- Entry likelihood is a **qualitative band** (`SETUP FORMING` / `WATCH` / `TRIGGERED`) with driving reason codes beside it — **never a fabricated percentage**. "why no percentage?" panel explains this.
- `adjustment_basis` (`ADJUSTED_LAST · close scaling`), weekly bar count / source, and the ET/ISO time anchor are visible as key/value rows.
- Path-reading card with a normalized shape frame and first-class sub-phase tags (`HILL_ABOVE_SMA20`, `FIRST_RETEST`, `SECOND_RALLY`), plus the P0 statement: shape resemblance, not a numeric verdict on a level. The frame carries the per-week vertical ruler (§27 / R1) with an HTML legend entry `1 line = 1 week · brighter = 4 weeks`; the 2y weekly bar chart is intentionally **not** gridded (64 bars would be noise).
- G6 note: ISO weeks anchored to ET sessions, stored **Monday 00:00 UTC**, never a Sunday or local-time week start.

## Interactions
- Symbol selector re-renders the weekly series from a shifted fixture.
- Fixture-state selector switches between healthy and four explicit data states.
- Three `Athena.panel` explainers (band, shape, explicit states) and one toast.

## Honest states (§22 R2–R3, I1)
`HISTORY_SHORT`, `ADJUSTMENT_UNAVAILABLE`, `DATA_MISMATCH`, `NO_DATA` are **named, first-class states** with the reason and last successful run. When data is untrustworthy, **no chart and no entry band are rendered** — `adjustment_unavailable` implies `no_data`; raw `TRADES` prices are never disguised as adjusted. Symbols are never silently dropped.

## Invariants honoured
I1 honest states · I3 preview discipline · I4 shape first · I5 normalized comparison / no dollar axes on the case frame · I6 no fake motion · I7 confidence shown · I13 single strategy.

## Deliberately absent
No week-to-date value presented as a completed-week fact; no state transition triggered by preview; no "SMA50 must break" badge; no probability percentage; no legacy strategy surface; no mobile layout (G7).

## Fixtures
`AthenaSMA.fixtures.weekly` (64 weekly bars + preview) and `AthenaSMA.fixtures.cases` shapes. Reason codes are illustrative.

## Case-frame layers (§28 / R2, `C-20261130-5`)
The "Path reading" case frame now carries three layers from `AthenaSMA.frame()` — weekly
OHLC bars (red 涨 / green 跌), a first-class cyan SMA20 line at `y = 0`, and a violet SMA50
curve — all in the same canonical ATR space. A wick reaching the SMA20 line means the week's
low touched it; a body straddling it means the close crossed it. One **case frame** helper
(three `aria-pressed` chips) sits under the axis labels and governs every frame on the screen.
The 2y weekly hero above is intentionally **not** changed: it stays the price-space chart
with its own SMA20/SMA50 lines and legend (§28.5). Bars cover observed weeks only; future
stays a dashed ghost; no SVG text on the comparison frame.

## Percentage normalisation (§29 / R3, `C-20261201-1`)
The "Path reading" case frame now plots **% distance from SMA20** on a fixed wide domain
`−25% … +40%` (taller `viewBox="0 0 300 150"`). Bars sit **above** the white SMA20 hurdle; only
2–3 retest weeks cut through its top; orange SMA50 is a long slow wave far below, reached only
10–20 weeks later. The 2y weekly hero above keeps real price-space bars — it is the
volatility-honest view — but its moving averages now follow Finviz colours (SMA20 white,
SMA50 orange), so the two charts speak the same MA language. The fan chart is no longer
ATR-labelled; it uses the same percent unit. ATR stays only in risk maths (stops / sizing).

## SMA20 hurdle stays on top (§30 / R3a, `C-20261201-2`)
Two fixes here, because this screen carries **two different charts**. The "Path reading"
percent case frame now paints the white SMA20 line **after** the bars (continuous, 2px,
never buried), with a `≥ +1.5%` wick gap on non-retest bars and a steeper, shallower
retest cut. The **2y price-space weekly hero** above was the most visible offender: its
SMA20 sat at `close − 4` and wove straight through the red/green candles. `weeklyFixture()`
now puts SMA20 at `close − 11 ± 0.6` and SMA50 at `close − 20 ± 0.8`, leaving a measured
**≥10.3px** gap below even the tallest candle body and ≥16.5px between the two MAs
(an earlier `close − 6.5` pass still grazed the candles and was widened). The MAs are
still drawn over the candles so they stay visible; `variant(sym)` shifts all three series
by the same amount, so the gap holds for NVDA / CRWD / SMCI. The WTD PREVIEW bar stays
hollow and dashed (I3).

## Real SMA20/SMA50 curves, 52 weeks (§31 / R4, `C-20261201-3`)
Both charts changed again — this supersedes the §30 "MAs sit below" fix. The **Path reading**
frame now plots **% change from week 0** over **52 weeks**, with white SMA20 and orange SMA50
as **real trailing means** that the price **cuts through** (SMA20 ~11×, SMA50 on the deep
correction). The **2y price-space weekly hero** uses real trailing means too, so its SMA20 and
SMA50 are also crossed by price instead of pinned permanently below. The `w-band` zone fill is
removed; `variant(sym)` still shifts all three series together. WTD PREVIEW stays hollow/dashed.
