"""Frozen SMA universe tier config (§15 / §22 R8, ``sma-weekly-v1``).

A versioned module — NOT a Settings field (§16.7 R3 defers SMA settings to S5;
D92 forbids loading this universe into ``watchlist``). Changing any ticker, tier,
alias or weight is a frozen-parameter change and requires ``sma-weekly-v2``.

Tier membership is configuration; the §2.4 hard gates still decide the daily
``suitable`` verdict per symbol.

This module is deliberately NOT listed in ``test_s0e_acceptance.S1_MODULES``
(§22.7 retired that guard honestly).
"""

SMA_VERSION = "sma-weekly-v1"

# alias -> canonical symbol (SQ -> XYZ per §15.1)
ALIASES = {"SQ": "XYZ"}

# Core book: already in live/paper rotation. Tier(s) carried as tags.
CORE_BOOK = ("OKTA", "U", "MSFT", "MU", "TSLA", "TWLO", "SNOW")

# tier -> (scope, weight, symbols)
# weight 0.5 for t5 (recorded, not applied until S4); watch_only = t4.
TIERS: dict[str, tuple[str, float, tuple[str, ...]]] = {
    "t1": (
        "active",
        1.0,
        (
            "CRWD", "PANW", "ZS", "NET", "DDOG", "MDB", "GTLB", "TEAM", "WDAY",
            "HUBS", "NOW", "CRM", "ADBE", "INTU", "SHOP", "SQ", "PLTR", "APP",
            "RBLX", "TTWO", "ROKU", "SPOT", "DOCU", "VEEV", "FSLY", "ESTC",
            "SNOW", "OKTA", "TWLO", "U",
        ),
    ),
    "t2": (
        "active",
        1.0,
        (
            "NVDA", "AMD", "AVGO", "MRVL", "MPWR", "TSM", "INTC", "SNDK", "STX",
            "WDC", "LITE", "COHR", "MXL", "SMTC", "SITM", "SWKS", "QCOM", "TXN",
            "ADI", "ON", "MCHP", "NXPI", "ARM", "MU",
        ),
    ),
    "t3": (
        "active",
        1.0,
        (
            "AAPL", "GOOGL", "AMZN", "META", "NFLX", "ORCL", "IBM", "CSCO",
            "ANET", "DELL", "SMCI", "STX", "MSFT", "CRM",
        ),
    ),
    "t4": (
        "watch_only",
        1.0,
        (
            "RIVN", "LCID", "NIO", "XPEV", "LI", "RKLB", "ASTS", "LUNR", "CBRS",
            "COIN", "MSTR", "BMNR", "HOOD", "SOFI", "NU", "IONQ", "CRWV", "NBIS",
            "TSLA",
        ),
    ),
    "t5": (
        "optional",
        0.5,
        (
            "UNP", "GE", "CAT", "BA", "VLO", "MPC", "PSX", "DINO", "ANF", "ELF",
            "CROX", "SN", "ABNB", "DAL", "RCL", "LLY", "MRNA",
        ),
    ),
}

# Tier 4 names called out as already below SMA50 / freefall (§15.2 operator rule):
# enforced mechanically by the below_sma50 live gate (§2.4), not by hand edit.
WATCH_ONLY_BELOW_SMA50 = ("SMTC", "SITM", "MSTR", "CRWV", "NBIS", "BMNR")


def normalized_universe() -> dict[str, dict]:
    """Canonical symbol -> {tier, scope, weight, core, tags}, deduped via ALIASES.

    A symbol appearing in multiple tiers keeps every tier as a ``tags`` entry;
    its primary ``tier`` is the first (lowest-numbered) tier found. Core-book
    symbols carry ``core=True`` so their membership is visible.
    """
    out: dict[str, dict] = {}
    for tier, (scope, weight, symbols) in TIERS.items():
        for raw in symbols:
            sym = ALIASES.get(raw, raw).upper()
            rec = out.setdefault(
                sym,
                {"tier": tier, "scope": scope, "weight": weight, "tags": [], "core": False},
            )
            if tier not in rec["tags"]:
                rec["tags"].append(tier)
    for sym in CORE_BOOK:
        s = ALIASES.get(sym, sym).upper()
        if s in out:
            out[s]["core"] = True
        else:
            out[s] = {"tier": "core", "scope": "active", "weight": 1.0, "tags": ["core"], "core": True}
    # weight: t5's 0.5 is recorded only; active t5 would be 0.5× at scoring time (S4).
    for rec in out.values():
        if "t5" in rec["tags"]:
            rec["weight"] = 0.5
    return out


def scanner_universe() -> list[str]:
    """Tier 1 + 2 + 3, deduped and alias-normalized (§15.2 rule 1)."""
    pool: list[str] = []
    seen: set[str] = set()
    for tier in ("t1", "t2", "t3"):
        _, _, symbols = TIERS[tier]
        for raw in symbols:
            sym = ALIASES.get(raw, raw).upper()
            if sym not in seen:
                seen.add(sym)
                pool.append(sym)
    return pool
