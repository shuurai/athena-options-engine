# 18 · Case library browser (D)

**Authority:** [`docs/plan/16-athena-sma.md` §24](../../docs/plan/16-athena-sma.md) — screen D, P1, §5.1–5.2 / §9.3 / §2.3. Round-1 mock, `C-20261130-2`. **Ideation fixture — not live account data.**

## Job to be done
"What did past cases look like, and what did they do?"

## Structure & copy
- Fixture honesty bar; chips: `34 COMPLETED`, `GATE 50 NOT MET`, `FRAME FILM ON DEMAND`.
- **Cold-start first-class state** (G9 / U4 / D5 / A1): both gates visible — `34 / 50` similarity gate and `34 / 100` Tier-4 activation gate — with the ruling that cold start is solved by **finding more suitable stocks, never by lowering the gate**.
- **Facets** for all label families in §2.3: Path, Duration, Hill, Environment, Narrative, Touch style. Multi-select with **counts per facet**; OR within a family, AND across families. "clear all" is always available.
- Case cards in a 2-column grid: id + symbol, an on-demand frame film (solid observed + dashed future), the shared **per-week vertical ruler** (§27 / R1), path tag, outcome tag, and metadata (date, duration, environment, hill, touch, `ADJUSTED_LAST`). **No PNG hoarding** — frames are rendered from stored parameters by `AthenaSMA.frame()`.
- **Compare / overlay**: tick 2+ cases → `Athena.panel` renders each on the **same normalized axis** (canonical viewBox + ATR-relative domain), with a note that no dollar amounts appear on the axis (I5).
- **Weekly report view** with conditional-stat drift (median R per path family, 2024 → 2026). G10 working default: one weekly-report screen plus a digest notification, no new channel. Drift is reported descriptively; it never silently reweights the similarity match.

## Interactions
- Facet chips filter with live "N of 10 cases shown" count.
- Overlay checkboxes + button → panel.
- `NO_MATCHING_CASES` honest state when filters exclude everything.
- "what is drift?" → `Athena.panel`.

## Honest states
Cold-start, `NO_MATCHING_CASES`, and `adjustment_basis` shown per case. No case is silently dropped, no value is fabricated.

## Invariants honoured
I1 honest states · I2 no look-ahead (dashed futures are forecast aids only) · I4 shape first · I5 normalized comparability · I7 confidence/dispersion shown on the report · I13 single strategy.

## Deliberately absent
No stored frame images; no silent reweighting; no percentage entry likelihood; no legacy strategy surface; no mobile layout (G7).

## Fixtures
`AthenaSMA.fixtures.library` enriched with deterministic hill / narrative / touch labels. Drift numbers are illustrative.

## Case-frame layers (§28 / R2, `C-20261130-5`)
Library case thumbnails and the overlay frames now carry three layers from
`AthenaSMA.frame()` — weekly OHLC bars (red 涨 / green 跌), a first-class cyan SMA20 line at
`y = 0`, and a violet SMA50 curve — all in the same canonical ATR space. The **all frames**
helper lives *inside* the overlay panel because that is where the frames are;
`AthenaSMA.initLayers(panel)` wires it, and visibility is a `body.hide-*` class so the state
survives closing and reopening the panel. Bars cover observed weeks only; future stays a
dashed ghost (I2). No stored frame images, no price-space candles, no SVG text.

## Percentage normalisation (§29 / R3, `C-20261201-1`)
Thumbnails and overlay frames now plot **% distance from SMA20** on one fixed wide domain
`−25% … +40%` (taller `viewBox="0 0 300 150"`). Bars form a hurdle **above** the white SMA20
line; only 2–3 retest weeks cut through its top; orange SMA50 is a long slow wave far below and
is never reached in-window (crossed 10–20 weeks later). Ghost futures decay toward the SMA20
hurdle without touching SMA50. The overlay axis legend, intro copy and the three-toggle helper
are unchanged in mechanism; only units, domain, geometry and MA colours moved.

## SMA20 hurdle stays on top (§30 / R3a, `C-20261201-2`)
Thumbnails and overlay frames now paint the white SMA20 line **after** the bars group, so
it reads as one continuous 2px hurdle even where a retest bar cuts through it. Non-retest
bars keep a `≥ +1.5%` wick gap, the retest descent is steeper and the cut shallower. The
`all frames` helper, `initLayers(panel)`, dashed ghost futures (I2), percent domain and
orange long-slow SMA50 are unchanged.

## Real SMA20/SMA50 curves, 52 weeks (§31 / R4, `C-20261201-3`)
Supersedes §29/§30 geometry. Thumbnails and overlay frames now plot **% change from week 0**
on `−15% … +40%` over **52 weeks**, with white SMA20 and orange SMA50 as **real moving-average
curves** the price **cuts through** — SMA20 on the pullbacks, SMA50 on the deep correction.
The flat zero-line SMA20 and the SMA50 zone band are gone. `initLayers(panel)`, the `all
frames` helper, dashed ghost futures (I2) and CN 涨红/跌绿 bars are unchanged.
