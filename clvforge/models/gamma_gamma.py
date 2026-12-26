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

def _positive_repeat_mask(df: pd.DataFrame) -> pd.Series:
    spend = df["monetary_value"].astype(float)
    return (df["frequency"] > 0) & np.isfinite(spend) & (spend > 0)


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
    repeat = df.loc[_positive_repeat_mask(df)].copy()
    if repeat.empty:
        raise RuntimeError("Gamma-Gamma requires positive revenue from repeat purchases")

    log.info(
        f"Gamma-Gamma training on {len(repeat):,} repeat purchasers"
    )

    # Validate correlation assumption:
    # frequency ⊥ monetary_value
    corr = repeat[["frequency", "monetary_value"]].corr().iloc[0, 1]

    if not np.isfinite(corr):
        log.info("Frequency–monetary Pearson correlation unavailable")
    elif abs(corr) > 0.3:
        log.warning(f"Frequency–monetary Pearson correlation is {corr:.3f}")
    else:
        log.info(f"Frequency–monetary Pearson correlation is {corr:.3f}")

    # Lifetimes allows q=1 at the constrained optimum, where mean spend
    # is undefined. Retry with weaker regularization before rejecting the fit.
    for penalty in dict.fromkeys((penalizer_coef, penalizer_coef / 10, penalizer_coef / 100, 0.0)):
        ggf = GammaGammaFitter(penalizer_coef=penalty)
        ggf.fit(
            frequency=repeat["frequency"],
            monetary_value=repeat["monetary_value"],
            q_constraint=True,
        )
        if ggf.params_["q"] > 1 + np.sqrt(np.finfo(float).eps):
            break
        log.warning(f"Gamma-Gamma mean spend undefined at penalizer={penalty:g}")
    else:
        raise RuntimeError("Gamma-Gamma could not fit a finite population mean")

    log.info(
        f"Gamma-Gamma fitted: "
        f"p={ggf.params_['p']:.4f}, "
        f"q={ggf.params_['q']:.4f}, "
        f"v={ggf.params_['v']:.4f}"
    )

    metrics = _evaluate_gg(ggf, repeat)
    metrics["frequency_monetary_pearson"] = float(corr) if np.isfinite(corr) else None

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
            "penalizer_coef": penalty
        },
    )

    return ggf


def _evaluate_gg(
    ggf: GammaGammaFitter,
    df: pd.DataFrame
) -> dict:
    """Report in-sample spend fit diagnostics."""
    from clvforge.models.evaluation import regression_metrics

    predicted = ggf.conditional_expected_average_profit(df["frequency"], df["monetary_value"])
    return {
        "evaluation": "in_sample_diagnostics",
        "temporal_evaluation": "unavailable",
        **regression_metrics(df["monetary_value"], predicted, "repeat_purchase_day_revenue"),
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
    """Discount future purchase-day revenue using end-of-period cash flows."""
    from clvforge.models.bgnbd import predict_purchases

    if horizon_days < 1 or not np.isfinite(discount_rate) or discount_rate < 0:
        raise ValueError("Expected a positive horizon and a finite nonnegative annual rate")
    df = rfm_df.copy()
    df["monetary_value"] = df["monetary_value"].astype(float)
    if not np.isfinite(df["monetary_value"]).all() or (df["monetary_value"] < 0).any():
        raise ValueError("Expected finite nonnegative monetary values")
    df = predict_purchases(bgf, df, horizon_days)

    # Customers outside the repeat-spend fit use the fitted population mean.
    use_history = _positive_repeat_mask(df)
    frequency = df["frequency"].where(use_history, 0)
    monetary = df["monetary_value"].where(use_history, 0)
    spend = ggf.conditional_expected_average_profit(frequency, monetary)
    df["expected_avg_spend"] = spend

    def discounted_revenue(horizon):
        value = np.zeros(len(df))
        previous = np.zeros(len(df))
        for day in [*range(30, horizon, 30), horizon]:
            count = np.asarray(bgf.predict(day / 7, df["frequency"], df["recency"], df["T"]))
            value += (count - previous) / (1 + discount_rate) ** (day / 365)
            previous = count
        return value * spend

    for horizon in {90, 180, 365, horizon_days}:
        df[f"predicted_clv_{horizon}d"] = discounted_revenue(horizon)
    df["predicted_clv"] = df[f"predicted_clv_{horizon_days}d"]
    numeric = df[["predicted_clv", "predicted_clv_90d", "predicted_clv_180d",
                  "predicted_clv_365d", "predicted_purchases", "expected_avg_spend", "alive_probability"]]
    if not np.isfinite(numeric).all().all() or (numeric < 0).any().any():
        raise ValueError("Probabilistic model produced invalid forecasts")
    return df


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