'use strict';

/* FreeFlow Hub renderer. No framework; all data is local. */

const api = window.freeflow;
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const ICONS = {
  copy: '<svg viewBox="0 0 24 24"><rect x="8.5" y="8.5" width="10.5" height="11" rx="2.2"/><path d="M15.5 8.5V6.7a2.2 2.2 0 0 0-2.2-2.2H6.7a2.2 2.2 0 0 0-2.2 2.2v6.6a2.2 2.2 0 0 0 2.2 2.2h1.8"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M5 7h14"/><path d="M9.5 7V5.2c0-.7.5-1.2 1.2-1.2h2.6c.7 0 1.2.5 1.2 1.2V7"/><path d="M6.8 7l.8 11.1c0 .9.7 1.6 1.6 1.6h5.6c.9 0 1.6-.7 1.6-1.6L17.2 7"/><path d="M10.2 10.6v5.4M13.8 10.6v5.4"/></svg>',
  clip: '<svg viewBox="0 0 24 24"><rect x="5" y="4.5" width="14" height="16" rx="2.5"/><path d="M9 4.5V3.8c0-.6.4-1 1-1h4c.6 0 1 .4 1 1v.7"/><path d="M8.5 10h7M8.5 13.5h7M8.5 17h4"/></svg>',
  mic: '<svg viewBox="0 0 24 24"><path d="M12 15a3.5 3.5 0 0 0 3.5-3.5v-5a3.5 3.5 0 0 0-7 0v5A3.5 3.5 0 0 0 12 15Z"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3"/><path d="M8.5 21h7"/></svg>',
  search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4 4"/></svg>',
  pulse: '<svg viewBox="0 0 24 24"><path d="M3 12h4l2.5-6 4 12 2.5-6H21"/></svg>',
  reuse: '<svg viewBox="0 0 24 24"><path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.5"/><path d="M20 4v4.5h-4.5"/><path d="M20 12a8 8 0 0 1-13.7 5.6L4 15.5"/><path d="M4 20v-4.5h4.5"/></svg>',
};

const ui = {
  state: null,
  view: 'home',
  configSerialized: '',
  dirty: { dictionary: false, snippets: false, shortcuts: false, settings: false },
  historySearch: '',
  snippetSearch: '',
  displays: [],
  onboarding: { visible: false, combo: '', mic: 'idle', keys: false, practice: false, pressed: new Set() },
  speed: {
    info: null, open: false, phase: 'idle', passage: null, passageId: '',
    typedText: '', typedMs: 0, typedScore: null,
    typeStartedAt: 0, typeDone: false, typeTimer: null, pasteTimer: null,
    speakActive: false, speakBusy: false, speakSeq: 0, speakErrorSeq: 0,
    speakPendingError: '', saving: false, record: null,
  },
  historyKey: '',
  insightsKey: null,
  shortcutDraft: null,
  capture: null,
  toastTimer: null,
  devices: [],
  devicesKey: '',
  modalBound: false,
  loginSupported: false,
  loginEnabled: false,
};

/* ----------------------------- small helpers ----------------------------- */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function showToast(message, type = 'ok') {
  const toast = $('#toast');
  toast.textContent = message;
  toast.className = 'toast show' + (type === 'error' ? ' error' : '');
  if (ui.toastTimer) clearTimeout(ui.toastTimer);
  ui.toastTimer = setTimeout(() => {
    toast.className = 'toast';
  }, type === 'error' ? 4200 : 2600);
}

function errText(err) {
  const raw = (err && err.message) || String(err || 'Something went wrong.');
  return raw.replace(/^Error invoking remote method '[^']+': (Error: )?/, '');
}

async function reinsertText(text) {
  const value = String(text || '');
  if (!value.trim()) {
    showToast('There is no text to insert.', 'error');
    return;
  }
  try {
    const res = await api.reinsert(value);
    if (!res || !res.ok) showToast((res && res.error) || 'Could not insert the text.', 'error');
  } catch (err) {
    showToast(errText(err), 'error');
  }
}

async function copyToClipboard(text, okMessage = 'Copied to clipboard') {
  if (!text) return;
  try {
    const res = await api.copyText(text);
    if (res && res.ok) showToast(okMessage);
  } catch (err) {
    showToast(errText(err), 'error');
  }
}

/* ------------------------------ key labels ------------------------------ */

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

function comboKeys(combo) {
  return String(combo || '').split('+').map((part) => part.trim().toLowerCase()).filter(Boolean);
}

function formatCombo(combo) {
  return comboKeys(combo).map(keyLabel).join(' + ');
}

function fillKeycaps(container, combo, separatorClass = 'kbd-plus') {
  container.textContent = '';
  const keys = comboKeys(combo);
  if (!keys.length) {
    container.appendChild(el('span', 'capture-empty', 'Not set'));
    return;
  }
  keys.forEach((key, index) => {
    if (index) container.appendChild(el('span', separatorClass, '+'));
    container.appendChild(el('kbd', '', keyLabel(key)));
  });
}

function appendKeycaps(container, combo) {
  comboKeys(combo).forEach((key, index) => {
    if (index) container.appendChild(el('span', 'kbd-plus', '+'));
    container.appendChild(el('kbd', '', keyLabel(key)));
  });
}

function orderedCombo(keys) {
  const order = ['ctrl', 'alt', 'shift', 'win'];
  const all = Array.from(new Set(keys));
  const head = order.filter((k) => all.includes(k));
  const tail = all.filter((k) => !order.includes(k)).sort();
  return head.concat(tail);
}

function formatMethod(method) {
  switch (method) {
    case 'clipboard': return 'Pasted';
    case 'type': return 'Typed';
    case 'blocked': return 'Not inserted';
    case 'error': return 'Error';
    default: return method ? method : '';
  }
}

function wordCount(text) {
  return String(text || '').trim().split(/\s+/).filter(Boolean).length;
}

function timeLabel(tsSec) {
  const date = new Date((Number(tsSec) || 0) * 1000);
  const now = new Date();
  const time = date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  if (date.toDateString() === now.toDateString()) return 'Today, ' + time;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return 'Yesterday, ' + time;
  return date.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ', ' + time;
}

/* ------------------------------- navigation ------------------------------- */

function switchView(view) {
  if (!$('#view-' + view)) return;
  ui.view = view;
  $$('#nav .nav-item').forEach((btn) => btn.classList.toggle('active', btn.dataset.view === view));
  $$('.view').forEach((section) => section.classList.toggle('active', section.id === 'view-' + view));
  $('#content').scrollTop = 0;
  if (view === 'settings') {
    refreshLoginSetting();
    if (!ui.devices.length) refreshDevices(false);
    refreshDisplays();
  }
  if (view === 'history') renderHistoryList();
  if (view === 'insights') renderInsights();
  if (view === 'dictionary') renderDictionarySuggestions();
  if (view === 'snippets') {
    $$('#snippetRows textarea').forEach(autoGrow);
    filterSnippetRows();
  }
}

function bindNav() {
  $('#nav').addEventListener('click', (event) => {
    const btn = event.target.closest('button[data-view]');
    if (btn) switchView(btn.dataset.view);
  });
}

/* ------------------------------ state syncing ------------------------------ */

function applyState(snapshot) {
  if (!snapshot) return;
  ui.state = snapshot;
  syncConfig(snapshot);
  syncDevices(snapshot);
  renderChrome();
  const history = Array.isArray(snapshot.history) ? snapshot.history : [];
  const historyKey = history.length + '|' + ((history[0] && history[0].ts) || '') + '|' + ((history[0] && history[0].text) || '');
  const insights = snapshot.insights || null;
  const vocabulary = (insights && insights.vocabulary) || {};
  const vocabWords = Array.isArray(vocabulary.words)
    ? vocabulary.words.map((item) => item && item.word).join(',')
    : '';
  const insightsKey = insights
    ? [
        insights.totals.dictations,
        insights.totals.words,
        insights.pace.avg_wpm,
        insights.pace.sessions_timed,
        insights.pace.best_wpm,
        insights.pace.typing_wpm,
        insights.pace.typing_wpm_source,
        insights.pace.typing_test_at,
        insights.pace.time_saved_seconds,
        insights.activity.streak_days,
        insights.profile.raw_words,
        vocabWords,
        vocabulary.learned || 0,
        (Array.isArray(vocabulary.upgrades) ? vocabulary.upgrades.length : 0),
        (Array.isArray(vocabulary.filler_tips) ? vocabulary.filler_tips.length : 0),
      ].join('|')
    : `none|${snapshot.connected ? 'connected' : 'waiting'}`;
  const historyChanged = historyKey !== ui.historyKey;
  const insightsChanged = insightsKey !== ui.insightsKey;
  if (historyChanged) {
    ui.historyKey = historyKey;
    renderHistoryList();
    renderRecent();
  }
  if (insightsChanged) {
    ui.insightsKey = insightsKey;
    renderInsights();
    renderDictionarySuggestions();
  }
  if (historyChanged || insightsChanged) renderStats();
  handleSpeedDictationState(snapshot);
}

function syncConfig(snapshot) {
  const cfg = snapshot.config;
  if (!cfg) return;
  const serialized = JSON.stringify(cfg);
  if (serialized === ui.configSerialized) return;
  ui.configSerialized = serialized;
  if (!ui.dirty.dictionary) populateDictionary(cfg);
  if (!ui.dirty.snippets) populateSnippets(cfg);
  if (!ui.dirty.shortcuts) populateShortcuts(cfg);
  if (!ui.dirty.settings) populateSettings(cfg);
  populateProfileInputs(cfg);
  if (ui.view === 'insights' && ui.state && ui.state.insights) renderInsights();
}

function syncDevices(snapshot) {
  const devices = Array.isArray(snapshot.devices) ? snapshot.devices : [];
  if (!snapshot.devicesLoaded) return;
  const key = JSON.stringify(devices.map((d) => [d.index, d.name]));
  if (key === ui.devicesKey) return;
  ui.devicesKey = key;
  ui.devices = devices;
  populateDevices();
}

async function refreshDevices(announce = true) {
  try {
    const res = await api.listDevices();
    if (res && res.ok) {
      ui.devices = Array.isArray(res.devices) ? res.devices : [];
      ui.devicesKey = JSON.stringify(ui.devices.map((d) => [d.index, d.name]));
      populateDevices();
      if (announce) {
        showToast(ui.devices.length ? `${ui.devices.length} input device(s) found.` : 'No microphones found.', ui.devices.length ? 'ok' : 'error');
      }
    } else if (announce) {
      showToast((res && res.error) || 'Could not list microphones.', 'error');
    }
  } catch (err) {
    if (announce) showToast(errText(err), 'error');
  }
}

/* ------------------------------ render chrome ------------------------------ */

function enginePillInfo(state) {
  if (!state.connected) {
    if (state.backendStatus === 'fatal') return ['Engine offline', 'error'];
    if (state.backendStatus === 'restarting') return ['Restarting engine…', 'loading'];
    return ['Starting engine…', 'loading'];
  }
  switch (state.engineState) {
    case 'recording': return ['Listening', 'recording'];
    case 'committing': return ['Transcribing', 'committing'];
    case 'inserting': return ['Inserting', 'inserting'];
    default: break;
  }
  if (state.model && state.model.state === 'loading') return ['Loading model…', 'loading'];
  if (state.model && state.model.state === 'error') return ['Model error', 'error'];
  return ['Engine ready', 'ready'];
}

function modelChipInfo(state) {
  if (!state.connected) {
    if (state.backendStatus === 'fatal') return ['Speech engine', 'Offline', 'error'];
    return ['Speech engine', 'Starting…', 'loading'];
  }
  const cfg = state.config || {};
  if (cfg.asr_provider === 'websocket') {
    return ['Remote ASR', 'WebSocket server', state.model.state === 'error' ? 'error' : 'ready'];
  }
  const model = state.model || {};
  const name = model.model || cfg.model || 'Speech model';
  if (model.state === 'loading') return [name, 'Loading model…', 'loading'];
  if (model.state === 'error') return [name, 'Failed to load', 'error'];
  const detail = model.device && model.compute ? `${model.device} · ${model.compute}` : 'On-device';
  return [name, 'Ready · ' + detail, 'ready'];
}

function renderChrome() {
  const state = ui.state;
  if (!state) return;
  const cfg = state.config || {};
  const connected = Boolean(state.connected);
  const engine = state.engineState || 'idle';

  const [pillText, pillState] = enginePillInfo(state);
  $('#enginePill').dataset.state = pillState;
  $('#enginePillText').textContent = pillText;

  const [modelName, modelStatus, modelState] = modelChipInfo(state);
  $('#modelChip').dataset.state = modelState;
  $('#modelName').textContent = modelName;
  $('#modelStatus').textContent = modelStatus;

  const version = (state.appInfo && state.appInfo.version) || '';
  if (version) {
    $('#versionLabel').textContent = 'v' + version;
    $('#aboutVersion').textContent = 'v' + version;
  }
  const engineInfo = state.appInfo && state.appInfo.python
    ? `Local-first dictation · MIT License · core on Python ${state.appInfo.python}`
    : 'Local-first dictation. MIT License.';
  $('#aboutEngine').textContent = engineInfo;

  renderHero(state, cfg, connected, engine);
  renderResult(state);
  renderOnboarding(state);
  renderSettingsInfo(cfg);
  renderUpdateInfo(state);

  const badge = $('#historyBadge');
  badge.hidden = !state.history.length;
  badge.textContent = state.history.length > 999 ? '999+' : String(state.history.length);
}

function heroActionButton(label, cls, action, options = {}) {
  const btn = el('button', 'btn ' + cls, label);
  btn.type = 'button';
  btn.dataset.action = action;
  if (options.disabled) btn.disabled = true;
  return btn;
}

function renderHero(state, cfg, connected, engine) {
  const hero = $('#hero');
  const orb = $('.status-orb', hero);
  const eyebrow = $('#statusEyebrow');
  const title = $('#heroTitle');
  const sub = $('#heroSub');
  const keyRow = $('#heroKeys');
  const actions = $('#heroActions');
  const liveBox = $('#liveBox');

  hero.dataset.state = connected ? engine : 'idle';
  keyRow.textContent = '';
  actions.textContent = '';

  const addKeyGroup = (combo, label) => {
    const group = el('span', 'hero-key-group');
    appendKeycaps(group, combo);
    group.appendChild(el('span', 'sep', label));
    keyRow.appendChild(group);
  };
  addKeyGroup(cfg.hotkey || 'ctrl+alt', 'Hold to talk');
  addKeyGroup(cfg.hands_free_hotkey || 'ctrl+alt+space', 'Hands-free');
  if (cfg.pause_hotkey) addKeyGroup(cfg.pause_hotkey, 'Pause');
  addKeyGroup(cfg.cancel_key || 'esc', 'Cancel');

  if (!connected) {
    const fatal = state.backendStatus === 'fatal';
    eyebrow.textContent = fatal ? 'OFFLINE' : 'STARTING';
    title.textContent = fatal ? 'Speech engine is offline' : 'Starting FreeFlow…';
    sub.textContent = fatal
      ? (state.backendMessage || 'The speech engine stopped. Restart it to dictate again.')
      : 'The local speech engine is starting. This takes a moment.';
    if (fatal) {
      actions.appendChild(heroActionButton('Restart engine', 'primary', 'restart-backend'));
      const open = el('button', 'btn ghost', 'Open settings');
      open.type = 'button';
      open.addEventListener('click', () => switchView('settings'));
      actions.appendChild(open);
    }
    keyRow.hidden = true;
    liveBox.hidden = true;
    return;
  }

  keyRow.hidden = false;

  if (engine === 'recording') {
    if (state.paused) {
      eyebrow.textContent = 'PAUSED';
      title.textContent = 'Recording paused';
      sub.textContent = cfg.pause_hotkey
        ? `Press ${formatCombo(cfg.pause_hotkey)} again to continue, or stop and insert below.`
        : 'Recording is paused. Stop and insert below, or cancel.';
    } else {
      eyebrow.textContent = state.handsFree ? 'HANDS-FREE' : 'LISTENING';
      title.textContent = state.handsFree ? 'Listening hands-free…' : 'Listening…';
      sub.textContent = state.handsFree
        ? 'Speak freely. Press the hands-free keys again or use Stop & insert below.'
        : 'Speak now. Release the push-to-talk keys to insert, or use the controls below.';
    }
    actions.appendChild(heroActionButton('Stop & insert', 'primary', 'stop-insert'));
    actions.appendChild(heroActionButton('Cancel', 'ghost', 'cancel'));
  } else if (engine === 'committing') {
    eyebrow.textContent = 'TRANSCRIBING';
    title.textContent = 'Turning speech into text…';
    sub.textContent = 'This takes a moment. Press the cancel key or Cancel to discard it.';
    actions.appendChild(heroActionButton('Cancel', 'ghost', 'cancel'));
  } else if (engine === 'inserting') {
    eyebrow.textContent = 'INSERTING';
    title.textContent = 'Inserting text…';
    sub.textContent = 'Placing your words in the active app.';
    actions.appendChild(heroActionButton('Cancel', 'ghost', 'cancel'));
  } else {
    eyebrow.textContent = 'READY';
    const firstName = String((cfg.profile && cfg.profile.name) || '').trim().split(/\s+/)[0] || '';
    title.textContent = firstName ? `Ready when you are, ${firstName}` : 'Ready when you are';
    sub.textContent = state.model && state.model.state === 'error'
      ? 'The speech model failed to load. Open Settings to pick another model or check the connection.'
      : 'Click a text box, hold your push-to-talk keys, speak, then release. FreeFlow types the text into that box.';
    const start = heroActionButton('Start hands-free', 'primary', 'start-hands-free');
    start.disabled = Boolean(state.model && state.model.state === 'error');
    actions.appendChild(start);
    const shortcuts = heroActionButton('Change shortcuts', 'ghost', 'goto-shortcuts');
    actions.appendChild(shortcuts);
  }

  const busy = engine === 'recording' || engine === 'committing' || engine === 'inserting';
  liveBox.hidden = !busy;
  if (busy) {
    let label = 'Live transcript';
    let text = state.partial || '';
    if (engine === 'recording') {
      label = state.paused ? 'Paused' : (state.handsFree ? 'Listening · hands-free' : 'Listening');
      if (!text) text = state.paused ? 'Recording is paused.' : 'Speak now…';
    } else if (engine === 'committing') {
      label = 'Transcribing';
      if (!text) text = 'Turning your speech into text…';
    } else {
      label = 'Inserting';
      if (!text) text = state.insertingText || 'Placing text in the active app…';
    }
    $('#liveLabel').textContent = label;
    $('#liveText').textContent = text;
  }

  const notice = $('#noticeBanner');
  let noticeText = '';
  if (connected && state.hotkeyNotice) {
    noticeText = state.hotkeyNotice;
  } else if (connected && cfg.asr_provider === 'local' && state.model && state.model.state === 'error') {
    noticeText = 'Speech model error: ' + (state.model.message || 'The model could not load.') + ' Open Settings to choose another model.';
  }
  notice.textContent = noticeText;
  notice.classList.toggle('hidden', !noticeText);
}

