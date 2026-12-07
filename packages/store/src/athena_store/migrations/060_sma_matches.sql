-- S3 (C-20261204-7 §34): daily similarity snapshot + no signals table yet.
-- sma_matches: one daily snapshot per live case → Top-N library case ids + scores.
-- sma_signals (TradeRequest payloads) is deliberately deferred to S5 (§22.3/S1 froze
-- it; S3 records matches + forecast only, no orders).
CREATE TABLE sma_matches (
    live_case_id    text NOT NULL,
    as_of           date NOT NULL,
    live_case_day   integer NOT NULL,       -- frames compared (0..N)
    lib_case_id     text NOT NULL REFERENCES sma_cases(case_id),
    rank            integer NOT NULL,       -- 1 = most similar
    score           numeric NOT NULL,       -- weighted cosine similarity (0..1)
    breakdown       text NOT NULL,          -- per-frame distances + weights (JSON)
    match_confidence numeric,               -- top-1 - top-2 separation
    computed_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (live_case_id, as_of, rank)
);

CREATE TABLE sma_forecast (
    live_case_id     text NOT NULL,
    as_of            date NOT NULL,
    t2sma50_median   numeric,              -- time-to-SMA50, median weeks
    t2sma50_iqr      numeric,              -- interquartile range
    expected_r       numeric,              -- similarity-weighted expected R
    mae_stop         numeric,              -- MAE-derived stop (percent)
    confidence       text NOT NULL,        -- LOW / MID / HIGH
    retest_count     numeric,              -- expected RE_TEST count
    grind_count      numeric,              -- expected GRIND count
    computed_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (live_case_id, as_of)
);

CREATE INDEX sma_matches_live ON sma_matches (live_case_id, as_of);
