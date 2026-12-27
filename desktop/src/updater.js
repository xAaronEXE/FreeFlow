'use strict';

/*
 * GitHub release update checks and installer download for the public FreeFlow
 * repository.
 *
 * Pure helpers (version compare, release selection, normalization, installer
 * asset selection, download + SHA-256 check) are exported so
 * desktop/scripts/check-updater.js can test them without Electron.
 */

const crypto = require('node:crypto');
const fs = require('node:fs');
const https = require('node:https');

const REPO_PAGE = 'https://github.com/xAaronEXE/FreeFlow';
const RELEASES_LATEST = 'https://github.com/xAaronEXE/FreeFlow/releases/latest';
const RELEASES_URL = 'https://api.github.com/repos/xAaronEXE/FreeFlow/releases?per_page=30';
const MAX_INSTALLER_BYTES = 400 * 1024 * 1024;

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
    ? releases.filter((item) => item && !item.draft && /^v?\d+\.\d+\.\d+(?:-[\w.-]+)?$/i.test(item.tag_name))
    : [];
  const pool = channel === 'prerelease'
    ? list
    : list.filter((item) => !item.prerelease && !item.tag_name.includes('-'));
  if (!pool.length) return null;
  return pool.reduce((best, item) => (isNewerVersion(item.tag_name, best.tag_name) ? item : best));
}

