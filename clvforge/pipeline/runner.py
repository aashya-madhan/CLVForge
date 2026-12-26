"""
Pipeline runner – orchestrates the full CLVForge ETL + feature engineering
cycle. Can be invoked as a module or via the CLI.

Stages
──────
1. Ingest raw data files into PostgreSQL
2. Compute RFM features
3. Compute cohort retention metrics
4. Train BG/NBD + Gamma-Gamma models          (→ Task 6)
5. Train XGBoost CLV model                    (→ Task 7)
6. Score all customers and write predictions
7. Update segment assignments

Usage
─────
    python -m clvforge.pipeline.runner --full
    python -m clvforge.pipeline.runner --ingest --file data/raw/tx.csv
    python -m clvforge.pipeline.runner --score-only
"""

from __future__ import annotations

import sys
import time
import traceback
from datetime import date, datetime, timezone
from functools import wraps
from pathlib import Path
from typing import Optional

import typer
from loguru import logger
from sqlalchemy import text

from clvforge.core.config import settings
from clvforge.db.session import get_sync_session
from clvforge.pipeline.data_loader import UnsupportedImport, ingest_file
from clvforge.pipeline.features import (
    compute_cohort_retention,
    compute_rfm,
    load_transactions,
    save_cohort_metrics,
    save_rfm_features,
)
from clvforge.utils.logger import get_logger

log = get_logger(__name__)
app = typer.Typer(name="clvforge-pipeline", add_completion=False)


# ---------------------------------------------------------------------------
# Pipeline run audit helpers
# ---------------------------------------------------------------------------

def _start_run(run_name: str) -> int:
    with get_sync_session() as session:
        result = session.execute(
            text("""
                INSERT INTO clv.pipeline_runs (run_name, status)
                VALUES (:name, 'running')
                RETURNING run_id
            """),
            {"name": run_name},
        )
        return result.scalar_one()


def _finish_run(
    run_id: int,
    status: str,
    rows_ingested: Optional[int] = None,
    rows_scored: Optional[int] = None,
    error_msg: Optional[str] = None,
) -> None:
    with get_sync_session() as session:
        session.execute(
            text("""
                UPDATE clv.pipeline_runs
                SET finished_at    = now(),
                    status         = :status,
                    rows_ingested  = :ingested,
                    rows_scored    = :scored,
                    error_msg      = :error
                WHERE run_id = :run_id
            """),
            {
                "run_id": run_id,
                "status": status,
                "ingested": rows_ingested,
                "scored": rows_scored,
                "error": error_msg,
            },
        )


# ---------------------------------------------------------------------------
# Individual pipeline stages
# ---------------------------------------------------------------------------

def stage_ingest(file_path: Optional[str] = None, generate_synthetic: bool = False) -> int:
    """Stage 1 – Ingest raw data. Returns total transaction count."""
    if generate_synthetic or file_path is None:
        log.info("Generating synthetic data...")
        from clvforge.pipeline.synthetic import save_synthetic_csv
        file_path = save_synthetic_csv()

    log.info(f"Ingesting file: {file_path}")
    result = ingest_file(file_path)
    log.info(f"Ingestion complete: {result}")
    return result["transactions"]


def stage_features(as_of_date: Optional[date] = None, min_t_days: Optional[int] = None) -> int:
    """Stage 2+3 – Compute RFM and cohort metrics. Returns rows written."""
    if min_t_days is None:
        min_t_days = settings.bgnbd_min_t_days

    log.info("Loading transactions for feature engineering...")
    as_of_date = as_of_date or date.today()
    df_tx = load_transactions(as_of_date=as_of_date)

    if df_tx.empty:
        log.warning("No transactions found – skipping feature engineering")
        return 0

    log.info("Computing RFM features...")
    rfm_df = compute_rfm(df_tx, as_of_date=as_of_date, min_t_days=min_t_days)
    rfm_rows = save_rfm_features(rfm_df, as_of_date=as_of_date)

    log.info("Computing cohort retention metrics...")
    verified_end = settings.transaction_observed_through or df_tx["order_date"].max().date()
    cohort_df = compute_cohort_retention(df_tx, observed_through=min(as_of_date, verified_end))
    cohort_rows = save_cohort_metrics(cohort_df)

    return rfm_rows + cohort_rows


def stage_train_models(
    model_version: Optional[str] = None,
    penalizer_coef: Optional[float] = None,
    as_of_date: Optional[date] = None,
) -> str:
    """Stage 4+5 – Train BG/NBD, Gamma-Gamma, XGBoost models."""
    from clvforge.models.bgnbd import train_bgnbd_model
    from clvforge.models.gamma_gamma import train_gamma_gamma_model
    from clvforge.models.xgb_clv import train_xgb_model

    if model_version is None:
        model_version = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")
    if penalizer_coef is None:
        penalizer_coef = settings.bgnbd_penalizer_coef

    log.info(f"Training models (version={model_version}, bgnbd_penalizer={penalizer_coef})...")

    cutoff = as_of_date.isoformat() if as_of_date else None
    train_bgnbd_model(model_version=model_version, penalizer_coef=penalizer_coef, as_of_date=cutoff)
    train_gamma_gamma_model(model_version=model_version, as_of_date=cutoff)
    from clvforge.models.feature_store import TemporalEvaluationUnavailable

    try:
        train_xgb_model(
            model_version=model_version,
            observed_through=min(as_of_date, settings.transaction_observed_through)
            if as_of_date and settings.transaction_observed_through
            else settings.transaction_observed_through,
            horizon_days=settings.clv_default_horizon_days,
        )
    except TemporalEvaluationUnavailable as exc:
        log.warning(f"XGBoost temporal evaluation unavailable: {exc}")

    return model_version


