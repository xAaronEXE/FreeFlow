'use strict';

const {
  app, BrowserWindow, ipcMain, Tray, Menu, nativeImage, screen, clipboard, shell, dialog,
} = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { spawn } = require('node:child_process');
const { BackendClient } = require('./backend');
const { fetchLatestRelease, normalizeRelease, updateStateName, downloadInstaller } = require('./updater');

const APP_ROOT = path.join(__dirname, '..');
const PROJECT_ROOT = path.join(APP_ROOT, '..');
const ASSETS = path.join(APP_ROOT, 'assets');
const RENDERER = path.join(APP_ROOT, 'renderer');
const PRELOAD = path.join(__dirname, 'preload.js');
const ICON = path.join(ASSETS, 'icon.png');

const SMOKE = process.argv.includes('--smoke');
const SMOKE_DIR = process.env.FREEFLOW_SMOKE_DIR || '';
const START_HIDDEN = process.argv.includes('--hidden');

// A smoke/test run must never show a window, dialog or popup on the user's
// screen. Crashes are written to the smoke result instead of an error dialog.
function smokeCrash(error) {
  const message = (error && error.stack) || String(error);
  try {
    if (SMOKE_DIR) {
      fs.mkdirSync(SMOKE_DIR, { recursive: true });
      fs.writeFileSync(path.join(SMOKE_DIR, 'smoke-result.json'), JSON.stringify({ ok: false, error: 'main process crash: ' + message, errors: [] }, null, 2), 'utf8');
    }
  } catch (_) {}
  try {
    const dir = process.env.FREEFLOW_HOME || os.tmpdir();
    fs.mkdirSync(dir, { recursive: true });
    fs.appendFileSync(path.join(dir, 'smoke-crash.log'), `${new Date().toISOString()} ${message}\n`);
  } catch (_) {}
  console.error('SMOKE_CRASH ' + message);
  app.exit(1);
}
if (SMOKE) {
  process.on('uncaughtException', smokeCrash);
  process.on('unhandledRejection', smokeCrash);
}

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
// The caption window has a 6 px transparent margin around the visible card.
// gap is the visible space between that card and the bar's label pill.
const CAPTION = { width: 360, height: 118, gap: 6, cardPad: 6, fallbackClusterLeft: 88 };
// Small update notice window. It never takes keyboard focus and auto-hides.
const UPDATE = { width: 440, height: 98, margin: 14, hideMs: 12000 };

let hubWin = null;
let barWin = null;
let captionWin = null;
let updateWin = null;
let updatePopupTimer = null;
let updateCheckTimer = null;
let updateRetryTimer = null;
let updateNotifiedVersion = '';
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
  insights: null,
  paused: false,
  updateInfo: {
    status: 'idle', latest: '', url: '', available: false, message: '', channel: 'stable',
    downloading: false, installing: false, progress: 0,
    installer_url: '', installer_name: '', installer_size: 0, installer_sha256: '',
  },
  barClusterLeft: null,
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
  speedTestPhase: 'idle',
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
    paused: Boolean(state.paused && state.engineState === 'recording'),
    partial: state.partial,
    insertingText: state.insertingText,
    lastResult: state.lastResult,
    lastError: state.lastError,
    model: state.model,
    connected: state.connected,
    overlayVisible: state.overlayVisible,
    captionSize: (state.config && state.config.caption_size) || 'medium',
    hotkeys: state.config
      ? {
          ptt: state.config.hotkey,
          handsFree: state.config.hands_free_hotkey,
          pause: state.config.pause_hotkey,
          cancel: state.config.cancel_key,
        }
      : null,
    update: {
      state: updateStateName(state.updateInfo),
      status: state.updateInfo.status,
      available: Boolean(state.updateInfo.available),
      latest: state.updateInfo.latest,
      progress: Number(state.updateInfo.progress) || 0,
    },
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
  broadcastUpdate();
}

function updatePopupPayload() {
  return {
    status: state.updateInfo.status,
    state: updateStateName(state.updateInfo),
    latest: state.updateInfo.latest,
    available: Boolean(state.updateInfo.available),
    url: state.updateInfo.url,
    current: state.appInfo.version || app.getVersion(),
    downloading: Boolean(state.updateInfo.downloading),
    installing: Boolean(state.updateInfo.installing),
    progress: Number(state.updateInfo.progress) || 0,
    message: state.updateInfo.message || '',
  };
}

function broadcastUpdate() {
  if (updateWin && !updateWin.isDestroyed()) {
    updateWin.webContents.send('update:show', updatePopupPayload());
  }
}

function dismissUpdatePopup() {
  if (updatePopupTimer) {
    clearTimeout(updatePopupTimer);
    updatePopupTimer = null;
  }
  if (updateWin && !updateWin.isDestroyed()) updateWin.hide();
}

function positionUpdatePopup() {
  if (!updateWin || updateWin.isDestroyed()) return;
  const wa = targetDisplay().workArea;
  updateWin.setBounds({
    x: Math.round(wa.x + wa.width - UPDATE.width - UPDATE.margin),
    y: Math.round(wa.y + UPDATE.margin),
    width: UPDATE.width,
    height: UPDATE.height,
  });
}

function showUpdatePopup(info, options = {}) {
  if (!info || !info.available) return;
  if (SMOKE && !options.smoke) return;
  if (!updateWin || updateWin.isDestroyed()) createUpdateWindow();
  if (!updateWin || updateWin.isDestroyed()) return;
  positionUpdatePopup();
  updateWin.webContents.send('update:show', { ...updatePopupPayload(), ...info });
  updateWin.showInactive();
  updateNotifiedVersion = String(info.latest || '');
  armUpdatePopupTimer();
}

