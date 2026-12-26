"""Score and persist discounted probabilistic revenue forecasts."""

from __future__ import annotations

from datetime import date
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
# RFM loading
# ---------------------------------------------------------------------------

def _load_rfm_df(as_of_date: date | None = None) -> pd.DataFrame:
    """Pull the latest RFM snapshot from clv.rfm_features."""

    query = text(
        """
        SELECT
            customer_id::text,
            recency_days,
            frequency,
            monetary_value,
            total_revenue,
            t_days, as_of_date
        FROM clv.rfm_features
        WHERE as_of_date = (
            SELECT MAX(as_of_date)
            FROM clv.rfm_features
            WHERE as_of_date <= :cutoff
        )
        """
    )

    with get_sync_session() as session:
        rows = session.execute(query, {"cutoff": as_of_date or date.today()}).fetchall()

    df = pd.DataFrame(
        rows,
        columns=[
            "customer_id",
            "recency_days",
            "frequency",
            "monetary_value",
            "total_revenue",
            "t_days", "as_of_date",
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
    artifact_version: Optional[str] = None,
    as_of_date: date | None = None,
    discount_rate: float = 0.10,
) -> int:
    """
    Score all customers and persist CLV predictions.

    Parameters
    ----------
    model_version:
        Specific model version tag.

    horizon_days:
        Primary CLV horizon.


    Returns
    -------
    int
        Number of prediction rows written.
    """

    if artifact_version is None:
        with get_sync_session() as session:
            artifact_version = session.execute(text("""
                SELECT b.model_version
                FROM clv.model_registry b
                JOIN clv.model_registry g ON g.model_version = b.model_version
                WHERE b.model_name = 'bgnbd' AND g.model_name = 'gamma_gamma'
                ORDER BY GREATEST(b.trained_at, g.trained_at) DESC, b.model_id DESC
                LIMIT 1
            """)).scalar_one_or_none()
        if artifact_version is None:
            raise RuntimeError("Train a matching BG/NBD and Gamma-Gamma model pair before scoring")
    model_version = model_version or artifact_version

    # ------------------------------------------------------------------
    # Load RFM
    # ------------------------------------------------------------------

    rfm_df = _load_rfm_df(as_of_date)

    if rfm_df.empty:
        log.warning("No RFM data found – cannot score customers")
        return 0

    # ------------------------------------------------------------------
    # BG/NBD + Gamma-Gamma
    # ------------------------------------------------------------------

    log.info("Loading BG/NBD model...")
    bgf = load_bgnbd_model(artifact_version)

    log.info("Loading Gamma-Gamma model...")
    ggf = load_gamma_gamma_model(artifact_version)

    log.info(
        f"Computing probabilistic CLV for {len(rfm_df):,} customers..."
    )

    scored_df = compute_clv(
        ggf=ggf,
        bgf=bgf,
        rfm_df=rfm_df,
        horizon_days=horizon_days,
        discount_rate=discount_rate,
    )

    # ------------------------------------------------------------------
    # The experimental XGBoost target is undiscounted. Keep it separate
    # from the probabilistic forecast and preserve the database columns.
    scored_df["xgb_clv"] = None
    scored_df["ensemble_clv"] = scored_df["predicted_clv"]
    scored_df["churn_risk"] = classify_churn_risk(scored_df["alive_probability"])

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
        rfm_df["as_of_date"].iloc[0],
        discount_rate,
    )

    return rows_written


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def _persist_predictions(
    scored_df: pd.DataFrame,
    model_version: str,
    horizon_days: int,
    scoring_as_of: date,
    annual_discount_rate: float,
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
                "scoring_as_of": scoring_as_of,
                "annual_discount_rate": annual_discount_rate,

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

    insert_sql = text(
        """
        INSERT INTO clv.clv_predictions (
            customer_id,
            model_version,
            horizon_days, scoring_as_of, annual_discount_rate,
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
            :horizon_days, :scoring_as_of, :annual_discount_rate,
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
            insert_sql,
            records,
        )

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