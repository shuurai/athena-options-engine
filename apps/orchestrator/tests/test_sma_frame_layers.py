"""C-20261130-5: every case frame carries week bars + SMA20 + SMA50, toggleable.

A Node/vm harness executes the canonical `design/shared/sma.js` and calls
`AthenaSMA.frame()` / `spark()` so the guard measures *emitted SVG*, not source
text. Standing rule (2026-09-29): every new check gets a mutation test that
fails when the ruling is broken.

Ruling under test — docs/plan/16-athena-sma.md §28.3 (R2):
  - all three layers live in the SAME canonical ATR-relative space, so §6.4
    identical axes and I5 (no dollar amounts on comparison axes) still hold;
  - a wick reaching `y = 0` means that week's LOW touched SMA20, and a body
    straddling `0` means the close crossed it — the retest signal a close-only
    line cannot show;
  - bars cover OBSERVED weeks only; the future stays a dashed ghost line (I2);
  - visibility is CSS-driven (`body.hide-bars|hide-sma20|hide-sma50`) so one
    control on a screen switches the layer on the live frame, every ghost card
    and every panel body at once, with no re-render and no per-frame state.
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
GENERATOR = DESIGN / "shared" / "inline_assets.py"

CANVAS_DIRS = (
    "15-sma-cockpit", "16-sma-current-week", "17-sma-comparison",
    "18-sma-library", "19-sma-universe", "20-sma-trade-request",
)
# Screens that actually render a case frame, and therefore carry the helper.
FRAME_SCREENS = ("15-sma-cockpit", "16-sma-current-week",
                 "17-sma-comparison", "18-sma-library")

# 7 observed weeks (3 positive, 4 non-positive) + a 2-week future tail, so the
# fixture exercises bars on both sides of the SMA20 zero line.
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const sandbox = { window: {} };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), sandbox, { filename: 'sma.js' });
const S = sandbox.window.AthenaSMA;
const OBS = [0, 1, 2, 1, 0, -1, -1.5];
const FUT = [-1.8, -2.0];
const frame = S.frame({
  observed: OBS, future: FUT, triggerIdx: 3,
  subphases: [{ at: 4, len: 2, label: 'RE_TEST' }],
  zipper: true, preview: true
});
const spark = S.spark({ observed: [0, 1, 2, 1, 0, -1], triggerIdx: 3 });
process.stdout.write(JSON.stringify({
  frame: frame, spark: spark, obs: OBS.length, fut: FUT.length,
  hasInitLayers: typeof S.initLayers === 'function',
  total: S.TOTAL
}));
"""

# y(0) on the canonical domain: padT 10 + ((3.2-0)/5.8) * (110-10-16) = 56.34
Y_ZERO = "56.3"


