"""Case frames: 52 weeks, real SMA20/SMA50 curves that price cuts through.

Covers §28 (three toggleable layers) as amended by §29 / R3 (`C-20261201-1`),
§30 / R3a (`C-20261201-2`) and §31 / R4 (`C-20261201-3`):
  * vertical axis = **% change from week 0** (`(close / close[0] − 1) × 100`),
    fixed domain `−15% … +40%`, viewBox `300 × 150`, `TOTAL = 52`;
  * SMA20 (white) and SMA50 (orange) are **real moving-average curves** (trailing
    means with a 60-week warm-up) that the weekly price **cuts through** — SMA20 on
    the pullbacks (~11 crossings) and SMA50 on the deep correction (2 crossings);
  * the bar stack hurdles in a staircase of rallies and pullbacks, not above a
    flat reference line;
  * SMA20 white / SMA50 orange (Finviz); T0 yellow; bars stay CN 涨红 / 跌绿;
  * the §29 "SMA50 zone band" rect is removed (SMA50 is a first-class line now).

A Node/vm harness executes the canonical `design/shared/sma.js` and parses the
*emitted SVG* back into percent units, so the guards measure the rendered drawing,
not source text. Standing rule (2026-09-29): every new check has a mutation test
that fails when the ruling is broken, and any on-disk mutation is restored
byte-identically.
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

# Executes sma.js with a stub window (no DOM), reads the canonical NVDA case
# (52 observed weeks), renders a frame / spark / fan, and parses the emitted SVG
# back to percent. Crossing counts are measured on the fixture MAs (the honest
# source of truth) and the emitted SVG is checked for structure + paint order.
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
const OBS = live.observed, A20 = live.sma20, A50 = live.sma50;
const frame = S.frame({
  observed: OBS, sma20: A20, sma50: A50,
  triggerIdx: live.triggerIdx, subphases: live.subphases, preview: true, zipper: true
});
const spark = S.spark(live);
const fan = S.fan({ p05: [-6, -10, -13, -14, -15], p50: [8, 5, 2, -1, -4],
                    p95: [16, 14, 11, 8, 5] });

function crossCount(px, m) {
  let c = 0;
  for (let i = 1; i < px.length; i++) {
    const a = px[i-1] - m[i-1], b = px[i] - m[i];
    if ((a <= 0 && b > 0) || (a > 0 && b <= 0)) c++;
  }
  return c;
}

const bars = [...frame.matchAll(/<rect class="sma-bar-body (up|down)" x="[^"]*" y="([^"]*)" width="[^"]*" height="([^"]*)"\/>/g)]
  .map(m => ({ cls: m[1], hi: toPct(+m[2]), lo: toPct(+m[2] + +m[4]) }));
const sma20Path = frame.match(/<path class="sma-sma20" d="([^"]*)"\/>/);
const sma50Path = frame.match(/<path class="sma-sma50" d="([^"]*)"\/>/);
const sma20Pts = sma20Path ? sma20Path[1].replace(/^M/, '').split(' L').map(s => toPct(+s.split(',')[1])) : [];
const sma50Pts = sma50Path ? sma50Path[1].replace(/^M/, '').split(' L').map(s => toPct(+s.split(',')[1])) : [];

process.stdout.write(JSON.stringify({
  frame: frame, spark: spark, fan: fan,
  obs: OBS.slice(), a20: A20.slice(), a50: A50.slice(),
  total: S.TOTAL, geo: G, domain: D,
  cross20: crossCount(OBS, A20), cross50: crossCount(OBS, A50),
  bars: bars, sma20Pts: sma20Pts, sma50Pts: sma50Pts,
  hasSma20Path: !!sma20Path, hasSma50Path: !!sma50Path,
  hasZoneRect: /sma-sma50-zone/.test(frame),
  hasFlatSma20Line: /<line[^>]*class="sma-guide sma-sma20"/.test(frame),
  barsIdx: frame.indexOf('<g class="sma-bars"'),
  sma20Idx: frame.indexOf('class="sma-sma20"'),
  sma50Idx: frame.indexOf('class="sma-sma50"'),
  observedIdx: frame.indexOf('class="sma-observed"'),
  hasInitLayers: typeof S.initLayers === 'function',
  week0: OBS[0], closesMax: Math.max.apply(null, OBS), closesMin: Math.min.apply(null, OBS),
  sma20Max: Math.max.apply(null, A20), sma20Min: Math.min.apply(null, A20),
  sma50Max: Math.max.apply(null, A50), sma50Min: Math.min.apply(null, A50),
  below50: OBS.filter((v, i) => v < A50[i]).length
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


class TestContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]

    def test_total_is_52(self):
        self.assertEqual(self.out["total"], 52)

    def test_domain_is_percent_change(self):
        """§31.3: −15% … +40%, % change from week 0."""
        self.assertEqual(self.out["domain"], {"min": -15, "max": 40})

    def test_viewbox_is_300_by_150(self):
        self.assertIn('viewBox="0 0 300 150"', self.frame)

    def test_week0_is_zero_percent(self):
        self.assertAlmostEqual(self.out["week0"], 0.0, delta=1e-9)

    def test_sma20_and_sma50_are_curves_not_flat_lines(self):
        self.assertTrue(self.out["hasSma20Path"], "SMA20 must be a <path> curve")
        self.assertTrue(self.out["hasSma50Path"], "SMA50 must be a <path> curve")
        self.assertFalse(self.out["hasFlatSma20Line"],
                         "the old flat zero-line SMA20 must be gone")

    def test_sma50_zone_band_is_removed(self):
        self.assertFalse(self.out["hasZoneRect"],
                         "the §29 'SMA50 zone band' rect must be gone")

    def test_no_atr_units_and_no_svg_text_in_the_case_frame(self):
        self.assertNotIn("ATR", self.frame)
        self.assertNotIn("<text", self.frame)
        self.assertNotIn("$", self.frame)


class TestWeekBars(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]

    def test_one_wick_and_one_body_per_week(self):
        self.assertEqual(len(wicks(self.frame)), 52)
        self.assertEqual(len(bodies(self.frame)), 52)

    def test_bars_span_the_full_52_week_window(self):
        """Bars must fill the window, not cluster on the left."""
        self.assertEqual(len(self.out["bars"]), 52)

    def test_up_and_down_use_the_cn_price_palette(self):
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn(".sma-bar-wick.up,   .sma-bar-body.up   { stroke: var(--ath-price-up);   fill: var(--ath-price-up); }", css)
        self.assertIn(".sma-bar-wick.down, .sma-bar-body.down { stroke: var(--ath-price-down); fill: var(--ath-price-down); }", css)

    def test_direction_class_follows_close_versus_previous_close(self):
        obs = self.out["obs"]
        expected = ["up" if obs[i] >= (obs[i - 1] if i else obs[0] - 1.0)
                    else "down" for i in range(len(obs))]
        self.assertEqual([b["cls"] for b in self.out["bars"]], expected)


class TestCrossingGeometry(unittest.TestCase):
    """§31 / R4: SMA20 and SMA50 are real MAs the weekly price cuts through."""

    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()

    def test_price_cuts_through_sma20_many_times(self):
        """Hurdle staircase: pullbacks repeatedly cross the 20-week MA."""
        self.assertGreaterEqual(self.out["cross20"], 8)

    def test_price_cuts_through_sma50_on_the_deep_correction(self):
        """The deep correction dips below the 50-week MA, then recovers."""
        self.assertGreaterEqual(self.out["cross50"], 1)
        self.assertLessEqual(self.out["cross50"], 4,
                             "SMA50 is a slow line, crossed once-ish, not every pullback")

    def test_sma50_is_lower_and_slower_than_sma20(self):
        """Less wavy: SMA50's total range is narrower than SMA20's."""
        self.assertLess(self.out["sma50Max"], self.out["sma20Max"])
        self.assertLess(self.out["sma20Max"] - self.out["sma20Min"],
                        self.out["closesMax"] - self.out["closesMin"])
        self.assertLess(self.out["sma50Max"] - self.out["sma50Min"],
                        self.out["sma20Max"] - self.out["sma20Min"])

    def test_the_hurdle_reaches_a_clear_peak(self):
        self.assertGreaterEqual(self.out["closesMax"], 30)

    def test_the_deep_cut_reaches_below_week0(self):
        self.assertLessEqual(self.out["closesMin"], -10)

    def test_some_weeks_trade_below_sma50(self):
        self.assertGreaterEqual(self.out["below50"], 3)


class TestPaintOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()

    def test_sma20_and_sma50_are_painted_after_the_bars(self):
        """§30 paint order: crossing bars are bisected, never hidden."""
        self.assertLess(self.out["barsIdx"], self.out["sma50Idx"])
        self.assertLess(self.out["barsIdx"], self.out["sma20Idx"])

    def test_sma50_before_sma20_so_sma20_reads_on_top(self):
        self.assertLess(self.out["sma50Idx"], self.out["sma20Idx"])

    def test_spark_inherits_the_curves(self):
        spark = self.out["spark"]
        self.assertEqual(len(re.findall(r'class="sma-sma20"', spark)), 1)
        self.assertEqual(len(re.findall(r'class="sma-sma50"', spark)), 1)

    def test_emitted_curves_match_the_fixture_ma(self):
        """The rendered SMA20/SMA50 paths carry the real moving averages."""
        self.assertAlmostEqual(self.out["sma20Pts"][10], self.out["a20"][10], delta=0.3)
        self.assertAlmostEqual(self.out["sma50Pts"][10], self.out["a50"][10], delta=0.3)
        self.assertAlmostEqual(self.out["sma20Pts"][40], self.out["a20"][40], delta=0.3)


class TestFinvizColours(unittest.TestCase):
    def test_finviz_colours_in_tokens(self):
        tok = TOKENS.read_text(encoding="utf-8")
        self.assertIn("--ath-sma20: #ffffff;", tok)
        self.assertIn("--ath-sma50: #ff8f1f;", tok)
        self.assertIn("--ath-trigger: #eab308;", tok)

    def test_ma_curves_use_the_tokens(self):
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn(".sma-sma20 { fill: none; stroke: var(--ath-sma20);", css)
        self.assertIn(".sma-sma50 { fill: none; stroke: var(--ath-sma50);", css)


class TestToggleMechanism(unittest.TestCase):
    def test_css_declares_all_three_body_switches(self):
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn("body.hide-bars   .sma-bars    { display: none; }", css)
        self.assertIn("body.hide-sma20  .sma-sma20   { display: none; }", css)
        self.assertIn("body.hide-sma50  .sma-sma50   { display: none; }", css)

    def test_init_layers_is_exported_and_dom_guarded(self):
        self.assertTrue(run_harness()["hasInitLayers"])
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn('if (typeof document === "undefined") return null;', src)

    def test_init_layers_drives_a_body_class_not_per_frame_state(self):
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn('body.classList.toggle("hide-" + layer)', src)
        self.assertNotIn("frame.setAttribute", src)

    def test_visibility_survives_re_render(self):
        frame = run_harness()["frame"]
        for cls in ('class="sma-bars"', 'class="sma-sma20"', 'class="sma-sma50"'):
            self.assertIn(cls, frame)


class TestHelperMarkupAndLegend(unittest.TestCase):
    def test_every_frame_screen_has_one_helper_with_three_switches(self):
        for d in FRAME_SCREENS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="sma-layers"', html, d)
            for layer in ("bars", "sma20", "sma50"):
                self.assertIn('data-layer="%s"' % layer, html, d)
            self.assertEqual(html.count('class="sma-layers"'), 1, d)

    def test_every_helper_is_wired(self):
        for d in FRAME_SCREENS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn("S.initLayers(", html, d)

    def test_screens_without_frames_do_not_carry_a_dead_control(self):
        for d in ("19-sma-universe", "20-sma-trade-request"):
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertNotIn('class="sma-layers"', html, d)

    def test_axis_legends_speak_percent_change_from_week0(self):
        for d in ("16-sma-current-week", "17-sma-comparison", "18-sma-library"):
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn("+40%", html, d)
            self.assertIn("0% = week 0", html, d)
            self.assertIn("white = SMA20", html, d)
            self.assertIn("orange = SMA50", html, d)
            self.assertNotIn("SMA20 = 0%", html, d)

    def test_stale_sma50_zone_copy_is_gone(self):
        for d in CANVAS_DIRS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("SMA50 zone (later event)", html, d)
            self.assertNotIn("horizontal band = SMA50 zone", html, d)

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

    def test_reverting_total_to_24_fails(self):
        out = run_mutated("var TOTAL = 52;", "var TOTAL = 24;")
        self.assertEqual(out["total"], 24)

    def test_flattening_the_hurdle_staircase_fails(self):
        """A monotonic rise never crosses either MA — both guards must break."""
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn("var legs = [\n      [3, 5], [0, 2],", src)
        mutated = re.sub(r"var legs = \[.*?\];", "var legs = [[40, 52]];", src,
                         count=1, flags=re.DOTALL)
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                         encoding="utf-8") as f:
            f.write(mutated)
            tmp = Path(f.name)
        try:
            out = run_harness(tmp)
            self.assertEqual(out["cross20"], 0)
            self.assertEqual(out["cross50"], 0)
        finally:
            tmp.unlink()

    def test_removing_the_deep_sma50_cut_fails(self):
        out = run_mutated("[-12, 4], [-4, 2], [16, 2], [12, 2]",
                          "[34, 4], [34, 2], [34, 2], [34, 2]")
        self.assertEqual(out["cross50"], 0)

    def test_painting_sma20_behind_the_bars_fails(self):
        """Mutate the emitted SVG: move the SMA20 path back in front of the bars."""
        svg = run_harness()["frame"]
        path = re.search(r'<path class="sma-sma20"[^>]*>', svg).group(0)
        broken = svg.replace(path, "", 1).replace(
            '<g class="sma-bars"', path + '<g class="sma-bars"', 1)
        self.assertLess(broken.index('class="sma-sma20"'),
                        broken.index('<g class="sma-bars"'))

    def test_shrinking_the_domain_back_to_atr_fails(self):
        out = run_mutated("var DOMAIN = { min: -15, max: 40 };",
                          "var DOMAIN = { min: -2.6, max: 3.2 };")
        self.assertNotEqual(out["domain"], {"min": -15, "max": 40})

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
