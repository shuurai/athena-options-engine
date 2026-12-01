/* Athena SMA · round-1 mock chart + fixture layer (booklet 16 §24).
   Ideation fixtures only — no production code, no engine calls.

   Registered primitives (window.AthenaSMA):
     frame(o)   identical-axes case frame: solid observed + dashed 35% ghost future
     spark(o)   miniature hill/retest shape for cockpit cards
     fan(o)     5/50/95 forecast fan (never a single line)
     weekly(o)  2y weekly bars + SMA20/SMA50 + week-to-date PREVIEW bar
     initLayers() wires the §28 layer toggles (body.hide-bars|sma20|sma50)
     fixtures   deterministic, clearly-labelled sample data

   Contract enforced here (§24 / §6.4 / §29):
     - ONE canonical viewBox + ONE fixed percentage domain for EVERY frame,
       so live and Top-10 ghost cards are visually comparable (§6.4).
      - No dollar amounts on comparison axes (§6.2).
      - Ghost = dashed + 0.35 opacity, visually distinct from solid observed.
      - A vertical "zipper" at case-day N marks where library future begins.
      - Library futures are FORECAST AIDS ONLY and never enter the match (I2).
      - Frame labels are HTML (.sma-axislabels), never SVG <text>, so they stay
        legible instead of scaling with the 300-unit viewBox on wide cards. */
