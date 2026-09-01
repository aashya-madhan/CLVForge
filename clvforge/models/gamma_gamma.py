"""
Gamma-Gamma spend model (Fader & Hardie, 2013).

Estimates the conditional expected average transaction value for active
customers and, combined with BG/NBD purchase predictions, produces
Customer Lifetime Value estimates over multiple horizons.

The model assumes:
    • Monetary value of each transaction ~ Gamma(p, v) where v ~ Gamma(q, γ)
    • Monetary value is independent of purchase frequency
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

import joblib
import numpy as np
import pandas as pd
from lifetimes import GammaGammaFitter
from sqlalchemy import text

from clvforge.db.session import get_sync_session
from clvforge.models.bgnbd import (
    _load_rfm,
    _register_model,
    _resolve_artifact,
    _save_artifact,
)
from clvforge.utils.logger import get_logger

log = get_logger(__name__)

MODEL_NAME = "gamma_gamma"

# Discount rate for CLV NPV calculation (annual)
ANNUAL_DISCOUNT_RATE = 0.10


# ---------------------------------------------------------------------------
# Train
# ---------------------------------------------------------------------------

def train_gamma_gamma_model(
    model_version: Optional[str] = None,
    penalizer_coef: float = 0.1,
    as_of_date: Optional[str] = None,
) -> GammaGammaFitter:
    """
    Train the Gamma-Gamma spend model.

    Only customers with frequency > 0 (repeat purchasers) are used
    to satisfy the model's conditional independence assumption.

    Returns
    -------
    Fitted GammaGammaFitter instance
    """

    if model_version is None:
        model_version = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")

    df = _load_rfm(as_of_date)

    if df.empty:
        raise RuntimeError("No RFM data available for Gamma-Gamma training")

    # Filter to repeat purchasers only
    repeat = df[df["frequency"] > 0].copy()

    log.info(
        f"Gamma-Gamma training on {len(repeat):,} repeat purchasers"
    )

    # Validate correlation assumption:
    # frequency ⊥ monetary_value
    corr = repeat[["frequency", "monetary_value"]].corr().iloc[0, 1]

    if abs(corr) > 0.3:
        log.warning(
            f"Frequency–monetary correlation = {corr:.3f} (>0.3). "
            "Gamma-Gamma independence assumption may be violated."
        )
    else:
        log.info(
            f"Frequency–monetary correlation = {corr:.3f} ✓"
        )

    ggf = GammaGammaFitter(
        penalizer_coef=penalizer_coef
    )

    ggf.fit(
        frequency=repeat["frequency"],
        monetary_value=repeat["monetary_value"],
    )

    log.info(
        f"Gamma-Gamma fitted: "
        f"p={ggf.params_['p']:.4f}, "
        f"q={ggf.params_['q']:.4f}, "
        f"v={ggf.params_['v']:.4f}"
    )

    metrics = _evaluate_gg(ggf, repeat)

    log.info(
        f"Gamma-Gamma metrics: {metrics}"
    )

    artifact_path = _save_artifact(
        ggf,
        MODEL_NAME,
        model_version
    )

    _register_model(
        model_name=MODEL_NAME,
        model_version=model_version,
        artifact_path=str(artifact_path),
        training_rows=len(repeat),
        metrics=metrics,
        hyperparams={
            "penalizer_coef": penalizer_coef
        },
    )

    return ggf


def _evaluate_gg(
    ggf: GammaGammaFitter,
    df: pd.DataFrame
) -> dict:
    """In-sample MAE of predicted vs actual monetary value."""

    pred = ggf.conditional_expected_average_profit(
        frequency=df["frequency"],
        monetary_value=df["monetary_value"],
    )

    mae = float(
        np.mean(
            np.abs(
                pred - df["monetary_value"]
            )
        )
    )

    mape = float(
        np.mean(
            np.abs(
                (
                    pred - df["monetary_value"]
                )
                / df["monetary_value"].clip(lower=1)
            )
        )
    )

    ll = float(
        getattr(ggf, "log_likelihood_", None)
        or getattr(ggf, "_log_likelihood", None)
        or 0.0
    )

    return {
        "log_likelihood": round(ll, 4),
        "monetary_mae": round(mae, 4),
        "monetary_mape": round(mape, 4),
    }


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------

def load_gamma_gamma_model(
    model_version: Optional[str] = None
) -> GammaGammaFitter:
    """Load the active (or specified) Gamma-Gamma model from disk."""

    artifact_path = _resolve_artifact(
        MODEL_NAME,
        model_version
    )

    log.info(
        f"Loading Gamma-Gamma model from {artifact_path}"
    )

    import dill

    with open(artifact_path, "rb") as f:
        return dill.load(f)


# ---------------------------------------------------------------------------
# CLV computation
# ---------------------------------------------------------------------------

def compute_clv(
    ggf: GammaGammaFitter,
    bgf,
    rfm_df: pd.DataFrame,
    horizon_days: int = 365,
    discount_rate: float = ANNUAL_DISCOUNT_RATE,
) -> pd.DataFrame:
    """
    Compute Customer Lifetime Value using BG/NBD + Gamma-Gamma.

    Produces:
        predicted_clv
        predicted_clv_90d
        predicted_clv_180d
        predicted_clv_365d
        predicted_purchases
        alive_probability
        expected_avg_spend

    All monetary inputs/outputs are explicitly converted to float to avoid
    PostgreSQL Decimal / NumPy object dtype problems.
    """

    from clvforge.models.bgnbd import predict_purchases

    df = rfm_df.copy()

    # ------------------------------------------------------------------
    # Ensure numerical columns are real float64 values.
    # PostgreSQL NUMERIC columns can arrive as Decimal objects.
    # ------------------------------------------------------------------
    numeric_cols = [
        "recency_days",
        "frequency",
        "monetary_value",
        "total_revenue",
        "t_days",
    ]

    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)

    # Replace invalid input values before calling lifetimes.
    df[numeric_cols] = (
        df[numeric_cols]
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
    )

    # BG/NBD uses weeks.
    df["recency"] = df["recency_days"] / 7.0
    df["T"] = df["t_days"] / 7.0

    # Prevent invalid RFM relationships.
    df["recency"] = df["recency"].clip(lower=0)
    df["T"] = df["T"].clip(lower=0)

    # Recency cannot be greater than T.
    df["recency"] = np.minimum(df["recency"], df["T"])

    df["frequency"] = df["frequency"].clip(lower=0)
    df["monetary_value"] = df["monetary_value"].clip(lower=0)

    # ------------------------------------------------------------------
    # Expected average spend
    # ------------------------------------------------------------------
    df["expected_avg_spend"] = df["monetary_value"].astype(float)

    has_repeat = df["frequency"] > 0

    if has_repeat.any():
        repeat_freq = df.loc[has_repeat, "frequency"].astype(float)
        repeat_monetary = df.loc[has_repeat, "monetary_value"].astype(float)

        expected_spend = ggf.conditional_expected_average_profit(
            frequency=repeat_freq,
            monetary_value=repeat_monetary,
        )

        expected_spend = np.asarray(expected_spend, dtype=float)

        expected_spend = np.nan_to_num(
            expected_spend,
            nan=0.0,
            posinf=0.0,
            neginf=0.0,
        )

        expected_spend = np.maximum(expected_spend, 0.0)

        df.loc[has_repeat, "expected_avg_spend"] = expected_spend

    # Final cleanup.
    df["expected_avg_spend"] = (
        pd.to_numeric(df["expected_avg_spend"], errors="coerce")
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
        .clip(lower=0)
        .astype(float)
    )

    # ------------------------------------------------------------------
    # Discount rate
    # ------------------------------------------------------------------
    monthly_rate = (1.0 + float(discount_rate)) ** (1.0 / 12.0) - 1.0

    # ------------------------------------------------------------------
    # Calculate CLV for each requested horizon.
    # ------------------------------------------------------------------
    horizons = [
        (90, "predicted_clv_90d"),
        (180, "predicted_clv_180d"),
        (365, "predicted_clv_365d"),
    ]

    for horizon, col in horizons:
        try:
            clv_values = ggf.customer_lifetime_value(
                transaction_prediction_model=bgf,
                frequency=df["frequency"].astype(float),
                recency=df["recency"].astype(float),
                T=df["T"].astype(float),
                monetary_value=df["monetary_value"].astype(float),
                time=horizon / 30.0,
                discount_rate=monthly_rate,
                freq="D",
            )

            clv_values = np.asarray(clv_values, dtype=float)

            # Critical: lifetimes can return NaN/inf for numerically
            # problematic customer/model combinations.
            clv_values = np.nan_to_num(
                clv_values,
                nan=0.0,
                posinf=0.0,
                neginf=0.0,
            )

            clv_values = np.maximum(clv_values, 0.0)

            df[col] = clv_values

        except Exception as exc:
            log.warning(
                f"Gamma-Gamma CLV failed for {horizon}d: {exc}. "
                "Falling back to expected spend."
            )

            # Safe fallback:
            # expected purchases will be applied later through BG/NBD,
            # but at minimum this guarantees a valid monetary value.
            df[col] = df["expected_avg_spend"].astype(float)

    # ------------------------------------------------------------------
    # Primary horizon CLV
    # ------------------------------------------------------------------
    if horizon_days in (90, 180, 365):
        primary_col = f"predicted_clv_{horizon_days}d"
        df["predicted_clv"] = df[primary_col].astype(float)
    else:
        try:
            primary_clv = ggf.customer_lifetime_value(
                transaction_prediction_model=bgf,
                frequency=df["frequency"].astype(float),
                recency=df["recency"].astype(float),
                T=df["T"].astype(float),
                monetary_value=df["monetary_value"].astype(float),
                time=float(horizon_days) / 30.0,
                discount_rate=monthly_rate,
                freq="D",
            )

            primary_clv = np.asarray(primary_clv, dtype=float)

            primary_clv = np.nan_to_num(
                primary_clv,
                nan=0.0,
                posinf=0.0,
                neginf=0.0,
            )

            df["predicted_clv"] = np.maximum(primary_clv, 0.0)

        except Exception as exc:
            log.warning(
                f"Primary {horizon_days}d CLV calculation failed: {exc}. "
                "Using 365d CLV as fallback."
            )

            df["predicted_clv"] = df["predicted_clv_365d"].astype(float)

    # ------------------------------------------------------------------
    # BG/NBD purchase count + P(alive)
    # ------------------------------------------------------------------
    df = predict_purchases(
        bgf,
        df,
        horizon_days=horizon_days,
    )

    # ------------------------------------------------------------------
    # Final numerical safety pass.
    # ------------------------------------------------------------------
    required_numeric = [
        "predicted_purchases",
        "predicted_clv",
        "predicted_clv_90d",
        "predicted_clv_180d",
        "predicted_clv_365d",
        "alive_probability",
        "expected_avg_spend",
    ]

    for col in required_numeric:
        if col in df.columns:
            df[col] = pd.to_numeric(
                df[col],
                errors="coerce",
            )

            df[col] = df[col].replace(
                [np.inf, -np.inf],
                np.nan,
            )

    # predicted_clv is NOT NULL in PostgreSQL.
    # Therefore it must never remain NaN.
    df["predicted_clv"] = (
        df["predicted_clv"]
        .fillna(0.0)
        .clip(lower=0)
        .astype(float)
    )

    # Same protection for the horizon columns.
    for col in [
        "predicted_clv_90d",
        "predicted_clv_180d",
        "predicted_clv_365d",
    ]:
        df[col] = (
            df[col]
            .fillna(0.0)
            .clip(lower=0)
            .astype(float)
        )

    df["predicted_purchases"] = (
        df["predicted_purchases"]
        .fillna(0.0)
        .clip(lower=0)
        .astype(float)
    )

    df["alive_probability"] = (
        df["alive_probability"]
        .fillna(0.0)
        .clip(lower=0, upper=1)
        .astype(float)
    )

    log.info(
        f"CLV computed for {len(df):,} customers | "
        f"mean={df['predicted_clv'].mean():.2f} | "
        f"median={df['predicted_clv'].median():.2f} | "
        f"null_clv={df['predicted_clv'].isna().sum()}"
    )

    return df


# ---------------------------------------------------------------------------
# Churn risk classifier
# ---------------------------------------------------------------------------

def classify_churn_risk(
    alive_probability: pd.Series
) -> pd.Series:
    """
    Map P(alive) to a 3-tier churn risk label.

    P(alive) >= 0.70 → low
    0.30 <= P(alive) < 0.70 → medium
    P(alive) < 0.30 → high
    """

    conditions = [
        alive_probability >= 0.70,
        alive_probability >= 0.30,
    ]

    choices = [
        "low",
        "medium"
    ]

    return pd.Series(
        np.select(
            conditions,
            choices,
            default="high"
        ),
        index=alive_probability.index,
    )