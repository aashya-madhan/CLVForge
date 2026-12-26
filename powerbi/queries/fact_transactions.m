// ─────────────────────────────────────────────────────────────────────────────
// CLVForge – Power Query M
// Table: fact_transactions_monthly
// Pre-aggregated to month level to keep the model size manageable.
// For row-level detail, remove the Group By step.
// ─────────────────────────────────────────────────────────────────────────────
let
    Source = Odbc.DataSource(
        "dsn=CLVForge_PostgreSQL",
        [HierarchicalNavigation = true]
    ),
    clv_schema   = Source{[Name = "clv"]}[Data],
    transactions = clv_schema{[Name = "transactions"]}[Data],

    // Select required columns
    selected = Table.SelectColumns(
        transactions,
        {"customer_id", "order_date", "revenue", "quantity", "product_category"}
    ),

    typed = Table.TransformColumnTypes(
        selected,
        {
            {"customer_id",       type text},
            {"order_date",        type datetimezone},
            {"revenue",           type number},
            {"quantity",          Int64.Type},
            {"product_category",  type text}
        }
    ),

    // Add month-start column for aggregation
    with_month = Table.AddColumn(
        typed, "order_month",
        each Date.StartOfMonth( DateTime.Date( DateTimeZone.SwitchZone( [order_date], 0 ) ) ),
        type date
    ),

    // Aggregate to customer × month × category
    aggregated = Table.Group(
        with_month,
        {"customer_id", "order_month", "product_category"},
        {
            {"total_revenue",  each List.Sum([revenue]),   type number},
            {"total_quantity", each List.Sum([quantity]),  Int64.Type},
            {"order_count",    each Table.RowCount(_),     Int64.Type}
        }
    ),

    sorted = Table.Sort(
        aggregated,
        {{"order_month", Order.Ascending}}
    )
in
    sorted
