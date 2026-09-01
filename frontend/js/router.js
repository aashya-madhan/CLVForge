/** router.js — hash-based SPA router */

import { renderOverview }   from './pages/overview.js';
import { renderCohorts }    from './pages/cohort.js';
import { renderCustomers }  from './pages/customers.js';
import { renderSegments }   from './pages/segments.js';
import { renderPipeline }   from './pages/pipeline.js';

const PAGES = {
  overview:  renderOverview,
  cohorts:   renderCohorts,
  customers: renderCustomers,
  segments:  renderSegments,
  pipeline:  renderPipeline,
};

function getPage() {
  return location.hash.replace('#', '') || 'overview';
}

function navigate(page) {
  const root = document.getElementById('page-root');
  root.innerHTML = `<div class="loading-screen"><div class="spinner"></div><p>Loading…</p></div>`;

  // Update active nav link
  document.querySelectorAll('.nav-item').forEach(el => {
    el.classList.toggle('active', el.dataset.page === page);
  });

  const renderer = PAGES[page] || PAGES.overview;
  renderer(root).catch(err => {
    root.innerHTML = `<div class="page"><div class="alert alert-danger">Error loading page: ${err.message}</div></div>`;
  });
}

export const router = {
  init() {
    window.addEventListener('hashchange', () => navigate(getPage()));
    navigate(getPage());
  },
};
