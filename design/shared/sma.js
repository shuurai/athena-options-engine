/* Athena SMA · round-1 mock chart + fixture layer (booklet 16 §24).
   Ideation fixtures only — no production code, no engine calls.

   Registered primitives (window.AthenaSMA):
     frame(o)   identical-axes case frame: solid observed + dashed 35% ghost future
     spark(o)   miniature hill/retest shape for cockpit cards
     fan(o)     5/50/95 forecast fan (never a single line)
     weekly(o)  2y weekly bars + SMA20/SMA50 + week-to-date PREVIEW bar
     initLayers() wires the §28 layer toggles (body.hide-bars|sma20|sma50)
     fixtures   deterministic, clearly-labelled sample data

   Contract enforced here (§24 / §6):
     - ONE canonical viewBox + ONE fixed ATR-relative domain for EVERY frame,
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
  var GEO = { w: 300, h: 110, padL: 26, padR: 8, padT: 10, padB: 16 };
  var DOMAIN = { min: -2.6, max: 3.2 };          // (close - SMA20) / ATR units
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

    // grid
    [3, 1, -1].forEach(function (v) {
      s += '<line class="sma-grid" x1="' + GEO.padL + '" y1="' + y(v).toFixed(1) +
        '" x2="' + (GEO.w - GEO.padR) + '" y2="' + y(v).toFixed(1) + '"/>';
    });

    /* ---- R2 layers (§28): weekly bars + SMA20 + SMA50 ------------------
       All three live in the SAME canonical ATR-relative space, so §6.4
       identical axes and I5 (no dollar amounts) both survive. Visibility is
       CSS-driven (body.hide-bars / hide-sma20 / hide-sma50) so one toggle
       affects every frame on the screen with no re-render. Bars cover
       OBSERVED weeks only — the future stays a dashed ghost line (I2). */
    var seed = 0;
    for (var si = 0; si < obs.length; si++) seed += obs[si] * (si + 1);

    // SMA50 zone band (joins the SMA50 toggle group) — a band, never a pass/fail line
    s += '<rect class="sma-band sma-sma50-zone" x="' + GEO.padL + '" y="' + y(-1.6).toFixed(1) +
      '" width="' + (GEO.w - GEO.padL - GEO.padR) + '" height="' + (y(-2.2) - y(-1.6)).toFixed(1) + '"/>';

    // SMA50 curve: (SMA50 - SMA20) / ATR, deterministic, observed weeks only
    if (obs.length > 1) {
      var sma50 = obs.map(function (_v, i) {
        return -2.06 + 0.021 * i + 0.11 * Math.sin(i * 0.55 + seed * 0.21);
      });
      s += '<path class="sma-sma50" d="' + path(sma50, 0) + '"/>';
    }

    // SMA20 = 0 on a (close - SMA20)/ATR axis — first-class line (was a faint guide)
    s += '<line class="sma-guide sma-sma20" vector-effect="non-scaling-stroke" x1="' + GEO.padL +
      '" y1="' + y(0).toFixed(1) + '" x2="' + (GEO.w - GEO.padR) + '" y2="' + y(0).toFixed(1) + '"/>';

    // sub-phase bands (RE_TEST / GRIND) — first-class visual elements
    (o.subphases || []).forEach(function (sp) {
      var x0 = x(sp.at), x1 = x(sp.at + sp.len);
      s += '<rect class="sma-band" x="' + x0.toFixed(1) + '" y="' + GEO.padT +
        '" width="' + (x1 - x0).toFixed(1) + '" height="' + (GEO.h - GEO.padT - GEO.padB) + '"/>';
    });

    /* WEEK BARS: per-week OHLC in ATR units. A wick reaching y=0 means the
       week's LOW touched SMA20; a body straddling 0 means the close crossed
       it. That is the retest signal a single close-line cannot show (§28.2). */
    if (obs.length) {
      var barW = (GEO.w - GEO.padL - GEO.padR) / (TOTAL - 1) * 0.54;
      s += '<g class="sma-bars">';
      for (var bi = 0; bi < obs.length; bi++) {
        var bc = obs[bi];
        var bo = bi > 0 ? obs[bi - 1] : bc - 0.22;
        var up = bc >= bo;
        var cls = up ? "up" : "down";
        var wh = 0.15 + 0.13 * Math.abs(Math.sin(bi * 1.63 + seed * 0.37));
        var wl = 0.15 + 0.13 * Math.abs(Math.cos(bi * 1.11 + seed * 0.29));
        var bh = Math.max(bo, bc) + wh;
        var bl = Math.min(bo, bc) - wl;
        var bx = x(bi);
        var yt = y(Math.max(bo, bc));
        var yb = Math.max(yt + 1.6, y(Math.min(bo, bc)));
        s += '<line class="sma-bar-wick ' + cls + '" vector-effect="non-scaling-stroke" x1="' +
          bx.toFixed(1) + '" y1="' + y(bh).toFixed(1) + '" x2="' + bx.toFixed(1) +
          '" y2="' + y(bl).toFixed(1) + '"/>';
        s += '<rect class="sma-bar-body ' + cls + '" x="' + (bx - barW / 2).toFixed(1) +
          '" y="' + yt.toFixed(1) + '" width="' + barW.toFixed(1) +
          '" height="' + (yb - yt).toFixed(1) + '"/>';
      }
      s += '</g>';
    }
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
  /* o = { p05:[], p50:[], p95:[], labels:[] } */
  function fan(o) {
    o = o || {};
    var p05 = o.p05 || [], p50 = o.p50 || [], p95 = o.p95 || [];
    var W = 560, H = 150, L = 34, R = 12, T = 12, B = 22;
    var lo = -3, hi = 3;
    var px = function (i) { return L + (i / (p50.length - 1)) * (W - L - R); };
    var py = function (v) { return T + ((hi - v) / (hi - lo)) * (H - T - B); };
    var poly = function (a, b) {
      var up = a.map(function (v, i) { return px(i).toFixed(1) + "," + py(v).toFixed(1); });
      var dn = b.map(function (v, i) { return px(i).toFixed(1) + "," + py(v).toFixed(1); }).reverse();
      return up.concat(dn).join(" ");
    };
    var s = '<svg viewBox="0 0 ' + W + " " + H + '" class="sma-svg" role="img" aria-label="forecast fan 5 50 95 percentile">';
    [3, 0, -3].forEach(function (v) {
      s += '<line class="sma-grid" x1="' + L + '" y1="' + py(v).toFixed(1) + '" x2="' + (W - R) + '" y2="' + py(v).toFixed(1) + '"/>';
      s += '<text class="sma-axis" x="2" y="' + (py(v) + 3).toFixed(1) + '">' + (v > 0 ? "+" : "") + v + "×ATR</text>";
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
  var hill = [0.4, 0.8, 1.3, 1.9, 2.4, 2.7, 2.6, 2.2, 1.7, 1.2, 0.8, 0.3];
  var retest = hill.concat([0.1, 0.5, 0.9, 0.6, 0.2, -0.2, -0.7]);
  function shift(arr, d) { return arr.map(function (v) { return v + d; }); }
  function wobble(arr, k) { return arr.map(function (v, i) { return v + Math.sin(i * 1.7 + k) * 0.18; }); }

  var CASES = [
    { sym: "NVDA", name: "NVIDIA", state: "trig", stateLabel: "TRIGGERED", day: 6, path: "RE_TEST", conf: "mid",
      observed: shift(wobble(hill.slice(0, 10), 1), 0.2), triggerIdx: 7,
      subphases: [{ at: 8, len: 2, label: "RE_TEST" }],
      tt: "6w (4–9w)", tp: "SMA50 zone", r: "+1.8R", heat: "1.0%", flags: ["EARNINGS_NEAR"] },
    { sym: "CRWD", name: "CrowdStrike", state: "setup", stateLabel: "SETUP", day: 2, path: "CLEAN_DROP", conf: "low",
      observed: shift(hill.slice(6, 12), -0.1), triggerIdx: null,
      subphases: [], tt: "8w (5–12w)", tp: "SMA50 zone", r: "+1.4R", heat: "0.9%", flags: ["NO_PRIOR_HILL"] },
    { sym: "SMCI", name: "Super Micro", state: "intrade", stateLabel: "IN_TRADE", day: 11, path: "GRIND", conf: "high",
      observed: shift(wobble(retest, 3), -0.2), triggerIdx: 7,
      subphases: [{ at: 11, len: 4, label: "GRIND" }], tt: "3w (2–5w)", tp: "SMA50 zone", r: "+2.1R", heat: "1.0%", flags: [] },
    { sym: "PLTR", name: "Palantir", state: "watch", stateLabel: "WATCH", day: 0, path: "SHARP_HILL", conf: "low",
      observed: hill.slice(0, 8), triggerIdx: null,
      subphases: [], tt: "—", tp: "—", r: "—", heat: "—", flags: ["BELOW_SMA50?"] },
    { sym: "MU", name: "Micron", state: "watch", stateLabel: "WATCH", day: 0, path: "WIDE_HILL", conf: "low",
      observed: wobble(hill.slice(0, 9), 5), triggerIdx: null,
      subphases: [], tt: "—", tp: "—", r: "—", heat: "—", flags: [] },
    { sym: "APP", name: "AppLovin", state: "setup", stateLabel: "SETUP", day: 3, path: "STEPS", conf: "mid",
      observed: shift(hill.slice(5, 12), 0.1), triggerIdx: null,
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
  // future tails — forecast aids ONLY, never in the match (I2)
  LIB.forEach(function (c, k) {
    c.observed = shift(wobble(hill.slice(0, 10), k), (k % 3 - 1) * 0.25);
    c.future = [-0.1, -0.4, -0.8, -1.2, -1.5, -1.7, -1.9].map(function (v, i) {
      return v + Math.sin(i + k) * 0.12 - (c.outcome === "SUCCESS" ? 0 : 0.3);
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
    var closes = [], a20 = [], a50 = [], v = 96;
    for (var i = 0; i < 64; i++) {
      v += Math.sin(i * 0.55) * 3.4 + Math.cos(i * 0.19) * 1.6 + (i > 40 ? -0.55 : 0.9);
      closes.push(v);
      a20.push(v - 4 + Math.sin(i * 0.3) * 1.2);
      a50.push(v - 11 + Math.cos(i * 0.2) * 1.4);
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
