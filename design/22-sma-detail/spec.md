# 22 · SMA Stock Detail (click-into-stock) — spec

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen C
(case comparison canvas, P0), §6.4 / §9.2 / §5.4. Round-2 ideation, `C-20261202-6` +
`C-20261203-1` + `C-20261203-2`. **Ideation fixture — not live account data.**

## Job to be done
Clicking a stock on the SMA Dashboard (canvas 21) opens its **case detail**: does this live
case's shape resemble the cases that worked, and what do the numbers say?

## Diagrams (exact reuse of canvas 21)
The charts are **the exact diagrams from `21-sma-dashboard`** — the shared `series()` +
`windowChart()` renderer with **four Finviz moving averages** (SMA10 blue `#4da3ff`, SMA20
purple `#c084fc`, SMA50 orange `#ff8f1f`, SMA200 yellow `#facc15`) over weekly OHLC candles
(CN 涨红/跌绿, centre wick), a faint per-week grid, and a horizontal grid. The left hero and
the right case slice share one renderer so line weights and frame widths are identical.

## Structure (three parts)
1. **Top diagram** — the current case, full width: the 52-week window with the four MAs,
   candles, `today` + `trigger` (with down-arrow entry marker), the matched-window band +
   `start` line, and the dashed `current price` / `entry price` lines with left labels.
2. **Info section** — a 4-column stat grid: time-to-SMA50 (median + IQR), expected holding
   period, take-profit zone (SMA50), entry, current, MAE-derived stop, expected R, confidence,
   match confidence, top-10 success rate, heat, **next earnings**, plus a red-flag row.
3. **Top-10 similar grid** — ten library cases, **most similar first** (score descending), in a
   **2-column grid**, each a `miniSVG` case slice (four MAs + candles) padded to 26 frames,
   with not-yet-happened frames **greyed** as future.

## Forecast
The forward-looking projection is expressed as **greyed "future" frames** (canvas 21's native
rendering), not a separate fan or dashed line.

## Honest states
`INSUFFICIENT_LIBRARY` (below 50 completed cases, D5) shows progress, no fabricated Top-10 /
ghost futures / confidence. `no_data` / `adjustment_unavailable` are omitted with a reason.

## Deliberately absent
No numeric pass/fail verdict on a level; no idle animation; no legacy strategy surface; no
Chinese in labels; no mobile layout (G7).
