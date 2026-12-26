# Scoring metadata migration

New forecasts record the RFM snapshot date and effective annual discount rate. The
reporting view adds those columns plus the existing forecast horizon. Historical
rows retain unknown snapshot and discount metadata. Customer RFM for those rows is
unavailable until a fresh score batch is created.

## Forward plan

1. Capture the current database backup, a schema-only dump of the analytics view
   and its grants, and the active application and model artifacts. Record a before
   snapshot of batch counts, forecast coverage and cohort counts.
2. Rehearse on a disposable copy. Pause local pipeline writers and keep the demo
   private until verification is complete.
3. Run `psql -X -v ON_ERROR_STOP=1 -f sql/migrate_scoring_metadata.sql` as the
   authorized schema owner. The transaction appends two nullable columns and
   replaces the view with three additional trailing columns. It keeps the existing
   rows, columns and view grants. Do not re-run schema bootstrap or seed files on
   an existing database to apply this change.
4. Refresh the staging application and re-score with updated models and a verified
   UTC cutoff. Existing customers should not be re-imported to refresh scores.
   Recompute features and retrain from the existing authorized transaction history.
5. Verify the portfolio has at most one row per customer in one scoring batch.
   Confirm individual RFM timestamps match that batch even after computing a newer
   feature snapshot. Recheck the reader role, read-only transactions and absence of
   administrative routes before enabling public access. Publish only synthetic data.

## Rollback

If the migration transaction fails, PostgreSQL rolls back its schema changes.
If application verification fails after the migration, route traffic back to the
previous reviewed application and restore its configuration and artifacts. Leave
the additive columns and view fields in place. Earlier readers named existing
columns explicitly and can still use them. If reporting semantics must also be
restored, reapply the saved select logic in a reviewed transaction with the same
public column names and types, including trailing compatibility columns. Keep
all historical and newly scored rows available for audit. A rollback does not
delete predictions or alter customer data.

The Phase B verification used a freshly initialized disposable database. The
migration was not applied to an existing database.
