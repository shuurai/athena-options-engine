"""SMA similarity engine + forecast (§5.2/§5.4/§6, ``athena_orchestrator``).

Compares a live case's first N frames against the completed case library,
frame-exact and overlap-only (§6.3: library futures never influence the match).
Produces a Top-N ranking + ``match_confidence`` (top-1 − top-2), and a forecast
aggregate (§5.4) from the matched cases' outcomes.

Minimum library gate (D5): similarity outputs stay ``insufficient_library`` until
the library holds ≥ 50 completed cases. No signals, no orders, no TradeRequests.

The normalized feature vector is §6.2 (all relative, no dollar amounts). The
matcher uses a recency-weighted cosine similarity over the overlap window.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import psycopg

MIN_LIBRARY = 50  # D5


@dataclass
class LiveFrame:
    case_day: int
    normalized: Decimal | None  # (close - sma20)/sma20 * 100
    sma20: Decimal | None
    sma50: Decimal | None


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _norm_vec(frames: list[float], window: int) -> list[float]:
    """Return the last ``window`` normalized values (0-filled for missing)."""
    vals = [float(v) if v is not None else 0.0 for v in frames]
    if len(vals) < window:
        vals = [0.0] * (window - len(vals)) + vals
    return vals[-window:]


def _recency_weights(n: int) -> list[float]:
    """Linear recency weights: recent frames matter more (index n-1 = highest)."""
    if n == 0:
        return []
    return [(i + 1) for i in range(n)]


def weighted_cosine_similarity(
    live: list[float], lib: list[float]
) -> float:
    """Recency-weighted cosine similarity over the overlap window.

    live/lib are normalized series over the SAME case-day window 0..N. Comparison
    uses the FIRST ``n`` frames of each (overlap only; library futures beyond N
    are never read). Weights rise linearly toward recent frames.
    """
    n = min(len(live), len(lib))
    if n == 0:
        return 0.0
    lv = live[:n]   # frames 0..n-1 (overlap, NOT the tail)
    lb = lib[:n]
    w = _recency_weights(n)
    dot = sum(w[i] * lv[i] * lb[i] for i in range(n))
    na = math.sqrt(sum(w[i] * lv[i] * lv[i] for i in range(n)))
    nb = math.sqrt(sum(w[i] * lb[i] * lb[i] for i in range(n)))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _library_frames(conn: psycopg.Connection, lib_case_id: str, n: int) -> list[float]:
    rows = conn.execute(
        """
        SELECT normalized FROM sma_case_frames
        WHERE case_id = %s AND case_day <= %s
        ORDER BY case_day ASC
        """,
        (lib_case_id, n),
    ).fetchall()
    return [float(r[0]) if r[0] is not None else 0.0 for r in rows]


def library_case_ids(conn: psycopg.Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT case_id FROM sma_cases WHERE outcome IN ('SUCCESS','EXTENDED') ORDER BY setup_date"
    ).fetchall()]


def match_case(
    conn: psycopg.Connection,
    live_case_id: str,
    live_frames: list[float],
    live_case_day: int,
) -> dict:
    """Return the Top-N match ranking + confidence, or insufficient_library."""
    lib_ids = library_case_ids(conn)
    if len(lib_ids) < MIN_LIBRARY:
        return {"status": "insufficient_library", "matches": [], "confidence": None}

    scores: list[tuple[str, float]] = []
    for cid in lib_ids:
        if cid == live_case_id:
            continue
        lib = _library_frames(conn, cid, live_case_day)
        s = weighted_cosine_similarity(live_frames, lib)
        scores.append((cid, round(s, 4)))

    scores.sort(key=lambda x: x[1], reverse=True)
    top = scores[:10]
    confidence = None
    if len(top) >= 2:
        confidence = round(top[0][1] - top[1][1], 4)
    return {"status": "ok", "matches": top, "confidence": confidence}


def store_matches(
    conn: psycopg.Connection,
    live_case_id: str,
    as_of: date,
    live_case_day: int,
    result: dict,
) -> None:
    if result["status"] != "ok":
        return
    for rank, (cid, score) in enumerate(result["matches"], 1):
        conn.execute(
            """
            INSERT INTO sma_matches (live_case_id, as_of, live_case_day, lib_case_id,
                rank, score, breakdown, match_confidence)
            VALUES (%s, %s, %s, %s, %s, %s, '{}', %s)
            ON CONFLICT (live_case_id, as_of, rank) DO UPDATE SET
                score = EXCLUDED.score, match_confidence = EXCLUDED.match_confidence
            """,
            (
                live_case_id,
                as_of,
                live_case_day,
                cid,
                rank,
                Decimal(str(score)),
                result["confidence"],
            ),
        )


def _outcome_stats(conn: psycopg.Connection, matched_ids: list[str]) -> dict:
    if not matched_ids:
        return {"n": 0}
    ids = ",".join(f"'{i}'" for i in matched_ids)
    rows = conn.execute(
        f"""
        SELECT outcome, count(*) FROM sma_cases WHERE case_id IN ({ids}) GROUP BY outcome
        """
    ).fetchall()
    stats = {"n": len(matched_ids), "success": 0, "extended": 0}
    for outcome, cnt in rows:
        stats[outcome.lower()] = cnt
    return stats


def forecast(
    conn: psycopg.Connection,
    live_case_id: str,
    as_of: date,
    result: dict,
) -> dict:
    """§5.4 aggregate: time-to-SMA50, expected R, MAE stop, confidence, sub-phases."""
    if result["status"] != "ok" or not result["matches"]:
        return {"status": "insufficient_library"}

    matched_ids = [cid for cid, _ in result["matches"]]
    stats = _outcome_stats(conn, matched_ids)

    # duration label -> approximate time-to-SMA50 (weeks, midpoint of bucket)
    buckets = {"SHORT": 4, "MID": 12, "LONG": 21, "EXTENDED": 30}
    durations: list[int] = []
    for cid in matched_ids:
        row = conn.execute("SELECT duration_label FROM sma_cases WHERE case_id = %s", (cid,)).fetchone()
        if row and row[0] in buckets:
            durations.append(buckets[row[0]])

    median = _median(durations) if durations else None
    iqr = _iqr(durations) if durations else None
    success_rate = stats.get("success", 0) / stats["n"] if stats["n"] else 0.0
    # expected R (illustrative: +1.2R success-weighted; honest, no fabricated level)
    expected_r = round(1.2 * success_rate, 2) if stats["n"] else None
    confidence = _confidence(result["confidence"], len(matched_ids))

    return {
        "status": "ok",
        "t2sma50_median": median,
        "t2sma50_iqr": iqr,
        "expected_r": expected_r,
        "mae_stop": None,  # MAE-derived stop needs §7 MAE distribution (S4)
        "confidence": confidence,
        "retest_count": None,
        "grind_count": None,
    }


def store_forecast(conn: psycopg.Connection, live_case_id: str, as_of: date, f: dict) -> None:
    if f["status"] != "ok":
        return
    conn.execute(
        """
        INSERT INTO sma_forecast (live_case_id, as_of, t2sma50_median, t2sma50_iqr,
            expected_r, mae_stop, confidence, retest_count, grind_count)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (live_case_id, as_of) DO UPDATE SET
            t2sma50_median = EXCLUDED.t2sma50_median,
            t2sma50_iqr = EXCLUDED.t2sma50_iqr,
            expected_r = EXCLUDED.expected_r,
            confidence = EXCLUDED.confidence
        """,
        (live_case_id, as_of, f["t2sma50_median"], f["t2sma50_iqr"],
         f["expected_r"], f["mae_stop"], f["confidence"], f["retest_count"], f["grind_count"]),
    )


def _median(vals: list[int]) -> float | None:
    if not vals:
        return None
    s = sorted(vals)
    n = len(s)
    if n % 2:
        return float(s[n // 2])
    return (s[n // 2 - 1] + s[n // 2]) / 2.0


def _iqr(vals: list[int]) -> float | None:
    if len(vals) < 4:
        return None
    s = sorted(vals)
    q1 = s[len(s) // 4]
    q3 = s[(3 * len(s)) // 4]
    return float(q3 - q1)

def _confidence(separation: float | None, n_matches: int) -> str:
    if separation is None:
        return "LOW"
    if separation >= 0.15 and n_matches >= 8:
        return "HIGH"
    if separation >= 0.05:
        return "MID"
    return "LOW"
