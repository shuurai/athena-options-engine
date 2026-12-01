# 17 · Case comparison canvas / ghost-car (C) — the core asset

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen C, P0, §6 / §9.2 / §5.4. Round-1 mock, `C-20261130-2`. **Ideation fixture — not live account data.**

## Job to be done
"Does this live case's shape resemble the cases that worked?" This is the product's central visual asset.

## Structure & copy
- **Top**: live case, `N` frames, full colour, **solid** lines, `TRIGGERED` state chip, `RE_TEST` path tag, `MATCH_CONFIDENCE MID`.
- **Persistent legend**: solid = observed past, dashed = library future, hollow/dotted = week-to-date preview, plus an on-screen **anti-look-ahead statement**: "LIBRARY FUTURES NEVER INFLUENCE THE MATCH".
- **Frame scrubber** over case-day indices; with the `TRIGGERED` anchor `T0`, pre-trigger days are **negative** (`DAY −7 … DAY 0 · T0 … DAY +2`); SETUP-anchor fallback applies when no trigger exists (D2 / §6.1).
- **Per-frame numbers drawer** (button → `Athena.panel`): normalized vector `(close − SMA20)/ATR`, weekly SMA20/SMA50, SMA20 slope(3w), path sub-phase, `adjustment_basis`, `preview` flag. Opened on demand, **never replaces the shape**.
- **Top-10 library cards** in a 5-column grid: each shows the same `N`-frame observed window plus future frames `N+1 … completion` as **dashed ~35% ghost** lines — the "GTA ghost car" ahead.
- **Similarity score breakdown** (always visible, I7): per-frame normalized distance, recency weights, trigger-adjacent double weight, sub-phase agreement, Top-1 score, and `match_confidence` = Top-1 − Top-2 separation.
- **Forecast fan** 5/50/95 (never a single line), median + IQR time-to-SMA50, expected `RE_TEST` / `GRIND` counts, R-multiple distribution, MAE-derived stop, expected holding period, `LOW/MID/HIGH` confidence.
- Click a library card → `Athena.panel` with the case's **full path**, outcome stats, and a link to screen D.

## The identical-axes invariant (§6.4 / G3)
Every frame — live and all ten ghost cards — renders on one canonical `viewBox="0 0 300 110"`, one fixed ATR-relative domain (`−2.6 … +3.2`), and one fixed 24-frame window. Every frame also carries the **same per-week vertical ruler** (§27 / R1): 24 faint hairlines, one per week slot, with every 4th marginally brighter for counting in groups of four. It is drawn behind all shapes, carries no numbers or SVG text, and is explained once in the HTML axis-label legend. Ghost is `stroke-dasharray: 5 4` at `opacity: .35`, frozen in `sma.css`. A vertical "zipper" at case-day `N` marks where the library future begins. **No dollar amounts** appear on comparison axes (I5).

## Honest states
- `INSUFFICIENT_LIBRARY` (cold start, D5): below 50 completed cases the canvas shows progress toward both the 50-case similarity gate and the Tier-4 100-case gate, with **no fabricated Top-10, no ghost futures, no confidence**. Switchable with `library ready` so both states are reviewable.
- `no_data` / `adjustment_unavailable` cases are omitted **with the reason shown**, never faked.

## Interactions
- Scrubber re-slices both live and all ghost frames to the same window.
- Library card → historical case panel.
- Two explainer panels (per-frame numbers, identical-axes rule).

## Invariants honoured
I1 honest states · I2 no look-ahead · I3 preview discipline · I4 shape first · I5 normalized comparability · I6 event-driven motion only (no fake motion) · I7 confidence shown · I14 realtime fabric retained.

## Deliberately absent
No single-line forecast; no numeric pass/fail verdict on a level; no idle animation; no look-ahead scoring; no legacy strategy surface; no mobile layout (G7).

## Fixtures
`AthenaSMA.fixtures.library` (10 cases with `observed` + `future` tails) and live `cases`. Scores, distances and fan percentiles are illustrative.

## Case-frame layers (§28 / R2, `C-20261130-5`)
The live frame and all ten ghost cards now carry three layers from `AthenaSMA.frame()` —
weekly OHLC bars (red 涨 / green 跌), a first-class cyan SMA20 line at `y = 0`, and a violet
SMA50 curve — all in the same canonical ATR space, so identical axes (§6.4) and "no dollar
amounts" (I5) both survive. A wick reaching SMA20 means the week's low touched it; a body
straddling it means the close crossed it. One **all frames** helper (three `aria-pressed`
chips) sits on the live card; `AthenaSMA.initLayers()` writes a single `body.hide-*` class, so
it also governs scrubber re-renders, ghost cards and panel bodies with no re-render. Bars cover
observed weeks only; future stays a dashed ghost (I2).

## Percentage normalisation (§29 / R3, `C-20261201-1`)
Live frame, all ten ghost cards and the overlay now plot **% distance from SMA20** on one fixed
wide domain `−25% … +40%` and a taller `viewBox="0 0 300 150"` — identical axes (§6.4) survive,
just wider. The bar stack is a hurdle **above** the white SMA20 line (peak ≈ +30%); only the
2–3 weeks of the retest descend and cut through the top of the line. SMA50 is a long, slow
**orange** wave ~15–19% below, never reached inside the 24-week window (crossed 10–20 weeks
later). Axis labels, the identical-axes explainer, the per-frame numbers drawer, the similarity
breakdown and the forecast fan are all percent now. ATR is retained **only** for the
MAE-derived stop. Trade-duration mocks (`T → SMA50 6w / 4–9w`) are unchanged from §24 and are
flagged as an open consistency item in §29.4.

## SMA20 hurdle stays on top (§30 / R3a, `C-20261201-2`)
The white SMA20 line in `frame()` is now emitted **after** the bars group: on the large
LIVE frame and all ten Top-10 ghosts a retest bar is visibly **bisected** by one continuous
2px white line rather than covering it. Non-retest bars keep a `≥ +1.5%` wick gap; only
the 2–3 late retest weeks cut through the top of the hurdle. The `PATH` descent is steeper
(`22 → 14 → 5`) and the pierce shallower, so fewer bars hover near zero. Identical axes
(§6.4), the §28 helper, the dashed ghost futures (I2) and all percent labels are unchanged.

## Real SMA20/SMA50 curves, 52 weeks (§31 / R4, `C-20261201-3`)
This supersedes §29/§30's flat-zero SMA20 and unreachable SMA50. The LIVE frame, all ten
ghost cards and the overlay now plot **% change from week 0** on one fixed `−15% … +40%` domain
over a **52-week** window. SMA20 (white) and SMA50 (orange) are **real moving-average curves**
the weekly price **cuts through** — SMA20 on the pullbacks (~11 crossings), SMA50 on the deep
correction then recovery. The §29 "SMA50 zone band" and the flat SMA20 line are removed.
Identical axes (§6.4), the §28 helper, dashed ghost futures (I2), the fan (now `−15%`-bounded)
and CN 涨红/跌绿 bars are unchanged. ATR stays only for the MAE-derived stop.
