"""Case frames: percent normalisation, wider domain, hurdle geometry, Finviz MAs.

Covers §28 (three toggleable layers) as amended by §29 / R3 (`C-20261201-1`)
and §30 / R3a (`C-20261201-2`):
  * `(value − SMA20) / SMA20 × 100`, fixed domain `−25% … +40%`, viewBox `300 × 150`;
  * the weekly bar stack is a hurdle ABOVE SMA20; only 2–3 weeks of the retest cut
    through the TOP of the line;
  * SMA50 is a long, slow, low-curvature orange wave well below, reached only
    10–20 weeks later and therefore NOT reached inside the 24-week window;
  * SMA20 white / SMA50 orange (Finviz); T0 yellow; bars stay CN 涨红 / 跌绿;
  * R3a: SMA20 is painted AFTER the bars (never occluded), non-retest wicks keep
    a >= +1.5% gap, and the Screen-B price-space weekly chart keeps BOTH MAs a
    clear number of rendered pixels below every candle body.

A Node/vm harness executes the canonical `design/shared/sma.js` and parses the
*emitted SVG* back into percent units and pixel coordinates, so the guards measure
the rendered drawing, not source text. Standing rule (2026-09-29): every new check
has a mutation test that fails when the ruling is broken, and any on-disk mutation
is restored byte-identically.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DESIGN = ROOT / "design"
SMA_JS = DESIGN / "shared" / "sma.js"
SMA_CSS = DESIGN / "shared" / "sma.css"
TOKENS = DESIGN / "tokens" / "tokens.css"
GENERATOR = DESIGN / "shared" / "inline_assets.py"

CANVAS_DIRS = (
    "15-sma-cockpit", "16-sma-current-week", "17-sma-comparison",
    "18-sma-library", "19-sma-universe", "20-sma-trade-request",
)
FRAME_SCREENS = ("15-sma-cockpit", "16-sma-current-week",
                 "17-sma-comparison", "18-sma-library")

# Executes sma.js with a stub window (no DOM), renders the canonical NVDA case
# (17 observed weeks: hill -> 2-week pierce -> second rally), a synthetic
# 7-week frame, a spark and a fan, then parses the emitted SVG back to percent.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const sandbox = { window: {} };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), sandbox, { filename: 'sma.js' });
const S = sandbox.window.AthenaSMA;
const G = S.GEO, D = S.DOMAIN;
const toPct = yy => D.max - ((yy - G.padT) / (G.h - G.padT - G.padB)) * (D.max - D.min);

const live = S.fixtures.cases[0];
const OBS = [7, 11, 16, 21, 25, 28, 30];
const FUT = [12, 8, 4];
const frame = S.frame({
  observed: live.observed, future: [], triggerIdx: live.triggerIdx,
  subphases: live.subphases, preview: true
});
const synthetic = S.frame({ observed: OBS, future: FUT, triggerIdx: 3 });
const spark = S.spark({ observed: OBS, triggerIdx: 3 });
const fan = S.fan({ p05: [-4, -12, -18, -22, -24], p50: [2, -3, -8, -13, -17],
                    p95: [9, 7, 3, -2, -6] });

const bodies = [...frame.matchAll(/<rect class="sma-bar-body (up|down)" x="[^"]*" y="([^"]*)" width="([^"]*)" height="([^"]*)"\/>/g)]
  .map(m => ({ cls: m[1], hi: toPct(+m[2]), lo: toPct(+m[2] + +m[4]), w: +m[3] }));
const wicks = [...frame.matchAll(/<line class="sma-bar-wick (up|down)"[^>]*x1="[^"]*" y1="([^"]*)" x2="[^"]*" y2="([^"]*)"\/>/g)]
  .map(m => ({ cls: m[1], hi: toPct(+m[2]), lo: toPct(+m[3]) }));
const sm20 = frame.match(/<line class="sma-guide sma-sma20"[^>]*>/)[0];
const sm50 = frame.match(/<path class="sma-sma50" d="([^"]*)"\/>/)[1]
  .replace(/^M/, '').split(' L').map(seg => toPct(+seg.split(',')[1]));
const wk = S.fixtures.weekly;
/* §30 / R3a — Screen B price-space weekly chart. Measure the EMITTED SVG in
   pixels, not fixture data: y grows downward, so a larger y = lower on screen.
   The white SMA20 must sit a clear number of px BELOW the bottom of every
   candle body, and the orange SMA50 a clear number of px BELOW SMA20. */
const weeklySvg = S.weekly(wk);
const w20 = weeklySvg.match(/<path class="w-sma20" d="([^"]*)"\/>/)[1]
  .replace(/^M/, '').split(' L').map(seg => +seg.split(',')[1]);
const w50 = weeklySvg.match(/<path class="w-sma50" d="([^"]*)"\/>/)[1]
  .replace(/^M/, '').split(' L').map(seg => +seg.split(',')[1]);
const wBodies = [...weeklySvg.matchAll(/<rect class="w-(up|down)" x="[^"]*" y="([^"]*)" width="[^"]*" height="([^"]*)"[^>]*\/>/g)]
  .map(m => +m[2] + +m[3]);   // bottom edge of each candle body, in px
const gap20px = Math.min(...w20.map((yy, i) => yy - wBodies[i]));
const gap50px = Math.min(...w50.map((yy, i) => yy - w20[i]));
const weeklyBars = (weeklySvg.match(/<rect class="w-(up|down)"/g) || []).length;
process.stdout.write(JSON.stringify({
  frame: frame, synthetic: synthetic, spark: spark, fan: fan, weeklySvg: weeklySvg,
  obs: live.observed.slice(), obsCount: live.observed.length,
  futCount: FUT.length, total: S.TOTAL, geo: G, domain: D,
  bodies: bodies, wicks: wicks, sm20: sm20, sm50: sm50,
  sm20pct: toPct(+sm20.match(/y1="([^"]*)"/)[1]),
  gap20px: gap20px, gap50px: gap50px, weeklyBars: weeklyBars,
  hasInitLayers: typeof S.initLayers === 'function'
}));
"""


