# CLVForge – DAX Measures Reference

All measures live in a dedicated **`_Measures`** table (create an empty
calculated table: `_Measures = ROW("x", 1)` then add measures to it).

---

## 1. Portfolio KPIs

```dax
-- Total Customers
Total Customers =
DISTINCTCOUNT( v_latest_clv[customer_id] )

-- Total Portfolio CLV (sum of primary revenue CLV)
Total Portfolio CLV =
SUMX(
    v_latest_clv,
    v_latest_clv[predicted_clv]
)

-- Average Predicted CLV
Avg Predicted CLV =
AVERAGEX(
    v_latest_clv,
    v_latest_clv[predicted_clv]
)

-- Median Predicted CLV
Median CLV =
MEDIANX( v_latest_clv, v_latest_clv[predicted_clv] )

-- Average P(Alive)
Avg P Alive =
AVERAGEX(
    v_latest_clv,
    v_latest_clv[alive_probability]
)

-- Average P(Alive) % formatted
Avg P Alive % =
FORMAT( [Avg P Alive], "0.0%" )
```

---

## 2. Churn Risk Distribution

```dax
-- High Churn Count
High Churn Customers =
CALCULATE(
    COUNTROWS( v_latest_clv ),
    v_latest_clv[churn_risk] = "high"
)

-- Medium Churn Count
Medium Churn Customers =
CALCULATE(
    COUNTROWS( v_latest_clv ),
    v_latest_clv[churn_risk] = "medium"
)

-- Low Churn Count
Low Churn Customers =
CALCULATE(
    COUNTROWS( v_latest_clv ),
    v_latest_clv[churn_risk] = "low"
)

-- High Churn % of total
High Churn Rate =
DIVIDE( [High Churn Customers], [Total Customers], 0 )

-- Churn Risk at-risk CLV (revenue at risk)
CLV at Risk =
CALCULATE(
    SUMX( v_latest_clv, v_latest_clv[predicted_clv] ),
    v_latest_clv[churn_risk] IN { "high", "medium" }
)
```

---

## 3. Cohort Retention

```dax
-- Retention Rate for selected cohort × period
Retention Rate =
AVERAGE( cohort_metrics[retention_rate] )

-- Retention Rate % formatted
Retention Rate % =
FORMAT( [Retention Rate], "0.00%" )

-- Month-0 cohort size (denominator for all retention calc)
Cohort Size =
CALCULATE(
    MAX( cohort_metrics[customers_start] ),
    cohort_metrics[periods_since] = 0
)

-- Periods Since Acquisition (used as X-axis for curves)
-- (This is a column, not a measure – already exists in cohort_metrics)

-- Cumulative Revenue per Cohort
Cumulative Revenue =
CALCULATE(
    SUM( cohort_metrics[total_revenue] ),
    FILTER(
        ALL( cohort_metrics[periods_since] ),
        cohort_metrics[periods_since] <= MAX( cohort_metrics[periods_since] )
    )
)

-- Revenue per Active Customer
Revenue per Active Customer =
DIVIDE(
    SUM( cohort_metrics[total_revenue] ),
    SUM( cohort_metrics[customers_active] ),
    0
)
```

---

## 4. Segment Analytics

```dax
-- Customer Count per Segment (for bubble chart size)
Segment Customer Count =
CALCULATE(
    DISTINCTCOUNT( v_latest_clv[customer_id] ),
    ALLEXCEPT( v_latest_clv, v_latest_clv[segment_name] )
)

-- Segment Average CLV
Segment Avg CLV =
AVERAGEX(
    v_latest_clv,
    v_latest_clv[predicted_clv]
)

-- Segment Average Recency (days) – requires joining RFM table
Segment Avg Recency =
CALCULATE(
    AVERAGE( rfm_features[recency_days] ),
    USERELATIONSHIP( rfm_features[customer_id], v_latest_clv[customer_id] )
)

-- Champion % of portfolio
Champions Share =
DIVIDE(
    CALCULATE( [Total Customers], v_latest_clv[segment_name] = "champions" ),
    [Total Customers],
    0
)

-- At-Risk + Cannot Lose Them combined CLV
Critical Segment CLV =
CALCULATE(
    SUMX( v_latest_clv, v_latest_clv[predicted_clv] ),
    v_latest_clv[segment_name] IN { "at_risk", "cannot_lose_them" }
)
```

---

## 5. Channel Performance

```dax
-- CLV by Acquisition Channel
Channel Avg CLV =
AVERAGEX(
    FILTER( v_latest_clv, v_latest_clv[channel_name] <> BLANK() ),
    v_latest_clv[predicted_clv]
)

-- Channel Revenue (from transactions)
Channel Revenue =
SUMX(
    transactions,
    transactions[revenue]
)

-- Projected CLV divided by observed channel revenue
CLV to Revenue Ratio =
DIVIDE( [Total Portfolio CLV], [Channel Revenue], 0 )

-- New Customers This Month (requires date table)
New Customers MTD =
CALCULATE(
    DISTINCTCOUNT( customers[customer_id] ),
    DATESMTD( dim_cohorts[cohort_month] )
)
```