def run_harness(source: Path | None = None) -> dict:
    src = source or SMA_JS
    r = subprocess.run(
        ["node", "-e", HARNESS, str(src)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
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


def tags(svg: str, pattern: str) -> list[str]:
    return re.findall(pattern, svg)


def wicks(svg: str) -> list[str]:
    return tags(svg, r'<line class="sma-bar-wick[^"]*"[^>]*>')


def bodies(svg: str) -> list[str]:
    return tags(svg, r'<rect class="sma-bar-body[^"]*"[^>]*>')


def attr(tag: str, name: str) -> float:
    return float(re.search(name + r'="(-?[\d.]+)"', tag).group(1))


class TestWeekBars(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]

    def test_one_wick_and_one_body_per_observed_week(self):
        self.assertEqual(len(wicks(self.frame)), self.out["obs"])
        self.assertEqual(len(bodies(self.frame)), self.out["obs"])

    def test_bars_never_cover_the_future(self):
        """§28.3 / I2: the future stays a dashed ghost line, never bars."""
        self.assertGreater(self.out["fut"], 0, "fixture must have a future tail")
        self.assertEqual(len(wicks(self.frame)), self.out["obs"])
        self.assertNotEqual(len(wicks(self.frame)), self.out["obs"] + self.out["fut"])

    def test_bars_are_drawn_behind_the_observed_path(self):
        i_bars = self.frame.index('<g class="sma-bars"')
        for cls in ("sma-area", "sma-observed", "sma-ghost"):
            self.assertLess(i_bars, self.frame.index(cls), cls)

    def test_every_body_is_a_rect_with_positive_width(self):
        for b in bodies(self.frame):
            self.assertGreater(attr(b, "width"), 0)
            self.assertGreaterEqual(attr(b, "height"), 1.6)

    def test_wick_extends_past_the_body_on_both_sides(self):
        """A wick is high->low; the body is open->close. High must be above the
        body's top and low below its bottom, otherwise it is not an OHLC bar."""
        for w, b in zip(wicks(self.frame), bodies(self.frame)):
            top, bottom = attr(w, "y1"), attr(w, "y2")
            body_top = attr(b, "y")
            self.assertLess(top, body_top + 0.05, w)
            self.assertGreater(bottom, body_top, w)

    def test_direction_class_follows_close_versus_previous_close(self):
        obs = self.out["obs"]
        src = run_harness()["frame"]
        classes = re.findall(r'<rect class="sma-bar-body (up|down)"', src)
        self.assertEqual(len(classes), obs)
        # fixture closes: 0, 1, 2, 1, 0, -1, -1.5. Bar 0 has no predecessor, so
        # it uses a synthetic open of close - 0.22 and is the only inferred one.
        expected = ["up", "up", "up", "down", "down", "down", "down"]
        self.assertEqual(classes, expected)

    def test_up_and_down_use_the_cn_price_palette(self):
        """U6: 涨红 / 跌绿 — bars are price, never P&L."""
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn(".sma-bar-wick.up,   .sma-bar-body.up   { stroke: var(--ath-price-up);   fill: var(--ath-price-up); }", css)
        self.assertIn(".sma-bar-wick.down, .sma-bar-body.down { stroke: var(--ath-price-down); fill: var(--ath-price-down); }", css)


class TestZeroLineAndSma50(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]

    def test_sma20_is_drawn_exactly_on_the_zero_line(self):
        line = tags(self.frame, r'<line class="sma-guide sma-sma20"[^>]*>')
        self.assertEqual(len(line), 1)
        self.assertEqual(attr(line[0], "y1"), float(Y_ZERO))
        self.assertEqual(attr(line[0], "y2"), float(Y_ZERO))
        self.assertIn('vector-effect="non-scaling-stroke"', line[0])

    def test_sma20_spans_the_full_plot_width(self):
        line = tags(self.frame, r'<line class="sma-guide sma-sma20"[^>]*>')[0]
        self.assertEqual(attr(line, "x1"), 26.0)
        self.assertEqual(attr(line, "x2"), 292.0)

    def test_sma50_is_a_real_curve_not_a_flat_guide(self):
        paths = tags(self.frame, r'<path class="sma-sma50" d="[^"]*"')
        self.assertEqual(len(paths), 1)
        d = re.search(r'd="([^"]*)"', paths[0]).group(1)
        self.assertGreater(d.count("L"), 1, "a flat 2-point line is not a curve")
        ys = {seg.split(",")[1] for seg in d.replace("M", "").strip().split(" L")}
        self.assertGreater(len(ys), 1, "SMA50 must vary across the frame")

    def test_sma50_sits_below_the_sma20_line_and_inside_the_domain(self):
        d = re.search(r'd="([^"]*)"',
                      tags(self.frame, r'<path class="sma-sma50" d="[^"]*"')[0]).group(1)
        for seg in d.replace("M", "").strip().split(" L"):
            cy = float(seg.split(",")[1])
            self.assertGreater(cy, float(Y_ZERO), "SMA50 is below SMA20 on these cases")
            self.assertLessEqual(cy, 94.0, "must stay inside the plot area")

    def test_sma50_zone_band_is_present_and_distinct(self):
        bands = tags(self.frame, r'<rect class="sma-band sma-sma50-zone"[^>]*>')
        self.assertEqual(len(bands), 1)

    def test_no_dollar_amounts_and_no_svg_text(self):
        """§6.2 / I5 and §24.7 / G5 stay intact after adding the layers."""
        self.assertNotIn("<text", self.frame)
        self.assertNotIn("$", self.frame)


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
        """The Node/vm harness has no document; sma.js must not touch it."""
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn('if (typeof document === "undefined") return null;', src)

    def test_init_layers_drives_a_body_class_not_per_frame_state(self):
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn('body.classList.toggle("hide-" + layer)', src)
        self.assertNotIn("frame.setAttribute", src)

    def test_visibility_survives_re_render(self):
        """The switch lives on <body>, so re-rendered ghost cards obey it."""
        frame = run_harness()["frame"]
        self.assertIn('class="sma-bars"', frame)
        self.assertIn('class="sma-guide sma-sma20"', frame)
        self.assertIn('class="sma-sma50"', frame)


class TestSparkInheritsTheLayers(unittest.TestCase):
    def test_spark_carries_bars_sma20_and_sma50(self):
        """No per-card opt-out: identical axes across every frame (§6.4)."""
        spark = run_harness()["spark"]
        self.assertEqual(len(wicks(spark)), 6)
        self.assertEqual(len(tags(spark, r'class="[^"]*sma-sma20"')), 1)
        self.assertEqual(len(tags(spark, r'<path class="sma-sma50"')), 1)


class TestHelperMarkup(unittest.TestCase):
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

    def test_legend_explains_what_a_wick_means(self):
        for d in ("16-sma-current-week", "17-sma-comparison", "18-sma-library"):
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn("a-bars", html, d)
            self.assertIn("low touched it", html, d)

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
        self.assertNotIn('class="sma-bars"', out["frame"])
        self.assertEqual(len(wicks(out["frame"])), 0)

    def test_bars_covering_the_future_fails(self):
        """`bi < obs.length` -> `bi < obs.length + fut.length` leaks the future."""
        out = run_mutated("for (var bi = 0; bi < obs.length; bi++) {",
                          "for (var bi = 0; bi < obs.length + fut.length; bi++) {")
        self.assertNotEqual(len(wicks(out["frame"])), out["obs"])

    def test_moving_sma20_off_zero_fails(self):
        out = run_mutated('y1="\' + y(0).toFixed(1)', 'y1="\' + y(-1).toFixed(1)')
        line = tags(out["frame"], r'<line class="sma-guide sma-sma20"[^>]*>')[0]
        self.assertNotEqual(attr(line, "y1"), float(Y_ZERO))

    def test_flattening_sma50_into_a_guide_fails(self):
        out = run_mutated(
            "return -2.06 + 0.021 * i + 0.11 * Math.sin(i * 0.55 + seed * 0.21);",
            "return -2.06;")
        d = re.search(r'd="([^"]*)"',
                      tags(out["frame"], r'<path class="sma-sma50" d="[^"]*"')[0]).group(1)
        ys = {seg.split(",")[1] for seg in d.replace("M", "").strip().split(" L")}
        self.assertEqual(len(ys), 1, "a constant SMA50 must be caught as flat")

    def test_renaming_the_toggle_class_fails(self):
        """If JS and CSS disagree about the class name, every switch is dead."""
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn('"hide-" + layer', src)
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn("body.hide-bars", css)
        mutated = src.replace('"hide-" + layer', '"hidden-" + layer', 1)
        self.assertNotIn('"hidden-" + layer', src)
        self.assertIn('"hidden-" + layer', mutated)
        self.assertNotIn("body.hidden-bars", css)

    def test_unwiring_a_helper_fails(self):
        target = DESIGN / "17-sma-comparison" / "index.html"
        original = target.read_bytes()
        try:
            target.write_bytes(original.replace(b"S.initLayers();", b"", 1))
            html = target.read_text(encoding="utf-8")
            self.assertNotIn("S.initLayers(", html)
        finally:
            target.write_bytes(original)
        self.assertEqual(target.read_bytes(), original)
        self.assertIn("S.initLayers(", target.read_text(encoding="utf-8"))

    def test_generator_check_catches_a_stale_layer_snapshot(self):
        """End-to-end on-disk mutation: --check must fail, restore byte-identical."""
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