function renderResult(state) {
  const card = $('#resultCard');
  const res = state.lastResult;
  if (!res) {
    card.hidden = true;
    return;
  }
  card.hidden = false;
  const ok = Boolean(res.ok);
  const reinsert = $('#reinsertResult');
  if (reinsert) reinsert.hidden = !ok || !(res.text || '').trim();
  card.classList.toggle('failed', !ok);
  $('#resultTitle').textContent = ok ? 'Last dictation' : 'Last dictation — not inserted';
  const method = formatMethod(res.method);
  const parts = [];
  if (method) parts.push(method);
  if (res.wpm) parts.push(`${Math.round(res.wpm)} wpm`);
  if (res.latency_ms) parts.push(`${res.latency_ms} ms`);
  $('#resultChip').textContent = parts.join(' · ');
  $('#resultText').textContent = res.text || '';
  const note = $('#resultNote');
  const noteText = !ok ? (res.message || 'The text was not pasted. Use Copy to keep it.') : '';
  note.textContent = noteText;
  note.hidden = !noteText;
}

function renderStats() {
  const history = (ui.state && ui.state.history) || [];
  const startOfDay = new Date();
  startOfDay.setHours(0, 0, 0, 0);
  const today = history.filter((entry) => new Date((Number(entry.ts) || 0) * 1000) >= startOfDay);
  const words = today.reduce((sum, entry) => sum + wordCount(entry.text), 0);
  $('#statWords').textContent = String(words);
  $('#statWordsHint').textContent = today.length === 0
    ? 'No dictations yet today'
    : `from ${today.length} dictation${today.length === 1 ? '' : 's'}`;
  $('#statCount').textContent = String(today.length);
  const okEntries = history.filter((entry) => entry.ok && Number(entry.latency_ms) > 0).slice(0, 50);
  if (okEntries.length) {
    const avg = Math.round(okEntries.reduce((sum, entry) => sum + Number(entry.latency_ms), 0) / okEntries.length);
    $('#statSpeed').textContent = avg >= 1000 ? (avg / 1000).toFixed(1) + ' s' : avg + ' ms';
  } else {
    $('#statSpeed').textContent = '—';
  }
  const insights = ui.state && ui.state.insights;
  const pace = insights && insights.pace ? insights.pace : null;
  const paceEl = $('#statPace');
  const paceUnit = $('#statPaceUnit');
  const paceHint = $('#statPaceHint');
  if (!paceEl || !paceUnit || !paceHint) return;
  if (pace && pace.avg_wpm) {
    paceEl.textContent = String(pace.avg_wpm);
    paceUnit.hidden = false;
    const count = Number(pace.sessions_timed) || 0;
    paceHint.textContent = `${count} timed dictation${count === 1 ? '' : 's'}`;
  } else {
    paceEl.textContent = '—';
    paceUnit.hidden = true;
    paceHint.textContent = 'Starts with your next dictation';
  }
}

function emptyBlock(iconKey, title, detail) {
  const box = el('div', 'empty');
  const icon = el('div');
  icon.innerHTML = ICONS[iconKey] || ICONS.mic;
  box.appendChild(icon);
  box.appendChild(el('strong', '', title));
  box.appendChild(el('span', '', detail));
  return box;
}

function renderRecent() {
  const list = $('#recentList');
  const history = (ui.state && ui.state.history) || [];
  list.textContent = '';
  if (!history.length) {
    list.appendChild(emptyBlock('mic', 'No dictations yet', 'Hold your push-to-talk keys in any app. Your words will show up here.'));
    return;
  }
  history.slice(0, 4).forEach((entry) => {
    const row = el('div', 'recent-item');
    const main = el('div', 'recent-main');
    main.appendChild(el('div', 'recent-text', entry.text || '(empty)'));
    const meta = el('div', 'recent-meta');
    meta.appendChild(el('span', '', timeLabel(entry.ts)));
    meta.appendChild(el('span', 'dot-sep'));
    meta.appendChild(el('span', '', entry.app || 'Unknown app'));
    if (entry.wpm) {
      meta.appendChild(el('span', 'dot-sep'));
      meta.appendChild(el('span', '', `${Math.round(entry.wpm)} wpm`));
    }
    if (entry.latency_ms) {
      meta.appendChild(el('span', 'dot-sep'));
      meta.appendChild(el('span', '', `${entry.latency_ms} ms`));
    }
    main.appendChild(meta);
    row.appendChild(main);
    const copy = el('button', 'icon-btn');
    copy.type = 'button';
    copy.title = 'Copy text';
    copy.setAttribute('aria-label', 'Copy text');
    copy.innerHTML = ICONS.copy;
    copy.addEventListener('click', () => copyToClipboard(entry.text || ''));
    row.appendChild(copy);
    list.appendChild(row);
  });
}

/* --------------------------------- insights --------------------------------- */

function fmtInt(value) {
  return Math.round(Number(value) || 0).toLocaleString('en-US');
}

function fmtNumber(value, digits = 1) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (digits <= 0) return String(Math.round(n));
  return n.toFixed(digits).replace(/\.0$/, '');
}

function fmtPercent(value) {
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return '0%';
  return (n >= 10 ? Math.round(n) : Number(n.toFixed(1))) + '%';
}

