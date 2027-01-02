'use strict';

const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { EventEmitter } = require('node:events');

/**
 * BackendClient owns the Python speech engine child process.
 *
 * Protocol (one JSON object per line):
 *   -> {"id": 1, "cmd": "status", "args": {}}
 *   <- {"id": 1, "ok": true, "result": {}}
 *   <- {"event": "state", "payload": {}}
 */
class BackendClient extends EventEmitter {
  constructor(options) {
    super();
    this.options = options;
    this.proc = null;
    this.buffer = '';
    this.pending = new Map();
    this.nextId = 1;
    this.stopping = false;
    this.restartTimer = null;
    this.restartTimes = [];
    this.launchLabel = '';
  }

  resolveLaunch() {
    if (process.env.FREEFLOW_CORE_EXE) {
      const exe = path.resolve(process.env.FREEFLOW_CORE_EXE);
      if (!fs.existsSync(exe)) {
        throw new Error('Speech engine not found: ' + exe);
      }
      return { command: exe, args: [], cwd: path.dirname(exe), label: exe };
    }
    const isWindows = process.platform === 'win32';
    const binary = isWindows ? 'freeflow-core.exe' : 'freeflow-core';
    if (this.options.isPackaged) {
      const exe = path.join(this.options.resourcesPath, 'core', binary);
      if (!fs.existsSync(exe)) {
        throw new Error('The bundled speech engine is missing: ' + exe);
      }
      return { command: exe, args: [], cwd: path.dirname(exe), label: 'core/' + binary };
    }
    const py = path.join(this.options.projectRoot, '.venv', isWindows ? 'Scripts' : 'bin', isWindows ? 'python.exe' : 'python');
    if (!fs.existsSync(py)) {
      throw new Error('Python environment not found at ' + py + '. Run install.cmd (Windows) or ./install.sh (Linux/macOS) first.');
    }
    return {
      command: py,
      args: ['-m', 'freeflow.bridge'],
      cwd: this.options.projectRoot,
      label: 'python -m freeflow.bridge',
    };
  }

  start() {
    if (this.proc) return;
    this.stopping = false;
    let launch;
    try {
      launch = this.resolveLaunch();
    } catch (err) {
      this.emit('fatal', err.message);
      return;
    }
    this.launchLabel = launch.label;
    this.buffer = '';
    this.emit('spawned', launch.label);

    const env = {
      ...process.env,
      PYTHONIOENCODING: 'utf-8',
      PYTHONUNBUFFERED: '1',
      PYTHONUTF8: '1',
    };
    let proc;
    try {
      proc = spawn(launch.command, launch.args, {
        cwd: launch.cwd,
        env,
        stdio: ['pipe', 'pipe', 'pipe'],
        windowsHide: true,
      });
    } catch (err) {
      this.emit('fatal', 'Could not start the speech engine: ' + err.message);
      return;
    }
    this.proc = proc;

    proc.stdout.setEncoding('utf8');
    proc.stdout.on('data', (chunk) => this._onStdout(chunk));
    proc.stderr.setEncoding('utf8');
    proc.stderr.on('data', (chunk) => {
      const text = String(chunk).trim();
      if (text) this.options.log('[core] ' + text);
    });
    proc.on('error', (err) => {
      this.options.log('[backend] process error: ' + err.message);
      if (this.proc !== proc) return;
      this.proc = null;
      this._rejectPending('The speech engine could not start.');
      this.emit('fatal', 'Could not start the speech engine: ' + err.message);
    });
    proc.on('exit', (code, signal) => this._onExit(proc, code, signal));
    proc.on('close', (code, signal) => this._onExit(proc, code, signal));
    proc.stdin.on('error', () => {});
  }

