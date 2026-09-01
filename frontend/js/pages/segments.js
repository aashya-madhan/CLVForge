/** pages/segments.js — Customer Segments page */

import * as api    from '../api.js';
import * as charts from '../charts.js';

const DESCRIPTIONS = {
  champions:            'Bought recently, buy often, and spend the most.',
  loyal_customers:      'Buy regularly and respond well to promotions.',
  potential_loyalists:  'Recent customers with average frequency — ripe for conversion.',
  new_customers:        'Bought recently but not yet often.',
  promising:            'Recent shoppers who haven\'t spent much yet.',
  needs_attention:      'Above-average metrics but have been inactive recently.',
  about_to_sleep:       'Below-average recency, frequency, and monetary value.',
  at_risk:              'Bought often and spent big, but it was a long time ago.',
  cannot_lose_them:     'Made the biggest purchases — but haven\'t returned.',
  hibernating:          'Last purchase was long ago with low spend.',
  lost:                 'Lowest recency, frequency, and monetary scores.',
};

const ACTIONS = {
  champions:            'Reward their loyalty. Offer early access and referral programmes.',
  loyal_customers:      'Upsell higher-value products. Ask for reviews and testimonials.',
  potential_loyalists:  'Offer membership or subscription to lock in buying habit.',
  new_customers:        'Onboarding email series. Guide them to your best products.',
  promising:            'Show popular products. Small discount on their second order.',
  needs_attention:      'Re-engagement email. Time-limited win-back offer.',
  about_to_sleep:       'Send a personalised reminder with a limited-time offer.',
  at_risk:              'High-value win-back campaign. Direct outreach if possible.',
  cannot_lose_them:     'Immediate personalised contact. Premium win-back package.',
  hibernating:          'Low-cost email nudge. Highlight new arrivals.',
  lost:                 'Remove from active marketing. Low-cost reactivation only.',
};

const SEG_ACCENT = {
  champions: 'var(--indigo)', loyal_customers: 'var(--sky)',
  potential_loyalists: 'var(--emerald)', new_customers: '#84CC16',
  promising: 'var(--amber)', needs_attention: '#FB923C',
  about_to_sleep: '#F97316', at_risk: 'var(--danger)',
  cannot_lose_them: '#DC2626', hibernating: 'var(--text-3)', lost: '#4B5563',
};

function fmt(n, prefix = '', suffix = '') {
  if (n == null) return '–';
  const opts = prefix === '$'
    ? { minimumFractionDigits: 2, maximumFractionDigits: 2 }
    : { maximumFractionDigits: 1 };
  return `${prefix}${Number(n).toLocaleString('en', opts)}${suffix}`;
}

