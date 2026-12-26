"""
RFM-based customer segmentation.

Segments customers into 11 named groups using RFM score quintiles,
mirroring the classic "RFM Segmentation" grid popularised by
Rfm5Act / Klaviyo / HubSpot.

Segment boundaries
──────────────────
Recency, Frequency and Monetary scores are each binned 1–5 (5 = best).

Combined RFM score maps to a named segment via a lookup table.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd
from sqlalchemy import text

from clvforge.db.session import get_sync_session
from clvforge.utils.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Segment mapping: (r_score range, f_score range) → segment_name
# ---------------------------------------------------------------------------

_SEGMENT_RULES: list[
    tuple[tuple[int, int], tuple[int, int], str]
] = [
    ((5, 5), (5, 5), "champions"),
    ((4, 5), (4, 5), "loyal_customers"),
    ((4, 5), (3, 3), "potential_loyalists"),
    ((4, 5), (1, 2), "new_customers"),
    ((3, 4), (1, 2), "promising"),
    ((3, 3), (3, 3), "needs_attention"),
    ((2, 2), (3, 4), "at_risk"),
    ((2, 3), (2, 3), "about_to_sleep"),
    ((1, 1), (4, 5), "cannot_lose_them"),
    ((2, 2), (1, 2), "hibernating"),
    ((1, 1), (1, 2), "lost"),
]


# ---------------------------------------------------------------------------
# Quintile scoring
# ---------------------------------------------------------------------------

def _assign_quintile_scores(df: pd.DataFrame) -> pd.DataFrame:
    """
    Assign R, F, M quintile scores from 1–5.

    5 = best.

    Recency:
        Lower recency_days = better = higher score.

    Frequency:
        Higher frequency = better = higher score.

    Monetary:
        Higher monetary_value = better = higher score.

    Ranking before qcut is intentional. It prevents qcut from failing when
    many customers have identical values, which can otherwise cause duplicate
    bin edges.
    """

    df = df.copy()

    if df.empty:
        log.warning("No customers available for RFM segmentation")
        return df

    # ------------------------------------------------------------------
    # Validate required columns
    # ------------------------------------------------------------------

    required_columns = [
        "customer_id",
        "recency_days",
        "t_days",
        "frequency",
        "monetary_value",
    ]

    missing = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing:
        raise ValueError(
            f"Missing required RFM columns: {missing}"
        )

    # ------------------------------------------------------------------
    # Clean numeric columns
    # ------------------------------------------------------------------

    numeric_columns = [
        "recency_days",
        "t_days",
        "frequency",
        "monetary_value",
    ]

    for col in numeric_columns:
        df[col] = pd.to_numeric(
            df[col],
            errors="coerce",
        )

    # Remove rows where the required RFM values are missing.
    before = len(df)

    df = df.dropna(
        subset=numeric_columns
    ).copy()

    removed = before - len(df)

    if removed > 0:
        log.warning(
            f"Removed {removed:,} customers with missing RFM values"
        )

    if df.empty:
        log.warning("No valid RFM rows remain after cleaning")
        return df

    # ------------------------------------------------------------------
    # Number of bins
    # ------------------------------------------------------------------
    #
    # Normally this is 5.
    #
    # If there are fewer than 5 customers, use fewer bins so qcut
    # remains valid.
    # ------------------------------------------------------------------

    n_bins = min(5, len(df))

    if n_bins < 2:
        # A single customer cannot meaningfully receive quintile scores.
        df["r_score"] = 3
        df["f_score"] = 3
        df["m_score"] = 3
        df["rfm_score"] = 333

        log.warning(
            "Only one customer available; assigning neutral RFM scores"
        )

        return df

    # Labels must contain exactly n_bins values.
    ascending_labels = list(
        range(1, n_bins + 1)
    )

    descending_labels = list(
        range(n_bins, 0, -1)
    )

    # ------------------------------------------------------------------
    # RECENCY
    # ------------------------------------------------------------------
    #
    # Fewer days since the most recent purchase yields a higher recency score.
    #
    # Example:
    #
    # 1 day   → score 5
    # 30 days → score 4
    # 90 days → score 3
    # ...
    #
    # rank(method="first") guarantees unique ranking positions even
    # when many customers have identical recency values.
    # ------------------------------------------------------------------

    days_since_purchase = df["t_days"] - df["recency_days"]
    recency_rank = days_since_purchase.rank(
        method="first",
        ascending=True,
    )

    df["r_score"] = pd.qcut(
        recency_rank,
        q=n_bins,
        labels=descending_labels,
    ).astype(int)

    # ------------------------------------------------------------------
    # FREQUENCY
    # ------------------------------------------------------------------
    #
    # Higher frequency = better.
    # ------------------------------------------------------------------

    frequency_rank = df["frequency"].rank(
        method="first",
        ascending=True,
    )

    df["f_score"] = pd.qcut(
        frequency_rank,
        q=n_bins,
        labels=ascending_labels,
    ).astype(int)

    # ------------------------------------------------------------------
    # MONETARY
    # ------------------------------------------------------------------
    #
    # Higher monetary value = better.
    # ------------------------------------------------------------------

    monetary_rank = df["monetary_value"].rank(
        method="first",
        ascending=True,
    )

    df["m_score"] = pd.qcut(
        monetary_rank,
        q=n_bins,
        labels=ascending_labels,
    ).astype(int)

    # ------------------------------------------------------------------
    # Combined RFM score
    # ------------------------------------------------------------------

    df["rfm_score"] = (
        df["r_score"] * 100
        + df["f_score"] * 10
        + df["m_score"]
    )

    log.debug(
        "RFM quintile scoring completed successfully"
    )

    return df


# ---------------------------------------------------------------------------
# Segment mapping
# ---------------------------------------------------------------------------

def _map_to_segment(r: int, f: int) -> str:
    """
    Map (r_score, f_score) pair to a segment name.
    """

    for (
        (r_lo, r_hi),
        (f_lo, f_hi),
        name,
    ) in _SEGMENT_RULES:

        if (
            r_lo <= r <= r_hi
            and f_lo <= f <= f_hi
        ):
            return name

    # Catch-all
    return "hibernating"


# ---------------------------------------------------------------------------
# Compute segments
# ---------------------------------------------------------------------------

def compute_rfm_segments(
    rfm_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Compute RFM quintile scores and assign segment labels.

    Parameters
    ----------
    rfm_df :
        DataFrame with:

        customer_id
        recency_days
        frequency
        monetary_value

    Returns
    -------
    DataFrame with:

        r_score
        f_score
        m_score
        rfm_score
        segment_name
    """

    df = _assign_quintile_scores(rfm_df)

    if df.empty:
        return df

    # ------------------------------------------------------------------
    # Assign segment
    # ------------------------------------------------------------------

    df["segment_name"] = df.apply(
        lambda row: _map_to_segment(
            int(row["r_score"]),
            int(row["f_score"]),
        ),
        axis=1,
    )

    # ------------------------------------------------------------------
    # Log distribution
    # ------------------------------------------------------------------

    log.info(
        "Segment distribution:\n"
        f"{df['segment_name'].value_counts().to_string()}"
    )

    return df