---

## 6. Revenue Trend

```dax
-- Monthly Total Revenue
Monthly Revenue =
SUMX( transactions, transactions[revenue] )

-- Revenue MoM Growth
Revenue MoM % =
VAR current_month = [Monthly Revenue]
VAR prior_month =
    CALCULATE(
        [Monthly Revenue],
        PREVIOUSMONTH( dim_date[Date] )
    )
RETURN
    DIVIDE( current_month - prior_month, prior_month, BLANK() )

-- Revenue YoY Growth
Revenue YoY % =
VAR current_year = [Monthly Revenue]
VAR prior_year =
    CALCULATE(
        [Monthly Revenue],
        SAMEPERIODLASTYEAR( dim_date[Date] )
    )
RETURN
    DIVIDE( current_year - prior_year, prior_year, BLANK() )

-- Average Order Value
Avg Order Value =
DIVIDE(
    SUM( transactions[revenue] ),
    COUNT( transactions[transaction_id] ),
    0
)
```

---

## 7. XGBoost Holdout Metrics

```dax
-- Extract metrics.model.mae and metrics.model.r2 in Power Query
-- for chronological_holdout evaluation rows.
Active Model MAE =
CALCULATE(
    -- model_registry.metrics is a JSON column; extract in Power Query
    MAX( model_registry[metric_mae] ),
    model_registry[is_active] = TRUE(),
    model_registry[model_name] = "xgb_clv"
)

-- Active Model R²
Active Model R2 =
CALCULATE(
    MAX( model_registry[metric_r2] ),
    model_registry[is_active] = TRUE(),
    model_registry[model_name] = "xgb_clv"
)

-- Training rows for active model
Active Model Training Rows =
CALCULATE(
    MAX( model_registry[training_rows] ),
    model_registry[is_active] = TRUE(),
    model_registry[model_name] = "xgb_clv"
)
```

---

## 8. CLV Quantile Boundaries

Decile 1 is the highest forecast range. Ties can produce repeated boundaries. Paste into **New Table** in Power BI.

```dax
CLV Deciles =
ADDCOLUMNS(
    GENERATESERIES( 1, 10, 1 ),
    "Decile",     [Value],
    "Min CLV",    PERCENTILEX.INC( v_latest_clv, v_latest_clv[predicted_clv], (10 - [Value]) * 0.1 ),
    "Max CLV",    PERCENTILEX.INC( v_latest_clv, v_latest_clv[predicted_clv], (11 - [Value]) * 0.1 )
)
```

---

## 9. Conditional Formatting Helpers

```dax
-- Churn Risk Color (use in conditional formatting rules)
Churn Risk Color =
SWITCH(
    SELECTEDVALUE( v_latest_clv[churn_risk] ),
    "low",    "#10B981",   -- green
    "medium", "#F59E0B",   -- amber
    "high",   "#EF4444",   -- red
    "#64748B"              -- grey fallback
)

-- CLV Tier Label
CLV Tier =
VAR clv = SELECTEDVALUE( v_latest_clv[predicted_clv] )
RETURN
SWITCH(
    TRUE(),
    clv >= 1000, "Platinum",
    clv >= 500,  "Gold",
    clv >= 200,  "Silver",
    "Bronze"
)
```

---

## 10. Date / Calendar Table (required for time-intelligence)

```dax
dim_date =
VAR start_date = DATE( 2020, 1, 1 )
VAR end_date   = TODAY()
RETURN
ADDCOLUMNS(
    CALENDAR( start_date, end_date ),
    "Year",          YEAR( [Date] ),
    "Month",         MONTH( [Date] ),
    "MonthName",     FORMAT( [Date], "MMM" ),
    "Quarter",       "Q" & QUARTER( [Date] ),
    "YearMonth",     FORMAT( [Date], "YYYY-MM" ),
    "YearQuarter",   FORMAT( [Date], "YYYY" ) & "-Q" & QUARTER( [Date] ),
    "WeekNo",        WEEKNUM( [Date] ),
    "DayOfWeek",     WEEKDAY( [Date], 2 ),
    "IsWeekend",     IF( WEEKDAY( [Date], 2 ) >= 6, TRUE, FALSE ),
    "MonthStart",    DATE( YEAR( [Date] ), MONTH( [Date] ), 1 )
)
```

Mark `dim_date[Date]` as the **date table** (right-click → Mark as date table).
Relate `dim_date[Date]` → `transactions[order_date]` and
`dim_date[MonthStart]` → `cohort_metrics[cohort_month]`.
