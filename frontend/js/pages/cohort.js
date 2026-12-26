import * as api from '../api.js';
import { heatmap } from '../charts.js';
import { heading, monthLabel, numeric, percentage, table } from '../ui.js';

export async function renderCohorts(root) {
  const data = await api.retentionMatrix(12, 12);
  root.innerHTML = `${heading('Cohort analysis', 'Compare monthly purchase activity by acquisition month. Month 0 is the month of first purchase.')}
    <figure class="panel"><div class="panel-header page-heading"><div>
      <h2 id="cohort-chart-title">Purchase retention</h2>
      <p id="cohort-definition"></p></div>
      <label>Measure<select id="cohort-measure">
        <option value="retention">Purchase retention</option><option value="revenue">Realized revenue</option>
      </select></label>
    </div>
    <div class="legend" aria-label="Heatmap legend">
      <span class="legend-item" style="--swatch:#e5edf3">Lower</span>
      <span class="legend-item" style="--swatch:#315779">Higher</span>
      <span class="legend-item" style="--swatch:#fff">No published value</span>
    </div>
    <div role="img" aria-labelledby="cohort-chart-title" id="cohort-chart" class="chart chart-tall"></div>
    <figcaption>Partial and unpublished cohort periods remain blank.</figcaption>
    <div class="panel-body"><details><summary>View cohort values</summary><div id="cohort-values"></div></details></div>
    </figure>`;
  async function update() {
    const measure = root.querySelector('select').value;
    const retention = measure === 'retention';
    root.querySelector('h2').textContent = retention ? 'Purchase retention' : 'Realized revenue by cohort';
    root.querySelector('#cohort-definition').textContent = retention
      ? 'Customers who purchased in a month ÷ customers acquired in the cohort.'
      : 'Observed transaction revenue summed within each cohort and month.';
    const values = retention ? data.retention_matrix : data.revenue_matrix;
    root.querySelector('#cohort-values').innerHTML = table(
      [['Acquired'], ...data.periods.map(period => [`M${period}`, 'number'])],
      data.cohorts.map((cohort, i) => [monthLabel(cohort), ...values[i].map(retention ? percentage : numeric)]),
      'Cohort values by month');
    await heatmap(root.querySelector('#cohort-chart'), data, measure);
  }
  root.querySelector('select').onchange = update;
  await update();
}
