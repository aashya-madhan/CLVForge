/** charts.js — Plotly.js chart builder functions (mirrors Python charts.py) */

const C = {
  primary:   '#818CF8', secondary: '#38BDF8',
  success:   '#34D399', warning:   '#FBBF24',
  danger:    '#FB7185', muted:     '#4B5563',
  bg:        '#070B14', card:      'rgba(255,255,255,0.04)',
  text:      '#F0F4FF',
};

const SEG_COLORS = {
  champions: '#4F46E5', loyal_customers: '#06B6D4',
  potential_loyalists: '#10B981', new_customers: '#84CC16',
  promising: '#F59E0B', needs_attention: '#FB923C',
  about_to_sleep: '#F97316', at_risk: '#EF4444',
  cannot_lose_them: '#DC2626', hibernating: '#9CA3AF', lost: '#6B7280',
};

const BASE_LAYOUT = {
  paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
  font: { color: C.text, family: 'Inter, sans-serif', size: 12 },
  margin: { l: 48, r: 20, t: 44, b: 44 },
  legend: { bgcolor: 'rgba(0,0,0,0)', bordercolor: 'rgba(255,255,255,0.08)' },
  xaxis: { gridcolor: 'rgba(255,255,255,0.06)', linecolor: 'rgba(255,255,255,0.08)', zerolinecolor: 'rgba(255,255,255,0.06)' },
  yaxis: { gridcolor: 'rgba(255,255,255,0.06)', linecolor: 'rgba(255,255,255,0.08)', zerolinecolor: 'rgba(255,255,255,0.06)' },
};

const CONFIG = { displayModeBar: false, responsive: true };

function layout(overrides = {}) {
  return { ...BASE_LAYOUT, ...overrides };
}

/** Render a Plotly chart into a div id, clearing first */
export function plot(divId, data, layoutOverrides = {}, heightPx = 360) {
  const el = document.getElementById(divId);
  if (!el) return;
  Plotly.newPlot(el, data, layout({ height: heightPx, ...layoutOverrides }), CONFIG);
}

/* ── 1. CLV Distribution histogram ──────────────────────────────────────── */
export function clvDistribution(divId, bins = []) {
  if (!bins.length) return;
  plot(divId, [{
    type: 'bar', x: bins.map(b => b.clv_mean), y: bins.map(b => b.customer_count),
    marker: { color: C.primary, line: { color: C.secondary, width: 0.5 } },
    hovertemplate: 'CLV ~$%{x:.0f}<br>Customers: %{y:,}<extra></extra>',
  }], { title: { text: 'CLV Distribution', font: { size: 14 } } }, 340);
}

/* ── 2. Churn risk donut ─────────────────────────────────────────────────── */
export function churnDonut(divId, kpis = {}) {
  const total = (kpis.low_churn_count || 0) + (kpis.medium_churn_count || 0) + (kpis.high_churn_count || 0);
  plot(divId, [{
    type: 'pie',
    labels: ['Low Risk', 'Medium Risk', 'High Risk'],
    values: [kpis.low_churn_count || 0, kpis.medium_churn_count || 0, kpis.high_churn_count || 0],
    hole: 0.55,
    marker: { colors: [C.success, C.warning, C.danger], line: { color: C.bg, width: 2 } },
    hovertemplate: '%{label}: %{value:,} (%{percent})<extra></extra>',
  }], {
    title: { text: 'Churn Risk', font: { size: 14 } },
    annotations: [{ text: `${total.toLocaleString()}<br>Customers`, x: 0.5, y: 0.5, showarrow: false, font: { size: 13, color: C.text } }],
    legend: { orientation: 'h', y: -0.15 },
  }, 310);
}

/* ── 3. Revenue trend ────────────────────────────────────────────────────── */
export function revenueTrend(divId, data = []) {
  if (!data.length) return;
  plot(divId, [
    {
      type: 'bar', name: 'Revenue ($)',
      x: data.map(d => d.month), y: data.map(d => d.total_revenue),
      marker: { color: C.primary }, opacity: 0.8,
      hovertemplate: '$%{y:,.0f}<extra>Revenue</extra>',
      yaxis: 'y',
    },
    {
      type: 'scatter', mode: 'lines+markers', name: 'Active Customers',
      x: data.map(d => d.month), y: data.map(d => d.unique_customers),
      line: { color: C.secondary, width: 2 },
      hovertemplate: '%{y:,}<extra>Customers</extra>',
      yaxis: 'y2',
    },
  ], {
    title: { text: 'Monthly Revenue Trend', font: { size: 14 } },
    yaxis:  { title: 'Revenue ($)',      gridcolor: '#334155', linecolor: '#334155' },
    yaxis2: { title: 'Active Customers', overlaying: 'y', side: 'right', gridcolor: '#334155', linecolor: '#334155' },
    legend: { orientation: 'h', y: 1.1 },
  }, 380);
}

