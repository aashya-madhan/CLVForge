"""
XGBoost CLV Predictor.

Trains a gradient-boosted regression model to predict Customer Lifetime
Value directly from engineered features, providing a complementary ML
signal alongside the BG/NBD + Gamma-Gamma probabilistic approach.

Feature set
───────────
RFM base   : recency_days, frequency, monetary_value, total_revenue, t_days
Derived    : avg_inter_purchase_days, purchase_rate (freq/T), revenue_per_day,
             recency_ratio (recency/T), frequency_log, monetary_log
Cohort     : cohort_age_days, cohort_month_sin/cos (seasonality encoding)
Channel    : one-hot encoded (from clv.customers)
Region     : one-hot encoded (from clv.customers)

Target
──────
Historical 365-day revenue per customer (train on known cohorts).
"""

from __future__ import annotations

import json
import os
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold, cross_val_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sqlalchemy import text
from xgboost import XGBRegressor

from clvforge.db.session import get_sync_session
from clvforge.models.bgnbd import _register_model, _resolve_artifact, _save_artifact
from clvforge.utils.logger import get_logger

log = get_logger(__name__)
warnings.filterwarnings("ignore", category=UserWarning)

ARTIFACTS_DIR = Path(os.getenv("ARTIFACTS_DIR", "artifacts"))
MODEL_NAME = "xgb_clv"

# ---------------------------------------------------------------------------
# Default XGBoost hyperparameters
# ---------------------------------------------------------------------------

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
CATEGORICAL_FEATURES = ["channel_name", "region_name"]


# ---------------------------------------------------------------------------
# Feature Engineering
# ---------------------------------------------------------------------------

def build_feature_matrix(rfm_df: pd.DataFrame, include_target: bool = True) -> pd.DataFrame:
    """
    Build the full feature matrix from RFM + customer metadata.

    Parameters
    ----------
    rfm_df        : DataFrame with RFM columns + optional customer metadata
    include_target: if True, fetches historical revenue as training target

    Returns
    -------
    Feature DataFrame (and optionally a 'target_clv' column)
    """
    df = rfm_df.copy()

    # ── Derived numeric features ──────────────────────────────────────────
    df["purchase_rate"] = (df["frequency"] / df["t_days"].clip(lower=1)).replace([np.inf, -np.inf], 0)
    df["revenue_per_day"] = (df["total_revenue"] / df["t_days"].clip(lower=1)).replace([np.inf, -np.inf], 0)
    df["recency_ratio"] = (df["recency_days"] / df["t_days"].clip(lower=1)).clip(0, 1)
    df["avg_inter_purchase_days"] = np.where(
        df["frequency"] > 0,
        df["recency_days"] / df["frequency"],
        df["t_days"],
    )
    df["frequency_log"] = np.log1p(df["frequency"])
    # Convert PostgreSQL Decimal to float before NumPy operations
    df["monetary_value"] = df["monetary_value"].astype(float)
    df["monetary_log"] = np.log1p(df["monetary_value"])

    # ── Cohort features ───────────────────────────────────────────────────
    if "cohort_month" in df.columns:
        cohort_dt = pd.to_datetime(df["cohort_month"])
        df["cohort_age_days"] = (pd.Timestamp.utcnow().tz_localize(None) - cohort_dt).dt.days.clip(lower=0)
        month_num = cohort_dt.dt.month
        df["cohort_month_sin"] = np.sin(2 * np.pi * month_num / 12)
        df["cohort_month_cos"] = np.cos(2 * np.pi * month_num / 12)
    else:
        df["cohort_age_days"] = 0
        df["cohort_month_sin"] = 0.0
        df["cohort_month_cos"] = 1.0

    # ── Categorical features (fill missing) ───────────────────────────────
    for col in CATEGORICAL_FEATURES:
        if col not in df.columns:
            df[col] = "unknown"
        df[col] = df[col].fillna("unknown").astype(str)

    # ── Target: historical 365-day revenue ───────────────────────────────
    if include_target and "target_clv" not in df.columns:
        df = _attach_historical_target(df)

    return df


