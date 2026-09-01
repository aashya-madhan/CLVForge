// ─────────────────────────────────────────────────────────────────────────────
// CLVForge – Power Query M
// Table: dim_segments  (lookup with sort order for visuals)
// ─────────────────────────────────────────────────────────────────────────────
let
    Source = Odbc.DataSource(
        "dsn=CLVForge_PostgreSQL",
        [HierarchicalNavigation = true]
    ),
    clv_schema = Source{[Name = "clv"]}[Data],
    segments   = clv_schema{[Name = "segments"]}[Data],

    selected = Table.SelectColumns(
        segments,
        {"segment_id", "segment_name", "description"}
    ),

    typed = Table.TransformColumnTypes(
        selected,
        {
            {"segment_id",   Int64.Type},
            {"segment_name", type text},
            {"description",  type text}
        }
    ),

    // Add a display name (title-cased, underscores removed)
    with_display = Table.AddColumn(
        typed, "segment_display",
        each Text.Proper( Text.Replace( [segment_name], "_", " " ) ),
        type text
    ),

    // Sort order for consistent visual ordering (value → awareness → action)
    sort_table = #table(
        {"segment_name", "sort_order"},
        {
            {"champions",           1},
            {"loyal_customers",     2},
            {"potential_loyalists", 3},
            {"new_customers",       4},
            {"promising",           5},
            {"needs_attention",     6},
            {"about_to_sleep",      7},
            {"at_risk",             8},
            {"cannot_lose_them",    9},
            {"hibernating",        10},
            {"lost",               11}
        }
    ),
    typed_sort  = Table.TransformColumnTypes( sort_table, {{"sort_order", Int64.Type}} ),
    with_sort   = Table.Join(
        with_display, "segment_name",
        typed_sort,   "segment_name",
        JoinKind.LeftOuter
    )
in
    with_sort