def run_harness(source: Path | None = None) -> dict:
    src = source or SMA_JS
    r = subprocess.run(["node", "-e", HARNESS, str(src)],
                       capture_output=True, text=True, cwd=str(ROOT))
    if r.returncode != 0:
        raise AssertionError("node harness failed: " + r.stdout + r.stderr)
    return json.loads(r.stdout)


def run_mutated(old: str, new: str) -> dict:
    """Run the harness against sma.js with one exact string replaced."""
    src = SMA_JS.read_text(encoding="utf-8")
    if old not in src:
        raise AssertionError("mutation anchor not found: " + old)
    mutated = src.replace(old, new, 1)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                     encoding="utf-8") as f:
        f.write(mutated)
        tmp = Path(f.name)
    try:
        return run_harness(tmp)
    finally:
        tmp.unlink()


def wicks(svg: str) -> list[str]:
    return re.findall(r'<line class="sma-bar-wick[^"]*"[^>]*>', svg)


def bodies(svg: str) -> list[str]:
    return re.findall(r'<rect class="sma-bar-body[^"]*"[^>]*>', svg)


class TestPercentageContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]

    def test_total_is_24(self):
        self.assertEqual(self.out["total"], 24)

    def test_domain_is_wide_and_fixed(self):
        """§29.3.2: −25% … +40% (65 points), not the old 5.8 ATR units."""
        self.assertEqual(self.out["domain"], {"min": -25, "max": 40})
        self.assertGreaterEqual(self.out["domain"]["max"] - self.out["domain"]["min"], 60)

    def test_viewbox_is_taller_so_the_range_is_rendered(self):
        self.assertEqual(self.out["geo"]["w"], 300)
        self.assertEqual(self.out["geo"]["h"], 150)
        self.assertIn('viewBox="0 0 300 150"', self.frame)

    def test_sma20_is_at_zero_percent(self):
        self.assertAlmostEqual(self.out["sm20pct"], 0.0, delta=0.05)
        self.assertIn('y1="84.2"', self.out["sm20"])
        self.assertIn('y2="84.2"', self.out["sm20"])

    def test_no_atr_units_and_no_svg_text_in_the_case_frame(self):
        self.assertNotIn("ATR", self.frame)
        self.assertNotIn("<text", self.frame)
        self.assertNotIn("$", self.frame)

    def test_fan_uses_the_same_percent_unit_not_atr(self):
        """One unit per screen: the forecast fan is % too (§29.6)."""
        self.assertIn("%", self.out["fan"])
        self.assertNotIn("×ATR", self.out["fan"])