(function () {
  "use strict";

  /* ---- canonical geometry: every frame shares this exactly ------------ */
  /* §29 / R3: the vertical axis is PERCENT distance from SMA20, not ATR.
     0 = the SMA20 hurdle. The domain is deliberately wide (−25% … +40%) so the
     two hurdles read differently: the weekly bar stack sits well ABOVE the line
     (peak ≈ +30%) and only the 2–3 week retest cuts through its top, while SMA50
     is a long slow wave ~15–19% BELOW and is not reached inside the window. */
  var GEO = { w: 300, h: 150, padL: 30, padR: 10, padT: 14, padB: 22 };
  var DOMAIN = { min: -25, max: 40 };            // percent vs SMA20
  var TOTAL = 24;                                 // fixed frame window (identical axes)

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function x(i) {
    return GEO.padL + (i / (TOTAL - 1)) * (GEO.w - GEO.padL - GEO.padR);
  }
  function y(v) {
    var t = (DOMAIN.max - v) / (DOMAIN.max - DOMAIN.min);
    return GEO.padT + t * (GEO.h - GEO.padT - GEO.padB);
  }
  function path(vals, offset) {
    var o = offset || 0;
    return vals.map(function (v, i) {
      return (i === 0 ? "M" : "L") + x(i + o).toFixed(1) + "," + y(v).toFixed(1);
    }).join(" ");
  }
  function area(vals, offset) {
    var o = offset || 0;
    return path(vals, o) +
      "L" + x(o + vals.length - 1).toFixed(1) + "," + y(DOMAIN.min).toFixed(1) +
      "L" + x(o).toFixed(1) + "," + y(DOMAIN.min).toFixed(1) + "Z";
  }

  /* ---- frame(): the core shape object -------------------------------- */
  /* o = { observed:[..], future:[..], triggerIdx, subphases:[{at,len,label}],
           preview:bool, zipper:bool, axis:bool, compact:bool }             */
  function frame(o) {
    o = o || {};
    var obs = o.observed || [];
    var fut = o.future || [];
    // o.axis is retained for API compatibility. All axis / zone / sub-phase
    // labels live in HTML (.sma-axislabels); drawing them as SVG <text> would
    // scale them up with the 300-unit viewBox on a wide card.
    var s = '<svg viewBox="0 0 ' + GEO.w + " " + GEO.h + '" class="sma-svg" preserveAspectRatio="none" role="img" aria-label="normalised case shape">';

    // per-week frame ruler (§27 / R1): one faint hairline per week slot, drawn
    // BEHIND every shape. Identical on all frames so live and ghost cards stay
    // comparable — you can count how many weeks have progressed. Every 4th is a
    // marginally stronger "major" for counting in groups of four (R1a). No SVG
    // <text>, no numbers, no data encoded; the legend lives in HTML.
    for (var wi = 0; wi < TOTAL; wi++) {
      s += '<line class="sma-week' + (wi % 4 === 0 ? " sma-week-major" : "") +
        '" vector-effect="non-scaling-stroke" x1="' + x(wi).toFixed(1) +
        '" y1="' + GEO.padT + '" x2="' + x(wi).toFixed(1) +
        '" y2="' + (GEO.h - GEO.padB) + '"/>';
    }

    // grid — faint horizontal guides at fixed percent steps, identical on all frames
    [30, 15, 0, -15].forEach(function (v) {
      s += '<line class="sma-grid" x1="' + GEO.padL + '" y1="' + y(v).toFixed(1) +
        '" x2="' + (GEO.w - GEO.padR) + '" y2="' + y(v).toFixed(1) + '"/>';
    });

    /* ---- R2/R3 layers (§28 + §29): weekly bars + SMA20 + SMA50 ---------
       All three live in the SAME canonical PERCENT space, so §6.4 identical
       axes and I5 (no dollar amounts) both survive. Visibility is CSS-driven
       (body.hide-bars / hide-sma20 / hide-sma50) so one toggle affects every
       frame on the screen with no re-render. Bars cover OBSERVED weeks only —
       the future stays a dashed ghost line (I2). */
    var seed = 0;
    for (var si = 0; si < obs.length; si++) seed += obs[si] * (si + 1);

    // SMA50 zone band (joins the SMA50 toggle group) — a band, never a pass/fail line.
    // It sits around the SMA50 wave, far below the line, never at it (§29.3.4).
    s += '<rect class="sma-band sma-sma50-zone" x="' + GEO.padL + '" y="' + y(-14).toFixed(1) +
      '" width="' + (GEO.w - GEO.padL - GEO.padR) + '" height="' + (y(-20) - y(-14)).toFixed(1) + '"/>';

    // SMA50: a LONG, SLOW, LOW-CURVATURE wave — one drift across the window with a
    // shallow tilt, no short-period oscillation. "Less wavy than SMA20" is expressed
    // as wavelength here: SMA20 is the zero reference by construction (§29.4).
    if (obs.length > 1) {
      var sma50 = obs.map(function (_v, i) {
        return -15.0 - 0.16 * i + 0.9 * Math.sin(i * 0.30 + seed * 0.004);
      });
      s += '<path class="sma-sma50" d="' + path(sma50, 0) + '"/>';
    }

    // sub-phase bands (RE_TEST / GRIND) — first-class visual elements
    (o.subphases || []).forEach(function (sp) {
      var x0 = x(sp.at), x1 = x(sp.at + sp.len);
      s += '<rect class="sma-band" x="' + x0.toFixed(1) + '" y="' + GEO.padT +
        '" width="' + (x1 - x0).toFixed(1) + '" height="' + (GEO.h - GEO.padT - GEO.padB) + '"/>';
    });

    /* WEEK BARS: per-week OHLC in percent. The bar STACK is a hurdle sitting ABOVE
       the SMA20 line; only the 2–3 weeks of the retest descend far enough to cut
       through the top of the line. That is the retest signal a close-line cannot
       show, and the reason the domain is wide (§29.2 / R3). */
    if (obs.length) {
      var barW = (GEO.w - GEO.padL - GEO.padR) / (TOTAL - 1) * 0.36;
      s += '<g class="sma-bars">';
      for (var bi = 0; bi < obs.length; bi++) {
        var bc = obs[bi];
        var bo = bi > 0 ? obs[bi - 1] : bc - 3.4;
        var up = bc >= bo;
        var cls = up ? "up" : "down";
        // wick lengths are percent-scale: 1.6–3.6 points beyond the body
        var wh = 1.6 + 2.0 * Math.abs(Math.sin(bi * 1.63 + seed * 0.07));
        var wl = 1.6 + 2.0 * Math.abs(Math.cos(bi * 1.11 + seed * 0.05));
        var bh = Math.max(bo, bc) + wh;
        // §30 / R3a: a bar wholly above the hurdle (open AND close positive)
        // keeps its wick low at >= +1.5%, so there is a visible gap. Only the
        // 2–3 retest bars touching 0 may extend below and cut through its top.
        var bl = Math.min(bo, bc) - wl;
        // A bar wholly above the hurdle (both its open and close positive) keeps
        // a visible gap; only the 2–3 retest bars touching 0 may cut through.
        if (bc > 0 && bo > 0 && bl < 1.5) bl = 1.5;
        var bx = x(bi);
        var yt = y(Math.max(bo, bc));
        var yb = Math.max(yt + 1.8, y(Math.min(bo, bc)));
        s += '<line class="sma-bar-wick ' + cls + '" vector-effect="non-scaling-stroke" x1="' +
          bx.toFixed(1) + '" y1="' + y(bh).toFixed(1) + '" x2="' + bx.toFixed(1) +
          '" y2="' + y(bl).toFixed(1) + '"/>';
        s += '<rect class="sma-bar-body ' + cls + '" x="' + (bx - barW / 2).toFixed(1) +
          '" y="' + yt.toFixed(1) + '" width="' + barW.toFixed(1) +
          '" height="' + (yb - yt).toFixed(1) + '"/>';
      }
      s += '</g>';
    }

    /* §30 / R3a: the SMA20 hurdle is painted AFTER the bars. SVG paints in
       document order, so a retest bar that cuts through the line is now visibly
       BISECTED by a continuous white line instead of covering it. Drawn before
       the solid observed path so the blue shape still reads on top. */
    s += '<line class="sma-guide sma-sma20" vector-effect="non-scaling-stroke" x1="' + GEO.padL +
      '" y1="' + y(0).toFixed(1) + '" x2="' + (GEO.w - GEO.padR) + '" y2="' + y(0).toFixed(1) + '"/>';

    // No SVG <text>: axis / zone / sub-phase labels are HTML and stay legible
    // at any rendered width (§24.7 / G5). The shapes below carry the meaning.

    // observed (solid) + area
    if (obs.length > 1) {
      s += '<path class="sma-area" d="' + area(obs, 0) + '"/>';
      s += '<path class="sma-observed" d="' + path(obs, 0) + '"/>';
    }
    // ghost future (dashed, 35%), starts at the last observed point
    if (fut.length > 1) {
      var bridge = [obs.length ? obs[obs.length - 1] : fut[0]].concat(fut);
      s += '<path class="sma-ghost" d="' + path(bridge, obs.length ? obs.length - 1 : 0) + '"/>';
    }
    // trigger anchor T0 (pre-trigger frames are negative)
    if (typeof o.triggerIdx === "number" && o.triggerIdx < obs.length && !o.compact) {
      var tx = x(o.triggerIdx);
      s += '<line class="sma-trig-line" x1="' + tx.toFixed(1) + '" y1="' + GEO.padT +
        '" x2="' + tx.toFixed(1) + '" y2="' + (GEO.h - GEO.padB) + '"/>';
    }
    // last observed point; PREVIEW is hollow + dashed (I3)
    if (obs.length) {
      var lx = x(obs.length - 1), ly = y(obs[obs.length - 1]);
      s += '<circle class="sma-pt' + (o.preview ? " preview" : "") + '" cx="' + lx.toFixed(1) +
        '" cy="' + ly.toFixed(1) + '" r="2.8"/>';
    }
    // zipper at case-day N: where library future begins (never in the match)
    if (o.zipper && obs.length) {
      var zx = x(obs.length - 1);
      s += '<line class="sma-zip" x1="' + zx.toFixed(1) + '" y1="' + GEO.padT +
        '" x2="' + zx.toFixed(1) + '" y2="' + (GEO.h - GEO.padB) + '"/>';
    }
    s += "</svg>";
    return s;
  }

  /* ---- spark(): compact shape for cockpit cards ---------------------- */
  function spark(o) {
    return frame({
      observed: o.observed, triggerIdx: o.triggerIdx,
      subphases: o.subphases, preview: o.preview,
      axis: false, compact: true
    });
  }

  /* ---- fan(): 5/50/95 percentile bands, never one line -------------- */
  /* o = { p05:[], p50:[], p95:[], labels:[] }
     §29: same PERCENT-vs-SMA20 unit and the same fixed domain as the case
     frames, so a reader never has to switch units mid-screen. */
  function fan(o) {
    o = o || {};
    var p05 = o.p05 || [], p50 = o.p50 || [], p95 = o.p95 || [];
    var W = 560, H = 150, L = 34, R = 12, T = 12, B = 22;
    var lo = DOMAIN.min, hi = DOMAIN.max;
    var px = function (i) { return L + (i / (p50.length - 1)) * (W - L - R); };
    var py = function (v) { return T + ((hi - v) / (hi - lo)) * (H - T - B); };
    var poly = function (a, b) {
      var up = a.map(function (v, i) { return px(i).toFixed(1) + "," + py(v).toFixed(1); });
      var dn = b.map(function (v, i) { return px(i).toFixed(1) + "," + py(v).toFixed(1); }).reverse();
      return up.concat(dn).join(" ");
    };
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" class="sma-svg" role="img" aria-label="forecast fan 5 50 95 percentile">';
    [hi, (hi + lo) / 2, lo].forEach(function (v) {
      s += '<line class="sma-grid" x1="' + L + '" y1="' + py(v).toFixed(1) + '" x2="' + (W - R) + '" y2="' + py(v).toFixed(1) + '"/>';
      s += '<text class="sma-axis" x="2" y="' + (py(v) + 3).toFixed(1) + '">' + (v > 0 ? "+" : "") + Math.round(v) + "%</text>";
    });
    if (p05.length) s += '<polygon class="f-band-outer" points="' + poly(p95, p05) + '"/>';
    if (p50.length) {
      s += '<polyline class="f-median" points="' + p50.map(function (v, i) { return px(i).toFixed(1) + "," + py(v).toFixed(1); }).join(" ") + '"/>';
      s += '<polyline class="f-edge" points="' + p95.map(function (v, i) { return px(i).toFixed(1) + "," + py(v).toFixed(1); }).join(" ") + '"/>';
      s += '<polyline class="f-edge" points="' + p05.map(function (v, i) { return px(i).toFixed(1) + "," + py(v).toFixed(1); }).join(" ") + '"/>';
    }
    (o.labels || ["d0", "+1w", "+2w", "+3w", "+4w"]).forEach(function (lb, i, arr) {
      s += '<text class="f-label" x="' + (L + (i / (arr.length - 1)) * (W - L - R)).toFixed(1) +
        '" y="' + (H - 6) + '" text-anchor="middle">' + esc(lb) + "</text>";
    });
    s += "</svg>";
    return s;
  }

  /* ---- weekly(): 2y bars + SMA lines + week-to-date PREVIEW --------- */
  /* o = { closes:[], sma20:[], sma50:[], preview:number } */
  function weekly(o) {
    o = o || {};
    var c = o.closes || [], a20 = o.sma20 || [], a50 = o.sma50 || [];
    var W = 620, H = 210, L = 38, R = 12, T = 14, B = 22;
    var lo = Math.min.apply(null, c.concat(a50)) - 4;
    var hi = Math.max.apply(null, c.concat(a20)) + 4;
    var px = function (i) { return L + (i / (c.length - 1 + (o.preview != null ? 1 : 0))) * (W - L - R); };
    var py = function (v) { return T + ((hi - v) / (hi - lo)) * (H - T - B); };
    var ln = function (arr) { return arr.map(function (v, i) { return (i ? "L" : "M") + px(i).toFixed(1) + "," + py(v).toFixed(1); }).join(" "); };
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" class="sma-svg" role="img" aria-label="weekly bars with SMA20 and SMA50">';
    // SMA50 zone band
    if (a50.length) {
      var last = py(a50[a50.length - 1]);
      s += '<rect class="w-band" x="' + L + '" y="' + last.toFixed(1) + '" width="' + (W - L - R) + '" height="' + (H - B - last).toFixed(1) + '"/>';
    }
    // weekly bars (up = red 涨 / down = green 跌, CN convention, U6)
    var bw = (W - L - R) / c.length * 0.6;
    c.forEach(function (v, i) {
      var prev = i ? c[i - 1] : v;
      var cls = v >= prev ? "w-up" : "w-down";
      var y0 = py(Math.max(v, prev)), y1 = py(Math.min(v, prev));
      s += '<rect class="' + cls + '" x="' + (px(i) - bw / 2).toFixed(1) + '" y="' + y0.toFixed(1) +
        '" width="' + bw.toFixed(1) + '" height="' + Math.max(1.5, y1 - y0).toFixed(1) + '" opacity=".85"/>';
    });
    if (a20.length) s += '<path class="w-sma20" d="' + ln(a20) + '"/>';
    if (a50.length) s += '<path class="w-sma50" d="' + ln(a50) + '"/>';
    // week-to-date PREVIEW bar: hollow + dashed, explicitly not a completed week
    if (o.preview != null) {
      var pi = c.length, pv = o.preview, pv0 = c[c.length - 1];
      var yy0 = py(Math.max(pv, pv0)), yy1 = py(Math.min(pv, pv0));
      s += '<rect class="w-preview" x="' + (px(pi) - bw / 2).toFixed(1) + '" y="' + yy0.toFixed(1) +
        '" width="' + bw.toFixed(1) + '" height="' + Math.max(2, yy1 - yy0).toFixed(1) + '"/>';
      s += '<text class="sma-band-label" x="' + (W - R - 2).toFixed(1) + '" y="' + (T + 8) + '" text-anchor="end">PREVIEW</text>';
    }
    s += '<text class="sma-axis" x="2" y="' + (py(hi - 4) + 3).toFixed(1) + '">USD · ADJ</text>';
    s += '<text class="sma-axis" x="' + L + '" y="' + (H - 6) + '">2 Y · WEEKLY · ET SESSIONS</text>';
    s += "</svg>";
    return s;
  }

  /* ---- deterministic fixtures (clearly NOT live data) ---------------- */
  /* §29.3.3 + §30.3: ONE canonical 24-week shape in percent-vs-SMA20, shaped
     exactly the way the operator describes the hurdle:
       0–11  hill — the bar stack sits ABOVE the line, peaking about +30%
       12–16 first retest — a STEEP drop (22 → 14 → 5) so bars do not linger
             near zero; only weeks 14–16 cut through the TOP of the hurdle and
             the cut is shallow (−0.8 / −1.6), never a deep break
       17–20 second rally after the retest
       21–23 roll over and head down — SMA50 (~−16%) is NOT reached in-window,
             because the SMA50 cross is a 10–20 week later event (§29.3.4) */
  var PATH = [7, 11, 16, 21, 25, 28, 30, 30, 29, 27, 25, 22,
              14, 5, -0.8, -1.6, 1, 7, 12, 16, 18, 16, 13, 11];
  var hill = PATH.slice(0, 12);
  function shift(arr, d) { return arr.map(function (v) { return v + d; }); }
  function wobble(arr, k) { return arr.map(function (v, i) { return v + Math.sin(i * 1.7 + k) * 1.6; }); }

  var CASES = [
    { sym: "NVDA", name: "NVIDIA", state: "trig", stateLabel: "TRIGGERED", day: 16, path: "RE_TEST", conf: "mid",
      observed: PATH.slice(0, 17), triggerIdx: 13,
      subphases: [{ at: 13, len: 4, label: "RE_TEST" }],
      tt: "6w (4–9w)", tp: "SMA50 zone", r: "+1.8R", heat: "1.0%", flags: ["EARNINGS_NEAR"] },
    { sym: "CRWD", name: "CrowdStrike", state: "setup", stateLabel: "SETUP", day: 10, path: "CLEAN_DROP", conf: "low",
      observed: wobble(hill.slice(0, 11), 0.6), triggerIdx: null,
      subphases: [], tt: "8w (5–12w)", tp: "SMA50 zone", r: "+1.4R", heat: "0.9%", flags: ["NO_PRIOR_HILL"] },
    { sym: "SMCI", name: "Super Micro", state: "intrade", stateLabel: "IN_TRADE", day: 20, path: "GRIND", conf: "high",
      observed: PATH.slice(0, 21), triggerIdx: 13,
      subphases: [{ at: 17, len: 4, label: "GRIND" }], tt: "3w (2–5w)", tp: "SMA50 zone", r: "+2.1R", heat: "1.0%", flags: [] },
    { sym: "PLTR", name: "Palantir", state: "watch", stateLabel: "WATCH", day: 7, path: "SHARP_HILL", conf: "low",
      observed: PATH.slice(0, 8), triggerIdx: null,
      subphases: [], tt: "—", tp: "—", r: "—", heat: "—", flags: ["BELOW_SMA50?"] },
    { sym: "MU", name: "Micron", state: "watch", stateLabel: "WATCH", day: 9, path: "WIDE_HILL", conf: "low",
      observed: wobble(hill.slice(0, 10), 4.2), triggerIdx: null,
      subphases: [], tt: "—", tp: "—", r: "—", heat: "—", flags: [] },
    { sym: "APP", name: "AppLovin", state: "setup", stateLabel: "SETUP", day: 14, path: "STEPS", conf: "mid",
      observed: PATH.slice(4, 15), triggerIdx: null,
      subphases: [], tt: "7w (4–11w)", tp: "SMA50 zone", r: "+1.6R", heat: "0.8%", flags: ["BORROW_UNKNOWN"] }
  ];

  var LIB = [
    { id: "C-0143", sym: "CRWD", date: "2025-03", score: 0.91, outcome: "SUCCESS", dur: "MID", path: "RE_TEST_DROP", env: "LOW_VIX" },
    { id: "C-0098", sym: "ZS",   date: "2024-11", score: 0.87, outcome: "SUCCESS", dur: "SHORT", path: "CLEAN_DROP", env: "LOW_VIX" },
    { id: "C-0211", sym: "NET",  date: "2025-08", score: 0.83, outcome: "SUCCESS", dur: "MID", path: "GRIND_THEN_DROP", env: "HIGH_VIX" },
    { id: "C-0067", sym: "MDB",  date: "2024-06", score: 0.80, outcome: "EXTENDED", dur: "LONG", path: "SLOW_GRIND", env: "SECTOR_ROTATION" },
    { id: "C-0176", sym: "DDOG", date: "2025-05", score: 0.78, outcome: "SUCCESS", dur: "MID", path: "RE_TEST_DROP", env: "LOW_VIX" },
    { id: "C-0031", sym: "SNOW", date: "2024-02", score: 0.75, outcome: "SUCCESS", dur: "SHORT", path: "CLEAN_DROP", env: "LOW_VIX" },
    { id: "C-0190", sym: "TEAM", date: "2025-06", score: 0.72, outcome: "SUCCESS", dur: "MID", path: "GRIND_THEN_DROP", env: "LOW_VIX" },
    { id: "C-0124", sym: "PANW", date: "2025-01", score: 0.69, outcome: "EXTENDED", dur: "LONG", path: "SLOW_GRIND", env: "MARKET_CRASH" },
    { id: "C-0253", sym: "HUBS", date: "2025-10", score: 0.66, outcome: "SUCCESS", dur: "MID", path: "RE_TEST_DROP", env: "LOW_VIX" },
    { id: "C-0082", sym: "WDAY", date: "2024-09", score: 0.63, outcome: "SUCCESS", dur: "SHORT", path: "CLEAN_DROP", env: "LOW_VIX" }
  ];
  // future tails — forecast aids ONLY, never in the match (I2). Each ghost decays
  // toward the SMA20 hurdle across its 6 future weeks but stays far above SMA50,
  // because the SMA50 cross is a 10–20 week later event (§29.3.4).
  LIB.forEach(function (c, k) {
    var n = 10 + (k % 3);
    c.observed = wobble(PATH.slice(0, n), k * 0.9);
    var start = c.observed[c.observed.length - 1];
    c.future = [1, 2, 3, 4, 5, 6].map(function (i) {
      return start * (1 - i / 7)
        - (c.outcome === "SUCCESS" ? 0 : 2.5)
        + Math.sin(i + k) * 1.1;
    });
  });

  var UNIVERSE = [
    { sym: "NVDA", tier: "core", scope: "active",     suitable: true,  reasons: [], adv: "28.4B", fee: "0.8%", locate: "yes", earn: "2026-12-18", bars: "104/252" },
    { sym: "CRWD", tier: "t1",   scope: "active",     suitable: true,  reasons: [], adv: "1.9B",  fee: "1.4%", locate: "yes", earn: "2027-01-06", bars: "104/252" },
    { sym: "MU",   tier: "t2",   scope: "active",     suitable: true,  reasons: [], adv: "3.1B",  fee: "0.6%", locate: "yes", earn: "2026-12-20", bars: "104/252" },
    { sym: "SMTC", tier: "t4",   scope: "watch_only", suitable: false, reasons: ["below_sma50"], adv: "0.3B",  fee: "unknown", locate: "unknown", earn: "unknown", bars: "104/252" },
    { sym: "SITM", tier: "t4",   scope: "watch_only", suitable: false, reasons: ["below_sma50"], adv: "0.2B",  fee: "unknown", locate: "unknown", earn: "unknown", bars: "104/252" },
    { sym: "MSTR", tier: "t4",   scope: "watch_only", suitable: false, reasons: ["below_sma50", "earnings_near"], adv: "4.2B", fee: "2.9%", locate: "yes", earn: "2026-12-04", bars: "104/252" },
    { sym: "CRWV", tier: "t4",   scope: "watch_only", suitable: false, reasons: ["below_sma50", "history_short"], adv: "1.1B", fee: "3.4%", locate: "yes", earn: "2026-12-09", bars: "31/252" },
    { sym: "NBIS", tier: "t4",   scope: "watch_only", suitable: false, reasons: ["below_sma50"], adv: "0.7B",  fee: "unknown", locate: "unknown", earn: "unknown", bars: "58/252" },
    { sym: "BMNR", tier: "t4",   scope: "watch_only", suitable: false, reasons: ["below_sma50", "thin_liquidity"], adv: "0.03B", fee: "unknown", locate: "unknown", earn: "unknown", bars: "40/252" },
    { sym: "UNP",  tier: "t5",   scope: "optional",   suitable: true,  reasons: ["0.5× recorded — not applied"], adv: "0.9B", fee: "0.4%", locate: "yes", earn: "2027-01-22", bars: "104/252" },
    { sym: "XYZ",  tier: "t1",   scope: "active",     suitable: false, reasons: ["adjustment_unavailable"], adv: "1.2B", fee: "0.9%", locate: "yes", earn: "2026-12-11", bars: "104/252" },
    { sym: "IONQ", tier: "t4",   scope: "watch_only", suitable: false, reasons: ["no_borrow"], adv: "0.6B", fee: "unknown", locate: "no", earn: "unknown", bars: "104/252" }
  ];

  function weeklyFixture() {
    // §30.3: the two MAs are genuine LOWER hurdles, not lines woven through the
    // price bars. A weekly candle body can span up to ~5.6 price units, so
    // SMA20 sits ~11 below the close (clear of even the steepest up-week body)
    // and SMA50 sits ~20 below, a longer and later wave.
    var closes = [], a20 = [], a50 = [], v = 96;
    for (var i = 0; i < 64; i++) {
      v += Math.sin(i * 0.55) * 3.4 + Math.cos(i * 0.19) * 1.6 + (i > 40 ? -0.55 : 0.9);
      closes.push(v);
      a20.push(v - 11 + Math.sin(i * 0.3) * 0.6);
      a50.push(v - 20 + Math.cos(i * 0.2) * 0.8);
    }
    return { closes: closes, sma20: a20, sma50: a50, preview: closes[63] - 1.1 };
  }

  /* ---- initLayers(): wire the §28 layer helper ------------------------
     Visibility is a class on <body>, never per-frame state, so one click
     hides/shows a layer on the live frame, every ghost card and every
     panel body at once — including cards re-rendered later — with no
     re-render of the chart at all. Buttons carry aria-pressed so the
     on/off state is not signalled by colour alone (G5).
     Guarded for headless use: the Node/vm guard harness loads this file
     with no DOM, and must still be able to call frame(). */
  function initLayers(root) {
    if (typeof document === "undefined") return null;
    var scope = root || document;
    var btns = scope.querySelectorAll(".sma-layers [data-layer]");
    if (!btns.length) return null;
    var all = [].slice.call(btns);
    var body = document.body;

    // <body> is the single source of truth: a later panel opened on the same
    // screen picks up whatever the operator already switched off.
    function isOn(layer) { return !body.classList.contains("hide-" + layer); }

    function paint(layer) {
      var on = isOn(layer);
      all.forEach(function (b) {
        if (b.getAttribute("data-layer") === layer) {
          b.setAttribute("aria-pressed", on ? "true" : "false");
        }
      });
    }

    ["bars", "sma20", "sma50"].forEach(paint);

    all.forEach(function (btn) {
      if (btn.getAttribute("data-bound") === "1") return;
      btn.setAttribute("data-bound", "1");
      var layer = btn.getAttribute("data-layer");
      btn.addEventListener("click", function () {
        body.classList.toggle("hide-" + layer);
        paint(layer);
      });
    });
    return all;
  }

  window.AthenaSMA = {
    GEO: GEO, DOMAIN: DOMAIN, TOTAL: TOTAL,
    frame: frame, spark: spark, fan: fan, weekly: weekly,
    initLayers: initLayers,
    fixtures: { cases: CASES, library: LIB, universe: UNIVERSE, weekly: weeklyFixture() }
  };
})();
