"""Pydantic schemas for CLV prediction endpoints."""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# Shared base
# ---------------------------------------------------------------------------

class CLVBase(BaseModel):
    model_config = {"from_attributes": True, "protected_namespaces": ()}


# ---------------------------------------------------------------------------
# Customer schemas
# ---------------------------------------------------------------------------

class CustomerSummary(CLVBase):
    customer_id: UUID
    external_id: Optional[str] = None
    cohort_month: Optional[date] = None
    channel_name: Optional[str] = None
    region_name: Optional[str] = None
    segment_name: Optional[str] = None
    acquired_at: Optional[datetime] = None
    is_active: Optional[bool] = None


class CustomerDetail(CustomerSummary):
    predicted_clv: Optional[float] = None
    predicted_clv_90d: Optional[float] = None
    predicted_clv_180d: Optional[float] = None
    predicted_clv_365d: Optional[float] = None
    alive_probability: Optional[float] = None
    churn_risk: Optional[str] = None
    ensemble_clv: Optional[float] = None
    model_version: Optional[str] = None
    predicted_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# CLV prediction schemas
# ---------------------------------------------------------------------------

class CLVPredictionOut(CLVBase):
    prediction_id: int
    customer_id: UUID
    model_version: str
    predicted_at: datetime
    horizon_days: int
    predicted_clv: float
    predicted_clv_90d: Optional[float] = None
    predicted_clv_180d: Optional[float] = None
    predicted_clv_365d: Optional[float] = None
    predicted_purchases: Optional[float] = None
    alive_probability: Optional[float] = None
    churn_risk: Optional[str] = None
    xgb_clv: Optional[float] = None
    ensemble_clv: Optional[float] = None
    segment_id: Optional[int] = None


# ---------------------------------------------------------------------------
# Cohort schemas
# ---------------------------------------------------------------------------

class CohortMetricOut(CLVBase):
    cohort_month: date
    period_month: date
    periods_since: int
    customers_start: int
    customers_active: int
    retention_rate: Optional[float] = None
    total_revenue: Optional[float] = None
    avg_order_value: Optional[float] = None
    avg_frequency: Optional[float] = None


class CohortRetentionMatrix(BaseModel):
    cohorts: list[date]
    periods: list[int]
    retention_matrix: list[list[Optional[float]]]   # [cohort_idx][period_idx]
    revenue_matrix: list[list[Optional[float]]]


# ---------------------------------------------------------------------------
# Segment schemas
# ---------------------------------------------------------------------------

class SegmentSummaryOut(BaseModel):
    segment_name: str
    customer_count: int
    avg_recency_days: Optional[float] = None
    avg_frequency: Optional[float] = None
    avg_monetary_value: Optional[float] = None
    avg_total_revenue: Optional[float] = None
    avg_predicted_clv: Optional[float] = None


# ---------------------------------------------------------------------------
# RFM schemas
# ---------------------------------------------------------------------------

class RFMFeatureOut(CLVBase):
    customer_id: UUID
    as_of_date: date
    recency_days: int
    frequency: int
    monetary_value: float
    total_revenue: float
    t_days: int


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------

class PaginatedResponse(BaseModel):
    items: list
    total: int
    page: int
    page_size: int
    pages: int
