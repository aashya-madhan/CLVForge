// ─────────────────────────────────────────────────────────────────────────────
// CLVForge – Power Query M
// Table: dim_channels
// ─────────────────────────────────────────────────────────────────────────────
let
    Source = Odbc.DataSource(
        "dsn=CLVForge_PostgreSQL",
        [HierarchicalNavigation = true]
    ),
    clv_schema = Source{[Name = "clv"]}[Data],
    channels   = clv_schema{[Name = "channels"]}[Data],

    selected = Table.SelectColumns( channels, {"channel_id", "channel_name"} ),

    typed = Table.TransformColumnTypes(
        selected,
        {
            {"channel_id",   Int64.Type},
            {"channel_name", type text}
        }
    ),

    with_display = Table.AddColumn(
        typed, "channel_display",
        each Text.Proper( Text.Replace( [channel_name], "_", " " ) ),
        type text
    )
in
    with_display
