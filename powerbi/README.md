# CLVForge – Power BI Integration

This folder contains everything needed to connect Power BI Desktop to
the CLVForge PostgreSQL 18 database and build a production-quality
CLV analytics report.

---

## Contents

```
powerbi/
├── README.md                  ← this file
├── clvforge_powerbi.pbit      ← Power BI template (import into Desktop)
├── dax_measures.md            ← all DAX measure definitions
├── queries/
│   ├── dim_customers.m        ← Power Query M – customer dimension
│   ├── dim_segments.m         ← Power Query M – segment lookup
│   ├── dim_channels.m         ← Power Query M – channel lookup
│   ├── dim_cohorts.m          ← Power Query M – cohort calendar table
│   ├── fact_clv.m             ← Power Query M – CLV predictions fact
│   ├── fact_transactions.m    ← Power Query M – transactions fact
│   └── fact_cohort_metrics.m  ← Power Query M – cohort retention metrics
└── theme/
    └── clvforge_theme.json    ← custom colour theme matching dashboard
```

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Power BI Desktop | ≥ May 2024 | Free download from Microsoft |
| PostgreSQL ODBC driver | 16.00+ | [psqlodbc](https://www.postgresql.org/ftp/odbc/versions/) |
| CLVForge API running | — | Needed only for DirectQuery refresh |
| CLVForge pipeline run | — | Database must be populated first |

---

## Connection Setup

### 1 – Install the PostgreSQL ODBC Driver

Download `psqlodbc_16_xx_0000-x64.zip` from the link above and run the
installer. After installation, verify in **ODBC Data Sources (64-bit)**
that the driver `PostgreSQL Unicode(x64)` is present.

### 2 – Open Power BI Desktop

`File → Options → Data Load → Background data` – disable for initial
import mode reports.

### 3 – Get Data → ODBC

1. Select **ODBC** as data source.
2. In the DSN dropdown choose **PostgreSQL35W** or create a new one:
   - Server:   `localhost` (or your Docker host IP)
   - Port:     `5432`
   - Database: `clvforge`
   - User:     `clvforge`
   - Password: `clvforge_secret`
3. Set **schema** to `clv` so all CLVForge tables appear.

### 4 – Load Tables / Views

Import the following objects (use **Import** mode for best performance):

| Object | Type | Notes |
|---|---|---|
| `clv.v_latest_clv` | View | Primary fact – one row per customer |
| `clv.v_cohort_retention` | View | Cohort retention heatmap |
| `clv.v_cohort_channel_revenue` | View | Revenue by cohort × channel |
| `clv.customers` | Table | Customer dimension |
| `clv.channels` | Table | Channel dimension |
| `clv.segments` | Table | Segment dimension |
| `clv.regions` | Table | Region dimension |
| `clv.cohort_metrics` | Table | Cohort retention facts |
| `clv.transactions` | Table | Transaction facts (large – sample or aggregate) |
| `clv.clv_predictions` | Table | All CLV prediction versions |
| `clv.model_registry` | Table | Model metadata |

> **Tip:** For large transaction tables use the Power Query M scripts in
> `queries/fact_transactions.m` which pre-aggregate to monthly level.

### 5 – Relationships

Set up the following relationships in the **Model view**:

```
customers[customer_id]     → v_latest_clv[customer_id]      (1:*)
customers[channel_id]      → channels[channel_id]            (1:*)
customers[region_id]       → regions[region_id]              (1:*)
v_latest_clv[segment_name] → segments[segment_name]         (1:*)
cohort_metrics[cohort_month] → dim_cohorts[cohort_month]    (1:*)
transactions[customer_id]  → customers[customer_id]          (1:*)
clv_predictions[customer_id] → customers[customer_id]        (1:*)
```

### 6 – Apply the CLVForge Theme

`View → Themes → Browse for themes` → select `theme/clvforge_theme.json`.

---

## Recommended Report Pages

| Page | Key Visuals |
|---|---|
| **1. Executive Summary** | KPI cards, CLV trend line, churn donut |
| **2. Cohort Retention** | Matrix heatmap (cohort × period), revenue curves |
| **3. Customer Segments** | Scatter (recency vs CLV, size=count), segment bar |
| **4. Channel Performance** | Clustered bar, CLV by channel over time |
| **5. Customer Explorer** | Drill-through table with RFM + CLV detail |
| **6. Model Registry** | Card tiles for model versions and metrics |

---

## Scheduled Refresh (Power BI Service)

1. Publish the `.pbix` to your Power BI workspace.
2. In the workspace, open **Dataset settings → Data source credentials** and
   enter the PostgreSQL credentials.
3. Under **Scheduled refresh**, enable daily refresh at your preferred time
   (after the CLVForge pipeline runs).
4. For near-real-time: use **DirectQuery** mode with the ODBC connection
   pointing to the `clv.v_latest_clv` view.
