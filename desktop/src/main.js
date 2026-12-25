'use strict';

const {
  app, BrowserWindow, ipcMain, Tray, Menu, nativeImage, screen, clipboard, shell, dialog,
} = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { BackendClient } = require('./backend');

const APP_ROOT = path.join(__dirname, '..');
const PROJECT_ROOT = path.join(APP_ROOT, '..');
const ASSETS = path.join(APP_ROOT, 'assets');
const RENDERER = path.join(APP_ROOT, 'renderer');
const PRELOAD = path.join(__dirname, 'preload.js');
const ICON = path.join(ASSETS, 'icon.png');

const SMOKE = process.argv.includes('--smoke');
const SMOKE_DIR = process.env.FREEFLOW_SMOKE_DIR || '';
const START_HIDDEN = process.argv.includes('--hidden');

// A stable AppUserModelID lets Windows show FreeFlow's tray notices under the app name.
if (process.platform === 'win32') app.setAppUserModelId('com.freeflow.dictation');

const DATA_DIR = process.env.FREEFLOW_HOME
  || path.join(process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming'), 'FreeFlow');
const LOG_DIR = path.join(DATA_DIR, 'logs');
const LOG_FILE = path.join(LOG_DIR, 'desktop.log');

// Keep all app data in the same folder as the Python core config and history.
app.setPath('userData', DATA_DIR);
app.setPath('sessionData', path.join(DATA_DIR, 'electron'));

// Bar window: mostly transparent. Idle shows a 9 px capsule at the right edge;
// on hover it expands into the label + buttons cluster (about 270 px wide).
const BAR = { width: 280, height: 116, rightGap: 2, micCenterY: 52 };
const CAPTION = { width: 360, height: 118, gap: 10 };

let hubWin = null;
let barWin = null;
let captionWin = null;
let tray = null;
let trayNoticeShown = false;
let backend = null;
let isQuitting = false;
let overlayHideTimer = null;
let historyRefreshTimer = null;

const smokeErrors = [];
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const state = {
  config: null,
  appInfo: { version: '', python: '', platform: '' },
  engineState: 'idle',
  resultSeq: 0,
  errorSeq: 0,
  handsFree: false,
  partial: '',
  insertingText: '',
  lastResult: null,
  lastError: null,
  model: { state: 'loading', model: '', kind: 'local' },
  history: [],
  devices: [],
  devicesLoaded: false,
  hotkeysPaused: false,
  hotkeysStarted: false,
  hotkeyNotice: '',
  overlayVisible: true,
  connected: false,
  backendStatus: 'starting',
  backendMessage: '',
  outcomePending: false,
};

function log(...parts) {
  const line = `${new Date().toISOString()} ${parts.join(' ')}`;
  try {
    fs.mkdirSync(LOG_DIR, { recursive: true });
    try {
      const stat = fs.statSync(LOG_FILE);
      if (stat.size > 1500000) {
        try { fs.renameSync(LOG_FILE, LOG_FILE + '.old'); } catch (_) {}
      }
    } catch (_) {}
    fs.appendFileSync(LOG_FILE, line + '\n', 'utf8');
  } catch (_) {}
  console.log(line);
}

// ---------------------------------------------------------------------------
// State helpers
// ---------------------------------------------------------------------------

function hubPayload() {
  return JSON.parse(JSON.stringify(state));
}

function overlayPayload() {
  return {
    state: state.engineState,
    backendStatus: state.backendStatus,
    resultId: state.resultSeq,
    errorId: state.errorSeq,
    handsFree: state.handsFree,
    partial: state.partial,
    insertingText: state.insertingText,
    lastResult: state.lastResult,
    lastError: state.lastError,
    model: state.model,
    connected: state.connected,
    overlayVisible: state.overlayVisible,
    hotkeys: state.config
      ? {
          ptt: state.config.hotkey,
          handsFree: state.config.hands_free_hotkey,
          cancel: state.config.cancel_key,
        }
      : null,
  };
}

function broadcastOverlay() {
  const payload = overlayPayload();
  for (const win of [barWin, captionWin]) {
    if (win && !win.isDestroyed()) win.webContents.send('overlay:update', payload);
  }
}

function broadcastState() {
  if (hubWin && !hubWin.isDestroyed()) hubWin.webContents.send('state:update', hubPayload());
  broadcastOverlay();
}

// ---------------------------------------------------------------------------
// Overlay caption card (companion to the slim bar)
// ---------------------------------------------------------------------------

function clearOverlayHideTimer() {
  if (overlayHideTimer) {
    clearTimeout(overlayHideTimer);
    overlayHideTimer = null;
  }
}

function showCaption() {
  if (!captionWin || captionWin.isDestroyed()) return;
  if (!state.overlayVisible) return;
  positionCaption();
  if (!SMOKE) captionWin.showInactive();
}

function hideCaption() {
  clearOverlayHideTimer();
  state.outcomePending = false;
  if (captionWin && !captionWin.isDestroyed()) captionWin.hide();
}

function scheduleCaptionHide(ms) {
  clearOverlayHideTimer();
  state.outcomePending = true;
  overlayHideTimer = setTimeout(() => {
    overlayHideTimer = null;
    state.outcomePending = false;
    if (captionWin && !captionWin.isDestroyed()) captionWin.hide();
  }, ms);
}

function applyOverlayVisibility() {
  const wanted = !state.config || state.config.show_overlay !== false;
  state.overlayVisible = wanted;
  if (!barWin || barWin.isDestroyed()) return;
  if (!wanted) {
    barWin.hide();
    clearOverlayHideTimer();
    if (captionWin && !captionWin.isDestroyed()) captionWin.hide();
  } else if (!SMOKE) {
    positionBar();
    // Start click-through; the renderer asks for mouse input when the pointer enters the bar.
    barWin.setIgnoreMouseEvents(true, { forward: true });
    barWin.showInactive();
  }
}

function positionBar() {
  if (!barWin || barWin.isDestroyed()) return;
  const display = screen.getPrimaryDisplay();
  const wa = display.workArea;
  const x = Math.round(wa.x + wa.width - BAR.width - BAR.rightGap);
  const y = Math.round(wa.y + Math.max(0, (wa.height - BAR.height) * 0.5));
  barWin.setBounds({ x, y, width: BAR.width, height: BAR.height });
}

function positionCaption() {
  if (!captionWin || captionWin.isDestroyed() || !barWin || barWin.isDestroyed()) return;
  const display = screen.getPrimaryDisplay();
  const wa = display.workArea;
  const bar = barWin.getBounds();
  // Sit left of the expanded bar cluster, centered on the mic button.
  let x = bar.x - CAPTION.width - CAPTION.gap;
  let y = bar.y + BAR.micCenterY - Math.round(CAPTION.height / 2);
  x = Math.max(wa.x + 8, x);
  y = Math.min(Math.max(wa.y + 8, y), wa.y + wa.height - CAPTION.height - 8);
  captionWin.setBounds({ x, y, width: CAPTION.width, height: CAPTION.height });
}

// ---------------------------------------------------------------------------
// Windows
// ---------------------------------------------------------------------------

function attachConsoleLogging(win, label) {
  win.webContents.on('console-message', (...args) => {
    let level;
    let message;
    if (args.length >= 2 && args[1] && typeof args[1] === 'object') {
      level = args[1].level;
      message = args[1].message;
    } else {
      level = args[1];
      message = args[2];
    }
    const isError = level === 'error' || level === 3;
    if (isError) {
      const text = `${label} console error: ${message}`;
      smokeErrors.push(text);
      log(text);
    } else if (typeof message === 'string' && message.startsWith('[ff]')) {
      log(`${label}: ${message}`);
    }
  });
  win.webContents.on('did-fail-load', (_e, code, desc, url) => {
    const text = `${label} failed to load ${url}: ${desc} (${code})`;
    smokeErrors.push(text);
    log(text);
  });
  win.webContents.on('render-process-gone', (_e, details) => {
    const text = `${label} renderer stopped: ${details.reason}`;
    smokeErrors.push(text);
    log(text);
  });
}

function hardenNavigation(win) {
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//i.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, url) => {
    // Only the page that was originally loaded may stay in this window.
    if (url === win.webContents.getURL()) return;
    event.preventDefault();
    if (/^https?:\/\//i.test(url)) shell.openExternal(url);
  });
}

