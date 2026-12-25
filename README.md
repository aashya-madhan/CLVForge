# CLVForge 🔥

Live Demo : https://clvforge.onrender.com
> **Cohort Customer Lifetime Value Engine**  
> Predict, segment, and explain how much revenue each customer will generate — powered by probabilistic models, gradient boosting, and LLM-driven insights.

---

## Overview

CLVForge is a production-grade data-science platform that computes **Customer Lifetime Value (CLV)** at the individual customer level, segmented by acquisition cohort. It combines three complementary approaches:

| Layer | Method | Output |
|---|---|---|
| **Probabilistic** | BG/NBD + Gamma-Gamma (Lifetimes) | Expected purchases, P(alive), NPV-discounted CLV |
| **Machine Learning** | XGBoost regression on RFM features | Data-driven CLV predictions with feature importance |
| **Ensemble** | 60% probabilistic + 40% ML | Robust blended CLV |
| **AI Insights** | RAG + LLM (OpenAI-compatible) | Natural-language cohort and segment analysis |

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                          CLVForge Stack                             │
├──────────────┬──────────────┬──────────────┬────────────────────────┤
│  Data Layer  │  Model Layer │   API Layer  │   Presentation Layer   │
│              │              │              │                        │
│  PostgreSQL  │  BG/NBD      │  FastAPI     │  Streamlit Dashboard   │
│  18          │  Gamma-Gamma │  REST API    │  (Plotly charts)       │
│              │  XGBoost     │  /api/v1/    │                        │
│  SQLAlchemy  │  Sklearn     │  OpenAPI     │  Power BI              │
│  Alembic     │  Lifetimes   │  Docs        │  (DAX + Power Query)   │
│              │              │              │                        │
│  ChromaDB    │  Sentence    │  LLM Insights│  Jupyter Notebooks     │
│  (vectors)   │  Transformers│  RAG pipeline│                        │
└──────────────┴──────────────┴──────────────┴────────────────────────┘
```

---

## Technology Stack

| Category | Technologies |
|---|---|
| **Language** | Python 3.11 |
| **Data** | Pandas 2.2, NumPy 1.26, SciPy 1.13 |
| **CLV Models** | Lifetimes 0.11 (BG/NBD, Gamma-Gamma) |
| **ML** | Scikit-learn 1.5, XGBoost 2.1 |
| **Database** | PostgreSQL 18 (local), SQLAlchemy 2.0, Alembic 1.13 |
| **API** | FastAPI 0.112, Uvicorn, Pydantic v2 |
| **LLM** | OpenAI API (gpt-4o-mini default), any OpenAI-compatible provider |
| **RAG** | ChromaDB 0.5, Sentence Transformers 3.0 (all-MiniLM-L6-v2) |
| **Dashboard** | Streamlit 1.37, Plotly 5.23 |
| **BI** | Power BI Desktop (DAX measures + Power Query M) |
| **Testing** | Pytest 8.3, pytest-asyncio, pytest-cov |
| **Containers** | Docker, Docker Compose (postgres:18-bookworm) |

---

## Project Structure

```
CLVForge/
├── clvforge/
│   ├── api/                   # FastAPI application
│   │   ├── main.py            #   App factory, middleware, lifespan
│   │   ├── routes/            #   customers, cohorts, analytics, insights, pipeline
│   │   └── schemas/           #   Pydantic request/response models
│   ├── core/
│   │   └── config.py          # Pydantic-settings (all env vars)
│   ├── db/
│   │   ├── models.py          # SQLAlchemy ORM (11 mapped classes)
│   │   ├── session.py         # Sync + async engine, get_db dependency
│   │   └── base.py            # DeclarativeBase + TimestampMixin
│   ├── models/
│   │   ├── bgnbd.py           # BetaGeoFitter wrapper (train/predict/persist)
│   │   ├── gamma_gamma.py     # GammaGammaFitter + CLV computation
│   │   ├── xgb_clv.py         # XGBoost sklearn Pipeline (train/CV/SHAP)
│   │   ├── scorer.py          # Ensemble scoring orchestrator
│   │   ├── segmentation.py    # RFM quintile → 11 segments
│   │   ├── evaluation.py      # MAE/RMSE/Gini/decile lift
│   │   └── feature_store.py   # Centralised feature engineering
│   ├── pipeline/
│   │   ├── data_loader.py     # CSV/Parquet ingest → PostgreSQL
│   │   ├── features.py        # RFM + cohort retention computation
│   │   ├── synthetic.py       # BG/NBD-process data generator
│   │   └── runner.py          # Typer CLI (full/ingest/score/features)
│   ├── rag/
│   │   ├── embeddings.py      # SentenceTransformer singleton
│   │   ├── vector_store.py    # ChromaDB client + CRUD
│   │   ├── indexer.py         # Index customers, cohorts, static docs
│   │   └── retriever.py       # Multi-collection retrieval + context format
│   ├── llm/
│   │   ├── client.py          # OpenAI client + tenacity retry
│   │   ├── prompts.py         # Structured prompt builders
│   │   └── insights.py        # RAG pipeline orchestrator
│   ├── dashboard/
│   │   ├── app.py             # Streamlit multi-page entry point
│   │   ├── api_client.py      # httpx wrapper for FastAPI
│   │   ├── charts.py          # 10 Plotly chart builders
│   │   └── pages/             # overview, cohort, customers, segments,
│   │                          #   ai_insights, pipeline_control
│   └── utils/
│       ├── logger.py          # Loguru factory
│       └── date_helpers.py    # UTC helpers, horizon parsing
├── tests/
│   ├── conftest.py            # Shared fixtures (sample data, async client)
│   ├── unit/                  # Pure unit tests (no DB/network)
│   │   ├── test_pipeline_features.py
│   │   ├── test_data_loader.py
│   │   ├── test_bgnbd.py
│   │   ├── test_gamma_gamma.py
│   │   ├── test_segmentation.py
│   │   ├── test_xgb_clv.py
│   │   ├── test_evaluation.py
│   │   ├── test_embeddings.py
│   │   ├── test_config.py
│   │   └── test_date_helpers.py
│   └── integration/           # FastAPI + in-memory pipeline tests
│       ├── test_api_health.py
│       ├── test_api_customers.py
│       ├── test_api_insights.py
│       ├── test_api_pipeline.py
│       └── test_synthetic_pipeline.py
├── sql/
│   ├── init.sql               # Extensions, roles, schema
│   ├── schema.sql             # All tables, indexes, triggers, views
│   └── seed.sql               # Reference data (channels, segments, regions)
├── alembic/                   # Database migrations
├── docker/
│   ├── Dockerfile.api         # Multi-stage API image
│   ├── Dockerfile.streamlit   # Multi-stage Streamlit image
│   └── postgres/postgresql.conf
├── notebooks/
│   ├── 01_clv_analysis.ipynb  # Full CLV workflow walkthrough
│   └── 02_model_evaluation.ipynb # Holdout eval, Lorenz, lift charts
├── powerbi/
│   ├── README.md              # Setup guide (ODBC, relationships, refresh)
│   ├── dax_measures.md        # 35+ DAX measures
│   ├── queries/               # Power Query M scripts (7 tables)
│   └── theme/clvforge_theme.json
├── docker-compose.yml         # Production stack
├── docker-compose.dev.yml     # Dev overrides (hot-reload)
├── pyproject.toml
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
├── Makefile
└── .env.example
```

---

## Quick Start

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) ≥ 24
- Python 3.11+ (for local development without Docker)
- Git

### 1 – Clone and configure

```bash
git clone https://github.com/yourorg/clvforge.git
cd clvforge
cp .env.example .env
# Edit .env — at minimum set OPENAI_API_KEY if you want AI insights
```

### 2 – Start all services

```bash
# Development mode (hot-reload, all services)
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build

