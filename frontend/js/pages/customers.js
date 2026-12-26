import * as api from '../api.js';
import { escapeHTML as escape } from '../dom.js';
import { dayLabel, heading, label, monthLabel, numeric, percentage, table, unavailable } from '../ui.js';

export async function renderCustomers(root, query) {
  const segments = await api.segmentSummary();
  root.innerHTML = `${heading('Customer explorer', 'Filter the latest scoring batch and inspect the inputs behind an individual forecast.')}
    <form class="filters" id="customers-filter">
      <label>Customer ID<input name="search" type="search" maxlength="40" placeholder="Search CID…" value="${escape(query.get('search') ?? '')}"></label>
      <label>Segment<select name="segment"><option value="">All segments</option>${segments.map(segment =>
        `<option value="${escape(segment.segment_name)}">${label(segment.segment_name)}</option>`).join('')}</select></label>
      <label>Churn risk<select name="churn_risk"><option value="">All levels</option>
        <option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></select></label>
      <label>Sort by<select name="sort"><option value="clv_desc">Highest CLV</option>
        <option value="clv_asc">Lowest CLV</option><option value="alive_desc">Highest P(alive)</option></select></label>
      <button class="primary" type="submit">Apply filters</button><button type="reset">Clear</button>
    </form>
    <div class="stack"><section class="panel" aria-labelledby="customer-results">
      <div class="panel-header"><h2 id="customer-results">Scored customers</h2>
        <p>P(alive) is a model estimate of continued purchasing activity. Churn risk groups this estimate.</p></div>
      <div id="customer-table"></div>
    </section>
    <section class="panel detail" id="customer-detail" hidden></section></div>`;

  const form = root.querySelector('form');
  const listing = root.querySelector('#customer-table');
  const detail = root.querySelector('#customer-detail');
  let request = 0;
  let detailRequest = 0;

  const load = async (page, moveFocus = false) => {
    const active = ++request;
    if (moveFocus) {
      ++detailRequest;
      detail.hidden = true;
    }
    listing.innerHTML = '<p class="state" role="status">Loading customers…</p>';
    const filters = Object.fromEntries(new FormData(form));
    filters.search = filters.search.trim();
    try {
      const result = await api.listCustomers(page, filters);
      if (active !== request) return;
      listing.innerHTML = table(
        [['Customer'], ['Segment'], ['Cohort'], ['Forecast CLV', 'number'], ['P(alive)', 'number'], ['Churn risk']],
        result.items.map((customer, i) => [
          `<button type="button" data-index="${i}">${label(customer.external_id)}</button>`,
          label(customer.segment_name), monthLabel(customer.cohort_month), numeric(customer.predicted_clv),
          percentage(customer.alive_probability), label(customer.churn_risk),
        ]), 'Scored customers', 'No customers match the selected filters.');
      listing.insertAdjacentHTML('beforeend', `<div class="pagination">
        <p aria-live="polite">${numeric(result.total)} customers · Page ${numeric(page)} of ${numeric(result.pages)}</p>
        <button type="button" data-prev ${page <= 1 ? 'disabled' : ''}>Previous</button>
        <button type="button" data-next ${page >= result.pages ? 'disabled' : ''}>Next</button></div>`);
      listing.querySelector('[data-prev]').onclick = () => load(page - 1, true);
      listing.querySelector('[data-next]').onclick = () => load(page + 1, true);
      listing.querySelectorAll('[data-index]').forEach(button => {
        button.onclick = () => openDetail(result.items[Number(button.dataset.index)], button);
      });
      if (moveFocus) root.querySelector('h2').focus();
    } catch {
      if (active === request) unavailable(listing, 'Customer results are unavailable.', () => load(page));
    }
  };

  async function openDetail(customer, opener) {
    const active = ++detailRequest;
    detail.hidden = false;
    detail.innerHTML = '<p class="state" role="status">Loading customer detail…</p>';
    const [forecast, rfm] = await Promise.allSettled([
      api.getCustomer(customer.customer_id), api.getCustomerRFM(customer.customer_id),
    ]);
    if (active !== detailRequest || !root.isConnected) return;
    if (forecast.status === 'rejected') {
      unavailable(detail, 'The customer detail could not load.', () => openDetail(customer, opener));
      return;
    }
    const profile = forecast.value;
    const features = rfm.status === 'fulfilled' ? rfm.value : null;
    const entries = [
      ['Primary forecast CLV', numeric(profile.predicted_clv)],
      ['90-day forecast', numeric(profile.predicted_clv_90d)],
      ['180-day forecast', numeric(profile.predicted_clv_180d)],
      ['365-day forecast', numeric(profile.predicted_clv_365d)],
      ['Probability alive', percentage(profile.alive_probability)],
      ['Acquisition channel', label(profile.channel_name)],
      ['Scored', dayLabel(profile.predicted_at)],
    ];
    if (features) entries.push(
      ['RFM cutoff', dayLabel(features.as_of_date)],
      ['Recency · days from first to last purchase', numeric(features.recency_days)],
      ['Frequency · repeat purchase days', numeric(features.frequency)],
      ['Mean revenue per repeat purchase day', features.frequency ? numeric(features.monetary_value) : '—'],
      ['Realized revenue through cutoff', numeric(features.total_revenue)],
    );
    detail.innerHTML = `<div class="panel-header page-heading"><div>
      <h2 tabindex="-1">${label(profile.external_id)}</h2><p>${label(profile.segment_name)} · ${monthLabel(profile.cohort_month)}</p></div>
      <button type="button" id="close-customer">Close detail</button></div>
      <div class="panel-body"><dl class="detail-list">${entries.map(([title, value]) =>
        `<dt>${title}</dt><dd>${value}</dd>`).join('')}</dl>
      ${features ? '' : '<p class="annotation">RFM for this scoring batch is unavailable.</p>'}</div>`;
    detail.querySelector('h2').focus();
    detail.scrollIntoView({ block: 'nearest' });
    detail.querySelector('button').onclick = () => {
      detail.hidden = true;
      opener.focus();
    };
  }

  root.querySelector('#customer-results').tabIndex = -1;
  form.onsubmit = event => {
    event.preventDefault();
    load(1, true);
  };
  form.onreset = event => {
    event.preventDefault();
    form.elements.search.value = '';
    form.elements.segment.value = '';
    form.elements.churn_risk.value = '';
    form.elements.sort.value = 'clv_desc';
    load(1, true);
  };
  await load(1);
}