function createHubWindow() {
  hubWin = new BrowserWindow({
    width: 1060,
    height: 720,
    minWidth: 920,
    minHeight: 620,
    show: false,
    backgroundColor: '#0a0c12',
    icon: ICON,
    title: 'FreeFlow',
    titleBarStyle: 'hidden',
    titleBarOverlay: {
      color: '#0a0c12',
      symbolColor: '#9aa4b8',
      height: 46,
    },
    webPreferences: {
      preload: PRELOAD,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
      backgroundThrottling: false,
      additionalArguments: ['--ff-role=hub'],
      ...(SMOKE ? { offscreen: true } : {}),
    },
  });
  hubWin.loadFile(path.join(RENDERER, 'hub.html'));
  attachConsoleLogging(hubWin, 'hub');
  hardenNavigation(hubWin);

  hubWin.once('ready-to-show', () => {
    if (!SMOKE && !START_HIDDEN) {
      hubWin.show();
      hubWin.focus();
    }
  });
  hubWin.on('focus', () => {
    if (!backend || !state.connected || isQuitting) return;
    state.hotkeysPaused = true;
    backend.request('hotkeys.pause').catch(() => {});
  });
  hubWin.on('blur', () => {
    if (!backend || !state.connected || isQuitting) return;
    state.hotkeysPaused = false;
    backend.request('hotkeys.resume').catch(() => {});
  });
  hubWin.on('close', (event) => {
    if (!isQuitting) {
      event.preventDefault();
      hubWin.hide();
      showTrayNotice();
    }
  });
  // Minimizing also sends FreeFlow to the system tray instead of the taskbar.
  hubWin.on('minimize', () => {
    if (isQuitting) return;
    hubWin.hide();
    showTrayNotice();
  });
  hubWin.on('closed', () => {
    hubWin = null;
  });
  hubWin.webContents.on('did-finish-load', () => {
    if (hubWin && !hubWin.isDestroyed()) hubWin.webContents.send('state:update', hubPayload());
  });
}

function createBarWindow() {
  barWin = new BrowserWindow({
    width: BAR.width,
    height: BAR.height,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    alwaysOnTop: true,
    focusable: false,
    hasShadow: false,
    show: false,
    backgroundColor: '#00000000',
    roundedCorners: false,
    webPreferences: {
      preload: PRELOAD,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
      backgroundThrottling: false,
      additionalArguments: ['--ff-role=bar'],
      ...(SMOKE ? { offscreen: true } : {}),
    },
  });
  barWin.loadFile(path.join(RENDERER, 'bar.html'));
  attachConsoleLogging(barWin, 'bar');
  hardenNavigation(barWin);
  // Click-through until the pointer enters the capsule or the bar is active.
  if (!SMOKE) barWin.setIgnoreMouseEvents(true, { forward: true });
  barWin.once('ready-to-show', () => {
    positionBar();
    if (!SMOKE) applyOverlayVisibility();
  });
  barWin.on('closed', () => {
    barWin = null;
  });
}

function createCaptionWindow() {
  captionWin = new BrowserWindow({
    width: CAPTION.width,
    height: CAPTION.height,
    frame: false,
    transparent: true,
    resizable: false,
    movable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    alwaysOnTop: true,
    focusable: false,
    hasShadow: false,
    show: false,
    backgroundColor: '#00000000',
    roundedCorners: false,
    webPreferences: {
      preload: PRELOAD,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
      backgroundThrottling: false,
      additionalArguments: ['--ff-role=caption'],
      ...(SMOKE ? { offscreen: true } : {}),
    },
  });
  captionWin.loadFile(path.join(RENDERER, 'caption.html'));
  attachConsoleLogging(captionWin, 'caption');
  hardenNavigation(captionWin);
  captionWin.setIgnoreMouseEvents(true, { forward: true });
  captionWin.once('ready-to-show', () => {
    if (barWin && !barWin.isDestroyed()) {
      barWin.setAlwaysOnTop(true, 'screen-saver');
      barWin.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
      captionWin.setAlwaysOnTop(true, 'screen-saver');
      captionWin.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
    }
    positionCaption();
  });
  captionWin.on('closed', () => {
    captionWin = null;
  });
}

function showHub() {
  if (!hubWin || hubWin.isDestroyed()) createHubWindow();
  if (hubWin.isMinimized()) hubWin.restore();
  hubWin.show();
  hubWin.focus();
}

// ---------------------------------------------------------------------------
// Tray
// ---------------------------------------------------------------------------

