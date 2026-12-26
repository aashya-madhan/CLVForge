# CLVForge

CRM analysts and customer strategists use CLVForge to identify customers with high projected revenue and compare purchase activity across cohorts. Data scientists can inspect the forecast assumptions and reproduce the chronological holdout. The stack uses PostgreSQL,
FastAPI, vanilla JavaScript, Plotly, Lifetimes and XGBoost. Power BI queries and DAX measures
are included under `powerbi/`.

## Analytics workstation

- **Portfolio** summarizes one scored batch and compares ranked forecast value with realized monthly revenue.
- **Customers** supports synthetic ID search, segment and risk filters, sorting, pagination and forecast detail.
- **Cohorts and segments** show purchase retention, realized revenue, audience definitions and actions to test.
- **Models and methods** explains what each forecast estimates and how to interpret the synthetic results.

```mermaid
flowchart LR
    A[Synthetic transaction file] --> B[Local CLI ingestion]
    B --> C[(PostgreSQL transactions)]
    C --> D[UTC RFM and cohort features]
    D --> E[BG/NBD and Gamma-Gamma]
    E --> F[(Scoring batch and cutoff)]
    C --> G[XGBoost chronological holdout]
    G --> H[Local model registry]
    F --> I[Read-only FastAPI]
    D --> I
    I --> J[Vanilla JavaScript and Plotly]
    F --> K[Power BI queries]
```

## Local setup

Use Python 3.11 or 3.12 and a separate PostgreSQL database for development. Create a fresh
virtual environment and install the package with its test extras.

```sh
python -m venv .venv
python -m pip install -e ".[dev]"
psql --dbname=clvforge_dev -v ON_ERROR_STOP=1 -f sql/init.sql
psql --dbname=clvforge_dev -v ON_ERROR_STOP=1 -f sql/schema.sql
psql --dbname=clvforge_dev -v ON_ERROR_STOP=1 -f sql/seed.sql
```

Activate the virtual environment before installing. For the audited Windows Python 3.11 runtime, install with `python -m pip install -c constraints/windows-py311.txt -e ".[dev]"`. The constraints capture runtime dependencies from the clean verification environment. Run the SQL as the owner of the
disposable development database with permissions to install the listed extensions. The initialization script creates
`clvforge_app` as a group role. Provision a separate writer login with the required
schema and table permissions. For
managed PostgreSQL, provision the required schema, extensions and roles through the
provider. Copy `.env.example` to `.env`, set connection values, and use a local writer
role for CLI runs. Remote connections require an explicit password, certificate
verification and an appropriate trust root. The local example uses loopback PostgreSQL.

```sh
clvforge pipeline full --synthetic --as-of 2025-12-31
clvforge pipeline full --file data/raw/transactions.csv --as-of 2025-12-31
clvforge pipeline ingest data/raw/transactions.csv
clvforge pipeline features --as-of 2025-12-31
clvforge pipeline score-only
python -m pytest
python -m pip check
```

A full run ingests data, derives RFM and cohort metrics, fits models, scores customers and
assigns segments. A PostgreSQL advisory lock serializes supported CLI commands across
processes against the same database. Use a direct PostgreSQL connection for training and
trusted local model artifacts. Regenerate snapshots and retrain older artifacts after
changing purchase-day or discount conventions.

## Read-only synthetic demo

