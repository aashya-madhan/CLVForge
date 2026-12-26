import * as api from '../api.js';
import { distribution, revenue } from '../charts.js';
import { dayLabel, heading, label, monthLabel, numeric, percentage, table, unavailable } from '../ui.js';

export async function renderOverview(root) {
  const kpis = await api.portfolioKPIs();
  root.innerHTML = `${heading('Revenue portfolio', 'Evaluate projected customer value alongside realized transaction revenue.')}
    <dl class="batch" aria-label="Scoring batch">
      <div><dt>Forecast horizon</dt><dd>${kpis.horizon_days == null ? '—' : numeric(kpis.horizon_days) + ' days'}</dd></div>
      <div><dt>Observation cutoff</dt><dd>${dayLabel(kpis.scoring_as_of)}</dd></div>
      <div><dt>Scored</dt><dd>${dayLabel(kpis.scored_at)}</dd></div>
      <div><dt>Annual discount</dt><dd>${percentage(kpis.annual_discount_rate)}</dd></div>
    </dl>
    <dl class="metrics" aria-label="Latest forecast">
      <div><dt>Total forecast revenue CLV</dt><dd>${numeric(kpis.total_portfolio_clv)}</dd></div>
      <div><dt>Mean CLV</dt><dd>${numeric(kpis.avg_predicted_clv)}</dd></div>
      <div><dt>Median CLV</dt><dd>${numeric(kpis.median_predicted_clv)}</dd></div>
      <div><dt>Scored customers</dt><dd>${numeric(kpis.total_customers)}</dd></div>
    </dl>
    <div class="stack">
      <div class="grid">
        <figure class="panel"><div class="panel-header"><h2>Forecast value distribution</h2>
          <p>Mean discounted CLV across ranked customer groups.</p></div>
          <div id="distribution" role="img" aria-label="Mean forecast CLV by ranked bucket" class="chart"></div>
          <figcaption>Each bucket contains approximately the same number of customers. Ties can span adjacent buckets.</figcaption>
          <div id="distribution-table" class="panel-body"></div>
        </figure>
        <figure class="panel"><div class="panel-header"><h2>Realized revenue</h2>
          <p>Monthly transaction totals · latest 24 months in the dataset.</p></div>
          <div id="revenue" role="img" aria-label="Monthly realized revenue" class="chart"></div>
          <figcaption>Values use synthetic revenue units throughout. The source has no currency code.</figcaption>
          <div id="revenue-table" class="panel-body"></div>
        </figure>
      </div>
      <section class="panel"><div class="panel-header"><h2>Highest forecast CLV</h2>
        <p>Latest scoring batch · <a href="#customers">Open customer explorer</a></p></div><div id="portfolio-customers"></div>
      </section>
    </div>`;

  await Promise.all([
    loadPanel(root.querySelector('#distribution'), async node => {
      const { bins } = await api.clvDistribution(20);
      const data = table([['Bucket', 'number'], ['Minimum', 'number'], ['Maximum', 'number'], ['Mean', 'number'], ['Customers', 'number']],
        bins.map(bin => [bin.bucket, ...[bin.clv_min, bin.clv_max, bin.clv_mean, bin.customer_count].map(numeric)]), 'Forecast value buckets');
      root.querySelector('#distribution-table').innerHTML = `<details><summary>View bucket values</summary>${data}</details>`;
      await distribution(node, bins);
    }),
    loadPanel(root.querySelector('#revenue'), async node => {
      const rows = await api.revenueTrend();
      const data = table([['Month'], ['Realized revenue', 'number']],
        rows.map(row => [monthLabel(row.month), numeric(row.total_revenue)]), 'Monthly realized revenue');
      root.querySelector('#revenue-table').innerHTML = `<details><summary>View monthly values</summary>${data}</details>`;
      await revenue(node, rows);
    }),
    loadPanel(root.querySelector('#portfolio-customers'), async node => {
      const customers = await api.topCustomers(8);
      node.innerHTML = table([['Customer'], ['Segment'], ['Forecast CLV', 'number'], ['P(alive)', 'number']],
        customers.map(customer => [
          `<a href="#customers?search=${encodeURIComponent(customer.external_id)}">${label(customer.external_id)}</a>`,
          label(customer.segment), numeric(customer.predicted_clv), percentage(customer.alive_probability),
        ]), 'Highest forecast CLV', 'This batch has no customer forecasts.');
    }),
  ]);
}

async function loadPanel(node, load) {
  node.innerHTML = '<p class="state" role="status">Loading values…</p>';
  try {
    await load(node);
  } catch {
    unavailable(node, 'These values are unavailable.', () => loadPanel(node, load));
  }
}
