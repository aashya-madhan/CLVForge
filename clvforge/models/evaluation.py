"""
Model evaluation utilities shared across BG/NBD, Gamma-Gamma and XGBoost.

Provides:
- Regression metrics (MAE, RMSE, MAPE, R², Gini coefficient)
- CLV decile lift table
- Calibration / holdout split helper (wraps lifetimes utility)
- Model comparison report
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from clvforge.utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Core regression metrics
# ---------------------------------------------------------------------------

def regression_metrics(
    y_true: np.ndarray | pd.Series,
    y_pred: np.ndarray | pd.Series,
    label: str = "model",
) -> dict:
    """
    Compute a standard suite of regression metrics.

    Returns
    -------
    dict: mae, rmse, mape, r2, gini, n_samples
    """
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float).clip(min=0)

    mae = mean_absolute_error(y_true, y_pred)
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = r2_score(y_true, y_pred)
    mape = float(np.mean(np.abs((y_true - y_pred) / np.where(y_true > 0, y_true, 1)))) * 100
    gini = _gini_coefficient(y_true, y_pred)

    metrics = {
        "label": label,
        "n_samples": len(y_true),
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "mape_pct": round(mape, 2),
        "r2": round(r2, 4),
        "gini": round(gini, 4),
    }
    log.info(f"[{label}] MAE={mae:.2f}  RMSE={rmse:.2f}  MAPE={mape:.1f}%  R²={r2:.4f}  Gini={gini:.4f}")
    return metrics


def _gini_coefficient(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """
    Normalised Gini coefficient (measures rank-ordering ability).
    Ranges from 0 (random) to 1 (perfect ranking).
    """
    n = len(y_true)
    if n == 0:
        return 0.0
    sorted_idx = np.argsort(y_pred)
    sorted_true = y_true[sorted_idx]
    cumulative = np.cumsum(sorted_true)
    gini_sum = np.sum(cumulative) / (cumulative[-1] * n) - (n + 1) / (2 * n)
    return float(gini_sum)


# ---------------------------------------------------------------------------
# Decile lift table
# ---------------------------------------------------------------------------

def decile_lift_table(
    y_true: np.ndarray | pd.Series,
    y_pred: np.ndarray | pd.Series,
    n_deciles: int = 10,
) -> pd.DataFrame:
    """
    Build a decile-level lift table comparing model vs. random assignment.

    Returns DataFrame with columns:
        decile, n_customers, pred_clv_mean, actual_clv_mean, lift
    """
    df = pd.DataFrame({"actual": np.asarray(y_true), "pred": np.asarray(y_pred)})
    df["decile"] = pd.qcut(df["pred"], q=n_deciles, labels=False, duplicates="drop") + 1
    df["decile"] = n_deciles + 1 - df["decile"]  # 1 = highest predicted

    overall_mean = df["actual"].mean()

    table = (
        df.groupby("decile")
        .agg(
            n_customers=("actual", "count"),
            pred_clv_mean=("pred", "mean"),
            actual_clv_mean=("actual", "mean"),
        )
        .reset_index()
    )
    table["lift"] = (table["actual_clv_mean"] / overall_mean).round(3)
    table = table.sort_values("decile").reset_index(drop=True)

    log.info(f"Decile lift table (top decile lift = {table.iloc[0]['lift']:.2f}x):\n{table.to_string(index=False)}")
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
    report = pd.DataFrame(rows).sort_values("mae").reset_index(drop=True)
    log.info(f"Model comparison:\n{report.to_string(index=False)}")
    return report
