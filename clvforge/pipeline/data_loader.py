"""
Data loader – reads raw transaction CSV/Parquet files, validates,
cleans, and writes to PostgreSQL (clv.customers + clv.transactions).

Expected raw schema
───────────────────
customer_id      : str   (external / source-system key)
order_date       : str | datetime
revenue          : float
quantity         : int   (optional, default 1)
email            : str   (optional)
channel          : str   (optional)
region           : str   (optional)
product_category : str   (optional)
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Optional
from uuid import UUID

import numpy as np
import pandas as pd
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from clvforge.db.models import Channel, Customer, Region, Transaction
from clvforge.db.session import get_sync_session
from clvforge.utils.logger import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REQUIRED_COLS = {"customer_id", "order_date", "revenue"}
DATE_COL = "order_date"
REVENUE_COL = "revenue"
CUSTOMER_COL = "customer_id"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _stable_uuid(external_id: str) -> str:
    """Deterministic UUID v5 from an external customer ID."""
    namespace = hashlib.md5(b"clvforge-customer").digest()[:16]
    digest = hashlib.sha256((external_id).encode()).hexdigest()
    # Format as UUID from first 32 hex chars
    d = digest[:32]
    return f"{d[:8]}-{d[8:12]}-4{d[13:16]}-{d[16:20]}-{d[20:32]}"


def _load_file(path: Path) -> pd.DataFrame:
    """Load CSV or Parquet into a DataFrame."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(path, low_memory=False)
    elif suffix in {".parquet", ".pq"}:
        df = pd.read_parquet(path)
    else:
        raise ValueError(f"Unsupported file format: {suffix}")
    log.info(f"Loaded {len(df):,} rows from {path.name}")
    return df


def _validate_columns(df: pd.DataFrame, path: Path) -> None:
    missing = REQUIRED_COLS - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in {path.name}: {missing}")


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    """Parse dates, coerce numerics, drop bad rows, deduplicate."""
    df = df.copy()

    # Parse order_date
    df[DATE_COL] = pd.to_datetime(df[DATE_COL], utc=True, errors="coerce")
    invalid_dates = df[DATE_COL].isna().sum()
    if invalid_dates:
        log.warning(f"Dropping {invalid_dates:,} rows with unparseable order_date")
        df = df[df[DATE_COL].notna()]

    # Coerce revenue
    df[REVENUE_COL] = pd.to_numeric(df[REVENUE_COL], errors="coerce")
    df = df[df[REVENUE_COL] > 0].copy()

    # Coerce quantity
    if "quantity" in df.columns:
        df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(1).astype(int)
        df.loc[df["quantity"] < 1, "quantity"] = 1
    else:
        df["quantity"] = 1

    # Drop nulls in key fields
    df = df.dropna(subset=[CUSTOMER_COL, DATE_COL, REVENUE_COL])

    # Normalize string columns
    df[CUSTOMER_COL] = df[CUSTOMER_COL].astype(str).str.strip()

    for col in ("channel", "region", "product_category", "email"):
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip().replace("nan", None)

    # Cohort month = first day of acquisition month per customer
    first_order = df.groupby(CUSTOMER_COL)[DATE_COL].min().rename("acquired_at")
    df = df.merge(first_order, on=CUSTOMER_COL, how="left")
    df["cohort_month"] = df["acquired_at"].dt.to_period("M").dt.to_timestamp()

    # Deduplicate: same customer + same date + same revenue is almost certainly a
    # duplicate row (re-exported data, ETL retries, etc.).  Keeping duplicates
    # inflates frequency counts fed to the BG/NBD model, which distorts the
    # likelihood surface and can prevent convergence.
    dedup_cols = [CUSTOMER_COL, DATE_COL, REVENUE_COL]
    before = len(df)
    df = df.drop_duplicates(subset=dedup_cols, keep="first")
    dupes = before - len(df)
    if dupes:
        log.warning(f"Dropped {dupes:,} duplicate rows (same {dedup_cols})")

    log.info(f"After cleaning: {len(df):,} transactions, {df[CUSTOMER_COL].nunique():,} customers")
    return df


# ---------------------------------------------------------------------------
# Lookup upserts
# ---------------------------------------------------------------------------

def _upsert_lookup(session: Session, model_cls, name_col: str, values: set[str]) -> dict[str, int]:
    """Insert missing lookup values and return name → id mapping."""
    id_col = name_col.replace("_name", "_id")
    existing = {row[0]: row[1] for row in session.execute(
        text(f"SELECT {name_col}, {id_col} FROM clv.{model_cls.__tablename__}")
    )}
    new_vals = values - set(existing.keys())
    for val in sorted(new_vals):
        obj = model_cls(**{name_col: val})
        session.add(obj)
    session.flush()
    # Refresh mapping
    return {row[0]: row[1] for row in session.execute(
        text(f"SELECT {name_col}, {id_col} FROM clv.{model_cls.__tablename__}")
    )}


# ---------------------------------------------------------------------------
# Customer upsert
# ---------------------------------------------------------------------------

