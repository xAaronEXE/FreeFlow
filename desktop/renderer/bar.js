'use strict';

/* Floating bar renderer.
 *
 * Idle: a thin outlined capsule at the right edge. The window ignores mouse
 * input in that state (with pointer forwarding) so the rest of the desktop is
 * clickable. When the pointer enters the capsule, the bar expands into the
 * label + mic button + round Hub button, and the main process makes the window
 * clickable. While recording or showing a result, it stays expanded.
 */

const api = window.freeflow;
const $ = (sel) => document.querySelector(sel);

const root = $('#barRoot');
const capsule = $('#capsule');
const cluster = $('#cluster');
const micBtn = $('#micBtn');
const hubBtn = $('#hubBtn');
const updateBtn = $('#updateBtn');
const micIcon = $('#micIcon');
const micSpinner = $('#micSpinner');
const labelPrefix = $('#labelPrefix');
const labelStrong = $('#labelStrong');

const ICONS = {
  mic: '<svg viewBox="0 0 24 24"><path d="M12 15a3.5 3.5 0 0 0 3.5-3.5v-5a3.5 3.5 0 0 0-7 0v5A3.5 3.5 0 0 0 12 15Z"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3"/><path d="M8.5 21h7"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  alert: '<svg viewBox="0 0 24 24"><path d="M12 8v5"/><path d="M12 16.5h.01"/><circle cx="12" cy="12" r="9"/></svg>',
};

const KEY_LABELS = {
  ctrl: 'Ctrl', alt: 'Alt', shift: 'Shift', win: 'Win', space: 'Space', esc: 'Esc',
  enter: 'Enter', tab: 'Tab', backspace: 'Backspace', delete: 'Delete',
  up: '↑', down: '↓', left: '←', right: '→',
};

function keyLabel(key) {
  if (KEY_LABELS[key]) return KEY_LABELS[key];
  if (/^f\d{1,2}$/i.test(key)) return key.toUpperCase();
  if (key.length === 1) return key.toUpperCase();
  return key.charAt(0).toUpperCase() + key.slice(1);
}

function hotkeyText(combo) {
  const keys = String(combo || '').split('+').map((s) => s.trim().toLowerCase()).filter(Boolean);
  return keys.map(keyLabel).join('+');
}

let lastPayload = null;
let hovering = false;
let lastHoverSent = null;
let flash = null; // { kind: 'ok' | 'error', latency, wpm } while an idle result or error flash is shown
let flashTimer = null;
let seenResultId = 0;
let seenErrorId = 0;
let lastClusterLeft = -1;

function isActiveState(state) {
  return state === 'recording' || state === 'committing' || state === 'inserting';
}

function updateExpanded() {
  const state = root.dataset.state || 'idle';
  const expanded = hovering || isActiveState(state) || Boolean(flash);
  root.classList.toggle('expanded', expanded);
}

function sendHover(next) {
  if (lastHoverSent === next) return;
  lastHoverSent = next;
  try {
    api.barHover(next);
  } catch (_) {}
}

function setHover(next) {
  if (hovering === next) return;
  hovering = next;
  updateExpanded();
  sendHover(hovering);
}

function insideZone(x, y) {
  const expanded = root.classList.contains('expanded');
  const el = expanded ? cluster : capsule;
  const rect = el.getBoundingClientRect();
  // The collapsed capsule zone stays inside the expanded cluster zone, so the
  // bar stays open while the pointer is on the capsule when it expands.
  const pad = expanded ? 5 : 3;
  return x >= rect.left - pad && x <= rect.right + pad && y >= rect.top - pad && y <= rect.bottom + pad;
}

window.addEventListener('mousemove', (event) => {
  setHover(insideZone(event.clientX, event.clientY));
});
document.addEventListener('mouseleave', () => setHover(false));
window.addEventListener('blur', () => setHover(false));

micBtn.addEventListener('click', (event) => {
  event.stopPropagation();
  api.barClick();
});
hubBtn.addEventListener('click', (event) => {
  event.stopPropagation();
  api.openHub();
});
updateBtn.addEventListener('click', (event) => {
  event.stopPropagation();
  api.updateClick();
});

function applyUpdate(info) {
  const data = info || {};
  const stateName = ['available', 'current', 'checking', 'error', 'downloading', 'installing'].includes(data.state) ? data.state : 'idle';
  let tip = 'Check for updates';
  if (stateName === 'installing') {
    tip = 'Restarting to update…';
  } else if (stateName === 'downloading') {
    const pct = Math.max(0, Math.min(100, Number(data.progress) || 0));
    tip = pct > 0 ? `Downloading update… ${pct}%` : 'Downloading update…';
  } else if (stateName === 'available') {
    tip = data.latest ? `Update ${data.latest} available. Click to install it.` : 'Update available. Click to install it.';
  } else if (stateName === 'current') {
    tip = 'FreeFlow is up to date';
  } else if (stateName === 'checking') {
    tip = 'Checking for updates…';
  } else if (stateName === 'error') {
    tip = 'Could not check for updates. Click to open FreeFlow.';
  }
  updateBtn.dataset.state = stateName;
  updateBtn.title = tip;
  updateBtn.setAttribute('aria-label', tip);
}

