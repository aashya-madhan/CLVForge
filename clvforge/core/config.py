"""
Application settings loaded from environment variables / .env file.
Validated at startup via Pydantic v2 BaseSettings.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # ── Application ───────────────────────────────────────────────────────
    app_name:    str  = "CLVForge"
    app_version: str  = "0.1.0"
    debug:       bool = False
    log_level:   str  = "INFO"
    log_json:    bool = False

    
    # ── PostgreSQL ────────────────────────────────────────
    postgres_host:     str = "localhost"
    postgres_port:     int = 5432
    postgres_db:       str = "clvforge"
    postgres_user:     str = "clvforge"
    postgres_password: SecretStr | None = None
    postgres_sslmode: Literal["disable", "require", "verify-ca", "verify-full"] = "verify-full"
    postgres_sslrootcert: Path | None = None

    @property
    def database_url_sync(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value() if self.postgres_password else None,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
            query={
                "sslmode": self.postgres_sslmode,
                **({"sslrootcert": str(self.postgres_sslrootcert)} if self.postgres_sslrootcert else {}),
            },
        )

    @property
    def database_url_async(self) -> URL:
        return self.database_url_sync

    db_echo:      bool = False
    db_pool_size: int  = 10


    # ── API ───────────────────────────────────────────────────────────────
    api_host:         str            = "0.0.0.0"
    api_port:         int            = 8000
    api_workers:      int            = 2
    api_cors_origins: list[str] = []
    public_demo_enabled: bool = False
    transaction_observed_through: date | None = None

    @model_validator(mode="after")
    def validate_demo(self):
        local = self.postgres_host in {"localhost", "127.0.0.1", "::1"}
        if not local and (
            not self.postgres_password
            or self.postgres_password.get_secret_value() in {"", "clvforge_secret"}
            or self.postgres_sslmode != "verify-full"
        ):
            raise ValueError("Remote PostgreSQL requires an explicit password and verify-full TLS")
        if self.public_demo_enabled and (
            self.postgres_db != "clvforge_demo" or self.postgres_user != "clvforge_demo_reader"
        ):
            raise ValueError("Public demo requires the dedicated synthetic database and reader role")
        if "*" in self.api_cors_origins:
            raise ValueError("CORS requires explicit origins")
        return self

    # ── Pipeline / model artifacts ────────────────────────────────────────
    artifacts_dir:       Path = Path("artifacts")
    data_dir:            Path = Path("data")
    raw_data_dir:        Path = Path("data/raw")
    processed_data_dir:  Path = Path("data/processed")

    # ── CLV model defaults ────────────────────────────────────────────────
    clv_default_horizon_days: int   = 365
    clv_annual_discount_rate: float = 0.10
    clv_min_transactions:     int   = 1

    # ── BG/NBD model tuning ───────────────────────────────────────────────
    # penalizer_coef: L2 regularisation strength for the BG/NBD optimizer.
    # Raise this (e.g. to 1.0–5.0) when the model fails to converge on
    # sparse datasets with many one-time buyers.
    # Override via env var:  BGNBD_PENALIZER_COEF=1.0
    bgnbd_penalizer_coef: float = 0.5

    # min_t_days: minimum customer age (days) to include in BG/NBD training.
    # Customers whose first purchase falls on the observation date have T=0,
    # which produces degenerate likelihood terms. Default of 1 day is safe;
    # increase to 7 to exclude same-week customers.
    # Override via env var:  BGNBD_MIN_T_DAYS=7
    bgnbd_min_t_days: int = 1

    # ── Power BI (optional) ───────────────────────────────────────────────
    powerbi_workspace_id: Optional[str] = None
    powerbi_report_id:    Optional[str] = None

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        val = v.upper()
        if val not in allowed:
            raise ValueError(f"log_level must be one of {allowed}")
        return val

    def ensure_dirs(self) -> None:
        """Create required local directories if they do not exist."""
        for d in [self.artifacts_dir, self.raw_data_dir, self.processed_data_dir, Path("logs")]:
            d.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings: Settings = get_settings()