function titleCase(s) {
  return s.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

export async function renderSegments(root) {
  const bc = document.getElementById('topbar-breadcrumb');
  if (bc) bc.textContent = 'Segments';

  const segments = await api.segmentSummary();

  if (!segments || !segments.length) {
    root.innerHTML = `
    <div class="page">
      <div class="page-header">
        <div class="page-eyebrow">Customers</div>
        <div class="page-title">Segments</div>
      </div>
      <div class="empty-state">
        <div class="empty-state-icon">🎯</div>
        <div class="empty-state-title">No segment data yet</div>
        <div class="empty-state-sub">Run the pipeline to compute RFM scores and generate customer segments.</div>
        <a href="#pipeline" class="btn btn-primary" style="margin-top:8px">Go to Pipeline</a>
      </div>
    </div>`;
    return;
  }

  root.innerHTML = `
  <div class="page">

    <div class="page-header">
      <div class="page-eyebrow">Customers</div>
      <div class="page-title">Customer Segments</div>
      <div class="page-sub">RFM-based segmentation — 11 tiers scored on Recency, Frequency, and Monetary value</div>
    </div>

    <!-- Top-4 stat cards -->
    <div class="cards-row cards-4" id="top-seg-cards"></div>

    <div class="divider"></div>

    <!-- Bubble chart -->
    <div class="chart-card">
      <div class="chart-card-header">
        <div>
          <div class="chart-title">Segment Map</div>
          <div class="chart-subtitle">CLV vs Recency — bubble size proportional to customer count</div>
        </div>
      </div>
      <div id="chart-bubble"></div>
    </div>

    <div class="divider"></div>

    <!-- Detail + table -->
    <div class="charts-row charts-1-2" style="align-items:start">

      <!-- Left: selector + detail -->
      <div>
        <div class="section-title">Segment Detail</div>
        <select id="seg-select" style="width:100%;margin-bottom:14px">
          ${segments.map(s => `<option value="${s.segment_name}">${titleCase(s.segment_name)}</option>`).join('')}
        </select>

        <div id="seg-color-bar" style="height:3px;border-radius:2px;margin-bottom:16px;background:var(--gradient);transition:background 0.3s"></div>

        <p id="seg-desc" style="font-size:13px;color:var(--text-2);line-height:1.7;margin-bottom:16px;font-style:italic"></p>

        <div class="cards-row cards-2" id="seg-detail-cards" style="margin-bottom:0"></div>

        <div class="action-box" style="margin-top:14px">
          <div class="action-box-title">💡 Recommended Action</div>
          <div class="action-box-text" id="seg-action"></div>
        </div>
      </div>

      <!-- Right: full segments table -->
      <div>
        <div class="section-title">All Segments</div>
        <div class="table-card">
          <div class="table-wrap">
            <table id="seg-table">
              <thead>
                <tr>
                  <th>Segment</th>
                  <th>Customers</th>
                  <th>Avg CLV</th>
                  <th>Avg Recency</th>
                  <th>Avg Freq</th>
                  <th>Avg Spend / Tx</th>
                </tr>
              </thead>
              <tbody></tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

  </div>`;

  // Top-4 cards
  const top4 = [...segments].sort((a, b) => (b.customer_count || 0) - (a.customer_count || 0)).slice(0, 4);
  document.getElementById('top-seg-cards').innerHTML = top4.map(s => {
    const color = SEG_ACCENT[s.segment_name] || 'var(--indigo)';
    return `
    <div class="stat-card" style="border-top:2px solid ${color}">
      <div class="stat-label">${titleCase(s.segment_name)}</div>
      <div class="stat-value">${(s.customer_count || 0).toLocaleString()}</div>
      <div class="stat-delta delta-neu">Avg CLV: ${fmt(s.avg_predicted_clv, '$')}</div>
    </div>`;
  }).join('');

  // Bubble chart
  charts.segmentBubble('chart-bubble', segments);

  // All-segments table
  const tbody = document.querySelector('#seg-table tbody');
  tbody.innerHTML = segments.map(s => `
    <tr>
      <td>
        <span style="display:inline-flex;align-items:center;gap:7px">
          <span style="width:8px;height:8px;border-radius:50%;background:${SEG_ACCENT[s.segment_name] || 'var(--indigo)'};flex-shrink:0;display:inline-block"></span>
          <span class="badge badge-primary">${titleCase(s.segment_name)}</span>
        </span>
      </td>
      <td><span style="font-family:'Space Grotesk',sans-serif;font-weight:600">${(s.customer_count || 0).toLocaleString()}</span></td>
      <td><span style="color:var(--indigo);font-weight:600">${fmt(s.avg_predicted_clv, '$')}</span></td>
      <td>${fmt(s.avg_recency_days, '', 'd')}</td>
      <td>${fmt(s.avg_frequency, '', '×')}</td>
      <td>${fmt(s.avg_monetary_value, '$')}</td>
    </tr>`).join('');

  // Segment detail
  function renderDetail(segName) {
    const s = segments.find(x => x.segment_name === segName);
    if (!s) return;
    const color = SEG_ACCENT[segName] || 'var(--indigo)';

    document.getElementById('seg-color-bar').style.background = color;
    document.getElementById('seg-desc').textContent   = DESCRIPTIONS[segName] || '';
    document.getElementById('seg-action').textContent = ACTIONS[segName]      || 'Review manually.';
    document.getElementById('seg-detail-cards').innerHTML = `
      <div class="stat-card">
        <div class="stat-label">Customers</div>
        <div class="stat-value">${(s.customer_count || 0).toLocaleString()}</div>
      </div>
      <div class="stat-card" style="border-top:2px solid ${color}">
        <div class="stat-label">Avg CLV</div>
        <div class="stat-value">${fmt(s.avg_predicted_clv, '$')}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Avg Recency</div>
        <div class="stat-value">${fmt(s.avg_recency_days, '', 'd')}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Avg Frequency</div>
        <div class="stat-value">${fmt(s.avg_frequency, '', '×')}</div>
      </div>`;
  }

  const select = document.getElementById('seg-select');
  renderDetail(select.value);
  select.addEventListener('change', () => renderDetail(select.value));
}