function trayStatusLabel() {
  if (state.backendStatus === 'fatal') return 'Speech engine offline';
  if (!state.connected) return state.backendStatus === 'restarting' ? 'Restarting speech engine…' : 'Starting speech engine…';
  if (state.engineState === 'recording') return state.handsFree ? 'Listening (hands-free)…' : 'Listening…';
  if (state.engineState === 'committing') return 'Transcribing…';
  if (state.engineState === 'inserting') return 'Inserting text…';
  if (state.model.state === 'loading') return 'Loading speech model…';
  if (state.model.state === 'error') return 'Speech model failed to load';
  return 'Ready';
}

function trayImage() {
  // The .ico has 16-256 px sizes, so Windows picks a crisp icon for the tray and DPI scale.
  if (process.platform === 'win32') {
    const ico = nativeImage.createFromPath(path.join(ASSETS, 'icon.ico'));
    if (!ico.isEmpty()) return ico;
  }
  return nativeImage.createFromPath(ICON).resize({ width: 32, height: 32, quality: 'best' });
}

function loginItemSupported() {
  return process.platform === 'win32' && app.isPackaged;
}

function getStartAtLogin() {
  if (!loginItemSupported()) return { supported: false, enabled: false };
  // Smoke runs must never read or change the real Windows startup list.
  if (SMOKE) return { supported: true, enabled: false };
  try {
    const info = app.getLoginItemSettings({ path: process.execPath, args: ['--hidden'] });
    return { supported: true, enabled: Boolean(info.openAtLogin) };
  } catch (err) {
    log('login item read error: ' + err.message);
    return { supported: false, enabled: false };
  }
}

function notifyLoginChanged() {
  const info = getStartAtLogin();
  if (hubWin && !hubWin.isDestroyed()) hubWin.webContents.send('login:changed', info);
}

function setStartAtLogin(enabled) {
  const supported = loginItemSupported();
  if (!supported) {
    return { ok: false, supported: false, enabled: false, error: 'Start with Windows is only available in the installed app.' };
  }
  if (SMOKE) {
    return { ok: false, supported: true, enabled: false, error: 'Start with Windows is disabled in smoke mode.' };
  }
  try {
    app.setLoginItemSettings({
      openAtLogin: Boolean(enabled),
      path: process.execPath,
      args: ['--hidden'],
      name: 'FreeFlow',
    });
    const info = getStartAtLogin();
    updateTray();
    notifyLoginChanged();
    return { ok: true, ...info };
  } catch (err) {
    log('login item update error: ' + err.message);
    const info = getStartAtLogin();
    notifyLoginChanged();
    return { ok: false, ...info, supported: true, error: 'Could not update Start with Windows: ' + err.message };
  }
}

function showTrayNotice() {
  if (trayNoticeShown || SMOKE || !tray || tray.isDestroyed()) return;
  trayNoticeShown = true;
  try {
    const image = trayImage();
    tray.displayBalloon({
      icon: image.isEmpty() ? undefined : image,
      iconType: 'info',
      title: 'FreeFlow is still running in the system tray',
      content: 'Click the tray icon to open FreeFlow. Right-click it for dictation or Quit.',
    });
  } catch (err) {
    log('tray notice error: ' + err.message);
  }
}

function updateTray() {
  if (!tray) return;
  const label = trayStatusLabel();
  const login = getStartAtLogin();
  tray.setToolTip('FreeFlow — ' + label);
  const lastText = (state.lastResult && state.lastResult.text) || (state.history[0] && state.history[0].text) || '';
  const menu = Menu.buildFromTemplate([
    { label, enabled: false },
    { type: 'separator' },
    { label: 'Open FreeFlow', click: () => showHub() },
    { label: 'Start hands-free dictation', click: () => { runAction('start-hands-free', { fromTray: true }).catch(() => {}); } },
    {
      label: 'Stop and insert',
      enabled: state.engineState === 'recording',
      click: () => { runAction('stop-insert').catch(() => {}); },
    },
    {
      label: 'Cancel dictation',
      enabled: state.engineState !== 'idle',
      click: () => { cancelDictation().catch(() => {}); },
    },
    { type: 'separator' },
    {
      label: 'Copy last transcript',
      enabled: Boolean(lastText),
      click: () => {
        if (lastText) clipboard.writeText(lastText);
      },
    },
    ...(login.supported ? [{
      label: 'Start with Windows (system tray)',
      type: 'checkbox',
      checked: login.enabled,
      click: (item) => {
        const res = setStartAtLogin(Boolean(item.checked));
        if (res && res.ok === false) log('login item toggle failed: ' + res.error);
        updateTray();
      },
    }] : []),
    { type: 'separator' },
    { label: 'Quit FreeFlow', click: () => quitApp() },
  ]);
  tray.setContextMenu(menu);
}

function createTray() {
  try {
    const image = trayImage();
    tray = new Tray(image);
    tray.on('click', () => showHub());
    tray.on('double-click', () => showHub());
    updateTray();
  } catch (err) {
    log('tray error: ' + err.message);
    tray = null;
  }
}

// ---------------------------------------------------------------------------
// Backend event handling
// ---------------------------------------------------------------------------

function refreshHistory() {
  if (!backend || !state.connected) return Promise.resolve();
  return backend.request('history.list', { limit: 5000 })
    .then((result) => {
      state.history = Array.isArray(result.entries) ? result.entries : [];
      if (hubWin && !hubWin.isDestroyed()) hubWin.webContents.send('state:update', hubPayload());
    })
    .catch(() => {});
}

function scheduleHistoryRefresh() {
  if (historyRefreshTimer) clearTimeout(historyRefreshTimer);
  historyRefreshTimer = setTimeout(() => {
    historyRefreshTimer = null;
    refreshHistory();
  }, 180);
}

function loadDevices() {
  if (!backend || !state.connected) return Promise.resolve([]);
  return backend.request('devices.list')
    .then((result) => {
      state.devices = Array.isArray(result.devices) ? result.devices : [];
      state.devicesLoaded = true;
      return state.devices;
    })
    .catch(() => {
      state.devicesLoaded = true;
      return [];
    });
}

