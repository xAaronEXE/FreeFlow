'use strict';

/* Small non-invasive update notice. It never takes keyboard focus and hides
 * itself after a few seconds. "Get update" opens the GitHub release page. */

const api = window.freeflow;
const $ = (sel) => document.querySelector(sel);

const card = $('#updateCard');
const title = $('#updateTitle');
const text = $('#updateText');
const getBtn = $('#updateGet');
const dismissBtn = $('#updateDismiss');

function apply(info) {
  if (!info) return;
  const available = Boolean(info.available);
  const latest = String(info.latest || '');
  card.dataset.state = info.state || (available ? 'available' : 'current');
  if (available) {
    title.textContent = latest ? `Update ${latest} available` : 'Update available';
    text.textContent = `FreeFlow ${latest || 'update'} is ready to download.`;
  } else {
    title.textContent = 'FreeFlow is up to date';
    text.textContent = latest ? `You have the newest release (${latest} checked).` : 'You have the newest release.';
  }
  getBtn.hidden = !available;
}

getBtn.addEventListener('click', () => {
  api.openUpdate();
});
dismissBtn.addEventListener('click', () => {
  api.dismissUpdate();
});

api.onUpdate(apply);
api.updateReady();
