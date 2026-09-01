/** pages/pipeline.js — Pipeline Control page */

import * as api    from '../api.js';
import * as charts from '../charts.js';

const STAGE_DESC = {
  full:     'End-to-end run: Ingest → Features → Train BG/NBD + Gamma-Gamma + XGBoost → Score → Segment.',
  ingest:   'Load raw CSV / Parquet files into PostgreSQL.',
  features: 'Compute RFM features and cohort metrics from transaction history.',
  score:    'Re-score all customers using the current active models.',
  segment:  'Reassign RFM segment labels without retraining models.',
};

const STATUS_META = {
  success:   { cls: 'badge-success', icon: '✓' },
  failed:    { cls: 'badge-danger',  icon: '✕' },
  running:   { cls: 'badge-info',    icon: '⟳' },
  cancelled: { cls: 'badge-warning', icon: '⏸' },
};

export async function renderPipeline(root) {
  const bc = document.getElementById('topbar-breadcrumb');
  if (bc) bc.textContent = 'Pipeline';

  root.innerHTML = `
  <div class="page">

    <div class="page-header">
      <div class="page-eyebrow">System</div>
      <div class="page-title">Pipeline Control</div>
      <div class="page-sub">Manage data ingestion, model training, scoring, and customer segmentation</div>
    </div>

    <!-- Tabs -->
    <div class="tabs-bar">
      <button class="tab-btn active" data-tab="trigger">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:middle;margin-right:5px"><polygon points="5 3 19 12 5 21 5 3"/></svg>
        Trigger Run
      </button>
      <button class="tab-btn" data-tab="history">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:middle;margin-right:5px"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>
        Run History
      </button>
      <button class="tab-btn" data-tab="models">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:middle;margin-right:5px"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/></svg>
        Model Registry
      </button>
    </div>

    <!-- ── Tab: Trigger ─────────────────────────────────────────────────── -->
    <div id="tab-trigger" class="tab-panel active">
      <div class="pipeline-trigger-grid">

        <!-- Left: config -->
        <div class="launch-panel">
          <div class="launch-panel-title">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:middle;margin-right:6px"><polygon points="5 3 19 12 5 21 5 3"/></svg>
            Launch Configuration
          </div>

          <div class="form-group" style="margin-bottom:16px">
            <label class="form-label">Run type</label>
            <select id="run-type">
              <option value="full">full — complete pipeline</option>
              <option value="ingest">ingest — load raw data</option>
              <option value="features">features — compute RFM</option>
              <option value="score">score — re-score customers</option>
              <option value="segment">segment — reassign segments</option>
            </select>
          </div>

          <label style="display:flex;align-items:center;gap:10px;font-size:13px;color:var(--text);cursor:pointer;margin-bottom:22px;padding:12px 14px;background:var(--surface-2);border-radius:var(--radius-sm);border:1px solid var(--border)">
            <input type="checkbox" id="synthetic-chk" checked>
            <div>
              <div style="font-weight:600">Generate synthetic data</div>
              <div style="font-size:11.5px;color:var(--text-2);margin-top:1px">Recommended for dev / demo environments</div>
            </div>
          </label>

          <button class="btn btn-primary" id="launch-btn" style="width:100%;justify-content:center">
            <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 3 19 12 5 21 5 3"/></svg>
            Launch Pipeline
          </button>
          <div id="launch-msg" style="margin-top:12px"></div>
        </div>

        <!-- Right: stage description -->
        <div class="launch-panel">
          <div class="launch-panel-title">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="vertical-align:middle;margin-right:6px"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>
            Stage Description
          </div>
          <div class="step-desc" id="stage-desc">${STAGE_DESC.full}</div>

          <div style="margin-top:24px;padding-top:20px;border-top:1px solid var(--border)">
            <div class="form-label" style="margin-bottom:8px;font-weight:600;color:var(--text)">Rebuild RAG Index</div>
            <p style="font-size:12.5px;color:var(--text-2);margin-bottom:14px;line-height:1.6">
              Re-index all customer summaries and cohort insights into ChromaDB for semantic search.
            </p>
            <button class="btn btn-secondary" id="rag-btn" style="width:100%;justify-content:center">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>
              Rebuild RAG Index
            </button>
            <div id="rag-msg" style="margin-top:10px"></div>
          </div>
        </div>

      </div>
    </div>

    <!-- ── Tab: History ─────────────────────────────────────────────────── -->
    <div id="tab-history" class="tab-panel">
      <div class="controls-bar">
        <span class="ctrl-label" style="font-weight:600;color:var(--text)">Run History</span>
        <div class="ctrl-group">
          <span class="ctrl-label">Show last:</span>
          <select id="hist-limit">
            <option value="5">5</option>
            <option value="10">10</option>
            <option value="15" selected>15</option>
            <option value="25">25</option>
            <option value="50">50</option>
          </select>
        </div>
        <button class="btn btn-secondary btn-sm" id="hist-refresh">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>
          Refresh
        </button>
      </div>
      <div class="table-card">
        <div class="table-wrap">
          <table id="hist-table"><thead></thead><tbody></tbody></table>
        </div>
      </div>
    </div>

    <!-- ── Tab: Models ──────────────────────────────────────────────────── -->
    <div id="tab-models" class="tab-panel">
      <div style="display:flex;justify-content:flex-end;margin-bottom:16px">
        <button class="btn btn-secondary btn-sm" id="models-refresh">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>
          Refresh
        </button>
      </div>
      <div class="table-card" style="margin-bottom:24px">
        <div class="table-toolbar">
          <div class="table-toolbar-title">Registered Models</div>
        </div>
        <div class="table-wrap">
          <table id="models-table"><thead></thead><tbody></tbody></table>
        </div>
      </div>
      <div class="chart-card">
        <div class="chart-card-header">
          <div>
            <div class="chart-title">Model Performance Comparison</div>
            <div class="chart-subtitle">Normalised metrics — higher is better across all axes</div>
          </div>
        </div>
        <div id="chart-radar"></div>
      </div>
    </div>

  </div>`;

  // ── Tab switching ──────────────────────────────────────────────────────────
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add('active');
    });
  });

  // ── Trigger ────────────────────────────────────────────────────────────────
  const runTypeEl   = document.getElementById('run-type');
  const stageDescEl = document.getElementById('stage-desc');

  runTypeEl?.addEventListener('change', () => {
    stageDescEl.textContent = STAGE_DESC[runTypeEl.value] || '';
  });

  document.getElementById('launch-btn')?.addEventListener('click', async () => {
    const btn = document.getElementById('launch-btn');
    const msg = document.getElementById('launch-msg');
    btn.disabled = true;
    btn.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="animation:spin 1s linear infinite"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg> Launching…`;
    try {
      const result = await api.triggerPipeline(
        runTypeEl.value,
        document.getElementById('synthetic-chk').checked
      );
      msg.className   = 'alert alert-success';
      msg.textContent = result.message || 'Pipeline triggered successfully. Check Run History for progress.';
    } catch (e) {
      msg.className   = 'alert alert-danger';
      msg.textContent = `Failed to launch: ${e.message}`;
    }
    btn.disabled = false;
    btn.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 3 19 12 5 21 5 3"/></svg> Launch Pipeline`;
  });

  document.getElementById('rag-btn')?.addEventListener('click', async () => {
    const msg = document.getElementById('rag-msg');
    try {
      await api.rebuildRAG();
      msg.className   = 'alert alert-success';
      msg.textContent = 'RAG index rebuild triggered successfully.';
    } catch (e) {
      msg.className   = 'alert alert-danger';
      msg.textContent = e.message;
    }
  });

  // ── History ────────────────────────────────────────────────────────────────
  async function loadHistory() {
    const limit = +document.getElementById('hist-limit').value;
    const runs  = await api.pipelineRuns(limit).catch(() => []);
    const COLS  = ['run_id', 'run_name', 'status', 'started_at', 'finished_at', 'rows_ingested', 'rows_scored'];
    const HDR   = ['Run ID', 'Name', 'Status', 'Started', 'Finished', 'Rows Ingested', 'Rows Scored'];
    const tbl   = document.getElementById('hist-table');

    tbl.querySelector('thead').innerHTML = `<tr>${HDR.map(h => `<th>${h}</th>`).join('')}</tr>`;
    tbl.querySelector('tbody').innerHTML = runs.length
      ? runs.map(r => `<tr>${COLS.map(c => {
          let v = r[c] ?? '–';
          if (c === 'status') {
            const m = STATUS_META[v] || { cls: 'badge-info', icon: '?' };
            v = `<span class="badge ${m.cls}">${m.icon} ${v}</span>`;
          }
          if ((c === 'started_at' || c === 'finished_at') && v !== '–')
            v = new Date(v).toLocaleString();
          if (c === 'run_id')
            v = `<span style="font-family:'Space Grotesk',sans-serif;font-size:12px;color:var(--text-2)">${v}</span>`;
          return `<td>${v}</td>`;
        }).join('')}</tr>`).join('')
      : `<tr class="empty-row"><td colspan="${COLS.length}">No pipeline runs recorded yet</td></tr>`;
  }

  await loadHistory();
  document.getElementById('hist-refresh')?.addEventListener('click', loadHistory);
  document.getElementById('hist-limit')?.addEventListener('change', loadHistory);

  // ── Models ─────────────────────────────────────────────────────────────────
  async function loadModels() {
    const models = await api.modelRegistry().catch(() => []);
    const COLS   = ['model_name', 'model_version', 'is_active', 'trained_at', 'training_rows'];
    const HDR    = ['Model', 'Version', 'Status', 'Trained At', 'Training Rows'];
    const tbl    = document.getElementById('models-table');

    tbl.querySelector('thead').innerHTML = `<tr>${HDR.map(h => `<th>${h}</th>`).join('')}</tr>`;
    tbl.querySelector('tbody').innerHTML = models.length
      ? models.map(m => `<tr>${COLS.map(c => {
          let v = m[c] ?? '–';
          if (c === 'is_active')
            v = v ? '<span class="badge badge-success">● Active</span>' : '<span class="badge" style="background:rgba(255,255,255,0.05);color:var(--text-3);border-color:var(--border)">○ Inactive</span>';
          if (c === 'trained_at' && v !== '–') v = new Date(v).toLocaleString();
          if (c === 'model_name') v = `<span style="font-weight:600">${v}</span>`;
          if (c === 'training_rows' && v !== '–') v = Number(v).toLocaleString();
          return `<td>${v}</td>`;
        }).join('')}</tr>`).join('')
      : `<tr class="empty-row"><td colspan="${COLS.length}">No models registered yet — run the pipeline to train</td></tr>`;

    const valid = models.filter(m => m.metrics);
    if (valid.length) charts.modelRadar('chart-radar', valid);
  }

  await loadModels();
  document.getElementById('models-refresh')?.addEventListener('click', loadModels);
}