function handleBackendEvent(name, payload) {
  switch (name) {
    case 'ready': {
      state.connected = true;
      state.backendStatus = 'ready';
      state.backendMessage = '';
      state.config = payload.config || state.config;
      state.engineState = payload.state || 'idle';
      state.model = payload.model || state.model;
      state.hotkeysPaused = Boolean(payload.hotkeys_paused);
      state.hotkeysStarted = Boolean(payload.hotkeys_started);
      state.appInfo = {
        version: payload.version || '',
        python: payload.python || '',
        platform: payload.platform || '',
      };
      state.partial = '';
      state.insertingText = '';
      state.handsFree = false;
      state.hotkeyNotice = payload.hotkey_error || '';
      // Hub may have opened and taken focus before the engine was ready.
      if (!SMOKE && hubWin && !hubWin.isDestroyed() && hubWin.isFocused()) {
        state.hotkeysPaused = true;
        backend.request('hotkeys.pause').catch(() => {});
      }
      applyOverlayVisibility();
      refreshHistory();
      loadDevices().then(() => broadcastState());
      broadcastState();
      updateTray();
      break;
    }
    case 'model': {
      state.model = payload || state.model;
      broadcastState();
      updateTray();
      break;
    }
    case 'config': {
      state.config = payload;
      applyOverlayVisibility();
      broadcastState();
      updateTray();
      break;
    }
    case 'state': {
      const next = payload.state || 'idle';
      const prev = state.engineState;
      state.engineState = next;
      if (next === 'recording') {
        state.partial = '';
        state.insertingText = '';
        state.handsFree = Boolean(payload.hands_free);
        state.lastError = null;
        state.outcomePending = false;
        clearOverlayHideTimer();
        showCaption();
      } else if (next === 'committing') {
        showCaption();
      } else if (next === 'inserting') {
        state.insertingText = payload.text || '';
        showCaption();
      } else if (next === 'idle') {
        state.handsFree = false;
        if (payload.cancelled) {
          state.partial = '';
          state.insertingText = '';
          hideCaption();
        } else if (!state.outcomePending) {
          hideCaption();
        }
      }
      if (prev !== next) updateTray();
      broadcastState();
      break;
    }
    case 'partial': {
      state.partial = payload.text || '';
      if (state.engineState === 'recording' || state.engineState === 'committing') showCaption();
      broadcastState();
      break;
    }
    case 'hands_free': {
      state.handsFree = true;
      broadcastState();
      break;
    }
    case 'result': {
      state.resultSeq += 1;
      state.lastResult = payload;
      state.lastError = null;
      state.partial = '';
      state.insertingText = '';
      showCaption();
      scheduleCaptionHide(payload.ok ? 3200 : 5600);
      broadcastState();
      scheduleHistoryRefresh();
      updateTray();
      break;
    }
    case 'error': {
      state.errorSeq += 1;
      state.lastError = payload;
      state.partial = '';
      state.insertingText = '';
      showCaption();
      scheduleCaptionHide(5600);
      broadcastState();
      updateTray();
      break;
    }
    case 'hotkeys': {
      if (payload && payload.ok === false) {
        state.hotkeyNotice = payload.message || 'Global hotkeys could not start.';
        state.hotkeysStarted = false;
        broadcastState();
      }
      break;
    }
    case 'history': {
      if (payload && payload.cleared) {
        state.history = [];
        if (hubWin && !hubWin.isDestroyed()) hubWin.webContents.send('state:update', hubPayload());
      }
      break;
    }
    case 'protocol_error': {
      log('protocol error: ' + (payload && payload.message));
      break;
    }
    default:
      break;
  }
}

function setupBackend() {
  backend = new BackendClient({
    projectRoot: PROJECT_ROOT,
    resourcesPath: process.resourcesPath,
    isPackaged: app.isPackaged,
    log,
  });
  backend.on('spawned', (label) => {
    log('starting core: ' + label);
    state.backendStatus = 'starting';
    state.backendMessage = '';
    state.connected = false;
    broadcastState();
    updateTray();
  });
  backend.on('event', (name, payload) => {
    try {
      handleBackendEvent(name, payload);
    } catch (err) {
      log('event handler error (' + name + '): ' + (err && err.stack || err));
    }
  });
  backend.on('exit', ({ code }) => {
    state.connected = false;
    state.engineState = 'idle';
    state.handsFree = false;
    state.outcomePending = false;
    hideCaption();
    broadcastState();
    updateTray();
    log('core exited with code ' + code);
  });
  backend.on('restarting', () => {
    state.backendStatus = 'restarting';
    broadcastState();
    updateTray();
  });
  backend.on('fatal', (message) => {
    state.backendStatus = 'fatal';
    state.backendMessage = message;
    broadcastState();
    updateTray();
    log('backend fatal: ' + message);
  });
  backend.start();
}

function restartBackend() {
  if (!backend) return;
  state.backendStatus = 'starting';
  state.backendMessage = '';
  state.connected = false;
  broadcastState();
  updateTray();
  backend.restart();
}

// ---------------------------------------------------------------------------
// Dictation actions (hide Hub first so text goes to the previous app)
// ---------------------------------------------------------------------------

async function prepareTargetFromHub() {
  if (!hubWin || hubWin.isDestroyed() || !hubWin.isVisible()) return;
  const wasFocused = hubWin.isFocused();
  hubWin.hide();
  if (wasFocused) await sleep(220);
}

async function startDictation(options = {}) {
  if (!backend) return { ok: false, error: 'Speech engine is not running.' };
  if (!state.connected) return { ok: false, error: state.backendMessage || 'The speech engine is starting.' };
  if (state.engineState !== 'idle') return { ok: true, skipped: true };
  await prepareTargetFromHub();
  // A tray menu click briefly takes focus; give Windows a moment to restore the app.
  if (options && options.fromTray) await sleep(200);
  const result = await backend.request('engine.start', { hands_free: true });
  return { ok: true, result };
}

async function toggleDictation() {
  if (!backend) return { ok: false, error: 'Speech engine is not running.' };
  if (!state.connected) return { ok: false, error: state.backendMessage || 'The speech engine is starting.' };
  if (state.engineState === 'idle' || state.engineState === 'recording') {
    await prepareTargetFromHub();
  }
  const result = await backend.request('engine.toggle', { hands_free: true });
  return { ok: true, result };
}

async function stopFromHub() {
  if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not running.' };
  await prepareTargetFromHub();
  const result = await backend.request('engine.commit');
  return { ok: true, result };
}

async function cancelDictation() {
  if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not running.' };
  const result = await backend.request('engine.cancel');
  return { ok: true, result };
}

function copyLastTranscript() {
  const text = (state.lastResult && state.lastResult.text) || (state.history[0] && state.history[0].text) || '';
  if (!text) return { ok: false, error: 'Nothing to copy yet.' };
  clipboard.writeText(text);
  return { ok: true, text };
}

