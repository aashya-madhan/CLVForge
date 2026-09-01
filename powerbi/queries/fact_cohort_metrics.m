// ─────────────────────────────────────────────────────────────────────────────
// CLVForge – Power Query M
// Table: fact_cohort_metrics  (from clv.cohort_metrics)
// ─────────────────────────────────────────────────────────────────────────────
let
    Source = Odbc.DataSource(
        "dsn=CLVForge_PostgreSQL",
        [HierarchicalNavigation = true]
    ),
    clv_schema     = Source{[Name = "clv"]}[Data],
    cohort_metrics = clv_schema{[Name = "cohort_metrics"]}[Data],

    selected = Table.SelectColumns(
        cohort_metrics,
        {
            "cohort_month", "period_month", "periods_since",
            "customers_start", "customers_active",
            "retention_rate", "total_revenue",
            "avg_order_value", "avg_frequency"
        }
    ),

    typed = Table.TransformColumnTypes(
        selected,
        {
            {"cohort_month",      type date},
            {"period_month",      type date},
            {"periods_since",     Int64.Type},
            {"customers_start",   Int64.Type},
            {"customers_active",  Int64.Type},
            {"retention_rate",    type number},
            {"total_revenue",     type number},
            {"avg_order_value",   type number},
            {"avg_frequency",     type number}
        }
    ),

    // Churn rate = 1 - retention_rate
    with_churn = Table.AddColumn(
        typed, "churn_rate",
        each if [retention_rate] <> null then 1 - [retention_rate] else null,
        type number
    ),

    sorted = Table.Sort(
        with_churn,
        {{"cohort_month", Order.Ascending}, {"periods_since", Order.Ascending}}
    )
in
    sorted
