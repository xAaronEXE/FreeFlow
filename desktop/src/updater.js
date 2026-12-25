'use strict';

/*
 * GitHub release update checks for the public FreeFlow repository.
 *
 * Pure helpers (version compare, release selection, normalization) are exported
 * so desktop/scripts/check-updater.js can test them without Electron.
 */

const https = require('node:https');

const REPO_PAGE = 'https://github.com/xAaronEXE/FreeFlow';
const RELEASES_LATEST = 'https://github.com/xAaronEXE/FreeFlow/releases/latest';
const RELEASES_URL = 'https://api.github.com/repos/xAaronEXE/FreeFlow/releases?per_page=30';

function parseVersion(value) {
  const text = String(value || '').trim().replace(/^v/i, '').split('+')[0];
  const dash = text.indexOf('-');
  const core = dash >= 0 ? text.slice(0, dash) : text;
  const prerelease = dash >= 0 ? text.slice(dash + 1) : '';
  const numbers = core.split(/[^0-9]+/).filter(Boolean).map((part) => parseInt(part, 10));
  return {
    numbers: numbers.length ? numbers : [0],
    prerelease: prerelease ? prerelease.split('.') : [],
  };
}

// Semver-like ordering: 0.6.0 > 0.6.0-rc.1 > 0.6.0-beta.10 > 0.6.0-beta.2.
function compareVersions(left, right) {
  const a = parseVersion(left);
  const b = parseVersion(right);
  const length = Math.max(a.numbers.length, b.numbers.length);
  for (let i = 0; i < length; i += 1) {
    const x = a.numbers[i] || 0;
    const y = b.numbers[i] || 0;
    if (x !== y) return x > y ? 1 : -1;
  }
  if (!a.prerelease.length && !b.prerelease.length) return 0;
  if (!a.prerelease.length) return 1;
  if (!b.prerelease.length) return -1;
  const parts = Math.max(a.prerelease.length, b.prerelease.length);
  for (let i = 0; i < parts; i += 1) {
    const p = a.prerelease[i];
    const q = b.prerelease[i];
    if (p === undefined) return -1;
    if (q === undefined) return 1;
    const pNum = /^\d+$/.test(p);
    const qNum = /^\d+$/.test(q);
    if (pNum && qNum) {
      const diff = parseInt(p, 10) - parseInt(q, 10);
      if (diff !== 0) return diff > 0 ? 1 : -1;
    } else if (pNum !== qNum) {
      return pNum ? -1 : 1;
    } else if (p !== q) {
      return p > q ? 1 : -1;
    }
  }
  return 0;
}

function isNewerVersion(latest, current) {
  return compareVersions(latest, current) > 0;
}

function selectRelease(releases, channel = 'stable') {
  const list = Array.isArray(releases)
    ? releases.filter((item) => item && !item.draft && item.tag_name)
    : [];
  const pool = channel === 'prerelease'
    ? list
    : list.filter((item) => !item.prerelease);
  if (!pool.length) return null;
  return pool.reduce((best, item) => (isNewerVersion(item.tag_name, best.tag_name) ? item : best));
}

function fetchJson(url, timeoutMs = 6000) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, {
      headers: { 'User-Agent': 'FreeFlow', Accept: 'application/vnd.github+json' },
      timeout: timeoutMs,
    }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => {
        body += chunk;
        if (body.length > 400000) req.destroy(new Error('Update response was too large.'));
      });
      res.on('end', () => {
        if (res.statusCode !== 200) {
          reject(new Error('GitHub returned ' + res.statusCode));
          return;
        }
        try {
          resolve(JSON.parse(body));
        } catch (_) {
          reject(new Error('Bad update response.'));
        }
      });
    });
    req.on('timeout', () => req.destroy(new Error('Update check timed out.')));
    req.on('error', reject);
  });
}

async function fetchLatestRelease(channel = 'stable', fetchFn = fetchJson) {
  const list = await fetchFn(RELEASES_URL);
  if (!Array.isArray(list)) throw new Error('Bad update response.');
  const release = selectRelease(list, channel);
  if (!release) {
    throw new Error(channel === 'prerelease'
      ? 'No published releases were found.'
      : 'No stable release was found.');
  }
  return release;
}

function safeReleaseUrl(url) {
  const text = String(url || '');
  return /^https:\/\/github\.com\/xAaronEXE\/FreeFlow(\/|$)/i.test(text) ? text : RELEASES_LATEST;
}

function normalizeRelease(data, currentVersion, channel = 'stable') {
  const latest = String((data && (data.tag_name || data.name)) || '').replace(/^v/i, '');
  const url = safeReleaseUrl(data && data.html_url);
  return {
    status: 'ok',
    latest: latest ? 'v' + latest : '',
    url,
    available: Boolean(latest) && isNewerVersion(latest, currentVersion),
    channel: channel === 'prerelease' ? 'prerelease' : 'stable',
    current: String(currentVersion || ''),
    message: '',
  };
}

function updateStateName(info) {
  const value = info || {};
  if (value.available) return 'available';
  if (value.status === 'ok') return 'current';
  if (value.status === 'checking') return 'checking';
  if (value.status === 'error') return 'error';
  return 'idle';
}

module.exports = {
  REPO_PAGE,
  RELEASES_LATEST,
  RELEASES_URL,
  parseVersion,
  compareVersions,
  isNewerVersion,
  selectRelease,
  fetchJson,
  fetchLatestRelease,
  normalizeRelease,
  updateStateName,
};
