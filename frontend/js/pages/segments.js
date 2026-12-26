import { segmentSummary } from '../api.js';
import { segmentBars } from '../charts.js';
import { heading, label, numeric, table } from '../ui.js';

const definitions = {
  champions: 'Top rank for both purchase recency and frequency.',
  loyal_customers: 'Recent purchases with high repeat frequency.',
  potential_loyalists: 'Recent purchases with middle-ranked repeat frequency.',
  new_customers: 'Recent purchases with low repeat frequency.',
  promising: 'Moderately recent purchases with low repeat frequency.',
  needs_attention: 'Middle rank for both recency and frequency.',
  about_to_sleep: 'Below or near the middle rank on both measures.',
  at_risk: 'Less recent purchases with middle to high repeat frequency.',
  cannot_lose_them: 'Least recent purchases with high repeat frequency.',
  hibernating: 'Less recent and infrequent purchases, or another unmatched combination.',
  lost: 'Least recent purchases with low repeat frequency.',
};
const actions = {
  champions: 'Test loyalty benefits and referral offers.',
  loyal_customers: 'Consider relevant cross-sell and replenishment offers.',
  potential_loyalists: 'Test a second-purchase incentive.',
  new_customers: 'Improve onboarding and encourage a follow-up purchase.',
  promising: 'Test personalized product discovery.',
  needs_attention: 'Review changes in buying frequency and engagement.',
  about_to_sleep: 'Test a timely reminder or low-cost reactivation offer.',
  at_risk: 'Prioritize outreach where expected revenue warrants the effort.',
  cannot_lose_them: 'Review previously valuable customers for direct outreach.',
  hibernating: 'Test low-cost win-back campaigns on a limited sample.',
  lost: 'Evaluate whether to suppress routine outreach.',
};

export async function renderSegments(root) {
  const segments = await segmentSummary();
  root.innerHTML = `${heading('Customer segments', 'Use purchase patterns and forecast revenue to prioritize outreach.')}
    <div class="stack">
      <figure class="panel"><div class="panel-header"><h2>Scored customers by segment</h2>
        <p>Counts are drawn from the latest scoring batch.</p></div>
      <div class="chart" id="segment-chart" role="img" aria-label="Scored customer counts by segment"></div></figure>
      <section class="panel"><div class="panel-header"><h2>Segment definitions and priorities</h2>
        <p>Labels use relative ranks for days since the last purchase and repeat purchase days. Suggested actions are hypotheses to test.</p></div>
        ${table([['Segment'], ['Customers', 'number'], ['Mean CLV', 'number'], ['Definition', 'wrap'], ['Suggested action', 'wrap']],
          segments.map(segment => [label(segment.segment_name), numeric(segment.customer_count),
            numeric(segment.avg_predicted_clv), Object.hasOwn(definitions, segment.segment_name) ? definitions[segment.segment_name] : '—',
            Object.hasOwn(actions, segment.segment_name) ? actions[segment.segment_name] : 'Review segment characteristics.']),
        'Segment definitions and priorities', 'The latest scoring batch has no segment assignments.')}
      </section>
    </div>`;
  await segmentBars(root.querySelector('#segment-chart'), segments);
}