function fetchJson(url, timeoutMs = 6000) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, {
      headers: { 'User-Agent': 'FreeFlow', Accept: 'application/vnd.github+json' },
      timeout: timeoutMs,
    }, (res) => {
      res.on('error', reject);
      res.on('aborted', () => reject(new Error('Update check interrupted.')));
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

function escapeRegExp(text) {
  return String(text).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// Pick the FreeFlow-Setup-<latest>.exe asset of the release. The download link
// must point at this repository's release download path for the same version.
function findInstallerAsset(data, latest) {
  const version = String(latest || '').replace(/^v/i, '');
  if (!version) return null;
  const assets = Array.isArray(data && data.assets) ? data.assets : [];
  const name = `FreeFlow-Setup-${version}.exe`;
  const asset = assets.find((item) => item
    && item.name === name
    && (!item.state || item.state === 'uploaded'));
  if (!asset) return null;
  const url = String(asset.browser_download_url || '');
  const pattern = new RegExp(
    `^https://github\\.com/xAaronEXE/FreeFlow/releases/download/v${escapeRegExp(version)}/${escapeRegExp(name)}$`,
    'i'
  );
  if (!pattern.test(url)) return null;
  const digest = String(asset.digest || '');
  const shaMatch = /^sha256:([0-9a-f]{64})$/i.exec(digest);
  const size = Number(asset.size);
  if (!shaMatch || !Number.isSafeInteger(size) || size <= 0 || size > MAX_INSTALLER_BYTES) return null;
  return {
    name,
    url,
    size,
    sha256: shaMatch[1].toLowerCase(),
  };
}

function normalizeRelease(data, currentVersion, channel = 'stable') {
  const latest = String((data && (data.tag_name || data.name)) || '').replace(/^v/i, '');
  const url = safeReleaseUrl(data && data.html_url);
  const available = Boolean(latest) && isNewerVersion(latest, currentVersion);
  const installer = available ? findInstallerAsset(data, latest) : null;
  return {
    status: 'ok',
    latest: latest ? 'v' + latest : '',
    url,
    available,
    channel: channel === 'prerelease' ? 'prerelease' : 'stable',
    current: String(currentVersion || ''),
    message: '',
    installer_url: installer ? installer.url : '',
    installer_name: installer ? installer.name : '',
    installer_size: installer ? installer.size : 0,
    installer_sha256: installer ? installer.sha256 : '',
  };
}

// Only the public release path and GitHub's own file hosts may serve the update.
function isAllowedDownloadUrl(url) {
  const text = String(url || '');
  return /^https:\/\/github\.com\/xAaronEXE\/FreeFlow\/releases\/download\/[^/]+\/FreeFlow-Setup-[0-9A-Za-z.\-]+\.exe$/i.test(text)
    || /^https:\/\/(?:objects|release-assets)\.githubusercontent\.com\//i.test(text);
}

function sha256File(filePath) {
  return new Promise((resolve, reject) => {
    const hash = crypto.createHash('sha256');
    const stream = fs.createReadStream(filePath);
    stream.on('data', (chunk) => hash.update(chunk));
    stream.on('error', reject);
    stream.on('end', () => resolve(hash.digest('hex')));
  });
}

function removeIfExists(filePath) {
  try {
    if (filePath && fs.existsSync(filePath)) fs.unlinkSync(filePath);
  } catch (_) {}
}

/*
 * Download the installer to destPath, follow trusted redirects, limit the
 * size, verify the size and mandatory SHA-256, and only then move the partial
 * file into place. options.request and options.validateUrl exist for tests.
 */
function downloadInstaller(url, destPath, options = {}) {
  const request = options.request || https.get;
  const validateUrl = options.validateUrl || isAllowedDownloadUrl;
  const maxBytes = Number(options.maxBytes) > 0 ? Number(options.maxBytes) : MAX_INSTALLER_BYTES;
  const timeoutMs = Number(options.timeoutMs) > 0 ? Number(options.timeoutMs) : 30000;
  const onProgress = typeof options.onProgress === 'function' ? options.onProgress : null;
  const expectedSha256 = String(options.expectedSha256 || '').toLowerCase();
  const expectedSize = Number(options.expectedSize) || 0;

  return new Promise((resolve, reject) => {
    let settled = false;
    let activeReq = null;
    const fail = (err) => {
      if (settled) return;
      settled = true;
      try { if (activeReq) activeReq.destroy(); } catch (_) {}
      reject(err instanceof Error ? err : new Error(String(err)));
    };

    const run = (currentUrl, redirectsLeft) => {
      if (!validateUrl(currentUrl)) {
        fail(new Error('The update download link is not trusted.'));
        return;
      }
      let req;
      try {
        req = request(currentUrl, {
          headers: { 'User-Agent': 'FreeFlow', Accept: 'application/octet-stream' },
          timeout: timeoutMs,
        }, (res) => {
          const status = res.statusCode || 0;
          if (status >= 300 && status < 400 && res.headers && res.headers.location) {
            try { res.resume(); } catch (_) {}
            if (redirectsLeft <= 0) {
              fail(new Error('Too many download redirects.'));
              return;
            }
            let nextUrl;
            try {
              nextUrl = new URL(res.headers.location, currentUrl).toString();
            } catch (_) {
              fail(new Error('Bad download redirect.'));
              return;
            }
            run(nextUrl, redirectsLeft - 1);
            return;
          }
          if (status !== 200) {
            try { res.resume(); } catch (_) {}
            fail(new Error('The update download failed (HTTP ' + status + ').'));
            return;
          }
          const headerLength = Number(res.headers && res.headers['content-length']) || 0;
          const total = expectedSize > 0 ? expectedSize : headerLength;
          if (total > maxBytes || headerLength > maxBytes) {
            try { res.resume(); } catch (_) {}
            fail(new Error('The update file is too large.'));
            return;
          }
          if (expectedSize && headerLength && expectedSize !== headerLength) {
            res.destroy();
            fail(new Error('The update file size is not correct.'));
            return;
          }
          const partialPath = destPath + '.partial';
          removeIfExists(partialPath);
          let out;
          try {
            fs.mkdirSync(require('node:path').dirname(destPath), { recursive: true });
            out = fs.createWriteStream(partialPath);
          } catch (err) {
            fail(err);
            return;
          }
          let received = 0;
          let done = false;
          const stop = (err) => {
            if (done) return;
            done = true;
            try { res.destroy(); } catch (_) {}
            try { out.destroy(); } catch (_) {}
            removeIfExists(partialPath);
            fail(err);
          };
          res.on('data', (chunk) => {
            received += chunk.length;
            if (received > maxBytes) {
              stop(new Error('The update file is too large.'));
              return;
            }
            if (total && received > total) {
              stop(new Error('The update file size is not correct.'));
              return;
            }
            if (onProgress) {
              const percent = total > 0 ? Math.min(99, Math.floor((received / total) * 100)) : 0;
              try { onProgress({ received, total, percent }); } catch (_) {}
            }
          });
          res.on('error', (err) => stop(err || new Error('The update download failed.')));
          res.on('aborted', () => stop(new Error('The update download stopped early.')));
          out.on('error', (err) => stop(err || new Error('Could not save the update file.')));
          res.pipe(out);
          out.on('finish', async () => {
            if (done) return;
            done = true;
            try {
              if (received <= 0) throw new Error('The update file is empty.');
              if (expectedSize > 0 && received !== expectedSize) throw new Error('The update file size is not correct.');
              const actual = await sha256File(partialPath);
              if (settled) return removeIfExists(partialPath);
              if (actual !== expectedSha256) throw new Error('The update file failed its security check.');
              fs.renameSync(partialPath, destPath);
              if (settled) return;
              settled = true;
              if (onProgress) {
                try { onProgress({ received, total: received, percent: 100 }); } catch (_) {}
              }
              resolve({ path: destPath, bytes: received });
            } catch (err) {
              removeIfExists(partialPath);
              fail(err);
            }
          });
        });
      } catch (err) {
        fail(err);
        return;
      }
      activeReq = req;
      req.on('timeout', () => {
        try { req.destroy(); } catch (_) {}
        fail(new Error('The update download timed out.'));
      });
      req.on('error', (err) => fail(err || new Error('The update download failed.')));
    };

    if (!/^[0-9a-f]{64}$/.test(expectedSha256)) return fail(new Error('Missing or invalid update checksum.'));
    run(url, 5);
  });
}

// NSIS waits for the app to exit in update mode and restarts it after setup.
// Keep FreeFlow open on a launch error. Never use the installation directory
// as the child's working directory while setup replaces it.
function launchUpdateInstaller(installerPath, spawn = require('node:child_process').spawn) {
  return new Promise((resolve, reject) => {
    const child = spawn(installerPath, ['/S', '--updated', '--force-run'], {
      detached: true, stdio: 'ignore', windowsHide: true,
      cwd: require('node:path').dirname(installerPath),
    });
    child.once('error', reject);
    child.once('spawn', () => {
      child.unref();
      resolve();
    });
  });
}

function updateStateName(info) {
  const value = info || {};
  if (value.installing) return 'installing';
  if (value.downloading) return 'downloading';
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
  MAX_INSTALLER_BYTES,
  parseVersion,
  compareVersions,
  isNewerVersion,
  selectRelease,
  fetchJson,
  fetchLatestRelease,
  normalizeRelease,
  findInstallerAsset,
  isAllowedDownloadUrl,
  sha256File,
  downloadInstaller,
  launchUpdateInstaller,
  updateStateName,
};
