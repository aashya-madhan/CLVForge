"""
Scoring orchestrator – loads trained models, scores all customers, and
writes CLV predictions to clv.clv_predictions.

Combines:
  - BG/NBD predicted purchases + P(alive)
  - Gamma-Gamma CLV (90d / 180d / 365d)
  - XGBoost CLV (if available)
  - Ensemble (weighted blend of probabilistic + ML predictions)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy import text

from clvforge.db.session import get_sync_session
from clvforge.models.bgnbd import load_bgnbd_model
from clvforge.models.gamma_gamma import (
    classify_churn_risk,
    compute_clv,
    load_gamma_gamma_model,
)
from clvforge.utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Ensemble weights
# ---------------------------------------------------------------------------

_ENSEMBLE_W_PROB = 0.60
_ENSEMBLE_W_XGB = 0.40


# ---------------------------------------------------------------------------
# RFM loading
# ---------------------------------------------------------------------------

def _load_rfm_df() -> pd.DataFrame:
    """Pull the latest RFM snapshot from clv.rfm_features."""

    query = text(
        """
        SELECT
            customer_id::text,
            recency_days,
            frequency,
            monetary_value,
            total_revenue,
            t_days
        FROM clv.rfm_features
        WHERE as_of_date = (
            SELECT MAX(as_of_date)
            FROM clv.rfm_features
        )
        """
    )

    with get_sync_session() as session:
        rows = session.execute(query).fetchall()

    df = pd.DataFrame(
        rows,
        columns=[
            "customer_id",
            "recency_days",
            "frequency",
            "monetary_value",
            "total_revenue",
            "t_days",
        ],
    )

    # PostgreSQL NUMERIC values may arrive as Decimal.
    # Convert model input columns explicitly to float.
    numeric_cols = [
        "recency_days",
        "frequency",
        "monetary_value",
        "total_revenue",
        "t_days",
    ]

    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)

    log.info(
        f"Scoring {len(df):,} customers from latest RFM snapshot"
    )

    return df


# ---------------------------------------------------------------------------
# Score all customers
# ---------------------------------------------------------------------------

def score_all_customers(
    model_version: Optional[str] = None,
    horizon_days: int = 365,
    xgb_weight: float = _ENSEMBLE_W_XGB,
) -> int:
    """
    Score all customers and persist CLV predictions.

    Parameters
    ----------
    model_version:
        Specific model version tag.

    horizon_days:
        Primary CLV horizon.

    xgb_weight:
        Weight of XGBoost output in ensemble.

    Returns
    -------
    int
        Number of prediction rows written.
    """

    if not 0.0 <= xgb_weight <= 1.0:
        raise ValueError("xgb_weight must be between 0 and 1")

    if model_version is None:
        model_version = datetime.now(timezone.utc).strftime(
            "v%Y%m%d_%H%M%S"
        )

    # ------------------------------------------------------------------
    # Load RFM
    # ------------------------------------------------------------------

    rfm_df = _load_rfm_df()

    if rfm_df.empty:
        log.warning("No RFM data found – cannot score customers")
        return 0

    # ------------------------------------------------------------------
    # BG/NBD + Gamma-Gamma
    # ------------------------------------------------------------------

    log.info("Loading BG/NBD model...")
    bgf = load_bgnbd_model()

    log.info("Loading Gamma-Gamma model...")
    ggf = load_gamma_gamma_model()

    log.info(
        f"Computing probabilistic CLV for {len(rfm_df):,} customers..."
    )

    scored_df = compute_clv(
        ggf=ggf,
        bgf=bgf,
        rfm_df=rfm_df,
        horizon_days=horizon_days,
    )

    # ------------------------------------------------------------------
    # Clean probabilistic outputs
    # ------------------------------------------------------------------

    clv_columns = [
        "predicted_clv",
        "predicted_clv_90d",
        "predicted_clv_180d",
        "predicted_clv_365d",
        "predicted_purchases",
        "alive_probability",
        "expected_avg_spend",
    ]

    for col in clv_columns:
        if col in scored_df.columns:
            scored_df[col] = pd.to_numeric(
                scored_df[col],
                errors="coerce",
            )

            scored_df[col] = scored_df[col].replace(
                [np.inf, -np.inf],
                np.nan,
            )

    # IMPORTANT:
    # predicted_clv is NOT NULL in PostgreSQL.
    #
    # Gamma-Gamma can occasionally produce NaN/invalid values for
    # customers at problematic parameter combinations.
    #
    # We therefore repair invalid probabilistic CLV values BEFORE
    # calculating the ensemble.
    #
    # First fallback: XGB prediction, if available.
    # Second fallback: expected_avg_spend * predicted_purchases.
    # Final fallback: 0.0.

    # ------------------------------------------------------------------
    # Churn risk
    # ------------------------------------------------------------------

    scored_df["alive_probability"] = (
        scored_df["alive_probability"]
        .fillna(0.0)
        .clip(lower=0.0, upper=1.0)
    )

    scored_df["churn_risk"] = classify_churn_risk(
        scored_df["alive_probability"]
    )

    # ------------------------------------------------------------------
    # XGBoost CLV
    # ------------------------------------------------------------------

    xgb_available = False

    try:
        from clvforge.models.xgb_clv import (
            load_xgb_model,
            predict_xgb_clv,
        )

        log.info("Loading XGBoost CLV model...")

        xgb_model = load_xgb_model()

        xgb_preds = predict_xgb_clv(
            xgb_model,
            scored_df,
        )

        scored_df["xgb_clv"] = pd.to_numeric(
            xgb_preds,
            errors="coerce",
        )

        scored_df["xgb_clv"] = scored_df["xgb_clv"].replace(
            [np.inf, -np.inf],
            np.nan,
        )

        # CLV cannot be negative.
        scored_df["xgb_clv"] = scored_df["xgb_clv"].clip(
            lower=0.0
        )

        xgb_available = True

        log.info("XGBoost CLV predictions loaded")

    except Exception as exc:
        log.warning(
            f"XGBoost model not available – "
            f"using probabilistic only: {exc}"
        )

        scored_df["xgb_clv"] = np.nan

    # ------------------------------------------------------------------
    # Repair invalid probabilistic CLV
    # ------------------------------------------------------------------

    invalid_prob_clv = (
        scored_df["predicted_clv"].isna()
        | ~np.isfinite(scored_df["predicted_clv"])
    )

    invalid_count = int(invalid_prob_clv.sum())

    if invalid_count > 0:
        log.warning(
            f"Found {invalid_count:,} customers with invalid "
            f"predicted_clv values. Applying fallback logic."
        )

        # Fallback 1:
        # If XGBoost has a valid prediction, use it.
        if xgb_available:
            xgb_fallback = (
                invalid_prob_clv
                & scored_df["xgb_clv"].notna()
            )

            scored_df.loc[
                xgb_fallback,
                "predicted_clv"
            ] = scored_df.loc[
                xgb_fallback,
                "xgb_clv"
            ]

        # Fallback 2:
        # expected average spend × predicted purchases
        still_invalid = (
            scored_df["predicted_clv"].isna()
            | ~np.isfinite(scored_df["predicted_clv"])
        )

        fallback_clv = (
            scored_df["expected_avg_spend"].fillna(0.0)
            * scored_df["predicted_purchases"].fillna(0.0)
        )

        scored_df.loc[
            still_invalid,
            "predicted_clv"
        ] = fallback_clv.loc[still_invalid]

        # Final fallback.
        scored_df["predicted_clv"] = (
            scored_df["predicted_clv"]
            .fillna(0.0)
            .replace([np.inf, -np.inf], 0.0)
            .clip(lower=0.0)
        )

    # ------------------------------------------------------------------
    # Repair horizon CLV values
    # ------------------------------------------------------------------

    for col in [
        "predicted_clv_90d",
        "predicted_clv_180d",
        "predicted_clv_365d",
    ]:

        if col not in scored_df.columns:
            scored_df[col] = np.nan

        scored_df[col] = (
            pd.to_numeric(
                scored_df[col],
                errors="coerce",
            )
            .replace([np.inf, -np.inf], np.nan)
            .fillna(scored_df["predicted_clv"])
            .clip(lower=0.0)
        )

    # ------------------------------------------------------------------
    # Predicted purchases
    # ------------------------------------------------------------------

    scored_df["predicted_purchases"] = (
        pd.to_numeric(
            scored_df["predicted_purchases"],
            errors="coerce",
        )
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
        .clip(lower=0.0)
    )

    # ------------------------------------------------------------------
    # Ensemble
    # ------------------------------------------------------------------

    if xgb_available:

        prob_w = 1.0 - xgb_weight

        # If an XGB value is missing, use probabilistic CLV only
        # for that customer.
        scored_df["ensemble_clv"] = np.where(
            scored_df["xgb_clv"].notna(),
            (
                prob_w * scored_df["predicted_clv"]
                + xgb_weight * scored_df["xgb_clv"]
            ),
            scored_df["predicted_clv"],
        )

    else:
        scored_df["ensemble_clv"] = (
            scored_df["predicted_clv"]
        )

    scored_df["ensemble_clv"] = (
        pd.to_numeric(
            scored_df["ensemble_clv"],
            errors="coerce",
        )
        .replace([np.inf, -np.inf], np.nan)
        .fillna(scored_df["predicted_clv"])
        .fillna(0.0)
        .clip(lower=0.0)
    )

    # ------------------------------------------------------------------
    # Final safety validation
    # ------------------------------------------------------------------

    required_non_null = [
        "predicted_clv",
        "predicted_purchases",
        "alive_probability",
        "ensemble_clv",
    ]

    for col in required_non_null:

        null_count = int(scored_df[col].isna().sum())

        if null_count > 0:
            log.warning(
                f"{col}: {null_count:,} NULL values remain; "
                f"replacing with 0."
            )

            scored_df[col] = scored_df[col].fillna(0.0)

    log.info(
        f"Final CLV statistics | "
        f"mean=${scored_df['predicted_clv'].mean():.2f} | "
        f"median=${scored_df['predicted_clv'].median():.2f} | "
        f"max=${scored_df['predicted_clv'].max():.2f}"
    )

    # ------------------------------------------------------------------
    # Persist
    # ------------------------------------------------------------------

    rows_written = _persist_predictions(
        scored_df,
        model_version,
        horizon_days,
    )

    return rows_written


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def _persist_predictions(
    scored_df: pd.DataFrame,
    model_version: str,
    horizon_days: int,
) -> int:
    """Upsert CLV predictions into clv.clv_predictions."""

    records = []

    for row in scored_df.itertuples(index=False):

        predicted_clv = _safe_float(
            getattr(row, "predicted_clv", None)
        )

        # predicted_clv is NOT NULL in database.
        # Final hard fallback.
        if predicted_clv is None:
            predicted_clv = 0.0

        predicted_purchases = _safe_float(
            getattr(row, "predicted_purchases", None)
        )

        if predicted_purchases is None:
            predicted_purchases = 0.0

        alive_probability = _safe_float(
            getattr(row, "alive_probability", None)
        )

        if alive_probability is None:
            alive_probability = 0.0

        ensemble_clv = _safe_float(
            getattr(row, "ensemble_clv", None)
        )

        if ensemble_clv is None:
            ensemble_clv = predicted_clv

        records.append(
            {
                "customer_id": row.customer_id,
                "model_version": model_version,
                "horizon_days": horizon_days,

                "predicted_purchases": predicted_purchases,

                # NEVER NULL.
                "predicted_clv": predicted_clv,

                "predicted_clv_90d": _safe_float(
                    getattr(row, "predicted_clv_90d", None)
                ),

                "predicted_clv_180d": _safe_float(
                    getattr(row, "predicted_clv_180d", None)
                ),

                "predicted_clv_365d": _safe_float(
                    getattr(row, "predicted_clv_365d", None)
                ),

                "alive_probability": alive_probability,

                "churn_risk": str(
                    getattr(row, "churn_risk", "high")
                ),

                "xgb_clv": _safe_float(
                    getattr(row, "xgb_clv", None)
                ),

                "ensemble_clv": ensemble_clv,
            }
        )

    if not records:
        log.warning("No prediction records to persist")
        return 0

    upsert_sql = text(
        """
        INSERT INTO clv.clv_predictions (
            customer_id,
            model_version,
            horizon_days,
            predicted_purchases,
            predicted_clv,
            predicted_clv_90d,
            predicted_clv_180d,
            predicted_clv_365d,
            alive_probability,
            churn_risk,
            xgb_clv,
            ensemble_clv
        )
        VALUES (
            CAST(:customer_id AS uuid),
            :model_version,
            :horizon_days,
            :predicted_purchases,
            :predicted_clv,
            :predicted_clv_90d,
            :predicted_clv_180d,
            :predicted_clv_365d,
            :alive_probability,
            :churn_risk,
            :xgb_clv,
            :ensemble_clv
        )
        """
    )

    with get_sync_session() as session:

        session.execute(
            upsert_sql,
            records,
        )

        # Explicit commit in case the session context does not
        # automatically commit executemany operations.
        session.commit()

    log.info(
        f"Persisted {len(records):,} CLV predictions "
        f"(version={model_version})"
    )

    return len(records)


# ---------------------------------------------------------------------------
# Safe numeric conversion
# ---------------------------------------------------------------------------

def _safe_float(
    val,
) -> Optional[float]:
    """
    Convert value to float.

    Returns None for None, NaN, infinity, or invalid values.
    """

    if val is None:
        return None

    try:
        f = float(val)

        if np.isnan(f) or np.isinf(f):
            return None

        return round(f, 4)

    except (TypeError, ValueError):
        return None