function armUpdatePopupTimer() {
  if (updatePopupTimer) {
    clearTimeout(updatePopupTimer);
    updatePopupTimer = null;
  }
  // Keep the card open while an update downloads or installs.
  if (state.updateInfo.downloading || state.updateInfo.installing) return;
  updatePopupTimer = setTimeout(() => {
    updatePopupTimer = null;
    dismissUpdatePopup();
  }, UPDATE.hideMs);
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

function targetDisplay() {
  const wanted = state.config && state.config.display_id ? String(state.config.display_id) : '';
  if (wanted) {
    const match = screen.getAllDisplays().find((d) => String(d.id) === wanted);
    if (match) return match;
  }
  return screen.getPrimaryDisplay();
}

function positionBar() {
  if (!barWin || barWin.isDestroyed()) return;
  const display = targetDisplay();
  const wa = display.workArea;
  const x = Math.round(wa.x + wa.width - BAR.width - BAR.rightGap);
  const placement = (state.config && state.config.bar_position) || 'right';
  let y;
  if (placement === 'top-right') y = Math.round(wa.y + 10);
  else if (placement === 'bottom-right') y = Math.round(wa.y + wa.height - BAR.height - 10);
  else y = Math.round(wa.y + Math.max(0, (wa.height - BAR.height) * 0.5));
  barWin.setBounds({ x, y, width: BAR.width, height: BAR.height });
}

function captionClusterLeft() {
  // The bar renderer reports where its expanded cluster (label pill + buttons)
  // starts inside the 280 px bar window. The window is mostly transparent, so
  // measuring from the cluster keeps the caption almost touching the label.
  const reported = Number(state.barClusterLeft);
  if (Number.isFinite(reported) && reported >= 0 && reported <= BAR.width) return reported;
  return CAPTION.fallbackClusterLeft;
}

function positionCaption() {
  if (!captionWin || captionWin.isDestroyed() || !barWin || barWin.isDestroyed()) return;
  const display = targetDisplay();
  const wa = display.workArea;
  const bar = barWin.getBounds();
  // Put the visible right edge of the card CAPTION.gap px left of the label
  // pill, centered on the mic button. The caption window's transparent padding
  // overlaps the empty part of the bar window instead of leaving a wide gap.
  const clusterLeft = captionClusterLeft();
  let x = bar.x + clusterLeft - CAPTION.width - CAPTION.gap + CAPTION.cardPad;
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
    if (!SMOKE && /^https?:\/\//i.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, url) => {
    // Only the page that was originally loaded may stay in this window.
    if (url === win.webContents.getURL()) return;
    event.preventDefault();
    if (!SMOKE && /^https?:\/\//i.test(url)) shell.openExternal(url);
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
    // The fair speed test keeps global shortcuts active while its dictation round waits.
    if (state.speedTestPhase === 'dictating') return;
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

function createUpdateWindow() {
  updateWin = new BrowserWindow({
    width: UPDATE.width,
    height: UPDATE.height,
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
      additionalArguments: ['--ff-role=update'],
      ...(SMOKE ? { offscreen: true } : {}),
    },
  });
  updateWin.loadFile(path.join(RENDERER, 'update.html'));
  attachConsoleLogging(updateWin, 'update');
  hardenNavigation(updateWin);
  updateWin.once('ready-to-show', () => {
    if (updateWin && !updateWin.isDestroyed()) positionUpdatePopup();
  });
  updateWin.on('closed', () => {
    updateWin = null;
  });
}

let updateInstallActive = false;

function updateInstallAllowed() {
  // Only an installed copy of the Windows app can replace itself. Portable
  // builds and development runs open the release page instead.
  return app.isPackaged && !process.env.PORTABLE_EXECUTABLE_FILE;
}

function launchUpdateInstaller(installerPath) {
  // The app must exit before the installer can replace its files. A hidden
  // PowerShell helper waits for this process to close, runs the silent NSIS
  // installer, opens FreeFlow again and deletes the downloaded installer.
  const quote = (value) => String(value).replace(/'/g, "''");
  const script = [
    "$ErrorActionPreference = 'SilentlyContinue'",
    'Start-Sleep -Seconds 2',
    `Start-Process -FilePath '${quote(installerPath)}' -ArgumentList '/S' -Wait`,
    `Start-Process -FilePath '${quote(process.execPath)}'`,
    `Remove-Item -LiteralPath '${quote(installerPath)}' -Force`,
  ].join('; ');
  const encoded = Buffer.from(script, 'utf16le').toString('base64');
  const systemRoot = process.env.SystemRoot || process.env.windir || 'C:\\Windows';
  const bundled = path.join(systemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const exe = fs.existsSync(bundled) ? bundled : 'powershell.exe';
  const child = spawn(exe, [
    '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', encoded,
  ], { stdio: 'ignore', windowsHide: true });
  child.unref();
}

async function installUpdate(trigger = 'hub') {
  const info = state.updateInfo || {};
  if (SMOKE) return { ok: true, smoke: true };
  if (updateInstallActive) return { ok: true, started: true, installing: Boolean(info.installing) };
  if (!info.available) return { ok: false, error: 'No update is available.' };
  if (!updateInstallAllowed() || !info.installer_url || !info.installer_name) {
    // Development copies, portable builds and releases without an installer use the release page.
    try {
      if (!info.url) return { ok: false, error: 'No update is available.' };
      await openReleaseUrl(info.url);
      return { ok: true, opened: true };
    } catch (err) {
      return { ok: false, error: (err && err.message) || 'Could not open the release page.' };
    }
  }
  updateInstallActive = true;
  state.updateInfo = {
    ...info,
    status: 'ok',
    downloading: true,
    installing: false,
    progress: 0,
    message: '',
  };
  broadcastState();
  updateTray();
  if (trigger !== 'hub') showUpdatePopup(state.updateInfo, { smoke: SMOKE });
  const installerPath = path.join(app.getPath('temp'), info.installer_name);
  try {
    const result = await downloadInstaller(info.installer_url, installerPath, {
      expectedSha256: info.installer_sha256,
      expectedSize: Number(info.installer_size) || 0,
      onProgress: (p) => {
        const percent = Math.max(0, Math.min(100, Math.floor(p.percent || 0)));
        if (percent === state.updateInfo.progress) return;
        state.updateInfo = { ...state.updateInfo, progress: percent };
        broadcastState();
      },
    });
    log(`update ${info.latest} downloaded: ${result.bytes} bytes`);
    state.updateInfo = {
      ...state.updateInfo,
      downloading: false,
      installing: true,
      progress: 100,
      message: 'Restarting FreeFlow to finish the update…',
    };
    broadcastState();
    updateTray();
    launchUpdateInstaller(installerPath);
    await sleep(400);
    quitApp();
    return { ok: true, installing: true };
  } catch (err) {
    updateInstallActive = false;
    const message = (err && err.message) || 'Could not download the update.';
    log('update install error: ' + message);
    state.updateInfo = {
      ...state.updateInfo,
      downloading: false,
      installing: false,
      progress: 0,
      message: 'Update failed: ' + message,
    };
    broadcastState();
    updateTray();
    if (trigger !== 'hub') showUpdatePopup(state.updateInfo, { smoke: SMOKE });
    return { ok: false, error: message };
  }
}

async function handleUpdateAction() {
  if (state.updateInfo.available) {
    await installUpdate('tray');
    return;
  }
  checkForUpdates(true).catch(() => {});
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
    {
      label: state.updateInfo.installing
        ? 'Restarting to update…'
        : (state.updateInfo.downloading
          ? `Downloading update (${Number(state.updateInfo.progress) || 0}%)…`
          : (state.updateInfo.available
            ? `Update available (${state.updateInfo.latest || 'new'})`
            : (state.updateInfo.status === 'checking' ? 'Checking for updates…' : 'Check for updates'))),
      enabled: state.updateInfo.status !== 'checking' && !state.updateInfo.downloading && !state.updateInfo.installing,
      click: () => { handleUpdateAction(); },
    },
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

function refreshInsights() {
  if (!backend || !state.connected) return Promise.resolve(state.insights);
  return backend.request('insights.get')
    .then((result) => {
      state.insights = result || null;
      return state.insights;
    })
    .catch(() => state.insights);
}

function refreshHistory() {
  if (!backend || !state.connected) return Promise.resolve();
  return backend.request('history.list', { limit: 5000 })
    .then((result) => {
      state.history = Array.isArray(result.entries) ? result.entries : [];
      // Insights are computed from the same history, so fetch both before the
      // Hub gets one state update with matching numbers.
      return refreshInsights();
    })
    .then(() => {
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
      state.paused = false;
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
      positionBar();
      positionCaption();
      broadcastState();
      updateTray();
      break;
    }
    case 'state': {
      const next = payload.state || 'idle';
      const prev = state.engineState;
      state.engineState = next;
      if (next !== 'recording') state.paused = false;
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
    case 'paused': {
      state.paused = Boolean(payload && payload.paused);
      if (state.engineState === 'recording') showCaption();
      broadcastState();
      break;
    }
    case 'result': {
      state.resultSeq += 1;
      state.lastResult = payload;
      state.lastError = null;
      state.paused = false;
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
      state.paused = false;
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
        state.insights = null;
        broadcastState();
        refreshHistory();
      } else if (payload && payload.restored) {
        refreshHistory();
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

function isUpdateSender(event) {
  return Boolean(updateWin && !updateWin.isDestroyed() && event.sender === updateWin.webContents);
}

function isAllowedReleaseUrl(url) {
  return /^https:\/\/github\.com\/xAaronEXE\/FreeFlow(\/|$)/i.test(String(url || ''));
}

async function openReleaseUrl(url) {
  if (!isAllowedReleaseUrl(url)) throw new Error('That link is not allowed.');
  if (SMOKE) throw new Error('Links are not opened in smoke mode.');
  await shell.openExternal(url);
}

const NOT_ALLOWED = { ok: false, error: 'Not allowed.' };

function dateStamp() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}`;
}

function csvCell(value) {
  const text = String(value == null ? '' : value);
  return /[",\n\r]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
}

function textWordCount(text) {
  return String(text || '').trim().split(/\s+/).filter(Boolean).length;
}

function buildHistoryCsv(entries) {
  const lines = ['Date,App,Inserted,Words,WPM,Speaking ms,Insert ms,Text'];
  entries.slice().reverse().forEach((e) => {
    const when = new Date((Number(e.ts) || 0) * 1000).toISOString();
    const words = Number(e.words) || textWordCount(e.text);
    lines.push([
      when, e.app || '', e.ok === false ? 'no' : 'yes', words, Number(e.wpm) || 0,
      Number(e.duration_ms) || 0, Number(e.latency_ms) || 0, e.text || '',
    ].map(csvCell).join(','));
  });
  return '\ufeff' + lines.join('\r\n') + '\r\n';
}

function buildInsightsMarkdown(insights) {
  const totals = insights.totals || {};
  const pace = insights.pace || {};
  const profile = insights.profile || {};
  const activity = insights.activity || {};
  const trends = insights.trends || {};
  const lines = ['# FreeFlow insights', '', `Exported ${new Date().toLocaleString()}`, '', '## Summary', ''];
  lines.push(`- Dictations: ${totals.dictations || 0} (${totals.delivered || 0} inserted)`);
  lines.push(`- Words dictated: ${totals.words || 0}`);
  lines.push(`- Average pace: ${pace.avg_wpm ? pace.avg_wpm + ' wpm' : 'not enough timed dictations'}`);
  lines.push(`- Day streak: ${activity.streak_days || 0} (best ${activity.longest_streak || 0})`);
  if (pace.sessions_timed) lines.push(`- Average pace details: median ${pace.median_wpm} wpm, fastest ${pace.best_wpm} wpm, latest ${pace.last_wpm} wpm`);
  if (pace.sessions_timed) lines.push(`- Typing baseline for time saved: ${pace.typing_wpm || 40} wpm (${pace.typing_wpm_source === 'test' ? 'from your speed test' : 'default average'})`);
  lines.push('', '## Your talk profile', '', profile.summary || 'No profile yet.');
  const traits = Array.isArray(profile.traits) ? profile.traits : [];
  if (traits.length) {
    lines.push('');
    traits.forEach((t) => lines.push(`- **${t.label}** — ${t.detail}`));
  }
  const words = Array.isArray(profile.top_words) ? profile.top_words : [];
  if (words.length) {
    lines.push('', '## Words you use most', '', words.map((w) => `${w.word} (${w.count})`).join(', '));
  }
  const apps = activity.top_apps || [];
  if (apps.length) {
    lines.push('', '## Where you dictate', '');
    apps.forEach((app) => lines.push(`- ${app.app}: ${app.words} words in ${app.dictations} dictations`));
  }
  const recap = (trends.recap || []);
  if (recap.length) {
    lines.push('', '## Weekly recap', '');
    recap.forEach((line) => lines.push(`- ${line}`));
  }
  lines.push('', '_Generated on this PC from your local FreeFlow history. Word counts are estimates._');
  return lines.join('\n') + '\n';
}

function updateChannel() {
  return state.config && state.config.update_channel === 'prerelease' ? 'prerelease' : 'stable';
}

function clearUpdateRetry() {
  if (updateRetryTimer) {
    clearTimeout(updateRetryTimer);
    updateRetryTimer = null;
  }
}

async function checkForUpdates(manual = false) {
  if (SMOKE) return state.updateInfo;
  if (updateInstallActive) return state.updateInfo;
  const channel = updateChannel();
  clearUpdateRetry();
  if (manual) {
    state.updateInfo = { ...state.updateInfo, status: 'checking', channel, message: '' };
    broadcastState();
    updateTray();
  }
  try {
    const data = await fetchLatestRelease(channel);
    state.updateInfo = normalizeRelease(data, app.getVersion(), channel);
    if (state.updateInfo.available && state.updateInfo.latest !== updateNotifiedVersion) {
      showUpdatePopup(state.updateInfo);
    }
  } catch (err) {
    state.updateInfo = {
      ...state.updateInfo,
      status: 'error',
      channel,
      message: (err && err.message) || 'Could not check for updates.',
    };
    // Try again in 15 minutes after a failed automatic check.
    if (!manual) {
      updateRetryTimer = setTimeout(() => {
        updateRetryTimer = null;
        checkForUpdates(false).catch(() => {});
      }, 15 * 60 * 1000);
    }
  }
  broadcastState();
  updateTray();
  return state.updateInfo;
}

async function scheduledUpdateCheck() {
  // Wait up to 6 seconds for the saved config so the selected channel is used.
  for (let i = 0; i < 20 && !state.config; i += 1) await sleep(300);
  await checkForUpdates(false).catch(() => {});
}

function registerIpc() {
  ipcMain.handle('app:get-state', (event) => (isHubSender(event) ? hubPayload() : null));

  ipcMain.handle('config:update', async (event, config) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (!backend || !state.connected) {
      return { ok: false, error: 'The speech engine is not ready yet.' };
    }
    try {
      const oldChannel = updateChannel();
      const result = await backend.request('config.update', { config });
      state.config = result.config || config;
      state.hotkeyNotice = result.hotkey_error || '';
      applyOverlayVisibility();
      positionBar();
      positionCaption();
      // The typing baseline (speed test) and profile live in the config, so Insights must follow.
      await refreshInsights();
      broadcastState();
      updateTray();
      if (updateChannel() !== oldChannel) {
        setTimeout(() => { if (!SMOKE) checkForUpdates(true).catch(() => {}); }, 80);
      }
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
      state.insights = null;
      if (backend && state.connected) await refreshInsights();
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

  ipcMain.handle('history:reinsert', async (event, text) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    const value = String(text || '');
    if (!value.trim()) return { ok: false, error: 'There is no text to insert.' };
    if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not ready yet.' };
    try {
      await prepareTargetFromHub();
      const result = await backend.request('text.insert', { text: value });
      return { ok: Boolean(result && result.ok), method: result && result.method, error: result && result.message };
    } catch (err) {
      return { ok: false, error: err.message || 'Could not insert the text.' };
    }
  });

  ipcMain.handle('audio:test', async (event) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (SMOKE) return { ok: true, level: 0.42, simulated: true };
    if (!backend || !state.connected) return { ok: false, level: 0, error: 'The speech engine is not ready yet.' };
    try {
      return await backend.request('audio.test', { seconds: 1.0 });
    } catch (err) {
      return { ok: false, level: 0, error: err.message || 'Could not test the microphone.' };
    }
  });

  ipcMain.handle('speedtest:info', async (event) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not ready yet.' };
    try {
      const res = await backend.request('speedtest.info');
      return { ok: true, ...res };
    } catch (err) {
      return { ok: false, error: err.message || 'Could not load the speed test.' };
    }
  });

  ipcMain.handle('speedtest:score', async (event, payload) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not ready yet.' };
    try {
      const res = await backend.request('speedtest.score', payload || {});
      return { ok: true, ...res };
    } catch (err) {
      return { ok: false, error: err.message || 'Could not score the speed test.' };
    }
  });

  ipcMain.handle('speedtest:save', async (event, payload) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not ready yet.' };
    try {
      const res = await backend.request('speedtest.save', payload || {});
      state.config = res.config || state.config;
      await refreshInsights();
      broadcastState();
      return { ok: true, speed_test: res.speed_test, typing_wpm: res.typing_wpm, config: state.config };
    } catch (err) {
      return { ok: false, error: err.message || 'Could not save the speed test result.' };
    }
  });

  // During the dictation round of the fair speed test, global shortcuts stay active
  // even though the Hub window has focus, so the user can hold the hotkey in the test box.
  ipcMain.handle('speedtest:phase', (event, phase) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    const active = phase === 'dictating';
    state.speedTestPhase = active ? 'dictating' : 'idle';
    if (backend && state.connected) {
      // The core skips History for the test's dictation round while this phase is active.
      backend.request('speedtest.phase', { phase: active ? 'dictating' : 'idle' }).catch(() => {});
      if (active) {
        state.hotkeysPaused = false;
        backend.request('hotkeys.resume').catch(() => {});
      } else if (hubWin && !hubWin.isDestroyed() && hubWin.isFocused()) {
        state.hotkeysPaused = true;
        backend.request('hotkeys.pause').catch(() => {});
      }
    }
    return { ok: true, active };
  });

  ipcMain.handle('displays:list', (event) => {
    if (!isHubSender(event)) return { ok: false, error: 'Not allowed.', displays: [] };
    try {
      const primary = screen.getPrimaryDisplay();
      const displays = screen.getAllDisplays().map((d, index) => ({
        id: String(d.id),
        label: d.label || ('Display ' + (index + 1)),
        primary: d.id === primary.id,
        width: d.bounds.width,
        height: d.bounds.height,
      }));
      return { ok: true, displays };
    } catch (err) {
      return { ok: false, error: err.message || 'Could not list displays.', displays: [] };
    }
  });

  ipcMain.handle('data:export', async (event, kind) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (SMOKE) return { ok: false, error: 'Export is not available in smoke mode.' };
    try {
      const win = BrowserWindow.fromWebContents(event.sender);
      if (kind === 'history-csv') {
        const res = await dialog.showSaveDialog(win, {
          title: 'Export History',
          defaultPath: path.join(app.getPath('documents'), `freeflow-history-${dateStamp()}.csv`),
          filters: [{ name: 'CSV', extensions: ['csv'] }],
        });
        if (res.canceled || !res.filePath) return { ok: false, canceled: true };
        await refreshHistory();
        fs.writeFileSync(res.filePath, buildHistoryCsv(state.history), 'utf8');
        return { ok: true, path: res.filePath, count: state.history.length };
      }
      if (kind === 'insights-md') {
        if (!state.insights || !state.insights.has_data) {
          return { ok: false, error: 'There are no insights to export yet.' };
        }
        const res = await dialog.showSaveDialog(win, {
          title: 'Export Insights',
          defaultPath: path.join(app.getPath('documents'), `freeflow-insights-${dateStamp()}.md`),
          filters: [{ name: 'Markdown', extensions: ['md'] }],
        });
        if (res.canceled || !res.filePath) return { ok: false, canceled: true };
        fs.writeFileSync(res.filePath, buildInsightsMarkdown(state.insights), 'utf8');
        return { ok: true, path: res.filePath };
      }
      return { ok: false, error: 'Unknown export type.' };
    } catch (err) {
      return { ok: false, error: err.message || 'Export failed.' };
    }
  });

  ipcMain.handle('data:backup', async (event) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (SMOKE) return { ok: false, error: 'Backup is not available in smoke mode.' };
    if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not ready yet.' };
    try {
      const bundle = await backend.request('data.export');
      const win = BrowserWindow.fromWebContents(event.sender);
      const res = await dialog.showSaveDialog(win, {
        title: 'Back up FreeFlow data',
        defaultPath: path.join(app.getPath('documents'), `freeflow-backup-${dateStamp()}.json`),
        filters: [{ name: 'FreeFlow backup', extensions: ['json'] }],
      });
      if (res.canceled || !res.filePath) return { ok: false, canceled: true };
      fs.writeFileSync(res.filePath, JSON.stringify(bundle, null, 2), 'utf8');
      return { ok: true, path: res.filePath, historyCount: Array.isArray(bundle.history) ? bundle.history.length : 0 };
    } catch (err) {
      return { ok: false, error: err.message || 'Backup failed.' };
    }
  });

  ipcMain.handle('data:restore', async (event) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (SMOKE) return { ok: false, error: 'Restore is not available in smoke mode.' };
    if (!backend || !state.connected) return { ok: false, error: 'The speech engine is not ready yet.' };
    try {
      const win = BrowserWindow.fromWebContents(event.sender);
      const picked = await dialog.showOpenDialog(win, {
        title: 'Restore a FreeFlow backup',
        filters: [{ name: 'FreeFlow backup', extensions: ['json'] }],
        properties: ['openFile'],
      });
      if (picked.canceled || !picked.filePaths || !picked.filePaths.length) return { ok: false, canceled: true };
      const filePath = picked.filePaths[0];
      let bundle;
      try {
        bundle = JSON.parse(fs.readFileSync(filePath, 'utf8'));
      } catch (_) {
        return { ok: false, error: 'That file is not a valid FreeFlow backup.' };
      }
      if (!bundle || typeof bundle !== 'object' || !bundle.config || typeof bundle.config !== 'object') {
        return { ok: false, error: 'That file is not a valid FreeFlow backup.' };
      }
      const confirm = await dialog.showMessageBox(win, {
        type: 'warning',
        buttons: ['Cancel', 'Restore backup'],
        defaultId: 0,
        cancelId: 0,
        title: 'Restore backup',
        message: 'Restore this backup?',
        detail: 'It replaces your settings, dictionary, snippets and history on this PC. This cannot be undone.',
        noLink: true,
      });
      if (confirm.response !== 1) return { ok: false, canceled: true };
      const oldChannel = updateChannel();
      const res = await backend.request('data.restore', { data: bundle });
      state.config = res.config || state.config;
      state.history = [];
      state.insights = null;
      applyOverlayVisibility();
      positionBar();
      positionCaption();
      await refreshHistory();
      await loadDevices();
      broadcastState();
      updateTray();
      if (updateChannel() !== oldChannel) {
        setTimeout(() => { if (!SMOKE) checkForUpdates(true).catch(() => {}); }, 80);
      }
      return { ok: true, history_count: res.history_count || 0, path: filePath };
    } catch (err) {
      return { ok: false, error: err.message || 'Restore failed.' };
    }
  });

  ipcMain.handle('updates:check', async (event) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    if (SMOKE) return { ok: true, update: state.updateInfo };
    if (updateInstallActive) return { ok: true, update: state.updateInfo };
    const info = await checkForUpdates(true);
    return { ok: true, update: info };
  });

  ipcMain.handle('open-external', async (event, url) => {
    if (!isHubSender(event)) return NOT_ALLOWED;
    const value = String(url || '');
    if (!isAllowedReleaseUrl(value)) {
      return { ok: false, error: 'That link is not allowed.' };
    }
    try {
      await openReleaseUrl(value);
      return { ok: true };
    } catch (err) {
      return { ok: false, error: err.message || 'Could not open the link.' };
    }
  });

  ipcMain.on('update:ready', (event) => {
    if (!isUpdateSender(event)) return;
    if (updateWin && !updateWin.isDestroyed()) updateWin.webContents.send('update:show', updatePopupPayload());
  });

  ipcMain.handle('update:install', async (event) => {
    const fromUpdate = isUpdateSender(event);
    if (!fromUpdate && !isHubSender(event)) return NOT_ALLOWED;
    const res = await installUpdate(fromUpdate ? 'popup' : 'hub');
    if (res && res.ok && res.opened && fromUpdate) dismissUpdatePopup();
    return res;
  });

  ipcMain.handle('update:dismiss', (event) => {
    if (!isUpdateSender(event)) return NOT_ALLOWED;
    dismissUpdatePopup();
    return { ok: true };
  });

  ipcMain.on('bar:update', (event) => {
    if (!barWin || barWin.isDestroyed() || event.sender !== barWin.webContents) return;
    if (state.updateInfo.available) {
      installUpdate('bar').catch((err) => log('update install error: ' + err.message));
    } else {
      showHub();
    }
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

  ipcMain.on('bar:cluster', (event, left) => {
    if (!barWin || barWin.isDestroyed() || event.sender !== barWin.webContents) return;
    const value = Number(left);
    if (!Number.isFinite(value)) return;
    const clamped = Math.max(0, Math.min(BAR.width, Math.round(value)));
    if (clamped === state.barClusterLeft) return;
    state.barClusterLeft = clamped;
    // The label text changes the cluster width; keep the caption next to it.
    positionCaption();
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
    await waitForRenderer(updateWin, '#updateCard');
    // Wait until the renderer has received the ready state and painted it.
    const uiDeadline = Date.now() + 15000;
    while (Date.now() < uiDeadline) {
      const readyText = await js(`document.querySelector('#enginePillText')?.textContent || ''`).catch(() => '');
      const titleText = await js(`document.querySelector('#heroTitle')?.textContent || ''`).catch(() => '');
      if (readyText === 'Engine ready' && titleText.startsWith('Ready when you are')) break;
      await sleep(150);
    }
    await sleep(700);

    const checks = await js(`(() => ({
      title: document.title,
      navCount: document.querySelectorAll('#nav button[data-view]').length,
      views: [...document.querySelectorAll('.view')].map(v => v.id),
      version: document.querySelector('#versionLabel')?.textContent || '',
      pushLabel: document.querySelector('#heroKeys')?.textContent || '',
      updateButton: document.querySelector('#updateButton')?.dataset.state || '',
      updateButtonText: document.querySelector('#updateButtonText')?.textContent || '',
    }))()`);
    if (checks.navCount !== 7) throw new Error('expected 7 nav items, got ' + checks.navCount);
    if (checks.views.length !== 7) throw new Error('expected 7 views, got ' + checks.views.join(','));
    if (checks.updateButton !== 'idle' || !/Check updates/.test(checks.updateButtonText)) {
      throw new Error('always-visible update button is missing or wrong: ' + JSON.stringify(checks));
    }
    const onboardingHidden = await js(`document.querySelector('#onboardingCard')?.hidden === true`);
    if (!onboardingHidden) throw new Error('onboarding card should be hidden after setup');

    // The preload bridge must work from the sandboxed renderer.
    const bridgeOk = await js(`window.freeflow.getState().then(s => Boolean(s && s.connected && s.config))`);
    if (!bridgeOk) throw new Error('preload bridge getState failed');

    // Each window gets only its own API surface.
    const roleChecks = {
      hub: await js(`({ config: typeof window.freeflow.updateConfig, state: typeof window.freeflow.onState,
        loginGet: typeof window.freeflow.getStartAtLogin, loginSet: typeof window.freeflow.setStartAtLogin,
        barCluster: typeof window.freeflow.barCluster })`),
      bar: await barWin.webContents.executeJavaScript(`({
        onOverlay: typeof window.freeflow.onOverlay, barClick: typeof window.freeflow.barClick,
        barHover: typeof window.freeflow.barHover, barCluster: typeof window.freeflow.barCluster,
        openHub: typeof window.freeflow.openHub,
        onLevel: typeof window.freeflow.onLevel, config: typeof window.freeflow.updateConfig,
        loginGet: typeof window.freeflow.getStartAtLogin, loginSet: typeof window.freeflow.setStartAtLogin
      })`),
      caption: await captionWin.webContents.executeJavaScript(`({
        onOverlay: typeof window.freeflow.onOverlay, barClick: typeof window.freeflow.barClick,
        barHover: typeof window.freeflow.barHover, barCluster: typeof window.freeflow.barCluster,
        openHub: typeof window.freeflow.openHub,
        config: typeof window.freeflow.updateConfig,
        loginGet: typeof window.freeflow.getStartAtLogin, loginSet: typeof window.freeflow.setStartAtLogin
      })`),
    };
    if (roleChecks.hub.config !== 'function' || roleChecks.hub.state !== 'function'
      || roleChecks.hub.loginGet !== 'function' || roleChecks.hub.loginSet !== 'function') throw new Error('hub preload API missing');
    if (roleChecks.hub.barCluster !== 'undefined') throw new Error('hub preload exposes bar-only cluster reporting');
    if (roleChecks.bar.onOverlay !== 'function' || roleChecks.bar.barClick !== 'function'
      || roleChecks.bar.barHover !== 'function' || roleChecks.bar.openHub !== 'function'
      || roleChecks.bar.barCluster !== 'function') throw new Error('bar preload API missing');
    if (roleChecks.bar.onLevel !== 'undefined') throw new Error('bar preload still exposes the removed level meter');
    if (roleChecks.bar.config !== 'undefined' || roleChecks.bar.loginGet !== 'undefined'
      || roleChecks.bar.loginSet !== 'undefined') throw new Error('bar preload exposes hub privileges');
    if (roleChecks.caption.onOverlay !== 'function') throw new Error('caption preload API missing');
    if (roleChecks.caption.barClick !== 'undefined' || roleChecks.caption.barHover !== 'undefined'
      || roleChecks.caption.barCluster !== 'undefined'
      || roleChecks.caption.openHub !== 'undefined' || roleChecks.caption.config !== 'undefined'
      || roleChecks.caption.loginGet !== 'undefined' || roleChecks.caption.loginSet !== 'undefined') throw new Error('caption preload exposes extra privileges');
    const hubOnlyNames = ['reinsert', 'testMic', 'listDisplays', 'exportData', 'backupData', 'restoreData', 'checkUpdates', 'openExternal', 'installUpdate', 'speedTestInfo', 'speedTestScore', 'speedTestSave', 'speedTestPhase'];
    const hubExtras = await js(`(() => { const names = ${JSON.stringify(['reinsert', 'testMic', 'listDisplays', 'exportData', 'backupData', 'restoreData', 'checkUpdates', 'openExternal', 'installUpdate', 'speedTestInfo', 'speedTestScore', 'speedTestSave', 'speedTestPhase'])}; return Object.fromEntries(names.map((n) => [n, typeof window.freeflow[n]])); })()`);
    const barExtras = await barWin.webContents.executeJavaScript(`(() => { const names = ${JSON.stringify(['reinsert', 'testMic', 'listDisplays', 'exportData', 'backupData', 'restoreData', 'checkUpdates', 'openExternal', 'installUpdate', 'speedTestInfo', 'speedTestScore', 'speedTestSave', 'speedTestPhase'])}; return Object.fromEntries(names.map((n) => [n, typeof window.freeflow[n]])); })()`);
    const captionExtras = await captionWin.webContents.executeJavaScript(`(() => { const names = ${JSON.stringify(['reinsert', 'testMic', 'listDisplays', 'exportData', 'backupData', 'restoreData', 'checkUpdates', 'openExternal', 'installUpdate', 'speedTestInfo', 'speedTestScore', 'speedTestSave', 'speedTestPhase'])}; return Object.fromEntries(names.map((n) => [n, typeof window.freeflow[n]])); })()`);
    if (!hubOnlyNames.every((n) => hubExtras[n] === 'function')) throw new Error('hub preload is missing v0.5 APIs: ' + JSON.stringify(hubExtras));
    if (!hubOnlyNames.every((n) => barExtras[n] === 'undefined')) throw new Error('bar preload exposes hub-only v0.5 APIs');
    if (!hubOnlyNames.every((n) => captionExtras[n] === 'undefined')) throw new Error('caption preload exposes hub-only v0.5 APIs');
    const micProbe = await js(`window.freeflow.testMic()`);
    if (!(micProbe && micProbe.ok && micProbe.simulated)) throw new Error('mic test IPC failed in smoke: ' + JSON.stringify(micProbe));
    const updateRoleCheck = await updateWin.webContents.executeJavaScript(`({
      onUpdate: typeof window.freeflow.onUpdate, updateReady: typeof window.freeflow.updateReady,
      installUpdate: typeof window.freeflow.installUpdate, dismissUpdate: typeof window.freeflow.dismissUpdate,
      config: typeof window.freeflow.config, openExternal: typeof window.freeflow.openExternal,
      updateClick: typeof window.freeflow.updateClick
    })`);
    if (updateRoleCheck.onUpdate !== 'function' || updateRoleCheck.updateReady !== 'function'
      || updateRoleCheck.installUpdate !== 'function' || updateRoleCheck.dismissUpdate !== 'function') {
      throw new Error('update window preload API missing: ' + JSON.stringify(updateRoleCheck));
    }
    const hubInstallProbe = await js(`window.freeflow.installUpdate()`);
    if (!(hubInstallProbe && hubInstallProbe.ok && hubInstallProbe.smoke)) {
      throw new Error('hub update install IPC failed in smoke: ' + JSON.stringify(hubInstallProbe));
    }
    if (updateRoleCheck.config !== 'undefined' || updateRoleCheck.openExternal !== 'undefined' || updateRoleCheck.updateClick !== 'undefined') {
      throw new Error('update window preload exposes extra privileges: ' + JSON.stringify(updateRoleCheck));
    }
    const barUpdateClick = await barWin.webContents.executeJavaScript(`typeof window.freeflow.updateClick`);
    if (barUpdateClick !== 'function') throw new Error('bar update button API is missing');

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

    // Insights are computed by the core from the same history and arrive with it.
    let insightsSnap = null;
    const insightsDeadline = Date.now() + 15000;
    while (Date.now() < insightsDeadline) {
      const snap = await js(`window.freeflow.getState()`).catch(() => null);
      if (snap && snap.insights && snap.insights.has_data) {
        insightsSnap = snap.insights;
        break;
      }
      await sleep(150);
    }
    if (!insightsSnap) throw new Error('insights.get did not return seeded history data');
    if (!insightsSnap.pace || !insightsSnap.pace.avg_wpm) throw new Error('insights should include a timed pace: ' + JSON.stringify(insightsSnap.pace));
    if (!insightsSnap.profile || !insightsSnap.profile.summary) throw new Error('insights should include a talk profile summary');
    const expectedPace = String(insightsSnap.pace.avg_wpm);
    let homePace = '';
    const paceDeadline = Date.now() + 8000;
    while (Date.now() < paceDeadline) {
      homePace = await js(`document.querySelector('#statPace')?.textContent || ''`).catch(() => '');
      if (homePace === expectedPace) break;
      await sleep(150);
    }
    if (homePace !== expectedPace) throw new Error('Home pace stat should show ' + expectedPace + ', got ' + homePace);
    const homePaceUnit = await js(`({ hidden: document.querySelector('#statPaceUnit')?.hidden, text: document.querySelector('#statPaceUnit')?.textContent || '' })`);
    if (homePaceUnit.hidden || homePaceUnit.text !== 'wpm') throw new Error('Home pace stat unit is wrong: ' + JSON.stringify(homePaceUnit));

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
      hasHub: Boolean(document.querySelector('#hubBtn')),
      hasUpdate: Boolean(document.querySelector('#updateBtn'))
    })`);
    if (!hoverState.expanded) throw new Error('bar did not expand on hover');
    if (!hoverState.hasUpdate) throw new Error('bar update button is missing');
    if (!/Dictate/.test(hoverState.label) || !/Ctrl\+Alt/.test(hoverState.label)) throw new Error('bar hover label wrong: ' + hoverState.label);
    await shot(barWin, 'bar-hover.png');
    await barWin.webContents.executeJavaScript(`window.dispatchEvent(new MouseEvent('mousemove', { clientX: 2, clientY: 2, bubbles: true }))`);
    await sleep(350);
    const collapsedAgain = await barWin.webContents.executeJavaScript(`!document.querySelector('#barRoot').classList.contains('expanded')`);
    if (!collapsedAgain) throw new Error('bar did not collapse when the pointer left');

    let loginSettingUi = null;
    let insightsUi = null;
    let dictUi = null;
    let snippetsUi = null;
    let shortcutUi = null;
    let settingsUi = null;
    let updateUi = null;
    let captionSizeUi = null;
    let pausedUi = null;
    for (const view of ['history', 'insights', 'dictionary', 'snippets', 'shortcuts', 'settings']) {
      await js(`document.querySelector('#nav button[data-view="${view}"]').click()`);
      await waitForRenderer(hubWin, '#view-' + view + '.active');
      await sleep(450);
      const active = await js(`document.querySelector('.view.active')?.id`);
      if (active !== 'view-' + view) throw new Error('view switch failed: ' + view + ' -> ' + active);
      if (view === 'insights') {
        insightsUi = await js(`({
          stats: document.querySelectorAll('#view-insights .insights-stats .stat').length,
          pace: document.querySelector('#insightPaceValue')?.textContent || '',
          summary: document.querySelector('#profileSummary')?.textContent || '',
          traits: document.querySelectorAll('#profileTraits .trait').length,
          topWords: document.querySelectorAll('#topWords .word-chip').length,
          appRows: document.querySelectorAll('#topApps .app-row').length,
          activityBars: document.querySelectorAll('#activityChart .bar-col').length,
          paceBars: document.querySelectorAll('#paceChart .bar-col').length,
          recapLines: document.querySelectorAll('#weeklyRecap li').length,
          trendBars: document.querySelectorAll('#trendChart .bar-col').length,
          fontSize: getComputedStyle(document.querySelector('#profileSummary')).fontSize,
          savedHint: [...document.querySelectorAll('#view-insights .insights-stats .stat')].find((s) => s.querySelector('.stat-label')?.textContent === 'Time saved')?.querySelector('.stat-hint')?.textContent || '',
          speedCard: Boolean(document.querySelector('#speedCard')),
          speedTyping: document.querySelector('#speedTypingValue')?.textContent || '',
          speedVoice: document.querySelector('#speedVoiceValue')?.textContent || '',
          speedBaseline: document.querySelector('#speedBaselineText')?.textContent || '',
          speedActions: [...document.querySelectorAll('#speedCard button')].map((b) => b.id)
        })`);
        if (insightsUi.stats !== 4) throw new Error('Insights should show 4 summary stats: ' + JSON.stringify(insightsUi));
        if (insightsUi.recapLines < 1) throw new Error('Insights weekly recap is missing: ' + JSON.stringify(insightsUi));
        if (insightsUi.trendBars !== 8) throw new Error('Insights trend chart should have 8 weekly bars, got ' + insightsUi.trendBars);
        if (insightsUi.pace !== expectedPace) throw new Error('Insights pace should be ' + expectedPace + ', got ' + insightsUi.pace);
        if (insightsUi.summary.length < 20) throw new Error('Insights talk profile summary is missing: ' + insightsUi.summary);
        if (insightsUi.traits < 1) throw new Error('Insights should show at least one talk profile trait');
        if (insightsUi.topWords < 1) throw new Error('Insights should show top words');
        if (insightsUi.appRows < 1) throw new Error('Insights should show top apps');
        if (insightsUi.activityBars !== 14) throw new Error('Insights activity chart should have 14 daily bars, got ' + insightsUi.activityBars);
        if (insightsUi.paceBars < 1) throw new Error('Insights pace chart has no bars');
        if (!insightsUi.speedCard) throw new Error('Insights speed card is missing');
        if (insightsUi.speedTyping !== '47' || insightsUi.speedVoice !== '138') throw new Error('Insights speed card values are wrong: ' + JSON.stringify(insightsUi));
        if (!/tested typing speed of 47 wpm/.test(insightsUi.speedBaseline) || !/instead of the default 40 wpm/.test(insightsUi.speedBaseline)) {
          throw new Error('Insights speed card baseline text is wrong: ' + insightsUi.speedBaseline);
        }
        if (!/vs\. your 47 wpm typing/.test(insightsUi.savedHint)) throw new Error('Time saved hint does not show the tested baseline: ' + insightsUi.savedHint);
        if (insightsUi.speedActions.join(',') !== 'speedStartBtn,speedDefaultBtn') throw new Error('Insights speed card actions are wrong: ' + JSON.stringify(insightsUi.speedActions));
        if (Number(insightsSnap.pace.typing_wpm) !== 47 || insightsSnap.pace.typing_wpm_source !== 'test') {
          throw new Error('insights pace should carry the tested typing baseline: ' + JSON.stringify(insightsSnap.pace));
        }
        // Vocabulary card: three words to learn, word upgrades and filler swaps.
        const vocabUi = await js(`({
          card: Boolean(document.querySelector('#vocabCard')),
          words: document.querySelectorAll('#vocabWords .vocab-word').length,
          buttons: document.querySelectorAll('#vocabWords .vocab-add').length,
          firstWord: document.querySelector('#vocabWords .vocab-word-name')?.textContent || '',
          firstMeaning: document.querySelector('#vocabWords .vocab-meaning')?.textContent || '',
          firstExample: document.querySelector('#vocabWords .vocab-example')?.textContent || '',
          upgrades: [...document.querySelectorAll('#vocabUpgrades li')].filter((li) => !li.classList.contains('muted')).length,
          fillers: [...document.querySelectorAll('#vocabFillers li')].filter((li) => !li.classList.contains('muted')).length
        })`);
        if (!vocabUi.card || vocabUi.words !== 3 || vocabUi.buttons !== 3) {
          throw new Error('Insights vocabulary card is missing words: ' + JSON.stringify(vocabUi));
        }
        if (!vocabUi.firstWord || !vocabUi.firstMeaning || !vocabUi.firstExample) {
          throw new Error('vocabulary word is missing its meaning or example: ' + JSON.stringify(vocabUi));
        }
        if (vocabUi.upgrades < 1 || vocabUi.fillers < 1) {
          throw new Error('vocabulary upgrades or filler tips are missing: ' + JSON.stringify(vocabUi));
        }
        await js(`document.querySelector('#vocabCard').scrollIntoView({ block: 'start' })`);
        await sleep(250);
        await shot(hubWin, 'hub-insights-vocab.png');
        await js(`document.querySelector('#content').scrollTop = 0`);
        await sleep(150);
        await js(`document.querySelector('#vocabWords .vocab-add')?.click()`);
        const vocabDeadline = Date.now() + 8000;
        let vocabSaved = false;
        while (Date.now() < vocabDeadline) {
          await sleep(150);
          const dict = (state.config && state.config.dictionary) || {};
          if (Object.keys(dict).some((key) => key.toLowerCase() === vocabUi.firstWord.toLowerCase())) {
            vocabSaved = true;
            break;
          }
        }
        if (!vocabSaved) throw new Error('vocabulary add button did not save the word: ' + JSON.stringify(vocabUi));
        const vocabDeadline2 = Date.now() + 5000;
        let vocabAfter = null;
        while (Date.now() < vocabDeadline2) {
          await sleep(150);
          vocabAfter = await js(`({
            wordCount: document.querySelectorAll('#vocabWords .vocab-word').length,
            stillListed: [...document.querySelectorAll('#vocabWords .vocab-word-name')].some((n) => n.textContent.toLowerCase() === ${JSON.stringify(vocabUi.firstWord.toLowerCase())})
          })`);
          if (!vocabAfter.stillListed) break;
        }
        if (!vocabAfter || vocabAfter.wordCount !== 3 || vocabAfter.stillListed) {
          throw new Error('vocabulary word was not marked as learned: ' + JSON.stringify(vocabAfter));
        }
        vocabUi.added = vocabUi.firstWord;
        insightsUi.vocabulary = vocabUi;
        // Let the "Added" toast fade before the Insights view screenshots.
        await sleep(3000);
      }
      if (view === 'dictionary') {
        dictUi = await js(`({
          chips: document.querySelectorAll('#dictSuggestions .suggest-chip').length,
          count: document.querySelector('#dictSuggestionsCount')?.textContent || '',
          rows: document.querySelectorAll('#dictRows .row').length
        })`);
        if (dictUi.rows < 2) throw new Error('seeded dictionary rows are missing: ' + JSON.stringify(dictUi));
        if (!/^\d+$/.test(dictUi.count)) throw new Error('dictionary suggestion count is missing: ' + JSON.stringify(dictUi));
        if (dictUi.chips !== Number(dictUi.count)) throw new Error('dictionary suggestion chips do not match the count: ' + JSON.stringify(dictUi));
      }
      if (view === 'snippets') {
        await js(`(() => { const input = document.querySelector('#snippetSearch'); input.value = 'email'; input.dispatchEvent(new Event('input', { bubbles: true })); })()`);
        await sleep(250);
        snippetsUi = await js(`({
          rows: document.querySelectorAll('#snippetRows .row').length,
          visible: [...document.querySelectorAll('#snippetRows .row')].filter((row) => !row.hidden).length,
          count: document.querySelector('#snippetCount')?.textContent || ''
        })`);
        if (snippetsUi.rows !== 2 || snippetsUi.visible !== 1) throw new Error('snippet search filter is wrong: ' + JSON.stringify(snippetsUi));
        if (snippetsUi.count !== '1 of 2') throw new Error('snippet search count is wrong: ' + snippetsUi.count);
        await shot(hubWin, 'hub-snippets-search.png');
        await js(`(() => { const input = document.querySelector('#snippetSearch'); input.value = ''; input.dispatchEvent(new Event('input', { bubbles: true })); })()`);
        await sleep(150);
      }
      if (view === 'shortcuts') {
        shortcutUi = await js(`({
          cards: document.querySelectorAll('#shortcutGrid .shortcut-card').length,
          pause: Boolean(document.querySelector('[data-capture="pause_hotkey"]'))
        })`);
        if (shortcutUi.cards !== 4) throw new Error('Shortcuts should show 4 cards, got ' + shortcutUi.cards);
        if (!shortcutUi.pause) throw new Error('Shortcuts pause card is missing');
      }
      await shot(hubWin, 'hub-' + view + '.png');
      if (view === 'insights') {
        // Capture the lower cards too so the talk profile and activity can be reviewed.
        await js(`document.querySelector('#content').scrollTop = 560`);
        await sleep(250);
        await shot(hubWin, 'hub-insights-profile.png');
        await js(`document.querySelector('#content').scrollTop = 99999`);
        await sleep(250);
        await shot(hubWin, 'hub-insights-activity.png');
        await js(`document.querySelector('#content').scrollTop = 0`);
      }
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
        settingsUi = await js(`({
          spoken: document.querySelector('#spokenCommands')?.checked,
          spokenDisabled: document.querySelector('#spokenCommands')?.disabled,
          autoStop: document.querySelector('#handsFreeAutoStop')?.value || '',
          autoStopOptions: document.querySelectorAll('#handsFreeAutoStop option').length,
          continuous: Boolean(document.querySelector('#handsFreeContinuous')),
          addAppRule: Boolean(document.querySelector('#addAppRule')),
          displayOptions: document.querySelectorAll('#displaySelect option').length,
          barPosition: document.querySelector('#barPosition')?.value || '',
          captionSize: document.querySelector('#captionSize')?.value || '',
          exportButtons: ['exportCsv', 'exportMd', 'backupData', 'restoreData'].filter((id) => Boolean(document.getElementById(id))).length,
          checkUpdates: Boolean(document.querySelector('#checkUpdates')),
          resetOnboarding: Boolean(document.querySelector('#resetOnboarding')),
          openSpeedTest: Boolean(document.querySelector('#openSpeedTest')),
          speedSettingText: document.querySelector('#speedSettingText')?.textContent || '',
          profileSettingText: document.querySelector('#profileSettingText')?.textContent || '',
          updateStatus: document.querySelector('#updateStatus')?.textContent || '',
          updateChannel: document.querySelector('#updateChannel')?.value || '',
          updateChannelOptions: document.querySelectorAll('#updateChannel option').length
        })`);
        if (settingsUi.updateChannel !== 'stable' || settingsUi.updateChannelOptions !== 2) {
          throw new Error('update channel setting is wrong: ' + JSON.stringify(settingsUi));
        }
        if (settingsUi.spoken !== true || settingsUi.spokenDisabled) throw new Error('spoken commands setting is wrong: ' + JSON.stringify(settingsUi));
        if (settingsUi.autoStop !== '0' || settingsUi.autoStopOptions < 5) throw new Error('hands-free auto-stop setting is wrong: ' + JSON.stringify(settingsUi));
        if (!settingsUi.continuous || !settingsUi.addAppRule) throw new Error('hands-free continuous or per-app rules controls are missing');
        if (settingsUi.displayOptions < 1) throw new Error('display select has no options');
        if (settingsUi.barPosition !== 'right' || settingsUi.captionSize !== 'medium') throw new Error('bar/caption settings are wrong: ' + JSON.stringify(settingsUi));
        if (settingsUi.exportButtons !== 4 || !settingsUi.checkUpdates || !settingsUi.resetOnboarding) throw new Error('data/update controls are missing: ' + JSON.stringify(settingsUi));
        if (!settingsUi.openSpeedTest || !/tested typing speed of 47 wpm/.test(settingsUi.speedSettingText)) {
          throw new Error('speed baseline setting row is wrong: ' + JSON.stringify(settingsUi));
        }
        if (!/Alex/.test(settingsUi.profileSettingText) || !/Messages and email/.test(settingsUi.profileSettingText)) {
          throw new Error('profile setting row is wrong: ' + settingsUi.profileSettingText);
        }
        await js(`(() => { const c = document.querySelector('#content'); c.style.scrollBehavior = 'auto'; c.scrollTop = 950; })()`);
        await sleep(250);
        await shot(hubWin, 'hub-settings-apps.png');
        await js(`(() => { const c = document.querySelector('#content'); c.style.scrollBehavior = 'auto'; c.scrollTop = 99999; })()`);
        await sleep(250);
        await shot(hubWin, 'hub-settings-data.png');
        await js(`document.querySelector('#content').scrollTop = 0`);
      }
    }

    // Update notice: simulated release forces the update button, popup and bar light.
    await js(`document.querySelector('#nav button[data-view="settings"]').click()`);
    await waitForRenderer(hubWin, '#view-settings.active');
    await sleep(350);
    state.updateInfo = { status: 'ok', latest: 'v9.9.9', url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v9.9.9', available: true, message: '', channel: 'stable' };
    broadcastState();
    showUpdatePopup(state.updateInfo, { smoke: true });
    await sleep(450);
    const hubUpdateState = await js(`({
      buttonState: document.querySelector('#updateButton')?.dataset.state || '',
      buttonText: document.querySelector('#updateButtonText')?.textContent || '',
      buttonHidden: document.querySelector('#updateButton')?.hidden || false,
      status: document.querySelector('#updateStatus')?.textContent || ''
    })`);
    const popupState = await updateWin.webContents.executeJavaScript(`({
      title: document.querySelector('#updateTitle')?.textContent || '',
      text: document.querySelector('#updateText')?.textContent || '',
      getText: document.querySelector('#updateGet')?.textContent || '',
      getHidden: document.querySelector('#updateGet')?.hidden || false
    })`);
    const barUpdateAvailable = await barWin.webContents.executeJavaScript(`document.querySelector('#updateBtn')?.dataset.state || ''`);
    updateUi = {
      ...hubUpdateState,
      popup: popupState,
      popupVisible: updateWin.isVisible(),
      barState: barUpdateAvailable,
    };
    if (updateUi.buttonHidden || updateUi.buttonState !== 'available' || !/v9\.9\.9/.test(updateUi.buttonText)) {
      throw new Error('update button did not show the available state: ' + JSON.stringify(updateUi));
    }
    if (!/v9\.9\.9/.test(updateUi.status)) throw new Error('update status text did not show: ' + JSON.stringify(updateUi));
    if (!updateUi.popupVisible) throw new Error('update popup window did not show');
    if (!/Update v9\.9\.9 available/.test(updateUi.popup.title) || updateUi.popup.getHidden || updateUi.popup.getText !== 'Update now') {
      throw new Error('update popup content is wrong: ' + JSON.stringify(updateUi.popup));
    }
    if (updateUi.barState !== 'available') throw new Error('bar update light should be yellow/available, got ' + updateUi.barState);
    await shot(hubWin, 'hub-settings-update.png');
    await shot(updateWin, 'update-popup.png');

    // Update download and install states: progress in Hub, bar and popup.
    state.updateInfo = { ...state.updateInfo, downloading: true, installing: false, progress: 42, message: '' };
    broadcastState();
    showUpdatePopup(state.updateInfo, { smoke: true });
    await sleep(400);
    const downloadingState = await js(`({
      buttonState: document.querySelector('#updateButton')?.dataset.state || '',
      buttonText: document.querySelector('#updateButtonText')?.textContent || '',
      status: document.querySelector('#updateStatus')?.textContent || ''
    })`);
    const popupDownloading = await updateWin.webContents.executeJavaScript(`({
      title: document.querySelector('#updateTitle')?.textContent || '',
      text: document.querySelector('#updateText')?.textContent || '',
      getHidden: document.querySelector('#updateGet')?.hidden || false
    })`);
    const barUpdateDownloading = await barWin.webContents.executeJavaScript(`document.querySelector('#updateBtn')?.dataset.state || ''`);
    updateUi.downloading = { ...downloadingState, popup: popupDownloading, barState: barUpdateDownloading };
    if (downloadingState.buttonState !== 'downloading' || !/42%/.test(downloadingState.buttonText)) {
      throw new Error('update button did not show download progress: ' + JSON.stringify(downloadingState));
    }
    if (!/Downloading the update/.test(downloadingState.status) || !/42%/.test(downloadingState.status)) {
      throw new Error('update status did not show download progress: ' + JSON.stringify(downloadingState));
    }
    if (!/Updating FreeFlow/.test(popupDownloading.title) || !/42%/.test(popupDownloading.text) || !popupDownloading.getHidden) {
      throw new Error('update popup did not show download progress: ' + JSON.stringify(popupDownloading));
    }
    if (barUpdateDownloading !== 'downloading') throw new Error('bar update light should be yellow/downloading, got ' + barUpdateDownloading);

    state.updateInfo = { ...state.updateInfo, downloading: false, installing: true, progress: 100, message: 'Restarting FreeFlow to finish the update…' };
    broadcastState();
    await sleep(400);
    const installingState = await js(`({
      buttonState: document.querySelector('#updateButton')?.dataset.state || '',
      buttonText: document.querySelector('#updateButtonText')?.textContent || '',
      status: document.querySelector('#updateStatus')?.textContent || ''
    })`);
    const popupInstalling = await updateWin.webContents.executeJavaScript(`({
      title: document.querySelector('#updateTitle')?.textContent || '',
      getHidden: document.querySelector('#updateGet')?.hidden || false
    })`);
    const barUpdateInstalling = await barWin.webContents.executeJavaScript(`document.querySelector('#updateBtn')?.dataset.state || ''`);
    updateUi.installing = { ...installingState, popup: popupInstalling, barState: barUpdateInstalling };
    if (installingState.buttonState !== 'installing' || installingState.buttonText !== 'Restarting…') {
      throw new Error('update button did not show the installing state: ' + JSON.stringify(installingState));
    }
    if (!/closing to install/.test(installingState.status)) {
      throw new Error('update status did not show the installing state: ' + JSON.stringify(installingState));
    }
    if (!/Restarting to update/.test(popupInstalling.title) || !popupInstalling.getHidden) {
      throw new Error('update popup did not show the installing state: ' + JSON.stringify(popupInstalling));
    }
    if (barUpdateInstalling !== 'installing') throw new Error('bar update light should be installing, got ' + barUpdateInstalling);

    await updateWin.webContents.executeJavaScript(`document.querySelector('#updateDismiss').click()`);
    await sleep(350);
    if (updateWin.isVisible()) throw new Error('update popup did not hide after Dismiss');

    // Up-to-date state: green light and clear text in Hub and bar.
    state.updateInfo = { status: 'ok', latest: 'v0.6.1', url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v0.6.1', available: false, message: '', channel: 'stable' };
    broadcastState();
    await sleep(350);
    const currentState = await js(`({
      buttonState: document.querySelector('#updateButton')?.dataset.state || '',
      buttonText: document.querySelector('#updateButtonText')?.textContent || '',
      buttonHidden: document.querySelector('#updateButton')?.hidden || false,
      status: document.querySelector('#updateStatus')?.textContent || ''
    })`);
    const barUpdateCurrent = await barWin.webContents.executeJavaScript(`document.querySelector('#updateBtn')?.dataset.state || ''`);
    updateUi.current = currentState;
    updateUi.barStateCurrent = barUpdateCurrent;
    if (currentState.buttonHidden || currentState.buttonState !== 'current' || currentState.buttonText !== 'Up to date') {
      throw new Error('update button did not show the up-to-date state: ' + JSON.stringify(currentState));
    }
    if (!/latest version/.test(currentState.status)) throw new Error('up-to-date status text is wrong: ' + currentState.status);
    if (barUpdateCurrent !== 'current') throw new Error('bar update light should be green/current, got ' + barUpdateCurrent);

    state.updateInfo = { status: 'idle', latest: '', url: '', available: false, message: '', channel: 'stable' };
    broadcastState();
    await sleep(300);
    const clearedState = await js(`({
      buttonState: document.querySelector('#updateButton')?.dataset.state || '',
      buttonText: document.querySelector('#updateButtonText')?.textContent || '',
      buttonHidden: document.querySelector('#updateButton')?.hidden || false
    })`);
    const barUpdateIdle = await barWin.webContents.executeJavaScript(`document.querySelector('#updateBtn')?.dataset.state || ''`);
    updateUi.idle = clearedState;
    updateUi.barStateIdle = barUpdateIdle;
    if (clearedState.buttonHidden || clearedState.buttonState !== 'idle' || !/Check updates/.test(clearedState.buttonText)) {
      throw new Error('update button did not return to its idle state: ' + JSON.stringify(clearedState));
    }
    if (barUpdateIdle !== 'idle') throw new Error('bar update light did not return to idle, got ' + barUpdateIdle);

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

    // The caption card must sit right next to the bar's visible label pill,
    // not a full card-width away at the transparent edge of the bar window.
    const recordBar = barWin.getBounds();
    const recordClusterLeft = await barWin.webContents.executeJavaScript(`Math.round(document.querySelector('#cluster').offsetLeft)`);
    const recordCaption = captionWin.getBounds();
    const captionGap = (recordBar.x + recordClusterLeft) - (recordCaption.x + CAPTION.width - CAPTION.cardPad);
    if (Math.abs(captionGap - CAPTION.gap) > 2) {
      throw new Error('caption should almost touch the bar label: gap=' + captionGap + ', expected ' + CAPTION.gap
        + ' (barX=' + recordBar.x + ', clusterLeft=' + recordClusterLeft + ', captionX=' + recordCaption.x + ')');
    }
    const captionCenterOffset = Math.round((recordCaption.y + recordCaption.height / 2) - (recordBar.y + BAR.micCenterY));
    if (Math.abs(captionCenterOffset) > 2) throw new Error('caption is not centered on the bar label: offset=' + captionCenterOffset);

    // Pause and caption size states.
    state.paused = true;
    const savedConfigRef = state.config;
    state.config = Object.assign({}, savedConfigRef, { caption_size: 'large' });
    broadcastState();
    await sleep(450);
    pausedUi = {
      barState: await barWin.webContents.executeJavaScript(`document.querySelector('#barRoot')?.dataset.state || ''`),
      barLabel: await barWin.webContents.executeJavaScript(`document.querySelector('#barLabel')?.textContent || ''`),
      captionLabel: await captionWin.webContents.executeJavaScript(`document.querySelector('#captionLabel')?.textContent || ''`),
      captionSize: await captionWin.webContents.executeJavaScript(`document.querySelector('#caption')?.dataset.size || ''`),
    };
    if (pausedUi.barState !== 'paused' || !/Paused/.test(pausedUi.barLabel) || !/Paused/.test(pausedUi.captionLabel)) {
      throw new Error('paused state is wrong: ' + JSON.stringify(pausedUi));
    }
    captionSizeUi = { large: pausedUi.captionSize };
    if (pausedUi.captionSize !== 'large') throw new Error('caption size should be large, got ' + pausedUi.captionSize);
    await shot(captionWin, 'caption-paused.png');
    state.config = savedConfigRef;
    state.paused = false;
    state.engineState = 'recording';
    broadcastState();
    await sleep(300);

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
      latency_ms: 412, method: 'clipboard', words: 9, duration_ms: 3913, wpm: 138,
    };
    state.connected = true;
    broadcastState();
    await sleep(650);
    await shot(barWin, 'bar-result.png');
    await shot(captionWin, 'caption-result.png');

    const overlayDom = {
      barHasState: await barWin.webContents.executeJavaScript(`document.querySelector('#barRoot')?.dataset.state || ''`),
      barLabel: await barWin.webContents.executeJavaScript(`document.querySelector('#barLabel')?.textContent || ''`),
      captionLabel: await captionWin.webContents.executeJavaScript(`document.querySelector('#captionLabel')?.textContent || ''`),
      captionText: await captionWin.webContents.executeJavaScript(`document.querySelector('#captionText')?.textContent || ''`),
    };
    if (!/138 wpm/.test(overlayDom.barLabel)) throw new Error('bar result should show pace: ' + overlayDom.barLabel);
    if (!/138 wpm/.test(overlayDom.captionLabel) || !/412 ms/.test(overlayDom.captionLabel)) {
      throw new Error('caption result should show pace and insert time: ' + overlayDom.captionLabel);
    }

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

    // Onboarding profile + fair speed test, through the real UI, IPC and backend.
    await js(`document.querySelector('#nav button[data-view="home"]').click()`);
    await waitForRenderer(hubWin, '#view-home.active');
    const reopen = await js(`window.freeflow.updateConfig(Object.assign({}, ${JSON.stringify(state.config)}, { onboarding_done: false }))`);
    if (!reopen || !reopen.ok) throw new Error('could not reopen onboarding for the smoke check: ' + JSON.stringify(reopen));
    let onboardingUi = null;
    const onboardDeadline = Date.now() + 8000;
    while (Date.now() < onboardDeadline) {
      onboardingUi = await js(`(() => {
        const card = document.querySelector('#onboardingCard');
        if (!card || card.hidden) return null;
        return {
          steps: document.querySelectorAll('#onboardingCard .onboarding-step').length,
          stepNums: [...document.querySelectorAll('#onboardingCard .step-num')].map((n) => n.textContent).join(','),
          name: document.querySelector('#profileName')?.value || '',
          useCase: document.querySelector('#profileUseCase')?.value || '',
          typingLevel: document.querySelector('#profileTyping')?.value || '',
          useCaseOptions: document.querySelectorAll('#profileUseCase option').length,
          typingOptions: document.querySelectorAll('#profileTyping option').length,
          speedSummary: document.querySelector('#speedTestResult')?.textContent || '',
          speedBtn: document.querySelector('#startSpeedTest')?.textContent || '',
          title: document.querySelector('#heroTitle')?.textContent || '',
        };
      })()`).catch(() => null);
      if (onboardingUi) break;
      await sleep(150);
    }
    if (!onboardingUi) throw new Error('onboarding card did not show after reopening it');
    if (onboardingUi.steps !== 5 || onboardingUi.stepNums !== '1,2,3,4,5') throw new Error('onboarding should show 5 numbered steps: ' + JSON.stringify(onboardingUi));
    if (onboardingUi.name !== 'Alex' || onboardingUi.useCase !== 'messages' || onboardingUi.typingLevel !== 'average') {
      throw new Error('profile inputs are not prefilled from the saved profile: ' + JSON.stringify(onboardingUi));
    }
    if (onboardingUi.useCaseOptions !== 4 || onboardingUi.typingOptions !== 4) throw new Error('profile options are wrong: ' + JSON.stringify(onboardingUi));
    if (!/you type at 47 wpm/.test(onboardingUi.speedSummary) || !/138 wpm/.test(onboardingUi.speedSummary) || !/2\.9× faster/.test(onboardingUi.speedSummary)) {
      throw new Error('onboarding speed step does not show the saved test: ' + onboardingUi.speedSummary);
    }
    if (onboardingUi.speedBtn !== 'Test again') throw new Error('onboarding speed button text is wrong: ' + onboardingUi.speedBtn);
    if (onboardingUi.title !== 'Ready when you are, Alex') throw new Error('hero greeting should use the profile name: ' + onboardingUi.title);
    await shot(hubWin, 'hub-onboarding.png');

    // Edit the profile answers. Starting the test saves them before round 1.
    await js(`(() => {
      const name = document.querySelector('#profileName');
      name.value = 'Alex Rivera';
      name.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('#profileUseCase').value = 'code';
      document.querySelector('#profileTyping').value = 'fast';
      document.querySelector('#startSpeedTest').click();
    })()`);
    let speedIntro = null;
    const introDeadline = Date.now() + 8000;
    while (Date.now() < introDeadline) {
      speedIntro = await js(`(() => {
        if (document.querySelector('#speedModal').classList.contains('hidden')) return null;
        return {
          title: document.querySelector('#speedTitle')?.textContent || '',
          introShown: !document.querySelector('#speedIntro').hidden,
          typeHidden: document.querySelector('#speedTypeScreen').hidden,
          rules: document.querySelectorAll('#speedIntro .speed-rules li').length,
          fairNote: document.querySelector('#speedIntro .speed-fair-note')?.textContent || '',
          startLabel: document.querySelector('#speedStartType')?.textContent || '',
        };
      })()`).catch(() => null);
      if (speedIntro) break;
      await sleep(150);
    }
    if (!speedIntro) throw new Error('speed test modal did not open from onboarding');
    if (!speedIntro.introShown || !speedIntro.typeHidden) throw new Error('speed test should open on the intro screen: ' + JSON.stringify(speedIntro));
    if (speedIntro.rules !== 3 || !/favors typing/.test(speedIntro.fairNote)) throw new Error('speed test fair rules are missing: ' + JSON.stringify(speedIntro));
    const profileAfterStart = (await js(`window.freeflow.getState()`)).config.profile;
    if (!profileAfterStart || profileAfterStart.name !== 'Alex Rivera' || profileAfterStart.use_case !== 'code' || profileAfterStart.typing_level !== 'fast') {
      throw new Error('starting the speed test did not save the profile answers: ' + JSON.stringify(profileAfterStart));
    }
    await shot(hubWin, 'speed-test-intro.png');

    // Round 1: typing. Paste is blocked, and the round auto-finishes on a full match.
    await js(`document.querySelector('#speedStartType').click()`);
    await sleep(350);
    const typeUi = await js(`({
      shown: !document.querySelector('#speedTypeScreen').hidden,
      title: document.querySelector('#speedTitle')?.textContent || '',
      passage: document.querySelector('#speedTypePassage')?.textContent || '',
      passageSelectable: getComputedStyle(document.querySelector('#speedTypePassage')).userSelect,
      words: document.querySelector('#speedTypeWords')?.textContent || '',
      time: document.querySelector('#speedTypeTime')?.textContent || '',
      liveWpm: document.querySelector('#speedTypeLiveWpm')?.textContent || '',
    })`);
    if (!typeUi.shown || typeUi.passage.length < 100 || !/^0 \/ \d+$/.test(typeUi.words) || typeUi.time !== '0.0 s' || typeUi.liveWpm !== '—') {
      throw new Error('typing round screen is wrong: ' + JSON.stringify(typeUi));
    }
    if (typeUi.passageSelectable !== 'none') throw new Error('typing passage should not be selectable: ' + typeUi.passageSelectable);
    const scoringTokens = (text) => (String(text).replace(/’/g, "'").toLowerCase().match(/[^\W_]+(?:'[^\W_]+)*/g) || []).length;
    const totalWords = scoringTokens(typeUi.passage);
    const expectedTypingWpm = Math.round(totalWords * 60000 / 64800);
    const expectedVoiceWpm = Math.round((totalWords - 1) * 60000 / 21000);
    const expectedSpeedup = Math.round((expectedVoiceWpm / expectedTypingWpm) * 100) / 100;
    const expectedTimes = (Math.round(expectedSpeedup * 10) / 10) + '×';
    const expectedVoiceAccuracy = Math.round(100 * (totalWords - 1) / totalWords) + '%';
    const pasteCheck = await js(`(() => {
      const input = document.querySelector('#speedTypeInput');
      const ev = new Event('paste', { bubbles: true, cancelable: true });
      input.dispatchEvent(ev);
      return { prevented: ev.defaultPrevented, noteShown: !document.querySelector('#speedPasteNote').hidden, value: input.value };
    })()`);
    if (!pasteCheck.prevented || !pasteCheck.noteShown || pasteCheck.value !== '') throw new Error('paste was not blocked on the typing test: ' + JSON.stringify(pasteCheck));
    await shot(hubWin, 'speed-test-typing.png');
    const typeRun = await js(`(() => {
      const input = document.querySelector('#speedTypeInput');
      input.focus();
      input.value = 't';
      input.dispatchEvent(new Event('input', { bubbles: true }));
      // Rewind the clock so the round takes 64.8 s, as a 50 wpm typist would.
      ui.speed.typeStartedAt = performance.now() - 64800;
      input.value = document.querySelector('#speedTypePassage').textContent;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      return { started: ui.speed.typeStartedAt > 0, done: ui.speed.typeDone, saving: ui.speed.saving };
    })()`);
    if (!typeRun.done || !typeRun.saving) throw new Error('typing round did not auto-finish when the passage matched: ' + JSON.stringify(typeRun));

    // Round 2: speaking. The thinking train in main must keep hotkeys live while the Hub is open.
    let speakUi = null;
    const speakDeadline = Date.now() + 8000;
    while (Date.now() < speakDeadline) {
      speakUi = await js(`(() => {
        if (document.querySelector('#speedSpeakScreen').hidden) return null;
        return {
          title: document.querySelector('#speedTitle')?.textContent || '',
          chip: document.querySelector('#speedTypedChip')?.textContent || '',
          keys: [...document.querySelectorAll('#speedSpeakKeys kbd')].map((k) => k.textContent).join('+'),
          keycaps: document.querySelectorAll('#speedSpeakKeys kbd').length,
          samePassage: document.querySelector('#speedSpeakPassage')?.textContent === document.querySelector('#speedTypePassage')?.textContent,
          status: document.querySelector('#speedSpeakStatus')?.textContent || '',
          input: document.querySelector('#speedSpeakInput')?.value || '',
        };
      })()`).catch(() => null);
      if (speakUi) break;
      await sleep(150);
    }
    if (!speakUi) throw new Error('typing round did not finish into the speaking round');
    if (!new RegExp('Typed: ' + expectedTypingWpm + ' wpm net').test(speakUi.chip) || !/100% accuracy/.test(speakUi.chip)) {
      throw new Error('typing round score chip is wrong: ' + speakUi.chip);
    }
    if (speakUi.keycaps !== 3 || !/Ctrl/i.test(speakUi.keys) || !/Alt/i.test(speakUi.keys) || !/K/.test(speakUi.keys)) {
      throw new Error('speaking round should show the push-to-talk keys: ' + JSON.stringify(speakUi));
    }
    if (!speakUi.samePassage) throw new Error('speaking round must show the same passage as round 1');
    if (speakUi.input !== '') throw new Error('speaking box should start empty');
    const phaseDeadline = Date.now() + 3000;
    while (Date.now() < phaseDeadline && state.speedTestPhase !== 'dictating') await sleep(100);
    if (state.speedTestPhase !== 'dictating') throw new Error('speaking round did not keep hotkeys live in main: ' + state.speedTestPhase);
    const phaseSnap = await js(`window.freeflow.getState().then((s) => s.speedTestPhase)`);
    if (phaseSnap !== 'dictating') throw new Error('renderer state does not carry speedTestPhase: ' + phaseSnap);
    await shot(hubWin, 'speed-test-speak.png');

    // Simulate the dictation pipeline result (one word wrong, 21 s speaking, 380 ms insert).
    const spokenWords = speakUi.samePassage ? typeUi.passage.trim().split(/\s+/) : [];
    spokenWords[9] = 'zebra';
    const spokenText = spokenWords.join(' ');
    state.engineState = 'recording';
    state.partial = 'The first few words';
    broadcastState();
    await sleep(300);
    const recordingUi = await js(`({
      status: document.querySelector('#speedSpeakStatus')?.dataset.state || '',
      statusText: document.querySelector('#speedSpeakStatus')?.textContent || '',
      readOnly: document.querySelector('#speedSpeakInput')?.readOnly
    })`);
    if (recordingUi.status !== 'live' || !/Listening/.test(recordingUi.statusText) || recordingUi.readOnly !== true) {
      throw new Error('speaking round did not react to recording: ' + JSON.stringify(recordingUi));
    }
    state.engineState = 'idle';
    state.partial = '';
    state.resultSeq += 1;
    state.lastResult = {
      session: 99, ok: true, text: spokenText, latency_ms: 380, method: 'clipboard',
      words: spokenWords.length, duration_ms: 21000, wpm: expectedVoiceWpm,
    };
    broadcastState();
    let resultUi = null;
    const resultDeadline = Date.now() + 8000;
    while (Date.now() < resultDeadline) {
      resultUi = await js(`(() => {
        if (document.querySelector('#speedResultScreen').hidden) return null;
        return {
          title: document.querySelector('#speedTitle')?.textContent || '',
          verdict: document.querySelector('#speedVerdict')?.textContent || '',
          verdictSub: document.querySelector('#speedVerdictSub')?.textContent || '',
          typingBig: document.querySelector('#speedTypingBig')?.textContent || '',
          typingMeta: document.querySelector('#speedTypingMeta')?.textContent || '',
          voiceBig: document.querySelector('#speedVoiceBig')?.textContent || '',
          voiceMeta: document.querySelector('#speedVoiceMeta')?.textContent || '',
          savedLine: document.querySelector('#speedSavedLine')?.textContent || '',
          baselineNote: document.querySelector('#speedBaselineNote')?.textContent || '',
        };
      })()`).catch(() => null);
      if (resultUi) break;
      await sleep(150);
    }
    if (!resultUi) throw new Error('dictation result did not finish the speed test');
    if (resultUi.typingBig !== String(expectedTypingWpm) || !/100% accuracy/.test(resultUi.typingMeta)
      || !new RegExp(totalWords + ' of ' + totalWords + ' words').test(resultUi.typingMeta) || !/64\.8 s typing/.test(resultUi.typingMeta)) {
      throw new Error('typing result card is wrong: ' + JSON.stringify({ resultUi, totalWords, expectedTypingWpm }));
    }
    if (resultUi.voiceBig !== String(expectedVoiceWpm) || !new RegExp(expectedVoiceAccuracy + ' accuracy').test(resultUi.voiceMeta)
      || !new RegExp((totalWords - 1) + ' of ' + totalWords + ' words').test(resultUi.voiceMeta)
      || !/21\.0 s speaking/.test(resultUi.voiceMeta) || !/0\.4 s insert/.test(resultUi.voiceMeta)) {
      throw new Error('voice result card is wrong: ' + JSON.stringify({ resultUi, totalWords, expectedVoiceWpm, expectedVoiceAccuracy }));
    }
    if (!resultUi.verdict.startsWith('FreeFlow is ' + expectedTimes + ' faster')
      || !new RegExp('type at ' + expectedTypingWpm + ' wpm net').test(resultUi.verdictSub)
      || !new RegExp('speak at ' + expectedVoiceWpm + ' wpm net').test(resultUi.verdictSub)) {
      throw new Error('speed test verdict is wrong: ' + JSON.stringify({ resultUi, expectedTimes }));
    }
    if (!/Time saved on this passage: 43\.4 s/.test(resultUi.savedLine)) throw new Error('time saved line is wrong: ' + resultUi.savedLine);
    if (!new RegExp('typing speed of ' + expectedTypingWpm + ' wpm from this test').test(resultUi.baselineNote)) throw new Error('baseline note is wrong: ' + resultUi.baselineNote);

    const savedCfg = await js(`window.freeflow.getState().then((s) => ({ typing_wpm: s.config.typing_wpm, speed_test: s.config.speed_test }))`);
    const savedTest = savedCfg.speed_test || {};
    if (Number(savedCfg.typing_wpm) !== expectedTypingWpm) throw new Error('saved typing baseline is wrong: ' + JSON.stringify(savedCfg));
    if (savedTest.passage_id !== 'team' || savedTest.attempt !== 2 || !savedTest.typing || !savedTest.voice
      || savedTest.typing.wpm !== expectedTypingWpm || savedTest.voice.wpm !== expectedVoiceWpm) {
      throw new Error('saved speed test record is wrong: ' + JSON.stringify(savedTest));
    }
    if (Math.abs(Number(savedTest.speedup) - expectedSpeedup) > 0.01 || Math.abs(Number(savedTest.time_saved_seconds) - 43.4) > 0.06) {
      throw new Error('saved speedup or time saved is wrong: ' + JSON.stringify(savedTest));
    }
    if (state.speedTestPhase !== 'idle') throw new Error('speed test phase should return to idle after saving: ' + state.speedTestPhase);
    await shot(hubWin, 'speed-test-result.png');

    // Done closes the modal and updates the onboarding step.
    await js(`document.querySelector('#speedDone').click()`);
    await sleep(450);
    const afterSpeed = await js(`({
      modalClosed: document.querySelector('#speedModal').classList.contains('hidden'),
      summary: document.querySelector('#speedTestResult')?.textContent || '',
      btn: document.querySelector('#startSpeedTest')?.textContent || '',
    })`);
    if (!afterSpeed.modalClosed) throw new Error('speed test modal did not close after Done');
    if (!new RegExp('you type at ' + expectedTypingWpm + ' wpm').test(afterSpeed.summary)
      || !new RegExp('speak at ' + expectedVoiceWpm + ' wpm').test(afterSpeed.summary)
      || !afterSpeed.summary.includes(expectedTimes + ' faster') || !/uses your typing speed for Time saved/.test(afterSpeed.summary)) {
      throw new Error('onboarding speed step did not update after the test: ' + afterSpeed.summary);
    }
    if (afterSpeed.btn !== 'Test again') throw new Error('onboarding speed button should say Test again: ' + afterSpeed.btn);

    // Insights uses the new typing baseline, and the baseline can be turned off and on again.
    await js(`document.querySelector('#nav button[data-view="insights"]').click()`);
    await waitForRenderer(hubWin, '#view-insights.active');
    await sleep(600);
    const savedHint = () => `[...document.querySelectorAll('#view-insights .insights-stats .stat')].find((s) => s.querySelector('.stat-label')?.textContent === 'Time saved')?.querySelector('.stat-hint')?.textContent || ''`;
    const speedCardUi = await js(`({
      exists: Boolean(document.querySelector('#speedCard')),
      typing: document.querySelector('#speedTypingValue')?.textContent || '',
      voice: document.querySelector('#speedVoiceValue')?.textContent || '',
      baseline: document.querySelector('#speedBaselineText')?.textContent || '',
      savedHint: ${savedHint()},
      actions: [...document.querySelectorAll('#speedCard button')].map((b) => b.id)
    })`);
    if (!speedCardUi.exists || speedCardUi.typing !== String(expectedTypingWpm) || speedCardUi.voice !== String(expectedVoiceWpm)) {
      throw new Error('Insights speed card did not update after the retake: ' + JSON.stringify(speedCardUi));
    }
    if (!new RegExp('tested typing speed of ' + expectedTypingWpm + ' wpm instead of the default 40 wpm').test(speedCardUi.baseline)) {
      throw new Error('Insights speed card baseline text is wrong after the retake: ' + speedCardUi.baseline);
    }
    if (!new RegExp('vs\\. your ' + expectedTypingWpm + ' wpm typing').test(speedCardUi.savedHint)) {
      throw new Error('Insights Time saved hint is wrong after the retake: ' + speedCardUi.savedHint);
    }
    if (speedCardUi.actions.join(',') !== 'speedStartBtn,speedDefaultBtn') throw new Error('Insights speed card actions are wrong: ' + JSON.stringify(speedCardUi.actions));
    await js(`document.querySelector('#content').scrollTop = 0`);
    await sleep(200);
    await shot(hubWin, 'hub-insights-speed.png');

    // Turn the baseline off: Time saved falls back to 40 wpm.
    await js(`document.querySelector('#speedDefaultBtn').click()`);
    let resetUi = null;
    const baselineDeadline = Date.now() + 8000;
    while (Date.now() < baselineDeadline) {
      resetUi = await js(`({
        baseline: document.querySelector('#speedBaselineText')?.textContent || '',
        savedHint: ${savedHint()},
        actions: [...document.querySelectorAll('#speedCard button')].map((b) => b.id),
      })`);
      if (/default 40 wpm/.test(resetUi.baseline) && /vs\. typing at 40 wpm/.test(resetUi.savedHint)) break;
      await sleep(150);
    }
    const resetSnap = await js(`window.freeflow.getState().then((s) => ({ typing_wpm: s.config.typing_wpm, pace: s.insights && s.insights.pace }))`);
    if (Number(resetSnap.typing_wpm) !== 0 || !resetSnap.pace || Number(resetSnap.pace.typing_wpm) !== 40 || resetSnap.pace.typing_wpm_source !== 'default') {
      throw new Error('resetting the typing baseline did not return to the default: ' + JSON.stringify(resetSnap));
    }
    if (!new RegExp('Your tested typing speed \\(' + expectedTypingWpm + ' wpm\\) is saved').test(resetUi.baseline)
      || !/vs\. typing at 40 wpm/.test(resetUi.savedHint) || resetUi.actions.join(',') !== 'speedStartBtn,speedUseTestBtn') {
      throw new Error('speed card after resetting the baseline is wrong: ' + JSON.stringify(resetUi));
    }

    // Turn it back on with the saved test result.
    await js(`document.querySelector('#speedUseTestBtn').click()`);
    let restoredUi = null;
    const restoreDeadline = Date.now() + 8000;
    while (Date.now() < restoreDeadline) {
      restoredUi = await js(`({
        baseline: document.querySelector('#speedBaselineText')?.textContent || '',
        savedHint: ${savedHint()},
        actions: [...document.querySelectorAll('#speedCard button')].map((b) => b.id),
        useBtn: document.querySelector('#speedUseTestBtn')?.textContent || '',
      })`);
      if (new RegExp('tested typing speed of ' + expectedTypingWpm + ' wpm').test(restoredUi.baseline) && new RegExp('vs\\. your ' + expectedTypingWpm + ' wpm typing').test(restoredUi.savedHint)) break;
      await sleep(150);
    }
    const restoredSnap = await js(`window.freeflow.getState().then((s) => ({ typing_wpm: s.config.typing_wpm, pace: s.insights && s.insights.pace }))`);
    if (Number(restoredSnap.typing_wpm) !== expectedTypingWpm || !restoredSnap.pace
      || Number(restoredSnap.pace.typing_wpm) !== expectedTypingWpm || restoredSnap.pace.typing_wpm_source !== 'test') {
      throw new Error('restoring the typing baseline failed: ' + JSON.stringify(restoredSnap));
    }
    if (restoredUi.actions.join(',') !== 'speedStartBtn,speedDefaultBtn') throw new Error('speed card actions after restore are wrong: ' + JSON.stringify(restoredUi));

    // Finish setup saves the profile answers and closes the guide.
    await js(`document.querySelector('#nav button[data-view="home"]').click()`);
    await waitForRenderer(hubWin, '#view-home.active');
    await sleep(300);
    await js(`document.querySelector('#onboardingDone').click()`);
    let finishUi = null;
    const finishDeadline = Date.now() + 8000;
    while (Date.now() < finishDeadline) {
      finishUi = await js(`window.freeflow.getState().then((s) => ({
        done: Boolean(s.config.onboarding_done),
        profile: s.config.profile,
        typing_wpm: s.config.typing_wpm,
        cardHidden: document.querySelector('#onboardingCard')?.hidden === true,
        title: document.querySelector('#heroTitle')?.textContent || '',
      }))`);
      if (finishUi.done && finishUi.cardHidden) break;
      await sleep(150);
    }
    if (!finishUi.done || !finishUi.cardHidden) throw new Error('Finish setup did not close the onboarding guide: ' + JSON.stringify(finishUi));
    if (!finishUi.profile || finishUi.profile.name !== 'Alex Rivera' || finishUi.profile.use_case !== 'code' || finishUi.profile.typing_level !== 'fast') {
      throw new Error('Finish setup did not save the profile: ' + JSON.stringify(finishUi));
    }
    if (Number(finishUi.typing_wpm) !== expectedTypingWpm) throw new Error('typing baseline changed unexpectedly: ' + JSON.stringify(finishUi));
    if (finishUi.title !== 'Ready when you are, Alex') throw new Error('hero greeting did not use the saved profile name: ' + finishUi.title);
    const speedUi = {
      onboarding: onboardingUi,
      intro: speedIntro,
      typeUi: { shown: typeUi.shown, words: typeUi.words, passageLength: typeUi.passage.length, passageSelectable: typeUi.passageSelectable },
      pasteCheck,
      typeRun,
      speakUi,
      recordingUi,
      resultUi,
      expected: { totalWords, expectedTypingWpm, expectedVoiceWpm, expectedSpeedup, expectedTimes, expectedVoiceAccuracy },
      saved: savedTest,
      afterSpeed,
      speedCard: speedCardUi,
      baselineReset: { resetUi, resetSnap },
      baselineRestored: { restoredUi, restoredSnap },
      finish: finishUi,
    };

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
      insightsUi,
      dictUi,
      snippetsUi,
      shortcutUi,
      settingsUi,
      updateUi,
      captionSizeUi,
      pausedUi,
      speedUi,
      hubExtras,
      micProbe,
      insights: {
        avgWpm: insightsSnap.pace.avg_wpm,
        medianWpm: insightsSnap.pace.median_wpm,
        bestWpm: insightsSnap.pace.best_wpm,
        sessionsTimed: insightsSnap.pace.sessions_timed,
        words: insightsSnap.totals.words,
        dictations: insightsSnap.totals.dictations,
        streakDays: insightsSnap.activity.streak_days,
        traits: (insightsSnap.profile.traits || []).map((t) => t.label),
        topWords: (insightsSnap.profile.top_words || []).slice(0, 3).map((w) => w.word),
      },
      homePace,
      captionPlacement: { gap: captionGap, clusterLeft: recordClusterLeft, centerOffset: captionCenterOffset },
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

// Smoke runs never take the single-instance lock, so they can run while the
// installed app is open and never touch its window or tray.
const gotLock = SMOKE ? true : app.requestSingleInstanceLock();
if (!gotLock) {
  // Leave at once when another copy owns this data folder. app.quit() can
  // hang before the app is ready.
  app.exit(0);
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
    createUpdateWindow();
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
    } else {
      setTimeout(() => { scheduledUpdateCheck(); }, 4000);
      updateCheckTimer = setInterval(() => {
        checkForUpdates(false).catch(() => {});
      }, 6 * 60 * 60 * 1000);
    }
  });

  app.on('before-quit', () => {
    isQuitting = true;
    if (updateCheckTimer) clearInterval(updateCheckTimer);
    if (updatePopupTimer) clearTimeout(updatePopupTimer);
    clearUpdateRetry();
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
