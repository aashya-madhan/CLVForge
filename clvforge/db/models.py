"""
SQLAlchemy ORM models mirroring clv.* schema.

All tables live in the `clv` schema defined in Base.__table_args__.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from clvforge.db.base import Base, TimestampMixin


# ---------------------------------------------------------------------------
# Lookup / dimension tables
# ---------------------------------------------------------------------------

class Channel(Base):
    __tablename__ = "channels"

    channel_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    channel_name: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    customers: Mapped[list["Customer"]] = relationship(back_populates="channel")


class Segment(Base):
    __tablename__ = "segments"

    segment_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    segment_name: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    description: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Region(Base):
    __tablename__ = "regions"

    region_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    region_name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    country: Mapped[Optional[str]] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    customers: Mapped[list["Customer"]] = relationship(back_populates="region")


# ---------------------------------------------------------------------------
# Customer
# ---------------------------------------------------------------------------

class Customer(Base, TimestampMixin):
    __tablename__ = "customers"

    customer_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid4
    )
    external_id: Mapped[Optional[str]] = mapped_column(String(120), unique=True)
    email: Mapped[Optional[str]] = mapped_column(String(254))
    channel_id: Mapped[Optional[int]] = mapped_column(
        SmallInteger, ForeignKey("clv.channels.channel_id")
    )
    region_id: Mapped[Optional[int]] = mapped_column(
        SmallInteger, ForeignKey("clv.regions.region_id")
    )
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cohort_month: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # relationships
    channel: Mapped[Optional[Channel]] = relationship(back_populates="customers")
    region: Mapped[Optional[Region]] = relationship(back_populates="customers")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="customer")
    rfm_features: Mapped[list["RFMFeature"]] = relationship(back_populates="customer")
    clv_predictions: Mapped[list["CLVPrediction"]] = relationship(back_populates="customer")
    segment_history: Mapped[list["CustomerSegmentHistory"]] = relationship(back_populates="customer")


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------

class Transaction(Base):
    __tablename__ = "transactions"

    transaction_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid4
    )
    customer_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("clv.customers.customer_id", ondelete="CASCADE"),
        nullable=False,
    )
    order_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    product_category: Mapped[Optional[str]] = mapped_column(String(120))
    channel_id: Mapped[Optional[int]] = mapped_column(
        SmallInteger, ForeignKey("clv.channels.channel_id")
    )
    region_id: Mapped[Optional[int]] = mapped_column(
        SmallInteger, ForeignKey("clv.regions.region_id")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    customer: Mapped[Customer] = relationship(back_populates="transactions")

    __table_args__ = (
        CheckConstraint("revenue >= 0", name="ck_transactions_revenue_positive"),
        CheckConstraint("quantity > 0", name="ck_transactions_quantity_positive"),
        {"schema": "clv"},
    )


# ---------------------------------------------------------------------------
# Cohort Metrics
# ---------------------------------------------------------------------------

class CohortMetric(Base):
    __tablename__ = "cohort_metrics"

    cohort_metrics_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    cohort_month: Mapped[date] = mapped_column(Date, nullable=False)
    period_month: Mapped[date] = mapped_column(Date, nullable=False)
    periods_since: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    customers_start: Mapped[int] = mapped_column(Integer, nullable=False)
    customers_active: Mapped[int] = mapped_column(Integer, nullable=False)
    retention_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 4))
    total_revenue: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4))
    avg_order_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    avg_frequency: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("cohort_month", "period_month", name="uq_cohort_metrics"),
        {"schema": "clv"},
    )


# ---------------------------------------------------------------------------
# RFM Features
# ---------------------------------------------------------------------------

class RFMFeature(Base):
    __tablename__ = "rfm_features"

    rfm_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("clv.customers.customer_id"),
        nullable=False,
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    recency_days: Mapped[int] = mapped_column(Integer, nullable=False)
    frequency: Mapped[int] = mapped_column(Integer, nullable=False)
    monetary_value: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    total_revenue: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    t_days: Mapped[int] = mapped_column(Integer, nullable=False)

    customer: Mapped[Customer] = relationship(back_populates="rfm_features")

    __table_args__ = (
        UniqueConstraint("customer_id", "as_of_date", name="uq_rfm_customer_date"),
        {"schema": "clv"},
    )


# ---------------------------------------------------------------------------
# CLV Predictions
# ---------------------------------------------------------------------------

class CLVPrediction(Base):
    __tablename__ = "clv_predictions"

    prediction_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("clv.customers.customer_id"),
        nullable=False,
    )
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    predicted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    horizon_days: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_purchases: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 4))
    predicted_clv: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False)
    predicted_clv_90d: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    predicted_clv_180d: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    predicted_clv_365d: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    alive_probability: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 4))
    churn_risk: Mapped[Optional[str]] = mapped_column(String(10))
    segment_id: Mapped[Optional[int]] = mapped_column(
        SmallInteger, ForeignKey("clv.segments.segment_id")
    )
    xgb_clv: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))
    ensemble_clv: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 4))

    customer: Mapped[Customer] = relationship(back_populates="clv_predictions")

    __table_args__ = (
        CheckConstraint(
            "churn_risk IN ('low','medium','high')",
            name="ck_clv_pred_churn_risk",
        ),
        {"schema": "clv"},
    )


# ---------------------------------------------------------------------------
# Model Registry
# ---------------------------------------------------------------------------

class ModelRegistry(Base):
    __tablename__ = "model_registry"

    model_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    artifact_path: Mapped[str] = mapped_column(Text, nullable=False)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    training_rows: Mapped[Optional[int]] = mapped_column(Integer)
    metrics: Mapped[Optional[dict]] = mapped_column(JSONB)
    hyperparams: Mapped[Optional[dict]] = mapped_column(JSONB)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("model_name", "model_version", name="uq_model_registry"),
        {"schema": "clv"},
    )


# ---------------------------------------------------------------------------
# Pipeline Runs
# ---------------------------------------------------------------------------

class PipelineRun(Base):
    __tablename__ = "pipeline_runs"

    run_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_name: Mapped[str] = mapped_column(String(120), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    rows_ingested: Mapped[Optional[int]] = mapped_column(Integer)
    rows_scored: Mapped[Optional[int]] = mapped_column(Integer)
    error_msg: Mapped[Optional[str]] = mapped_column(Text)
    metadata_: Mapped[Optional[dict]] = mapped_column("metadata", JSONB)

    __table_args__ = (
        CheckConstraint(
            "status IN ('running','success','failed','cancelled')",
            name="ck_pipeline_runs_status",
        ),
        {"schema": "clv"},
    )


# ---------------------------------------------------------------------------
# Customer Segment History
# ---------------------------------------------------------------------------

class CustomerSegmentHistory(Base):
    __tablename__ = "customer_segment_history"

    history_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("clv.customers.customer_id"),
        nullable=False,
    )
    segment_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey("clv.segments.segment_id"), nullable=False
    )
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    valid_to: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    assigned_by: Mapped[str] = mapped_column(String(40), nullable=False, default="pipeline")

    customer: Mapped[Customer] = relationship(back_populates="segment_history")