/* ── 4. Channel performance ──────────────────────────────────────────────── */
export function channelPerf(divId, data = []) {
  if (!data.length) return;
  const sorted = [...data].sort((a, b) => a.avg_ensemble_clv - b.avg_ensemble_clv);
  plot(divId, [{
    type: 'bar', orientation: 'h',
    x: sorted.map(d => d.avg_ensemble_clv),
    y: sorted.map(d => d.channel),
    marker: { color: C.secondary },
    text: sorted.map(d => `$${d.avg_ensemble_clv.toFixed(0)}`),
    textposition: 'outside',
    hovertemplate: '%{y}: $%{x:.2f}<extra>Avg CLV</extra>',
  }], { title: { text: 'Avg CLV by Channel', font: { size: 14 } }, margin: { l: 120 } }, 340);
}

/* ── 5. Segment bubble chart ─────────────────────────────────────────────── */
export function segmentBubble(divId, data = []) {
  if (!data.length) return;
  const valid = data.filter(d => d.avg_recency_days != null && d.avg_predicted_clv != null);
  const traces = valid.map(d => ({
    type: 'scatter', mode: 'markers+text',
    name: d.segment_name,
    x: [d.avg_recency_days], y: [d.avg_predicted_clv],
    text: [d.segment_name.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())],
    textposition: 'top center',
    marker: {
      size: Math.max(14, Math.min(60, d.customer_count / 10)),
      color: SEG_COLORS[d.segment_name] || C.muted,
      opacity: 0.85, line: { color: 'white', width: 1 },
    },
    hovertemplate: `<b>${d.segment_name}</b><br>Customers: ${d.customer_count.toLocaleString()}<br>Avg CLV: $%{y:.2f}<br>Avg Recency: %{x:.0f} days<extra></extra>`,
  }));
  plot(divId, traces, {
    title: { text: 'Customer Segments — CLV vs Recency', font: { size: 14 } },
    xaxis: { ...BASE_LAYOUT.xaxis, title: 'Avg Recency (days)' },
    yaxis: { ...BASE_LAYOUT.yaxis, title: 'Avg Predicted CLV ($)' },
    showlegend: false,
  }, 460);
}

/* ── 6. Retention heatmap ────────────────────────────────────────────────── */
export function retentionHeatmap(divId, matrix = {}) {
  const { cohorts = [], periods = [], retention_matrix = [] } = matrix;
  if (!cohorts.length) return;
  const z = retention_matrix.map(row => row.map(v => v != null ? v * 100 : null));
  const text = z.map(row => row.map(v => v != null ? `${v.toFixed(1)}%` : ''));
  plot(divId, [{
    type: 'heatmap',
    z, text, texttemplate: '%{text}',
    x: periods.map(p => `M+${p}`),
    y: cohorts.map(c => String(c).slice(0, 7)),
    colorscale: [[0, 'rgba(255,255,255,0.03)'], [0.5, '#818CF8'], [1, '#38BDF8']],
    zmin: 0, zmax: 100,
    colorbar: { title: 'Ret %', ticksuffix: '%' },
    hoverongaps: false,
    hovertemplate: '%{y} → %{x}<br>Retention: %{z:.1f}%<extra></extra>',
  }], { title: { text: 'Cohort Retention Heatmap (%)', font: { size: 14 } } }, 500);
}

