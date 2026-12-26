"""
BG/NBD model wrapper using the `lifetimes` library.

Beta-Geometric / Negative-Binomial Distribution (Fader, Hardie & Lee, 2005)
models two customer behaviours simultaneously:
  • Purchase process  – Poisson with rate λ ~ Gamma(r, α)
  • Dropout process   – Geometric with p ~ Beta(a, b)

This module handles:
  - Training from RFM features stored in PostgreSQL
  - Persistence (joblib) to the artifacts directory
  - Registration in clv.model_registry
  - Prediction of expected purchases over a future horizon
  - P(alive) computation
"""

from __future__ import annotations

import json
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
import pandas as pd
from lifetimes import BetaGeoFitter
from lifetimes.utils import calibration_and_holdout_data
from scipy import stats
from sqlalchemy import text

from clvforge.core.config import settings
from clvforge.db.session import get_sync_session
from clvforge.utils.logger import get_logger

log = get_logger(__name__)

ARTIFACTS_DIR = settings.artifacts_dir
MODEL_NAME = "bgnbd"


# ---------------------------------------------------------------------------
# Load RFM from DB
# ---------------------------------------------------------------------------

def _load_rfm(as_of_date: Optional[str] = None) -> pd.DataFrame:
    """Pull the most recent RFM snapshot from clv.rfm_features."""
    query = text("""
        SELECT
            customer_id::text AS customer_id,
            recency_days,
            frequency,
            monetary_value,
            total_revenue,
            t_days
        FROM clv.rfm_features
        WHERE as_of_date = (
            SELECT MAX(as_of_date)
            FROM clv.rfm_features
            {date_filter}
        )
    """.format(date_filter="WHERE as_of_date <= :as_of" if as_of_date else ""))

    params = {"as_of": as_of_date} if as_of_date else {}
    with get_sync_session() as session:
        rows = session.execute(query, params).fetchall()

    df = pd.DataFrame(rows, columns=["customer_id", "recency_days", "frequency",
                                      "monetary_value", "total_revenue", "t_days"])
    # Cast all numeric columns to float (PostgreSQL returns Decimal types)
    for col in ["recency_days", "frequency", "monetary_value", "total_revenue", "t_days"]:
        df[col] = df[col].astype(float)
    # BG/NBD uses weeks as the time unit (more numerically stable)
    df["recency"] = df["recency_days"] / 7.0
    df["T"] = df["t_days"] / 7.0

    avg_freq = df["frequency"].mean()
    if avg_freq > 50:
        log.warning(
            f"Average frequency={avg_freq:.1f} is very high for BG/NBD. "
            "This usually means transactions have been ingested multiple times. "
            "Consider truncating clv.transactions and re-running ingest once."
        )

    log.info(f"Loaded {len(df):,} RFM rows for BG/NBD training")
    return df


# ---------------------------------------------------------------------------
# Train
# ---------------------------------------------------------------------------

def validate_bgnbd_inputs(df: pd.DataFrame) -> None:
    """Require valid purchase-day RFM for the BG/NBD likelihood."""
    frequency, recency, age = df[["frequency", "recency_days", "t_days"]].to_numpy(dtype=float).T
    if (
        not np.isfinite([frequency, recency, age]).all()
        or (age <= 0).any()
        or (frequency < 0).any()
        or (frequency != np.floor(frequency)).any()
        or (recency < frequency).any()
        or (recency > age).any()
        or ((frequency == 0) != (recency == 0)).any()
    ):
        raise ValueError("Invalid BG/NBD purchase frequency, recency or customer age")


