/** pages/customers.js — Customer Explorer page */

import * as api    from '../api.js';
import * as charts from '../charts.js';

export async function renderCustomers(root) {
  const bc = document.getElementById('topbar-breadcrumb');
  if (bc) bc.textContent = 'Customer Explorer';

  const segments = await api.segmentSummary().catch(() => []);

  root.innerHTML = `
  <div class="page">

    <div class="page-header">
      <div class="page-eyebrow">Customers</div>
      <div class="page-title">Customer Explorer</div>
      <div class="page-sub">Browse, filter, and analyse individual customer CLV predictions and behaviour</div>
    </div>

    <!-- Filters -->
    <div class="controls-bar">
      <span class="ctrl-label" style="font-weight:600;color:var(--text)">Filters</span>
      <div class="ctrl-group">
        <span class="ctrl-label">Segment:</span>
        <select id="seg-filter">
          <option value="">All segments</option>
          ${segments.map(s => `<option value="${s.segment_name}">${s.segment_name.replace(/_/g, ' ')}</option>`).join('')}
        </select>
      </div>
      <div class="ctrl-group">
        <span class="ctrl-label">Churn Risk:</span>
        <select id="churn-filter">
          <option value="">All</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
        </select>
      </div>
      <div class="ctrl-group">
        <span class="ctrl-label">Rows:</span>
        <select id="page-size">
          <option value="25">25</option>
          <option value="50" selected>50</option>
          <option value="100">100</option>
          <option value="200">200</option>
        </select>
      </div>
      <button class="btn btn-primary btn-sm" id="apply-btn">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/></svg>
        Apply
      </button>
    </div>

    <!-- Customers table -->
    <div class="table-card">
      <div class="table-toolbar">
        <div class="table-toolbar-title">Customers</div>
        <span id="table-info" class="badge badge-info" style="font-weight:500"></span>
        <div class="ctrl-group" style="margin-left:auto;gap:6px">
          <button class="btn btn-secondary btn-sm" id="prev-btn">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>
            Prev
          </button>
          <span id="page-display" class="ctrl-label" style="min-width:80px;text-align:center;background:var(--surface-2);padding:4px 10px;border-radius:var(--radius-xs);font-size:12px">Page 1</span>
          <button class="btn btn-secondary btn-sm" id="next-btn">
            Next
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>
          </button>
        </div>
      </div>
      <div class="table-wrap">
        <table id="cust-table">
          <thead></thead>
          <tbody><tr class="empty-row"><td colspan="9">Loading customers…</td></tr></tbody>
        </table>
      </div>
    </div>

    <!-- Lookup -->
    <div class="controls-bar" style="gap:10px">
      <span class="ctrl-label" style="font-weight:600;color:var(--text)">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:middle;margin-right:4px"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
        Look up customer
      </span>
      <input type="text" id="lookup-input" placeholder="customer_id or external_id…" style="width:260px">
      <button class="btn btn-secondary btn-sm" id="lookup-btn">Look Up</button>
    </div>

    <!-- Customer detail -->
    <div id="detail-section" style="display:none">
      <div class="detail-card">
        <div class="detail-header">
          <div>
            <div style="font-size:11px;color:var(--text-2);margin-bottom:3px;text-transform:uppercase;letter-spacing:0.5px;font-weight:600">Customer Profile</div>
            <div class="detail-title" id="detail-id">–</div>
          </div>
          <span id="detail-churn"></span>
        </div>

        <div class="cards-row cards-4" style="margin-bottom:20px">
          <div class="stat-card">
            <div class="stat-label">Segment</div>
            <div class="stat-value" style="font-size:16px" id="d-segment">–</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Channel</div>
            <div class="stat-value" style="font-size:16px" id="d-channel">–</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Cohort</div>
            <div class="stat-value" style="font-size:16px" id="d-cohort">–</div>
          </div>
          <div class="stat-card accent-indigo">
            <div class="stat-label">Ensemble CLV</div>
            <div class="stat-value" id="d-clv">–</div>
          </div>
        </div>

        <div class="charts-row charts-1-2">
          <div class="chart-card" style="margin-bottom:0">
            <div class="chart-title">P(Alive)</div>
            <div id="chart-gauge"></div>
          </div>
          <div class="chart-card" style="margin-bottom:0">
            <div class="chart-title">CLV by Time Horizon</div>
            <div id="chart-horizon"></div>
          </div>
        </div>
      </div>
    </div>

  </div>`;

  let page = 1, pageSize = 50, segment = '', churnRisk = '', totalPages = 1;
  let currentItems = [];

  async function loadTable() {
    const data   = await api.listCustomers(page, pageSize, segment || undefined, churnRisk || undefined);
    currentItems = data.items || [];
    totalPages   = data.pages || 1;

    document.getElementById('table-info').textContent =
      `${currentItems.length} of ${(data.total || 0).toLocaleString()} customers`;
    document.getElementById('page-display').textContent = `Page ${page} / ${totalPages}`;

    const COLS    = ['external_id', 'cohort_month', 'channel_name', 'segment_name',
                     'predicted_clv', 'predicted_clv_365d', 'ensemble_clv', 'alive_probability', 'churn_risk'];
    const HEADERS = ['Customer ID', 'Cohort', 'Channel', 'Segment', 'Pred CLV', '365d CLV', 'Ensemble CLV', 'P(Alive)', 'Churn'];
    const tbl = document.getElementById('cust-table');

    tbl.querySelector('thead').innerHTML = `<tr>${HEADERS.map(h => `<th>${h}</th>`).join('')}</tr>`;
    tbl.querySelector('tbody').innerHTML = currentItems.length
      ? currentItems.map((c, i) => `<tr data-idx="${i}" style="cursor:pointer">
          ${COLS.map(col => {
            let v = c[col] ?? '–';
            if (['predicted_clv', 'predicted_clv_365d', 'ensemble_clv'].includes(col) && typeof v === 'number')
              v = `<span style="color:var(--indigo);font-weight:600">$${v.toFixed(2)}</span>`;
            if (col === 'alive_probability' && typeof v === 'number')
              v = `<span style="font-weight:600">${(v * 100).toFixed(1)}%</span>`;
            if (col === 'cohort_month' && v !== '–') v = String(v).slice(0, 7);
            if (col === 'external_id')
              v = `<span style="font-family:'Space Grotesk',sans-serif;font-weight:600">${v}</span>`;
            if (col === 'churn_risk' && v !== '–')
              v = `<span class="badge ${{ low: 'badge-success', medium: 'badge-warning', high: 'badge-danger' }[v] || 'badge-info'}">${v}</span>`;
            if (col === 'segment_name' && v !== '–')
              v = `<span class="badge badge-primary">${String(v).replace(/_/g, ' ')}</span>`;
            return `<td>${v}</td>`;
          }).join('')}
        </tr>`).join('')
      : `<tr class="empty-row"><td colspan="${COLS.length}">No customers match the current filters</td></tr>`;

    tbl.querySelectorAll('tbody tr[data-idx]').forEach(row => {
      row.addEventListener('click', () => {
        tbl.querySelectorAll('tbody tr').forEach(r => r.classList.remove('selected'));
        row.classList.add('selected');
        showDetail(currentItems[+row.dataset.idx]);
      });
    });
  }

  async function showDetail(c) {
    let customer = c;
    if (c.customer_id) {
      customer = await api.getCustomer(String(c.customer_id)).catch(() => c);
    }

    document.getElementById('detail-section').style.display = 'block';
    document.getElementById('detail-id').textContent = customer.external_id || customer.customer_id || '–';

    const riskEl  = document.getElementById('detail-churn');
    const riskCls = { low: 'badge-success', medium: 'badge-warning', high: 'badge-danger' }[customer.churn_risk] || 'badge-info';
    riskEl.innerHTML = customer.churn_risk
      ? `<span class="badge ${riskCls}" style="font-size:13px;padding:5px 14px">Churn: ${customer.churn_risk}</span>` : '';

    document.getElementById('d-segment').textContent = (customer.segment_name || '–').replace(/_/g, ' ');
    document.getElementById('d-channel').textContent = customer.channel_name  || '–';
    document.getElementById('d-cohort').textContent  = String(customer.cohort_month || '–').slice(0, 7);
    document.getElementById('d-clv').textContent     = customer.ensemble_clv != null
      ? `$${customer.ensemble_clv.toFixed(2)}` : '–';

    charts.aliveGauge('chart-gauge', customer.alive_probability || 0);
    charts.clvHorizon('chart-horizon', customer);
    document.getElementById('detail-section').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  await loadTable();

  document.getElementById('apply-btn')?.addEventListener('click', () => {
    page      = 1;
    segment   = document.getElementById('seg-filter').value;
    churnRisk = document.getElementById('churn-filter').value;
    pageSize  = +document.getElementById('page-size').value;
    loadTable();
  });

  document.getElementById('prev-btn')?.addEventListener('click', () => { if (page > 1) { page--; loadTable(); } });
  document.getElementById('next-btn')?.addEventListener('click', () => { if (page < totalPages) { page++; loadTable(); } });

  document.getElementById('lookup-btn')?.addEventListener('click', async () => {
    const id = document.getElementById('lookup-input').value.trim();
    if (!id) return;
    const c = await api.getCustomer(id).catch(() => null);
    if (c) showDetail(c);
    else alert(`Customer "${id}" not found.`);
  });

  document.getElementById('lookup-input')?.addEventListener('keydown', e => {
    if (e.key === 'Enter') document.getElementById('lookup-btn').click();
  });
}