# Production mode (detached)
docker compose up --build -d
```

Services started:

| Service | URL | Description |
|---|---|---|
| **FastAPI** | http://localhost:8000 | REST API + Swagger docs |
| **Streamlit** | http://localhost:8501 | Interactive dashboard |
| **PostgreSQL 18** | localhost:5432 | Database |
| **ChromaDB** | localhost:8001 | Vector store |

### 3 – Run the pipeline

```bash
# Generate synthetic data and run the full pipeline
docker compose --profile pipeline run pipeline

# Or via CLI (local virtualenv)
python -m clvforge.pipeline.runner full --synthetic
```

### 4 – Open the dashboard

Navigate to **http://localhost:8501** and explore:

- **Overview** — portfolio KPIs, CLV distribution, churn risk donut
- **Cohort Analysis** — retention heatmap, cumulative revenue curves
- **Customers** — paginated table, individual CLV drill-down
- **Segments** — RFM bubble chart, AI-powered retention strategies
- **AI Insights** — RAG chat, executive summary
- **Pipeline** — trigger runs, monitor status, model registry

---

## Local Development (without Docker)

```bash
# Create virtualenv
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS/Linux

# Install dependencies
pip install -r requirements-dev.txt
pip install -e .

# Start PostgreSQL 18 locally (or use Docker for just the DB)
docker compose up postgres chromadb -d

