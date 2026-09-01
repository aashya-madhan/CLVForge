// ─────────────────────────────────────────────────────────────────────────────
// CLVForge – Power Query M
// Table: dim_customers
// ─────────────────────────────────────────────────────────────────────────────
let
    Source = Odbc.DataSource(
        "dsn=CLVForge_PostgreSQL",
        [HierarchicalNavigation = true]
    ),
    clv_schema = Source{[Name = "clv"]}[Data],
    customers  = clv_schema{[Name = "customers"]}[Data],

    selected = Table.SelectColumns(
        customers,
        {
            "customer_id", "external_id", "email",
            "channel_id", "region_id",
            "acquired_at", "cohort_month", "is_active"
        }
    ),

    typed = Table.TransformColumnTypes(
        selected,
        {
            {"customer_id",  type text},
            {"external_id",  type text},
            {"email",        type text},
            {"channel_id",   Int64.Type},
            {"region_id",    Int64.Type},
            {"acquired_at",  type datetimezone},
            {"cohort_month", type date},
            {"is_active",    type logical}
        }
    ),

    // Add acquisition year and quarter for slicers
    with_year = Table.AddColumn(
        typed, "acquisition_year",
        each Date.Year( DateTime.Date( [acquired_at] ) ),
        Int64.Type
    ),
    with_quarter = Table.AddColumn(
        with_year, "acquisition_quarter",
        each "Q" & Text.From( Date.QuarterOfYear( DateTime.Date( [acquired_at] ) ) ),
        type text
    )
in
    with_quarter
