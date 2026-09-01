"""
Feature store – builds the unified feature DataFrame for XGBoost training
and inference by joining RFM features with customer + cohort metadata.

This module acts as a single-source-of-truth for feature definitions,
making it easy to add new features without touching the model code.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy import text

from clvforge.db.session import get_sync_session
from clvforge.utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Full feature retrieval (DB → feature matrix)
# ---------------------------------------------------------------------------

def get_training_features(as_of_date: Optional[date] = None) -> pd.DataFrame:
    """
    Build the complete training feature DataFrame by joining:
      - clv.rfm_features (latest snapshot)
      - clv.customers + clv.channels + clv.regions (metadata)
      - Historical 365-day revenue target

    Returns
    -------
    DataFrame ready for XGBoost training (features + target_clv column)
    """
    rfm_df = _fetch_rfm(as_of_date)
    if rfm_df.empty:
        return rfm_df

    meta_df = _fetch_customer_metadata()
    target_df = _fetch_targets()

    df = (
        rfm_df
        .merge(meta_df, on="customer_id", how="left")
        .merge(target_df, on="customer_id", how="left")
    )
    df = _add_derived_features(df)
    log.info(
        f"Feature store: {len(df):,} rows | "
        f"{df['target_clv'].notna().sum():,} with target | "
        f"features={len(df.columns)}"
    )
    return df


def get_inference_features(customer_ids: Optional[list[str]] = None) -> pd.DataFrame:
    """
    Build inference-time feature matrix (no target column).

    Parameters
    ----------
    customer_ids : optional filter – if None, returns all customers
    """
    rfm_df = _fetch_rfm()
    if customer_ids:
        rfm_df = rfm_df[rfm_df["customer_id"].isin(customer_ids)]
    meta_df = _fetch_customer_metadata()
    df = rfm_df.merge(meta_df, on="customer_id", how="left")
    df = _add_derived_features(df)
    return df


# ---------------------------------------------------------------------------
# Private fetch helpers
# ---------------------------------------------------------------------------

def _fetch_rfm(as_of_date: Optional[date] = None) -> pd.DataFrame:
    date_filter = "WHERE as_of_date <= :as_of" if as_of_date else ""
    query = text(f"""
        SELECT
            customer_id::text,
            recency_days, frequency, monetary_value, total_revenue, t_days
        FROM clv.rfm_features
        WHERE as_of_date = (
            SELECT MAX(as_of_date) FROM clv.rfm_features {date_filter}
        )
    """)
    params = {"as_of": as_of_date} if as_of_date else {}
    with get_sync_session() as session:
        rows = session.execute(query, params).fetchall()
    return pd.DataFrame(rows, columns=["customer_id", "recency_days", "frequency",
                                        "monetary_value", "total_revenue", "t_days"])


def _fetch_customer_metadata() -> pd.DataFrame:
    query = text("""
        SELECT
            c.customer_id::text,
            c.cohort_month::text         AS cohort_month,
            COALESCE(ch.channel_name, 'unknown') AS channel_name,
            COALESCE(r.region_name,   'unknown') AS region_name
        FROM clv.customers c
        LEFT JOIN clv.channels ch ON ch.channel_id = c.channel_id
        LEFT JOIN clv.regions   r  ON r.region_id  = c.region_id
    """)
    with get_sync_session() as session:
        rows = session.execute(query).fetchall()
    return pd.DataFrame(rows, columns=["customer_id", "cohort_month", "channel_name", "region_name"])


def _fetch_targets() -> pd.DataFrame:
    """365-day revenue per customer (for supervised learning)."""
    query = text("""
        SELECT
            t.customer_id::text,
            SUM(t.revenue)::float AS target_clv
        FROM clv.transactions t
        JOIN clv.customers c ON c.customer_id = t.customer_id
        WHERE t.order_date BETWEEN c.acquired_at
                                AND c.acquired_at + INTERVAL '365 days'
        GROUP BY t.customer_id
    """)
    with get_sync_session() as session:
        rows = session.execute(query).fetchall()
    return pd.DataFrame(rows, columns=["customer_id", "target_clv"])


# ---------------------------------------------------------------------------
# Derived feature engineering
# ---------------------------------------------------------------------------

def _add_derived_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add all derived numeric features in-place."""
    df = df.copy()

    eps = 1e-6
    df["purchase_rate"] = df["frequency"] / (df["t_days"].clip(lower=eps))
    df["revenue_per_day"] = df["total_revenue"] / (df["t_days"].clip(lower=eps))
    df["recency_ratio"] = (df["recency_days"] / df["t_days"].clip(lower=eps)).clip(0, 1)
    df["avg_inter_purchase_days"] = np.where(
        df["frequency"] > 0,
        df["recency_days"] / df["frequency"],
        df["t_days"],
    )
    df["frequency_log"] = np.log1p(df["frequency"])
    df["monetary_log"] = np.log1p(df["monetary_value"])

    # Cohort seasonality
    if "cohort_month" in df.columns:
        cohort_dt = pd.to_datetime(df["cohort_month"], errors="coerce")
        ref = pd.Timestamp.now().tz_localize(None)
        df["cohort_age_days"] = (ref - cohort_dt.dt.tz_localize(None)).dt.days.clip(lower=0)
        month_num = cohort_dt.dt.month.fillna(6)
        df["cohort_month_sin"] = np.sin(2 * np.pi * month_num / 12)
        df["cohort_month_cos"] = np.cos(2 * np.pi * month_num / 12)
    else:
        df["cohort_age_days"] = 0
        df["cohort_month_sin"] = 0.0
        df["cohort_month_cos"] = 1.0

    # Replace inf / -inf with 0
    df = df.replace([np.inf, -np.inf], 0)
    return df
