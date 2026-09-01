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
    is_active: bool = True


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


class CLVBatchRequest(BaseModel):
    customer_ids: list[str] = Field(..., min_length=1, max_length=500)
    horizon_days: int = Field(default=365, ge=1, le=1825)


class CLVBatchResponse(BaseModel):
    results: list[CustomerDetail]
    total: int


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


# ---------------------------------------------------------------------------
# Pipeline / run schemas
# ---------------------------------------------------------------------------

class PipelineRunOut(CLVBase):
    run_id: int
    run_name: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str
    rows_ingested: Optional[int] = None
    rows_scored: Optional[int] = None
    error_msg: Optional[str] = None


class PipelineTriggerRequest(BaseModel):
    model_config = {"protected_namespaces": ()}

    run_type: str = Field(
        default="full",
        pattern="^(full|ingest|score|features|segment)$",
    )
    file_path: Optional[str] = None
    model_version: Optional[str] = None
    generate_synthetic: bool = False


# ---------------------------------------------------------------------------
# Model registry schemas
# ---------------------------------------------------------------------------

class ModelRegistryOut(CLVBase):
    model_id: int
    model_name: str
    model_version: str
    artifact_path: str
    trained_at: datetime
    training_rows: Optional[int] = None
    metrics: Optional[dict] = None
    hyperparams: Optional[dict] = None
    is_active: bool
