import { escapeHTML as escape } from './dom.js';

const numbers = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat('en', { style: 'percent', maximumFractionDigits: 1 });
const date = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeZone: 'UTC' });
const month = new Intl.DateTimeFormat('en', { month: 'short', year: 'numeric', timeZone: 'UTC' });

export const numeric = value => Number.isFinite(value) ? numbers.format(value) : '—';
export const percentage = value => Number.isFinite(value) ? percent.format(value) : '—';
export const dayLabel = value => value ? date.format(new Date(value)) : '—';
export const monthLabel = value => value ? month.format(new Date(value)) : '—';
export const label = value => value ? escape(String(value).replaceAll('_', ' ')) : '—';

export function heading(title, description) {
  return `<header class="page-heading"><div><h1 tabindex="-1">${title}</h1><p>${description}</p></div></header>`;
}

export function table(headers, rows, caption, empty = 'No records are available.') {
  if (!rows.length) return `<p class="state">${empty}</p>`;
  return `<div class="table-scroll" role="region" tabindex="0" aria-label="${caption}">
    <table aria-label="${caption}"><thead><tr>${headers.map(([title, style]) =>
      `<th scope="col" class="${style ?? ''}">${title}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(row => `<tr>${row.map((cell, i) =>
      `<td class="${headers[i][1] ?? ''}">${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

export function unavailable(container, message, retry) {
  container.innerHTML = '<div class="state error" role="alert"><p></p><button type="button">Retry</button></div>';
  container.querySelector('p').textContent = message;
  container.querySelector('button').onclick = retry;
}
