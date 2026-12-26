import { monthLabel, numeric } from './ui.js';

import { escapeHTML } from './dom.js';

const blue = '#426B91';
const slate = '#A6B2BC';
const baseline = {
  paper_bgcolor: '#fff', plot_bgcolor: '#fff', font: { family: 'Segoe UI, system-ui, sans-serif', color: '#303B46', size: 12 },
  margin: { l: 57, r: 16, t: 12, b: 46 }, showlegend: false,
  xaxis: { fixedrange: true, automargin: true, gridcolor: '#edf0f1' },
  yaxis: { fixedrange: true, automargin: true, gridcolor: '#edf0f1', rangemode: 'tozero' },
};

async function plot(node, traces, layout, empty = 'No chart data are available.') {
  if (!traces.length || !globalThis.Plotly) {
    if (node.classList.contains("js-plotly-plot")) globalThis.Plotly.purge(node);
    const state = document.createElement('p');
    state.className = 'state';
    state.textContent = traces.length ? 'The chart library could not load. Values are available in the table.' : empty;
    node.replaceChildren(state);
    return;
  }
  const isRendered = node.classList.contains("js-plotly-plot");
  if (!isRendered) node.replaceChildren();
  const draw = isRendered ? globalThis.Plotly.react : globalThis.Plotly.newPlot;
  await draw(node, traces, {
    ...baseline, ...layout,
    xaxis: { ...baseline.xaxis, ...layout.xaxis },
    yaxis: { ...baseline.yaxis, ...layout.yaxis },
  }, { responsive: true, displayModeBar: false, scrollZoom: false });
}

export function distribution(node, bins) {
  return plot(node, bins.length ? [{
    type: 'bar', x: bins.map(bin => bin.bucket), y: bins.map(bin => bin.clv_mean),
    customdata: bins.map(bin => [bin.customer_count, bin.clv_min, bin.clv_max]),
    marker: { color: bins.map(bin => bin.bucket === bins.at(-1).bucket ? blue : slate) },
    hovertemplate: 'Bucket %{x}<br>Mean: %{y:,.2f}<br>Range: %{customdata[1]:,.2f}–%{customdata[2]:,.2f}<br>Customers: %{customdata[0]}<extra></extra>',
  }] : [], {
    height: 285, bargap: .17,
    xaxis: { title: { text: 'Ranked buckets · lowest to highest' }, tickmode: 'linear', dtick: bins.length > 12 ? 4 : 1 },
    yaxis: { title: { text: 'Mean forecast CLV' } },
  });
}

export function revenue(node, rows) {
  const dates = rows.map(row => row.month);
  const amounts = new Map(rows.map(row => [row.month, row.total_revenue]));
  const months = [];
  if (dates.length) {
    const period = new Date(dates[0]);
    const end = new Date(dates.at(-1));
    while (period <= end) {
      months.push(period.toISOString().slice(0, 10));
      period.setUTCMonth(period.getUTCMonth() + 1);
    }
  }
  return plot(node, rows.length ? [{
    type: 'scatter', mode: 'lines+markers', connectgaps: false,
    x: months, y: months.map(value => amounts.get(value) ?? null),
    marker: { color: blue, size: 5 }, line: { color: blue, width: 2 },
    hovertemplate: '%{x|%b %Y}<br>%{y:,.2f} revenue units<extra></extra>',
  }] : [], {
    height: 285,
    xaxis: { type: 'date', tickformat: '%b %y', nticks: 5 },
    yaxis: { title: { text: 'Realized revenue' } },
  });
}

export function heatmap(node, data, measure) {
  const retention = measure === 'retention';
  const values = retention ? data.retention_matrix : data.revenue_matrix;
  return plot(node, values.some(row => row.some(Number.isFinite)) ? [{
    type: 'heatmap', x: data.periods, y: data.cohorts.map(monthLabel), z: values,
    colorscale: [[0, '#e5edf3'], [.55, '#7293af'], [1, '#315779']],
    zmin: 0, ...(retention ? { zmax: 1 } : {}),
    colorbar: { thickness: 12, ...(retention ? { tickformat: '.0%' } : {}) },
    xgap: 2, ygap: 2, hoverongaps: false,
    hovertemplate: `%{y} · Month %{x}<br>${retention ? 'Retention: %{z:.1%}' : 'Revenue: %{z:,.2f}'}<extra></extra>`,
  }] : [], {
    height: 380, margin: { l: 75, r: 15, t: 10, b: 49 },
    xaxis: { title: { text: 'Months since first purchase' }, dtick: data.periods.length > 10 ? 2 : 1 },
    yaxis: { type: 'category', autorange: 'reversed', showgrid: false },
  });
}

export function segmentBars(node, rows) {
  const ordered = [...rows].sort((a, b) => a.customer_count - b.customer_count);
  return plot(node, ordered.length ? [{
    type: 'bar', orientation: 'h', y: ordered.map(row => escapeHTML(row.segment_name.replaceAll('_', ' '))),
    x: ordered.map(row => row.customer_count), marker: { color: blue },
    text: ordered.map(row => numeric(row.customer_count)), textposition: 'auto',
    hovertemplate: '%{y}<br>%{x:,} scored customers<extra></extra>',
  }] : [], { height: 310, margin: { l: 124, r: 16, t: 8, b: 40 },
    xaxis: { title: { text: 'Scored customers' } } });
}
