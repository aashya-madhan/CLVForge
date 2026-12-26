"""Analytics endpoints – portfolio KPIs, CLV distribution, channel/revenue breakdowns."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from clvforge.db.session import get_db
from clvforge.utils.logger import get_logger

router = APIRouter(prefix="/analytics", tags=["analytics"])
log = get_logger(__name__)


@router.get("/portfolio-kpis", summary="Portfolio-level KPIs")
async def portfolio_kpis(db: AsyncSession = Depends(get_db)) -> dict:
    """Return headline KPIs for the customer portfolio."""
    sql = text("""
        SELECT
            COUNT(DISTINCT customer_id)                              AS total_customers,
            ROUND(AVG(predicted_clv)::numeric, 2)                   AS avg_predicted_clv,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP
                  (ORDER BY predicted_clv)::numeric, 2)             AS median_predicted_clv,
            ROUND(SUM(predicted_clv)::numeric, 2)                    AS total_portfolio_clv,
            ROUND(AVG(alive_probability)::numeric, 4)               AS avg_p_alive,
            COUNT(*) FILTER (WHERE churn_risk = 'high')             AS high_churn_count,
            COUNT(*) FILTER (WHERE churn_risk = 'medium')           AS medium_churn_count,
            COUNT(*) FILTER (WHERE churn_risk = 'low')              AS low_churn_count,
            COUNT(DISTINCT segment_name)                            AS active_segments,
            MAX(horizon_days), MAX(predicted_at), MAX(scoring_as_of), MAX(annual_discount_rate)
        FROM clv.v_latest_clv
    """)
    result = await db.execute(sql)
    row = result.fetchone()
    if row is None:
        return {}
    return {
        "total_customers": row[0],
        "avg_predicted_clv": float(row[1]) if row[1] is not None else None,
        "median_predicted_clv": float(row[2]) if row[2] is not None else None,
        "total_portfolio_clv": float(row[3]) if row[3] is not None else None,
        "avg_p_alive": float(row[4]) if row[4] is not None else None,
        "high_churn_count": row[5],
        "medium_churn_count": row[6],
        "low_churn_count": row[7],
        "active_segments": row[8],
        "horizon_days": row[9],
        "scored_at": row[10],
        "scoring_as_of": row[11],
        "annual_discount_rate": float(row[12]) if row[12] is not None else None,
    }


@router.get("/clv-distribution", summary="CLV percentile distribution")
async def clv_distribution(
    bins: int = Query(default=20, ge=5, le=100),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return Rank-based CLV buckets with approximately equal counts."""
    sql = text("""
        WITH buckets AS (
            SELECT
                NTILE(:bins) OVER (ORDER BY predicted_clv, customer_id) AS bucket,
                predicted_clv::float AS clv
            FROM clv.v_latest_clv
        )
        SELECT
            bucket,
            MIN(clv)   AS clv_min,
            MAX(clv)   AS clv_max,
            AVG(clv)   AS clv_mean,
            COUNT(*)   AS customer_count
        FROM buckets
        GROUP BY bucket
        ORDER BY bucket
    """)
    result = await db.execute(sql, {"bins": bins})
    return {
        "bins": [
            {
                "bucket": r[0],
                "clv_min": round(float(r[1] or 0), 2),
                "clv_max": round(float(r[2] or 0), 2),
                "clv_mean": round(float(r[3] or 0), 2),
                "customer_count": r[4],
            }
            for r in result.fetchall()
        ]
    }


@router.get("/channel-performance", summary="CLV by acquisition channel")
async def channel_performance(db: AsyncSession = Depends(get_db)) -> list[dict]:
    """Return average CLV, retention, and customer count per acquisition channel."""
    sql = text("""
        SELECT
            COALESCE(channel_name, 'unknown')                AS channel,
            COUNT(*)                                         AS customers,
            ROUND(AVG(predicted_clv)::numeric, 2)           AS avg_clv,
            ROUND(AVG(ensemble_clv)::numeric, 2)            AS avg_ensemble_clv,
            ROUND(AVG(alive_probability)::numeric, 4)        AS avg_p_alive,
            COUNT(*) FILTER (WHERE churn_risk = 'high')     AS high_churn
        FROM clv.v_latest_clv
        GROUP BY channel_name
        ORDER BY avg_clv DESC NULLS LAST, channel
    """)
    result = await db.execute(sql)
    return [
        {
            "channel": r[0], "customers": r[1],
            "avg_clv": float(r[2] or 0), "avg_ensemble_clv": float(r[3] or 0),
            "avg_p_alive": float(r[4] or 0), "high_churn": r[5],
        }
        for r in result.fetchall()
    ]


@router.get("/revenue-trend", summary="Monthly revenue trend")
async def revenue_trend(
    months: int = Query(default=24, ge=3, le=60),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Return monthly total revenue and unique customer count."""
    sql = text("""
        WITH latest AS (SELECT MAX(order_date AT TIME ZONE 'UTC') AS last_order FROM clv.transactions)
        SELECT DATE_TRUNC('month', order_date AT TIME ZONE 'UTC')::date AS month,
               SUM(revenue)::float, COUNT(DISTINCT customer_id),
               AVG(revenue)::float, COUNT(*)
        FROM clv.transactions CROSS JOIN latest
        WHERE (order_date AT TIME ZONE 'UTC') >= DATE_TRUNC('month', last_order)
          - make_interval(months => :months - 1)
        GROUP BY 1
        ORDER BY 1
    """)
    result = await db.execute(sql, {"months": months})
    return [
        {
            "month": str(r[0]),
            "total_revenue": round(float(r[1] or 0), 2),
            "unique_customers": r[2],
            "avg_order_value": round(float(r[3] or 0), 2),
            "total_orders": r[4],
        }
        for r in result.fetchall()
    ]


@router.get("/top-customers", summary="Top customers by CLV")
async def top_customers(
    limit: int = Query(default=20, ge=1, le=100),
    segment: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """Return the top N customers ranked by primary revenue CLV."""
    where = "WHERE segment_name = :segment" if segment else ""
    sql = text(f"""
        SELECT customer_id::text, 'CID-' || left(replace(customer_id::text, '-', ''), 12), segment_name,
               channel_name, cohort_month::text,
               ensemble_clv::float, predicted_clv::float,
               alive_probability::float, churn_risk
        FROM clv.v_latest_clv
        {where}
        ORDER BY predicted_clv DESC, customer_id
        LIMIT :limit
    """)
    params: dict = {"limit": limit}
    if segment:
        params["segment"] = segment

    result = await db.execute(sql, params)
    return [
        {
            "customer_id": r[0], "external_id": r[1], "segment": r[2],
            "channel": r[3], "cohort_month": r[4],
            "ensemble_clv": round(float(r[5]), 2) if r[5] is not None else None,
            "predicted_clv": round(float(r[6] or 0), 2),
            "alive_probability": round(float(r[7]), 4) if r[7] is not None else None,
            "churn_risk": r[8],
        }
        for r in result.fetchall()
    ]