def _fit_with_convergence_check(
    bgf: BetaGeoFitter,
    df: pd.DataFrame,
    penalizer_coef: float,
) -> tuple[BetaGeoFitter, list[str]]:
    """
    Fit bgf and return (fitted_model, list_of_warning_messages).
    Raises RuntimeError if the optimizer did not converge or produced NaN params.
    """
    caught_warnings: list[str] = []
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        bgf.fit(
            frequency=df["frequency"],
            recency=df["recency"],
            T=df["T"],
            weights=None,
            verbose=True,
        )
        caught_warnings = [str(warning.message) for warning in w]

    for msg in caught_warnings:
        log.warning(f"BG/NBD fit warning: {msg}")

    # Hard check: NaN params mean the optimizer wandered off
    if np.any(np.isnan(bgf.params_)):
        raise RuntimeError(
            f"BG/NBD optimizer produced NaN parameters with penalizer={penalizer_coef}. "
            "The model did not converge."
        )

    return bgf, caught_warnings


def train_bgnbd_model(
    model_version: Optional[str] = None,
    penalizer_coef: float = 0.5,
    as_of_date: Optional[str] = None,
) -> BetaGeoFitter:
    """
    Train a BG/NBD model on current RFM data.

    Parameters
    ----------
    model_version : version tag (defaults to UTC timestamp)
    penalizer_coef : L2 regularisation strength (default raised to 0.5 for
        stability on sparse / one-time-buyer-heavy datasets)
    as_of_date : observation date filter (YYYY-MM-DD)

    Returns
    -------
    Fitted BetaGeoFitter instance
    """
    if model_version is None:
        model_version = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")

    df = _load_rfm(as_of_date)
    if df.empty:
        raise RuntimeError("No RFM data available for BG/NBD training")

    validate_bgnbd_inputs(df)

    # Auto-retry with escalating penalizer if the optimizer fails to converge.
    # Each step doubles the regularisation strength until something sticks.
    retry_schedule = [penalizer_coef, penalizer_coef * 2, penalizer_coef * 5, 5.0]
    last_exc: Exception = RuntimeError("No fit attempted")

    for attempt, coef in enumerate(retry_schedule, start=1):
        log.info(
            f"Training BG/NBD (attempt={attempt}/{len(retry_schedule)}, "
            f"penalizer={coef}, n={len(df):,})..."
        )
        bgf = BetaGeoFitter(penalizer_coef=coef)
        try:
            bgf, _ = _fit_with_convergence_check(bgf, df, coef)
            penalizer_coef = coef  # record what actually worked
            break
        except RuntimeError as exc:
            log.warning(f"BG/NBD did not converge with penalizer={coef}: {exc}")
            last_exc = exc
    else:
        raise RuntimeError(
            f"BG/NBD failed to converge after {len(retry_schedule)} attempts "
            f"(penalizers tried: {retry_schedule}). Last error: {last_exc}"
        )

    log.info(f"BG/NBD fitted parameters: {bgf.params_}")

    # Record fit diagnostics for the calibration sample only.
    metrics = _evaluate_bgnbd(bgf, df)
    log.info(f"BG/NBD metrics: {metrics}")

    # Persist artifact
    artifact_path = _save_artifact(bgf, MODEL_NAME, model_version)

    # Register in DB
    _register_model(
        model_name=MODEL_NAME,
        model_version=model_version,
        artifact_path=str(artifact_path),
        training_rows=len(df),
        metrics=metrics,
        hyperparams={"penalizer_coef": penalizer_coef},
    )

    return bgf


def _evaluate_bgnbd(bgf: BetaGeoFitter, df: pd.DataFrame) -> dict:
    """Compare fit diagnostics within the calibration sample."""
    # Predict expected purchases over the observation period T
    df["pred_freq"] = bgf.predict(
        t=df["T"],
        frequency=df["frequency"],
        recency=df["recency"],
        T=df["T"],
    )
    mae = float(np.mean(np.abs(df["pred_freq"] - df["frequency"])))
    corr = float(df[["frequency", "pred_freq"]].corr().iloc[0, 1])

    return {
        "evaluation": "in_sample_diagnostics",
        "temporal_evaluation": "unavailable",
        "in_sample_mae": round(mae, 4) if np.isfinite(mae) else None,
        "freq_corr": round(corr, 4) if np.isfinite(corr) else None,
    }


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------