# Run database migrations
alembic upgrade head

# Start the API
uvicorn clvforge.api.main:app --reload

# Start the dashboard (separate terminal)
streamlit run clvforge/dashboard/app.py
```

---

## Running the Pipeline

The pipeline CLI supports several run modes:

```bash
# Full end-to-end pipeline with synthetic data
python -m clvforge.pipeline.runner full --synthetic

# Full pipeline with your own data file
python -m clvforge.pipeline.runner full --file data/raw/transactions.csv

# Ingest only
python -m clvforge.pipeline.runner ingest data/raw/transactions.csv

# Re-compute RFM features only
python -m clvforge.pipeline.runner features --as-of 2025-06-30

# Re-score with existing models (no training)
python -m clvforge.pipeline.runner score-only

# Via Makefile shortcuts
make pipeline          # docker-compose profile
make synthetic         # generate synthetic CSV
```

### Expected raw data format

Your CSV or Parquet file must contain these columns:

| Column | Type | Required | Description |
|---|---|---|---|
| `customer_id` | string | ✅ | Source-system customer key |
| `order_date` | date/datetime | ✅ | Transaction date |
| `revenue` | float | ✅ | Order revenue (must be > 0) |
| `quantity` | int | — | Items per order (default: 1) |
| `email` | string | — | Customer email |
| `channel` | string | — | Acquisition channel |
| `region` | string | — | Geographic region |
| `product_category` | string | — | Product category |

---

## API Reference

The FastAPI app exposes a fully documented REST API at `/docs` (Swagger UI).

### Key endpoints

```
GET  /health                              Liveness / readiness probe

GET  /api/v1/customers                    Paginated customer CLV list
GET  /api/v1/customers/{id}              Single customer CLV detail
GET  /api/v1/customers/{id}/rfm          RFM features for a customer
POST /api/v1/customers/batch             Batch CLV lookup (up to 500 IDs)

GET  /api/v1/cohorts                     Cohort metrics (paginated)
GET  /api/v1/cohorts/retention-matrix    Heatmap matrix data
GET  /api/v1/cohorts/segments            Segment summary statistics

GET  /api/v1/analytics/portfolio-kpis    Portfolio headline KPIs
GET  /api/v1/analytics/clv-distribution  CLV histogram buckets
GET  /api/v1/analytics/channel-performance  CLV by acquisition channel
GET  /api/v1/analytics/revenue-trend     Monthly revenue trend
GET  /api/v1/analytics/top-customers     Top N customers by CLV

POST /api/v1/insights/ask                RAG + LLM question answering
POST /api/v1/insights/segment-strategy   AI segment retention strategy
POST /api/v1/insights/customer/{id}      Per-customer CLV explanation
GET  /api/v1/insights/executive-summary  C-suite portfolio summary
POST /api/v1/insights/index/rebuild      Rebuild ChromaDB RAG index