def _attach_historical_target(df: pd.DataFrame) -> pd.DataFrame:
    """
    Fetch per-customer 365-day total revenue as training target.
    Customers are only used for training if their cohort is old enough
    to have a full year of observation.
    """
    query = text("""
        SELECT
            t.customer_id::text,
            SUM(t.revenue)::float AS target_clv_365
        FROM clv.transactions t
        JOIN clv.customers c ON c.customer_id = t.customer_id
        WHERE t.order_date BETWEEN c.acquired_at
                                AND c.acquired_at + INTERVAL '365 days'
        GROUP BY t.customer_id
    """)

    with get_sync_session() as session:
        rows = session.execute(query).fetchall()

    target_df = pd.DataFrame(rows, columns=["customer_id", "target_clv"])
    df = df.merge(target_df, on="customer_id", how="left")
    df["target_clv"] = df["target_clv"].fillna(df["total_revenue"])
    return df


def _enrich_with_metadata(rfm_df: pd.DataFrame) -> pd.DataFrame:
    """Join channel_name and region_name from clv.customers."""
    query = text("""
        SELECT
            c.customer_id::text,
            c.cohort_month::text,
            ch.channel_name,
            r.region_name
        FROM clv.customers c
        LEFT JOIN clv.channels ch ON ch.channel_id = c.channel_id
        LEFT JOIN clv.regions   r  ON r.region_id  = c.region_id
    """)
    with get_sync_session() as session:
        rows = session.execute(query).fetchall()

    meta_df = pd.DataFrame(rows, columns=["customer_id", "cohort_month", "channel_name", "region_name"])
    return rfm_df.merge(meta_df, on="customer_id", how="left")


# ---------------------------------------------------------------------------
# scikit-learn preprocessing pipeline
# ---------------------------------------------------------------------------

def build_preprocessor() -> ColumnTransformer:
    """
    Build a ColumnTransformer that:
    - Imputes + scales numeric features
    - Imputes + one-hot encodes categorical features
    """
    numeric_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median")),
        ("scaler", StandardScaler()),
    ])
    categorical_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="constant", fill_value="unknown")),
        ("ohe", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
    ])
    return ColumnTransformer(
        transformers=[
            ("num", numeric_pipe, NUMERIC_FEATURES),
            ("cat", categorical_pipe, CATEGORICAL_FEATURES),
        ],
        remainder="drop",
    )


def build_full_pipeline(xgb_params: Optional[dict] = None) -> Pipeline:
    """Return a complete sklearn Pipeline: preprocessor → XGBRegressor."""
    params = {**DEFAULT_XGB_PARAMS, **(xgb_params or {})}
    return Pipeline([
        ("preprocessor", build_preprocessor()),
        ("regressor", XGBRegressor(**params)),
    ])


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------

