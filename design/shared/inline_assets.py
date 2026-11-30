#!/usr/bin/env python3
"""Make the six Athena SMA mock canvases standalone.

Why
---
WorkBuddy's artifact-card preview serves each HTML file in an **isolated root
containing only that file**. The canvases referenced ``../shared/console.css``,
``../shared/sma.css``, ``../shared/athena.js`` and ``../shared/sma.js``; all
four 404'd there, so the pages rendered unstyled and without charts.

Canonical sources of truth stay in ``design/shared/`` and ``design/tokens/``.
This generator writes a **verified inline snapshot** of them into each canvas,
so a canvas renders correctly from any root (isolated card, ``file://``, or a
static server). Viewing needs **no build step** and no dependency: the HTML is
self-contained. ``--check`` verifies the snapshots cannot drift.

Usage
-----
    python3 design/shared/inline_assets.py            # regenerate snapshots
    python3 design/shared/inline_assets.py --check   # verify, no writes

Booklet 16 §26 / ``C-20261130-3``.
"""
from __future__ import annotations

import base64
import hashlib
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
DESIGN = ROOT / "design"
SHARED = DESIGN / "shared"

TOKENS = DESIGN / "tokens" / "tokens.css"
CONSOLE = SHARED / "console.css"
SMA_CSS = SHARED / "sma.css"
ATHENA_JS = SHARED / "athena.js"
SMA_JS = SHARED / "sma.js"
LOGO = DESIGN / "logo" / "03-strangle.svg"

CANVASES = tuple(sorted(DESIGN.glob("1[5-9]-sma-*/index.html"))) + tuple(
    sorted(DESIGN.glob("20-sma-*/index.html"))
)
CANONICAL = (TOKENS, CONSOLE, SMA_CSS, ATHENA_JS, SMA_JS, LOGO)

LINKS = (
    '<link rel="stylesheet" href="../shared/console.css">\n'
    '<link rel="stylesheet" href="../shared/sma.css">'
)
SCRIPTS = (
    '<script src="../shared/athena.js"></script>\n'
    '<script src="../shared/sma.js"></script>'
)
LOGO_URL = 'url("../logo/03-strangle.svg")'


def read(p: pathlib.Path) -> str:
    return p.read_text(encoding="utf-8")


def strip_imports(css: str) -> str:
    """@import of tokens.css is resolved by inlining tokens.css first."""
    return re.sub(r"^[ \t]*@import[^;]*;[ \t]*\n?", "", css, flags=re.M)


def digest() -> str:
    h = hashlib.sha256()
    for p in CANONICAL:
        b = p.read_bytes()
        h.update(str(len(b)).encode() + b"\n" + b)
    return h.hexdigest()[:16]


def build_css() -> tuple[str, str]:
    tokens = strip_imports(read(TOKENS))
    console = strip_imports(read(CONSOLE))
    sma = strip_imports(read(SMA_CSS))
    if LOGO_URL not in console:
        raise SystemExit("logo URL not found in console.css — generator out of sync")
    data_uri = "url(\"data:image/svg+xml;base64," + base64.b64encode(
        LOGO.read_bytes()
    ).decode("ascii") + '")'
    console = console.replace(LOGO_URL, data_uri)
    first = tokens + "\n" + console
    for name, blob in (("tokens+console", first), ("sma", sma)):
        if "</style" in blob.lower():
            raise SystemExit(f"</style sequence in {name} CSS — cannot inline safely")
    return first, sma


def build_js() -> tuple[str, str]:
    athena, sma = read(ATHENA_JS), read(SMA_JS)
    for name, blob in (("athena.js", athena), ("sma.js", sma)):
        if "</script" in blob.lower():
            raise SystemExit(f"</script sequence in {name} — cannot inline safely")
    return athena, sma


def markers(d: str) -> tuple[str, str, str, str]:
    return (
        f"<!-- SMA-INLINE-CSS:BEGIN digest={d} src=tokens.css+console.css+sma.css+logo.svg -->",
        "<!-- SMA-INLINE-CSS:END -->",
        f"<!-- SMA-INLINE-JS:BEGIN digest={d} src=athena.js+sma.js -->",
        "<!-- SMA-INLINE-JS:END -->",
    )


def css_region(first: str, sma: str, b: str, e: str) -> str:
    return "\n".join([
        b,
        '<style data-sma="tokens+console">', first.rstrip(), "</style>",
        '<style data-sma="sma">', sma.rstrip(), "</style>",
        e,
    ])


def js_region(athena: str, sma: str, b: str, e: str) -> str:
    return "\n".join([
        b,
        '<script data-sma="athena">', athena.rstrip(), "</script>",
        '<script data-sma="sma">', sma.rstrip(), "</script>",
        e,
    ])


def swap(html: str, begin: str, end: str, region: str, legacy: str) -> str:
    """Replace a marked region, or (first run) the legacy link/script tags."""
    pat = re.compile(re.escape(begin.split(" digest=")[0]) +
                     r".*?" + re.escape(end), re.S)
    if pat.search(html):
        return pat.sub(lambda _m: region, html, count=1)
    if legacy not in html:
        raise SystemExit("neither inline markers nor legacy asset tags found")
    return html.replace(legacy, region, 1)


def verify(html: str, want_css: str, want_js: str) -> bool:
    """Single source of truth for the standalone invariant (also used by tests)."""
    return (
        want_css in html and want_js in html
        and 'href="../shared/' not in html
        and 'src="../shared/' not in html
        and html.count("<!-- SMA-INLINE-CSS:BEGIN") == 1
        and html.count("<!-- SMA-INLINE-JS:BEGIN") == 1
    )


def transform(html: str) -> str:
    d = digest()
    b_css, e_css, b_js, e_js = markers(d)
    first, sma_css = build_css()
    athena, sma_js = build_js()
    html = swap(html, b_css, e_css, css_region(first, sma_css, b_css, e_css), LINKS)
    html = swap(html, b_js, e_js, js_region(athena, sma_js, b_js, e_js), SCRIPTS)
    return html


def main() -> int:
    check = "--check" in sys.argv[1:]
    for p in CANONICAL:
        if not p.is_file():
            raise SystemExit(f"canonical asset missing: {p}")
    if len(CANVASES) != 6:
        raise SystemExit(f"expected 6 SMA canvases, found {len(CANVASES)}")

    d = digest()
    b_css, e_css, b_js, e_js = markers(d)
    first, sma_css = build_css()
    athena, sma_js = build_js()
    want_css = css_region(first, sma_css, b_css, e_css)
    want_js = js_region(athena, sma_js, b_js, e_js)
    bad = []

    for f in CANVASES:
        html = read(f)
        ok = verify(html, want_css, want_js)
        if check:
            print(f"  {f.parent.name:24s} {'OK' if ok else 'DRIFT'}")
            if not ok:
                bad.append(f.name)
        elif ok:
            print(f"  {f.parent.name:24s} unchanged")
        else:
            f.write_text(transform(html), encoding="utf-8")
            print(f"  {f.parent.name:24s} inlined")

    if check and bad:
        print(f"FAIL: {len(bad)} canvas(es) drifted: {', '.join(bad)}", file=sys.stderr)
        return 1
    print(f"{'VERIFIED' if check else 'DONE'}: {len(CANVASES)} canvases · digest {d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
