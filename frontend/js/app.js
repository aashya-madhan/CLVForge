/** app.js — entry point: initialises router + health check */

import { router }  from './router.js';
import { health }  from './api.js';

// ── Boot ──────────────────────────────────────────────────────────────────────
router.init();

// ── Health check ──────────────────────────────────────────────────────────────
async function checkHealth() {
  const h   = await health();
  const dot  = document.getElementById('status-dot');
  const api  = document.getElementById('status-api');
  const info = document.getElementById('status-info');

  const ok = h.status === 'healthy';
  dot.className    = `status-dot ${ok ? 'dot-green' : 'dot-red'}`;
  api.textContent  = ok ? 'API connected' : `API: ${h.status || 'unreachable'}`;
  info.textContent = ok ? `DB: ${h.database || '–'}  ·  v${h.version || '?'}` : '';
}

checkHealth();
setInterval(checkHealth, 30_000);
