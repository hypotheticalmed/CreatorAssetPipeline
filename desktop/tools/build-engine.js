#!/usr/bin/env node
/**
 * Builds the Python engine into a single desktop/engine/cap(.exe) with PyInstaller, so the installed app
 * needs no Python on the user's PC. Run automatically by `npm run build:exe`.
 */
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const root = path.resolve(__dirname, '..', '..');
const py = process.platform === 'win32' ? 'py' : 'python3';
const run = (args, label) => {
  console.log(`\n> ${py} ${args.join(' ')}`);
  const r = spawnSync(py, args, { cwd: root, stdio: 'inherit' });
  if (r.status !== 0) { console.error(`\n${label} failed. Is Python 3.10+ installed and on PATH? Try: ${py} --version`); process.exit(r.status || 1); }
};

fs.rmSync(path.join(root, 'desktop', 'engine'), { recursive: true, force: true });
// Install what the engine needs. If pip refuses (some Linux Pythons block system-wide installs), carry on when PyInstaller is already available.
const inst = spawnSync(py, ['-m', 'pip', 'install', '--quiet', '-r', 'requirements.txt', 'pyinstaller'], { cwd: root, stdio: 'inherit' });
if (inst.status !== 0) {
  const have = spawnSync(py, ['-m', 'PyInstaller', '--version'], { cwd: root, encoding: 'utf8' });
  if (have.status !== 0) { console.error(`\nInstalling engine packages failed and PyInstaller is not available. Try: ${py} -m pip install -r requirements.txt pyinstaller  (or use a virtual environment)`); process.exit(1); }
  console.warn('\nNote: pip could not install packages, continuing with the PyInstaller that is already installed.');
}
run(['-m', 'PyInstaller', '--onefile', '--noconfirm', '--name', 'cap', '--paths', 'src', '--collect-all', 'google.genai',
     '--distpath', path.join('desktop', 'engine'), '--workpath', path.join('build', 'pyi'), '--specpath', path.join('build', 'pyi'), 'run_cap.py'], 'Building the engine');
const exe = path.join(root, 'desktop', 'engine', process.platform === 'win32' ? 'cap.exe' : 'cap');
if (!fs.existsSync(exe)) { console.error('Engine build produced no executable.'); process.exit(1); }
const t = spawnSync(exe, ['version'], { encoding: 'utf8' });
console.log('\n' + (t.stdout || '').trim());
if (t.status !== 0) { console.error('The built engine failed to start:\n' + (t.stderr || '')); process.exit(1); }
console.log('Engine built: ' + exe);
