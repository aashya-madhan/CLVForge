"""
RFM feature engineering pipeline.

Computes per-customer Recency / Frequency / Monetary features
(in the `lifetimes` BG/NBD convention) from clv.transactions and
writes the results back to clv.rfm_features.

Lifetimes convention
────────────────────
  recency  = time between first and last purchase (in days)
  frequency = number of *repeat* transactions (total - 1)
  T        = customer age: days from first purchase to observation date
  monetary  = mean revenue per *repeat* transaction (excl. first purchase)
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd
from loguru import logger
from sqlalchemy import text

from clvforge.db.session import get_sync_session
from clvforge.utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Fetch transactions from DB
# ---------------------------------------------------------------------------

def load_transactions(as_of_date: Optional[date] = None) -> pd.DataFrame:
    """
    Pull all transactions up to `as_of_date` from the database.

    Returns DataFrame with columns:
        customer_id, external_id, cohort_month, order_date, revenue
    """
    if as_of_date is None:
        as_of_date = date.today()

    query = text("""
        SELECT
            t.customer_id::text,
            c.external_id,
            c.cohort_month,
            t.order_date::date        AS order_date,
            t.revenue::float          AS revenue
        FROM clv.transactions t
        JOIN clv.customers c ON c.customer_id = t.customer_id
        WHERE t.order_date <= :as_of
        ORDER BY t.customer_id, t.order_date
    """)

    with get_sync_session() as session:
        rows = session.execute(query, {"as_of": as_of_date}).fetchall()

    df = pd.DataFrame(rows, columns=["customer_id", "external_id", "cohort_month", "order_date", "revenue"])
    df["order_date"] = pd.to_datetime(df["order_date"])
    df["cohort_month"] = pd.to_datetime(df["cohort_month"])
    df["revenue"] = df["revenue"].astype(float)
    log.info(f"Loaded {len(df):,} transactions for {df['customer_id'].nunique():,} customers")
    return df


# ---------------------------------------------------------------------------
# RFM computation
# ---------------------------------------------------------------------------

def compute_rfm(
    df: pd.DataFrame,
    as_of_date: Optional[date] = None,
    min_transactions: int = 1,
    min_t_days: int = 1,
) -> pd.DataFrame:
    """
    Compute RFM summary in BG/NBD Lifetimes convention.

    Parameters
    ----------
    df : transactions DataFrame (columns: customer_id, order_date, revenue)
    as_of_date : observation cutoff date (defaults to max order_date)
    min_transactions : minimum total transactions to include a customer
    min_t_days : minimum customer age in days to include (customers whose
        first purchase equals the observation date have T=0, which causes
        degenerate likelihood terms in the BG/NBD optimizer)

    Returns
    -------
    DataFrame with one row per customer:
        customer_id, recency_days, frequency, monetary_value,
        total_revenue, t_days, first_purchase, last_purchase
    """
    if as_of_date is None:
        as_of_date = df["order_date"].max().date()

    obs_date = pd.Timestamp(as_of_date)

    agg = (
        df.groupby("customer_id")
        .agg(
            first_purchase=("order_date", "min"),
            last_purchase=("order_date", "max"),
            total_transactions=("order_date", "count"),
            total_revenue=("revenue", "sum"),
            mean_revenue=("revenue", "mean"),
        )
        .reset_index()
    )

    # Filter out customers with too few transactions
    agg = agg[agg["total_transactions"] >= min_transactions].copy()

    # BG/NBD convention
    agg["t_days"] = (obs_date - agg["first_purchase"]).dt.days
    agg["recency_days"] = (agg["last_purchase"] - agg["first_purchase"]).dt.days
    agg["frequency"] = (agg["total_transactions"] - 1).clip(lower=0)  # repeat purchases

    # Drop customers with T=0 (first purchase on observation date) – they produce
    # degenerate BG/NBD likelihood terms (division by ~0) that cause non-convergence.
    # Also enforce the hard BG/NBD constraint: recency must be <= T.
    before = len(agg)
    agg = agg[agg["t_days"] >= min_t_days].copy()
    dropped_zero_t = before - len(agg)
    if dropped_zero_t:
        log.warning(
            f"Dropped {dropped_zero_t:,} customers with t_days < {min_t_days} "
            f"(would cause T≈0 instability in BG/NBD likelihood)"
        )

    invalid_recency = (agg["recency_days"] > agg["t_days"]).sum()
    if invalid_recency:
        log.warning(
            f"Clipping recency_days to t_days for {invalid_recency:,} customers "
            f"where recency > T (BG/NBD constraint violation)"
        )
        agg["recency_days"] = agg["recency_days"].clip(upper=agg["t_days"])

    # Monetary = avg revenue of repeat purchases (0-frequency customers use mean_revenue)
    # For customers with only 1 purchase, monetary = that purchase value
    repeat_mean = (
        df.groupby("customer_id")
        .apply(lambda g: g["revenue"].iloc[1:].mean() if len(g) > 1 else g["revenue"].mean())
        .rename("monetary_value")
        .reset_index()
    )
    agg = agg.merge(repeat_mean, on="customer_id", how="left")
    agg["monetary_value"] = agg["monetary_value"].fillna(agg["mean_revenue"])
    agg["monetary_value"] = agg["monetary_value"].clip(lower=0.01)  # Gamma-Gamma requires > 0

    log.info(
        f"RFM computed: {len(agg):,} customers | "
        f"avg frequency={agg['frequency'].mean():.2f} | "
        f"avg monetary=${agg['monetary_value'].mean():.2f}"
    )
    return agg[[
        "customer_id", "recency_days", "frequency",
        "monetary_value", "total_revenue", "t_days",
        "first_purchase", "last_purchase",
    ]]


# ---------------------------------------------------------------------------
# Cohort retention matrix
# ---------------------------------------------------------------------------

def compute_cohort_retention(df: pd.DataFrame) -> pd.DataFrame:
    """
    Build a cohort × period retention matrix suitable for heatmap plotting.

    Parameters
    ----------
    df : transactions DataFrame (customer_id, order_date, cohort_month columns)

    Returns
    -------
    DataFrame with columns:
        cohort_month, period_month, periods_since,
        customers_start, customers_active, retention_rate,
        total_revenue, avg_order_value, avg_frequency
    """
    df = df.copy()
    df["period_month"] = df["order_date"].dt.to_period("M").dt.to_timestamp()
    df["cohort_month"] = pd.to_datetime(df["cohort_month"]).dt.to_period("M").dt.to_timestamp()

    cohort_sizes = (
        df.groupby("cohort_month")["customer_id"]
        .nunique()
        .rename("customers_start")
        .reset_index()
    )

    period_activity = (
        df.groupby(["cohort_month", "period_month"])
        .agg(
            customers_active=("customer_id", "nunique"),
            total_revenue=("revenue", "sum"),
            avg_order_value=("revenue", "mean"),
        )
        .reset_index()
    )

    period_activity = period_activity.merge(cohort_sizes, on="cohort_month", how="left")
    period_activity["retention_rate"] = (
        period_activity["customers_active"] / period_activity["customers_start"]
    ).round(4)

    # periods_since in months
    period_activity["periods_since"] = (
        (period_activity["period_month"].dt.to_period("M") -
         period_activity["cohort_month"].dt.to_period("M"))
        .apply(lambda x: x.n)
    )

    # avg_frequency per cohort×period
    freq = (
        df.groupby(["cohort_month", "period_month", "customer_id"])
        .size()
        .reset_index(name="txns")
        .groupby(["cohort_month", "period_month"])["txns"]
        .mean()
        .rename("avg_frequency")
        .reset_index()
    )
    period_activity = period_activity.merge(freq, on=["cohort_month", "period_month"], how="left")

    return period_activity[[
        "cohort_month", "period_month", "periods_since",
        "customers_start", "customers_active", "retention_rate",
        "total_revenue", "avg_order_value", "avg_frequency",
    ]].sort_values(["cohort_month", "periods_since"])


# ---------------------------------------------------------------------------
# Write RFM back to DB
# ---------------------------------------------------------------------------

def save_rfm_features(rfm_df: pd.DataFrame, as_of_date: Optional[date] = None) -> int:
    """
    Upsert RFM features into clv.rfm_features.

    Returns number of rows written.
    """
    if as_of_date is None:
        as_of_date = date.today()

    records = [
        {
            "customer_id": row.customer_id,
            "as_of_date": as_of_date,
            "recency_days": int(row.recency_days),
            "frequency": int(row.frequency),
            "monetary_value": float(row.monetary_value),
            "total_revenue": float(row.total_revenue),
            "t_days": int(row.t_days),
        }
        for row in rfm_df.itertuples(index=False)
    ]

    upsert_sql = text("""
        INSERT INTO clv.rfm_features
            (customer_id, as_of_date, recency_days, frequency, monetary_value, total_revenue, t_days)
        VALUES
            (CAST(:customer_id AS uuid), :as_of_date, :recency_days, :frequency, :monetary_value, :total_revenue, :t_days)
        ON CONFLICT (customer_id, as_of_date)
        DO UPDATE SET
            recency_days   = EXCLUDED.recency_days,
            frequency      = EXCLUDED.frequency,
            monetary_value = EXCLUDED.monetary_value,
            total_revenue  = EXCLUDED.total_revenue,
            t_days         = EXCLUDED.t_days
    """)

    with get_sync_session() as session:
        session.execute(upsert_sql, records)

    log.info(f"Saved {len(records):,} RFM feature rows (as_of={as_of_date})")
    return len(records)


def save_cohort_metrics(cohort_df: pd.DataFrame) -> int:
    """Upsert cohort metrics into clv.cohort_metrics."""
    records = [
        {
            "cohort_month": row.cohort_month.date() if hasattr(row.cohort_month, "date") else row.cohort_month,
            "period_month": row.period_month.date() if hasattr(row.period_month, "date") else row.period_month,
            "periods_since": int(row.periods_since),
            "customers_start": int(row.customers_start),
            "customers_active": int(row.customers_active),
            "retention_rate": float(row.retention_rate) if pd.notna(row.retention_rate) else None,
            "total_revenue": float(row.total_revenue) if pd.notna(row.total_revenue) else None,
            "avg_order_value": float(row.avg_order_value) if pd.notna(row.avg_order_value) else None,
            "avg_frequency": float(row.avg_frequency) if pd.notna(row.avg_frequency) else None,
        }
        for row in cohort_df.itertuples(index=False)
    ]

    upsert_sql = text("""
        INSERT INTO clv.cohort_metrics
            (cohort_month, period_month, periods_since, customers_start, customers_active,
             retention_rate, total_revenue, avg_order_value, avg_frequency)
        VALUES
            (:cohort_month, :period_month, :periods_since, :customers_start, :customers_active,
             :retention_rate, :total_revenue, :avg_order_value, :avg_frequency)
        ON CONFLICT (cohort_month, period_month)
        DO UPDATE SET
            periods_since   = EXCLUDED.periods_since,
            customers_start = EXCLUDED.customers_start,
            customers_active= EXCLUDED.customers_active,
            retention_rate  = EXCLUDED.retention_rate,
            total_revenue   = EXCLUDED.total_revenue,
            avg_order_value = EXCLUDED.avg_order_value,
            avg_frequency   = EXCLUDED.avg_frequency
    """)

    with get_sync_session() as session:
        session.execute(upsert_sql, records)

    log.info(f"Saved {len(records):,} cohort metric rows")
    return len(records)
