-- S1 (C-20261204-1 §34): daily suitability verdicts for the SMA universe (§22 R9).
-- Weekly bars reuse market_bars with source='ib-weekly' (§22 R1) — no new bars table,
-- no schema change to market_bars. This migration adds exactly one new table.
CREATE TABLE sma_universe_verdicts (
    symbol            text NOT NULL,
    as_of             date NOT NULL,
    tier              text NOT NULL,          -- core/t1/t2/t3/t4/t5
    scope             text NOT NULL,          -- active/watch_only/optional
    suitable          boolean NOT NULL,
    reasons           text[] NOT NULL DEFAULT '{}',  -- §2.4 + §15.2 codes
    score_weight      numeric NOT NULL DEFAULT 1.0,  -- 0.5 for t5 when enabled
    weekly_bars       integer NOT NULL DEFAULT 0,
    daily_bars        integer NOT NULL DEFAULT 0,
    adjustment_basis  text,
    sma20             numeric, sma50 numeric, sma20_slope3w numeric,
    adv_usd           numeric, borrow_fee_pct numeric, short_locate boolean,
    earnings_next     date,
    computed_at       timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (symbol, as_of)
);
