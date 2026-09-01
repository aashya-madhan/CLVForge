/** api.js — fetch() wrappers for every CLVForge API endpoint */

const BASE = '';   // same origin — FastAPI serves both API + static files

async function get(path, params = {}) {
  const url = new URL(BASE + path, location.origin);
  Object.entries(params).forEach(([k, v]) => v != null && url.searchParams.set(k, v));
  const r = await fetch(url);
  if (!r.ok) throw new Error(`GET ${path} → ${r.status}`);
  return r.json();
}

async function post(path, body = {}) {
  const r = await fetch(BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`POST ${path} → ${r.status}`);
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
export const listCustomers = (page = 1, page_size = 50, segment, churn_risk) =>
  get('/api/v1/customers', { page, page_size, segment, churn_risk });
export const getCustomer   = (id) => get(`/api/v1/customers/${id}`);
export const getCustomerRFM = (id) => get(`/api/v1/customers/${id}/rfm`);

/* ── Pipeline ────────────────────────────────────────────────────────────── */
export const triggerPipeline  = (run_type, generate_synthetic) =>
  post('/api/v1/pipeline/run', { run_type, generate_synthetic });
export const pipelineRuns     = (limit = 15) => get('/api/v1/pipeline/runs', { limit });
export const modelRegistry    = ()           => get('/api/v1/pipeline/models');
export const rebuildRAG       = ()           => post('/api/v1/insights/index/rebuild');