  _onStdout(chunk) {
    this.buffer += chunk;
    let index;
    while ((index = this.buffer.indexOf('\n')) >= 0) {
      const line = this.buffer.slice(0, index).trim();
      this.buffer = this.buffer.slice(index + 1);
      if (!line) continue;
      let message;
      try {
        message = JSON.parse(line);
      } catch (err) {
        this.options.log('[backend] non-JSON output: ' + line.slice(0, 500));
        continue;
      }
      if (message && typeof message === 'object' && 'event' in message) {
        this.emit('event', message.event, message.payload || {});
      } else if (message && 'id' in message) {
        const waiter = this.pending.get(message.id);
        if (!waiter) continue;
        this.pending.delete(message.id);
        clearTimeout(waiter.timer);
        if (message.ok) waiter.resolve(message.result || {});
        else waiter.reject(new Error(message.error || 'The speech engine rejected the request.'));
      }
    }
  }

  _onExit(proc, code, signal) {
    if (this.proc !== proc) return;
    this.proc = null;
    this._rejectPending('The speech engine stopped.');
    this.emit('exit', { code, signal });
    if (this.stopping) return;
    const now = Date.now();
    this.restartTimes = this.restartTimes.filter((t) => now - t < 60000);
    if (this.restartTimes.length >= 4) {
      this.emit('fatal', 'The speech engine keeps stopping. Restart FreeFlow or check the log.');
      return;
    }
    this.restartTimes.push(now);
    this.emit('restarting', 800);
    this.restartTimer = setTimeout(() => {
      this.restartTimer = null;
      if (!this.stopping) this.start();
    }, 800);
  }

  _rejectPending(message) {
    for (const [, waiter] of this.pending) {
      clearTimeout(waiter.timer);
      waiter.reject(new Error(message));
    }
    this.pending.clear();
  }

  _write(message) {
    if (!this.proc || !this.proc.stdin || !this.proc.stdin.writable) {
      throw new Error('The speech engine is not running.');
    }
    this.proc.stdin.write(JSON.stringify(message) + '\n');
  }

  request(cmd, args = {}, timeoutMs = 20000) {
    return new Promise((resolve, reject) => {
      if (!this.proc) {
        reject(new Error('The speech engine is not running.'));
        return;
      }
      const id = this.nextId++;
      const timer = setTimeout(() => {
        if (this.pending.delete(id)) reject(new Error('The speech engine did not answer: ' + cmd));
      }, timeoutMs);
      if (timer.unref) timer.unref();
      this.pending.set(id, { resolve, reject, timer });
      try {
        this._write({ id, cmd, args });
      } catch (err) {
        this.pending.delete(id);
        clearTimeout(timer);
        reject(err);
      }
    });
  }

  restart() {
    if (this.restartTimer) {
      clearTimeout(this.restartTimer);
      this.restartTimer = null;
    }
    this.restartTimes = [];
    const proc = this.proc;
    if (proc) {
      try {
        this._write({ id: this.nextId++, cmd: 'shutdown', args: {} });
      } catch (_) {}
      try {
        proc.stdin.end();
      } catch (_) {}
      this.proc = null;
      this._rejectPending('The speech engine is restarting.');
      try {
        proc.kill();
      } catch (_) {}
    }
    this.stopping = false;
    this.start();
  }

  stop() {
    if (this.stopping) return;
    this.stopping = true;
    if (this.restartTimer) {
      clearTimeout(this.restartTimer);
      this.restartTimer = null;
    }
    this._rejectPending('FreeFlow is closing.');
    const proc = this.proc;
    if (!proc) return;
    try {
      proc.stdin.write(JSON.stringify({ id: this.nextId++, cmd: 'shutdown', args: {} }) + '\n');
      proc.stdin.end();
    } catch (_) {}
    // Keep this.proc set until the process exits so the exit event still fires.
    const killTimer = setTimeout(() => {
      try {
        if (this.proc === proc) proc.kill();
      } catch (_) {}
    }, 700);
    proc.once('exit', () => clearTimeout(killTimer));
  }
}

module.exports = { BackendClient };
