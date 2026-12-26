-- One row per customer from the newest scoring transaction
CREATE OR REPLACE VIEW clv.v_latest_clv AS
WITH latest AS (
    SELECT predicted_at, model_version, horizon_days
    FROM clv.clv_predictions
    ORDER BY predicted_at DESC, prediction_id DESC
    LIMIT 1
)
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
    p.ensemble_clv,
    p.horizon_days,
    p.scoring_as_of,
    p.annual_discount_rate
FROM clv.clv_predictions p
JOIN latest l USING (predicted_at, model_version, horizon_days)
JOIN clv.customers  c  ON c.customer_id  = p.customer_id
LEFT JOIN clv.channels ch ON ch.channel_id = c.channel_id
LEFT JOIN clv.regions   r  ON r.region_id   = c.region_id
LEFT JOIN clv.segments  s  ON s.segment_id  = p.segment_id
ORDER BY p.customer_id, p.prediction_id DESC;