/* ── 7. Cohort revenue curves ────────────────────────────────────────────── */
export function cohortRevenue(divId, data = [], topN = 6) {
  if (!data.length) return;
  const byC = {};
  data.forEach(d => { (byC[d.cohort_month] = byC[d.cohort_month] || []).push(d); });
  const totals = Object.entries(byC).map(([k, v]) => [k, v.reduce((s, r) => s + r.total_revenue, 0)]);
  totals.sort((a, b) => b[1] - a[1]);
  const top = totals.slice(0, topN).map(([k]) => k);
  const palette = ['#4F46E5','#06B6D4','#10B981','#F59E0B','#EF4444','#8B5CF6','#EC4899','#F97316','#14B8A6','#6366F1','#84CC16','#F43F5E'];
  const traces = top.map((cohort, i) => {
    const rows = byC[cohort].sort((a, b) => a.periods_since - b.periods_since);
    let cum = 0;
    const cumRev = rows.map(r => { cum += r.total_revenue || 0; return cum; });
    return {
      type: 'scatter', mode: 'lines+markers', name: String(cohort).slice(0, 7),
      x: rows.map(r => r.periods_since), y: cumRev,
      line: { color: palette[i % palette.length], width: 2 },
      hovertemplate: `Cohort ${String(cohort).slice(0,7)}<br>Month %{x}: $%{y:,.0f}<extra></extra>`,
    };
  });
  plot(divId, traces, {
    title: { text: `Cumulative Revenue — Top ${topN} Cohorts`, font: { size: 14 } },
    xaxis: { ...BASE_LAYOUT.xaxis, title: 'Months Since Acquisition' },
    yaxis: { ...BASE_LAYOUT.yaxis, title: 'Cumulative Revenue ($)' },
  }, 400);
}

/* ── 8. CLV horizon bar ──────────────────────────────────────────────────── */
export function clvHorizon(divId, customer = {}) {
  plot(divId, [{
    type: 'bar',
    x: ['90 Days', '180 Days', '365 Days'],
    y: [customer.predicted_clv_90d || 0, customer.predicted_clv_180d || 0, customer.predicted_clv_365d || 0],
    marker: { color: [C.success, C.secondary, C.primary] },
    text: [customer.predicted_clv_90d, customer.predicted_clv_180d, customer.predicted_clv_365d]
      .map(v => `$${(v || 0).toFixed(2)}`),
    textposition: 'outside',
    hovertemplate: '%{x}: $%{y:.2f}<extra></extra>',
  }], {
    title: { text: 'CLV by Time Horizon', font: { size: 14 } },
    yaxis: { ...BASE_LAYOUT.yaxis, title: 'Predicted CLV ($)' },
  }, 300);
}

/* ── 9. P(alive) gauge ───────────────────────────────────────────────────── */
export function aliveGauge(divId, pAlive = 0) {
  const color = pAlive >= 0.7 ? C.success : pAlive >= 0.3 ? C.warning : C.danger;
  plot(divId, [{
    type: 'indicator', mode: 'gauge+number',
    value: pAlive * 100,
    number: { suffix: '%', font: { size: 28, color: C.text } },
    title: { text: 'P(Alive)', font: { color: C.text } },
    gauge: {
      axis: { range: [0, 100], tickcolor: C.text },
      bar: { color },
      bgcolor: C.card, bordercolor: C.muted,
      steps: [{ range: [0, 100], color: '#1E293B' }],
      threshold: { line: { color: C.text, width: 3 }, thickness: 0.75, value: pAlive * 100 },
    },
  }], { margin: { l: 30, r: 30, t: 40, b: 20 } }, 250);
}

/* ── 10. Model metrics radar ─────────────────────────────────────────────── */
export function modelRadar(divId, models = []) {
  if (!models.length) return;
  const cats = ['R²', '1-MAPE', '1/(MAE+1)', 'Gini', 'CV R²'];
  const palette = ['#4F46E5','#06B6D4','#10B981','#F59E0B','#EF4444'];
  const traces = models.slice(0, 5).map((m, i) => {
    const mx = m.metrics || {};
    const r2   = Math.max(0, mx.in_sample_r2   || mx.cv_r2_mean || 0);
    const mape = Math.max(0, 1 - (mx.mape_pct   || 0) / 100);
    const mae  = 1 / (1 + (mx.in_sample_mae || mx.mae || 1) / 100);
    const gini = Math.max(0, mx.gini || 0);
    const cvr2 = Math.max(0, mx.cv_r2_mean || 0);
    const vals = [r2, mape, mae, gini, cvr2];
    return {
      type: 'scatterpolar', fill: 'toself', opacity: 0.5,
      name: `${m.model_name} ${m.model_version}`,
      r: [...vals, vals[0]], theta: [...cats, cats[0]],
      line: { color: palette[i] },
    };
  });
  plot(divId, traces, {
    polar: { bgcolor: 'rgba(0,0,0,0)', radialaxis: { visible: true, range: [0, 1], gridcolor: 'rgba(255,255,255,0.08)' }, angularaxis: { gridcolor: 'rgba(255,255,255,0.08)' } },
    legend: { orientation: 'h', y: -0.15 },
  }, 380);
}
