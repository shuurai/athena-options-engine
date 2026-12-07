-- S2 (C-20261204-6 §34): the completed Case library (§10 tables, §2.3 labels).
-- Built by the parser from real weekly bars + the daily frames. Additive only.
CREATE TABLE sma_cases (
    case_id           text PRIMARY KEY,
    symbol            text NOT NULL,
    version           text NOT NULL,          -- 'sma-weekly-v1'
    setup_date        date NOT NULL,
    trigger_date      date,
    close_date        date,
    outcome           text NOT NULL,          -- SUCCESS / EXTENDED / (open) IN_PROGRESS
    duration_label    text,                   -- SHORT / MID / LONG / EXTENDED
    path              text NOT NULL,          -- CLEAN_DROP / RE_TEST_DROP / GRIND_THEN_DROP / SLOW_GRIND
    hill              text,                   -- SHARP_HILL / WIDE_HILL / DOUBLE_HILL
    environment       text,                   -- HIGH_VIX / LOW_VIX / MARKET_CRASH / SECTOR_ROTATION
    touch_style       text,                   -- PIERCE / STEPS / GAP / UPPER_WICKS
    adjustment_basis  text NOT NULL,
    frames            integer NOT NULL DEFAULT 0,  -- number of case frames recorded
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sma_case_frames (
    case_id         text NOT NULL REFERENCES sma_cases(case_id),
    case_day        integer NOT NULL,          -- 0 = SETUP day; negative pre-trigger (§6.1)
    ts              date NOT NULL,             -- weekly bar Monday (00:00 UTC)
    open            numeric NOT NULL,
    high            numeric NOT NULL,
    low             numeric NOT NULL,
    close           numeric NOT NULL,
    volume          numeric NOT NULL,
    sma20           numeric,
    sma50           numeric,
    sma200          numeric,
    normalized      numeric,                   -- (close - sma20) / sma20 * 100
    preview         boolean NOT NULL DEFAULT false,
    PRIMARY KEY (case_id, case_day)
);

CREATE INDEX sma_cases_symbol ON sma_cases (symbol, setup_date);
CREATE INDEX sma_case_frames_case ON sma_case_frames (case_id, case_day);