function fmtShortDuration(seconds) {
  const s = Math.max(0, Number(seconds) || 0);
  if (s < 60) return Math.round(s) + ' s';
  const minutes = s / 60;
  if (minutes < 60) return (minutes >= 10 ? Math.round(minutes) : Number(minutes.toFixed(1))) + ' min';
  const hours = Math.floor(minutes / 60);
  const rest = Math.round(minutes - hours * 60);
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

function dateLabel(iso) {
  const d = new Date(String(iso || '') + 'T00:00:00');
  if (Number.isNaN(d.getTime())) return String(iso || '');
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function hourLabel(hour) {
  const base = ((Math.round(Number(hour) || 0) % 24) + 24) % 24;
  return `${base % 12 || 12} ${base < 12 ? 'am' : 'pm'}`;
}

function periodLabel(period) {
  switch (period) {
    case 'morning': return 'Mornings (5–11 am)';
    case 'afternoon': return 'Afternoons (12–4 pm)';
    case 'evening': return 'Evenings (5–10 pm)';
    case 'night': return 'Nights (11 pm–4 am)';
    default: return '';
  }
}

function plural(n, word) {
  const count = Number(n) || 0;
  return `${fmtInt(count)} ${word}${count === 1 ? '' : 's'}`;
}

function barChart(items, className = '') {
  const wrap = el('div', 'bar-chart' + (className ? ' ' + className : ''));
  const max = Math.max(1, ...items.map((item) => Number(item.value) || 0));
  items.forEach((item) => {
    const col = el('div', 'bar-col');
    if (item.title) col.title = item.title;
    const track = el('div', 'bar-track');
    const fill = el('div', 'bar-fill' + (item.accent ? ' accent' : '') + (item.zero ? ' zero' : ''));
    if (item.zero) fill.style.height = '2px';
    else fill.style.height = Math.max(4, Math.round((Number(item.value) || 0) / max * 100)) + '%';
    track.appendChild(fill);
    col.appendChild(track);
    if (item.label !== undefined) col.appendChild(el('span', 'bar-label', item.label));
    wrap.appendChild(col);
  });
  return wrap;
}

function renderInsights() {
  const body = $('#insightsBody');
  if (!body) return;
  body.textContent = '';
  const data = ui.state && ui.state.insights;
  if (!data) {
    const card = el('div', 'card');
    const connected = Boolean(ui.state && ui.state.connected);
    card.appendChild(connected
      ? emptyBlock('pulse', 'Insights unavailable',
        'FreeFlow could not load your insights right now. Your history is still saved on this PC.')
      : emptyBlock('pulse', 'Waiting for the engine',
        'Your insights will appear here as soon as the speech engine is ready.'));
    body.appendChild(card);
    renderSpeedCard(body);
    return;
  }
  if (!data.has_data) {
    const card = el('div', 'card');
    card.appendChild(emptyBlock('pulse', 'No insights yet',
      'Finish a few dictations and FreeFlow will show your words per minute, activity and talk profile here. Everything stays on this PC.'));
    body.appendChild(card);
    renderSpeedCard(body);
    return;
  }
  const totals = data.totals || {};
  const pace = data.pace || {};
  const activity = data.activity || {};
  const profile = data.profile || {};

  // Summary stats.
  const stats = el('div', 'stats insights-stats');
  const addStat = (label, value, unit, hint, id) => {
    const box = el('div', 'stat');
    box.appendChild(el('span', 'stat-label', label));
    const strong = el('strong');
    const valueEl = el('span', '', value);
    if (id) valueEl.id = id;
    strong.appendChild(valueEl);
    if (unit) strong.appendChild(el('span', 'stat-unit', unit));
    box.appendChild(strong);
    box.appendChild(el('span', 'stat-hint', hint));
    stats.appendChild(box);
  };
  const timedCount = Number(pace.sessions_timed) || 0;
  const hasPace = Boolean(pace.avg_wpm);
  addStat('Avg. pace', hasPace ? String(pace.avg_wpm) : '—', hasPace ? 'wpm' : '',
    hasPace ? `Across ${plural(timedCount, 'timed dictation')}` : 'Appears after a dictation', 'insightPaceValue');
  addStat('Words dictated', fmtInt(totals.words), '',
    totals.failed
      ? `${fmtInt(totals.delivered)} of ${fmtInt(totals.dictations)} inserted`
      : `in ${plural(totals.dictations || 0, 'dictation')}`, 'insightWordsValue');
  addStat('Time saved', timedCount ? fmtShortDuration(pace.time_saved_seconds) : '—', '',
    timedCount
      ? (pace.typing_wpm_source === 'test'
        ? `vs. your ${pace.typing_wpm || 40} wpm typing`
        : `vs. typing at ${pace.typing_wpm || 40} wpm`)
      : 'Needs timed dictations', 'insightSavedValue');
  const streak = Number(activity.streak_days) || 0;
  addStat('Day streak', `${fmtInt(streak)} ${streak === 1 ? 'day' : 'days'}`, '',
    `Best ${fmtInt(activity.longest_streak || 0)} · ${plural(activity.active_days || 0, 'active day')}`, 'insightStreakValue');
  body.appendChild(stats);

  // Typing baseline from the fair speed test (always shown, even without history).
  renderSpeedCard(body);

  // Weekly recap and 8-week trends.
  const trends = data.trends || {};
  const trendWeeks = Array.isArray(trends.weeks) ? trends.weeks : [];
  const recapLines = Array.isArray(trends.recap) ? trends.recap : [];
  if (recapLines.length || trendWeeks.length) {
    const recapCard = el('div', 'card recap-card');
    const recapHead = el('div', 'card-head');
    recapHead.appendChild(el('div', 'card-title', 'Weekly recap'));
    const thisWeek = trends.this_week || {};
    recapHead.appendChild(el('span', 'chip accent', `${fmtInt(thisWeek.dictations || 0)} this week`));
    recapCard.appendChild(recapHead);
    const recapList = el('ul', 'recap-list');
    recapList.id = 'weeklyRecap';
    if (recapLines.length) {
      recapLines.forEach((line) => recapList.appendChild(el('li', '', line)));
    } else {
      recapList.appendChild(el('li', 'muted', 'No dictations yet. Your weekly summary will appear here.'));
    }
    recapCard.appendChild(recapList);
    if (trendWeeks.length) {
      recapCard.appendChild(el('div', 'chart-caption', 'Words per week, last 8 weeks'));
      const trendChart = barChart(trendWeeks.map((week, index) => ({
        value: week.words,
        zero: !week.words,
        accent: index === trendWeeks.length - 1 && week.words > 0,
        label: String(new Date(week.start + 'T00:00:00').getDate()),
        title: `${dateLabel(week.start)}: ${plural(week.words, 'word')}, ${plural(week.dictations, 'dictation')}${week.avg_wpm ? ' · ' + week.avg_wpm + ' wpm' : ''}`,
      })), 'trend-chart');
      trendChart.id = 'trendChart';
      trendChart.setAttribute('role', 'img');
      trendChart.setAttribute('aria-label', 'Words dictated per week over the last 8 weeks');
      recapCard.appendChild(trendChart);
    }
    body.appendChild(recapCard);
  }

  // Pace card.
  const paceCard = el('div', 'card pace-card');
  const paceHead = el('div', 'card-head');
  paceHead.appendChild(el('div', 'card-title', 'Your pace'));
  paceHead.appendChild(el('span', 'chip accent', 'words per minute'));
  paceCard.appendChild(paceHead);
  if (hasPace) {
    const top = el('div', 'pace-top');
    const big = el('div', 'pace-big');
    big.appendChild(el('strong', '', String(pace.avg_wpm)));
    big.appendChild(el('span', '', 'wpm average'));
    top.appendChild(big);
    const scaleMin = 60;
    const scaleMax = 210;
    const pct = Math.max(0, Math.min(100, ((Number(pace.avg_wpm) - scaleMin) / (scaleMax - scaleMin)) * 100));
    const scale = el('div', 'pace-scale');
    scale.setAttribute('role', 'img');
    scale.setAttribute('aria-label', `Average pace ${pace.avg_wpm} words per minute on a ${scaleMin} to ${scaleMax} scale`);
    const track = el('div', 'pace-track');
    const marker = el('span', 'pace-marker');
    marker.style.left = pct.toFixed(1) + '%';
    marker.title = `${pace.avg_wpm} wpm average`;
    track.appendChild(marker);
    scale.appendChild(track);
    const ticks = el('div', 'pace-ticks');
    [60, 90, 120, 150, 180, 210].forEach((tick) => ticks.appendChild(el('span', '', String(tick))));
    scale.appendChild(ticks);
    top.appendChild(scale);
    paceCard.appendChild(top);

    const facts = el('div', 'pace-facts');
    const addFact = (label, value) => {
      const fact = el('div', 'pace-fact');
      fact.appendChild(el('span', '', label));
      fact.appendChild(el('strong', '', value));
      facts.appendChild(fact);
    };
    addFact('Median', `${pace.median_wpm} wpm`);
    addFact('Fastest', `${pace.best_wpm} wpm`);
    addFact('Latest', `${pace.last_wpm} wpm`);
    addFact('Avg. dictation', `${fmtNumber(pace.avg_words_per_dictation)} words`);
    paceCard.appendChild(facts);

    const wpmHistory = Array.isArray(pace.wpm_history) ? pace.wpm_history.slice(-16) : [];
    if (wpmHistory.length) {
      paceCard.appendChild(el('div', 'chart-caption', wpmHistory.length === 1
        ? 'Latest timed dictation'
        : `Last ${wpmHistory.length} timed dictations, oldest to newest`));
      const chart = barChart(wpmHistory.map((item, index) => ({
        value: item.wpm,
        accent: index === wpmHistory.length - 1,
        title: `${item.wpm} wpm · ${item.words} word${item.words === 1 ? '' : 's'}${item.app ? ' · ' + item.app : ''} · ${timeLabel(item.ts)}`,
      })), 'pace-chart');
      chart.id = 'paceChart';
      chart.setAttribute('role', 'img');
      chart.setAttribute('aria-label', `Words per minute for the last ${wpmHistory.length} timed dictations`);
      paceCard.appendChild(chart);
    }
  } else {
    const note = el('div', 'insights-empty-line');
    note.appendChild(el('strong', '', 'No timed dictations yet'));
    note.appendChild(el('span', '',
      'FreeFlow now measures how long you speak. Your words per minute will appear here after your next dictation. Older history entries have no timing, so they do not count for pace.'));
    paceCard.appendChild(note);
  }
  body.appendChild(paceCard);

  // Talk profile card.
  const profileCard = el('div', 'card profile-card');
  const profileHead = el('div', 'card-head');
  profileHead.appendChild(el('div', 'card-title', 'Your talk profile'));
  profileHead.appendChild(el('span', 'chip', `Based on ${plural(profile.raw_words || 0, 'spoken word')}`));
  profileCard.appendChild(profileHead);
  const summary = el('p', 'profile-summary', profile.summary || 'Your talk profile grows as you dictate.');
  summary.id = 'profileSummary';
  profileCard.appendChild(summary);
  if (Number(profile.words_analyzed) < 30) {
    profileCard.appendChild(el('p', 'hint profile-small', 'A small sample so far. The profile gets better as you dictate more.'));
  }
  const traitBox = el('div', 'trait-list');
  traitBox.id = 'profileTraits';
  (profile.traits || []).forEach((trait) => {
    const row = el('div', 'trait');
    row.appendChild(el('span', 'trait-label', trait.label));
    row.appendChild(el('span', 'trait-detail', trait.detail));
    traitBox.appendChild(row);
  });
  if (traitBox.children.length) profileCard.appendChild(traitBox);

  const metrics = el('div', 'profile-metrics');
  const addMetric = (label, value, hint) => {
    const box = el('div', 'profile-metric');
    box.appendChild(el('span', '', label));
    box.appendChild(el('strong', '', value));
    box.appendChild(el('small', '', hint));
    metrics.appendChild(box);
  };
  addMetric('Avg. sentence', profile.avg_sentence_words != null ? `${fmtNumber(profile.avg_sentence_words)} words` : '—', 'per sentence');
  addMetric('Questions', fmtPercent(profile.question_rate), 'of sentences');
  addMetric('Fillers', fmtNumber(profile.filler_rate), 'per 100 spoken words');
  addMetric('Vocabulary variety', fmtPercent(profile.vocabulary_richness), `${fmtInt(profile.unique_words)} unique words`);
  addMetric('Polite words', fmtNumber(profile.polite_rate), 'per 100 words');
  addMetric('Hedges', fmtNumber(profile.hedge_rate), 'like “maybe”, “I think”');
  profileCard.appendChild(metrics);

  const wordsBlock = el('div', 'profile-block');
  wordsBlock.appendChild(el('div', 'profile-block-title', 'Words you use most'));
  const wordWrap = el('div', 'word-chips');
  wordWrap.id = 'topWords';
  (profile.top_words || []).forEach((item) => {
    const chip = el('span', 'word-chip');
    chip.appendChild(el('strong', '', item.word));
    chip.appendChild(el('em', '', String(item.count)));
    wordWrap.appendChild(chip);
  });
  if (!wordWrap.children.length) wordWrap.appendChild(el('span', 'hint', 'Not enough text yet.'));
  wordsBlock.appendChild(wordWrap);
  profileCard.appendChild(wordsBlock);

  const lists = el('div', 'profile-lists');
  const phraseBlock = el('div', 'profile-block');
  phraseBlock.appendChild(el('div', 'profile-block-title', 'Repeated phrases'));
  const phraseList = el('ul', 'plain-list');
  phraseList.id = 'topPhrases';
  (profile.repeated_phrases || []).forEach((item) => {
    const li = el('li');
    li.appendChild(el('span', '', item.phrase));
    li.appendChild(el('em', '', '×' + item.count));
    phraseList.appendChild(li);
  });
  if (!phraseList.children.length) phraseList.appendChild(el('li', 'muted', 'No repeated phrases yet.'));
  phraseBlock.appendChild(phraseList);
  lists.appendChild(phraseBlock);

  const fillerBlock = el('div', 'profile-block');
  fillerBlock.appendChild(el('div', 'profile-block-title', 'Fillers in raw speech'));
  const fillerList = el('ul', 'plain-list');
  fillerList.id = 'topFillers';
  (profile.fillers || []).forEach((item) => {
    const li = el('li');
    li.appendChild(el('span', '', item.word));
    li.appendChild(el('em', '', '×' + item.count));
    fillerList.appendChild(li);
  });
  if (!fillerList.children.length) fillerList.appendChild(el('li', 'muted', 'No filler words found.'));
  fillerBlock.appendChild(fillerList);
  lists.appendChild(fillerBlock);
  profileCard.appendChild(lists);
  body.appendChild(profileCard);

  // Grow your vocabulary card (from the talk profile and top words).
  renderVocabularyCard(body);

  // Activity and apps.
  const cols = el('div', 'insights-cols');
  const activityCard = el('div', 'card activity-card');
  const activityHead = el('div', 'card-head');
  activityHead.appendChild(el('div', 'card-title', 'Activity'));
  activityHead.appendChild(el('span', 'chip', activity.active_days ? plural(activity.active_days, 'active day') : 'No activity'));
  activityCard.appendChild(activityHead);
  const daily = Array.isArray(activity.daily) ? activity.daily : [];
  const dailyChart = barChart(daily.map((day, index) => ({
    value: day.words,
    zero: !day.words,
    accent: index === daily.length - 1 && day.words > 0,
    label: String(new Date(day.date + 'T00:00:00').getDate()),
    title: `${dateLabel(day.date)}: ${plural(day.words, 'word')}, ${plural(day.dictations, 'dictation')}`,
  })), 'activity-chart');
  dailyChart.id = 'activityChart';
  dailyChart.setAttribute('role', 'img');
  dailyChart.setAttribute('aria-label', 'Words dictated per day over the last 14 days');
  activityCard.appendChild(dailyChart);
  const actFacts = el('div', 'activity-facts');
  const addActFact = (label, value) => {
    const fact = el('div', 'activity-fact');
    fact.appendChild(el('span', '', label));
    fact.appendChild(el('strong', '', value));
    actFacts.appendChild(fact);
  };
  if (activity.best_day) {
    addActFact('Peak day', `${dateLabel(activity.best_day.date)} · ${plural(activity.best_day.words, 'word')}`);
  }
  if (activity.peak_period) addActFact('Most active', periodLabel(activity.peak_period));
  if (activity.peak_hour !== null && activity.peak_hour !== undefined) {
    addActFact('Peak time', hourLabel(activity.peak_hour));
  }
  activityCard.appendChild(actFacts);
  cols.appendChild(activityCard);

  const appsCard = el('div', 'card apps-card');
  const appsHead = el('div', 'card-head');
  appsHead.appendChild(el('div', 'card-title', 'Where you dictate'));
  const apps = Array.isArray(activity.top_apps) ? activity.top_apps : [];
  appsHead.appendChild(el('span', 'chip', plural(apps.length, 'app')));
  appsCard.appendChild(appsHead);
  const appList = el('div', 'app-list');
  appList.id = 'topApps';
  const maxAppWords = Math.max(1, ...apps.map((app) => Number(app.words) || 0));
  apps.forEach((app) => {
    const row = el('div', 'app-row');
    const head = el('div', 'app-row-head');
    head.appendChild(el('span', 'app-name', app.app));
    head.appendChild(el('span', 'app-meta', `${plural(app.words, 'word')} · ${plural(app.dictations, 'dictation')}`));
    row.appendChild(head);
    const track = el('div', 'app-bar-track');
    const fill = el('div', 'app-bar-fill');
    fill.style.width = Math.max(4, Math.round((Number(app.words) || 0) / maxAppWords * 100)) + '%';
    track.appendChild(fill);
    row.appendChild(track);
    appList.appendChild(row);
  });
  if (!apps.length) appList.appendChild(el('p', 'hint', 'No app data yet.'));
  appsCard.appendChild(appList);
  cols.appendChild(appsCard);
  body.appendChild(cols);

  body.appendChild(el('p', 'hint insights-note',
    'Insights use only your saved history on this PC. Word counts are estimates. The talk profile uses simple rules, not an AI model, and its word lists are tuned for English.'));
}

function renderVocabularyCard(body) {
  const state = ui.state;
  const data = state && state.insights && state.insights.vocabulary;
  if (!data) return;
  const card = el('div', 'card vocab-card');
  card.id = 'vocabCard';
  const head = el('div', 'card-head');
  head.appendChild(el('div', 'card-title', 'Grow your vocabulary'));
  head.appendChild(el('span', 'chip accent', 'From your Insights'));
  card.appendChild(head);
  card.appendChild(el('p', 'hint', 'Words picked from your talk profile. It stays on this PC and uses simple rules, not an AI model.'));

  const wordsBlock = el('div', 'profile-block');
  wordsBlock.appendChild(el('div', 'profile-block-title', 'Words to try today'));
  const wordList = el('div', 'vocab-words');
  wordList.id = 'vocabWords';
  const words = Array.isArray(data.words) ? data.words : [];
  if (!words.length) {
    wordList.appendChild(el('span', 'hint', 'You already know every word in the list. Great work!'));
  }
  words.forEach((item) => {
    const row = el('div', 'vocab-word');
    const copy = el('div', 'vocab-copy');
    copy.appendChild(el('strong', 'vocab-word-name', item.word));
    if (item.meaning) copy.appendChild(el('span', 'vocab-meaning', item.meaning));
    if (item.example) copy.appendChild(el('em', 'vocab-example', item.example));
    row.appendChild(copy);
    const btn = el('button', 'btn ghost small vocab-add');
    btn.type = 'button';
    btn.textContent = '+ Add to dictionary';
    btn.title = `Add ${item.word} to your dictionary so FreeFlow knows it`;
    btn.addEventListener('click', async () => {
      if (!ui.state || !ui.state.config) return;
      const word = String(item.word || '').trim();
      if (!word) return;
      const dictionary = { ...(ui.state.config.dictionary || {}) };
      const exists = Object.entries(dictionary).some(([key, value]) =>
        String(key).trim().toLowerCase() === word.toLowerCase() || String(value).trim().toLowerCase() === word.toLowerCase());
      if (!exists) dictionary[word] = word;
      btn.disabled = true;
      try {
        const saved = await saveConfigFor('dictionary', { ...ui.state.config, dictionary }, `Added “${word}” to your dictionary.`);
        if (saved) renderInsights();
        else btn.disabled = false;
      } catch (err) {
        btn.disabled = false;
        showToast(errText(err), 'error');
      }
    });
    row.appendChild(btn);
    wordList.appendChild(row);
  });
  wordsBlock.appendChild(wordList);
  card.appendChild(wordsBlock);

  const upgrades = Array.isArray(data.upgrades) ? data.upgrades : [];
  const fillerTips = Array.isArray(data.filler_tips) ? data.filler_tips : [];
  const cols = el('div', 'vocab-lists');
  const upgradeBlock = el('div', 'profile-block');
  upgradeBlock.appendChild(el('div', 'profile-block-title', 'Better words for words you use'));
  const upgradeList = el('ul', 'plain-list');
  upgradeList.id = 'vocabUpgrades';
  upgrades.forEach((item) => {
    if (!item || !item.tip) return;
    upgradeList.appendChild(el('li', '', item.tip));
  });
  if (!upgradeList.children.length) {
    upgradeList.appendChild(el('li', 'muted', 'No word swaps yet. Use a common word a few times and check back.'));
  }
  upgradeBlock.appendChild(upgradeList);
  cols.appendChild(upgradeBlock);

  const fillerBlock = el('div', 'profile-block');
  fillerBlock.appendChild(el('div', 'profile-block-title', 'Filler swaps'));
  const fillerList = el('ul', 'plain-list');
  fillerList.id = 'vocabFillers';
  fillerTips.forEach((item) => {
    if (!item || !item.line) return;
    fillerList.appendChild(el('li', '', item.line));
  });
  if (!fillerList.children.length) {
    fillerList.appendChild(el('li', 'muted', 'No filler swaps found.'));
  }
  fillerBlock.appendChild(fillerList);
  cols.appendChild(fillerBlock);
  card.appendChild(cols);

  body.appendChild(card);
}

function renderSpeedCard(body) {
  const state = ui.state;
  if (!state || !body) return;
  const cfg = state.config || {};
  const record = cfg.speed_test && typeof cfg.speed_test === 'object' ? cfg.speed_test : null;
  const typing = record && record.typing ? record.typing : null;
  const voice = record && record.voice ? record.voice : null;
  const pace = state.insights && state.insights.pace ? state.insights.pace : null;
  const card = el('div', 'card speed-card');
  card.id = 'speedCard';
  const head = el('div', 'card-head');
  head.appendChild(el('div', 'card-title', 'Typing vs. FreeFlow'));
  head.appendChild(el('span', 'chip accent', 'Fair speed test'));
  card.appendChild(head);
  card.appendChild(el('p', 'hint',
    'Type one passage, then say the same passage with FreeFlow. Both rounds use the same words and the same scoring. Use your real typing speed instead of the average 40 wpm for Time saved.'));
  const grid = el('div', 'speed-card-grid');
  const addMetric = (label, value, unit, hint, valueId) => {
    const box = el('div', 'speed-metric');
    box.appendChild(el('span', '', label));
    const strong = el('strong');
    const valueEl = el('span', '', value);
    valueEl.id = valueId;
    strong.appendChild(valueEl);
    if (unit) strong.appendChild(el('small', '', unit));
    box.appendChild(strong);
    box.appendChild(el('div', 'hint', hint));
    grid.appendChild(box);
  };
  let typingHint = 'Not tested yet. Insights uses the default 40 wpm.';
  if (typing) {
    const testedDay = new Date((Number(record.taken_at) || 0) * 1000).toISOString().slice(0, 10);
    typingHint = `${fmtPercent(typing.accuracy)} accuracy · tested ${dateLabel(testedDay)}`;
  }
  addMetric('Your typing speed', typing ? String(typing.wpm) : '—', typing ? 'wpm' : '', typingHint, 'speedTypingValue');
  let voiceHint = 'Not tested yet.';
  if (voice) voiceHint = `${fmtPercent(voice.accuracy)} accuracy · ${fmtSeconds(voice.ms)} speaking`;
  else if (pace && pace.avg_wpm) voiceHint = `Not tested yet. Your recent average dictation pace is ${pace.avg_wpm} wpm.`;
  addMetric('Your FreeFlow voice', voice ? String(voice.wpm) : '—', voice ? 'wpm' : '', voiceHint, 'speedVoiceValue');
  card.appendChild(grid);

  const baseline = el('p', 'speed-baseline');
  baseline.id = 'speedBaselineText';
  const usingTest = Number(cfg.typing_wpm) > 0;
  if (usingTest) {
    baseline.textContent = `Time saved uses your tested typing speed of ${Number(cfg.typing_wpm)} wpm instead of the default 40 wpm.`;
  } else if (typing) {
    baseline.textContent = `Time saved uses the default 40 wpm. Your tested typing speed (${typing.wpm} wpm) is saved and ready to use.`;
  } else {
    baseline.textContent = 'Time saved uses the default 40 wpm typing average.';
  }
  card.appendChild(baseline);

  const actions = el('div', 'speed-card-actions');
  const testBtn = el('button', 'btn primary small', typing ? 'Test again' : 'Test my speed');
  testBtn.type = 'button';
  testBtn.id = 'speedStartBtn';
  testBtn.addEventListener('click', () => startSpeedTest());
  actions.appendChild(testBtn);
  if (typing && usingTest) {
    const defaultBtn = el('button', 'btn ghost small', 'Use default 40 wpm');
    defaultBtn.type = 'button';
    defaultBtn.id = 'speedDefaultBtn';
    defaultBtn.addEventListener('click', () => setTypingBaseline(0, 'Time saved will use the default 40 wpm.'));
    actions.appendChild(defaultBtn);
  }
  if (typing && !usingTest) {
    const useBtn = el('button', 'btn ghost small', `Use my tested ${typing.wpm} wpm`);
    useBtn.type = 'button';
    useBtn.id = 'speedUseTestBtn';
    useBtn.addEventListener('click', () => setTypingBaseline(typing.wpm, `Time saved will use your tested ${typing.wpm} wpm.`));
    actions.appendChild(useBtn);
  }
  card.appendChild(actions);
  body.appendChild(card);
}

/* --------------------------------- history --------------------------------- */

function renderHistoryList() {
  const list = $('#historyList');
  const history = (ui.state && ui.state.history) || [];
  const query = ui.historySearch.trim().toLowerCase();
  const filtered = query
    ? history.filter((entry) => `${entry.text || ''} ${entry.app || ''}`.toLowerCase().includes(query))
    : history;
  const count = $('#historyCount');
  count.textContent = query
    ? `${filtered.length} of ${history.length}`
    : `${history.length} dictation${history.length === 1 ? '' : 's'}`;
  $('#clearHistory').disabled = history.length === 0;
  list.textContent = '';
  if (!filtered.length) {
    list.appendChild(history.length
      ? emptyBlock('search', 'No matches', `No transcripts match “${ui.historySearch.trim()}”.`)
      : emptyBlock('clip', 'Nothing here yet', 'Finish a dictation and it will appear in this local list.'));
    return;
  }
  filtered.forEach((entry) => {
    const item = el('article', 'history-item');
    const meta = el('div', 'history-meta');
    meta.appendChild(el('span', 'history-time', timeLabel(entry.ts)));
    meta.appendChild(el('span', 'chip accent', entry.app || 'Unknown app'));
    if (entry.ok === false) {
      meta.appendChild(el('span', 'chip warn', 'Not inserted'));
    }
    if (entry.wpm) {
      meta.appendChild(el('span', 'chip ok', `${Math.round(entry.wpm)} wpm`));
    }
    if (entry.latency_ms) {
      meta.appendChild(el('span', 'chip', `${entry.latency_ms} ms`));
    }
    const reuse = el('button', 'icon-btn');
    reuse.type = 'button';
    reuse.title = 'Insert again';
    reuse.setAttribute('aria-label', 'Insert again');
    reuse.innerHTML = ICONS.reuse;
    reuse.addEventListener('click', () => reinsertText(entry.text || ''));
    meta.appendChild(reuse);
    const copy = el('button', 'icon-btn');
    copy.type = 'button';
    copy.title = 'Copy text';
    copy.setAttribute('aria-label', 'Copy text');
    copy.innerHTML = ICONS.copy;
    copy.addEventListener('click', () => copyToClipboard(entry.text || ''));
    meta.appendChild(copy);
    item.appendChild(meta);
    item.appendChild(el('p', 'history-text', entry.text || '(empty)'));
    list.appendChild(item);
  });
}

function bindHistory() {
  $('#historySearch').addEventListener('input', (event) => {
    ui.historySearch = event.target.value;
    renderHistoryList();
  });
  $('#clearHistory').addEventListener('click', async () => {
    try {
      const confirmed = await api.confirm(
        'Clear all dictation history?',
        'This removes every saved transcript from this PC. It cannot be undone.',
        'Clear history',
      );
      if (!confirmed) return;
      const res = await api.clearHistory();
      if (res && res.ok) {
        showToast('History cleared');
        renderHistoryList();
      } else {
        showToast((res && res.error) || 'Could not clear history.', 'error');
      }
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
}

function bindHome() {
  $('#heroActions').addEventListener('click', async (event) => {
    const btn = event.target.closest('button[data-action]');
    if (!btn) return;
    const action = btn.dataset.action;
    if (action === 'goto-shortcuts') {
      switchView('shortcuts');
      return;
    }
    try {
      const res = await api.action(action);
      if (res && res.ok === false) showToast(res.error || 'Could not run that action.', 'error');
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
  $('#viewAllHistory').addEventListener('click', () => switchView('history'));
  $('#copyResult').addEventListener('click', () => {
    const res = ui.state && ui.state.lastResult;
    if (res) copyToClipboard(res.text || '');
  });
  $('#reinsertResult').addEventListener('click', () => {
    const res = ui.state && ui.state.lastResult;
    if (res) reinsertText(res.text || '');
  });
  bindOnboarding();
}

/* -------------------------------- dictionary -------------------------------- */

function markDirty(kind) {
  ui.dirty[kind] = true;
  const map = {
    dictionary: '#saveDictionary',
    snippets: '#saveSnippets',
    shortcuts: '#saveShortcuts',
    settings: '#saveSettings',
  };
  const btn = $(map[kind]);
  if (btn) btn.classList.add('dirty');
}

function clearDirty(kind) {
  ui.dirty[kind] = false;
  const map = {
    dictionary: '#saveDictionary',
    snippets: '#saveSnippets',
    shortcuts: '#saveShortcuts',
    settings: '#saveSettings',
  };
  const btn = $(map[kind]);
  if (btn) btn.classList.remove('dirty');
}

async function saveConfigFor(kind, newConfig, successMessage) {
  const res = await api.updateConfig(newConfig);
  if (!res || !res.ok) {
    showToast((res && res.error) || 'Could not save.', 'error');
    return false;
  }
  clearDirty(kind);
  const cfg = res.config || newConfig;
  if (ui.state) ui.state.config = cfg;
  ui.configSerialized = JSON.stringify(cfg);
  if (kind === 'dictionary') populateDictionary(cfg);
  if (kind === 'snippets') populateSnippets(cfg);
  if (kind === 'shortcuts') populateShortcuts(cfg);
  if (kind === 'settings') populateSettings(cfg);
  renderChrome();
  showToast(successMessage);
  return true;
}

function makeDeleteButton(onClick) {
  const btn = el('button', 'icon-btn danger');
  btn.type = 'button';
  btn.title = 'Remove';
  btn.setAttribute('aria-label', 'Remove row');
  btn.innerHTML = ICONS.trash;
  btn.addEventListener('click', onClick);
  return btn;
}

function addDictRow(key = '', value = '') {
  const row = el('div', 'row dict-grid');
  const keyInput = el('input');
  keyInput.type = 'text';
  keyInput.placeholder = 'e.g. kuber netties';
  keyInput.maxLength = 60;
  keyInput.autocomplete = 'off';
  keyInput.spellcheck = false;
  keyInput.value = key;
  keyInput.setAttribute('aria-label', 'Heard as');
  const valInput = el('input');
  valInput.type = 'text';
  valInput.placeholder = 'e.g. Kubernetes';
  valInput.maxLength = 60;
  valInput.autocomplete = 'off';
  valInput.spellcheck = false;
  valInput.value = value;
  valInput.setAttribute('aria-label', 'Write as');
  row.appendChild(keyInput);
  row.appendChild(valInput);
  row.appendChild(makeDeleteButton(() => {
    row.remove();
    markDirty('dictionary');
  }));
  $('#dictRows').appendChild(row);
}

function populateDictionary(cfg) {
  const rows = $('#dictRows');
  rows.textContent = '';
  const entries = Object.entries((cfg && cfg.dictionary) || {});
  if (!entries.length) {
    addDictRow('', '');
    return;
  }
  entries.forEach(([key, value]) => addDictRow(key, key === value ? '' : value));
}

function readDictionary() {
  const result = {};
  $$('#dictRows .row').forEach((row) => {
    const inputs = $$('input', row);
    const key = inputs[0].value.trim();
    const value = inputs[1].value.trim() || key;
    if (key) result[key] = value;
  });
  return result;
}

function renderDictionarySuggestions() {
  const wrap = $('#dictSuggestions');
  if (!wrap) return;
  wrap.textContent = '';
  const data = ui.state && ui.state.insights && ui.state.insights.dictionary_suggestions;
  const items = Array.isArray(data) ? data : [];
  const count = $('#dictSuggestionsCount');
  if (count) count.textContent = String(items.length);
  if (!items.length) {
    wrap.appendChild(el('span', 'hint', 'No suggestions yet. Names, acronyms and mixed-case terms appear here after you use them more than once.'));
    return;
  }
  const existing = new Set();
  Object.entries((ui.state && ui.state.config && ui.state.config.dictionary) || {}).forEach(([key, value]) => {
    existing.add(String(key).trim().toLowerCase());
    existing.add(String(value).trim().toLowerCase());
  });
  items.forEach((item) => {
    const word = String(item.word || '');
    if (!word || existing.has(word.toLowerCase())) return;
    const btn = el('button', 'suggest-chip');
    btn.type = 'button';
    btn.title = `Add ${word} to the dictionary`;
    btn.appendChild(el('strong', '', word));
    btn.appendChild(el('em', '', ` ${fmtInt(item.count)}× · ${plural(item.dictations, 'dictation')}`));
    btn.appendChild(el('span', 'suggest-add', '+ Add'));
    btn.addEventListener('click', () => {
      const rowsNow = $$('#dictRows .row').map((row) => { const input = $('input', row); return input ? input.value.trim().toLowerCase() : ''; }).filter(Boolean);
      if (!rowsNow.includes(word.toLowerCase())) addDictRow(word, '');
      markDirty('dictionary');
      btn.remove();
      const left = wrap.querySelectorAll('.suggest-chip').length;
      if (count) count.textContent = String(left);
      if (!left) wrap.appendChild(el('span', 'hint', 'All suggestions added. Save the dictionary to keep them.'));
    });
    wrap.appendChild(btn);
  });
  if (!wrap.children.length) {
    wrap.appendChild(el('span', 'hint', 'All suggestions are already in your dictionary.'));
  }
}

function bindDictionary() {
  $('#addDictRow').addEventListener('click', () => {
    addDictRow('', '');
    markDirty('dictionary');
    const rows = $$('#dictRows .row');
    const last = rows[rows.length - 1];
    const input = last && $('input', last);
    if (input) input.focus();
  });
  $('#dictRows').addEventListener('input', () => markDirty('dictionary'));
  $('#saveDictionary').addEventListener('click', async () => {
    if (!ui.state || !ui.state.config) return;
    try {
      await saveConfigFor('dictionary', { ...ui.state.config, dictionary: readDictionary() }, 'Dictionary saved');
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
}

/* --------------------------------- snippets --------------------------------- */

function autoGrow(textarea) {
  textarea.style.height = 'auto';
  const full = textarea.scrollHeight;
  textarea.style.height = Math.min(200, Math.max(62, full)) + 'px';
  textarea.style.overflowY = full > 200 ? 'auto' : 'hidden';
}

function addSnippetRow(trigger = '', expansion = '') {
  const row = el('div', 'row snip-grid');
  const triggerInput = el('input');
  triggerInput.type = 'text';
  triggerInput.placeholder = 'my email';
  triggerInput.maxLength = 60;
  triggerInput.autocomplete = 'off';
  triggerInput.spellcheck = false;
  triggerInput.value = trigger;
  triggerInput.setAttribute('aria-label', 'When you say');
  const expansionInput = el('textarea');
  expansionInput.rows = 2;
  expansionInput.placeholder = 'alex@example.com';
  expansionInput.spellcheck = false;
  expansionInput.value = expansion;
  expansionInput.setAttribute('aria-label', 'Write this');
  expansionInput.addEventListener('input', () => autoGrow(expansionInput));
  row.appendChild(triggerInput);
  row.appendChild(expansionInput);
  row.appendChild(makeDeleteButton(() => {
    row.remove();
    markDirty('snippets');
  }));
  $('#snippetRows').appendChild(row);
  if (expansion) requestAnimationFrame(() => autoGrow(expansionInput));
}

function populateSnippets(cfg) {
  const rows = $('#snippetRows');
  rows.textContent = '';
  ui.snippetSearch = '';
  const search = $('#snippetSearch');
  if (search) search.value = '';
  const entries = Object.entries((cfg && cfg.snippets) || {});
  if (!entries.length) {
    addSnippetRow('', '');
    filterSnippetRows();
    return;
  }
  entries.forEach(([trigger, expansion]) => addSnippetRow(trigger, expansion));
  filterSnippetRows();
}

function filterSnippetRows() {
  const query = ui.snippetSearch.trim().toLowerCase();
  const rows = $$('#snippetRows .row');
  let shown = 0;
  rows.forEach((row) => {
    const trigger = ($('input', row) ? $('input', row).value : '').toLowerCase();
    const expansion = ($('textarea', row) ? $('textarea', row).value : '').toLowerCase();
    const match = !query || trigger.includes(query) || expansion.includes(query);
    row.hidden = !match;
    if (match) shown += 1;
  });
  const count = $('#snippetCount');
  if (count) count.textContent = query ? `${shown} of ${rows.length}` : `${rows.length} snippet${rows.length === 1 ? '' : 's'}`;
}

function readSnippets() {
  const result = {};
  $$('#snippetRows .row').forEach((row) => {
    const trigger = $('input', row).value.trim();
    const expansion = $('textarea', row).value.replace(/^\s+|\s+$/g, '');
    if (trigger && expansion) result[trigger] = expansion;
  });
  return result;
}

function bindSnippets() {
  $('#addSnippetRow').addEventListener('click', () => {
    addSnippetRow('', '');
    markDirty('snippets');
    filterSnippetRows();
    const rows = $$('#snippetRows .row');
    const last = rows[rows.length - 1];
    const input = last && $('input', last);
    if (input) input.focus();
  });
  $('#snippetSearch').addEventListener('input', (event) => {
    ui.snippetSearch = event.target.value;
    filterSnippetRows();
  });
  $('#snippetRows').addEventListener('input', () => {
    markDirty('snippets');
    filterSnippetRows();
  });
  $('#saveSnippets').addEventListener('click', async () => {
    if (!ui.state || !ui.state.config) return;
    try {
      await saveConfigFor('snippets', { ...ui.state.config, snippets: readSnippets() }, 'Snippets saved');
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
}

/* --------------------------------- shortcuts --------------------------------- */

const SHORTCUT_DEFS = [
  { key: 'hotkey', title: 'Push-to-talk', kind: 'combo', desc: 'Hold the keys while you speak, then release to insert the text.' },
  { key: 'hands_free_hotkey', title: 'Hands-free', kind: 'combo', desc: 'Press once to start recording. Press again to stop and insert.' },
  { key: 'pause_hotkey', title: 'Pause hands-free', kind: 'combo', desc: 'While recording hands-free, pause or resume the microphone.' },
  { key: 'cancel_key', title: 'Cancel', kind: 'single', desc: 'Discard the recording, or stop a transcription before it is inserted.' },
];

const DEFAULT_SHORTCUTS = {
  hotkey: 'ctrl+alt',
  hands_free_hotkey: 'ctrl+alt+space',
  pause_hotkey: 'ctrl+shift+p',
  cancel_key: 'esc',
  short_tap_ms: 500,
  cancel_window_ms: 1000,
};

function populateShortcuts(cfg) {
  ui.shortcutDraft = {
    hotkey: cfg.hotkey,
    hands_free_hotkey: cfg.hands_free_hotkey,
    pause_hotkey: cfg.pause_hotkey !== undefined ? cfg.pause_hotkey : 'ctrl+shift+p',
    cancel_key: cfg.cancel_key,
    short_tap_ms: cfg.short_tap_ms,
    cancel_window_ms: cfg.cancel_window_ms,
  };
  renderShortcutCards();
  setShortcutSliders();
}

function setShortcutSliders() {
  if (!ui.shortcutDraft) return;
  const shortTap = $('#shortTap');
  const cancelWindow = $('#cancelWindow');
  shortTap.value = String(ui.shortcutDraft.short_tap_ms);
  cancelWindow.value = String(ui.shortcutDraft.cancel_window_ms);
  $('#shortTapOut').textContent = `${ui.shortcutDraft.short_tap_ms} ms`;
  $('#cancelWindowOut').textContent = `${ui.shortcutDraft.cancel_window_ms} ms`;
}

function renderShortcutCards() {
  const grid = $('#shortcutGrid');
  grid.textContent = '';
  if (!ui.shortcutDraft) return;
  const conflict = ui.shortcutDraft.hotkey === ui.shortcutDraft.hands_free_hotkey;
  SHORTCUT_DEFS.forEach((def) => {
    const card = el('div', 'shortcut-card' + (conflict && def.kind === 'combo' ? ' conflict' : ''));
    card.appendChild(el('div', 'sc-title', def.title));
    card.appendChild(el('div', 'sc-desc', def.desc));
    const keys = el('div', 'sc-keys');
    fillKeycaps(keys, ui.shortcutDraft[def.key]);
    card.appendChild(keys);
    const change = el('button', 'btn ghost small', 'Change');
    change.type = 'button';
    change.dataset.capture = def.key;
    change.addEventListener('click', () => openCapture(def));
    card.appendChild(change);
    grid.appendChild(card);
  });
  const note = $('#shortcutConflict');
  if (note) note.hidden = !conflict;
}

const MOD_CODES = {
  ControlLeft: 'ctrl', ControlRight: 'ctrl', AltLeft: 'alt', AltRight: 'alt',
  ShiftLeft: 'shift', ShiftRight: 'shift', MetaLeft: 'win', MetaRight: 'win',
  OSLeft: 'win', OSRight: 'win', Control: 'ctrl', Alt: 'alt', Shift: 'shift', Meta: 'win',
};

function keyFromCode(code, key) {
  if (MOD_CODES[code]) return MOD_CODES[code];
  if (/^Key[A-Z]$/.test(code)) return code.slice(3).toLowerCase();
  if (/^Digit[0-9]$/.test(code)) return code.slice(5);
  if (/^Numpad[0-9]$/.test(code)) return code.slice(6);
  if (/^F([1-9]|1[0-9]|2[0-4])$/.test(code)) return code.toLowerCase();
  const named = {
    Space: 'space', Escape: 'esc', Enter: 'enter', NumpadEnter: 'enter', Tab: 'tab',
    Backspace: 'backspace', Delete: 'delete', ArrowUp: 'up', ArrowDown: 'down',
    ArrowLeft: 'left', ArrowRight: 'right', Insert: 'insert', Home: 'home', End: 'end',
    PageUp: 'page up', PageDown: 'page down', Minus: '-', Equal: '=', BracketLeft: '[',
    BracketRight: ']', Backslash: '\\', Semicolon: ';', Quote: "'", Comma: ',',
    Period: '.', Slash: '/', Backquote: '`',
  };
  if (named[code]) return named[code];
  if (key && key.length === 1) return key.toLowerCase();
  return '';
}

function captureCandidate(cap) {
  const keys = new Set();
  cap.flagMods.forEach((k) => keys.add(k));
  cap.modCodes.forEach((k) => keys.add(k));
  cap.nonMods.forEach((k) => keys.add(k));
  return keys;
}

function updateCaptureDisplay(cap, candidate) {
  const display = $('#captureDisplay');
  const error = $('#captureError');
  const use = $('#captureUse');
  display.textContent = '';
  const keys = candidate ? orderedCombo(candidate) : [];
  if (keys.length) {
    display.classList.add('active');
    keys.forEach((key, index) => {
      if (index) display.appendChild(el('span', 'kbd-plus', '+'));
      display.appendChild(el('kbd', '', keyLabel(key)));
    });
  } else {
    display.classList.remove('active');
    display.appendChild(el('span', 'capture-empty', cap.error ? 'Try again…' : 'Waiting for keys…'));
  }
  error.textContent = cap.error || '';
  use.disabled = !(cap.lastCandidate && cap.lastCandidate.length);
}

function openCapture(def) {
  closeCapture();
  const cap = {
    def,
    nonMods: new Map(),
    modCodes: new Set(),
    flagMods: new Set(),
    lastCandidate: [],
    releaseTimer: null,
    error: '',
  };
  ui.capture = cap;
  const titles = {
    hotkey: 'Set push-to-talk shortcut',
    hands_free_hotkey: 'Set hands-free shortcut',
    pause_hotkey: 'Set pause shortcut',
    cancel_key: 'Set cancel key',
  };
  $('#captureTitle').textContent = titles[def.key] || 'Press a shortcut';
  $('#captureSub').textContent = def.kind === 'single'
    ? 'Press the one key you want to use. Esc is allowed. Hold it, then release.'
    : 'Hold the keys together, then release. Modifier keys alone are fine, for example Ctrl + Alt.';
  $('#captureError').textContent = '';
  $('#captureModal').classList.remove('hidden');
  updateCaptureDisplay(cap, new Set());
  document.addEventListener('keydown', onCaptureKeyDown, true);
  document.addEventListener('keyup', onCaptureKeyUp, true);
}

function cleanupCapture() {
  const cap = ui.capture;
  if (!cap) return;
  if (cap.releaseTimer) clearTimeout(cap.releaseTimer);
  document.removeEventListener('keydown', onCaptureKeyDown, true);
  document.removeEventListener('keyup', onCaptureKeyUp, true);
  ui.capture = null;
  $('#captureModal').classList.add('hidden');
  $('#captureDisplay').textContent = '';
  $('#captureError').textContent = '';
  $('#captureUse').disabled = true;
}

function closeCapture() {
  if (ui.capture) cleanupCapture();
}

function applyFlagMods(cap, event) {
  const mods = new Set();
  if (event.ctrlKey) mods.add('ctrl');
  if (event.altKey) mods.add('alt');
  if (event.shiftKey) mods.add('shift');
  if (event.metaKey) mods.add('win');
  cap.flagMods = mods;
}

function onCaptureKeyDown(event) {
  const cap = ui.capture;
  if (!cap) return;
  event.preventDefault();
  event.stopPropagation();
  if (event.repeat) return;
  const code = event.code || '';
  const key = event.key || '';
  if (key === 'Escape' && cap.def.kind !== 'single' && !event.ctrlKey && !event.altKey && !event.shiftKey && !event.metaKey) {
    closeCapture();
    return;
  }
  if (cap.releaseTimer) {
    clearTimeout(cap.releaseTimer);
    cap.releaseTimer = null;
  }
  const mod = MOD_CODES[code] || MOD_CODES[key];
  if (mod) {
    cap.modCodes.add(mod);
  } else {
    const k = keyFromCode(code, key);
    if (k) cap.nonMods.set(code || k, k);
  }
  applyFlagMods(cap, event);
  const candidate = captureCandidate(cap);
  if (candidate.size) {
    cap.lastCandidate = orderedCombo(candidate);
    cap.error = '';
  }
  updateCaptureDisplay(cap, candidate);
}

function onCaptureKeyUp(event) {
  const cap = ui.capture;
  if (!cap) return;
  event.preventDefault();
  event.stopPropagation();
  const code = event.code || '';
  const key = event.key || '';
  const mod = MOD_CODES[code] || MOD_CODES[key];
  if (mod) {
    cap.modCodes.delete(mod);
  } else {
    cap.nonMods.delete(code || key);
  }
  applyFlagMods(cap, event);
  // Keep the full chord from key-down; releasing keys only shrinks the live preview.
  const candidate = captureCandidate(cap);
  updateCaptureDisplay(cap, candidate);
  if (candidate.size === 0 && cap.lastCandidate.length) {
    cap.releaseTimer = setTimeout(() => {
      if (ui.capture === cap) useCapture(cap.lastCandidate);
    }, 300);
  }
}

function useCapture(combo) {
  const cap = ui.capture;
  if (!cap) return;
  const candidate = Array.isArray(combo) ? combo : (cap.lastCandidate || []);
  if (!candidate.length) return;
  if (cap.def.kind === 'single' && candidate.length !== 1) {
    cap.error = 'The cancel key must be one key. Try Esc, F8, or a single key.';
    cap.lastCandidate = [];
    updateCaptureDisplay(cap, new Set());
    return;
  }
  if (!ui.shortcutDraft) ui.shortcutDraft = { ...DEFAULT_SHORTCUTS };
  ui.shortcutDraft[cap.def.key] = candidate.join('+');
  cleanupCapture();
  renderShortcutCards();
  markDirty('shortcuts');
}

function bindShortcuts() {
  $('#shortcutGrid').addEventListener('click', (event) => {
    const btn = event.target.closest('button[data-capture]');
    if (!btn) return;
    const def = SHORTCUT_DEFS.find((d) => d.key === btn.dataset.capture);
    if (def) openCapture(def);
  });
  if (!ui.modalBound) {
    ui.modalBound = true;
    $('#captureCancel').addEventListener('click', closeCapture);
    $('#captureUse').addEventListener('click', () => {
      if (ui.capture && ui.capture.lastCandidate.length) useCapture(ui.capture.lastCandidate);
    });
    $('#captureModal').addEventListener('mousedown', (event) => {
      if (event.target === $('#captureModal')) closeCapture();
    });
    window.addEventListener('blur', () => {
      if (ui.capture) closeCapture();
    });
  }

  const onSlider = (sliderId, outId, field) => {
    const slider = $(sliderId);
    slider.addEventListener('input', () => {
      if (!ui.shortcutDraft) ui.shortcutDraft = { ...DEFAULT_SHORTCUTS };
      const value = Number(slider.value);
      ui.shortcutDraft[field] = value;
      $(outId).textContent = `${value} ms`;
      markDirty('shortcuts');
    });
  };
  onSlider('#shortTap', '#shortTapOut', 'short_tap_ms');
  onSlider('#cancelWindow', '#cancelWindowOut', 'cancel_window_ms');

  $('#resetShortcuts').addEventListener('click', () => {
    ui.shortcutDraft = { ...DEFAULT_SHORTCUTS };
    renderShortcutCards();
    setShortcutSliders();
    markDirty('shortcuts');
  });

  $('#saveShortcuts').addEventListener('click', async () => {
    if (!ui.state || !ui.state.config || !ui.shortcutDraft) return;
    const draft = ui.shortcutDraft;
    if (!comboKeys(draft.hotkey).length) {
      showToast('Push-to-talk needs at least one key.', 'error');
      return;
    }
    if (!comboKeys(draft.hands_free_hotkey).length) {
      showToast('Hands-free needs at least one key.', 'error');
      return;
    }
    if (comboKeys(draft.hotkey).sort().join('+') === comboKeys(draft.hands_free_hotkey).sort().join('+')) {
      showToast('Push-to-talk and hands-free must use different keys.', 'error');
      return;
    }
    if (comboKeys(draft.cancel_key).length !== 1) {
      showToast('The cancel key must be one key.', 'error');
      return;
    }
    const pauseCombo = comboKeys(draft.pause_hotkey || '').sort().join('+');
    if (pauseCombo && (pauseCombo === comboKeys(draft.hotkey).sort().join('+')
      || pauseCombo === comboKeys(draft.hands_free_hotkey).sort().join('+'))) {
      showToast('Pause must use different keys from push-to-talk and hands-free.', 'error');
      return;
    }
    const newConfig = {
      ...ui.state.config,
      hotkey: draft.hotkey,
      hands_free_hotkey: draft.hands_free_hotkey,
      pause_hotkey: draft.pause_hotkey || '',
      cancel_key: draft.cancel_key,
      short_tap_ms: Number(draft.short_tap_ms),
      cancel_window_ms: Number(draft.cancel_window_ms),
    };
    try {
      await saveConfigFor('shortcuts', newConfig, 'Shortcuts saved');
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
}

/* --------------------------------- settings --------------------------------- */

const MODEL_OPTIONS = [
  ['tiny.en', 'tiny.en — English, fastest (~75 MB)'],
  ['base.en', 'base.en — English · balanced (recommended)'],
  ['small.en', 'small.en — English, more accurate (~480 MB)'],
  ['medium.en', 'medium.en — English, accurate (~1.5 GB)'],
  ['tiny', 'tiny — Multilingual, fastest (~75 MB)'],
  ['base', 'base — Multilingual, balanced (~145 MB)'],
  ['small', 'small — Multilingual, more accurate (~480 MB)'],
  ['medium', 'medium — Multilingual, accurate (~1.5 GB)'],
  ['large-v3-turbo', 'large-v3-turbo — Multilingual, fast (~1.6 GB)'],
  ['distil-large-v3', 'distil-large-v3 — Multilingual, large (~1.5 GB)'],
  ['large-v3', 'large-v3 — Multilingual, most accurate (~3.1 GB)'],
];

const LANGUAGE_OPTIONS = [
  ['', 'Auto detect'],
  ['en', 'English'], ['es', 'Spanish'], ['fr', 'French'], ['de', 'German'], ['it', 'Italian'],
  ['pt', 'Portuguese'], ['nl', 'Dutch'], ['pl', 'Polish'], ['ru', 'Russian'], ['uk', 'Ukrainian'],
  ['zh', 'Chinese'], ['ja', 'Japanese'], ['ko', 'Korean'], ['hi', 'Hindi'], ['tr', 'Turkish'],
  ['sv', 'Swedish'], ['da', 'Danish'], ['fi', 'Finnish'], ['no', 'Norwegian'], ['cs', 'Czech'],
  ['el', 'Greek'], ['he', 'Hebrew'], ['ar', 'Arabic'], ['ro', 'Romanian'], ['hu', 'Hungarian'],
  ['vi', 'Vietnamese'], ['id', 'Indonesian'], ['th', 'Thai'],
];

function ensureOption(select, value, label) {
  if (!Array.from(select.options).some((opt) => opt.value === value)) {
    const option = el('option', '', label || value);
    option.value = value;
    select.appendChild(option);
  }
  select.value = value;
}

function populateStaticSelects() {
  const modelSelect = $('#modelSelect');
  modelSelect.textContent = '';
  MODEL_OPTIONS.forEach(([value, label]) => {
    const option = el('option', '', label);
    option.value = value;
    modelSelect.appendChild(option);
  });
  const languageSelect = $('#languageSelect');
  languageSelect.textContent = '';
  LANGUAGE_OPTIONS.forEach(([value, label]) => {
    const option = el('option', '', label);
    option.value = value;
    languageSelect.appendChild(option);
  });
}

function toggleProviderFields(provider) {
  const local = provider !== 'websocket';
  $('#localFields').hidden = !local;
  $('#wsFields').hidden = local;
}

function populateDevices() {
  const select = $('#inputDevice');
  if (!select) return;
  const preferred = ui.dirty.settings
    ? select.value
    : (ui.state && ui.state.config ? ui.state.config.input_device : 'default');
  select.textContent = '';
  const def = el('option', '', 'System default microphone');
  def.value = 'default';
  select.appendChild(def);
  (ui.devices || []).forEach((device) => {
    const option = el('option', '', `${device.index}: ${device.name}`);
    option.value = String(device.index);
    select.appendChild(option);
  });
  let selected = 'default';
  if (preferred !== null && preferred !== undefined && preferred !== 'default') {
    if (typeof preferred === 'number' || /^\d+$/.test(String(preferred))) {
      const idx = String(preferred);
      if (Array.from(select.options).some((o) => o.value === idx)) selected = idx;
    } else {
      const byName = (ui.devices || []).find((d) => d.name === preferred);
      if (byName) selected = String(byName.index);
    }
  }
  select.value = selected;
}

function populateSettings(cfg) {
  if (!cfg) return;
  $$('input[name="asr_provider"]').forEach((radio) => {
    radio.checked = radio.value === (cfg.asr_provider || 'local');
  });
  toggleProviderFields(cfg.asr_provider || 'local');

  ensureOption($('#modelSelect'), cfg.model || 'base.en');
  ensureOption($('#languageSelect'), cfg.language || '');
  ensureOption($('#deviceSelect'), cfg.device || 'cpu');
  ensureOption($('#computeSelect'), cfg.compute_type || 'int8');
  ensureOption($('#beamSelect'), String(cfg.beam_size || 1));

  $('#vadFilter').checked = Boolean(cfg.vad_filter);
  $('#partialPreview').checked = Boolean(cfg.partial_preview);
  $('#dictionaryPrompt').checked = Boolean(cfg.use_dictionary_prompt);

  $('#wsUrl').value = cfg.ws_url || '';
  $('#wsToken').value = cfg.ws_token || '';
  $('#wsCommitTimeout').value = cfg.ws_commit_timeout_ms || 2000;
  $('#wsConnectTimeout').value = cfg.ws_connect_timeout_ms || 1500;
  $('#wsAuthTimeout').value = cfg.ws_auth_timeout_ms || 1000;

  populateDevices();

  $('#insertMethod').value = cfg.insert_method || 'auto';
  $('#restoreClipboard').checked = Boolean(cfg.restore_clipboard);

  $('#cleanupEnabled').checked = Boolean(cfg.cleanup_enabled);
  $('#removeFillers').checked = Boolean(cfg.remove_fillers);
  $('#resolveCorrections').checked = Boolean(cfg.resolve_corrections);
  $('#capitalize').checked = Boolean(cfg.capitalize);
  $('#spokenCommands').checked = cfg.spoken_commands !== false;

  $('#llmEnabled').checked = Boolean(cfg.llm_enabled);
  $('#llmBaseUrl').value = cfg.llm_base_url || '';
  $('#llmModel').value = cfg.llm_model || '';
  $('#llmApiKey').value = cfg.llm_api_key || '';
  $('#llmTimeout').value = cfg.llm_timeout_ms || 1500;
  $('#llmFields').classList.toggle('enabled', Boolean(cfg.llm_enabled));

  $('#historyLimit').value = cfg.history_limit ?? 500;
  $('#historyEnabled').checked = Boolean(cfg.history_enabled);
  $('#showOverlay').checked = Boolean(cfg.show_overlay);

  const autoStop = String(cfg.hands_free_auto_stop_ms || 0);
  ensureOption($('#handsFreeAutoStop'), autoStop, autoStop === '0' ? 'Off' : `${autoStop} ms`);
  $('#handsFreeContinuous').checked = Boolean(cfg.hands_free_continuous);
  populateAppRules(cfg);
  populateDisplays();
  ensureOption($('#barPosition'), cfg.bar_position || 'right');
  ensureOption($('#captionSize'), cfg.caption_size || 'medium');
  ensureOption($('#updateChannel'), cfg.update_channel === 'prerelease' ? 'prerelease' : 'stable');
}

function appKeyName(name) {
  const clean = String(name || '').trim().toLowerCase().split(/[\\/]/).pop() || '';
  return clean.replace(/\.exe$/, '');
}

function appRuleDictToLines(dict) {
  return Object.entries(dict || {}).map(([k, v]) => (!v || v === k ? k : `${k} => ${v}`)).join('\n');
}

function appRuleDictFromLines(text) {
  const result = {};
  String(text || '').split('\n').forEach((raw) => {
    const line = raw.trim();
    if (!line || line.startsWith('#')) return;
    const idx = line.indexOf('=>');
    const key = (idx >= 0 ? line.slice(0, idx) : line).trim().slice(0, 60);
    const value = (idx >= 0 ? line.slice(idx + 2) : line).trim().slice(0, 60);
    if (key && value) result[key] = value;
  });
  return result;
}

function appRuleSnippetsToLines(snippets) {
  return Object.entries(snippets || {}).map(([k, v]) => `${k} => ${String(v).replace(/\n/g, '\\n')}`).join('\n');
}

function appRuleSnippetsFromLines(text) {
  const result = {};
  String(text || '').split('\n').forEach((raw) => {
    const line = raw.trim();
    if (!line || line.startsWith('#')) return;
    const idx = line.indexOf('=>');
    if (idx < 0) return;
    const key = line.slice(0, idx).trim().slice(0, 60);
    const value = line.slice(idx + 2).trim().replace(/\\n/g, '\n').slice(0, 2000);
    if (key && value) result[key] = value;
  });
  return result;
}

function addAppRuleRow(app = '', rule = {}) {
  const row = el('div', 'app-rule');
  const head = el('div', 'app-rule-head');
  const appInput = el('input');
  appInput.type = 'text';
  appInput.placeholder = 'app name, e.g. slack';
  appInput.maxLength = 60;
  appInput.autocomplete = 'off';
  appInput.spellcheck = false;
  appInput.value = app;
  appInput.setAttribute('aria-label', 'App name');
  const method = el('select');
  method.setAttribute('aria-label', 'Insert method for this app');
  [['auto', 'Use main insert method'], ['clipboard', 'Clipboard paste'], ['type', 'Type as keys']].forEach(([value, label]) => {
    const opt = el('option', '', label);
    opt.value = value;
    method.appendChild(opt);
  });
  method.value = rule.insert_method || 'auto';
  const dictArea = el('textarea');
  dictArea.rows = 2;
  dictArea.placeholder = 'Words: said => write (one per line)';
  dictArea.spellcheck = false;
  dictArea.value = appRuleDictToLines(rule.dictionary || {});
  dictArea.setAttribute('aria-label', 'Per-app dictionary');
  const snipArea = el('textarea');
  snipArea.rows = 2;
  snipArea.placeholder = 'Snippets: trigger => text (one per line)';
  snipArea.spellcheck = false;
  snipArea.value = appRuleSnippetsToLines(rule.snippets || {});
  snipArea.setAttribute('aria-label', 'Per-app snippets');
  [dictArea, snipArea].forEach((area) => area.addEventListener('input', () => autoGrow(area)));
  head.appendChild(appInput);
  head.appendChild(method);
  head.appendChild(makeDeleteButton(() => {
    row.remove();
    markDirty('settings');
  }));
  row.appendChild(head);
  row.appendChild(dictArea);
  row.appendChild(snipArea);
  $('#appRuleRows').appendChild(row);
  if (dictArea.value) requestAnimationFrame(() => autoGrow(dictArea));
  if (snipArea.value) requestAnimationFrame(() => autoGrow(snipArea));
}

function populateAppRules(cfg) {
  const rows = $('#appRuleRows');
  if (!rows) return;
  rows.textContent = '';
  const rules = (cfg && cfg.app_rules) || {};
  Object.entries(rules).forEach(([app, rule]) => addAppRuleRow(app, rule && typeof rule === 'object' ? rule : {}));
}

function readAppRules() {
  const result = {};
  $$('#appRuleRows .app-rule').forEach((row) => {
    const appInput = $('input', row);
    const app = appKeyName(appInput ? appInput.value : '');
    if (!app) return;
    const methodSelect = $('select', row);
    const method = methodSelect ? methodSelect.value : 'auto';
    const areas = $$('textarea', row);
    const dictionary = appRuleDictFromLines(areas[0] ? areas[0].value : '');
    const snippets = appRuleSnippetsFromLines(areas[1] ? areas[1].value : '');
    const rule = {};
    if (Object.keys(dictionary).length) rule.dictionary = dictionary;
    if (Object.keys(snippets).length) rule.snippets = snippets;
    if (method !== 'auto') rule.insert_method = method;
    if (Object.keys(rule).length) result[app] = rule;
  });
  return result;
}

function populateDisplays(preferred) {
  const select = $('#displaySelect');
  if (!select) return;
  const wanted = preferred !== undefined ? preferred : (ui.state && ui.state.config ? ui.state.config.display_id : '');
  select.textContent = '';
  const primary = el('option', '', 'Primary display');
  primary.value = '';
  select.appendChild(primary);
  (ui.displays || []).forEach((display) => {
    const option = el('option', '', `${display.label}${display.primary ? ' (primary)' : ''} · ${display.width}×${display.height}`);
    option.value = String(display.id);
    select.appendChild(option);
  });
  const wantedStr = wanted === null || wanted === undefined ? '' : String(wanted);
  let value = '';
  if (wantedStr && Array.from(select.options).some((o) => o.value === wantedStr)) value = wantedStr;
  else if (wantedStr && ui.dirty.settings) value = wantedStr;
  select.value = value;
}

async function refreshDisplays() {
  try {
    const res = await api.listDisplays();
    if (res && res.ok) {
      ui.displays = Array.isArray(res.displays) ? res.displays : [];
      populateDisplays(ui.dirty.settings && $('#displaySelect') ? $('#displaySelect').value : undefined);
    }
  } catch (_) {}
}

function applyLoginState(res) {
  const row = $('#startAtLoginRow');
  const box = $('#startAtLogin');
  if (!row || !box) return;
  ui.loginSupported = Boolean(res && res.supported);
  ui.loginEnabled = Boolean(res && res.supported && res.enabled);
  row.hidden = !ui.loginSupported;
  box.disabled = !ui.loginSupported;
  box.checked = ui.loginEnabled;
}

async function refreshLoginSetting() {
  try {
    applyLoginState(await api.getStartAtLogin());
  } catch (err) {
    applyLoginState({ supported: false, enabled: false });
  }
}

function intValue(selector, fallback) {
  const value = Number($(selector).value);
  if (!Number.isFinite(value)) return fallback;
  return Math.round(value);
}

function readSettings() {
  const cfg = ui.state.config || {};
  const provider = ($$('input[name="asr_provider"]').find((r) => r.checked) || {}).value || 'local';
  const deviceValue = $('#inputDevice').value;
  return {
    ...cfg,
    asr_provider: provider,
    model: $('#modelSelect').value,
    language: $('#languageSelect').value,
    device: $('#deviceSelect').value,
    compute_type: $('#computeSelect').value,
    beam_size: intValue('#beamSelect', cfg.beam_size || 1),
    vad_filter: $('#vadFilter').checked,
    partial_preview: $('#partialPreview').checked,
    use_dictionary_prompt: $('#dictionaryPrompt').checked,
    ws_url: $('#wsUrl').value.trim(),
    ws_token: $('#wsToken').value.trim(),
    ws_commit_timeout_ms: intValue('#wsCommitTimeout', cfg.ws_commit_timeout_ms || 2000),
    ws_connect_timeout_ms: intValue('#wsConnectTimeout', cfg.ws_connect_timeout_ms || 1500),
    ws_auth_timeout_ms: intValue('#wsAuthTimeout', cfg.ws_auth_timeout_ms || 1000),
    input_device: deviceValue === 'default' ? null : Number(deviceValue),
    insert_method: $('#insertMethod').value,
    restore_clipboard: $('#restoreClipboard').checked,
    cleanup_enabled: $('#cleanupEnabled').checked,
    remove_fillers: $('#removeFillers').checked,
    resolve_corrections: $('#resolveCorrections').checked,
    spoken_commands: $('#spokenCommands').checked,
    capitalize: $('#capitalize').checked,
    llm_enabled: $('#llmEnabled').checked,
    llm_base_url: $('#llmBaseUrl').value.trim(),
    llm_model: $('#llmModel').value.trim(),
    llm_api_key: $('#llmApiKey').value.trim(),
    llm_timeout_ms: intValue('#llmTimeout', cfg.llm_timeout_ms || 1500),
    history_limit: intValue('#historyLimit', cfg.history_limit ?? 500),
    history_enabled: $('#historyEnabled').checked,
    show_overlay: $('#showOverlay').checked,
    hands_free_auto_stop_ms: intValue('#handsFreeAutoStop', cfg.hands_free_auto_stop_ms || 0),
    hands_free_continuous: $('#handsFreeContinuous').checked,
    app_rules: readAppRules(),
    display_id: $('#displaySelect').value,
    bar_position: $('#barPosition').value,
    caption_size: $('#captionSize').value,
    update_channel: $('#updateChannel').value === 'prerelease' ? 'prerelease' : 'stable',
  };
}

function bindSettings() {
  populateStaticSelects();
  const view = $('#view-settings');

  view.addEventListener('input', (event) => {
    if (event.target.matches('input, select, textarea')) markDirty('settings');
  });
  view.addEventListener('change', (event) => {
    const target = event.target;
    if (target.name === 'asr_provider') {
      toggleProviderFields(target.value);
    }
    if (target.id === 'llmEnabled') {
      $('#llmFields').classList.toggle('enabled', target.checked);
    }
  });
  $('#addAppRule').addEventListener('click', () => {
    addAppRuleRow('', {});
    markDirty('settings');
    const rows = $$('#appRuleRows .app-rule');
    const last = rows[rows.length - 1];
    const input = last && $('input', last);
    if (input) input.focus();
  });
  $('#gotoPauseShortcut').addEventListener('click', () => switchView('shortcuts'));
  const runData = async (fn, label) => {
    try {
      const res = await fn();
      if (res && res.ok) {
        showToast(res.path ? `${label}: ${res.path}` : `${label}: done`);
      } else if (!(res && res.canceled)) {
        showToast((res && res.error) || `${label} failed.`, 'error');
      }
    } catch (err) {
      showToast(errText(err), 'error');
    }
  };
  $('#exportCsv').addEventListener('click', () => runData(() => api.exportData('history-csv'), 'History saved'));
  $('#exportMd').addEventListener('click', () => runData(() => api.exportData('insights-md'), 'Insights saved'));
  $('#backupData').addEventListener('click', () => runData(() => api.backupData(), 'Backup saved'));
  $('#restoreData').addEventListener('click', () => runData(async () => {
    const res = await api.restoreData();
    if (res && res.ok) refreshDevices(false);
    return res;
  }, 'Backup restored'));
  $('#checkUpdates').addEventListener('click', async () => {
    await runUpdateCheck(true);
  });
  $('#resetOnboarding').addEventListener('click', async () => {
    if (!ui.state || !ui.state.config) return;
    try {
      const saved = await saveConfigFor('settings', { ...ui.state.config, onboarding_done: false }, 'Setup guide will show on Dictate');
      if (saved) switchView('home');
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
  $('#openSpeedTest').addEventListener('click', () => startSpeedTest());
  $('#refreshDevices').addEventListener('click', () => refreshDevices(true));
  $('#openDataFolder').addEventListener('click', async () => {
    try {
      const res = await api.openDataFolder();
      if (res && res.ok === false) showToast(res.error || 'Could not open the data folder.', 'error');
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
  $('#saveSettings').addEventListener('click', async () => {
    if (!ui.state || !ui.state.config) return;
    const newConfig = readSettings();
    if (newConfig.asr_provider === 'websocket' && !newConfig.ws_url) {
      showToast('Enter the WebSocket server URL, or switch back to Local.', 'error');
      return;
    }
    if (newConfig.llm_enabled && !newConfig.llm_base_url) {
      showToast('Enter the API base URL for AI cleanup, or turn AI cleanup off.', 'error');
      return;
    }
    try {
      // saveConfigFor repopulates the form from the normalized config returned by the core.
      const saved = await saveConfigFor('settings', newConfig, 'Settings saved');
      if (saved && ui.loginSupported) {
        const wanted = Boolean($('#startAtLogin').checked);
        // Only write the startup entry when the checkbox differs from the real state.
        // The tray menu can change it while this view is open.
        if (wanted !== ui.loginEnabled) {
          const loginRes = await api.setStartAtLogin(wanted);
          if (loginRes && loginRes.supported) applyLoginState(loginRes);
          else await refreshLoginSetting();
          if (!loginRes || loginRes.ok === false) {
            showToast((loginRes && loginRes.error) || 'Could not update Start with Windows.', 'error');
          }
        }
      }
    } catch (err) {
      showToast(errText(err), 'error');
    }
  });
}

/* --------------------------- onboarding & updates --------------------------- */

async function runUpdateCheck(showResultToast = true) {
  if (ui.state) {
    ui.state.updateInfo = { ...(ui.state.updateInfo || {}), status: 'checking', message: '' };
    renderUpdateInfo(ui.state);
  }
  try {
    const res = await api.checkUpdates();
    if (res && res.ok && res.update) {
      if (ui.state) ui.state.updateInfo = res.update;
      renderUpdateInfo(ui.state);
      if (showResultToast) {
        if (res.update.status === 'ok') showToast(res.update.available ? `Update ${res.update.latest} is available.` : 'You have the latest version.');
        else if (res.update.status === 'error') showToast(res.update.message || 'Could not check for updates.', 'error');
      }
      return res.update;
    }
    if (showResultToast) showToast((res && res.error) || 'Could not check for updates.', 'error');
  } catch (err) {
    if (showResultToast) showToast(errText(err), 'error');
  }
  return null;
}

function renderUpdateInfo(state) {
  const info = (state && state.updateInfo) || {};
  const percent = Math.max(0, Math.min(100, Number(info.progress) || 0));
  const downloading = Boolean(info.downloading);
  const installing = Boolean(info.installing);
  const failed = Boolean(info.available) && !downloading && !installing && Boolean(info.message);
  const btn = $('#updateButton');
  if (btn) {
    const status = info.status || 'idle';
    let name = 'idle';
    let label = 'Check updates';
    let tip = 'Check GitHub Releases for a newer version';
    if (installing) {
      name = 'installing';
      label = 'Restarting…';
      tip = 'FreeFlow will close, install the update and open again.';
    } else if (downloading) {
      name = 'downloading';
      label = percent > 0 ? `Updating ${percent}%` : 'Updating…';
      tip = 'FreeFlow is downloading the update. It installs when the download is done.';
    } else if (status === 'checking') {
      name = 'checking';
      label = 'Checking…';
      tip = 'Checking GitHub Releases…';
    } else if (status === 'ok' && info.available) {
      name = 'available';
      label = failed ? 'Retry update' : (info.latest ? `Update ${info.latest}` : 'Update available');
      tip = failed
        ? `${info.message || 'The update did not finish.'} Click to try again.`
        : `Click to install ${info.latest || 'the update'}. FreeFlow will open again when it is done.`;
    } else if (status === 'ok') {
      name = 'current';
      label = 'Up to date';
      tip = 'FreeFlow is up to date. Click to check again.';
    } else if (status === 'error') {
      name = 'error';
      label = 'Check updates';
      tip = (info.message || 'Could not check for updates.') + ' Click to try again.';
    }
    btn.dataset.state = name;
    btn.title = tip;
    btn.setAttribute('aria-label', tip);
    const labelEl = $('#updateButtonText');
    if (labelEl) labelEl.textContent = label;
  }
  const statusEl = $('#updateStatus');
  if (statusEl) {
    const channelName = info.channel === 'prerelease' ? 'beta' : 'stable';
    if (installing) statusEl.textContent = 'FreeFlow is closing to install the update. It will open again on the new version.';
    else if (downloading) statusEl.textContent = percent > 0 ? `Downloading the update… ${percent}%` : 'Downloading the update…';
    else if (info.status === 'checking') statusEl.textContent = 'Checking for updates…';
    else if (info.status === 'ok' && info.available) {
      statusEl.textContent = failed
        ? info.message
        : `Update ${info.latest} is available on the ${channelName} channel. Click Update ${info.latest} to install it.`;
    } else if (info.status === 'ok') {
      const rawVersion = (state && state.appInfo && state.appInfo.version) || info.current || '';
      const version = rawVersion ? 'v' + String(rawVersion).replace(/^v/i, '') : '';
      statusEl.textContent = `You have the latest version${version ? ' (' + version + ')' : ''} on the ${channelName} channel.`;
    } else if (info.status === 'error') statusEl.textContent = info.message || 'Could not check for updates right now.';
    else statusEl.textContent = 'FreeFlow checks GitHub Releases for a newer version.';
  }
}

function renderOnboarding(state) {
  const card = $('#onboardingCard');
  if (!card) return;
  const cfg = state && state.config;
  const show = Boolean(state && state.connected && cfg && !cfg.onboarding_done);
  card.hidden = !show;
  if (!show) {
    ui.onboarding.visible = false;
    return;
  }
  const combo = String(cfg.hotkey || 'ctrl+alt').toLowerCase();
  if (!ui.onboarding.visible || ui.onboarding.combo !== combo) {
    ui.onboarding = { visible: true, combo, mic: 'idle', keys: false, practice: false, pressed: new Set() };
    $('#micTestResult').textContent = 'Speak normally and click Test microphone.';
    $('#stepMic').className = 'onboarding-step';
    $('#hotkeyTestResult').textContent = 'Hold your push-to-talk keys now.';
    $('#stepKeys').className = 'onboarding-step';
    $('#practiceResult').textContent = 'Click Start practice, then speak. FreeFlow hides this window and inserts into the app behind it.';
    $('#stepPractice').className = 'onboarding-step';
    populateProfileInputs(cfg);
  }
  const keysWrap = $('#hotkeyTestKeys');
  keysWrap.textContent = '';
  appendKeycaps(keysWrap, combo);
  renderSpeedStep(cfg);
}

function bindOnboarding() {
  $('#testMicBtn').addEventListener('click', async () => {
    const result = $('#micTestResult');
    result.textContent = 'Listening for one second…';
    $('#stepMic').className = 'onboarding-step';
    try {
      const res = await api.testMic();
      if (res && res.ok) {
        const pct = Math.round((Number(res.level) || 0) * 100);
        if (res.simulated || pct >= 2) {
          result.textContent = res.simulated ? 'Microphone works (simulated in smoke mode).' : `Microphone works. Input level ${pct}%.`;
          $('#stepMic').className = 'onboarding-step ok';
          ui.onboarding.mic = 'ok';
        } else {
          result.textContent = 'The microphone is very quiet. Check that it is not muted, then try again.';
          $('#stepMic').className = 'onboarding-step warn';
          ui.onboarding.mic = 'warn';
        }
      } else {
        result.textContent = (res && res.error) || 'Could not use the microphone. Check Settings.';
        $('#stepMic').className = 'onboarding-step warn';
      }
    } catch (err) {
      result.textContent = errText(err);
      $('#stepMic').className = 'onboarding-step warn';
    }
  });
  $('#practiceBtn').addEventListener('click', async () => {
    $('#practiceResult').textContent = 'Starting practice dictation…';
    try {
      const res = await api.action('start-hands-free');
      if (res && res.ok) {
        $('#stepPractice').className = 'onboarding-step ok';
        ui.onboarding.practice = true;
      } else {
        $('#practiceResult').textContent = (res && res.error) || 'Could not start dictation. Check Settings.';
      }
    } catch (err) {
      $('#practiceResult').textContent = errText(err);
    }
  });
  const finish = async (message) => {
    if (!ui.state || !ui.state.config) return;
    try {
      // Save the profile answers with the guide state. Unsaved Settings edits stay as they are.
      const profile = readProfileInputs();
      await saveConfigQuietly({ ...ui.state.config, profile, onboarding_done: true }, message);
    } catch (err) {
      showToast(errText(err), 'error');
    }
  };
  $('#onboardingSkip').addEventListener('click', () => finish('Guide closed. You can open it again in Settings.'));
  $('#onboardingDone').addEventListener('click', () => finish('Profile saved. You can open the guide again in Settings.'));
  $('#startSpeedTest').addEventListener('click', () => startSpeedTest());
  document.addEventListener('keydown', (event) => {
    if (!ui.onboarding.visible || ui.capture) return;
    const tag = (event.target && event.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    const key = keyFromCode(event.code || '', event.key || '');
    if (!key) return;
    ui.onboarding.pressed.add(key.toLowerCase());
    const needed = comboKeys(ui.onboarding.combo).map((k) => String(k).toLowerCase());
    if (needed.length && needed.every((k) => ui.onboarding.pressed.has(k))) {
      ui.onboarding.keys = true;
      $('#hotkeyTestResult').textContent = 'Shortcut works. You can use it in any app.';
      $('#stepKeys').className = 'onboarding-step ok';
    }
  });
  document.addEventListener('keyup', (event) => {
    const key = keyFromCode(event.code || '', event.key || '');
    if (key) ui.onboarding.pressed.delete(key.toLowerCase());
  });
  $('#updateButton').addEventListener('click', async () => {
    const info = (ui.state && ui.state.updateInfo) || {};
    if (info.downloading || info.installing) return;
    if (info.available) {
      try {
        const res = await api.installUpdate();
        if (res && res.ok === false) showToast(res.error || 'Could not install the update.', 'error');
        else if (res && res.opened) showToast('Opened the release page in your browser.');
      } catch (err) {
        showToast(errText(err), 'error');
      }
      return;
    }
    await runUpdateCheck(true);
  });
}

/* --------------------------- profile & speed test --------------------------- */

const PROFILE_USE_CASES = ['messages', 'documents', 'code', 'mixed'];
const PROFILE_TYPING_LEVELS = ['unsure', 'slow', 'average', 'fast'];
const PROFILE_USE_CASE_LABELS = {
  messages: 'Messages and email',
  documents: 'Documents and notes',
  code: 'Code and technical notes',
  mixed: 'A mix of everything',
};
const SPEED_TITLES = {
  intro: 'Type it. Then say it. Compare.',
  type: 'Round 1: type the passage',
  speak: 'Round 2: say the passage',
  result: 'Your speed test results',
};

// Mirrors freeflow.speedtest.words_for_scoring so the live counter and the auto-finish
// match the final scoring. The backend score is the one that counts.
function tokensForScoring(text) {
  const cleaned = String(text || '').replace(/’/g, "'").toLowerCase();
  return cleaned.match(/[^\W_]+(?:'[^\W_]+)*/g) || [];
}

function fmtTimes(value) {
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return '—';
  return (Math.round(n * 10) / 10) + '×';
}

function fmtSeconds(ms) {
  return (Math.max(0, Number(ms) || 0) / 1000).toFixed(1) + ' s';
}

function populateProfileInputs(cfg) {
  const profile = (cfg && cfg.profile) || {};
  const name = $('#profileName');
  if (name) name.value = profile.name || '';
  const use = $('#profileUseCase');
  if (use) use.value = PROFILE_USE_CASES.includes(profile.use_case) ? profile.use_case : 'mixed';
  const level = $('#profileTyping');
  if (level) level.value = PROFILE_TYPING_LEVELS.includes(profile.typing_level) ? profile.typing_level : 'unsure';
}

function readProfileInputs() {
  const nameInput = $('#profileName');
  const name = String(nameInput ? nameInput.value : '').trim().replace(/\s+/g, ' ').slice(0, 40);
  const useSelect = $('#profileUseCase');
  const useCase = useSelect && PROFILE_USE_CASES.includes(useSelect.value) ? useSelect.value : 'mixed';
  const levelSelect = $('#profileTyping');
  const level = levelSelect && PROFILE_TYPING_LEVELS.includes(levelSelect.value) ? levelSelect.value : 'unsure';
  return { name, use_case: useCase, typing_level: level, updated_at: Math.floor(Date.now() / 1000) };
}

function renderSettingsInfo(cfg) {
  const profileText = $('#profileSettingText');
  if (profileText) {
    const profile = (cfg && cfg.profile) || {};
    const useCase = PROFILE_USE_CASE_LABELS[profile.use_case] || PROFILE_USE_CASE_LABELS.mixed;
    if (profile.name || (profile.use_case && profile.use_case !== 'mixed')) {
      profileText.textContent = `${profile.name || 'No name'} · ${useCase}`;
    } else {
      profileText.textContent = 'No profile yet. Open the Setup guide to add your name and main use.';
    }
  }
  const speedText = $('#speedSettingText');
  const openBtn = $('#openSpeedTest');
  if (!speedText) return;
  const record = cfg && cfg.speed_test && typeof cfg.speed_test === 'object' ? cfg.speed_test : null;
  const typing = record && record.typing ? record.typing : null;
  const usingTest = Number(cfg && cfg.typing_wpm) > 0;
  if (usingTest) {
    const voice = record && record.voice ? ` Voice: ${record.voice.wpm} wpm.` : '';
    speedText.textContent = `Using your tested typing speed of ${Number(cfg.typing_wpm)} wpm for Time saved.${voice}`;
  } else if (typing) {
    speedText.textContent = `Using the default 40 wpm for Time saved. Your test result (${typing.wpm} wpm) is saved.`;
  } else {
    speedText.textContent = 'Using the default 40 wpm for Time saved. Take the test to use your own typing speed.';
  }
  if (openBtn) openBtn.textContent = typing ? 'Test again' : 'Test my speed';
}

function speedTestSummary(record, cfg) {
  if (!record || !record.typing) {
    return 'We say FreeFlow saves you time. Type a passage, then say the same passage with FreeFlow. Fair rules: same words, same scoring, no paste.';
  }
  const typing = record.typing;
  const voice = record.voice;
  const usingTest = Number(cfg && cfg.typing_wpm) > 0;
  let text = `Your test: you type at ${typing.wpm} wpm`;
  if (voice) {
    const speedup = Number(record.speedup) || Math.round((voice.wpm / typing.wpm) * 100) / 100;
    if (speedup >= 1.05) text += ` and speak at ${voice.wpm} wpm with FreeFlow (${fmtTimes(speedup)} faster)`;
    else if (speedup > 0.95) text += ` and speak at ${voice.wpm} wpm with FreeFlow (about the same speed)`;
    else text += ` and speak at ${voice.wpm} wpm with FreeFlow (typing was faster on this passage)`;
  } else {
    text += '. The dictation round was skipped';
  }
  text += usingTest ? '. Insights uses your typing speed for Time saved.' : '. Insights uses the default 40 wpm for Time saved.';
  return text;
}

function renderSpeedStep(cfg) {
  const result = $('#speedTestResult');
  const step = $('#stepSpeed');
  const btn = $('#startSpeedTest');
  if (!result || !step || !btn) return;
  const record = cfg && cfg.speed_test && typeof cfg.speed_test === 'object' ? cfg.speed_test : null;
  const hasTest = Boolean(record && record.typing);
  result.textContent = speedTestSummary(record, cfg);
  step.className = 'onboarding-step' + (hasTest ? ' ok' : '');
  btn.textContent = hasTest ? 'Test again' : 'Start the test';
}

async function saveConfigQuietly(newConfig, successMessage) {
  const res = await api.updateConfig(newConfig);
  if (!res || !res.ok) {
    showToast((res && res.error) || 'Could not save.', 'error');
    return false;
  }
  const cfg = res.config || newConfig;
  if (ui.state) ui.state.config = cfg;
  ui.configSerialized = JSON.stringify(cfg);
  renderChrome();
  if (ui.view === 'insights' && ui.state && ui.state.insights) renderInsights();
  if (successMessage) showToast(successMessage);
  return true;
}

async function saveProfileFromOnboarding() {
  if (!ui.state || !ui.state.config || !ui.onboarding.visible) return true;
  const current = ui.state.config.profile || {};
  const profile = readProfileInputs();
  if (profile.name === (current.name || '') && profile.use_case === (current.use_case || 'mixed')
    && profile.typing_level === (current.typing_level || 'unsure')) return true;
  try {
    return await saveConfigQuietly({ ...ui.state.config, profile });
  } catch (err) {
    showToast(errText(err), 'error');
    return false;
  }
}

async function setTypingBaseline(typingWpm, message) {
  if (!ui.state || !ui.state.config) return;
  try {
    const value = Number(typingWpm) > 0 ? Math.round(Number(typingWpm)) : 0;
    await saveConfigQuietly({ ...ui.state.config, typing_wpm: value }, message);
  } catch (err) {
    showToast(errText(err), 'error');
  }
}

function resetSpeedRun() {
  const info = ui.speed.info;
  stopTypeTimer();
  if (ui.speed.pasteTimer) clearTimeout(ui.speed.pasteTimer);
  ui.speed = {
    info, open: false, phase: 'idle', passage: null, passageId: '',
    typedText: '', typedMs: 0, typedScore: null,
    typeStartedAt: 0, typeDone: false, typeTimer: null, pasteTimer: null,
    speakActive: false, speakBusy: false, speakSeq: 0, speakErrorSeq: 0,
    speakPendingError: '', saving: false, record: null,
  };
}

async function loadSpeedInfo() {
  if (ui.speed.info) return ui.speed.info;
  try {
    const res = await api.speedTestInfo();
    if (!res || !res.ok || !Array.isArray(res.passages) || !res.passages.length) {
      showToast((res && res.error) || 'Could not load the speed test.', 'error');
      return null;
    }
    ui.speed.info = res;
    return res;
  } catch (err) {
    showToast(errText(err), 'error');
    return null;
  }
}

function nextSpeedPassageId(passages, lastId) {
  const ids = (passages || []).map((p) => p.id);
  const index = ids.indexOf(String(lastId || ''));
  if (index >= 0) return ids[(index + 1) % ids.length];
  return ids[0] || '';
}

function setSpeedScreen(phase) {
  ui.speed.phase = phase;
  $('#speedTitle').textContent = SPEED_TITLES[phase] || SPEED_TITLES.intro;
  const screens = { intro: '#speedIntro', type: '#speedTypeScreen', speak: '#speedSpeakScreen', result: '#speedResultScreen' };
  Object.entries(screens).forEach(([key, sel]) => {
    const node = $(sel);
    if (node) node.hidden = key !== phase;
  });
  const modal = $('.speed-modal');
  if (modal) modal.scrollTop = 0;
}

function stopTypeTimer() {
  if (ui.speed && ui.speed.typeTimer) {
    clearInterval(ui.speed.typeTimer);
    ui.speed.typeTimer = null;
  }
}

function startTypeTimer() {
  stopTypeTimer();
  ui.speed.typeTimer = setInterval(updateTypeLive, 100);
}

function setTypeError(text) {
  const node = $('#speedTypeError');
  if (node) node.textContent = text || '';
}

function setSpeakError(text) {
  const node = $('#speedSpeakError');
  if (node) node.textContent = text || '';
}

function setSpeakStatus(text, stateName = 'ready') {
  const node = $('#speedSpeakStatus');
  if (!node) return;
  node.textContent = text;
  node.dataset.state = stateName;
}

function showPasteNote() {
  const note = $('#speedPasteNote');
  if (!note) return;
  note.hidden = false;
  if (ui.speed.pasteTimer) clearTimeout(ui.speed.pasteTimer);
  ui.speed.pasteTimer = setTimeout(() => {
    ui.speed.pasteTimer = null;
    note.hidden = true;
  }, 3500);
}

function blockSpeedPaste(event) {
  if (!event || !ui.speed.open) return;
  event.preventDefault();
  showPasteNote();
}

async function startSpeedTest() {
  if (ui.speed.open) return;
  const info = await loadSpeedInfo();
  if (!info) return;
  if (ui.onboarding.visible) {
    const profileSaved = await saveProfileFromOnboarding();
    if (!profileSaved) return;
  }
  const cfg = (ui.state && ui.state.config) || {};
  const lastId = (cfg.speed_test && cfg.speed_test.passage_id) || '';
  const passageId = nextSpeedPassageId(info.passages, lastId);
  const passage = info.passages.find((p) => p.id === passageId) || info.passages[0];
  resetSpeedRun();
  ui.speed.open = true;
  ui.speed.passage = passage;
  ui.speed.passageId = passage.id;
  $('#speedModal').classList.remove('hidden');
  setTypeError('');
  setSpeakError('');
  setSpeedScreen('intro');
  $('#speedStartType').focus();
}

function closeSpeedTest() {
  const speed = ui.speed;
  if (!speed.open) return;
  stopTypeTimer();
  if (speed.pasteTimer) {
    clearTimeout(speed.pasteTimer);
    speed.pasteTimer = null;
  }
  if (speed.phase === 'speak') {
    if (ui.state && ui.state.engineState && ui.state.engineState !== 'idle') {
      api.action('cancel').catch(() => {});
    }
    api.speedTestPhase('idle').catch(() => {});
  }
  speed.open = false;
  speed.phase = 'idle';
  speed.speakActive = false;
  speed.speakBusy = false;
  const modal = $('#speedModal');
  if (modal) modal.classList.add('hidden');
  renderChrome();
}

function updateTypeLive() {
  const speed = ui.speed;
  if (!speed.open || speed.phase !== 'type' || !speed.passage) return;
  const input = $('#speedTypeInput');
  const words = tokensForScoring(input ? input.value : '');
  const total = tokensForScoring(speed.passage.text).length;
  $('#speedTypeWords').textContent = `${words.length} / ${total}`;
  if (!speed.typeStartedAt) {
    $('#speedTypeTime').textContent = '0.0 s';
    $('#speedTypeLiveWpm').textContent = '—';
    return;
  }
  const elapsed = Math.max(0, (performance.now() - speed.typeStartedAt) / 1000);
  $('#speedTypeTime').textContent = `${elapsed.toFixed(1)} s`;
  $('#speedTypeLiveWpm').textContent = elapsed >= 1 && words.length ? String(Math.round(words.length * 60 / elapsed)) : '—';
}

function beginTypeRound() {
  const speed = ui.speed;
  if (!speed.open || !speed.passage) return;
  speed.typedText = '';
  speed.typedMs = 0;
  speed.typedScore = null;
  speed.typeStartedAt = 0;
  speed.typeDone = false;
  setSpeedScreen('type');
  $('#speedTypePassage').textContent = speed.passage.text;
  const input = $('#speedTypeInput');
  input.value = '';
  input.readOnly = false;
  setTypeError('');
  $('#speedPasteNote').hidden = true;
  startTypeTimer();
  updateTypeLive();
  requestAnimationFrame(() => input.focus());
}

function onSpeedTypeInput() {
  const speed = ui.speed;
  if (!speed.open || speed.phase !== 'type' || speed.typeDone || speed.saving) return;
  const value = $('#speedTypeInput').value;
  if (!speed.passage) return;
  if (!speed.typeStartedAt && value.trim()) speed.typeStartedAt = performance.now();
  updateTypeLive();
  if (!speed.typeStartedAt) return;
  // Finish when every passage word is typed. Capitals and punctuation do not count.
  if (tokensForScoring(value).join(' ') === tokensForScoring(speed.passage.text).join(' ')) finishTyping();
}

async function finishTyping() {
  const speed = ui.speed;
  if (!speed.open || speed.phase !== 'type' || speed.typeDone || speed.saving) return;
  const value = $('#speedTypeInput').value;
  if (!value.trim()) {
    setTypeError('Type the passage first.');
    return;
  }
  if (!speed.typeStartedAt) return;
  speed.typeDone = true;
  speed.saving = true;
  stopTypeTimer();
  setTypeError('');
  try {
    const res = await api.speedTestScore({
      passage_id: speed.passageId,
      typed_text: value,
      typed_ms: Math.round(performance.now() - speed.typeStartedAt),
    });
    speed.saving = false;
    if (!speed.open || speed.phase !== 'type') return;
    if (!res || !res.ok) {
      speed.typeDone = false;
      startTypeTimer();
      setTypeError((res && res.error) || 'Could not score the typing round.');
      return;
    }
    const typing = res.typing || {};
    if (!typing.valid) {
      speed.typeDone = false;
      startTypeTimer();
      setTypeError(typing.error || 'The typing round did not count. Fix the text and finish again.');
      return;
    }
    speed.typedText = value;
    speed.typedMs = Number(typing.ms) || 0;
    speed.typedScore = typing;
    showSpeakRound();
  } catch (err) {
    speed.saving = false;
    speed.typeDone = false;
    startTypeTimer();
    setTypeError(errText(err));
  }
}

function showSpeakRound() {
  const speed = ui.speed;
  setSpeedScreen('speak');
  $('#speedSpeakPassage').textContent = speed.passage.text;
  const typed = speed.typedScore || {};
  $('#speedTypedChip').textContent = `Typed: ${typed.wpm} wpm net · ${fmtPercent(typed.accuracy)} accuracy`;
  const keys = $('#speedSpeakKeys');
  keys.textContent = '';
  keys.appendChild(el('span', 'hint', 'Your push-to-talk keys:'));
  appendKeycaps(keys, ((ui.state && ui.state.config && ui.state.config.hotkey) || 'ctrl+alt'));
  const input = $('#speedSpeakInput');
  input.value = '';
  input.readOnly = false;
  setSpeakError('');
  speed.speakSeq = Number(ui.state && ui.state.resultSeq) || 0;
  speed.speakErrorSeq = Number(ui.state && ui.state.errorSeq) || 0;
  speed.speakPendingError = '';
  speed.speakActive = true;
  speed.speakBusy = false;
  speed.saving = false;
  speed.record = null;
  $('#speedSpeakRetry').hidden = true;
  $('#speedTypingOnly').disabled = false;
  setSpeakStatus('Hold your push-to-talk keys and read the passage aloud. Release the keys when you finish.', 'ready');
  api.speedTestPhase('dictating').catch(() => {});
  requestAnimationFrame(() => input.focus());
}

function retrySpeakRound() {
  const speed = ui.speed;
  if (!speed.open || speed.phase !== 'speak') return;
  const input = $('#speedSpeakInput');
  input.readOnly = false;
  input.value = '';
  setSpeakError('');
  speed.speakSeq = Number(ui.state && ui.state.resultSeq) || 0;
  speed.speakErrorSeq = Number(ui.state && ui.state.errorSeq) || 0;
  speed.speakPendingError = '';
  speed.speakActive = true;
  speed.speakBusy = false;
  speed.saving = false;
  $('#speedSpeakRetry').hidden = true;
  $('#speedTypingOnly').disabled = false;
  setSpeakStatus('Hold your push-to-talk keys and read the passage aloud. Release the keys when you finish.', 'ready');
  api.speedTestPhase('dictating').catch(() => {});
  requestAnimationFrame(() => input.focus());
}

function failSpeakRound(message) {
  const speed = ui.speed;
  speed.speakActive = false;
  speed.speakBusy = false;
  const input = $('#speedSpeakInput');
  if (input) input.readOnly = false;
  if (message) setSpeakError(message);
  setSpeakStatus('The dictation round did not count. Try again, or use the typing result only.', 'error');
  const retry = $('#speedSpeakRetry');
  if (retry) retry.hidden = false;
}

function handleSpeedDictationState(snapshot) {
  const speed = ui.speed;
  if (!snapshot || !speed.open || speed.phase !== 'speak' || !speed.speakActive) return;
  const engine = snapshot.engineState || 'idle';
  const input = $('#speedSpeakInput');
  if (input) input.readOnly = engine === 'recording' || engine === 'committing';
  if (engine === 'recording') {
    setSpeakStatus(snapshot.paused
      ? 'Recording is paused. Resume it, or release the keys to finish.'
      : 'Listening… Read the passage aloud.', 'live');
  } else if (engine === 'committing') {
    setSpeakStatus('Turning speech into text…', 'live');
  } else if (engine === 'inserting') {
    setSpeakStatus('Inserting the text…', 'live');
  } else if (engine === 'idle' && !speed.speakBusy) {
    setSpeakStatus('Hold your push-to-talk keys and read the passage aloud. Release the keys when you finish.', 'ready');
  }
  const errSeq = Number(snapshot.errorSeq) || 0;
  if (errSeq !== speed.speakErrorSeq) {
    speed.speakErrorSeq = errSeq;
    speed.speakPendingError = (snapshot.lastError && snapshot.lastError.message) || 'Dictation did not work.';
  }
  const seq = Number(snapshot.resultSeq) || 0;
  if (engine === 'idle' && seq !== speed.speakSeq && snapshot.lastResult && !speed.speakBusy && !speed.saving) {
    speed.speakSeq = seq;
    speed.speakPendingError = '';
    speed.speakBusy = true;
    const text = String(snapshot.lastResult.text || '');
    if (input) {
      input.readOnly = false;
      input.value = text;
    }
    evaluateSpeakResult(snapshot.lastResult);
    return;
  }
  if (engine === 'idle' && speed.speakPendingError && !speed.speakBusy && !speed.saving) {
    const message = speed.speakPendingError;
    speed.speakPendingError = '';
    failSpeakRound(message);
  }
}

async function evaluateSpeakResult(result) {
  const speed = ui.speed;
  const text = String((result && result.text) || '');
  const durationMs = Number(result && result.duration_ms) || 0;
  const insertMs = Number(result && result.latency_ms) || 0;
  if (!text.trim()) {
    const reason = result && result.ok === false && result.message
      ? String(result.message)
      : 'No text was captured. Try the dictation round again.';
    failSpeakRound(reason);
    return;
  }
  setSpeakStatus(`Heard ${tokensForScoring(text).length} words in ${fmtSeconds(durationMs)}. Scoring…`, 'live');
  try {
    const res = await api.speedTestScore({
      passage_id: speed.passageId,
      typed_text: speed.typedText,
      typed_ms: speed.typedMs,
      spoken_text: text,
      spoken_ms: durationMs,
      insert_ms: insertMs,
    });
    if (!speed.open || speed.phase !== 'speak') return;
    if (!res || !res.ok) {
      failSpeakRound((res && res.error) || 'Could not score the dictation round.');
      return;
    }
    const voice = res.voice || {};
    if (!voice.valid) {
      failSpeakRound(voice.error || 'The dictation round did not match the passage closely enough. Try again.');
      return;
    }
    await saveSpeedResult(text, durationMs, insertMs);
  } catch (err) {
    if (speed.open && speed.phase === 'speak') failSpeakRound(errText(err));
  }
}

async function saveSpeedResult(spokenText, spokenMs, insertMs) {
  const speed = ui.speed;
  const withVoice = spokenText !== undefined && spokenText !== null;
  speed.saving = true;
  if (withVoice) $('#speedSpeakRetry').hidden = true;
  const payload = { passage_id: speed.passageId, typed_text: speed.typedText, typed_ms: speed.typedMs };
  if (withVoice) {
    payload.spoken_text = spokenText;
    payload.spoken_ms = spokenMs;
    payload.insert_ms = insertMs;
  }
  try {
    const res = await api.speedTestSave(payload);
    speed.saving = false;
    if (!res || !res.ok) {
      const message = (res && res.error) || 'Could not save the speed test result.';
      if (speed.open && speed.phase === 'speak') {
        if (withVoice) failSpeakRound(message);
        else {
          showToast(message, 'error');
          retrySpeakRound();
        }
      }
      return false;
    }
    if (res.config) {
      if (ui.state) ui.state.config = res.config;
      ui.configSerialized = JSON.stringify(res.config);
    }
    speed.record = res.speed_test || null;
    speed.speakActive = false;
    speed.speakBusy = false;
    speed.saving = false;
    api.speedTestPhase('idle').catch(() => {});
    showSpeedResult(speed.record);
    return true;
  } catch (err) {
    speed.saving = false;
    if (speed.open && speed.phase === 'speak') {
      if (withVoice) failSpeakRound(errText(err));
      else {
        showToast(errText(err), 'error');
        retrySpeakRound();
      }
    }
    return false;
  }
}

async function useTypingOnly() {
  const speed = ui.speed;
  if (!speed.open || speed.phase !== 'speak' || speed.saving) return;
  speed.speakActive = false;
  speed.speakBusy = true;
  speed.speakPendingError = '';
  const retry = $('#speedSpeakRetry');
  if (retry) retry.hidden = true;
  const onlyBtn = $('#speedTypingOnly');
  if (onlyBtn) onlyBtn.disabled = true;
  if (ui.state && ui.state.engineState && ui.state.engineState !== 'idle') {
    api.action('cancel').catch(() => {});
  }
  await saveSpeedResult();
}

function showSpeedResult(record) {
  const speed = ui.speed;
  const typing = (record && record.typing) || speed.typedScore || {};
  const voice = record && record.voice ? record.voice : null;
  setSpeedScreen('result');
  setSpeakError('');
  $('#speedTypingBig').textContent = typing.wpm !== undefined ? String(typing.wpm) : '—';
  $('#speedTypingMeta').textContent = `${fmtPercent(typing.accuracy)} accuracy · ${typing.correct_words} of ${typing.total_words} words · ${fmtSeconds(typing.ms)} typing`;
  const voiceCard = $('#speedVoiceCard');
  if (voice) {
    voiceCard.classList.remove('muted');
    $('#speedVoiceBig').textContent = String(voice.wpm);
    $('#speedVoiceMeta').textContent = `${fmtPercent(voice.accuracy)} accuracy · ${voice.correct_words} of ${voice.total_words} words · ${fmtSeconds(voice.ms)} speaking + ${fmtSeconds(voice.insert_ms)} insert`;
    const speedup = Number(record.speedup) || Math.round((voice.wpm / typing.wpm) * 100) / 100;
    if (speedup >= 1.05) {
      $('#speedVerdict').textContent = `FreeFlow is ${fmtTimes(speedup)} faster than your typing.`;
    } else if (speedup > 0.95) {
      $('#speedVerdict').textContent = 'On this passage, typing and FreeFlow are about the same speed.';
    } else {
      $('#speedVerdict').textContent = `On this passage, typing was ${fmtTimes(1 / speedup)} faster than FreeFlow.`;
    }
    $('#speedVerdictSub').textContent = `You type at ${typing.wpm} wpm net. With FreeFlow you speak at ${voice.wpm} wpm net.`;
    const typingSeconds = (Number(typing.ms) || 0) / 1000;
    const dictationSeconds = ((Number(voice.ms) || 0) + (Number(voice.insert_ms) || 0)) / 1000;
    const saved = Number(record.time_saved_seconds) || 0;
    $('#speedSavedLine').textContent = saved > 0
      ? `Time saved on this passage: ${saved.toFixed(1)} s. Typing took ${typingSeconds.toFixed(1)} s; speaking and insert took ${dictationSeconds.toFixed(1)} s.`
      : `No time saved on this passage. Typing took ${typingSeconds.toFixed(1)} s; speaking and insert took ${dictationSeconds.toFixed(1)} s.`;
  } else {
    voiceCard.classList.add('muted');
    $('#speedVoiceBig').textContent = '—';
    $('#speedVoiceMeta').textContent = 'Dictation round skipped.';
    $('#speedVerdict').textContent = `You type at ${typing.wpm} wpm net.`;
    $('#speedVerdictSub').textContent = 'Typing result saved. Run the dictation round to compare your voice.';
    $('#speedSavedLine').textContent = `Typing took ${((Number(typing.ms) || 0) / 1000).toFixed(1)} s.`;
  }
  $('#speedBaselineNote').textContent = `Insights → Time saved now uses your typing speed of ${typing.wpm} wpm from this test instead of the default 40 wpm.`;
  renderChrome();
  $('#speedDone').focus();
}

function bindSpeedTest() {
  const typeInput = $('#speedTypeInput');
  if (!typeInput) return;
  typeInput.addEventListener('input', onSpeedTypeInput);
  typeInput.addEventListener('paste', blockSpeedPaste);
  typeInput.addEventListener('drop', blockSpeedPaste);
  $('#speedPasteNote').hidden = true;
  $('#speedStartType').addEventListener('click', beginTypeRound);
  $('#speedIntroCancel').addEventListener('click', closeSpeedTest);
  $('#speedClose').addEventListener('click', closeSpeedTest);
  $('#speedTypeBack').addEventListener('click', () => {
    if (!ui.speed.open || ui.speed.saving) return;
    stopTypeTimer();
    setTypeError('');
    setSpeedScreen('intro');
  });
  $('#speedTypeFinish').addEventListener('click', () => finishTyping());
  $('#speedSpeakRetry').addEventListener('click', retrySpeakRound);
  $('#speedSpeakCancel').addEventListener('click', closeSpeedTest);
  $('#speedTypingOnly').addEventListener('click', useTypingOnly);
  $('#speedDone').addEventListener('click', closeSpeedTest);
  $('#speedAgain').addEventListener('click', async () => {
    closeSpeedTest();
    await startSpeedTest();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !ui.speed.open || ui.capture) return;
    // In the typing and speaking rounds, Esc belongs to the test or to the dictation cancel key.
    if (ui.speed.phase === 'type' || ui.speed.phase === 'speak') return;
    event.preventDefault();
    closeSpeedTest();
  });
}

/* ---------------------------------- init ---------------------------------- */

async function init() {
  bindNav();
  bindHome();
  bindHistory();
  bindDictionary();
  bindSnippets();
  bindShortcuts();
  bindSettings();
  bindSpeedTest();
  populateStaticSelects();
  api.onState(applyState);
  if (typeof api.onStartAtLoginChanged === 'function') {
    api.onStartAtLoginChanged((res) => applyLoginState(res));
  }
  try {
    const snapshot = await api.getState();
    applyState(snapshot);
  } catch (err) {
    showToast('Could not load FreeFlow state: ' + errText(err), 'error');
  }
  refreshDevices(false);
  refreshLoginSetting();
  refreshDisplays();
  renderDictionarySuggestions();
  renderUpdateInfo(ui.state);
}

document.addEventListener('DOMContentLoaded', init);