async function runAction(name, args) {
  switch (name) {
    case 'start-hands-free':
      return startDictation(args || {});
    case 'toggle':
      return toggleDictation();
    case 'stop-insert':
      return stopFromHub();
    case 'cancel':
      return cancelDictation();
    case 'show-hub':
      showHub();
      return { ok: true };
    case 'hide-hub':
      if (hubWin && !hubWin.isDestroyed()) hubWin.hide();
      return { ok: true };
    case 'copy-last':
      return copyLastTranscript();
    case 'restart-backend':
      restartBackend();
      return { ok: true };
    case 'open-data':
      fs.mkdirSync(DATA_DIR, { recursive: true });
      await shell.openPath(DATA_DIR);
      return { ok: true };
    case 'copy-text':
      clipboard.writeText(String((args && args.text) || '').slice(0, 200000));
      return { ok: true };
    case 'quit':
      quitApp();
      return { ok: true };
    default:
      return { ok: false, error: 'Unknown action: ' + name };
  }
}

function quitApp() {
  if (isQuitting) return;
  isQuitting = true;
  clearOverlayHideTimer();
  if (historyRefreshTimer) clearTimeout(historyRefreshTimer);
  try {
    if (tray) tray.destroy();
  } catch (_) {}
  tray = null;

  const finish = () => {
    for (const win of [hubWin, barWin, captionWin]) {
      try {
        if (win && !win.isDestroyed()) win.destroy();
      } catch (_) {}
    }
    app.quit();
  };

  // Give the core a moment to exit cleanly (stdin close or its 700 ms kill timer).
  if (backend && backend.proc) {
    let finished = false;
    const go = () => {
      if (finished) return;
      finished = true;
      finish();
    };
    backend.once('exit', go);
    try {
      backend.stop();
    } catch (_) {
      go();
      return;
    }
    setTimeout(go, 1100);
  } else {
    finish();
  }
}

// ---------------------------------------------------------------------------
// IPC
// ---------------------------------------------------------------------------

function isHubSender(event) {
  return Boolean(hubWin && !hubWin.isDestroyed() && event.sender === hubWin.webContents);
}

function isOverlaySender(event) {
  const barOk = Boolean(barWin && !barWin.isDestroyed() && event.sender === barWin.webContents);
  const captionOk = Boolean(captionWin && !captionWin.isDestroyed() && event.sender === captionWin.webContents);
  return barOk || captionOk;
}

const NOT_ALLOWED = { ok: false, error: 'Not allowed.' };

function registerIpc() {
  ipcMain.handle('app:get-state', (event) => (isHubSender(event) ? hubPayload() : null));

  ipcMain.handle('config:update', async (event, config) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (!backend || !state.connected) {
      return { ok: false, error: 'The speech engine is not ready yet.' };
    }
    try {
      const result = await backend.request('config.update', { config });
      state.config = result.config || config;
      state.hotkeyNotice = result.hotkey_error || '';
      applyOverlayVisibility();
      broadcastState();
      updateTray();
      return { ok: true, ...result };
    } catch (err) {
      return { ok: false, error: err.message || 'Could not save the settings.' };
    }
  });

  ipcMain.handle('devices:list', async (event) => {
    if (!isHubSender(event)) return { ok: false, error: 'Not allowed.', devices: [] };
    try {
      if (backend && state.connected) {
        state.devices = await loadDevices();
        broadcastState();
      }
      return { ok: true, devices: state.devices || [] };
    } catch (err) {
      return { ok: false, error: err.message, devices: [] };
    }
  });

  ipcMain.handle('history:list', async (event) => {
    if (!isHubSender(event)) return { ok: false, error: 'Not allowed.', entries: [] };
    try {
      await refreshHistory();
      return { ok: true, entries: state.history };
    } catch (err) {
      return { ok: false, error: err.message, entries: state.history };
    }
  });

  ipcMain.handle('history:clear', async (event) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    try {
      if (backend && state.connected) await backend.request('history.clear');
      state.history = [];
      broadcastState();
      return { ok: true };
    } catch (err) {
      return { ok: false, error: err.message };
    }
  });

  ipcMain.handle('clipboard:write', (event, text) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    clipboard.writeText(String(text || '').slice(0, 200000));
    return { ok: true };
  });

  ipcMain.handle('dialog:confirm', async (event, options) => {
    if (!isHubSender(event) || SMOKE) return false;
    const win = BrowserWindow.fromWebContents(event.sender);
    const opts = options || {};
    const res = await dialog.showMessageBox(win, {
      type: 'question',
      buttons: ['Cancel', String(opts.confirmLabel || 'Continue')],
      defaultId: 0,
      cancelId: 0,
      title: 'FreeFlow',
      message: String(opts.message || 'Are you sure?'),
      detail: String(opts.detail || ''),
      noLink: true,
    });
    return res.response === 1;
  });

  ipcMain.handle('login:get', (event) => {
    if (!isHubSender(event)) return { supported: false, enabled: false };
    return getStartAtLogin();
  });

  ipcMain.handle('login:set', (event, enabled) => {
    if (!isHubSender(event)) return { ok: false, supported: false, enabled: false, error: 'Not allowed.' };
    return setStartAtLogin(Boolean(enabled));
  });

  ipcMain.handle('action', async (event, payload) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    const name = payload && payload.name;
    try {
      return await runAction(name, payload || {});
    } catch (err) {
      return { ok: false, error: err.message || 'Action failed.' };
    }
  });

  ipcMain.on('bar:click', (event) => {
    if (!barWin || barWin.isDestroyed() || event.sender !== barWin.webContents) return;
    toggleDictation().catch((err) => log('bar click error: ' + err.message));
  });

  ipcMain.on('bar:hover', (event, hovered) => {
    if (!barWin || barWin.isDestroyed() || event.sender !== barWin.webContents) return;
    // Only accept mouse input while the pointer is over the visible bar; keep the rest click-through.
    if (!SMOKE) barWin.setIgnoreMouseEvents(!hovered, { forward: true });
  });

  ipcMain.on('bar:open-hub', (event) => {
    if (!barWin || barWin.isDestroyed() || event.sender !== barWin.webContents) return;
    showHub();
  });

  ipcMain.on('overlay:ready', (event) => {
    if (!isOverlaySender(event)) return;
    // A reloaded bar renderer starts collapsed with no pointer captured: reset click-through.
    if (!SMOKE && barWin && !barWin.isDestroyed() && event.sender === barWin.webContents) {
      barWin.setIgnoreMouseEvents(true, { forward: true });
    }
    broadcastOverlay();
  });
}

// ---------------------------------------------------------------------------
// Smoke test mode (automated check, no visible windows)
// ---------------------------------------------------------------------------