def stage_score(model_version: Optional[str] = None, as_of_date: Optional[date] = None) -> int:
    """Stage 6 – Score all customers. Returns number of predictions written."""
    from clvforge.models.scorer import score_all_customers

    log.info("Scoring customers...")
    rows = score_all_customers(
        artifact_version=model_version,
        as_of_date=as_of_date,
        discount_rate=settings.clv_annual_discount_rate,
        horizon_days=settings.clv_default_horizon_days,
    )
    log.info(f"Scored {rows:,} customers")
    return rows


def stage_segment(as_of_date: Optional[date] = None) -> None:
    """Stage 7 – Assign RFM segments to customers."""
    from clvforge.models.segmentation import assign_segments
    log.info("Assigning customer segments...")
    assign_segments(as_of_date)


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

def _exclusive_pipeline(command):
    """Hold one database transaction lock across the CLI command's stage commits."""
    @wraps(command)
    def run(*args, **kwargs):
        with get_sync_session() as lock_session:
            acquired = lock_session.execute(
                text("SELECT pg_try_advisory_xact_lock(1129076294)")
            ).scalar_one()
            if not acquired:
                typer.echo("Another CLVForge CLI pipeline is running.", err=True)
                raise typer.Exit(code=1)
            return command(*args, **kwargs)

    return run


@app.command()
@_exclusive_pipeline
def full(
    file: Optional[str] = typer.Option(None, "--file", "-f", help="Path to raw transaction file"),
    synthetic: bool = typer.Option(False, "--synthetic", help="Generate synthetic data"),
    model_version: Optional[str] = typer.Option(None, "--model-version", "-m"),
    as_of: Optional[str] = typer.Option(None, "--as-of", help="Observation date YYYY-MM-DD"),
    penalizer_coef: Optional[float] = typer.Option(
        None, "--penalizer", help="BG/NBD L2 penalizer (overrides BGNBD_PENALIZER_COEF in .env)"
    ),
    min_t_days: Optional[int] = typer.Option(
        None, "--min-t-days", help="Min customer age in days for BG/NBD training (overrides BGNBD_MIN_T_DAYS)"
    ),
) -> None:
    """Run the complete CLVForge pipeline end-to-end."""
    as_of_date = date.fromisoformat(as_of) if as_of else date.today()
    run_id = _start_run("full_pipeline")
    t0 = time.perf_counter()
    rows_ingested = rows_scored = 0

    try:
        rows_ingested = stage_ingest(file_path=file, generate_synthetic=synthetic or file is None)
        stage_features(as_of_date=as_of_date, min_t_days=min_t_days)
        mv = stage_train_models(
            model_version=model_version, penalizer_coef=penalizer_coef, as_of_date=as_of_date
        )
        rows_scored = stage_score(model_version=mv, as_of_date=as_of_date)
        stage_segment(as_of_date)

        elapsed = time.perf_counter() - t0
        log.info(f"Full pipeline complete in {elapsed:.1f}s")
        _finish_run(run_id, "success", rows_ingested=rows_ingested, rows_scored=rows_scored)

    except Exception as exc:
        _finish_run(run_id, "failed", error_msg=traceback.format_exc())
        log.error(f"Pipeline failed: {exc}")
        log.error(traceback.format_exc())
        raise typer.Exit(code=1)


@app.command()
@_exclusive_pipeline
def ingest(
    file: str = typer.Argument(..., help="Path to raw CSV or Parquet file"),
) -> None:
    """Ingest a single raw transaction file."""
    run_id = _start_run("ingest_only")
    try:
        rows = stage_ingest(file_path=file)
        _finish_run(run_id, "success", rows_ingested=rows)
    except UnsupportedImport as exc:
        _finish_run(run_id, "failed", error_msg=str(exc))
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    except Exception as exc:
        _finish_run(run_id, "failed", error_msg=str(exc))
        raise typer.Exit(code=1) from exc


@app.command(name="score-only")
@_exclusive_pipeline
def score_only(
    model_version: Optional[str] = typer.Option(None, "--model-version", "-m"),
) -> None:
    """Re-score customers using latest or specified model version."""
    run_id = _start_run("score_only")
    try:
        rows = stage_score(model_version=model_version)
        _finish_run(run_id, "success", rows_scored=rows)
    except Exception as exc:
        _finish_run(run_id, "failed", error_msg=str(exc))
        raise typer.Exit(code=1)


@app.command()
@_exclusive_pipeline
def features(
    as_of: Optional[str] = typer.Option(None, "--as-of"),
) -> None:
    """Recompute RFM features and cohort metrics only."""
    as_of_date = date.fromisoformat(as_of) if as_of else date.today()
    stage_features(as_of_date=as_of_date)


if __name__ == "__main__":
    app()