# ---------------------------------------------------------------------------
# Persist segment assignments
# ---------------------------------------------------------------------------

def assign_segments(
    as_of_date: Optional[date] = None,
) -> None:
    """
    Load latest RFM, compute segments, and write to:

    - clv.clv_predictions.segment_id
    - clv.customer_segment_history

    customer_segment_history is maintained as an SCD-2 style history.
    """

    with get_sync_session() as session:
        rows = session.execute(text("""
            SELECT rf.customer_id::text AS customer_id, rf.recency_days, rf.t_days,
                   rf.frequency, rf.monetary_value, rf.total_revenue
            FROM clv.v_latest_clv lc
            JOIN clv.rfm_features rf ON rf.customer_id = lc.customer_id
                AND rf.as_of_date = lc.scoring_as_of
            WHERE (CAST(:cutoff AS date) IS NULL OR lc.scoring_as_of = :cutoff)
            ORDER BY rf.customer_id
        """), {"cutoff": as_of_date}).mappings().all()
    rfm_df = pd.DataFrame(rows)

    if rfm_df.empty:
        log.warning(
            "No RFM data – skipping segmentation"
        )
        return

    # ------------------------------------------------------------------
    # Compute segments
    # ------------------------------------------------------------------

    seg_df = compute_rfm_segments(rfm_df)

    if seg_df.empty:
        log.warning(
            "No segment data – skipping persistence"
        )
        return

    # ------------------------------------------------------------------
    # Persist
    # ------------------------------------------------------------------

    with get_sync_session() as session:

        # --------------------------------------------------------------
        # Fetch segment name → ID mapping
        # --------------------------------------------------------------

        seg_map = {
            row[0]: row[1]
            for row in session.execute(
                text(
                    """
                    SELECT
                        segment_name,
                        segment_id
                    FROM clv.segments
                    """
                )
            ).fetchall()
        }

        if not seg_map:
            raise RuntimeError(
                "No segments found in clv.segments"
            )

        # --------------------------------------------------------------
        # Expire current segment history records
        # --------------------------------------------------------------

        customer_ids = (
            seg_df["customer_id"]
            .astype(str)
            .tolist()
        )

        session.execute(
            text(
                """
                UPDATE clv.customer_segment_history
                SET valid_to = now()
                WHERE valid_to IS NULL
                  AND customer_id::text = ANY(:ids)
                """
            ),
            {
                "ids": customer_ids
            },
        )

        # --------------------------------------------------------------
        # Insert new segment history records
        # --------------------------------------------------------------

        history_records = []

        for row in seg_df.itertuples(index=False):

            segment_id = seg_map.get(
                row.segment_name
            )

            if segment_id is None:
                log.warning(
                    f"No segment_id found for "
                    f"segment '{row.segment_name}' "
                    f"customer={row.customer_id}"
                )
                continue

            history_records.append(
                {
                    "customer_id": row.customer_id,
                    "segment_id": segment_id,
                    "assigned_by": "pipeline",
                }
            )

        if history_records:

            session.execute(
                text(
                    """
                    INSERT INTO clv.customer_segment_history (
                        customer_id,
                        segment_id,
                        assigned_by
                    )
                    VALUES (
                        CAST(:customer_id AS uuid),
                        :segment_id,
                        :assigned_by
                    )
                    """
                ),
                history_records,
            )

        # --------------------------------------------------------------
        # Update latest CLV prediction with segment_id
        # --------------------------------------------------------------

        for row in seg_df.itertuples(index=False):

            seg_id = seg_map.get(
                row.segment_name
            )

            if seg_id is None:
                continue

            session.execute(
                text(
                    """
                    UPDATE clv.clv_predictions
                    SET segment_id = :seg_id
                    WHERE customer_id = CAST(:cid AS uuid)
                      AND prediction_id = (
                          SELECT prediction_id
                          FROM clv.clv_predictions
                          WHERE customer_id = CAST(:cid AS uuid)
                          ORDER BY predicted_at DESC, prediction_id DESC
                          LIMIT 1
                      )
                    """
                ),
                {
                    "seg_id": seg_id,
                    "cid": row.customer_id,
                },
            )

    log.info(
        f"Segment assignments written for "
        f"{len(seg_df):,} customers"
    )


# ---------------------------------------------------------------------------
# Segment statistics helper
# ---------------------------------------------------------------------------

def get_segment_summary(
    rfm_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Return per-segment aggregated statistics.

    Columns
    -------
    segment_name
    customer_count
    avg_recency_days
    avg_frequency
    avg_monetary_value
    avg_total_revenue
    """

    seg_df = compute_rfm_segments(
        rfm_df
    )

    if seg_df.empty:
        return pd.DataFrame(
            columns=[
                "segment_name",
                "customer_count",
                "avg_recency_days",
                "avg_frequency",
                "avg_monetary_value",
                "avg_total_revenue",
            ]
        )

    summary = (
        seg_df
        .groupby("segment_name")
        .agg(
            customer_count=(
                "customer_id",
                "count",
            ),
            avg_recency_days=(
                "recency_days",
                "mean",
            ),
            avg_frequency=(
                "frequency",
                "mean",
            ),
            avg_monetary_value=(
                "monetary_value",
                "mean",
            ),
            avg_total_revenue=(
                "total_revenue",
                "mean",
            ),
        )
        .round(2)
        .reset_index()
        .sort_values(
            "customer_count",
            ascending=False,
        )
    )

    return summary