[Existing hosted demo](https://clvforge.onrender.com). The hosted version and availability
were not verified during this review. This branch has not been deployed.

The API serves the frontend at `/`. Analytics are enabled only with
`PUBLIC_DEMO_ENABLED=true`, `POSTGRES_DB=clvforge_demo`, and
`POSTGRES_USER=clvforge_demo_reader`. Populate that dedicated database exclusively with
the built-in synthetic generator before granting reader access. This configuration is an
operator attestation of provenance. Keep imported or identifiable customer data out of it.

Create the login independently with a strong secret and no role memberships or ownership.
Apply these grants while connected to the dedicated demo database.

```sql
GRANT CONNECT ON DATABASE clvforge_demo TO clvforge_demo_reader;
GRANT USAGE ON SCHEMA clv TO clvforge_demo_reader;
GRANT SELECT ON clv.v_latest_clv, clv.rfm_features, clv.cohort_metrics, clv.segments
    TO clvforge_demo_reader;
GRANT SELECT (customer_id, order_date, revenue) ON clv.transactions
    TO clvforge_demo_reader;
```

Run the server in a separate process with the reader environment and
`clvforge serve --host 127.0.0.1`. Requests use read-only PostgreSQL transactions.
There are no HTTP ingestion, training, model registry or pipeline history endpoints.
The frontend uses the same origin by default. Configure explicit origins only when
needed. Before exposing the demo, verify effective database grants, dataset provenance,
dependency advisories and the TLS configuration. Reset or migrate a deployed database
only through a separately reviewed change.

## Forecast definitions and validation

- **RFM grain** is one purchase day per customer. Same-day revenue is summed. Frequency
  counts days after the first purchase day. Recency is the first-to-last elapsed time.
  Monetary value is mean revenue on repeat purchase days. Inputs are expected to represent
  complete, deduplicated, nonnegative revenue in one currency. The importer rejects ambiguous repeats of
  customer, timestamp and revenue. Remove verified duplicates or consolidate same-time
  orders in the source when transaction IDs are absent. A batch containing an already
  imported customer is rejected and rolled back. For a full reload, use a fresh database.
  Incremental ingestion needs stable source order IDs. Feature and target dates use UTC.
- **BG/NBD + Gamma-Gamma** is the default forecast. BG/NBD models repeat purchase-day
  counts in weeks. Gamma-Gamma fits positive repeat-day spend and uses the population
  estimate when eligible spend history is absent. Pearson correlation is a diagnostic for
  the frequency–spend assumption. Future cash flows use 30-day periods plus the final
  partial period, discounted at the effective annual rate, 10% by default. The default
  primary horizon is 365 days, with 90-, 180- and 365-day values also recorded.
  Registry diagnostics for these two fits are in-sample. Temporal accuracy is unavailable.
- **XGBoost** forecasts undiscounted revenue over the configured horizon. Set
  `TRANSACTION_OBSERVED_THROUGH` only after verifying the source is complete through that
  date. The final mature cutoff is one horizon earlier, and the training cutoff is a
  further horizon earlier. Features use purchases through the cutoff. Targets use
  purchases strictly after the cutoff through its horizon end, with zero for customers
  with no subsequent purchase. Cohort age and seasonality come from the first observed
  purchase. Preprocessing fits on training data; held-out revenue metrics compare against
  the training target mean. Inadequate coverage or training variation makes evaluation
  unavailable. XGBoost remains experimental and separate from discounted forecasts.
- **Analytics** use the primary `predicted_clv` revenue forecast for portfolio aggregates,
  top-customer rankings, and approximately equal-count prediction quantile buckets.
  `ensemble_clv` is a legacy reporting field that mirrors `predicted_clv` for new scores.
  The scoring view groups customers from the newest scoring transaction. Customer detail and segment RFM join on the stored scoring cutoff. Cohort reports use published complete months and preserve missing periods. For existing databases, see the [migration and rollback plan](docs/database-migration.md).
- **Scope** is revenue, including discounted future revenue for the probabilistic
  forecast. Margins, costs and profit are outside this model. Synthetic results can
  demonstrate pipeline operation and have no evidentiary value for real customers.

The generated history uses a fixed seed by default and simulates transactions from
2022 through 2025. Supply a stable cutoff to reproduce feature snapshots.

## Verified synthetic holdout

The existing generated dataset contained 15,793 transactions for 2,000 customers.
The UTC training cutoff was January 1, 2024, the holdout cutoff was December 31, 2024,
and observed coverage ended December 31, 2025. There were 2,000 holdout customers,
including customers with zero forward revenue. The 365-day forecast used dataset
revenue units because the file has no currency code.

| Model | MAE | RMSE | WAPE | R² |
| --- | ---: | ---: | ---: | ---: |
| XGBoost | 56.5492 | 208.7195 | 81.43% | 0.3479 |
| Training target mean | 131.7213 | 260.1683 | 189.67% | -0.0132 |

This evaluates the experimental undiscounted forecast on simulated data. The default
BG/NBD and Gamma-Gamma forecast has no verified out-of-time accuracy. Plotly loads
from a pinned CDN URL. The UI provides accessible value tables if the chart library
is unavailable. A public installation still requires provisioned reader privileges,
verified TLS and operator confirmation of synthetic data provenance. The Power Query
and DAX definitions were reviewed in source. Rendering in Power BI Desktop remains unverified.

## Browser verification

The screenshots use the disposable synthetic database and the actual Plotly charts.

[Desktop portfolio, 1440 px](docs/screenshots/portfolio-1440.png) ·
[Tablet cohorts, 768 px](docs/screenshots/cohorts-768.png) ·
[Mobile portfolio, 390 px](docs/screenshots/portfolio-390.png)

To reproduce, start a populated read-only demo and launch headless Chrome with a
fresh profile and a loopback debugging port. Set `CLVFORGE_QA_URL` and
`CLVFORGE_CHROME_DEBUG` to the two loopback URLs if they differ from ports
58119 and 9228. Run `node tests/browser_qa.mjs` with Node.js 22 or newer.
The smoke test checks all pages, charts, filters, pagination, keyboard detail,
empty search and recovery from a simulated portfolio HTTP 503. It writes screenshots
under `docs/screenshots/`.
