import { renderOverview } from './pages/overview.js';
import { renderCohorts } from './pages/cohort.js';
import { renderCustomers } from './pages/customers.js';
import { renderSegments } from './pages/segments.js';
import { renderModels } from './pages/models.js';
import { unavailable } from './ui.js';

const pages = { overview: renderOverview, customers: renderCustomers, cohorts: renderCohorts,
  segments: renderSegments, models: renderModels };

async function navigate(moveFocus = true) {
  const [requested, query] = location.hash.slice(1).split('?');
  const page = requested === 'pipeline' ? 'models' : Object.hasOwn(pages, requested) ? requested : 'overview';
  const shell = document.getElementById('page-root');
  const root = document.createElement('div');
  shell.querySelectorAll('.js-plotly-plot').forEach(chart => globalThis.Plotly.purge(chart));
  root.innerHTML = '<p class="state" role="status">Loading page…</p>';
  shell.replaceChildren(root);
  document.querySelectorAll('nav [data-page]').forEach(link => {
    if (link.dataset.page === page) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  try {
    await pages[page](root, new URLSearchParams(query));
    if (moveFocus && root.isConnected) root.querySelector('h1')?.focus();
  } catch {
    if (root.isConnected) unavailable(root, 'Demo analytics are unavailable. Check the connection and retry.', () => navigate());
  }
}

document.querySelector('.skip-link').addEventListener('click', event => {
  event.preventDefault();
  document.getElementById('main').focus();
});
window.addEventListener('hashchange', () => navigate());
navigate(false);
