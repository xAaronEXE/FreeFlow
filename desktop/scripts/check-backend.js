'use strict';

/*
 * Backend lifecycle checks that do not need Electron:
 *   node scripts/check-backend.js
 *
 * 1. A missing core path reports "fatal" instead of hanging silently.
 * 2. An invalid core file reports "fatal" instead of hanging silently.
 * 3. The Python dev core starts, answers status, and stops cleanly.
 */

const assert = require('node:assert');
const { buildHistoryCsv } = require('../src/history-csv');
const csv = buildHistoryCsv([{ app: '+app', text: '  =1+2' }, { text: 'Hi, Sam' }]);
assert.ok(csv.includes(",'+app,") && csv.includes(",'  =1+2\r\n"));
assert.ok(csv.includes('"Hi, Sam"'));
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { BackendClient } = require('../src/backend');

const desktopDir = path.resolve(__dirname, '..');
const projectRoot = path.resolve(desktopDir, '..');
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function makeClient(corePath) {
  if (corePath === undefined) delete process.env.FREEFLOW_CORE_EXE;
  else process.env.FREEFLOW_CORE_EXE = corePath;
  const events = [];
  const client = new BackendClient({
    projectRoot,
    resourcesPath: '',
    isPackaged: false,
    log: () => {},
  });
  client.on('event', (name, payload) => events.push({ type: 'event', name, payload }));
  client.on('fatal', (message) => events.push({ type: 'fatal', message }));
  client.on('exit', (info) => events.push({ type: 'exit', info }));
  return { client, events };
}

async function expectFatal(label, corePath) {
  const { client, events } = makeClient(corePath);
  client.start();
  await sleep(500);
  const fatal = events.find((e) => e.type === 'fatal');
  assert.ok(fatal, label + ': expected a fatal event, got ' + JSON.stringify(events));
  assert.strictEqual(client.proc, null, label + ': proc must be cleared after failure');
  await client.request('status').then(
    () => { throw new Error(label + ': request should reject when the core is down'); },
    () => {},
  );
  console.log('PASS', label, '->', fatal.message.split('\n')[0]);
}

async function expectDevCoreWorks() {
  const { client, events } = makeClient(undefined);
  const ready = new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('dev core did not become ready')), 15000);
    client.on('event', (name, payload) => {
      if (name === 'ready') {
        clearTimeout(timer);
        resolve(payload);
      }
    });
  });
  client.start();
  const payload = await ready;
  assert.strictEqual(payload.state, 'idle');
  const status = await client.request('status');
  assert.ok(status.config, 'status must return config');
  const exited = new Promise((resolve) => client.once('exit', resolve));
  client.stop();
  await Promise.race([exited, sleep(3000)]);
  assert.strictEqual(client.proc, null, 'stop must clear proc after the core exits');
  console.log('PASS dev core start -> status -> stop cleanly');
  void events;
}

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'freeflow-check-'));
  try {
    await expectFatal('missing core', path.join(tmp, 'does-not-exist.exe'));
    const bad = path.join(tmp, 'not-a-program.txt');
    fs.writeFileSync(bad, 'this is not an executable');
    await expectFatal('invalid core file', bad);
    await expectDevCoreWorks();
    console.log('All backend lifecycle checks passed.');
  } finally {
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (_) {}
  }
})().catch((err) => {
  console.error('FAIL', err && err.stack || err);
  process.exit(1);
});