POST /api/v1/pipeline/run                Trigger pipeline run (async)
GET  /api/v1/pipeline/runs               Pipeline run history
GET  /api/v1/pipeline/models             Model registry
```

### Optional API key authentication

Set `API_KEY=your-secret-key` in `.env`. All requests (except `/health` and
`/docs`) must then include the header `X-API-Key: your-secret-key`.

---

## CLV Models

### BG/NBD (Beta-Geometric / Negative-Binomial Distribution)

Models the purchase process using two simultaneous stochastic processes:
- **Purchase rate** λ ~ Gamma(r, α) — Poisson inter-arrival times
- **Dropout probability** p ~ Beta(a, b) — geometric lifetime

Inputs: `recency` (weeks since last purchase), `frequency` (repeat purchases), `T` (customer age in weeks).

Outputs: Expected purchases over a future horizon, P(alive).

### Gamma-Gamma Spend Model

Estimates the conditional expected average transaction value for active
customers. Assumes monetary value per transaction is drawn from a
Gamma distribution whose rate parameter is Gamma-distributed across customers.

Inputs: `frequency`, `monetary_value` (average transaction value, repeat purchasers only).

### XGBoost CLV

A gradient-boosted regression model trained on 14 numeric features
(RFM-derived + cohort seasonality) and 2 categorical features
(acquisition channel, region). Target: historical 365-day revenue.
Training uses log-transform, 5-fold cross-validation, and L2 regularisation.

### Ensemble

`ensemble_clv = 0.60 × probabilistic_clv + 0.40 × xgb_clv`

Weights are configurable via the scorer API. The ensemble reduces variance
from either model alone, particularly for outlier customers.

---

## RFM Segmentation

Customers are assigned quintile scores (1–5, 5=best) for Recency,
Frequency and Monetary value, then mapped to 11 named segments:

| Segment | R | F | Description |
|---|---|---|---|
| champions | 5 | 5 | Bought recently, often, high spend |
| loyal_customers | 4–5 | 4–5 | Regular buyers |
| potential_loyalists | 3–5 | 3 | Recent with average frequency |
| new_customers | 4–5 | 1–2 | Recent but few purchases |
| promising | 3–4 | 1–2 | Recent, low spend so far |
| needs_attention | 3 | 3 | Above average but going quiet |
| about_to_sleep | 2–3 | 2–3 | Below average, declining |
| at_risk | 2 | 3–4 | High value, not seen recently |
| cannot_lose_them | 1 | 4–5 | Top spenders, long absent |
| hibernating | 2 | 1–2 | Infrequent, low spend |
| lost | 1 | 1–2 | Lowest on all dimensions |

---

## AI Insights (RAG + LLM)

The AI Insights layer uses **Retrieval-Augmented Generation** to answer
natural-language questions about your customer data:

1. The query is embedded using `all-MiniLM-L6-v2`
2. Top-k similar documents are retrieved from ChromaDB (three collections:
   `clv_customers`, `clv_insights`, `clv_docs`)
3. Retrieved context is injected into a structured prompt
4. The LLM (default: `gpt-4o-mini`) generates a grounded, data-specific answer

**Example questions:**
- *"Which cohorts have the highest 12-month CLV?"*
- *"Generate a retention strategy for the at_risk segment."*
- *"Explain this customer's CLV prediction and churn risk."*
- *"What does P(alive) mean?"*

Works without an OpenAI API key — falls back to context-only responses.

---

## Database Schema

All tables live in the `clv` PostgreSQL schema.

```
clv.customers                 Customer dimension (UUID PK, cohort_month, channel, region)
clv.transactions              Transaction facts (revenue, quantity, order_date)
clv.rfm_features              Per-customer RFM snapshot (as_of_date keyed)
clv.clv_predictions           CLV predictions (90d/180d/365d, P(alive), churn_risk)
clv.cohort_metrics            Cohort × period retention and revenue aggregates
clv.customer_segment_history  SCD-2 segment assignment history
clv.model_registry            Trained model metadata and artifact paths
clv.pipeline_runs             Pipeline execution audit log
clv.channels / segments / regions   Lookup dimensions