async function waitForRenderer(win, selector, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const ok = await win.webContents.executeJavaScript(
        `Boolean(document.querySelector(${JSON.stringify(selector)}))`,
      );
      if (ok) return;
    } catch (_) {}
    await sleep(120);
  }
  throw new Error('Renderer element did not appear: ' + selector);
}

async function runSmoke() {
  const shots = SMOKE_DIR;
  if (shots) fs.mkdirSync(shots, { recursive: true });
  const writeResult = (obj) => {
    try {
      if (shots) {
        fs.mkdirSync(shots, { recursive: true });
        fs.writeFileSync(path.join(shots, 'smoke-result.json'), JSON.stringify(obj, null, 2), 'utf8');
      }
    } catch (err) {
      console.error('could not write smoke result: ' + err.message);
    }
  };
  const shot = async (win, name) => {
    try {
      const image = await win.webContents.capturePage();
      if (image.isEmpty()) throw new Error('empty image');
      if (shots) fs.writeFileSync(path.join(shots, name), image.toPNG());
    } catch (err) {
      smokeErrors.push('capture ' + name + ': ' + err.message);
    }
  };
  const js = (code) => hubWin.webContents.executeJavaScript(code, true);

  try {
    const deadline = Date.now() + 120000;
    while (Date.now() < deadline) {
      if (state.connected && state.model && (state.model.state === 'ready' || state.model.state === 'error')) break;
      if (state.backendStatus === 'fatal') throw new Error('backend fatal: ' + state.backendMessage);
      await sleep(200);
    }
    if (!state.connected) throw new Error('backend did not connect within 120 s');
    if (state.model.state !== 'ready') throw new Error('model not ready: ' + JSON.stringify(state.model));

    await waitForRenderer(hubWin, '#nav button[data-view="home"]');
    // Wait until the renderer has received the ready state and painted it.
    const uiDeadline = Date.now() + 15000;
    while (Date.now() < uiDeadline) {
      const readyText = await js(`document.querySelector('#enginePillText')?.textContent || ''`).catch(() => '');
      const titleText = await js(`document.querySelector('#heroTitle')?.textContent || ''`).catch(() => '');
      if (readyText === 'Engine ready' && titleText === 'Ready when you are') break;
      await sleep(150);
    }
    await sleep(700);

    const checks = await js(`(() => ({
      title: document.title,
      navCount: document.querySelectorAll('#nav button[data-view]').length,
      views: [...document.querySelectorAll('.view')].map(v => v.id),
      version: document.querySelector('#versionLabel')?.textContent || '',
      pushLabel: document.querySelector('#heroKeys')?.textContent || '',
    }))()`);
    if (checks.navCount !== 6) throw new Error('expected 6 nav items, got ' + checks.navCount);
    if (checks.views.length !== 6) throw new Error('expected 6 views, got ' + checks.views.join(','));

    // The preload bridge must work from the sandboxed renderer.
    const bridgeOk = await js(`window.freeflow.getState().then(s => Boolean(s && s.connected && s.config))`);
    if (!bridgeOk) throw new Error('preload bridge getState failed');

    // Each window gets only its own API surface.
    const roleChecks = {
      hub: await js(`({ config: typeof window.freeflow.updateConfig, state: typeof window.freeflow.onState,
        loginGet: typeof window.freeflow.getStartAtLogin, loginSet: typeof window.freeflow.setStartAtLogin })`),
      bar: await barWin.webContents.executeJavaScript(`({
        onOverlay: typeof window.freeflow.onOverlay, barClick: typeof window.freeflow.barClick,
        barHover: typeof window.freeflow.barHover, openHub: typeof window.freeflow.openHub,
        onLevel: typeof window.freeflow.onLevel, config: typeof window.freeflow.updateConfig,
        loginGet: typeof window.freeflow.getStartAtLogin, loginSet: typeof window.freeflow.setStartAtLogin
      })`),
      caption: await captionWin.webContents.executeJavaScript(`({
        onOverlay: typeof window.freeflow.onOverlay, barClick: typeof window.freeflow.barClick,
        barHover: typeof window.freeflow.barHover, openHub: typeof window.freeflow.openHub,
        config: typeof window.freeflow.updateConfig,
        loginGet: typeof window.freeflow.getStartAtLogin, loginSet: typeof window.freeflow.setStartAtLogin
      })`),
    };
    if (roleChecks.hub.config !== 'function' || roleChecks.hub.state !== 'function'
      || roleChecks.hub.loginGet !== 'function' || roleChecks.hub.loginSet !== 'function') throw new Error('hub preload API missing');
    if (roleChecks.bar.onOverlay !== 'function' || roleChecks.bar.barClick !== 'function'
      || roleChecks.bar.barHover !== 'function' || roleChecks.bar.openHub !== 'function') throw new Error('bar preload API missing');
    if (roleChecks.bar.onLevel !== 'undefined') throw new Error('bar preload still exposes the removed level meter');
    if (roleChecks.bar.config !== 'undefined' || roleChecks.bar.loginGet !== 'undefined'
      || roleChecks.bar.loginSet !== 'undefined') throw new Error('bar preload exposes hub privileges');
    if (roleChecks.caption.onOverlay !== 'function') throw new Error('caption preload API missing');
    if (roleChecks.caption.barClick !== 'undefined' || roleChecks.caption.barHover !== 'undefined'
      || roleChecks.caption.openHub !== 'undefined' || roleChecks.caption.config !== 'undefined'
      || roleChecks.caption.loginGet !== 'undefined' || roleChecks.caption.loginSet !== 'undefined') throw new Error('caption preload exposes extra privileges');

    // The app must run in the Windows system tray, with a real tray icon and startup APIs.
    const trayState = (() => {
      const exists = Boolean(tray && !tray.isDestroyed());
      let bounds = null;
      try { bounds = exists ? tray.getBounds() : null; } catch (_) {}
      return {
        exists,
        bounds,
        clickHandlers: exists ? tray.listenerCount('click') : 0,
        doubleClickHandlers: exists ? tray.listenerCount('double-click') : 0,
      };
    })();
    if (!trayState.exists) throw new Error('tray icon was not created');
    if (!trayState.bounds || trayState.bounds.width <= 0 || trayState.bounds.height <= 0) {
      throw new Error('tray icon has no on-screen bounds: ' + JSON.stringify(trayState));
    }
    if (trayState.clickHandlers < 1 || trayState.doubleClickHandlers < 1) throw new Error('tray click handlers missing');
    const loginProbe = await js(`Promise.all([window.freeflow.getStartAtLogin(), window.freeflow.setStartAtLogin(true)])`);
    if (!loginProbe[0] || typeof loginProbe[0].supported !== 'boolean') throw new Error('login:get failed: ' + JSON.stringify(loginProbe));
    if (loginProbe[1] && loginProbe[1].ok === true) throw new Error('login:set must not write the Windows registry in smoke mode');

    await shot(hubWin, 'hub-home.png');

    // Bar: collapsed capsule at rest, expands on hover into label + buttons.
    const barIdleState = await barWin.webContents.executeJavaScript(`({
      expanded: document.querySelector('#barRoot').classList.contains('expanded'),
      state: document.querySelector('#barRoot').dataset.state
    })`);
    if (barIdleState.expanded || barIdleState.state !== 'idle') throw new Error('bar should start as a collapsed idle capsule: ' + JSON.stringify(barIdleState));
    await shot(barWin, 'bar-idle.png');
    const hoverPoint = await barWin.webContents.executeJavaScript(`(() => {
      const r = document.querySelector('#capsule').getBoundingClientRect();
      const x = r.left + r.width / 2;
      const y = r.top + r.height / 2;
      window.dispatchEvent(new MouseEvent('mousemove', { clientX: x, clientY: y, bubbles: true }));
      return { x, y };
    })()`);
    await sleep(450);
    const hoverState = await barWin.webContents.executeJavaScript(`({
      expanded: document.querySelector('#barRoot').classList.contains('expanded'),
      label: document.querySelector('#barLabel')?.textContent || '',
      hasMic: Boolean(document.querySelector('#micBtn')),
      hasHub: Boolean(document.querySelector('#hubBtn'))
    })`);
    if (!hoverState.expanded) throw new Error('bar did not expand on hover');
    if (!/Dictate/.test(hoverState.label) || !/Ctrl\+Alt/.test(hoverState.label)) throw new Error('bar hover label wrong: ' + hoverState.label);
    await shot(barWin, 'bar-hover.png');
    await barWin.webContents.executeJavaScript(`window.dispatchEvent(new MouseEvent('mousemove', { clientX: 2, clientY: 2, bubbles: true }))`);
    await sleep(350);
    const collapsedAgain = await barWin.webContents.executeJavaScript(`!document.querySelector('#barRoot').classList.contains('expanded')`);
    if (!collapsedAgain) throw new Error('bar did not collapse when the pointer left');

    let loginSettingUi = null;
    for (const view of ['history', 'dictionary', 'snippets', 'shortcuts', 'settings']) {
      await js(`document.querySelector('#nav button[data-view="${view}"]').click()`);
      await waitForRenderer(hubWin, '#view-' + view + '.active');
      await sleep(450);
      const active = await js(`document.querySelector('.view.active')?.id`);
      if (active !== 'view-' + view) throw new Error('view switch failed: ' + view + ' -> ' + active);
      await shot(hubWin, 'hub-' + view + '.png');
      if (view === 'settings') {
        loginSettingUi = await js(`({
          hidden: document.querySelector('#startAtLoginRow')?.hidden,
          disabled: document.querySelector('#startAtLogin')?.disabled,
          checked: document.querySelector('#startAtLogin')?.checked
        })`);
        if (loginSettingUi.hidden === Boolean(loginProbe[0].supported)) {
          throw new Error('Start with Windows row visibility is wrong: ' + JSON.stringify({ loginSettingUi, loginGet: loginProbe[0] }));
        }
        if (loginProbe[0].supported && loginSettingUi.disabled) throw new Error('Start with Windows checkbox should be enabled in the packaged app');
        if (!loginProbe[0].supported && !loginSettingUi.hidden) throw new Error('Start with Windows row should be hidden when unsupported');
      }
    }

    // Keybind capture modal and synthetic chord handling.
    await js(`document.querySelector('#nav button[data-view="shortcuts"]').click()`);
    await sleep(500);
    await js(`document.querySelector('[data-capture="hotkey"]').click()`);
    await sleep(450);
    const modalOpen = await js(`!document.querySelector('#captureModal').classList.contains('hidden')`);
    if (!modalOpen) throw new Error('shortcut capture modal did not open');
    await shot(hubWin, 'hub-shortcuts-modal.png');
    await js(`(() => {
      const fire = (type, init) => document.dispatchEvent(new KeyboardEvent(type, Object.assign({ bubbles: true, cancelable: true }, init)));
      fire('keydown', { code: 'KeyK', key: 'k', ctrlKey: true, altKey: true });
      fire('keyup', { code: 'KeyK', key: 'k', ctrlKey: true, altKey: true });
      fire('keyup', { code: 'ControlLeft', key: 'Control', ctrlKey: false, altKey: true });
      fire('keyup', { code: 'AltLeft', key: 'Alt', ctrlKey: false, altKey: false });
    })()`);
    await sleep(550);
    const captureState = await js(`({
      modalClosed: document.querySelector('#captureModal').classList.contains('hidden'),
      shortcutDirty: document.querySelector('#saveShortcuts')?.classList.contains('dirty') || false,
      capturedKeys: [...document.querySelectorAll('#shortcutGrid .shortcut-card')][0]?.querySelectorAll('.sc-keys kbd').length || 0
    })`);
    if (!captureState.modalClosed) throw new Error('capture modal did not close after chord');
    if (!captureState.shortcutDirty) throw new Error('capturing a chord did not mark shortcuts dirty');
    if (captureState.capturedKeys !== 3) throw new Error('expected 3 keycaps after capture, got ' + captureState.capturedKeys);

    // Save the captured keybind through the real UI -> IPC -> Python bridge path.
    await js(`document.querySelector('#saveShortcuts').click()`);
    const saveDeadline = Date.now() + 15000;
    let keybindSaved = false;
    while (Date.now() < saveDeadline) {
      const snapshot = await js(`window.freeflow.getState()`);
      if (snapshot && snapshot.config && snapshot.config.hotkey === 'ctrl+alt+k') {
        keybindSaved = true;
        break;
      }
      await sleep(150);
    }
    if (!keybindSaved) throw new Error('saved shortcut did not reach the config');
    if (!state.hotkeysPaused) {
      // Hub is hidden in smoke and never focused; nothing to check here.
    }
    await sleep(350);
    // Go back to Home and confirm the hero reflects the new push-to-talk keys.
    await js(`document.querySelector('#nav button[data-view="home"]').click()`);
    await waitForRenderer(hubWin, '#view-home.active');
    await sleep(450);
    const heroAfterSave = await js(`document.querySelector('#heroKeys')?.textContent || ''`);
    if (!/Ctrl.*Alt.*K/.test(heroAfterSave)) throw new Error('hero keys did not update after save: ' + heroAfterSave);

    // Simulated live states for visual checks of the bar, caption and Home.
    state.engineState = 'recording';
    state.handsFree = true;
    state.partial = 'Let us meet at 7pm and send the notes to the team.';
    state.lastError = null;
    state.outcomePending = false;
    showCaption();
    broadcastState();
    await sleep(700);
    await shot(hubWin, 'hub-home-live.png');
    await shot(barWin, 'bar-recording.png');
    await shot(captionWin, 'caption-recording.png');

    state.engineState = 'committing';
    state.partial = 'Let us meet at 7pm and send the notes to the team.';
    broadcastState();
    await sleep(500);
    await shot(barWin, 'bar-transcribing.png');
    await shot(captionWin, 'caption-transcribing.png');

    state.engineState = 'inserting';
    state.insertingText = 'Let’s meet at 7pm and send the notes to the team.';
    broadcastState();
    await sleep(450);
    await shot(captionWin, 'caption-inserting.png');

    state.engineState = 'idle';
    state.partial = '';
    state.insertingText = '';
    state.resultSeq += 1;
    state.lastResult = {
      session: 1, ok: true, text: 'Let’s meet at 7pm and send the notes to the team.',
      latency_ms: 412, method: 'clipboard',
    };
    state.connected = true;
    broadcastState();
    await sleep(650);
    await shot(barWin, 'bar-result.png');
    await shot(captionWin, 'caption-result.png');

    const overlayDom = {
      barHasState: await barWin.webContents.executeJavaScript(`document.querySelector('#barRoot')?.dataset.state || ''`),
      barLabel: await barWin.webContents.executeJavaScript(`document.querySelector('#barLabel')?.textContent || ''`),
      captionText: await captionWin.webContents.executeJavaScript(`document.querySelector('#captionText')?.textContent || ''`),
    };

    // Offline and model-error states must render distinct labels, not just "Starting…".
    const barState = () => barWin.webContents.executeJavaScript(`({
      state: document.querySelector('#barRoot')?.dataset.state || '',
      label: document.querySelector('#barLabel')?.textContent || '',
      expanded: document.querySelector('#barRoot')?.classList.contains('expanded') || false
    })`);
    const previousModel = state.model;
    state.connected = true;
    state.model = Object.assign({}, previousModel, { state: 'error' });
    broadcastState();
    await sleep(300);
    const modelErrorState = await barState();
    if (modelErrorState.state !== 'error' || !/Model error/.test(modelErrorState.label)) {
      throw new Error('bar did not show the model error state: ' + JSON.stringify(modelErrorState));
    }
    state.model = previousModel;
    state.connected = false;
    state.backendStatus = 'fatal';
    broadcastState();
    await sleep(300);
    const offlineState = await barState();
    if (offlineState.state !== 'offline' || !/Engine offline/.test(offlineState.label)) {
      throw new Error('bar did not show the offline state: ' + JSON.stringify(offlineState));
    }
    state.connected = true;
    state.backendStatus = 'ready';
    broadcastState();
    await sleep(250);
    const restoredState = await barState();
    if (restoredState.state !== 'idle' || !/Dictate/.test(restoredState.label)) {
      throw new Error('bar did not return to idle after the state checks: ' + JSON.stringify(restoredState));
    }

    // The round Hub button must open the Hub through IPC.
    if (hubWin.isVisible()) throw new Error('hub was visible before the bar Hub-button click');
    await barWin.webContents.executeJavaScript(`document.querySelector('#hubBtn').click()`);
    await sleep(500);
    const hubOpenedFromBar = hubWin.isVisible();
    if (!hubOpenedFromBar) throw new Error('the bar Hub button did not open the Hub');

    // Closing the Hub must hide it to the tray and keep the app running.
    hubWin.close();
    await sleep(300);
    const closeToTray = {
      hubExists: Boolean(hubWin && !hubWin.isDestroyed()),
      hubVisible: Boolean(hubWin && !hubWin.isDestroyed() && hubWin.isVisible()),
      trayAlive: Boolean(tray && !tray.isDestroyed()),
    };
    if (!closeToTray.hubExists || closeToTray.hubVisible || !closeToTray.trayAlive) {
      throw new Error('closing the Hub did not hide it to the tray: ' + JSON.stringify(closeToTray));
    }

    const summary = {
      ok: smokeErrors.length === 0,
      backendLabel: backend ? backend.launchLabel : '',
      model: state.model,
      checks,
      roleChecks,
      captureState,
      barHover: { idle: barIdleState, expanded: hoverState, collapsedAgain, hoverPoint },
      hubOpenedFromBar,
      closeToTray,
      tray: trayState,
      loginProbe,
      loginSettingUi,
      stateChecks: { modelError: modelErrorState, offline: offlineState, restored: restoredState },
      savedHotkey: state.config ? state.config.hotkey : '',
      overlayDom,
      errors: smokeErrors.slice(),
      configKeys: state.config ? Object.keys(state.config).length : 0,
    };
    writeResult(summary);
    if (smokeErrors.length) throw new Error('renderer errors: ' + smokeErrors.join(' | '));
    log('SMOKE OK');
    isQuitting = true;
    try { backend.stop(); } catch (_) {}
    await sleep(150);
    app.exit(0);
  } catch (err) {
    const message = (err && err.stack) || String(err);
    console.error('SMOKE_FAIL ' + message);
    writeResult({ ok: false, error: message, errors: smokeErrors.slice() });
    isQuitting = true;
    try { if (backend) backend.stop(); } catch (_) {}
    await sleep(150);
    app.exit(1);
  }
}

// ---------------------------------------------------------------------------
// App lifecycle
// ---------------------------------------------------------------------------

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    showHub();
  });

  app.whenReady().then(async () => {
    Menu.setApplicationMenu(null);
    registerIpc();
    createHubWindow();
    createBarWindow();
    createCaptionWindow();
    createTray();
    setupBackend();

    screen.on('display-metrics-changed', () => {
      positionBar();
      positionCaption();
    });
    screen.on('display-added', () => {
      positionBar();
      positionCaption();
    });
    screen.on('display-removed', () => {
      positionBar();
      positionCaption();
    });

    if (SMOKE) {
      runSmoke();
    }
  });

  app.on('before-quit', () => {
    isQuitting = true;
    if (backend) backend.stop();
  });

  app.on('window-all-closed', () => {
    // FreeFlow keeps running in the tray.
    if (isQuitting) app.quit();
  });

  app.on('activate', () => {
    showHub();
  });
}
