#!/usr/bin/env node
// Installs the desktop shell's own dependencies (Electron, electron-builder) the first time, so
// `npm run desktop` and `npm run build:exe` work from the project root with no extra step.
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const dir = path.resolve(__dirname, '..');
const electronReady = fs.existsSync(path.join(dir, 'node_modules', 'electron', 'path.txt'));
const builderReady = fs.existsSync(path.join(dir, 'node_modules', 'electron-builder'));
const needBuilder = process.argv.includes('--builder');

if (electronReady && (!needBuilder || builderReady)) process.exit(0);

console.log('Installing desktop dependencies (one time, a few minutes)...');
const r = spawnSync('npm install --no-audit --no-fund', { cwd: dir, stdio: 'inherit', shell: true });
if (r.status !== 0) { console.error('\nInstall failed. Check your internet connection, then run: npm --prefix desktop install'); process.exit(r.status || 1); }
