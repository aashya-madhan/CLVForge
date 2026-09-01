"""Cohort analysis endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from clvforge.api.schemas.clv import CohortMetricOut, CohortRetentionMatrix, SegmentSummaryOut
from clvforge.db.session import get_db
from clvforge.utils.logger import get_logger

router = APIRouter(prefix="/cohorts", tags=["cohorts"])
log = get_logger(__name__)


@router.get("/", response_model=list[CohortMetricOut], summary="List cohort metrics")
async def list_cohort_metrics(
    cohort_from: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    cohort_to: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    max_periods: int = Query(default=24, ge=1, le=60),
    db: AsyncSession = Depends(get_db),
) -> list[CohortMetricOut]:
    filters = ["periods_since <= :max_periods"]
    params: dict = {"max_periods": max_periods}

    if cohort_from:
        filters.append("cohort_month >= CAST(:cohort_from AS date)")
        params["cohort_from"] = cohort_from
    if cohort_to:
        filters.append("cohort_month <= CAST(:cohort_to AS date)")
        params["cohort_to"] = cohort_to

    where = "WHERE " + " AND ".join(filters)
    sql = text(f"""
        SELECT cohort_month, period_month, periods_since, customers_start,
               customers_active, retention_rate::float, total_revenue::float,
               avg_order_value::float, avg_frequency::float
        FROM clv.cohort_metrics
        {where}
        ORDER BY cohort_month, periods_since
    """)
    result = await db.execute(sql, params)
    return [
        CohortMetricOut(
            cohort_month=r[0], period_month=r[1], periods_since=r[2],
            customers_start=r[3], customers_active=r[4],
            retention_rate=r[5], total_revenue=r[6],
            avg_order_value=r[7], avg_frequency=r[8],
        )
        for r in result.fetchall()
    ]


@router.get("/retention-matrix", response_model=CohortRetentionMatrix,
            summary="Retention heatmap matrix")
async def retention_matrix(
    max_periods: int = Query(default=12, ge=1, le=36),
    cohort_limit: int = Query(default=24, ge=1, le=60),
    db: AsyncSession = Depends(get_db),
) -> CohortRetentionMatrix:
    sql = text("""
        SELECT cohort_month, periods_since,
               retention_rate::float, total_revenue::float
        FROM clv.cohort_metrics
        WHERE periods_since <= :max_periods
        ORDER BY cohort_month, periods_since
    """)
    result = await db.execute(sql, {"max_periods": max_periods})
    rows = result.fetchall()

    from collections import defaultdict
    import datetime

    data: dict = defaultdict(dict)
    for row in rows:
        data[row[0]][row[1]] = (row[2], row[3])

    cohorts = sorted(data.keys(), reverse=True)[:cohort_limit]
    periods = list(range(0, max_periods + 1))

    retention_matrix: list[list] = []
    revenue_matrix: list[list] = []
    for cohort in cohorts:
        ret_row, rev_row = [], []
        for p in periods:
            cell = data[cohort].get(p)
            ret_row.append(cell[0] if cell else None)
            rev_row.append(cell[1] if cell else None)
        retention_matrix.append(ret_row)
        revenue_matrix.append(rev_row)

    return CohortRetentionMatrix(
        cohorts=cohorts,
        periods=periods,
        retention_matrix=retention_matrix,
        revenue_matrix=revenue_matrix,
    )


@router.get("/segments", response_model=list[SegmentSummaryOut], summary="Segment CLV summary")
async def segment_summary(
    db: AsyncSession = Depends(get_db),
) -> list[SegmentSummaryOut]:
    sql = text("""
        SELECT
            s.segment_name,
            COUNT(DISTINCT lc.customer_id)              AS customer_count,
            AVG(rf.recency_days)::float                 AS avg_recency_days,
            AVG(rf.frequency)::float                    AS avg_frequency,
            AVG(rf.monetary_value)::float               AS avg_monetary_value,
            AVG(rf.total_revenue)::float                AS avg_total_revenue,
            AVG(lc.predicted_clv)::float                AS avg_predicted_clv
        FROM clv.v_latest_clv lc
        LEFT JOIN clv.rfm_features rf ON rf.customer_id = lc.customer_id
            AND rf.as_of_date = (SELECT MAX(as_of_date) FROM clv.rfm_features)
        LEFT JOIN clv.segments s ON s.segment_name = lc.segment_name
        WHERE lc.segment_name IS NOT NULL
        GROUP BY s.segment_name
        ORDER BY avg_predicted_clv DESC NULLS LAST
    """)
    result = await db.execute(sql)
    return [
        SegmentSummaryOut(
            segment_name=r[0],
            customer_count=r[1],
            avg_recency_days=r[2],
            avg_frequency=r[3],
            avg_monetary_value=r[4],
            avg_total_revenue=r[5],
            avg_predicted_clv=r[6],
        )
        for r in result.fetchall()
    ]
