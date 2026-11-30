"""C-20261130-3: the six SMA canvases must render standalone.

WorkBuddy's artifact-card preview serves each HTML in an isolated root with
only that file, so ``../shared/*.css|js`` 404'd and the mocks rendered
unstyled. ``design/shared/inline_assets.py`` inlines a verified snapshot of
the canonical shared assets into each canvas. These guards make that
invariant verifiable — including mutation tests that MUST fail when broken.

Standing rule (2026-09-29): every new check gets a mutation test.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DESIGN = ROOT / "design"
GENERATOR = DESIGN / "shared" / "inline_assets.py"

CANVAS_DIRS = (
    "15-sma-cockpit", "16-sma-current-week", "17-sma-comparison",
    "18-sma-library", "19-sma-universe", "20-sma-trade-request",
)

spec = importlib.util.spec_from_file_location("sma_inline_assets", GENERATOR)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


def _text(name: str) -> str:
    return (DESIGN / name / "index.html").read_text(encoding="utf-8")


class TestStandaloneCanvases(unittest.TestCase):
    def test_all_six_canvases_exist(self):
        for d in CANVAS_DIRS:
            self.assertTrue((DESIGN / d / "index.html").is_file(), d)

    def test_no_external_shared_references(self):
        for d in CANVAS_DIRS:
            html = _text(d)
            self.assertNotIn('href="../shared/', html, d)
            self.assertNotIn('src="../shared/', html, d)
            self.assertNotIn("@import", html, d)
            self.assertNotIn('url("../logo/', html, d)

    def test_inline_markers_present_exactly_once(self):
        for d in CANVAS_DIRS:
            html = _text(d)
            self.assertEqual(html.count("<!-- SMA-INLINE-CSS:BEGIN"), 1, d)
            self.assertEqual(html.count("<!-- SMA-INLINE-CSS:END -->"), 1, d)
            self.assertEqual(html.count("<!-- SMA-INLINE-JS:BEGIN"), 1, d)
            self.assertEqual(html.count("<!-- SMA-INLINE-JS:END -->"), 1, d)

    def test_canonical_assets_are_inlined(self):
        """Tokens, console CSS, SMA CSS, Athena + SMA JS all present."""
        for d in CANVAS_DIRS:
            html = _text(d)
            self.assertIn("--ath-price-up:", html, d)
            self.assertIn("--site-canvas:", html, d)
            self.assertIn(".sma-ghost", html, d)
            self.assertIn("window.Athena =", html, d)
            self.assertIn("window.AthenaSMA =", html, d)
            self.assertIn("data:image/svg+xml;base64,", html, d)

    def test_generator_check_passes(self):
        r = subprocess.run(
            [sys.executable, str(GENERATOR), "--check"],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("VERIFIED: 6 canvases", r.stdout)


class TestMutationTraps(unittest.TestCase):
    """Every guard above must FAIL when the invariant is broken."""

    def setUp(self):
        d = mod.digest()
        b_css, e_css, b_js, e_js = mod.markers(d)
        first, sma_css = mod.build_css()
        athena, sma_js = mod.build_js()
        self.want_css = mod.css_region(first, sma_css, b_css, e_css)
        self.want_js = mod.js_region(athena, sma_js, b_js, e_js)
        self.good = "<html><head>\n" + self.want_css + "\n</head><body>\n" + self.want_js + "\n</body></html>"

    def test_baseline_verifies(self):
        self.assertTrue(mod.verify(self.good, self.want_css, self.want_js))

    def test_reintroduced_css_link_fails(self):
        broken = self.good.replace("<head>", '<head>\n<link rel="stylesheet" href="../shared/console.css">')
        self.assertFalse(mod.verify(broken, self.want_css, self.want_js))

    def test_reintroduced_script_src_fails(self):
        broken = self.good.replace("<body>", '<body>\n<script src="../shared/sma.js"></script>')
        self.assertFalse(mod.verify(broken, self.want_css, self.want_js))

    def test_missing_css_region_fails(self):
        broken = self.good.replace(self.want_css, "<!-- removed -->")
        self.assertFalse(mod.verify(broken, self.want_css, self.want_js))

    def test_missing_js_region_fails(self):
        broken = self.good.replace(self.want_js, "<!-- removed -->")
        self.assertFalse(mod.verify(broken, self.want_css, self.want_js))

    def test_duplicate_marker_fails(self):
        broken = self.good.replace("<head>", "<head>\n<!-- SMA-INLINE-CSS:BEGIN dup -->")
        self.assertFalse(mod.verify(broken, self.want_css, self.want_js))

    def test_stale_digest_fails(self):
        """If a canonical asset changes, the old snapshot must be rejected."""
        broken = self.good.replace("digest=" + mod.digest(), "digest=0000000000000000")
        self.assertFalse(mod.verify(broken, self.want_css, self.want_js))

    def test_generator_check_catches_a_mutated_canvas(self):
        """End-to-end: mutate a real canvas, --check must fail, restore byte-identical."""
        target = DESIGN / "15-sma-cockpit" / "index.html"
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