def train_xgb_model(
    model_version: Optional[str] = None,
    xgb_params: Optional[dict] = None,
    cv_folds: int = 5,
    as_of_date: Optional[str] = None,
) -> Pipeline:
    """
    Train the XGBoost CLV model with k-fold cross-validation.

    Parameters
    ----------
    model_version : version tag
    xgb_params    : override XGBoost hyperparameters
    cv_folds      : number of CV folds
    as_of_date    : filter RFM features to this date

    Returns
    -------
    Fitted sklearn Pipeline
    """
    if model_version is None:
        model_version = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")

    # Load RFM from DB
    rfm_raw = _load_rfm_for_xgb(as_of_date)
    if rfm_raw.empty:
        raise RuntimeError("No RFM data available for XGBoost training")

    # Enrich with customer metadata
    rfm_meta = _enrich_with_metadata(rfm_raw)

    # Build feature matrix (includes target)
    feature_df = build_feature_matrix(rfm_meta, include_target=True)
    feature_df = feature_df.dropna(subset=["target_clv"])
    feature_df = feature_df[feature_df["target_clv"] > 0]

    all_cols = NUMERIC_FEATURES + CATEGORICAL_FEATURES
    X = feature_df[all_cols]
    y = feature_df["target_clv"].values
    y_log = np.log1p(y)     # train on log-transformed target

    log.info(f"XGBoost training on {len(X):,} samples, {cv_folds}-fold CV")

    pipeline = build_full_pipeline(xgb_params)

    # Cross-validation on log-target
    cv = KFold(n_splits=cv_folds, shuffle=True, random_state=42)
    cv_mae = -cross_val_score(pipeline, X, y_log, cv=cv, scoring="neg_mean_absolute_error")
    cv_r2 = cross_val_score(pipeline, X, y_log, cv=cv, scoring="r2")

    log.info(
        f"CV log-MAE: {cv_mae.mean():.4f} ± {cv_mae.std():.4f} | "
        f"R²: {cv_r2.mean():.4f} ± {cv_r2.std():.4f}"
    )

    # Final fit on all data
    pipeline.fit(X, y_log)

    # In-sample evaluation on original scale
    preds_log = pipeline.predict(X)
    preds = np.expm1(preds_log).clip(min=0)
    metrics = {
        "cv_log_mae_mean": round(float(cv_mae.mean()), 4),
        "cv_log_mae_std": round(float(cv_mae.std()), 4),
        "cv_r2_mean": round(float(cv_r2.mean()), 4),
        "in_sample_mae": round(float(mean_absolute_error(y, preds)), 4),
        "in_sample_rmse": round(float(np.sqrt(mean_squared_error(y, preds))), 4),
        "in_sample_r2": round(float(r2_score(y, preds)), 4),
        "training_samples": len(X),
    }
    log.info(f"XGBoost metrics: {metrics}")

    # Feature importances
    _log_feature_importances(pipeline, X.columns.tolist())

    # Persist
    artifact_path = _save_artifact(pipeline, MODEL_NAME, model_version)
    _register_model(
        model_name=MODEL_NAME,
        model_version=model_version,
        artifact_path=str(artifact_path),
        training_rows=len(X),
        metrics=metrics,
        hyperparams={**DEFAULT_XGB_PARAMS, **(xgb_params or {})},
    )

    return pipeline


def _load_rfm_for_xgb(as_of_date: Optional[str] = None) -> pd.DataFrame:
    """Pull RFM features for XGBoost training."""
    date_filter = "WHERE as_of_date <= :as_of" if as_of_date else ""
    query = text(f"""
        SELECT
            customer_id::text,
            recency_days,
            frequency,
            monetary_value,
            total_revenue,
            t_days
        FROM clv.rfm_features
        WHERE as_of_date = (
            SELECT MAX(as_of_date) FROM clv.rfm_features
            {date_filter}
        )
    """)
    params = {"as_of": as_of_date} if as_of_date else {}
    with get_sync_session() as session:
        rows = session.execute(query, params).fetchall()
    return pd.DataFrame(rows, columns=["customer_id", "recency_days", "frequency",
                                        "monetary_value", "total_revenue", "t_days"])


def _log_feature_importances(pipeline: Pipeline, raw_feature_names: list[str]) -> None:
    """Log the top 10 feature importances from the trained model."""
    try:
        ohe_features = (
            pipeline.named_steps["preprocessor"]
            .named_transformers_["cat"]
            .named_steps["ohe"]
            .get_feature_names_out(CATEGORICAL_FEATURES)
            .tolist()
        )
        all_names = NUMERIC_FEATURES + ohe_features
        importances = pipeline.named_steps["regressor"].feature_importances_
        top10 = sorted(zip(all_names, importances), key=lambda x: x[1], reverse=True)[:10]
        log.info("Top-10 feature importances:")
        for name, imp in top10:
            log.info(f"  {name:<35} {imp:.4f}")
    except Exception as exc:
        log.warning(f"Could not extract feature importances: {exc}")


# ---------------------------------------------------------------------------
# Load & Predict
# ---------------------------------------------------------------------------

def load_xgb_model(model_version: Optional[str] = None) -> Pipeline:
    """Load the active (or specified) XGBoost pipeline from disk."""
    artifact_path = _resolve_artifact(MODEL_NAME, model_version)
    log.info(f"Loading XGBoost model from {artifact_path}")
    return joblib.load(artifact_path)