-- Views (pre-joined for fast API queries)
clv.v_latest_clv              Latest prediction per customer (joined)
clv.v_cohort_retention        Retention heatmap data
clv.v_cohort_channel_revenue  Revenue by cohort × channel
```

---

## Testing

```bash
# Full test suite with coverage report
pytest

# Unit tests only (fast, no DB required)
pytest tests/unit -m "not db and not llm" --no-cov -q

# Integration tests
pytest tests/integration -q

# Using Makefile
make test          # full suite
make test-unit     # unit only
```

Test coverage target: **70%** (configured in `pytest.ini`).

Custom markers:
- `unit` — pure unit tests, no external deps
- `integration` — FastAPI app tests (DB mocked)
- `db` — tests requiring a live PostgreSQL connection
- `llm` — tests requiring a live LLM API key
- `slow` — tests taking > 5 seconds

---

## Code Quality

```bash
make lint       # ruff linter
make format     # black formatter
make typecheck  # mypy
make qa         # all three
```

Pre-commit hooks run automatically on `git commit` (after `make pre-commit`):
trailing whitespace, YAML validation, black, ruff, mypy.

---

## Power BI Integration

See [`powerbi/README.md`](powerbi/README.md) for the full setup guide.

Quick summary:
1. Install the PostgreSQL ODBC driver
2. Connect Power BI to `localhost:5432 / clvforge` via ODBC
3. Import tables using the Power Query M scripts in `powerbi/queries/`
4. Apply the dark theme from `powerbi/theme/clvforge_theme.json`
5. Paste DAX measures from `powerbi/dax_measures.md`

---

## Environment Variables

Copy `.env.example` to `.env` and configure:

| Variable | Default | Description |
|---|---|---|
| `POSTGRES_HOST` | localhost | PostgreSQL host |
| `POSTGRES_PASSWORD` | clvforge_secret | PostgreSQL password |
| `OPENAI_API_KEY` | _(empty)_ | Required for AI Insights |
| `LLM_MODEL` | gpt-4o-mini | LLM model name |
| `CHROMA_TOKEN` | clvforge_chroma_token | ChromaDB auth token |
| `API_KEY` | _(empty)_ | Optional API key protection |
| `LOG_LEVEL` | INFO | DEBUG / INFO / WARNING / ERROR |
| `CLV_ANNUAL_DISCOUNT_RATE` | 0.10 | 10% NPV discount rate |

Full list in [`.env.example`](.env.example).

---

## Notebooks

| Notebook | Description |
|---|---|
| [`01_clv_analysis.ipynb`](notebooks/01_clv_analysis.ipynb) | End-to-end CLV workflow: synthetic data → RFM → BG/NBD → GG → CLV → segments → XGBoost → ensemble |
| [`02_model_evaluation.ipynb`](notebooks/02_model_evaluation.ipynb) | Holdout evaluation, Lorenz curves, Gini coefficients, learning curves, decile lift |

Run with:
```bash
pip install -r requirements-dev.txt
jupyter lab notebooks/
```

---

## Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feat/my-feature`
3. Install dev dependencies: `make install-dev && make pre-commit`
4. Make your changes with tests
5. Run `make qa && make test` — ensure all checks pass
6. Submit a pull request

---

## Licence

MIT — see [LICENSE](LICENSE) for details.

---

## References

- Fader, P.S., Hardie, B.G.S. and Lee, K.L. (2005). *Counting Your Customers the Easy Way: An Alternative to the Pareto/NBD Model.* Marketing Science, 24(2), pp.275–284.
- Fader, P.S. and Hardie, B.G.S. (2013). *The Gamma-Gamma Model of Monetary Value.* Available at: http://www.brucehardie.com/notes/025/
- Chen, T. and Guestrin, C. (2016). *XGBoost: A Scalable Tree Boosting System.* KDD '16.
- Lewis, P., et al. (2020). *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks.* NeurIPS 2020.