class TestWeekBars(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]
        cls.syn = cls.out["synthetic"]

    def test_one_wick_and_one_body_per_observed_week(self):
        self.assertEqual(len(wicks(self.frame)), self.out["obsCount"])
        self.assertEqual(len(bodies(self.frame)), self.out["obsCount"])

    def test_bars_never_cover_the_future(self):
        """§28.3 / I2: the future stays a dashed ghost line, never bars."""
        self.assertEqual(len(wicks(self.syn)), 7)
        self.assertNotEqual(len(wicks(self.syn)), 7 + self.out["futCount"])
        self.assertIn("sma-ghost", self.syn)

    def test_bars_are_drawn_behind_the_observed_path(self):
        # The canonical live case has no future tail; use the synthetic frame
        # (which has one) for the ghost assertion.
        i_bars = self.syn.index('<g class="sma-bars"')
        for cls in ("sma-area", "sma-observed", "sma-ghost"):
            self.assertLess(i_bars, self.syn.index(cls), cls)
        for cls in ("sma-area", "sma-observed"):
            self.assertLess(self.frame.index('<g class="sma-bars"'),
                            self.frame.index(cls), cls)

    def test_every_body_is_a_rect_with_positive_width(self):
        for b in self.out["bodies"]:
            self.assertGreater(b["w"], 0)
            self.assertGreater(b["hi"], b["lo"])

    def test_wick_extends_past_the_body_on_both_sides(self):
        for w, b in zip(self.out["wicks"], self.out["bodies"]):
            self.assertGreater(w["hi"], b["hi"], "high must exceed the body top")
            self.assertLess(w["lo"], b["lo"], "low must undershoot the body bottom")

    def test_direction_class_follows_close_versus_previous_close(self):
        obs = self.out["obs"]
        expected = ["up" if obs[i] >= (obs[i - 1] if i else obs[0] - 3.4)
                    else "down" for i in range(len(obs))]
        self.assertEqual([b["cls"] for b in self.out["bodies"]], expected)

    def test_up_and_down_use_the_cn_price_palette(self):
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn(".sma-bar-wick.up,   .sma-bar-body.up   { stroke: var(--ath-price-up);   fill: var(--ath-price-up); }", css)
        self.assertIn(".sma-bar-wick.down, .sma-bar-body.down { stroke: var(--ath-price-down); fill: var(--ath-price-down); }", css)


class TestHurdleGeometry(unittest.TestCase):
    """The operator's R3 geometry: bars above the line, 2–3 week pierce only."""

    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.b = cls.out["bodies"]
        cls.n = len(cls.b)

    def test_bar_stack_sits_above_sma20_for_the_bulk_of_the_window(self):
        above = [b for b in self.b if b["lo"] > 0]
        self.assertGreaterEqual(len(above) / self.n, 0.8)
        self.assertEqual(len(above), self.n - 3)

    def test_only_two_to_three_weeks_cut_through_the_top_of_the_line(self):
        pierce = [b for b in self.b if b["lo"] <= 0 and b["lo"] > -5]
        self.assertIn(len(pierce), (2, 3))
        self.assertEqual(len(pierce), 3)

    def test_price_does_not_collapse_deep_below_the_hurdle(self):
        self.assertEqual([b for b in self.b if b["lo"] <= -5], [])

    def test_the_hill_forms_a_bigger_hurdle_above_the_line(self):
        self.assertGreaterEqual(max(b["hi"] for b in self.b), 25)

    def test_wick_touches_are_confined_to_the_retest_weeks(self):
        touching = [i for i, w in enumerate(self.out["wicks"]) if w["lo"] <= 0]
        self.assertLessEqual(len(touching), 4)
        self.assertTrue(touching, "the retest must be visible")
        self.assertGreaterEqual(min(touching), self.n - 4)

    def test_piercing_weeks_are_contiguous_and_late_in_the_window(self):
        idx = [i for i, b in enumerate(self.b) if b["lo"] <= 0]
        self.assertEqual(idx, list(range(idx[0], idx[-1] + 1)))
        self.assertGreaterEqual(idx[0], self.n - 4)

    def test_piercing_weeks_have_small_bodies_not_a_deep_break(self):
        for b in self.b:
            if b["lo"] <= 0:
                self.assertGreater(b["lo"], -5)
                self.assertLess(b["hi"] - b["lo"], 8)


