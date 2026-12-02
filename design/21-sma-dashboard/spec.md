# 21 · SMA Dashboard (Iris repurpose) — spec

Round-1 ideation for the new **SMA Dashboard** that repurposes the engine's `Iris` page
(`C-20261201-4`, booklet 16 §32). The engine cockpit is intentionally untouched.

## Purpose
One operational monitoring board for the SMA20/SMA50 crossover strategy. Every stock toggled
into monitoring gets **one row**; no grouping into state layers, no 3-column case grid.

## Layout
- **Top bar** — brand, `Iris → SMA monitoring board` crumb, a `8 monitored · SMA strategy` pill.
- **Fixture bar** — the standard `IDEATION FIXTURE — not live account data` honesty banner.
- **Rows** — one per monitored symbol, a `2fr / 1fr` grid:
  - **Left 2/3** — a stacked identity (ticker, company name below it) plus a state chip and
    the last close + change (same font size), then a **52-week rolling window**: weekly
    candles (CN 涨红/跌绿, centre wick, per-bar variation) plus four moving averages.
    A **matched window** — a translucent band from a solid `start` line to the dashed `today`
    line — holds exactly as many frames as the right side shows *coloured* (happened); the
    `trigger` week is marked inside it for triggered/in-trade rows, with a **down-pointing
    arrow** at the top of the trigger line marking the short entry day. Two dashed horizontal
    price lines sit on the left: the **current price** (latest close) and the **entry price**
    (the SMA20 hurdle as guidance pre-setup; for `IN_TRADE` it is the trigger-week close — a
    realistic spread from current). Each carries a **price label on the left**, coloured to
    match its line, with the higher line's label above it and the lower line's label below it.
  - **Right 1/3** — **most-similar library case** in a top-left / top-right / bottom-right
    arrangement: top-left = case id + symbol with the date beneath, top-right = similarity
    score with a small `SIMILARITY` label, a mini case chart, and bottom-right = outcome.
    The case is a **12–20 week slice** (not the full 52w); frames already "happened" are
    coloured, not-yet-happened frames are greyed. The slice is **padded with greyed
    future-projection frames to 26** (= half of 52) so each frame renders at the **same
    width as the left** column across the 2fr/1fr split. The right chart is also drawn at
    the **left's viewBox scale** — same height (190), same vertical margins, same horizontal
    grid — so chart height, frame-line and SMA-line thickness all match the left. No
    path/duration/environment clutter; typography and colour mirror the left side.
- **Legend block `COLOR & LINE SEMANTICS`** at the bottom, English only, no explanatory
  paragraph. Every chip is a `<button>` with `aria-pressed`; clicking toggles that layer
  (week bars / SMA10 / SMA20 / SMA50 / SMA200) **across all rows** at once. Static notes
  mark `today` / `start` / `trigger` / `current price` / `entry price` / `future`.

## Moving averages (Finviz colours, R5)
- SMA10 **blue** `#4da3ff` · SMA20 **purple** `#c084fc` · SMA50 **orange** `#ff8f1f` ·
  SMA200 **yellow** `#facc15`.
- Computed as real trailing means with a **208-week warm-up**, so SMA200 is honest over the
  52-week window. The weekly price cuts through SMA10/SMA20 on pullbacks and through
  SMA50/SMA200 on the deep correction.

## Data
Deterministic synthetic series per symbol (260 weeks = 208 warm-up + 52 recent), so the
windows are visually distinct but reproducible. 8 monitored symbols and 8 library cases,
clearly labelled as ideation fixtures — not live account data.

## Matched window (left ↔ right alignment)
- `matchWindow(lib, stock)` is the single source of truth for both charts: `cutoff` = last
  coloured frame in the case, `startIdx = 51 − cutoff`.
- The **left** window `[startIdx, today]` therefore contains exactly `cutoff + 1` frames —
  the **same count** as the right's coloured frames — so the two columns stay in lock-step.
- The **right** chart renders a fixed **26 frames** (half of the left's 52) so the per-frame
  rendered width matches the left across the 2fr/1fr split; a case longer than 52 weeks is
  treated as invalid.
- The right chart shares the **left's viewBox scale** (`W 302 × H 190`, `T 12 / B 20`,
  horizontal grid on) so its rendered height, grid-line thickness and SMA-line thickness are
  pixel-identical to the left.

## Deliberately absent
No engine route/`Iris` code, no live data, no SMA10/SMA200 back-port into canvases 15–20, no
state-layer grouping, no Chinese in the legend, no long explanatory paragraph.