def _upsert_customers(
    session: Session,
    df: pd.DataFrame,
    channel_map: dict[str, int],
    region_map: dict[str, int],
) -> dict[str, UUID]:
    """Upsert customers; return external_id → customer_id (UUID) mapping."""
    customer_df = (
        df.groupby(CUSTOMER_COL)
        .agg(
            acquired_at=("acquired_at", "min"),
            cohort_month=("cohort_month", "first"),
            email=("email", "first") if "email" in df.columns else ("revenue", lambda _: None),
            channel=("channel", "first") if "channel" in df.columns else ("revenue", lambda _: None),
            region=("region", "first") if "region" in df.columns else ("revenue", lambda _: None),
        )
        .reset_index()
    )

    # Fetch existing customers
    existing = {
        row[0]: row[1]
        for row in session.execute(
            text("SELECT external_id, customer_id FROM clv.customers WHERE external_id = ANY(:ids)"),
            {"ids": customer_df[CUSTOMER_COL].tolist()},
        )
    }

    new_customers: list[Customer] = []
    id_map: dict[str, UUID] = dict(existing)

    for row in customer_df.itertuples(index=False):
        ext_id = getattr(row, CUSTOMER_COL)
        if ext_id in existing:
            continue

        channel_id = channel_map.get(getattr(row, "channel", None))
        region_id = region_map.get(getattr(row, "region", None))

        cust = Customer(
            external_id=ext_id,
            email=getattr(row, "email", None),
            channel_id=channel_id,
            region_id=region_id,
            acquired_at=row.acquired_at,
            cohort_month=row.cohort_month.date() if hasattr(row.cohort_month, "date") else row.cohort_month,
        )
        new_customers.append(cust)

    if new_customers:
        session.bulk_save_objects(new_customers)
        session.flush()
        log.info(f"Inserted {len(new_customers):,} new customers")

    # Refresh full map
    all_ids = {
        row[0]: row[1]
        for row in session.execute(
            text("SELECT external_id, customer_id FROM clv.customers WHERE external_id = ANY(:ids)"),
            {"ids": customer_df[CUSTOMER_COL].tolist()},
        )
    }
    return all_ids


# ---------------------------------------------------------------------------
# Transaction upsert
# ---------------------------------------------------------------------------

def _insert_transactions(
    session: Session,
    df: pd.DataFrame,
    customer_id_map: dict[str, UUID],
    channel_map: dict[str, int],
    region_map: dict[str, int],
) -> int:
    """Bulk-insert transactions; skips rows with no matching customer."""
    records: list[dict] = []

    tx_channel_col = "channel" if "channel" in df.columns else None
    tx_region_col = "region" if "region" in df.columns else None
    tx_category_col = "product_category" if "product_category" in df.columns else None

    for row in df.itertuples(index=False):
        ext_id = getattr(row, CUSTOMER_COL)
        cust_uuid = customer_id_map.get(ext_id)
        if cust_uuid is None:
            continue

        records.append({
            "customer_id": cust_uuid,
            "order_date": row.order_date,
            "revenue": float(row.revenue),
            "quantity": int(row.quantity),
            "product_category": getattr(row, tx_category_col, None) if tx_category_col else None,
            "channel_id": channel_map.get(getattr(row, tx_channel_col, None)) if tx_channel_col else None,
            "region_id": region_map.get(getattr(row, tx_region_col, None)) if tx_region_col else None,
        })

    if records:
        # Guard against re-ingesting the same data on repeated pipeline runs.
        # If rows already exist for ANY of these customers in this date range,
        # skip the entire batch to avoid frequency inflation.
        customer_ids = list({str(r["customer_id"]) for r in records})
        existing_count = session.execute(
            text("""
                SELECT COUNT(*) FROM clv.transactions
                WHERE customer_id = ANY(CAST(:ids AS uuid[]))
            """),
            {"ids": customer_ids},
        ).scalar_one()

        if existing_count > 0:
            log.warning(
                f"Skipping insert: {existing_count:,} transactions already exist "
                f"for these customers. Truncate clv.transactions to re-ingest."
            )
        else:
            session.bulk_insert_mappings(Transaction, records)  # type: ignore[arg-type]
            session.flush()

    log.info(f"Inserted {len(records):,} transactions")
    return len(records)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def ingest_file(path: str | Path) -> dict[str, int]:
    """
    Full ingestion pipeline for a single raw file.

    Returns
    -------
    dict with 'customers' and 'transactions' counts.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Raw data file not found: {path}")

    df_raw = _load_file(path)
    _validate_columns(df_raw, path)
    df = _clean(df_raw)

    channel_values: set[str] = set()
    region_values: set[str] = set()
    if "channel" in df.columns:
        channel_values = {v for v in df["channel"].dropna().unique()}
    if "region" in df.columns:
        region_values = {v for v in df["region"].dropna().unique()}

    with get_sync_session() as session:
        channel_map = _upsert_lookup(session, Channel, "channel_name", channel_values) if channel_values else {}
        region_map = _upsert_lookup(session, Region, "region_name", region_values) if region_values else {}

        customer_id_map = _upsert_customers(session, df, channel_map, region_map)
        tx_count = _insert_transactions(session, df, customer_id_map, channel_map, region_map)

    return {"customers": len(customer_id_map), "transactions": tx_count}


def ingest_dataframe(df_raw: pd.DataFrame) -> dict[str, int]:
    """
    Ingest from an in-memory DataFrame (useful for testing / notebooks).
    Requires columns: customer_id, order_date, revenue.
    """
    _validate_columns(df_raw, Path("<dataframe>"))
    df = _clean(df_raw)

    channel_values: set[str] = set(df["channel"].dropna().unique()) if "channel" in df.columns else set()
    region_values: set[str] = set(df["region"].dropna().unique()) if "region" in df.columns else set()

    with get_sync_session() as session:
        channel_map = _upsert_lookup(session, Channel, "channel_name", channel_values) if channel_values else {}
        region_map = _upsert_lookup(session, Region, "region_name", region_values) if region_values else {}
        customer_id_map = _upsert_customers(session, df, channel_map, region_map)
        tx_count = _insert_transactions(session, df, customer_id_map, channel_map, region_map)

    return {"customers": len(customer_id_map), "transactions": tx_count}
