import { heading } from '../ui.js';

export async function renderModels(root) {
  root.innerHTML = `${heading('Models and methodology', 'Understand the forecast, its inputs and the limits of this synthetic demonstration.')}
    <div class="stack prose">
      <section class="panel"><div class="panel-header"><h2>Default forecast</h2></div>
        <div class="panel-body">
        <p><strong>BG/NBD</strong> estimates future purchase-day counts and the probability a customer remains active. It assumes purchase rates and the likelihood of stopping purchases vary between customers.</p>
        <p><strong>Gamma-Gamma</strong> estimates revenue per purchase day from positive repeat spend. It assumes purchase frequency and average spend are independent. Customers without eligible repeat spend use the population estimate.</p>
        <p>Expected future revenue is discounted at the effective annual rate recorded on the latest scoring batch. Revenue CLV excludes margins, acquisition costs and service costs.</p>
        </div></section>
      <section class="panel"><div class="panel-header"><h2>Experimental XGBoost forecast</h2></div>
        <div class="panel-body">
        <p>XGBoost estimates <strong>undiscounted</strong> revenue from buying history available at each cutoff. Its output is evaluated separately from the default model and excluded from the portfolio forecast.</p>
        <p>Chronological holdout evaluation predicts the next fully observed horizon and compares it with a training-mean baseline. BG/NBD and Gamma-Gamma training diagnostics are in-sample. Verified synthetic holdout results are documented in the repository README.</p>
        </div></section>
      <section class="panel"><div class="panel-header"><h2>Inputs and coverage</h2></div>
        <div class="panel-body"><ul>
          <li><strong>Recency:</strong> elapsed days from first to last purchase.</li>
          <li><strong>Frequency:</strong> distinct purchase days after the first purchase day.</li>
          <li><strong>Monetary value:</strong> mean revenue per repeat purchase day.</li>
          <li><strong>Observation cutoff:</strong> the date through which transactions were available for a forecast.</li>
        </ul><p>The synthetic generator provides revenue amounts without a currency code. All reported values use dataset revenue units. Performance on real customer data is unverified.</p></div></section>
    </div>`;
}
