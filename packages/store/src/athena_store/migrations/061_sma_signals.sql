-- S5 (C-20261204-8 §34): TradeRequest payloads + risk/exposure.
-- sma_signals: one row per SMA entry signal, linked to an existing draft id once
-- approved. Zero orders are placed without approval (§7.3, §12 S5).
CREATE TABLE sma_signals (
    signal_id        text PRIMARY KEY,
    live_case_id     text NOT NULL,
    symbol           text NOT NULL,
    direction        text NOT NULL,          -- SHORT (strategy is short-only)
    entry            numeric NOT NULL,
    stop             numeric NOT NULL,       -- MAE-derived
    tp_zone          numeric,                -- SMA50 path
    qty              integer NOT NULL,
    notional         numeric NOT NULL,
    risk             numeric NOT NULL,       -- |entry - stop| * qty (1R)
    heat             numeric NOT NULL,       -- risk / NAV
    beta_notional    numeric,                -- notional * beta(SPY)
    entry_method     text NOT NULL,          -- GTC_LIMIT / MARKET_FALLBACK
    top3_matches     text NOT NULL,          -- JSON: [{case_id, score}]
    expected_r       numeric,
    expected_dur     text,
    red_flags        text[] NOT NULL DEFAULT '{}',
    draft_id         text,                   -- filled once approved; NULL = not yet
    status           text NOT NULL,          -- PENDING / APPROVED / REJECTED / AMENDED
    computed_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (live_case_id, symbol)
);

CREATE INDEX sma_signals_status ON sma_signals (status, computed_at DESC);