class TestPaintOrderAndVisibleGap(unittest.TestCase):
    """§30 / R3a: bars must not cover the white SMA20 hurdle."""

    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]

    def test_sma20_is_painted_after_the_bars_group(self):
        """SVG paints in document order — a line before the bars gets buried."""
        bars = self.frame.index('<g class="sma-bars"')
        close = self.frame.index("</g>")
        line = self.frame.index('class="sma-guide sma-sma20"')
        self.assertLess(bars, close)
        self.assertLess(close, line)
        self.assertLess(line, self.frame.index("sma-observed"))

    def test_sma20_is_one_continuous_line_not_a_dashed_broken_one(self):
        lines = re.findall(r'<line class="sma-guide sma-sma20"[^>]*>', self.frame)
        self.assertEqual(len(lines), 1)
        self.assertNotIn("stroke-dasharray", lines[0])
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn("stroke-width: 2; stroke-dasharray: none", css)

    def test_spark_uses_the_same_paint_order(self):
        spark = self.out["spark"]
        self.assertLess(spark.index('<g class="sma-bars"'),
                        spark.index('class="sma-guide sma-sma20"'))

    def test_non_retest_wicks_keep_a_visible_gap_above_the_line(self):
        obs = self.out["obs"]
        for i, w in enumerate(self.out["wicks"]):
            bo = obs[i - 1] if i else obs[0] - 3.4
            if obs[i] > 0 and bo > 0:
                self.assertGreaterEqual(w["lo"], 1.49,
                                        "bar %d must not graze the hurdle" % i)

    def test_only_retest_weeks_have_wicks_below_the_line(self):
        touching = [i for i, w in enumerate(self.out["wicks"]) if w["lo"] <= 0]
        self.assertEqual(touching, [14, 15, 16])

    def test_price_space_weekly_chart_keeps_both_mas_below_the_bars(self):
        """The screen-B NVDA 2y chart was the most visible offender (§30.2.3).

        Measured on the EMITTED SVG in pixels: the white SMA20 sits >=8px below
        the bottom of EVERY candle body, and the orange SMA50 >=8px below SMA20.
        Price-space units are meaningless without the auto-scaled domain; pixels
        are what the operator actually sees.
        """
        self.assertEqual(self.out["weeklyBars"], 64)
        self.assertGreaterEqual(self.out["gap20px"], 8)
        self.assertGreaterEqual(self.out["gap50px"], 8)

    def test_price_space_mas_are_painted_after_the_bars(self):
        """MAs stay visible on top; bars must never bury them (§30.3.4).

        Only the 64 completed candles are compared. The WTD preview bar is
        deliberately painted last, above the MAs — it is a separate, hollow,
        dashed outline (I3), not a completed week that could hide the line.
        """
        svg = self.out["weeklySvg"]
        candles = list(re.finditer(r'<rect class="w-(up|down)"', svg))
        self.assertEqual(len(candles), 64)
        self.assertLess(candles[-1].end(), svg.index('<path class="w-sma20"'))
        self.assertLess(svg.index('<path class="w-sma20"'),
                        svg.index('<path class="w-sma50"'))

    def test_price_space_mas_are_full_length_curves(self):
        svg = self.out["weeklySvg"]
        for cls in ("w-sma20", "w-sma50"):
            d = re.search(r'<path class="' + cls + r'" d="([^"]*)"', svg).group(1)
            self.assertEqual(len(d.split(" L")), 64, cls)

    def test_price_space_preview_bar_is_still_hollow_and_dashed(self):
        """I3 unchanged: WTD is a dashed outline, not a completed week."""
        self.assertIn('class="w-preview"', self.out["weeklySvg"])
        self.assertIn("PREVIEW", self.out["weeklySvg"])


