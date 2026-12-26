"""XGBoost forecasts of undiscounted revenue with a chronological holdout."""

from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from xgboost import XGBRegressor

from clvforge.models.bgnbd import _register_model, _resolve_artifact, _save_artifact
from clvforge.models.evaluation import regression_metrics
from clvforge.models.feature_store import (
    TemporalEvaluationUnavailable,
    build_feature_matrix,
    get_training_features,
)
from clvforge.pipeline.features import compute_rfm, load_transactions

MODEL_NAME = "xgb_clv"

DEFAULT_XGB_PARAMS: dict = {
    "n_estimators": 400,
    "max_depth": 6,
    "learning_rate": 0.05,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "reg_alpha": 0.1,
    "reg_lambda": 1.0,
    "min_child_weight": 5,
    "objective": "reg:squarederror",
    "tree_method": "hist",
    "random_state": 42,
    "n_jobs": -1,
}

# Feature column groups
NUMERIC_FEATURES = [
    "recency_days",
    "frequency",
    "monetary_value",
    "total_revenue",
    "t_days",
    "avg_inter_purchase_days",
    "purchase_rate",
    "revenue_per_day",
    "recency_ratio",
    "frequency_log",
    "monetary_log",
    "cohort_age_days",
    "cohort_month_sin",
    "cohort_month_cos",
]

def train_xgb_model(model_version=None, xgb_params=None, *, observed_through=None, horizon_days=365):
    """Train at one cutoff and evaluate at a later cutoff after training labels mature."""
    if observed_through is None:
        raise TemporalEvaluationUnavailable("Verified transaction coverage end is required")
    if horizon_days < 1:
        raise ValueError("The forecast horizon must be positive")
    end = pd.Timestamp(observed_through).normalize()
    transactions = load_transactions(end.date())
    horizon = pd.Timedelta(days=horizon_days)
    holdout_cutoff = end - horizon
    train_cutoff = holdout_cutoff - horizon
    train = get_training_features(transactions, train_cutoff, end, horizon_days)
    holdout = get_training_features(transactions, holdout_cutoff, end, horizon_days)
    if len(train) < 2 or len(holdout) < 2 or train["target_clv"].nunique() < 2:
        raise TemporalEvaluationUnavailable("Insufficient mature training or holdout outcomes")

    params = {**DEFAULT_XGB_PARAMS, **(xgb_params or {})}
    model = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("regressor", XGBRegressor(**params)),
    ])
    model.fit(train[NUMERIC_FEATURES], train["target_clv"])
    model.clv_horizon_days = horizon_days
    # Nonnegative post-processing is part of the forecast rule.
    forecast = np.maximum(model.predict(holdout[NUMERIC_FEATURES]), 0)
    baseline = np.repeat(train["target_clv"].mean(), len(holdout))
    metrics = {
        "evaluation": "chronological_holdout",
        "train_cutoff": str(train_cutoff.date()),
        "holdout_cutoff": str(holdout_cutoff.date()),
        "observed_through": str(end.date()),
        "horizon_days": horizon_days,
        "model": regression_metrics(holdout["target_clv"], forecast, MODEL_NAME),
        "baseline": regression_metrics(holdout["target_clv"], baseline, "training_mean"),
    }
    version = model_version or datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")
    path = _save_artifact(model, MODEL_NAME, version)
    _register_model(MODEL_NAME, version, str(path), len(train), metrics, params)
    return model


def load_xgb_model(model_version=None):
    model = joblib.load(_resolve_artifact(MODEL_NAME, model_version))
    if not hasattr(model, "clv_horizon_days"):
        raise ValueError("Retrain the legacy XGBoost artifact before inference")
    return model


def predict_xgb_clv(model, transactions, cutoff):
    rfm = compute_rfm(transactions, cutoff, min_t_days=0)
    features = build_feature_matrix(rfm, cutoff)
    return pd.Series(
        np.maximum(model.predict(features[NUMERIC_FEATURES]), 0) if len(features) else [],
        index=features["customer_id"],
        dtype=float,
        name="xgb_clv",
    )
