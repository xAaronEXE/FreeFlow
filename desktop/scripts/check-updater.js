'use strict';

/*
 * Update-channel checks that do not need Electron or the network:
 *   node scripts/check-updater.js
 *
 * Covers version ordering (including pre-releases), Stable/Beta release
 * selection, release normalization, installer asset selection, the download
 * and SHA-256 check, and the public fetch call shape.
 */

const assert = require('node:assert');
const crypto = require('node:crypto');
const { EventEmitter } = require('node:events');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { PassThrough } = require('node:stream');
const {
  compareVersions,
  isNewerVersion,
  selectRelease,
  fetchLatestRelease,
  normalizeRelease,
  isAllowedDownloadUrl,
  sha256File,
  downloadInstaller,
  launchUpdateInstaller,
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

// Installer asset selection: only the matching setup file of this repo is accepted.
const shaB = 'b'.repeat(64);
const downloadBase = 'https://github.com/xAaronEXE/FreeFlow/releases/download/v0.6.1/';
const releaseWithAsset = {
  tag_name: 'v0.6.1',
  draft: false,
  prerelease: false,
  html_url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v0.6.1',
  assets: [
    {
      name: 'FreeFlow-Setup-0.6.1.exe.blockmap',
      browser_download_url: downloadBase + 'FreeFlow-Setup-0.6.1.exe.blockmap',
      size: 219503,
      state: 'uploaded',
      digest: 'sha256:' + 'a'.repeat(64),
    },
    {
      name: 'FreeFlow-Setup-0.6.1.exe',
      browser_download_url: downloadBase + 'FreeFlow-Setup-0.6.1.exe',
      size: 208956908,
      state: 'uploaded',
      digest: 'sha256:' + shaB,
    },
  ],
};
const assetInfo = normalizeRelease(releaseWithAsset, '0.6.0', 'stable');
assert.strictEqual(assetInfo.available, true);
assert.strictEqual(assetInfo.installer_url, downloadBase + 'FreeFlow-Setup-0.6.1.exe');
assert.strictEqual(assetInfo.installer_name, 'FreeFlow-Setup-0.6.1.exe');
assert.strictEqual(assetInfo.installer_size, 208956908);
assert.strictEqual(assetInfo.installer_sha256, shaB);
assert.strictEqual(normalizeRelease(releaseWithAsset, '0.6.1', 'stable').installer_url, '');
assert.strictEqual(normalizeRelease({ tag_name: 'v0.6.1', html_url: 'https://github.com/xAaronEXE/FreeFlow/releases/tag/v0.6.1' }, '0.6.0').installer_url, '');
const wrongRepo = { ...releaseWithAsset, assets: [{ ...releaseWithAsset.assets[1], browser_download_url: 'https://github.com/someone/FreeFlow/releases/download/v0.6.1/FreeFlow-Setup-0.6.1.exe' }] };
assert.strictEqual(normalizeRelease(wrongRepo, '0.6.0').installer_url, '');
const wrongTag = { ...releaseWithAsset, assets: [{ ...releaseWithAsset.assets[1], browser_download_url: 'https://github.com/xAaronEXE/FreeFlow/releases/download/v0.6.0/FreeFlow-Setup-0.6.1.exe' }] };
assert.strictEqual(normalizeRelease(wrongTag, '0.6.0').installer_url, '');
const wrongName = { ...releaseWithAsset, assets: [{ ...releaseWithAsset.assets[1], name: 'FreeFlow-Setup-0.6.0.exe' }] };
assert.strictEqual(normalizeRelease(wrongName, '0.6.0').installer_url, '');
const notUploaded = { ...releaseWithAsset, assets: [{ ...releaseWithAsset.assets[1], state: 'starter' }] };
assert.strictEqual(normalizeRelease(notUploaded, '0.6.0').installer_url, '');
const badDigest = { ...releaseWithAsset, assets: [{ ...releaseWithAsset.assets[1], digest: 'md5:abc' }] };
assert.strictEqual(normalizeRelease(badDigest, '0.6.0').installer_url, '');
for (const size of [0, -1, 2.5, 500 * 1024 * 1024]) {
  const assets = [{ ...releaseWithAsset.assets[1], size }];
  assert.strictEqual(normalizeRelease({ ...releaseWithAsset, assets }, '0.6.0').installer_url, '');
}
assert.strictEqual(selectRelease([{ tag_name: 'v99.0.0-beta' }, { tag_name: 'build999' }]), null);
assert.strictEqual(isAllowedDownloadUrl('https://raw.githubusercontent.com/user/file'), false);
assert.strictEqual(updateStateName({ available: true, downloading: true }), 'downloading');
assert.strictEqual(updateStateName({ available: true, downloading: true, installing: true }), 'installing');

// Download link allowlist: this repo's release path and GitHub file hosts only.
assert.strictEqual(isAllowedDownloadUrl(downloadBase + 'FreeFlow-Setup-0.6.1.exe'), true);
assert.strictEqual(isAllowedDownloadUrl('http://github.com/xAaronEXE/FreeFlow/releases/download/v0.6.1/FreeFlow-Setup-0.6.1.exe'), false);
assert.strictEqual(isAllowedDownloadUrl('https://github.com/xAaronEXE/FreeFlow/releases/download/v0.6.1/FreeFlow-Setup-0.6.1.exe?x=1'), false);
assert.strictEqual(isAllowedDownloadUrl('https://github.com/xAaronEXE/FreeFlow/releases/download/v0.6.1/other.exe'), false);
assert.strictEqual(isAllowedDownloadUrl('https://evil.example/FreeFlow-Setup-0.6.1.exe'), false);
assert.strictEqual(isAllowedDownloadUrl('https://objects.githubusercontent.com/github-production-release-asset/1'), true);
assert.strictEqual(isAllowedDownloadUrl('https://release-assets.githubusercontent.com/x'), true);
assert.strictEqual(isAllowedDownloadUrl('https://githubusercontent.com.evil.example/x'), false);

// Fake https.get for download tests (redirect, progress, checksum, limits).
function fakeResponse(statusCode, headers, chunks) {
  const res = new PassThrough();
  res.statusCode = statusCode;
  res.headers = headers || {};
  process.nextTick(() => {
    for (const chunk of chunks || []) res.write(chunk);
    res.end();
  });
  return res;
}
function fakeRequest(handler) {
  const calls = [];
  const request = (url, options, cb) => {
    calls.push(url);
    const req = new EventEmitter();
    req.destroy = () => {};
    process.nextTick(() => {
      const res = handler(url, options, calls);
      if (res) cb(res);
    });
    return req;
  };
  request.calls = calls;
  return request;
}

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

  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ff-updater-test-'));
  try {
    const payload = Buffer.from('freeflow installer test bytes '.repeat(200));
    const payloadSha = crypto.createHash('sha256').update(payload).digest('hex');
    const dest = path.join(tmp, 'FreeFlow-Setup-0.6.1.exe');
    const installerUrl = downloadBase + 'FreeFlow-Setup-0.6.1.exe';
    const assetUrl = 'https://objects.githubusercontent.com/github-production-release-asset/1';
    const chunkSize = 512;
    const chunks = [];
    for (let i = 0; i < payload.length; i += chunkSize) chunks.push(payload.subarray(i, i + chunkSize));

    // Redirect from the release link to GitHub's file host, with progress and SHA-256 check.
    const progress = [];
    const redirectRequest = fakeRequest((url) => {
      if (url === installerUrl) return fakeResponse(302, { location: assetUrl }, []);
      if (url === assetUrl) return fakeResponse(200, { 'content-length': String(payload.length) }, chunks);
      return fakeResponse(404, {}, []);
    });
    const okDownload = await downloadInstaller(installerUrl, dest, {
      expectedSha256: payloadSha,
      expectedSize: payload.length,
      onProgress: (p) => progress.push(p.percent),
      request: redirectRequest,
    });
    assert.strictEqual(okDownload.bytes, payload.length);
    assert.deepStrictEqual(redirectRequest.calls, [installerUrl, assetUrl]);
    assert.strictEqual(await sha256File(dest), payloadSha);
    assert.ok(progress.length >= 2 && progress[progress.length - 1] === 100);
    assert.strictEqual(fs.existsSync(dest + '.partial'), false);

    assert.ok(progress.slice(0, -1).every(p => p < 100));
    const noHash = fakeRequest(() => { throw new Error('Unexpected request'); });
    await assert.rejects(downloadInstaller(installerUrl, dest, { request: noHash }), /checksum/);
    assert.deepStrictEqual(noHash.calls, []);

    const child = new EventEmitter();
    let detached = false;
    child.unref = () => { detached = true; };
    const launched = launchUpdateInstaller(dest, (file, args, opts) => {
      assert.strictEqual(file, dest);
      assert.deepStrictEqual(args, ['/S', '--updated', '--force-run']);
      assert.strictEqual(opts.cwd, tmp);
      assert.ok(opts.detached && opts.windowsHide);
      return child;
    });
    assert.strictEqual(detached, false);
    child.emit('spawn');
    await launched;
    assert.ok(detached);
    const blocked = new EventEmitter();
    const failed = launchUpdateInstaller(dest, () => blocked);
    blocked.emit('error', new Error('Cannot start setup'));
    await assert.rejects(failed, /Cannot start setup/);

    // Wrong SHA-256 is rejected and no installer is left behind.
    const badShaDest = path.join(tmp, 'bad-sha.exe');
    const shaRequest = fakeRequest(() => fakeResponse(200, { 'content-length': String(payload.length) }, chunks));
    await assert.rejects(() => downloadInstaller(installerUrl, badShaDest, {
      expectedSha256: '0'.repeat(64),
      request: shaRequest,
    }), /security check/);
    assert.strictEqual(fs.existsSync(badShaDest), false);
    assert.strictEqual(fs.existsSync(badShaDest + '.partial'), false);

    // Wrong size and oversize files are rejected.
    const sizeRequest = fakeRequest(() => fakeResponse(200, { 'content-length': String(payload.length) }, chunks));
    await assert.rejects(() => downloadInstaller(installerUrl, path.join(tmp, 'bad-size.exe'), {
      expectedSize: payload.length + 1,
      expectedSha256: payloadSha, request: sizeRequest,
    }), /size is not correct/);
    const bigRequest = fakeRequest(() => fakeResponse(200, {}, chunks));
    await assert.rejects(() => downloadInstaller(installerUrl, path.join(tmp, 'too-big.exe'), {
      maxBytes: 100,
      expectedSha256: payloadSha, request: bigRequest,
    }), /too large/);

    // Untrusted links and redirects never start a request.
    const untrustedRequest = fakeRequest(() => fakeResponse(200, {}, chunks));
    await assert.rejects(() => downloadInstaller('https://evil.example/FreeFlow-Setup-0.6.1.exe', path.join(tmp, 'evil.exe'), {
      expectedSha256: payloadSha, request: untrustedRequest,
    }), /not trusted/);
    assert.strictEqual(untrustedRequest.calls.length, 0);
    const badRedirectRequest = fakeRequest((url) => {
      if (url === installerUrl) return fakeResponse(302, { location: 'https://evil.example/payload.exe' }, []);
      return fakeResponse(200, {}, chunks);
    });
    await assert.rejects(() => downloadInstaller(installerUrl, path.join(tmp, 'bad-redirect.exe'), {
      expectedSha256: payloadSha, request: badRedirectRequest,
    }), /not trusted/);
    assert.deepStrictEqual(badRedirectRequest.calls, [installerUrl]);

    // HTTP errors are reported.
    const notFoundRequest = fakeRequest(() => fakeResponse(404, {}, []));
    await assert.rejects(() => downloadInstaller(installerUrl, path.join(tmp, 'missing.exe'), {
      expectedSha256: payloadSha, request: notFoundRequest,
    }), /HTTP 404/);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }

  console.log('PASS updater: version ordering, stable/beta selection, normalization, installer asset, download + SHA-256, fetch shape');
})().catch((err) => {
  console.error('FAIL updater:', err && err.message ? err.message : err);
  process.exit(1);
});
