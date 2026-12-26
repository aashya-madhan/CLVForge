-- Add provenance to future forecasts. Existing predictions retain unknown provenance.
BEGIN;
ALTER TABLE clv.clv_predictions
    ADD COLUMN IF NOT EXISTS scoring_as_of DATE,
    ADD COLUMN IF NOT EXISTS annual_discount_rate NUMERIC;
\ir latest_clv.sql
COMMIT;