def predict_xgb_clv(pipeline: Pipeline, rfm_df: pd.DataFrame) -> np.ndarray:
    """
    Predict CLV for a DataFrame of RFM features.

    Parameters
    ----------
    pipeline : fitted sklearn Pipeline
    rfm_df   : DataFrame with numeric + categorical feature columns

    Returns
    -------
    1-D array of predicted CLV values (original scale, clipped ≥ 0)
    """
    # Ensure all expected columns exist
    for col in CATEGORICAL_FEATURES:
        if col not in rfm_df.columns:
            rfm_df = rfm_df.copy()
            rfm_df[col] = "unknown"

    feature_df = build_feature_matrix(rfm_df, include_target=False)
    X = feature_df[NUMERIC_FEATURES + CATEGORICAL_FEATURES]

    preds_log = pipeline.predict(X)
    return np.expm1(preds_log).clip(min=0)


# ---------------------------------------------------------------------------
# SHAP explainability
# ---------------------------------------------------------------------------

def get_shap_values(
    pipeline: Pipeline,
    rfm_df: pd.DataFrame,
    max_samples: int = 500,
) -> tuple[np.ndarray, list[str]]:
    """
    Compute SHAP values for the XGBoost regressor inside the pipeline.

    Returns
    -------
    (shap_values array, feature_name list)

    Requires `shap` package (optional dependency).
    """
    try:
        import shap
    except ImportError:
        raise ImportError("Install shap: pip install shap")

    feature_df = build_feature_matrix(rfm_df, include_target=False)
    X = feature_df[NUMERIC_FEATURES + CATEGORICAL_FEATURES]

    # Transform through preprocessor
    X_transformed = pipeline.named_steps["preprocessor"].transform(X[:max_samples])

    # Feature names after OHE
    ohe_names = (
        pipeline.named_steps["preprocessor"]
        .named_transformers_["cat"]
        .named_steps["ohe"]
        .get_feature_names_out(CATEGORICAL_FEATURES)
        .tolist()
    )
    feature_names = NUMERIC_FEATURES + ohe_names

    explainer = shap.TreeExplainer(pipeline.named_steps["regressor"])
    shap_values = explainer.shap_values(X_transformed)

    return shap_values, feature_names


# ---------------------------------------------------------------------------
# Hyperparameter tuning (optional, used by CLI)
# ---------------------------------------------------------------------------

def tune_hyperparameters(
    rfm_df: pd.DataFrame,
    n_trials: int = 50,
) -> dict:
    """
    Optuna-based hyperparameter search for XGBoost CLV model.

    Returns the best hyperparameter dict found.
    Requires `optuna` (optional dependency).
    """
    try:
        import optuna
        optuna.logging.set_verbosity(optuna.logging.WARNING)
    except ImportError:
        raise ImportError("Install optuna: pip install optuna")

    rfm_meta = _enrich_with_metadata(rfm_df)
    feature_df = build_feature_matrix(rfm_meta, include_target=True)
    feature_df = feature_df.dropna(subset=["target_clv"])
    X = feature_df[NUMERIC_FEATURES + CATEGORICAL_FEATURES]
    y_log = np.log1p(feature_df["target_clv"].values)
    cv = KFold(n_splits=5, shuffle=True, random_state=42)

    def objective(trial: "optuna.Trial") -> float:
        params = {
            "n_estimators": trial.suggest_int("n_estimators", 100, 600),
            "max_depth": trial.suggest_int("max_depth", 3, 10),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.3, log=True),
            "subsample": trial.suggest_float("subsample", 0.5, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.5, 1.0),
            "reg_alpha": trial.suggest_float("reg_alpha", 1e-4, 10.0, log=True),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-4, 10.0, log=True),
            "min_child_weight": trial.suggest_int("min_child_weight", 1, 20),
        }
        pipe = build_full_pipeline(params)
        scores = -cross_val_score(pipe, X, y_log, cv=cv, scoring="neg_mean_absolute_error")
        return float(scores.mean())

    study = optuna.create_study(direction="minimize")
    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)

    best = study.best_params
    log.info(f"Best hyperparameters (MAE={study.best_value:.4f}): {best}")
    return best