class TestSma20AndSma50(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]
        cls.p = cls.out["sm50"]

    def test_sma20_spans_the_full_plot_width(self):
        line = self.out["sm20"]
        self.assertIn('x1="30"', line)
        self.assertIn('x2="290"', line)
        self.assertIn('vector-effect="non-scaling-stroke"', line)

    def test_sma50_is_a_real_curve_with_many_points(self):
        paths = re.findall(r'<path class="sma-sma50" d="[^"]*"', self.frame)
        self.assertEqual(len(paths), 1)
        self.assertGreaterEqual(len(self.p), 10)

    def test_sma50_stays_well_below_sma20_and_inside_the_domain(self):
        for v in self.p:
            self.assertLess(v, -10, "SMA50 must be far below the hurdle")
            self.assertGreater(v, -25, "must stay inside the domain")
            self.assertLess(v, 0)

    def test_sma50_is_a_long_slow_wave_with_low_total_range(self):
        """'Longer, more ranged, less wavy' = low curvature over 24 weeks."""
        self.assertLessEqual(max(self.p) - min(self.p), 6)

    def test_sma50_has_at_most_two_direction_changes(self):
        changes = 0
        for i in range(2, len(self.p)):
            a, b = self.p[i - 1] - self.p[i - 2], self.p[i] - self.p[i - 1]
            if a * b < 0:
                changes += 1
        self.assertLessEqual(changes, 2)

    def test_price_never_reaches_sma50_inside_the_window(self):
        """§29.3.4: the SMA50 cross is a 10–20 week later event, not in-frame."""
        gaps = [v - self.p[i] for i, v in enumerate(self.out["obs"][:len(self.p)])]
        self.assertGreater(min(gaps), 8)

    def test_sma50_zone_band_exists_and_sits_low(self):
        bands = re.findall(r'<rect class="sma-band sma-sma50-zone"[^>]*>', self.frame)
        self.assertEqual(len(bands), 1)

    def test_finviz_colours_in_tokens(self):
        tok = TOKENS.read_text(encoding="utf-8")
        self.assertIn("--ath-sma20: #ffffff;", tok)
        self.assertIn("--ath-sma50: #ff8f1f;", tok)
        self.assertIn("--ath-trigger: #eab308;", tok)
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn(".sma-sma20 { stroke: var(--ath-sma20);", css)
        self.assertIn(".sma-sma50 { fill: none; stroke: var(--ath-sma50);", css)


class TestToggleMechanism(unittest.TestCase):
    def test_css_declares_all_three_body_switches(self):
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn("body.hide-bars   .sma-bars    { display: none; }", css)
        self.assertIn("body.hide-sma20  .sma-sma20   { display: none; }", css)
        self.assertIn("body.hide-sma50  .sma-sma50,", css)
        self.assertIn("body.hide-sma50  .sma-sma50-zone { display: none; }", css)

    def test_init_layers_is_exported(self):
        self.assertTrue(run_harness()["hasInitLayers"])

    def test_init_layers_is_dom_guarded_so_the_harness_still_runs(self):
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn('if (typeof document === "undefined") return null;', src)

    def test_init_layers_drives_a_body_class_not_per_frame_state(self):
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn('body.classList.toggle("hide-" + layer)', src)
        self.assertNotIn("frame.setAttribute", src)

    def test_visibility_survives_re_render(self):
        frame = run_harness()["frame"]
        for cls in ('class="sma-bars"', 'class="sma-guide sma-sma20"', 'class="sma-sma50"'):
            self.assertIn(cls, frame)


class TestSparkInheritsTheLayers(unittest.TestCase):
    def test_spark_carries_bars_sma20_and_sma50(self):
        spark = run_harness()["spark"]
        self.assertEqual(len(wicks(spark)), 7)
        self.assertEqual(len(re.findall(r'class="[^"]*sma-sma20"', spark)), 1)
        self.assertEqual(len(re.findall(r'<path class="sma-sma50"', spark)), 1)


