// ─────────────────────────────────────────────────────────────────────────────
// CLVForge – Power Query M
// Table: dim_cohorts  (cohort calendar dimension)
// Generates one row per cohort month found in the data.
// ─────────────────────────────────────────────────────────────────────────────
let
    Source = Odbc.DataSource(
        "dsn=CLVForge_PostgreSQL",
        [HierarchicalNavigation = true]
    ),
    clv_schema = Source{[Name = "clv"]}[Data],
    customers  = clv_schema{[Name = "customers"]}[Data],

    // Get distinct cohort months
    cohort_months = Table.SelectColumns( customers, {"cohort_month"} ),
    distinct = Table.Distinct( cohort_months ),

    typed = Table.TransformColumnTypes(
        distinct,
        {{"cohort_month", type date}}
    ),

    // Enrich with calendar attributes
    with_year = Table.AddColumn(
        typed, "cohort_year",
        each Date.Year( [cohort_month] ),
        Int64.Type
    ),
    with_quarter = Table.AddColumn(
        with_year, "cohort_quarter",
        each "Q" & Text.From( Date.QuarterOfYear( [cohort_month] ) ),
        type text
    ),
    with_month_num = Table.AddColumn(
        with_quarter, "cohort_month_num",
        each Date.Month( [cohort_month] ),
        Int64.Type
    ),
    with_month_name = Table.AddColumn(
        with_month_num, "cohort_month_name",
        each Date.ToText( [cohort_month], "MMM yyyy" ),
        type text
    ),
    with_label = Table.AddColumn(
        with_month_name, "cohort_label",
        each Date.ToText( [cohort_month], "yyyy-MM" ),
        type text
    ),

    sorted = Table.Sort(
        with_label,
        {{"cohort_month", Order.Ascending}}
    )
in
    sorted
