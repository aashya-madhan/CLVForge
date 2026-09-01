"""
Synthetic data generator for CLVForge development / testing.

Generates realistic e-commerce transaction data using a BG/NBD-like
generative process so that the model outputs are meaningful.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

import numpy as np
import pandas as pd
from loguru import logger

CHANNELS = ["organic_search", "paid_search", "email", "social_media", "referral", "direct"]
REGIONS = [
    "North America – US East", "North America – US West",
    "Europe – UK", "Europe – DACH", "Asia Pacific – ANZ", "Asia Pacific – SEA",
]
CATEGORIES = ["electronics", "apparel", "home_garden", "sports", "beauty", "books", "food"]

RNG = np.random.default_rng(42)


def generate_transactions(
    n_customers: int = 2_000,
    start_date: date = date(2022, 1, 1),
    end_date: date = date(2025, 12, 31),
    seed: int = 42,
) -> pd.DataFrame:
    """
    Generate synthetic transaction data.

    Each customer is assigned:
    - acquisition date drawn uniformly over [start_date, start_date + 12 months]
    - purchase frequency λ ~ Gamma(1, 1/3)   (avg 3 purchases/year)
    - dropout probability p ~ Beta(1, 3)
    - avg order value μ ~ LogNormal(4, 0.5)   (≈ $55–$500 range)

    Returns
    -------
    DataFrame with columns matching data_loader expected schema.
    """
    rng = np.random.default_rng(seed)
    total_days = (end_date - start_date).days
    rows = []

    for i in range(n_customers):
        cust_id = f"CUST_{i:06d}"
        channel = rng.choice(CHANNELS)
        region = rng.choice(REGIONS)
        email = f"user{i}@example.com"

        # Acquisition date (spread over first 18 months)
        acq_offset = int(rng.integers(0, min(540, total_days)))
        acq_date = start_date + timedelta(days=acq_offset)

        # Customer parameters
        # λ = purchases per day. Target: avg ~6 purchases/year = 6/365 ≈ 0.016/day
        # Gamma(shape=0.5, scale=1/18) gives mean=0.5/18≈0.028/day (~10/year),
        # with a long right tail so some customers buy more often.
        lam = rng.gamma(shape=0.5, scale=1 / 18)          # purchases / day
        p_churn = rng.beta(a=1, b=5)                      # per-purchase churn prob
        avg_order_value = rng.lognormal(mean=4.0, sigma=0.6)

        # First purchase always on acquisition date
        rows.append({
            "customer_id": cust_id,
            "order_date": acq_date.isoformat(),
            "revenue": round(float(avg_order_value * rng.lognormal(0, 0.2)), 2),
            "quantity": int(rng.integers(1, 5)),
            "email": email,
            "channel": channel,
            "region": region,
            "product_category": rng.choice(CATEGORIES),
        })

        # Subsequent purchases (inter-arrival ~ Exponential(1/λ))
        current_date = acq_date
        alive = True
        while alive and current_date < end_date:
            if lam <= 0:
                break
            inter_arrival = int(rng.exponential(scale=1 / lam))
            # Cap to total observation window to prevent timedelta overflow
            # when λ is very small (near-zero purchase rate customers)
            inter_arrival = min(inter_arrival, (end_date - start_date).days)
            current_date = current_date + timedelta(days=inter_arrival)
            if current_date > end_date:
                break

            # Churn check
            if rng.random() < p_churn:
                alive = False
                break

            rows.append({
                "customer_id": cust_id,
                "order_date": current_date.isoformat(),
                "revenue": round(float(avg_order_value * rng.lognormal(0, 0.2)), 2),
                "quantity": int(rng.integers(1, 5)),
                "email": email,
                "channel": channel,
                "region": region,
                "product_category": rng.choice(CATEGORIES),
            })

    df = pd.DataFrame(rows)
    logger.info(
        f"Generated {len(df):,} synthetic transactions "
        f"for {n_customers:,} customers "
        f"({df['customer_id'].nunique():,} unique)"
    )
    return df


def save_synthetic_csv(
    path: str = "data/raw/synthetic_transactions.csv",
    n_customers: int = 2_000,
    seed: int = 42,
) -> str:
    """Generate and save synthetic data to CSV. Returns the file path."""
    from pathlib import Path
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    df = generate_transactions(n_customers=n_customers, seed=seed)
    df.to_csv(out, index=False)
    logger.info(f"Synthetic data saved to {out}")
    return str(out)
