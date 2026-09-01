-- =============================================================================
-- CLVForge – Core Schema
-- Run order: 02 (after init.sql)
-- =============================================================================

SET search_path TO clv, public;

-- ---------------------------------------------------------------------------
-- Lookup / dimension tables
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.channels (
    channel_id   SMALLSERIAL PRIMARY KEY,
    channel_name VARCHAR(60) NOT NULL UNIQUE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS clv.segments (
    segment_id   SMALLSERIAL PRIMARY KEY,
    segment_name VARCHAR(60) NOT NULL UNIQUE,   -- e.g. "champions", "at_risk"
    description  TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS clv.regions (
    region_id   SMALLSERIAL PRIMARY KEY,
    region_name VARCHAR(80) NOT NULL UNIQUE,
    country     VARCHAR(80),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Customers
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.customers (
    customer_id      UUID         PRIMARY KEY DEFAULT uuid_generate_v4(),
    external_id      VARCHAR(120) UNIQUE,                  -- source-system key
    email            VARCHAR(254),
    channel_id       SMALLINT     REFERENCES clv.channels(channel_id),
    region_id        SMALLINT     REFERENCES clv.regions(region_id),
    acquired_at      TIMESTAMPTZ  NOT NULL,
    cohort_month     DATE         NOT NULL,                 -- first day of acquisition month
    is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_customers_cohort_month ON clv.customers(cohort_month);
CREATE INDEX IF NOT EXISTS idx_customers_channel      ON clv.customers(channel_id);
CREATE INDEX IF NOT EXISTS idx_customers_region       ON clv.customers(region_id);

-- ---------------------------------------------------------------------------
-- Transactions / Orders
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.transactions (
    transaction_id   UUID         PRIMARY KEY DEFAULT uuid_generate_v4(),
    customer_id      UUID         NOT NULL REFERENCES clv.customers(customer_id) ON DELETE CASCADE,
    order_date       TIMESTAMPTZ  NOT NULL,
    revenue          NUMERIC(14,4) NOT NULL CHECK (revenue >= 0),
    quantity         INTEGER       NOT NULL DEFAULT 1 CHECK (quantity > 0),
    product_category VARCHAR(120),
    channel_id       SMALLINT      REFERENCES clv.channels(channel_id),
    region_id        SMALLINT      REFERENCES clv.regions(region_id),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_transactions_customer   ON clv.transactions(customer_id);
CREATE INDEX IF NOT EXISTS idx_transactions_order_date ON clv.transactions(order_date DESC);
CREATE INDEX IF NOT EXISTS idx_transactions_cohort     ON clv.transactions(customer_id, order_date);

-- ---------------------------------------------------------------------------
-- Cohort summary (pre-aggregated per cohort×period)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.cohort_metrics (
    cohort_metrics_id BIGSERIAL    PRIMARY KEY,
    cohort_month      DATE         NOT NULL,
    period_month      DATE         NOT NULL,              -- observation month
    periods_since     SMALLINT     NOT NULL,              -- 0 = acquisition month
    customers_start   INTEGER      NOT NULL,
    customers_active  INTEGER      NOT NULL,
    retention_rate    NUMERIC(6,4),
    total_revenue     NUMERIC(18,4),
    avg_order_value   NUMERIC(14,4),
    avg_frequency     NUMERIC(10,4),
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    UNIQUE (cohort_month, period_month)
);

CREATE INDEX IF NOT EXISTS idx_cohort_metrics_cohort ON clv.cohort_metrics(cohort_month);

-- ---------------------------------------------------------------------------
-- RFM feature table (per-customer, computed by pipeline)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.rfm_features (
    rfm_id           BIGSERIAL    PRIMARY KEY,
    customer_id      UUID         NOT NULL REFERENCES clv.customers(customer_id),
    as_of_date       DATE         NOT NULL,
    recency_days     INTEGER      NOT NULL,               -- days since last purchase
    frequency        INTEGER      NOT NULL,               -- number of repeat transactions
    monetary_value   NUMERIC(14,4) NOT NULL,              -- avg order value (for Gamma-Gamma)
    total_revenue    NUMERIC(18,4) NOT NULL,
    t_days           INTEGER      NOT NULL,               -- customer age in days
    UNIQUE (customer_id, as_of_date)
);

CREATE INDEX IF NOT EXISTS idx_rfm_customer   ON clv.rfm_features(customer_id);
CREATE INDEX IF NOT EXISTS idx_rfm_as_of_date ON clv.rfm_features(as_of_date DESC);

-- ---------------------------------------------------------------------------
-- CLV predictions (probabilistic BG/NBD + Gamma-Gamma)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.clv_predictions (
    prediction_id         BIGSERIAL    PRIMARY KEY,
    customer_id           UUID         NOT NULL REFERENCES clv.customers(customer_id),
    model_version         VARCHAR(40)  NOT NULL,
    predicted_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    horizon_days          INTEGER      NOT NULL,          -- e.g. 365 for 1-year CLV
    predicted_purchases   NUMERIC(10,4),
    predicted_clv         NUMERIC(14,4) NOT NULL,
    predicted_clv_90d     NUMERIC(14,4),
    predicted_clv_180d    NUMERIC(14,4),
    predicted_clv_365d    NUMERIC(14,4),
    alive_probability     NUMERIC(6,4),                  -- P(alive) from BG/NBD
    churn_risk            VARCHAR(10)  CHECK (churn_risk IN ('low','medium','high')),
    segment_id            SMALLINT     REFERENCES clv.segments(segment_id),
    xgb_clv               NUMERIC(14,4),                 -- XGBoost model output
    ensemble_clv          NUMERIC(14,4),                 -- blended prediction
    UNIQUE (customer_id, model_version, predicted_at)
);

CREATE INDEX IF NOT EXISTS idx_clv_pred_customer ON clv.clv_predictions(customer_id);
CREATE INDEX IF NOT EXISTS idx_clv_pred_version  ON clv.clv_predictions(model_version);
CREATE INDEX IF NOT EXISTS idx_clv_pred_segment  ON clv.clv_predictions(segment_id);

-- ---------------------------------------------------------------------------
-- Model registry
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.model_registry (
    model_id         SERIAL       PRIMARY KEY,
    model_name       VARCHAR(80)  NOT NULL,               -- e.g. "bgnbd", "gg", "xgb_clv"
    model_version    VARCHAR(40)  NOT NULL,
    artifact_path    TEXT         NOT NULL,               -- path inside container / S3 URI
    trained_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    training_rows    INTEGER,
    metrics          JSONB,                               -- MAE, RMSE, Gini, etc.
    hyperparams      JSONB,
    is_active        BOOLEAN      NOT NULL DEFAULT FALSE,
    notes            TEXT,
    UNIQUE (model_name, model_version)
);

-- ---------------------------------------------------------------------------
-- Pipeline run audit log
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.pipeline_runs (
    run_id        BIGSERIAL    PRIMARY KEY,
    run_name      VARCHAR(120) NOT NULL,
    started_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    status        VARCHAR(20)  NOT NULL DEFAULT 'running'
                                CHECK (status IN ('running','success','failed','cancelled')),
    rows_ingested INTEGER,
    rows_scored   INTEGER,
    error_msg     TEXT,
    metadata      JSONB
);

-- ---------------------------------------------------------------------------
-- Segment history (slowly changing)
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clv.customer_segment_history (
    history_id   BIGSERIAL    PRIMARY KEY,
    customer_id  UUID         NOT NULL REFERENCES clv.customers(customer_id),
    segment_id   SMALLINT     NOT NULL REFERENCES clv.segments(segment_id),
    valid_from   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    valid_to     TIMESTAMPTZ,                             -- NULL = current record
    assigned_by  VARCHAR(40)  NOT NULL DEFAULT 'pipeline'
);

CREATE INDEX IF NOT EXISTS idx_seg_hist_customer ON clv.customer_segment_history(customer_id);

-- ---------------------------------------------------------------------------
-- Trigger: auto-update customers.updated_at
-- ---------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION clv.set_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_customers_updated_at ON clv.customers;
CREATE TRIGGER trg_customers_updated_at
    BEFORE UPDATE ON clv.customers
    FOR EACH ROW EXECUTE FUNCTION clv.set_updated_at();

-- ---------------------------------------------------------------------------
-- Views
-- ---------------------------------------------------------------------------

-- Latest CLV per customer
CREATE OR REPLACE VIEW clv.v_latest_clv AS
SELECT DISTINCT ON (p.customer_id)
    c.customer_id,
    c.external_id,
    c.cohort_month,
    c.acquired_at,
    ch.channel_name,
    r.region_name,
    s.segment_name,
    p.model_version,
    p.predicted_at,
    p.predicted_clv,
    p.predicted_clv_90d,
    p.predicted_clv_180d,
    p.predicted_clv_365d,
    p.alive_probability,
    p.churn_risk,
    p.ensemble_clv
FROM clv.clv_predictions p
JOIN clv.customers  c  ON c.customer_id  = p.customer_id
LEFT JOIN clv.channels ch ON ch.channel_id = c.channel_id
LEFT JOIN clv.regions   r  ON r.region_id   = c.region_id
LEFT JOIN clv.segments  s  ON s.segment_id  = p.segment_id
ORDER BY p.customer_id, p.predicted_at DESC;

-- Cohort retention heatmap data
CREATE OR REPLACE VIEW clv.v_cohort_retention AS
SELECT
    cohort_month,
    periods_since,
    ROUND(retention_rate * 100, 2) AS retention_pct,
    avg_order_value,
    total_revenue
FROM clv.cohort_metrics
ORDER BY cohort_month, periods_since;

-- Revenue by cohort × channel
CREATE OR REPLACE VIEW clv.v_cohort_channel_revenue AS
SELECT
    c.cohort_month,
    ch.channel_name,
    DATE_TRUNC('month', t.order_date)::DATE AS revenue_month,
    COUNT(DISTINCT t.customer_id)           AS active_customers,
    SUM(t.revenue)                          AS total_revenue,
    AVG(t.revenue)                          AS avg_revenue
FROM clv.transactions t
JOIN clv.customers  c  ON c.customer_id  = t.customer_id
LEFT JOIN clv.channels ch ON ch.channel_id = c.channel_id
GROUP BY c.cohort_month, ch.channel_name, DATE_TRUNC('month', t.order_date)::DATE;
