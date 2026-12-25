'use strict';

/*
 * Update-channel checks that do not need Electron or the network:
 *   node scripts/check-updater.js
 *
 * Covers version ordering (including pre-releases), Stable/Beta release
 * selection, release normalization and the public fetch call shape.
 */

const assert = require('node:assert');
const {
  compareVersions,
  isNewerVersion,
  selectRelease,
  fetchLatestRelease,
  normalizeRelease,
  updateStateName,
  RELEASES_URL,
} = require('../src/updater');

// Version ordering, including pre-release precedence.
assert.strictEqual(isNewerVersion('0.5.1', '0.5.0'), true);
assert.strictEqual(isNewerVersion('0.5.0', '0.5.0'), false);
assert.strictEqual(isNewerVersion('v0.6.0', '0.5.0'), true);
assert.strictEqual(isNewerVersion('0.6.0-beta.1', '0.5.0'), true);
assert.strictEqual(isNewerVersion('0.6.0', '0.6.0-beta.1'), true);
assert.strictEqual(isNewerVersion('0.6.0-rc.1', '0.6.0-beta.9'), true);
assert.strictEqual(isNewerVersion('0.6.0-beta.10', '0.6.0-beta.2'), true);
assert.strictEqual(isNewerVersion('0.6.0-beta.2', '0.6.0-beta.10'), false);
assert.strictEqual(isNewerVersion('0.6.0-beta.1', '0.6.0'), false);
assert.strictEqual(compareVersions('1.0.0-alpha', '1.0.0-alpha.1'), -1);
assert.strictEqual(compareVersions('1.0.0-alpha.1', '1.0.0-alpha.beta'), -1);

const releases = [
  { tag_name: 'v0.6.0-beta.2', prerelease: true, draft: false, html_url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v0.6.0-beta.2' },
  { tag_name: 'v0.6.0', prerelease: false, draft: false, html_url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v0.6.0' },
  { tag_name: 'v0.5.2', prerelease: false, draft: false, html_url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v0.5.2' },
  { tag_name: 'v0.7.0-beta.1', prerelease: true, draft: true, html_url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v0.7.0-beta.1' },
];
assert.strictEqual(selectRelease(releases, 'stable').tag_name, 'v0.6.0');
assert.strictEqual(selectRelease(releases, 'prerelease').tag_name, 'v0.6.0');
assert.strictEqual(selectRelease([releases[0], releases[3]], 'prerelease').draft, false);

const betaOnly = [
  { tag_name: 'v0.6.0-beta.2', prerelease: true, draft: false },
  { tag_name: 'v0.6.0-beta.10', prerelease: true, draft: false },
  { tag_name: 'v0.5.2', prerelease: false, draft: false },
];
assert.strictEqual(selectRelease(betaOnly, 'prerelease').tag_name, 'v0.6.0-beta.10');
assert.strictEqual(selectRelease(betaOnly, 'stable').tag_name, 'v0.5.2');
assert.strictEqual(selectRelease([{ tag_name: 'v0.6.0-beta.1', prerelease: true }], 'stable'), null);

// Beta user on a pre-release is told about the final release.
const betaInfo = normalizeRelease(releases[1], '0.6.0-beta.2', 'prerelease');
assert.strictEqual(betaInfo.available, true);
assert.strictEqual(betaInfo.latest, 'v0.6.0');
assert.strictEqual(betaInfo.channel, 'prerelease');
const currentInfo = normalizeRelease(releases[1], '0.6.0', 'stable');
assert.strictEqual(currentInfo.available, false);
assert.strictEqual(updateStateName(currentInfo), 'current');
assert.strictEqual(updateStateName(betaInfo), 'available');
assert.strictEqual(updateStateName({ status: 'idle', available: false }), 'idle');
assert.strictEqual(updateStateName({ status: 'error', available: false }), 'error');
const badUrl = normalizeRelease({ tag_name: 'v9.9.9', html_url: 'https://evil.example/file.exe' }, '0.5.0', 'stable');
assert.strictEqual(badUrl.url, 'https://github.com/xAaronEXE/FreeFlow/releases/latest');

(async () => {
  let requested = '';
  const fakeFetch = async (url) => {
    requested = url;
    return releases;
  };
  const stable = await fetchLatestRelease('stable', fakeFetch);
  assert.strictEqual(requested, RELEASES_URL);
  assert.strictEqual(stable.tag_name, 'v0.6.0');
  const beta = await fetchLatestRelease('prerelease', fakeFetch);
  assert.strictEqual(beta.tag_name, 'v0.6.0');
  await assert.rejects(() => fetchLatestRelease('stable', async () => [{ tag_name: 'v1.0.0-beta.1', prerelease: true }]), /No stable release/);
  await assert.rejects(() => fetchLatestRelease('stable', async () => ({ message: 'Bad' })), /Bad update response/);
  console.log('PASS updater: version ordering, stable/beta selection, normalization, fetch shape');
})().catch((err) => {
  console.error('FAIL updater:', err && err.message ? err.message : err);
  process.exit(1);
});