def load_bgnbd_model(model_version: Optional[str] = None) -> BetaGeoFitter:
    """Load the active (or specified) BG/NBD model from disk."""
    artifact_path = _resolve_artifact(MODEL_NAME, model_version)
    log.info(f"Loading BG/NBD model from {artifact_path}")
    import dill
    with open(artifact_path, "rb") as f:
        return dill.load(f)


# ---------------------------------------------------------------------------
# Predict
# ---------------------------------------------------------------------------

def predict_purchases(
    bgf: BetaGeoFitter,
    rfm_df: pd.DataFrame,
    horizon_days: int = 365,
) -> pd.DataFrame:
    """
    Predict expected number of purchases over `horizon_days`.

    Parameters
    ----------
    bgf      : fitted BetaGeoFitter
    rfm_df   : DataFrame with recency_days, frequency, t_days columns
    horizon_days : future window in days

    Returns
    -------
    rfm_df with added columns: predicted_purchases, alive_probability
    """
    df = rfm_df.copy()
    validate_bgnbd_inputs(df)
    t_weeks = horizon_days / 7.0
    df["recency"] = df["recency_days"] / 7.0
    df["T"] = df["t_days"] / 7.0

    df["predicted_purchases"] = bgf.predict(
        t=t_weeks,
        frequency=df["frequency"],
        recency=df["recency"],
        T=df["T"],
    ).clip(lower=0)

    df["alive_probability"] = bgf.conditional_probability_alive(
        frequency=df["frequency"],
        recency=df["recency"],
        T=df["T"],
    ).clip(0, 1)

    return df


# ---------------------------------------------------------------------------
# Artifact helpers
# ---------------------------------------------------------------------------

def _save_artifact(model, model_name: str, model_version: str) -> Path:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    path = ARTIFACTS_DIR / f"{model_name}_{model_version}.pkl"
    import dill
    with open(path, "wb") as f:
        dill.dump(model, f)
    log.info(f"Saved {model_name} artifact to {path}")
    return path


def _resolve_artifact(model_name: str, model_version: Optional[str]) -> Path:
    if model_version:
        path = ARTIFACTS_DIR / f"{model_name}_{model_version}.pkl"
        if not path.exists():
            raise FileNotFoundError(f"Artifact not found: {path}")
        return path

    # Fetch active version from DB
    with get_sync_session() as session:
        row = session.execute(
            text("""
                SELECT artifact_path FROM clv.model_registry
                WHERE model_name = :name AND is_active = TRUE
                ORDER BY trained_at DESC LIMIT 1
            """),
            {"name": model_name},
        ).fetchone()

    if row is None:
        files = sorted(ARTIFACTS_DIR.glob(f"{model_name}_*.pkl"), reverse=True)
        if not files:
            raise FileNotFoundError(f"No {model_name} artifact found in {ARTIFACTS_DIR}")
        return files[0]

    return Path(row[0])


def _register_model(
    model_name: str,
    model_version: str,
    artifact_path: str,
    training_rows: int,
    metrics: dict,
    hyperparams: dict,
) -> None:
    with get_sync_session() as session:
        # Deactivate previous versions of this model
        session.execute(
            text("UPDATE clv.model_registry SET is_active = FALSE WHERE model_name = :name"),
            {"name": model_name},
        )
        session.execute(
            text("""
                INSERT INTO clv.model_registry
                    (model_name, model_version, artifact_path, training_rows, metrics, hyperparams, is_active)
                VALUES (:name, :version, :path, :rows, CAST(:metrics AS jsonb), CAST(:hp AS jsonb), TRUE)
                ON CONFLICT (model_name, model_version)
                DO UPDATE SET
                    artifact_path = EXCLUDED.artifact_path,
                    training_rows = EXCLUDED.training_rows,
                    metrics       = EXCLUDED.metrics,
                    hyperparams   = EXCLUDED.hyperparams,
                    is_active     = TRUE,
                    trained_at    = now()
            """),
            {
                "name": model_name,
                "version": model_version,
                "path": artifact_path,
                "rows": training_rows,
                "metrics": json.dumps(metrics),
                "hp": json.dumps(hyperparams),
            },
        )
    log.info(f"Registered {model_name} v{model_version} in model_registry")
