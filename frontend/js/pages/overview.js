/** pages/overview.js — Portfolio Overview page */

import * as api    from '../api.js';
import * as charts from '../charts.js';

export async function renderOverview(root) {
  // Update topbar breadcrumb
  const bc = document.getElementById('topbar-breadcrumb');
  if (bc) bc.textContent = 'Overview';

  root.innerHTML = `
  <div class="page">

    <div class="page-header">
      <div class="page-eyebrow">Dashboard</div>
      <div class="page-title">Portfolio Overview</div>
      <div class="page-sub">Real-time Customer Lifetime Value portfolio health across all segments and channels</div>
    </div>

    <!-- KPI cards -->
    <div class="cards-row cards-5" id="kpi-row">
      <div class="stat-card accent-indigo">
        <div class="stat-icon stat-icon-indigo">👥</div>
        <div class="stat-label">Total Customers</div>
        <div class="stat-value" id="kpi-total-customers">–</div>
      </div>
      <div class="stat-card accent-sky">
        <div class="stat-icon stat-icon-sky">💎</div>
        <div class="stat-label">Avg CLV</div>
        <div class="stat-value" id="kpi-avg-clv">–</div>
      </div>
      <div class="stat-card accent-emerald">
        <div class="stat-icon stat-icon-emerald">📊</div>
        <div class="stat-label">Median CLV</div>
        <div class="stat-value" id="kpi-median-clv">–</div>
      </div>
      <div class="stat-card accent-violet" style="border-top:2px solid var(--violet)">
        <div class="stat-icon" style="background:rgba(167,139,250,0.15)">🏦</div>
        <div class="stat-label">Portfolio CLV</div>
        <div class="stat-value" id="kpi-portfolio-clv">–</div>
      </div>
      <div class="stat-card accent-amber">
        <div class="stat-icon stat-icon-amber">❤️</div>
        <div class="stat-label">Avg P(Alive)</div>
        <div class="stat-value" id="kpi-avg-p-alive">–</div>
      </div>
    </div>

    <div class="divider"></div>

    <!-- CLV Distribution + Churn donut -->
    <div class="charts-row charts-2-1">
      <div class="chart-card">
        <div class="chart-card-header">
          <div>
            <div class="chart-title">CLV Distribution</div>
            <div class="chart-subtitle">Spread of predicted lifetime value across customers</div>
          </div>
        </div>
        <div id="chart-clv-dist"></div>
      </div>
      <div class="chart-card">
        <div class="chart-card-header">
          <div>
            <div class="chart-title">Churn Risk</div>
            <div class="chart-subtitle">Customers by risk tier</div>
          </div>
        </div>
        <div id="chart-churn"></div>
        <div id="churn-caption" style="margin-top:8px;text-align:center;font-size:12px;color:var(--warning)"></div>
      </div>
    </div>

    <!-- Revenue trend controls -->
    <div class="controls-bar">
      <span class="ctrl-label" style="font-weight:600;color:var(--text)">Revenue Window</span>
      <div class="ctrl-group">
        <span class="ctrl-label">Months:</span>
        <input type="range" id="months-slider" min="6" max="36" value="24" style="width:140px">
        <span id="months-val" class="ctrl-label" style="min-width:28px;color:var(--indigo);font-weight:600">24</span>
      </div>
    </div>

    <!-- Revenue trend + Channel -->
    <div class="charts-row charts-2">
      <div class="chart-card">
        <div class="chart-card-header">
          <div>
            <div class="chart-title">Monthly Revenue Trend</div>
            <div class="chart-subtitle">Revenue & active customers over time</div>
          </div>
        </div>
        <div id="chart-trend"></div>
      </div>
      <div class="chart-card">
        <div class="chart-card-header">
          <div>
            <div class="chart-title">Avg CLV by Channel</div>
            <div class="chart-subtitle">Acquisition channel performance</div>
          </div>
        </div>
        <div id="chart-channel"></div>
      </div>
    </div>

    <div class="divider"></div>

    <!-- Top customers table -->
    <div class="table-card">
      <div class="table-toolbar">
        <div>
          <div class="table-toolbar-title">Top Customers by CLV</div>
        </div>
        <span class="badge badge-primary">Top 10</span>
      </div>
      <div class="table-wrap">
        <table id="top-table"><thead></thead><tbody></tbody></table>
      </div>
    </div>

  </div>`;

  // ── Fetch & render ─────────────────────────────────────────────────────────
  const [kpis, dist, channel, top] = await Promise.all([
    api.portfolioKPIs(),
    api.clvDistribution(25),
    api.channelPerformance(),
    api.topCustomers(10),
  ]);

  // KPI cards
  const set = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  set('kpi-total-customers', (kpis.total_customers || 0).toLocaleString());
  set('kpi-avg-clv',         `$${(kpis.avg_predicted_clv || 0).toLocaleString('en', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
  set('kpi-median-clv',      `$${(kpis.median_predicted_clv || 0).toLocaleString('en', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`);
  set('kpi-portfolio-clv',   `$${(kpis.total_portfolio_clv || 0).toLocaleString('en', { maximumFractionDigits: 0 })}`);
  set('kpi-avg-p-alive',     `${((kpis.avg_p_alive || 0) * 100).toFixed(1)}%`);

  // Charts
  charts.clvDistribution('chart-clv-dist', dist.bins || []);
  charts.churnDonut('chart-churn', kpis);

  const hi  = kpis.high_churn_count || 0;
  const tot = kpis.total_customers  || 1;
  const cap = document.getElementById('churn-caption');
  if (cap) cap.textContent = `⚠ ${hi.toLocaleString()} customers (${(hi / tot * 100).toFixed(1)}%) at high churn risk`;

  charts.channelPerf('chart-channel', channel);

  let trendData = await api.revenueTrend(24);
  charts.revenueTrend('chart-trend', trendData);

  const slider = document.getElementById('months-slider');
  const valLbl = document.getElementById('months-val');
  let debounce;
  slider?.addEventListener('input', () => {
    valLbl.textContent = slider.value;
    clearTimeout(debounce);
    debounce = setTimeout(async () => {
      trendData = await api.revenueTrend(+slider.value);
      charts.revenueTrend('chart-trend', trendData);
    }, 400);
  });

  // Top customers table
  const HEADERS = ['Customer ID', 'Segment', 'Channel', 'Ensemble CLV', 'P(Alive)', 'Churn Risk'];
  const rows    = (top || []).map(c => [
    `<span style="font-family:'Space Grotesk',sans-serif;font-weight:600">${c.external_id || '–'}</span>`,
    segBadge(c.segment),
    c.channel || '–',
    `<span style="color:var(--indigo);font-weight:600">$${(c.ensemble_clv || 0).toFixed(2)}</span>`,
    c.alive_probability != null ? `${(c.alive_probability * 100).toFixed(1)}%` : '–',
    churnBadge(c.churn_risk),
  ]);
  renderTable('top-table', HEADERS, rows);
}

// ── Helpers ───────────────────────────────────────────────────────────────────
function renderTable(id, headers, rows) {
  const tbl = document.getElementById(id);
  if (!tbl) return;
  tbl.querySelector('thead').innerHTML =
    `<tr>${headers.map(h => `<th>${h}</th>`).join('')}</tr>`;
  tbl.querySelector('tbody').innerHTML = rows.length
    ? rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')
    : `<tr class="empty-row"><td colspan="${headers.length}">No data available</td></tr>`;
}

function segBadge(text) {
  if (!text) return '–';
  return `<span class="badge badge-primary">${text.replace(/_/g, ' ')}</span>`;
}

function churnBadge(risk) {
  const cls = { low: 'badge-success', medium: 'badge-warning', high: 'badge-danger' }[risk] || 'badge-info';
  return risk ? `<span class="badge ${cls}">${risk}</span>` : '–';
}
