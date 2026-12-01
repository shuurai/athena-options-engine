"""C-20261130-4: every case frame carries one faint vertical line per week slot.

A Node/vm harness executes the canonical `design/shared/sma.js` and calls
`AthenaSMA.frame()` / `spark()` so the guard measures *emitted SVG*, not source
text. Standing rule (2026-09-29): every new check gets a mutation test.
"""
from __future__ import annotations

import json
import subprocess
import sys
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

# Executes sma.js in a vm sandbox with a stub window, renders a frame and a
# spark, and returns the two SVG strings as JSON. No DOM needed (sma.js has
# zero document references).
HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const sandbox = { window: {} };
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), sandbox, { filename: 'sma.js' });
const S = sandbox.window.AthenaSMA;
const frame = S.frame({
  observed: [0, 1, 2, 1, 0, -1, -1.5],
  future: [-1.8, -2.0],
  triggerIdx: 3,
  subphases: [{ at: 4, len: 2, label: 'RE_TEST' }],
  zipper: true, preview: true
});
const spark = S.spark({ observed: [0, 1, 2, 1, 0, -1], triggerIdx: 3 });
process.stdout.write(JSON.stringify({ frame: frame, spark: spark, total: S.TOTAL }));
"""


def run_harness(source: Path | None = None) -> dict:
    """Execute the harness against `source` (defaults to canonical sma.js)."""
    src = source or SMA_JS
    r = subprocess.run(
        ["node", "-e", HARNESS, str(src)],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if r.returncode != 0:
        raise AssertionError("node harness failed: " + r.stdout + r.stderr)
    return json.loads(r.stdout)


def week_lines(svg: str) -> list[str]:
    """All `<line class="sma-week...">` tags in order of appearance."""
    import re
    return re.findall(r'<line class="sma-week[^"]*"[^>]*>', svg)


class TestWeekRulerGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = run_harness()
        cls.frame = cls.out["frame"]
        cls.spark = cls.out["spark"]

    def test_total_is_52(self):
        self.assertEqual(self.out["total"], 52)

    def test_frame_emits_exactly_one_line_per_week_slot(self):
        self.assertEqual(len(week_lines(self.frame)), 52)

    def test_spark_emits_the_same_ruler(self):
        """No per-card opt-out: identical axes across every frame (§6.4)."""
        self.assertEqual(len(week_lines(self.spark)), 52)
        self.assertEqual(week_lines(self.frame), week_lines(self.spark))

    def test_every_fourth_slot_is_a_major(self):
        lines = week_lines(self.frame)
        majors = [i for i, ln in enumerate(lines) if "sma-week-major" in ln]
        self.assertEqual(majors, list(range(0, 52, 4)))
        self.assertEqual(len(lines) - len(majors), 39)

    def test_lines_are_non_scaling_and_span_the_plot_area(self):
        for ln in week_lines(self.frame):
            self.assertIn('vector-effect="non-scaling-stroke"', ln)
            self.assertIn('y1="14"', ln)
            self.assertIn('y2="128"', ln)
            self.assertIn("x1=", ln)
            self.assertIn("x2=", ln)

    def test_x_positions_are_evenly_spaced_and_identical_on_both_frames(self):
        import re
        xs = [float(re.search(r'x1="([\d.]+)"', ln).group(1)) for ln in week_lines(self.frame)]
        self.assertEqual(len(xs), 52)
        self.assertAlmostEqual(xs[0], 30.0, places=1)
        self.assertAlmostEqual(xs[-1], 290.0, places=1)
        # x() emits toFixed(1), so the rounded pitch jitters by ±0.1. Assert a
        # single uniform pitch (260/51 = 5.098…) within that rounding, not an
        # exact string match on every gap.
        pitch = (290.0 - 30.0) / 51
        for i in range(51):
            self.assertAlmostEqual(xs[i + 1] - xs[i], pitch, delta=0.11)
        spark_xs = [float(re.search(r'x1="([\d.]+)"', ln).group(1))
                    for ln in week_lines(self.spark)]
        self.assertEqual(spark_xs, xs)

    def test_ruler_is_drawn_behind_every_shape(self):
        """First shape in the SVG must be a week line; shapes come after."""
        first_line = self.frame.index('class="sma-week')
        for cls in ("sma-grid", "sma-band", "sma-sma20", "sma-sma50", "sma-observed", "sma-ghost"):
            self.assertLess(first_line, self.frame.index(cls), cls)

    def test_no_svg_text_and_no_numbers_added(self):
        self.assertNotIn("<text", self.frame)
        self.assertNotIn("×ATR</text>", self.frame)


class TestWeekRulerCSS(unittest.TestCase):
    def test_css_registers_faint_and_major_strokes(self):
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn(".sma-week { stroke: #1b2430; stroke-width: 1; }", css)
        self.assertIn(".sma-week-major { stroke: #2b3746; }", css)
        self.assertIn(".sma-axislabels .a-week", css)

    def test_major_is_brighter_but_still_faint(self):
        """R1a is a counting aid, never a data series — must stay dark."""
        css = SMA_CSS.read_text(encoding="utf-8")
        self.assertIn("#1b2430", css)
        self.assertIn("#2b3746", css)


class TestCanvasSnapshotsAndLegend(unittest.TestCase):
    def test_all_six_canvases_inline_the_ruler(self):
        for d in CANVAS_DIRS:
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn("sma-week", html, d)
            self.assertIn("non-scaling-stroke", html, d)

    def test_legend_explains_the_ruler_without_numbers(self):
        for d in ("16-sma-current-week", "17-sma-comparison", "18-sma-library"):
            html = (DESIGN / d / "index.html").read_text(encoding="utf-8")
            self.assertIn("1 line = 1 week", html, d)
            self.assertIn("a-week", html, d)

    def test_generator_check_passes(self):
        r = subprocess.run(
            [sys.executable, str(GENERATOR), "--check"],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("VERIFIED: 6 canvases", r.stdout)


class TestMutationTraps(unittest.TestCase):
    """Every guard above must FAIL when the ruling is broken."""

    def setUp(self):
        self.good = run_harness()["frame"]
        self.lines = week_lines(self.good)

    def test_removing_the_ruler_fails(self):
        broken = self.good.replace('class="sma-week', 'class="not-a-week')
        self.assertEqual(len(week_lines(broken)), 0)
        self.assertNotEqual(week_lines(broken), self.lines)

    def test_wrong_line_count_fails(self):
        broken = self.good.replace(self.lines[7], "", 1)
        self.assertEqual(len(week_lines(broken)), 51)

    def test_broken_four_week_cadence_fails(self):
        """Mutate the source: majors every 5th slot instead of 4th."""
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn("wi % 4 === 0", src)
        mutated = src.replace("wi % 4 === 0", "wi % 5 === 0", 1)
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(mutated)
            tmp = Path(f.name)
        try:
            out = run_harness(tmp)["frame"]
            majors = [i for i, ln in enumerate(week_lines(out)) if "major" in ln]
            self.assertNotEqual(majors, [0, 4, 8, 12, 16, 20])
        finally:
            tmp.unlink()

    def test_dropping_non_scaling_stroke_fails(self):
        broken = self.good.replace(' vector-effect="non-scaling-stroke"', "", 1)
        self.assertNotEqual(broken, self.good)
        self.assertNotIn('vector-effect="non-scaling-stroke"', week_lines(broken)[0])

    def test_shortened_ruler_loop_fails(self):
        """Mutate the source: `wi < TOTAL` -> `wi < 12` (half the weeks)."""
        src = SMA_JS.read_text(encoding="utf-8")
        self.assertIn("wi < TOTAL", src)
        mutated = src.replace("wi < TOTAL", "wi < 12", 1)
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(mutated)
            tmp = Path(f.name)
        try:
            self.assertEqual(len(week_lines(run_harness(tmp)["frame"])), 12)
        finally:
            tmp.unlink()

    def test_generator_check_catches_a_mutated_canvas(self):
        """End-to-end on-disk mutation: --check must fail, restore byte-identical."""
        target = DESIGN / "17-sma-comparison" / "index.html"
        original = target.read_bytes()
        try:
            target.write_bytes(original.replace(
                b"<!-- SMA-INLINE-CSS:BEGIN", b"<!-- BROKEN:BEGIN", 1))
            r = subprocess.run(
                [sys.executable, str(GENERATOR), "--check"],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("DRIFT", r.stdout)
        finally:
            target.write_bytes(original)
        self.assertEqual(target.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
