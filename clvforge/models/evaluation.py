"""
Model evaluation utilities shared across BG/NBD, Gamma-Gamma and XGBoost.

Provides:
- Regression metrics (MAE, RMSE, MAPE, R², Gini coefficient)
- CLV decile lift table
- Calibration / holdout split helper (wraps lifetimes utility)
- Model comparison report
"""

from __future__ import annotations

import math
from numbers import Integral

import numpy as np
import pandas as pd


from clvforge.utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Core regression metrics
# ---------------------------------------------------------------------------

def _revenue_arrays(y_true, y_pred):
    actual, predicted = (np.asarray(values, dtype=float) for values in (y_true, y_pred))
    if actual.ndim != 1 or predicted.ndim != 1 or actual.shape != predicted.shape:
        raise ValueError("Expected one-dimensional arrays of equal length")
    for values in (actual, predicted):
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("Revenue must be finite and nonnegative")
    return actual, predicted


def _rounded(value, digits):
    return round(float(value), digits) if math.isfinite(value) else None


def regression_metrics(y_true, y_pred, label: str = "model") -> dict:
    """Evaluate aligned nonnegative revenue arrays. Undefined metrics are None."""
    actual, predicted = _revenue_arrays(y_true, y_pred)
    n = len(actual)
    positive = actual > 0
    eligible = int(positive.sum())
    metrics = dict(
        label=label, n_samples=n, mape_eligible_count=eligible,
        mape_coverage=eligible / n if n else None,
        mae=None, rmse=None, mape_pct=None, wape_pct=None, r2=None, gini=None,
    )
    if not n:
        return metrics

    # Scale absolute errors before squaring or summing to avoid overflow.
    scale = max(float(actual.max()), float(predicted.max())) or 1.0
    scaled_actual = actual / scale
    error = np.abs(actual - predicted) / scale
    mse = np.mean(error ** 2)
    variance = np.var(scaled_actual)
    metrics.update(
        mae=_rounded(np.mean(error) * scale, 4),
        rmse=_rounded(np.sqrt(mse) * scale, 4),
        gini=_gini_coefficient(actual, predicted),
    )
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        if eligible:
            metrics["mape_pct"] = _rounded(
                np.mean(np.abs(actual[positive] - predicted[positive]) / actual[positive]) * 100, 2
            )
            metrics["wape_pct"] = _rounded(np.sum(error) / np.sum(scaled_actual) * 100, 2)
        if n >= 2 and variance > 0:
            metrics["r2"] = _rounded(1 - mse / variance, 4)
    return metrics


def _gini_coefficient(y_true: np.ndarray, y_pred: np.ndarray) -> float | None:
    """Normalized revenue Gini, with average ranks for ties and +1 for perfect ranking."""
    if len(y_true) < 2 or np.all(y_true == y_true[0]):
        return None
    weights = y_true / y_true.max()
    centered = (len(y_true) + 1) / 2
    ideal = pd.Series(y_true).rank().to_numpy() - centered
    predicted = pd.Series(y_pred).rank().to_numpy() - centered
    return _rounded(np.dot(weights, predicted) / np.dot(weights, ideal), 4)


def decile_lift_table(y_true, y_pred, n_deciles: int = 10) -> pd.DataFrame:
    """Return occupied prediction quantile buckets, highest predictions first."""
    if not isinstance(n_deciles, Integral) or n_deciles < 1:
        raise ValueError("n_deciles must be a positive integer")
    actual, predicted = _revenue_arrays(y_true, y_pred)
    columns = ["decile", "n_customers", "pred_clv_mean", "actual_clv_mean", "lift"]
    if not len(actual):
        return pd.DataFrame(columns=columns)
    ranks = pd.Series(predicted).rank()
    buckets = (
        pd.qcut(ranks, min(n_deciles, len(ranks)), labels=False, duplicates="drop")
        if ranks.nunique() > 1 else pd.Series(0, index=ranks.index)
    )
    actual_scale = actual.max() or 1.0
    pred_scale = predicted.max() or 1.0
    df = pd.DataFrame({
        "actual": actual / actual_scale,
        "pred": predicted / pred_scale,
        "bucket": buckets,
    })
    table = df.groupby("bucket", sort=True).agg(
        n_customers=("actual", "size"),
        pred_clv_mean=("pred", "mean"),
        actual_clv_mean=("actual", "mean"),
    ).iloc[::-1].reset_index(drop=True)
    table.insert(0, "decile", range(1, len(table) + 1))
    overall = df["actual"].mean()
    table["lift"] = (table["actual_clv_mean"] / overall).round(3) if overall else None
    table["actual_clv_mean"] *= actual_scale
    table["pred_clv_mean"] *= pred_scale
    return table

# ---------------------------------------------------------------------------
# Calibration / holdout split
# ---------------------------------------------------------------------------

def calibration_holdout_split(
    df_transactions: pd.DataFrame,
    calibration_period_end: str,
    observation_period_end: str,
    customer_id_col: str = "customer_id",
    order_date_col: str = "order_date",
    revenue_col: str = "revenue",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Split transaction data into calibration and holdout RFM summaries
    using the `lifetimes` library utility.

    Returns
    -------
    (calibration_rfm_df, holdout_summary_df)
    """
    from lifetimes.utils import calibration_and_holdout_data

    summary = calibration_and_holdout_data(
        transactions=df_transactions,
        customer_id_col=customer_id_col,
        datetime_col=order_date_col,
        monetary_value_col=revenue_col,
        calibration_period_end=calibration_period_end,
        observation_period_end=observation_period_end,
        freq="D",
    )
    calibration = summary[["frequency_cal", "recency_cal", "T_cal", "monetary_value_cal"]]
    holdout = summary[["frequency_holdout", "duration_holdout"]]
    log.info(
        f"Calibration split: {len(calibration):,} customers | "
        f"cal end={calibration_period_end} | obs end={observation_period_end}"
    )
    return calibration, holdout


# ---------------------------------------------------------------------------
# Model comparison report
# ---------------------------------------------------------------------------

def compare_models(
    y_true: np.ndarray | pd.Series,
    predictions: dict[str, np.ndarray | pd.Series],
) -> pd.DataFrame:
    """
    Compare multiple models side-by-side.

    Parameters
    ----------
    y_true      : ground-truth CLV values
    predictions : {model_name: y_pred_array}

    Returns
    -------
    DataFrame sorted by MAE (ascending)
    """
    rows = [
        regression_metrics(y_true, preds, label=name)
        for name, preds in predictions.items()
    ]
    if not rows:
        return pd.DataFrame()
    report = pd.DataFrame(rows).sort_values("mae").reset_index(drop=True)
    log.info(f"Model comparison:\n{report.to_string(index=False)}")
    return report.astype(object).where(report.notna(), None)
