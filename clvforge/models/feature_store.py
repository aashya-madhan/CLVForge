"""Point-in-time features for undiscounted future revenue forecasts."""

import numpy as np
import pandas as pd

from clvforge.pipeline.features import compute_rfm


class TemporalEvaluationUnavailable(ValueError):
    """The declared transaction history cannot support temporal evaluation."""


def build_feature_matrix(rfm, cutoff):
    """Use purchase-derived features only, as metadata has no historical versions."""
    df = rfm.copy()
    cohort = df["first_purchase"].dt.to_period("M").dt.to_timestamp()
    df["cohort_age_days"] = (pd.Timestamp(cutoff) - cohort).dt.days
    month = cohort.dt.month
    df["cohort_month_sin"] = np.sin(2 * np.pi * month / 12)
    df["cohort_month_cos"] = np.cos(2 * np.pi * month / 12)
    age = df["t_days"].clip(lower=1)
    df["purchase_rate"] = df["frequency"] / age
    df["revenue_per_day"] = df["total_revenue"] / age
    df["recency_ratio"] = df["recency_days"] / age
    df["avg_inter_purchase_days"] = (
        df["recency_days"] / df["frequency"].where(df["frequency"] > 0)
    ).fillna(df["t_days"])
    df["frequency_log"] = np.log1p(df["frequency"])
    df["monetary_log"] = np.log1p(df["monetary_value"])
    return df


def get_training_features(transactions, cutoff, observed_through, horizon_days=365):
    """Build one snapshot for an inclusive cutoff and a fully observed target window."""
    cutoff = pd.Timestamp(cutoff).normalize()
    end = cutoff + pd.Timedelta(days=horizon_days)
    if horizon_days < 1:
        raise ValueError("The forecast horizon must be positive")
    if end > pd.Timestamp(observed_through).normalize():
        raise TemporalEvaluationUnavailable("Target window extends past verified data coverage")

    features = build_feature_matrix(compute_rfm(transactions, cutoff, min_t_days=0), cutoff)
    dates = pd.to_datetime(transactions["order_date"]).dt.normalize()
    future = transactions.loc[(dates > cutoff) & (dates <= end), ["customer_id", "revenue"]].copy()
    future["revenue"] = future["revenue"].astype(float)
    if not np.isfinite(future["revenue"]).all() or (future["revenue"] < 0).any():
        raise ValueError("Target transactions must have finite nonnegative revenue")
    totals = future.groupby("customer_id")["revenue"].sum()
    features["target_clv"] = features["customer_id"].map(totals).fillna(0.0)
    if "external_id" in transactions:
        # Source IDs provide stable row ordering across database reloads.
        # The ID is not returned as a feature or given to preprocessing.
        stable_ids = transactions.drop_duplicates("customer_id").set_index("customer_id")["external_id"]
        features = features.sort_values(
            "customer_id", key=lambda ids: ids.map(stable_ids), kind="stable"
        )
    return features