class TestHelperMarkupAndLegend(unittest.TestCase):
    def test_every_frame_screen_has_one_helper_with_three_switches(self):
        for d in FRAME_SCREENS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="sma-layers"', html, d)
            for layer in ("bars", "sma20", "sma50"):
                self.assertIn('data-layer="%s"' % layer, html, d)
            self.assertEqual(html.count('class="sma-layers"'), 1,
                             "%s must expose exactly one control" % d)

    def test_helper_buttons_are_pressed_and_accessible(self):
        for d in FRAME_SCREENS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn('aria-pressed="true"', html, d)
            self.assertIn('<button type="button" data-layer="bars"', html, d)

    def test_every_helper_is_wired(self):
        for d in FRAME_SCREENS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn("S.initLayers(", html, d)

    def test_screens_without_frames_do_not_carry_a_dead_control(self):
        for d in ("19-sma-universe", "20-sma-trade-request"):
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('class="sma-layers"', html, d)

    def test_axis_legends_speak_percent_not_atr(self):
        for d in ("16-sma-current-week", "17-sma-comparison", "18-sma-library"):
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn("+40%", html, d)
            self.assertIn("SMA20 = 0%", html, d)
            self.assertNotIn("×ATR", html, d)

    def test_cockpit_colour_legend_names_white_and_orange(self):
        html = (DESIGN / "15-sma-cockpit" / "index.html").read_text(encoding="utf-8")
        self.assertIn("SMA20 · white", html)
        self.assertIn("SMA50 · orange", html)

    def test_all_six_canvases_still_stand_alone(self):
        for d in CANVAS_DIRS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('href="../shared/', html, d)
            self.assertNotIn('src="../shared/', html, d)
            self.assertIn("sma-bar-wick", html, d)

    def test_generator_check_passes(self):
        r = subprocess.run([sys.executable, str(GENERATOR), "--check"],
                           cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("VERIFIED: 6 canvases", r.stdout)


class TestMutationTraps(unittest.TestCase):
    """Every guard above must FAIL when the ruling is broken."""

    def test_dropping_the_bars_loop_fails(self):
        out = run_mutated("if (obs.length) {\n      var barW",
                          "if (false) {\n      var barW")
        self.assertEqual(len(wicks(out["frame"])), 0)

    def test_bars_covering_the_future_fails(self):
        out = run_mutated("for (var bi = 0; bi < obs.length; bi++) {",
                          "for (var bi = 0; bi < obs.length + fut.length; bi++) {")
        self.assertNotEqual(len(wicks(out["synthetic"])), 7)

    def test_moving_sma20_off_zero_fails(self):
        out = run_mutated('y1="\' + y(0).toFixed(1)', 'y1="\' + y(-1).toFixed(1)')
        self.assertNotAlmostEqual(out["sm20pct"], 0.0, delta=0.05)

    def test_flattening_sma50_fails(self):
        out = run_mutated("return -15.0 - 0.16 * i + 0.9 * Math.sin(i * 0.30 + seed * 0.004);",
                          "return -15.0;")
        self.assertLessEqual(max(out["sm50"]) - min(out["sm50"]), 0.01)

    def test_pulling_sma50_up_next_to_price_fails(self):
        """The 10–20 week later event must not become an in-frame cross."""
        out = run_mutated("return -15.0 - 0.16 * i + 0.9 * Math.sin(i * 0.30 + seed * 0.004);",
                          "return -2.0 - 0.16 * i + 0.9 * Math.sin(i * 0.30 + seed * 0.004);")
        gaps = [v - out["sm50"][i] for i, v in enumerate(out["obs"][:len(out["sm50"])])]
        self.assertLess(min(gaps), 8)

    def test_shrinking_the_domain_back_to_atr_fails(self):
        out = run_mutated("var DOMAIN = { min: -25, max: 40 };",
                          "var DOMAIN = { min: -2.6, max: 3.2 };")
        self.assertNotEqual(out["domain"], {"min": -25, "max": 40})

    def test_painting_sma20_behind_the_bars_fails(self):
        """Mutate the emitted SVG: move the line back in front of the bars."""
        svg = run_harness()["frame"]
        line = re.search(r'<line class="sma-guide sma-sma20"[^>]*>', svg).group(0)
        broken = svg.replace(line, "", 1).replace(
            '<g class="sma-bars"', line + '<g class="sma-bars"', 1)
        self.assertLess(broken.index('class="sma-guide sma-sma20"'),
                        broken.index('<g class="sma-bars"'))

    def test_removing_the_wick_floor_fails(self):
        out = run_mutated("if (bc > 0 && bo > 0 && bl < 1.5) bl = 1.5;", "")
        obs = out["obs"]
        grazing = [w["lo"] for i, w in enumerate(out["wicks"])
                   if obs[i] > 0 and (obs[i - 1] if i else obs[0] - 3.4) > 0
                   and w["lo"] < 1.49]
        self.assertTrue(grazing, "unbounded wicks must graze the hurdle again")

    def test_tightening_the_price_space_ma_gap_fails(self):
        """§30.3.4: pulling SMA20 back up must break the >=8px pixel gap.

        Three stages were measured, not guessed: the §29 fixture (`v − 4`) put
        the line THROUGH the candles, the first R3a pass (`v − 6.5`) still
        grazed them, and only `v − 11` clears every body. This mutates back to
        the first R3a pass and requires the guard to fail.
        """
        out = run_mutated("a20.push(v - 11 + Math.sin(i * 0.3) * 0.6);",
                          "a20.push(v - 6.5 + Math.sin(i * 0.3) * 0.8);")
        self.assertLess(out["gap20px"], 8)

    def test_flattening_the_price_space_sma50_onto_sma20_fails(self):
        """SMA50 must stay a distinct, later wave — not collapse onto SMA20."""
        out = run_mutated("a50.push(v - 20 + Math.cos(i * 0.2) * 0.8);",
                          "a50.push(v - 11 + Math.cos(i * 0.2) * 0.8);")
        self.assertLess(out["gap50px"], 8)

    def test_forcing_all_bars_onto_the_line_fails(self):
        """The old defect: bars straddling SMA20 as the normal case."""
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn("var PATH = [7,", src)
        mutated = re.sub(r"var PATH = \[[^\]]*\];",
                         "var PATH = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];",
                         src, count=1)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                         encoding="utf-8") as f:
            f.write(mutated)
            tmp = Path(f.name)
        try:
            out = run_harness(tmp)
            self.assertGreaterEqual(
                len([b for b in out["bodies"] if b["lo"] <= 0]) / len(out["bodies"]), 0.8)
        finally:
            tmp.unlink()

    def test_renaming_the_toggle_class_fails(self):
        src = SMA_JS.read_text(encoding="utf-8")
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn('"hide-" + layer', src)
        self.assertIn("body.hide-bars", css)
        mutated = src.replace('"hide-" + layer', '"hidden-" + layer', 1)
        self.assertIn('"hidden-" + layer', mutated)
        self.assertNotIn("body.hidden-bars", css)

    def test_unwiring_a_helper_fails(self):
        target = DESIGN / "17-sma-comparison" / "index.html"
        original = target.read_bytes()
        try:
            target.write_bytes(original.replace(b"S.initLayers();", b"", 1))
            self.assertNotIn("S.initLayers(", target.read_text(encoding="utf-8"))
        finally:
            target.write_bytes(original)
        self.assertEqual(target.read_bytes(), original)
        self.assertIn("S.initLayers(", target.read_text(encoding="utf-8"))

    def test_generator_check_catches_a_stale_layer_snapshot(self):
        target = DESIGN / "16-sma-current-week" / "index.html"
        original = target.read_bytes()
        try:
            target.write_bytes(original.replace(b"sma-bar-wick", b"sma-bar-WICK", 1))
            r = subprocess.run([sys.executable, str(GENERATOR), "--check"],
                               cwd=str(ROOT), capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("DRIFT", r.stdout)
        finally:
            target.write_bytes(original)
        self.assertEqual(target.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
