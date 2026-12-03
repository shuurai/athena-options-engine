# 22 · SMA Stock Detail (click-into-stock) — spec

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen C
(case comparison canvas, P0), §6.4 / §9.2 / §5.4. Round-2 ideation, `C-20261202-6`.
**Ideation fixture — not live account data.**

## Job to be done
Clicking a stock on the SMA Dashboard (canvas 21) opens its **case detail**: does this live
case's shape resemble the cases that worked, and what do the numbers say?

## Structure (three parts)
1. **Top diagram** — the live case, **full width** (`frame()` solid observed, 52-week
   %-change-from-week-0 domain, SMA20 white + SMA50 orange, CN 涨红/跌绿 bars, `T0` trigger +
   `RE_TEST` sub-phase band), with the **forecast drawn inside**: the observed blue price line
   continues as a **dashed blue** line forward into the future (12 extra week slots).
2. **Info section** — a 4-column stat grid of the useful details: time-to-SMA50 (median +
   IQR), expected holding period, take-profit zone (SMA50), entry, MAE-derived stop, expected
   R, confidence (`LOW/MID/HIGH`), match confidence (top-1 − top-2), top-10 success rate,
   heat, **next earnings**, R-multiple, plus a red-flag row.
3. **Top-10 similar grid** — ten library cases, **most similar first** (score descending), in a
   **2-column grid** so each case is large and legible, each rendered with the **same
   `frame()` diagram** (observed solid + dashed ~35% grey ghost future + "zipper" at case-day
   N), so shapes are visually comparable (§6.4).

## Reuse
The case-frame diagram (`frame()`, 300×150 viewBox, `−15%…+40%` % domain, SMA20/SMA50, ghost
future) is **reused from the first-mockup primitive** (`design/shared/sma.js`), copied
self-contained into this canvas so it renders from any root.

## Honest states
`INSUFFICIENT_LIBRARY` (below 50 completed cases, D5) shows progress, no fabricated Top-10 /
ghost futures / confidence. `no_data` / `adjustment_unavailable` are omitted with a reason.

## Invariants honoured
I1 honest states · I2 no look-ahead (ghost futures never influence the match) · I4 shape first
· I5 normalized comparability (no dollar amounts on comparison axes) · I7 confidence shown.

## Deliberately absent
No numeric pass/fail verdict on a level; no idle animation; no legacy strategy surface; no
Chinese in labels; no mobile layout (G7).

> Note: the forecast is a **single dashed line** (operator-requested simplification of §5.4's
> fan, recorded in §33).
