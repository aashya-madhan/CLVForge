/** api.js — fetch() wrappers for every CLVForge API endpoint */

const BASE = '';   // same origin — FastAPI serves both API + static files

async function get(path, params = {}) {
  const url = new URL(BASE + path, location.origin);
  Object.entries(params).forEach(([k, v]) => v != null && v !== "" && url.searchParams.set(k, v));
  const r = await fetch(url);
  if (!r.ok) throw new Error(`GET ${path} → ${r.status}`);
  return r.json();
}

/* ── Health ──────────────────────────────────────────────────────────────── */
export const health = () => get('/health').catch(() => ({ status: 'unreachable' }));

/* ── Analytics ───────────────────────────────────────────────────────────── */
export const portfolioKPIs       = ()            => get('/api/v1/analytics/portfolio-kpis');
export const clvDistribution     = (bins = 25)   => get('/api/v1/analytics/clv-distribution', { bins });
export const channelPerformance  = ()            => get('/api/v1/analytics/channel-performance');
export const revenueTrend        = (months = 24) => get('/api/v1/analytics/revenue-trend', { months });
export const topCustomers        = (limit = 10)  => get('/api/v1/analytics/top-customers', { limit });

/* ── Cohorts ─────────────────────────────────────────────────────────────── */
export const cohortMetrics     = (max_periods = 24) => get('/api/v1/cohorts', { max_periods });
export const retentionMatrix   = (max_periods = 12, cohort_limit = 18) =>
  get('/api/v1/cohorts/retention-matrix', { max_periods, cohort_limit });
export const segmentSummary    = () => get('/api/v1/cohorts/segments');

/* ── Customers ───────────────────────────────────────────────────────────── */
export const listCustomers = (page = 1, filters = {}) =>
  get('/api/v1/customers', { page, page_size: 20, ...filters });
export const getCustomer   = (id) => get(`/api/v1/customers/${encodeURIComponent(id)}`);
export const getCustomerRFM = (id) => get(`/api/v1/customers/${encodeURIComponent(id)}/rfm`);
