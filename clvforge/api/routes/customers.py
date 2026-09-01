"""Customer endpoints – lookup, CLV detail, batch scoring."""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from clvforge.api.schemas.clv import (
    CLVBatchRequest,
    CLVBatchResponse,
    CustomerDetail,
    CustomerSummary,
    PaginatedResponse,
    RFMFeatureOut,
)
from clvforge.db.session import get_db
from clvforge.utils.logger import get_logger

router = APIRouter(prefix="/customers", tags=["customers"])
log = get_logger(__name__)


# ---------------------------------------------------------------------------
# List customers (paginated)
# ---------------------------------------------------------------------------

@router.get("/", response_model=PaginatedResponse, summary="List customers")
async def list_customers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    segment: Optional[str] = Query(default=None),
    channel: Optional[str] = Query(default=None),
    cohort_from: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    cohort_to: Optional[str] = Query(default=None, description="YYYY-MM-DD"),
    churn_risk: Optional[str] = Query(default=None, pattern="^(low|medium|high)$"),
    db: AsyncSession = Depends(get_db),
) -> PaginatedResponse:
    offset = (page - 1) * page_size

    filters = _build_customer_filters(segment, channel, cohort_from, cohort_to, churn_risk)
    where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""

    count_sql = text(f"""
        SELECT COUNT(*) FROM clv.v_latest_clv {where_clause}
    """)
    data_sql = text(f"""
        SELECT
            customer_id, external_id, cohort_month, channel_name, region_name,
            segment_name, acquired_at, predicted_clv, predicted_clv_90d,
            predicted_clv_180d, predicted_clv_365d, alive_probability,
            churn_risk, ensemble_clv, model_version, predicted_at
        FROM clv.v_latest_clv
        {where_clause}
        ORDER BY ensemble_clv DESC NULLS LAST
        LIMIT :limit OFFSET :offset
    """)

    params = _filter_params(segment, channel, cohort_from, cohort_to, churn_risk)
    total_result = await db.execute(count_sql, params)
    total = total_result.scalar_one()

    rows_result = await db.execute(data_sql, {**params, "limit": page_size, "offset": offset})
    rows = rows_result.fetchall()

    items = [_row_to_customer_detail(r) for r in rows]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        pages=max(1, (total + page_size - 1) // page_size),
    )


# ---------------------------------------------------------------------------
# Get single customer by ID
# ---------------------------------------------------------------------------

@router.get("/{customer_id}", response_model=CustomerDetail, summary="Get customer CLV detail")
async def get_customer(
    customer_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> CustomerDetail:
    sql = text("""
        SELECT
            customer_id, external_id, cohort_month, channel_name, region_name,
            segment_name, acquired_at, predicted_clv, predicted_clv_90d,
            predicted_clv_180d, predicted_clv_365d, alive_probability,
            churn_risk, ensemble_clv, model_version, predicted_at
        FROM clv.v_latest_clv
        WHERE customer_id = :cid
    """)
    result = await db.execute(sql, {"cid": str(customer_id)})
    row = result.fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
    return _row_to_customer_detail(row)


# ---------------------------------------------------------------------------
# Get customer RFM features
# ---------------------------------------------------------------------------

@router.get("/{customer_id}/rfm", response_model=RFMFeatureOut, summary="Get RFM features")
async def get_customer_rfm(
    customer_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> RFMFeatureOut:
    sql = text("""
        SELECT customer_id, as_of_date, recency_days, frequency,
               monetary_value::float, total_revenue::float, t_days
        FROM clv.rfm_features
        WHERE customer_id = :cid
        ORDER BY as_of_date DESC LIMIT 1
    """)
    result = await db.execute(sql, {"cid": str(customer_id)})
    row = result.fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="RFM features not found")
    return RFMFeatureOut(
        customer_id=row[0],
        as_of_date=row[1],
        recency_days=row[2],
        frequency=row[3],
        monetary_value=float(row[4]),
        total_revenue=float(row[5]),
        t_days=row[6],
    )


# ---------------------------------------------------------------------------
# Batch CLV lookup
# ---------------------------------------------------------------------------

@router.post("/batch", response_model=CLVBatchResponse, summary="Batch CLV lookup")
async def batch_clv(
    request: CLVBatchRequest,
    db: AsyncSession = Depends(get_db),
) -> CLVBatchResponse:
    sql = text("""
        SELECT
            customer_id, external_id, cohort_month, channel_name, region_name,
            segment_name, acquired_at, predicted_clv, predicted_clv_90d,
            predicted_clv_180d, predicted_clv_365d, alive_probability,
            churn_risk, ensemble_clv, model_version, predicted_at
        FROM clv.v_latest_clv
        WHERE external_id = ANY(:ids)
        LIMIT 500
    """)
    result = await db.execute(sql, {"ids": request.customer_ids})
    rows = result.fetchall()
    items = [_row_to_customer_detail(r) for r in rows]
    return CLVBatchResponse(results=items, total=len(items))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_customer_filters(segment, channel, cohort_from, cohort_to, churn_risk) -> list[str]:
    f = []
    if segment:
        f.append("segment_name = :segment")
    if channel:
        f.append("channel_name = :channel")
    if cohort_from:
        f.append("cohort_month >= CAST(:cohort_from AS date)")
    if cohort_to:
        f.append("cohort_month <= CAST(:cohort_to AS date)")
    if churn_risk:
        f.append("churn_risk = :churn_risk")
    return f


def _filter_params(segment, channel, cohort_from, cohort_to, churn_risk) -> dict:
    p: dict = {}
    if segment:
        p["segment"] = segment
    if channel:
        p["channel"] = channel
    if cohort_from:
        p["cohort_from"] = cohort_from
    if cohort_to:
        p["cohort_to"] = cohort_to
    if churn_risk:
        p["churn_risk"] = churn_risk
    return p


def _row_to_customer_detail(row) -> CustomerDetail:
    return CustomerDetail(
        customer_id=row[0],
        external_id=row[1],
        cohort_month=row[2],
        channel_name=row[3],
        region_name=row[4],
        segment_name=row[5],
        acquired_at=row[6],
        predicted_clv=float(row[7]) if row[7] is not None else None,
        predicted_clv_90d=float(row[8]) if row[8] is not None else None,
        predicted_clv_180d=float(row[9]) if row[9] is not None else None,
        predicted_clv_365d=float(row[10]) if row[10] is not None else None,
        alive_probability=float(row[11]) if row[11] is not None else None,
        churn_risk=row[12],
        ensemble_clv=float(row[13]) if row[13] is not None else None,
        model_version=row[14],
        predicted_at=row[15],
    )
