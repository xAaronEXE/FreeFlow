'use strict';

/* Build the Python speech engine into dist-core/freeflow-core with PyInstaller. */

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const desktopDir = path.resolve(__dirname, '..');
const projectRoot = path.resolve(desktopDir, '..');
const isWindows = process.platform === 'win32';
const pyinstaller = isWindows
  ? path.join(projectRoot, '.venv', 'Scripts', 'pyinstaller.exe')
  : path.join(projectRoot, '.venv', 'bin', 'pyinstaller');

if (!fs.existsSync(pyinstaller)) {
  console.error('PyInstaller was not found at ' + pyinstaller);
  console.error('Install it in the FreeFlow Python environment first:');
  console.error(isWindows ? '  .venv\\Scripts\\python.exe -m pip install pyinstaller' : '  .venv/bin/python -m pip install pyinstaller');
  process.exit(1);
}

const args = [
  '--noconfirm',
  '--clean',
  '--distpath', path.join(projectRoot, 'dist-core'),
  '--workpath', path.join(projectRoot, 'build-core'),
  path.join(projectRoot, 'packaging', 'freeflow-core.spec'),
];

console.log('Building speech engine with PyInstaller...');
const result = spawnSync(pyinstaller, args, { cwd: projectRoot, stdio: 'inherit' });
if (result.error) {
  console.error('Could not start PyInstaller: ' + result.error.message);
  process.exit(1);
}
if (result.status !== 0) {
  console.error('PyInstaller failed with exit code ' + result.status);
  process.exit(result.status || 1);
}
const exe = path.join(projectRoot, 'dist-core', 'freeflow-core', isWindows ? 'freeflow-core.exe' : 'freeflow-core');
if (!fs.existsSync(exe)) {
  console.error('Expected engine binary was not created: ' + exe);
  process.exit(1);
}
console.log('Speech engine built: ' + exe);