function endFlash() {
  flashTimer = null;
  flash = null;
  updateExpanded();
  if (lastPayload) apply(lastPayload);
}

function startFlash(kind, latency, wpm, resultId, errorId) {
  if (resultId) seenResultId = resultId;
  if (errorId) seenErrorId = errorId;
  flash = { kind, latency: latency || 0, wpm: wpm || 0 };
  if (flashTimer) clearTimeout(flashTimer);
  flashTimer = setTimeout(endFlash, kind === 'ok' ? 1400 : 1500);
}

// Tell the main process where the expanded cluster starts, so the caption card
// can sit right next to the label pill. offsetLeft ignores the hover transform.
function reportCluster() {
  const left = Math.round(cluster.offsetLeft);
  if (left === lastClusterLeft) return;
  lastClusterLeft = left;
  try {
    api.barCluster(left);
  } catch (_) {}
}

function setLabel(prefix, strong) {
  labelPrefix.textContent = prefix;
  labelStrong.textContent = strong || '';
  labelStrong.hidden = !strong;
}

function renderLabelAndIcon(payload, visual) {
  const state = payload.state || 'idle';
  const keys = hotkeyText(payload.hotkeys && payload.hotkeys.ptt) || 'dictation';
  const modelError = Boolean(payload.model && payload.model.state === 'error');
  let icon = ICONS.mic;
  let busy = false;
  let micTitle = 'Start hands-free dictation';

  if (visual === 'offline') {
    const fatal = payload.backendStatus === 'fatal';
    setLabel(fatal ? 'Engine offline' : 'Starting…', '');
    icon = fatal ? ICONS.alert : ICONS.mic;
    micTitle = fatal ? 'The speech engine is offline' : 'The speech engine is starting';
  } else if (modelError && !isActiveState(state)) {
    setLabel('Model error', '');
    icon = ICONS.alert;
    micTitle = 'The speech model failed to load';
  } else if (visual === 'recording') {
    if (payload.paused) {
      setLabel('Paused', payload.handsFree ? 'hands-free' : '');
      micTitle = 'Resume dictation';
    } else {
      setLabel('Listening', payload.handsFree ? 'hands-free' : keys);
      micTitle = 'Stop and insert';
    }
  } else if (visual === 'committing') {
    setLabel('Transcribing…', '');
    busy = true;
    micTitle = 'Cancel';
  } else if (visual === 'inserting') {
    setLabel('Inserting…', '');
    busy = true;
    micTitle = 'Cancel';
  } else if (visual === 'ok') {
    const detail = flash ? (flash.wpm ? `${flash.wpm} wpm` : (flash.latency ? `${flash.latency} ms` : '')) : '';
    setLabel('Inserted', detail);
    icon = ICONS.check;
  } else if (visual === 'error') {
    const code = payload.lastError && payload.lastError.code;
    setLabel(code === 'NO_SPEECH' ? 'No speech detected' : 'Not inserted', '');
    icon = ICONS.alert;
  } else {
    setLabel('Dictate', keys);
  }

  micIcon.hidden = busy;
  micSpinner.hidden = !busy;
  if (!busy) micIcon.innerHTML = icon;

  micBtn.title = micTitle;
  micBtn.setAttribute('aria-label', micTitle);
}

function apply(payload) {
  if (!payload) return;
  lastPayload = payload;

  const connected = Boolean(payload.connected);
  const state = payload.state || 'idle';
  const modelError = Boolean(payload.model && payload.model.state === 'error');
  let visual = state;

  if (!connected) {
    visual = modelError ? 'error' : 'offline';
    if (flashTimer) clearTimeout(flashTimer);
    flashTimer = null;
    flash = null;
  } else if (isActiveState(state)) {
    // New activity replaces any idle result or error flash.
    if (flashTimer) clearTimeout(flashTimer);
    flashTimer = null;
    flash = null;
    visual = state;
  } else if (state === 'idle') {
    const res = payload.lastResult;
    // Ids come from the main process and keep counting across core restarts.
    const resultId = Number(payload.resultId) || 0;
    const errorId = Number(payload.errorId) || 0;
    if (res && resultId && resultId !== seenResultId) {
      startFlash(res.ok === false ? 'error' : 'ok', res.ok ? res.latency_ms : 0, res.ok ? res.wpm : 0, resultId, 0);
    } else if (errorId && errorId !== seenErrorId) {
      startFlash('error', 0, 0, 0, errorId);
    }
    visual = modelError ? 'error' : (flash ? flash.kind : 'idle');
  }

  if (modelError && connected && !isActiveState(state)) visual = 'error';

  root.dataset.state = visual === 'recording' && payload.paused ? 'paused' : visual;
  applyUpdate(payload.update);
  renderLabelAndIcon(payload, visual);
  updateExpanded();
  reportCluster();
}

window.addEventListener('resize', reportCluster);
api.onOverlay(apply);
api.overlayReady();
apply({ connected: false, state: 'idle', backendStatus: 'starting', model: null, hotkeys: null, update: { state: 'idle', status: 'idle', available: false, latest: '' } });
