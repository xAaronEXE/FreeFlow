'use strict';

/* Small non-invasive update notice. It never takes keyboard focus and hides
 * itself after a few seconds. "Update now" downloads and installs the update
 * from the app. While an update downloads or installs the card stays open. */

const api = window.freeflow;
const $ = (sel) => document.querySelector(sel);

const card = $('#updateCard');
const title = $('#updateTitle');
const text = $('#updateText');
const getBtn = $('#updateGet');
const dismissBtn = $('#updateDismiss');

let lastInfo = {};

function render(info) {
  const available = Boolean(info.available);
  const latest = String(info.latest || '');
  const percent = Math.max(0, Math.min(100, Number(info.progress) || 0));
  const downloading = Boolean(info.downloading);
  const installing = Boolean(info.installing);
  const failed = available && !downloading && !installing && Boolean(info.message);
  let stateName = info.state || (available ? 'available' : 'current');
  if (installing) stateName = 'installing';
  else if (downloading || info.status === 'checking') stateName = 'downloading';
  else if (failed) stateName = 'error';
  card.dataset.state = stateName;
  if (installing) {
    title.textContent = 'Restarting to update…';
    text.textContent = `FreeFlow will close, install ${latest || 'the update'} and open again.`;
  } else if (downloading) {
    title.textContent = `Updating FreeFlow${latest ? ' to ' + latest : ''}…`;
    text.textContent = percent > 0 ? `Downloading the installer… ${percent}%` : 'Downloading the installer…';
  } else if (failed) {
    title.textContent = 'Update did not finish';
    text.textContent = String(info.message || 'Could not install the update.');
  } else if (available) {
    title.textContent = latest ? `Update ${latest} available` : 'Update available';
    text.textContent = 'Ready to install. Restarts when done.';
  } else {
    title.textContent = 'FreeFlow is up to date';
    text.textContent = latest ? `You have the newest release (${latest} checked).` : 'You have the newest release.';
  }
  getBtn.hidden = !available || downloading || installing;
  getBtn.disabled = downloading || installing;
  getBtn.textContent = failed ? 'Try again' : 'Update now';
}

function apply(info) {
  if (!info) return;
  lastInfo = { ...lastInfo, ...info };
  render(lastInfo);
}

getBtn.addEventListener('click', async () => {
  if (getBtn.disabled) return;
  getBtn.disabled = true;
  try {
    const res = await api.installUpdate();
    if (res && res.ok === false) {
      apply({
        ...lastInfo,
        available: true,
        downloading: false,
        installing: false,
        message: res.error || 'Could not install the update.',
      });
    }
  } catch (_) {
    apply({ ...lastInfo, available: true, downloading: false, installing: false, message: 'Could not install the update.' });
  }
  getBtn.disabled = false;
});

dismissBtn.addEventListener('click', () => {
  api.dismissUpdate();
});

api.onUpdate(apply);
api.updateReady();
