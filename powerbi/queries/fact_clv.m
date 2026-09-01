// ─────────────────────────────────────────────────────────────────────────────
// CLVForge – Power Query M
// Table: fact_clv  (from clv.v_latest_clv)
// One row per customer with the most recent CLV prediction.
// ─────────────────────────────────────────────────────────────────────────────
let
    // ── 1. Connect ────────────────────────────────────────────────────────────
    Source = Odbc.DataSource(
        "dsn=CLVForge_PostgreSQL",
        [HierarchicalNavigation = true]
    ),
    clv_schema  = Source{[Name = "clv"]}[Data],
    v_latest_clv = clv_schema{[Name = "v_latest_clv"]}[Data],

    // ── 2. Select & rename columns ────────────────────────────────────────────
    selected = Table.SelectColumns(
        v_latest_clv,
        {
            "customer_id", "external_id", "cohort_month", "acquired_at",
            "channel_name", "region_name", "segment_name",
            "model_version", "predicted_at",
            "predicted_clv", "predicted_clv_90d",
            "predicted_clv_180d", "predicted_clv_365d",
            "alive_probability", "churn_risk",
            "ensemble_clv"
        }
    ),

    // ── 3. Change types ───────────────────────────────────────────────────────
    typed = Table.TransformColumnTypes(
        selected,
        {
            {"customer_id",        type text},
            {"external_id",        type text},
            {"cohort_month",       type date},
            {"acquired_at",        type datetimezone},
            {"channel_name",       type text},
            {"region_name",        type text},
            {"segment_name",       type text},
            {"model_version",      type text},
            {"predicted_at",       type datetimezone},
            {"predicted_clv",      type number},
            {"predicted_clv_90d",  type number},
            {"predicted_clv_180d", type number},
            {"predicted_clv_365d", type number},
            {"alive_probability",  type number},
            {"churn_risk",         type text},
            {"ensemble_clv",       type number}
        }
    ),

    // ── 4. Add CLV Tier column ────────────────────────────────────────────────
    with_tier = Table.AddColumn(
        typed, "clv_tier",
        each if [ensemble_clv] >= 1000 then "Platinum"
             else if [ensemble_clv] >= 500  then "Gold"
             else if [ensemble_clv] >= 200  then "Silver"
             else "Bronze",
        type text
    ),

    // ── 5. Sort ───────────────────────────────────────────────────────────────
    sorted = Table.Sort(
        with_tier,
        {{"ensemble_clv", Order.Descending}}
    )
in
    sorted
