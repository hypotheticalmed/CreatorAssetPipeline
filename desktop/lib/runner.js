'use strict';
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const ANSI = /\u001b\[[0-9;?]*[A-Za-z]/g;

function quoteArg(a, platform = process.platform) {
  const s = String(a);
  if (/^[\w@%+=:,./\\-]+$/.test(s)) return s;
  if (platform === 'win32') return '"' + s.replace(/"/g, '\\"') + '"';
  return "'" + s.replace(/'/g, "'\\''") + "'";
}

/** Minimal shell tokenizer: handles "double" and 'single' quotes, nothing fancier. */
function tokenize(str) {
  const out = [];
  let cur = '';
  let q = null;
  let has = false;
  for (const ch of str) {
    if (q) { if (ch === q) q = null; else cur += ch; continue; }
    if (ch === '"' || ch === "'") { q = ch; has = true; continue; }
    if (/\s/.test(ch)) { if (cur || has) { out.push(cur); cur = ''; has = false; } continue; }
    cur += ch; has = true;
  }
  if (cur || has) out.push(cur);
  return out;
}

function readPackageScripts(backendDir) {
  const p = path.join(backendDir, 'package.json');
  if (!fs.existsSync(p)) throw new Error(`No package.json found in ${backendDir}`);
  return JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '')).scripts || {};
}

function resolveBin(backendDir, name) {
  const dir = path.join(backendDir, 'node_modules', name);
  const pj = path.join(dir, 'package.json');
  if (!fs.existsSync(pj)) return null;
  const j = JSON.parse(fs.readFileSync(pj, 'utf8'));
  const bin = typeof j.bin === 'string' ? j.bin : j.bin && (j.bin[name] || Object.values(j.bin)[0]);
  return bin ? path.join(dir, bin) : null;
}

/**
 * Packaged apps have no npm. This turns "npm run <script>" into direct node invocations:
 *   "tsx src/generate.ts"  ->  <electron-as-node> node_modules/tsx/dist/cli.mjs src/generate.ts <args>
 * Supports "a && b", leading KEY=VAL env assignments, cross-env, npx, `node file.js`.
 */
function planEmbedded(backendDir, script, extraArgs = []) {
  const scripts = readPackageScripts(backendDir);
  if (!scripts[script]) throw new Error(`package.json has no script "${script}"`);
  const segments = scripts[script].split('&&').map((s) => s.trim()).filter(Boolean);
  return segments.map((seg, i) => {
    let tokens = tokenize(seg);
    const env = {};
    while (tokens.length && (/^[A-Za-z_][A-Za-z0-9_]*=/.test(tokens[0]) || tokens[0] === 'cross-env' || tokens[0] === 'npx')) {
      const t = tokens.shift();
      if (t.includes('=')) { const k = t.indexOf('='); env[t.slice(0, k)] = t.slice(k + 1); }
    }
    if (!tokens.length) throw new Error(`Script "${script}" is empty after parsing`);
    const head = tokens.shift();
    let file;
    if (head === 'node') {
      file = path.resolve(backendDir, tokens.shift());
    } else {
      file = resolveBin(backendDir, head);
      if (!file) throw new Error(`Cannot run "${head}" without npm (not found in node_modules). Set "runner": "npm" or bundle the dependency.`);
    }
    // The packaged app runs with cwd = writable workspace, but script files live in the bundled backend folder.
    // Resolve path-like arguments (tsx src/cli.ts) against the backend folder when they exist there.
    const fixed = tokens.map((t) => {
      const pathLike = /[\\/]/.test(t) || /\.(m?[jt]s|cjs|cts)$/.test(t);
      const abs = path.resolve(backendDir, t);
      return pathLike && !path.isAbsolute(t) && fs.existsSync(abs) ? abs : t;
    });
    const tsconfig = path.join(backendDir, 'tsconfig.json');
    if (fs.existsSync(tsconfig) && !env.TSX_TSCONFIG_PATH) env.TSX_TSCONFIG_PATH = tsconfig;
    const args = fixed.concat(i === segments.length - 1 ? extraArgs : []);
    return { file, args, env };
  });
}

function planNpm(script, extraArgs = [], platform = process.platform) {
  const tail = extraArgs.length ? ' -- ' + extraArgs.map((a) => quoteArg(a, platform)).join(' ') : '';
  return `npm run ${script}${tail}`;
}

/**
 * Starts a backend script. Returns { promise, cancel }.
 * mode: 'npm' | 'embedded'. onLine(line, stream) receives clean output lines (ANSI stripped, \r treated as newline).
 */
function runScript({ mode, backendDir, cwd, script, args = [], env = {}, onLine = () => {}, execPath = process.execPath, platform = process.platform, python = null }) {
  let current = null;
  let cancelled = false;

  const killTree = (child) => {
    if (!child || child.killed) return;
    if (platform === 'win32') spawn('taskkill', ['/pid', String(child.pid), '/T', '/F']);
    else child.kill('SIGTERM');
  };

  const stream = (child) => new Promise((resolve) => {
    const bufs = { out: '', err: '' };
    const flush = (key, s, final) => {
      bufs[key] += s;
      const parts = bufs[key].split(/\r\n|\n|\r/);
      bufs[key] = final ? '' : parts.pop();
      for (const p of final ? parts.concat(bufs[key] ? [bufs[key]] : []) : parts) {
        const line = p.replace(ANSI, '').trimEnd();
        if (line) onLine(line, key === 'out' ? 'stdout' : 'stderr');
      }
    };
    child.stdout.on('data', (d) => flush('out', d.toString('utf8'), false));
    child.stderr.on('data', (d) => flush('err', d.toString('utf8'), false));
    child.on('error', (e) => {
      const hint = e.code === 'ENOENT' && python ? ' Is Python installed? In a terminal run: py --version' : '';
      onLine(`Failed to start: ${e.message}.${hint}`, 'stderr'); resolve(1);
    });
    child.on('close', (code) => { flush('out', '', true); flush('err', '', true); resolve(code === null ? 1 : code); });
  });

  const childEnv = { ...process.env, ...env, NO_COLOR: '1', FORCE_COLOR: '0' };

  const promise = (async () => {
    if (mode === 'npm') {
      const cmd = planNpm(script, args, platform);
      onLine(`> ${cmd}`, 'info');
      current = spawn(cmd, { cwd, env: childEnv, shell: true, windowsHide: true });
      return stream(current);
    }
    if (mode === 'python') {
      const full = [...python.prefix, ...args];
      onLine(`> ${path.basename(python.file)} ${full.map((a) => quoteArg(a, platform)).join(' ')}`, 'info');
      current = spawn(python.file, full, {
        cwd, windowsHide: true,
        env: { ...childEnv, ...python.env, PYTHONUNBUFFERED: '1', PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' },
      });
      return stream(current);
    }
    const steps = planEmbedded(backendDir, script, args);
    for (const step of steps) {
      if (cancelled) return 130;
      onLine(`> ${path.basename(step.file)} ${step.args.map((a) => quoteArg(a, platform)).join(' ')}`, 'info');
      current = spawn(execPath, [step.file, ...step.args], {
        cwd, windowsHide: true,
        env: { ...childEnv, ...step.env, ELECTRON_RUN_AS_NODE: '1' },
      });
      const code = await stream(current);
      if (code !== 0) return code;
    }
    return 0;
  })();

  return { promise, cancel: () => { cancelled = true; killTree(current); } };
}

module.exports = { runScript, planEmbedded, planNpm, quoteArg, tokenize };
