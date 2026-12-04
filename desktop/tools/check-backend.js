#!/usr/bin/env node
/**
 * Checks that the dashboard matches the engine in this project. Run from the project root:
 *   node desktop/tools/check-backend.js [project-root] [--engine python|npm]
 * Prints PASS / WARN / FAIL lines and the exact fix for each problem.
 */
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const { loadAdapterConfig } = require('../lib/defaults');
const { planEmbedded } = require('../lib/runner');
const { findFirstExisting } = require('../lib/paths');

function pythonCommand(cfg) {
  return (cfg.python && cfg.python.command) || (process.platform === 'win32' ? 'py' : 'python3');
}

function check(root, engineOverride) {
  const cfg = loadAdapterConfig(root, engineOverride);
  const out = [];
  const add = (level, msg, fix) => out.push({ level, msg, fix });
  add('PASS', `engine profile: ${cfg.engine}`);

  if (cfg.engine === 'python') {
    const init = path.join(root, 'src', 'cap', '__init__.py');
    if (!fs.existsSync(init)) add('FAIL', `Python engine not found (expected ${path.join('src', 'cap', '__init__.py')}).`, 'run this from the project folder that contains src\\cap, or set "engine": "npm" if your backend is an npm project');
    else {
      add('PASS', 'Python engine source found (src/cap)');
      const r = spawnSync(pythonCommand(cfg), ['-m', 'cap', 'version'], { cwd: root, env: { ...process.env, PYTHONPATH: path.join(root, 'src') }, encoding: 'utf8' });
      if (r.status === 0) add('PASS', (r.stdout || '').split('\n')[0].trim());
      else add('FAIL', `could not run "${pythonCommand(cfg)} -m cap version": ${(r.stderr || (r.error && r.error.message) || '').trim().split('\n').pop()}`, 'install Python 3.10+ from python.org (tick "Add python.exe to PATH") and run: py -m pip install -r requirements.txt');
    }
    for (const k of ['parse', 'generate', 'resolveExport', 'resolveFeedback']) {
      add(cfg.commands && cfg.commands[k] ? 'PASS' : 'FAIL', `command mapping for ${k}: ${cfg.commands && cfg.commands[k] ? cfg.commands[k].join(' ') : 'missing'}`);
    }
    add(fs.existsSync(path.join(root, 'requirements.txt')) ? 'PASS' : 'WARN', 'requirements.txt');
  } else {
    const pj = path.join(root, 'package.json');
    if (!fs.existsSync(pj)) { add('FAIL', `No package.json in ${root}. Run this from your backend project root.`); return out; }
    const scripts = JSON.parse(fs.readFileSync(pj, 'utf8').replace(/^\uFEFF/, '')).scripts || {};
    for (const [key, name] of Object.entries(cfg.scripts)) {
      if (!scripts[name]) {
        const near = Object.keys(scripts).filter((s) => s.toLowerCase().includes(key.toLowerCase().replace('resolve', '').slice(0, 5)));
        add('FAIL', `package.json has no script "${name}" (needed for ${key}).`, `set "scripts": { "${key}": "<your script name>" }${near.length ? `  (similar: ${near.join(', ')})` : ''}`);
      } else {
        add('PASS', `script "${name}" found:  ${scripts[name]}`);
        try { planEmbedded(root, name, []); add('PASS', `  "${name}" can run inside the packaged exe (no npm needed)`); }
        catch (e) { add('WARN', `  "${name}" cannot be unpacked for the exe: ${e.message}`, 'install that tool as a dependency, or set "runner": "npm" for development only'); }
      }
    }
    const nm = path.join(root, 'node_modules');
    add(fs.existsSync(nm) ? 'PASS' : 'WARN', fs.existsSync(nm) ? 'node_modules present (will be bundled into the exe)' : 'node_modules missing: run npm install in the project root before build:exe', fs.existsSync(nm) ? undefined : 'npm install');
  }

  for (const [name, cands] of Object.entries(cfg.configFiles)) {
    const f = findFirstExisting(root, cands);
    if (f) add('PASS', `${name}.json found at ${path.relative(root, f)}`);
    else add('WARN', `${name}.json not found (looked in: ${cands.join(', ')}). The Settings screen creates it on first save.`);
  }
  for (const f of ['config/config.json', '.env']) if (fs.existsSync(path.join(root, f))) add('PASS', `${f} exists locally and is excluded from the exe bundle`);
  return out;
}

if (require.main === module) {
  const argv = process.argv.slice(2);
  const ei = argv.indexOf('--engine');
  const engine = ei >= 0 ? argv.splice(ei, 2)[1] : undefined;
  const root = path.resolve(argv[0] || path.join(__dirname, '..', '..'));
  const res = check(root, engine);
  for (const r of res) console.log(`${r.level.padEnd(4)} ${r.msg}${r.fix ? `\n     fix: ${r.fix}` : ''}`);
  const fails = res.filter((r) => r.level === 'FAIL').length;
  console.log(fails ? `\n${fails} problem(s) to fix.` : '\nLooks compatible.');
  process.exit(fails ? 1 : 0);
}
module.exports = { check };
