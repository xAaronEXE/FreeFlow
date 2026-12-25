'use strict';

/* Caption card renderer. Non-interactive; follows the slim bar. */

const api = window.freeflow;
const $ = (sel) => document.querySelector(sel);

const REMOTE_CODES = new Set([
  'CONFIG_ERROR', 'CONNECTION_FAILED', 'CONNECTION_CLOSED', 'CONNECT_TIMEOUT', 'AUTH_TIMEOUT',
  'FINAL_TIMEOUT', 'INVALID_AUDIO_FORMAT', 'INVALID_MESSAGE', 'CLIENT_PROTOCOL_ERROR',
  'CONTEXT_TOO_LARGE', 'SERVER_ERROR', 'PROTOCOL_ERROR',
]);

const caption = $('#caption');
const labelEl = $('#captionLabel');
const hintEl = $('#captionHint');
const textEl = $('#captionText');

function keyName(combo) {
  const first = String(combo || '').split('+').map((p) => p.trim().toLowerCase()).filter(Boolean)[0] || '';
  const map = { ctrl: 'Ctrl', alt: 'Alt', shift: 'Shift', win: 'Win', esc: 'Esc', space: 'Space' };
  if (map[first]) return map[first];
  if (/^f\d+$/.test(first)) return first.toUpperCase();
  return first ? first.charAt(0).toUpperCase() + first.slice(1) : '';
}

function comboName(combo) {
  const map = { ctrl: 'Ctrl', alt: 'Alt', shift: 'Shift', win: 'Win', esc: 'Esc', space: 'Space' };
  const keys = String(combo || '').split('+').map((p) => p.trim().toLowerCase()).filter(Boolean);
  return keys.map((key) => {
    if (map[key]) return map[key];
    if (/^f\d+$/.test(key)) return key.toUpperCase();
    return key.charAt(0).toUpperCase() + key.slice(1);
  }).join('+');
}

function apply(payload) {
  if (!payload) return;
  const state = payload.state || 'idle';
  let mode = 'idle';
  let label = 'FreeFlow';
  let text = '';
  let hint = '';
  let placeholder = false;

  if (state === 'recording') {
    mode = 'recording';
    if (payload.paused) {
      mode = 'paused';
      label = 'Paused · hands-free';
      text = 'Recording is paused. Press the pause shortcut again to continue.';
      hint = comboName(payload.hotkeys && payload.hotkeys.pause) ? `${comboName(payload.hotkeys.pause)} resumes` : '';
    } else {
      label = payload.handsFree ? 'Listening · hands-free' : 'Listening';
      text = payload.partial || (payload.handsFree ? 'Speak freely, then press the shortcut again to stop.' : 'Speak now, then release the shortcut keys.');
      placeholder = !payload.partial;
      hint = keyName(payload.hotkeys && payload.hotkeys.cancel) ? `${keyName(payload.hotkeys.cancel)} cancels` : '';
    }
  } else if (state === 'committing') {
    mode = 'committing';
    label = 'Transcribing';
    text = payload.partial || 'Turning your speech into text…';
    placeholder = !payload.partial;
    hint = keyName(payload.hotkeys && payload.hotkeys.cancel) ? `${keyName(payload.hotkeys.cancel)} cancels` : '';
  } else if (state === 'inserting') {
    mode = 'inserting';
    label = 'Inserting';
    text = payload.insertingText || payload.partial || 'Placing text in the active app…';
    placeholder = !payload.insertingText && !payload.partial;
  } else if (payload.lastError) {
    mode = 'error';
    const err = payload.lastError;
    const code = err.code || '';
    if (code === 'NO_SPEECH') {
      label = 'No speech detected';
      text = 'Try again and speak a little closer to the microphone.';
    } else if (code === 'MIC_ERROR') {
      label = 'Microphone error';
      text = err.message || 'FreeFlow could not record from the microphone.';
    } else if (code === 'MODEL_LOAD_FAILED' || code === 'ASR_UNAVAILABLE') {
      label = 'Speech engine problem';
      text = err.message || 'The speech model could not load.';
    } else if (REMOTE_CODES.has(code) || code.startsWith('WS_')) {
      label = 'Remote ASR problem';
      text = err.message || 'The WebSocket server did not answer.';
    } else {
      label = 'Dictation problem';
      text = err.message || 'Something went wrong. Check the FreeFlow log for details.';
    }
  } else if (payload.lastResult) {
    const res = payload.lastResult;
    if (res.ok) {
      mode = 'ok';
      const parts = ['Inserted'];
      if (res.wpm) parts.push(`${res.wpm} wpm`);
      if (res.latency_ms) parts.push(`${res.latency_ms} ms`);
      label = parts.join(' · ');
      text = res.text || '';
    } else {
      mode = 'error';
      label = 'Not inserted';
      text = res.message || 'The text was not pasted. Open FreeFlow to copy it.';
    }
  } else {
    mode = 'idle';
    label = 'FreeFlow';
    text = '';
  }

  caption.dataset.mode = mode;
  caption.dataset.size = payload.captionSize || 'medium';
  labelEl.textContent = label;
  hintEl.textContent = hint;
  textEl.textContent = text;
  textEl.classList.toggle('placeholder', placeholder);
}

api.onOverlay(apply);
api.overlayReady();
