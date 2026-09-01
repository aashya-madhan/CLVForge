/** pages/cohort.js — Cohort Analysis page */

import * as api    from '../api.js';
import * as charts from '../charts.js';

export async function renderCohorts(root) {
  const bc = document.getElementById('topbar-breadcrumb');
  if (bc) bc.textContent = 'Cohort Analysis';

  root.innerHTML = `
  <div class="page">

    <div class="page-header">
      <div class="page-eyebrow">Analytics</div>
      <div class="page-title">Cohort Analysis</div>
      <div class="page-sub">Track retention, revenue, and lifetime value by acquisition cohort over time</div>
    </div>

    <!-- Retention stats -->
    <div class="cards-row cards-3">
      <div class="stat-card accent-indigo">
        <div class="stat-label">Avg M+1 Retention</div>
        <div class="stat-value" id="ret-m1">–</div>
        <div class="stat-delta delta-neu">Month 1 after acquisition</div>
      </div>
      <div class="stat-card accent-sky">
        <div class="stat-label">Avg M+3 Retention</div>
        <div class="stat-value" id="ret-m3">–</div>
        <div class="stat-delta delta-neu">3 months after acquisition</div>
      </div>
      <div class="stat-card accent-emerald">
        <div class="stat-label">Avg M+12 Retention</div>
        <div class="stat-value" id="ret-m12">–</div>
        <div class="stat-delta delta-neu">12 months after acquisition</div>
      </div>
    </div>

    <div class="divider"></div>

    <!-- Controls -->
    <div class="controls-bar">
      <span class="ctrl-label" style="font-weight:600;color:var(--text)">Heatmap Controls</span>
      <div class="ctrl-group">
        <span class="ctrl-label">Max periods:</span>
        <input type="range" id="periods-slider" min="3" max="24" value="12" style="width:120px">
        <span id="periods-val" class="ctrl-label" style="min-width:28px;color:var(--indigo);font-weight:600">12</span>
      </div>
      <div class="ctrl-group">
        <span class="ctrl-label">Max cohorts:</span>
        <input type="range" id="cohorts-slider" min="6" max="36" value="18" style="width:120px">
        <span id="cohorts-val" class="ctrl-label" style="min-width:28px;color:var(--indigo);font-weight:600">18</span>
      </div>
    </div>

    <!-- Retention heatmap -->
    <div class="chart-card">
      <div class="chart-card-header">
        <div>
          <div class="chart-title">Retention Heatmap</div>
          <div class="chart-subtitle">Percentage of cohort still active by month</div>
        </div>
      </div>
      <div id="chart-heatmap"></div>
    </div>

    <div class="divider"></div>

    <!-- Revenue controls -->
    <div class="controls-bar">
      <span class="ctrl-label" style="font-weight:600;color:var(--text)">Revenue Curves</span>
      <div class="ctrl-group">
        <span class="ctrl-label">Top N cohorts:</span>
        <input type="range" id="topn-slider" min="3" max="12" value="6" style="width:120px">
        <span id="topn-val" class="ctrl-label" style="min-width:28px;color:var(--indigo);font-weight:600">6</span>
      </div>
    </div>

    <div class="chart-card">
      <div class="chart-card-header">
        <div>
          <div class="chart-title">Cumulative Revenue by Cohort</div>
          <div class="chart-subtitle">Revenue growth trajectory since acquisition month</div>
        </div>
      </div>
      <div id="chart-revenue"></div>
    </div>

    <!-- Raw data toggle -->
    <div style="display:flex;align-items:center;gap:12px;margin-bottom:14px">
      <div class="section-title" style="margin-bottom:0">Raw Cohort Metrics</div>
      <button class="btn btn-secondary btn-sm" id="toggle-raw">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" id="toggle-icon"><polyline points="6 9 12 15 18 9"/></svg>
        Show table
      </button>
    </div>
    <div id="raw-table-wrap" style="display:none">
      <div class="table-card">
        <div class="table-wrap">
          <table id="raw-table"><thead></thead><tbody></tbody></table>
        </div>
      </div>
    </div>

  </div>`;

  let maxPeriods  = 12;
  let cohortLimit = 18;
  let topN        = 6;
  let cohortData  = [];

  async function loadHeatmap() {
    const matrixData = await api.retentionMatrix(maxPeriods, cohortLimit);
    charts.retentionHeatmap('chart-heatmap', matrixData);
    const ret = matrixData.retention_matrix || [];
    [1, 3, 12].forEach((p, i) => {
      const vals = ret.map(row => row[p]).filter(v => v != null);
      const id   = ['ret-m1', 'ret-m3', 'ret-m12'][i];
      document.getElementById(id).textContent =
        vals.length ? `${(vals.reduce((a, b) => a + b, 0) / vals.length * 100).toFixed(1)}%` : '–';
    });
  }

  async function loadRevenue() {
    cohortData = await api.cohortMetrics(maxPeriods);
    charts.cohortRevenue('chart-revenue', cohortData, topN);
    renderRawTable(cohortData);
  }

  function renderRawTable(data) {
    const tbl = document.getElementById('raw-table');
    if (!tbl || !data.length) return;
    const cols = Object.keys(data[0]);
    tbl.querySelector('thead').innerHTML = `<tr>${cols.map(c => `<th>${c}</th>`).join('')}</tr>`;
    tbl.querySelector('tbody').innerHTML = data.map(row =>
      `<tr>${cols.map(c => `<td>${row[c] ?? '–'}</td>`).join('')}</tr>`
    ).join('');
  }

  await Promise.all([loadHeatmap(), loadRevenue()]);

  function addSlider(id, valId, cb) {
    const slider = document.getElementById(id);
    const lbl    = document.getElementById(valId);
    let t;
    slider?.addEventListener('input', () => {
      lbl.textContent = slider.value;
      clearTimeout(t);
      t = setTimeout(() => cb(+slider.value), 400);
    });
  }

  addSlider('periods-slider', 'periods-val', v => { maxPeriods  = v; loadHeatmap(); loadRevenue(); });
  addSlider('cohorts-slider', 'cohorts-val', v => { cohortLimit = v; loadHeatmap(); });
  addSlider('topn-slider',    'topn-val',    v => { topN = v; charts.cohortRevenue('chart-revenue', cohortData, topN); });

  const toggleBtn = document.getElementById('toggle-raw');
  const rawWrap   = document.getElementById('raw-table-wrap');
  toggleBtn?.addEventListener('click', () => {
    const visible = rawWrap.style.display !== 'none';
    rawWrap.style.display = visible ? 'none' : 'block';
    toggleBtn.innerHTML = visible
      ? `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg> Show table`
      : `<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="18 15 12 9 6 15"/></svg> Hide table`;
  });
}
