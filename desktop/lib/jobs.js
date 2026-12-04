'use strict';
const fs = require('fs');
const path = require('path');
const { runScript } = require('./runner');
const { resolvePython } = require('./python');
const { ProgressTracker } = require('./progress');
const { scanShotFolder, stemOf } = require('./shotscan');
const { generatedSince } = require('./assets');
const { syncDir } = require('./sync');
const { writeTempKey, clearTempKey } = require('./keyfile');

function expandArgs(templates, ctx) {
  const out = [];
  for (const t of templates || []) {
    const v = t.replace(/\{(folder|file|assets|exports|workspace|output)\}/g, (_, k) => ctx[k] || '');
    if (v !== '') out.push(v);
  }
  return out;
}

/** 'copy' mode: for backends that read a fixed input folder instead of taking a path argument. */
function copyShots(folder, scan, dest) {
  fs.mkdirSync(dest, { recursive: true });
  for (const f of scan.shots) fs.copyFileSync(path.join(folder, f), path.join(dest, f));
}

class JobManager {
  constructor({ env, cfg, settings, emit, getOutputDir, getExtraEnv, getInputDir, getExportsDir }) {
    this.getExportsDir = getExportsDir || null;
    this.getInputDir = getInputDir || (() => null);
    this.getExtraEnv = getExtraEnv || (() => ({}));
    this.env = env; this.cfg = cfg; this.settings = settings; this.emit = emit;
    this.getOutputDir = getOutputDir || (() => path.join(env.workspace, cfg.assetsDir));
    this.active = null;
    this.lastSummary = null;
  }

  /** Env vars for every saved provider key. Falls back to the single Gemini key for older settings objects (tests). */
  keyEnv() {
    if (typeof this.settings.keyEnv === 'function') return this.settings.keyEnv();
    const k = this.settings.getApiKey();
    return k ? { [this.cfg.apiKeyEnvVar]: k } : {};
  }

  mode() {
    const m = this.cfg.runner;
    if (m === 'npm' || m === 'embedded' || m === 'python') return m;
    return this.env.packaged ? 'embedded' : 'npm';
  }

  busy() { return !!this.active; }

  start(kind, { folder, file, extraArgs, outDir, wpm, style, force, dialog, fx, audioKind, only, dryRun } = {}) {
    if (this.active) throw new Error('A job is already running');
    if (kind === 'ingest') return this.startIngest({ file, outDir, wpm, style, force, dialog, fx });
    if (kind === 'audioparse' || kind === 'audio') return this.startAudio(kind, { folder, force, dialog, fx, audioKind, only, dryRun });
    const scriptKey = { parse: 'parse', generate: 'generate', export: 'resolveExport', feedback: 'resolveFeedback', rasterize: 'rasterize' }[kind];
    if (!scriptKey) throw new Error('Unknown job: ' + kind);
    const python = this.mode() === 'python';
    // The engine needs the shot folder for export/feedback too; use the one chosen on the Settings & Generate screen.
    if (!folder && (kind === 'export' || kind === 'feedback')) folder = this.getInputDir() || undefined;
    if (python && !folder) throw new Error('Choose an input folder on the Settings & Generate screen first.');
    if (kind === 'rasterize' && !python) throw new Error('Making raster images needs the Python engine.');
    const script = python ? this.cfg.commands[scriptKey][0] : this.cfg.scripts[scriptKey];
    const backendAssets = path.join(this.env.workspace, this.cfg.assetsDir);
    const outputDir = this.getOutputDir();
    // Where the backend itself reads/writes assets: the chosen output folder if it honours it, else its own folder.
    const assetsDir = this.cfg.backendHonorsOutput ? outputDir : backendAssets;
    // per-project CAP_Processed folder when the app knows the project; the old shared workspace folder otherwise
    const exportsDir = (this.getExportsDir && this.getExportsDir()) || path.join(this.env.workspace, this.cfg.resolveExportDir);

    let scan = { count: 0, shots: [], skipped: [] };
    if (folder) {
      if (!fs.existsSync(folder) || !fs.statSync(folder).isDirectory()) throw new Error('Folder not found: ' + folder);
      scan = scanShotFolder(folder, this.cfg.shotFilePattern);
      if ((kind === 'generate' || kind === 'parse') && scan.count === 0) {
        throw new Error('No shot files (NNN_HH-MM-SS_name.txt) found in that folder');
      }
    }
    if (kind === 'feedback' && (!file || !fs.existsSync(file))) throw new Error('EDL file not found');

    const ctx = { folder, file, assets: assetsDir, exports: exportsDir, workspace: this.env.workspace, output: outputDir };
    let args = expandArgs(python ? this.cfg.commands[scriptKey] : this.cfg.args[scriptKey], ctx);
    if (python && (kind === 'generate' || kind === 'export' || kind === 'rasterize') && Array.isArray(extraArgs)) args = args.concat(extraArgs.map(String));
    const env = { CAP_BACKEND_DIR: this.env.backendDir, CAP_WORKSPACE: this.env.workspace, CAP_ASSETS_DIR: assetsDir, CAP_OUTPUT_DIR: outputDir, CAP_EXPORT_DIR: exportsDir };
    if (folder) env.CAP_INPUT_DIR = folder;
    Object.assign(env, this.getExtraEnv());
    if (this.cfg.inputMode === 'copy' && folder && (kind === 'generate' || kind === 'parse')) {
      const dest = path.join(this.env.workspace, this.cfg.inputCopyDir);
      copyShots(folder, scan, dest);
      args = [];
      env.CAP_INPUT_DIR = dest;
    }
    // Bring existing assets/scores from the output folder to where the backend looks, so it can skip finished shots.
    if (!this.cfg.backendHonorsOutput) { try { syncDir(outputDir, backendAssets); } catch (e) { /* non-fatal */ } }
    const key = this.settings.getApiKey();
    Object.assign(env, this.keyEnv());
    const wroteKeyFile = writeTempKey(this.env.workspace, this.env.backendDir, this.cfg, key);
    const cleanKey = () => { if (wroteKeyFile) clearTempKey(this.env.workspace, this.cfg); };

    const tracker = new ProgressTracker({
      stems: scan.shots.map(stemOf),
      errorPattern: this.cfg.progress.errorPattern,
      generatedPattern: this.cfg.progress.generatedPattern,
    });
    const startedAt = Date.now();
    const id = startedAt;
    const trackAssets = kind === 'generate';
    this.emit({ type: 'start', id, kind, script, mode: this.mode(), scanned: scan.count });
    this.emit({ type: 'progress', id, ...tracker.snapshot() });

    const push = () => this.emit({ type: 'progress', id, ...tracker.snapshot() });
    const poll = trackAssets
      ? setInterval(() => {
          let changed = false;
          for (const s of generatedSince(assetsDir, startedAt - 1000)) {
            if (!tracker.generated.has(s)) { tracker.markGenerated(s); changed = true; }
          }
          if (changed) push();
        }, 600)
      : null;

    const handle = runScript({
      mode: this.mode(), backendDir: this.env.backendDir, cwd: this.env.workspace, script, args, env,
      python: python ? resolvePython(this.env, this.cfg) : null,
      onLine: (line, stream) => {
        if (line.startsWith('CAP_SUMMARY ')) {          // machine-readable run summary: shown as a card, not in the log
          try { this.lastSummary = JSON.parse(line.slice(12)); this.emit({ type: 'summary', id, summary: this.lastSummary }); } catch (e) { /* ignore a malformed line */ }
          return;
        }
        if (line.startsWith('CAP_RASTER ')) {           // machine-readable rasterize result: shown as a toast/card, not in the log
          try { this.emit({ type: 'raster', id, result: JSON.parse(line.slice(11)) }); } catch (e) { /* ignore a malformed line */ }
          return;
        }
        tracker.feed(line);
        this.emit({ type: 'log', id, line, stream });
        push();
      },
    });
    this.active = { id, kind, cancel: handle.cancel };

    handle.promise.then((code) => {
      cleanKey();
      if (poll) clearInterval(poll);
      if (trackAssets) for (const s of generatedSince(assetsDir, startedAt - 1000)) tracker.markGenerated(s);
      tracker.finish(code);
      let copied = 0;
      if (!this.cfg.backendHonorsOutput) { try { copied = syncDir(backendAssets, outputDir); } catch (e) { this.emit({ type: 'log', id, line: 'Could not copy results to output folder: ' + e.message, stream: 'stderr' }); } }
      if (copied) this.emit({ type: 'log', id, line: `Copied ${copied} file(s) to ${outputDir}`, stream: 'info' });
      this.active = null;
      this.emit({ type: 'progress', id, ...tracker.snapshot() });
      this.emit({ type: 'end', id, kind, code, ok: code === 0, ms: Date.now() - startedAt, outputDir });
    }).catch((e) => {
      cleanKey();
      if (poll) clearInterval(poll);
      tracker.finish(1);
      this.active = null;
      this.emit({ type: 'log', id, line: 'Error: ' + e.message, stream: 'stderr' });
      this.emit({ type: 'progress', id, ...tracker.snapshot() });
      this.emit({ type: 'end', id, kind, code: 1, ok: false, ms: Date.now() - startedAt });
    });
    return { id, scanned: scan.count };
  }

  /** Script -> shot files. Runs `cap ingest`; the engine prints a CAP_INGEST line when done. */
  startIngest({ file, outDir, wpm, style, force, dialog, fx }) {
    if (this.mode() !== 'python') throw new Error('Turning a script into shots needs the Python engine.');
    if (!file || !fs.existsSync(file)) throw new Error('Script file not found');
    const args = ['ingest', file, '--wpm', String(Math.min(300, Math.max(60, parseInt(wpm, 10) || 150)))];
    if (outDir) args.push('--out', outDir);
    if (style && String(style).trim()) args.push('--style', String(style).trim());
    if (force) args.push('--force');
    if (dialog) args.push('--dialog');
    if (fx) args.push('--fx');
    const env = { CAP_WORKSPACE: this.env.workspace, CAP_BACKEND_DIR: this.env.backendDir, ...this.getExtraEnv() };
    const key = this.settings.getApiKey();
    Object.assign(env, this.keyEnv());
    const wroteKeyFile = writeTempKey(this.env.workspace, this.env.backendDir, this.cfg, key);
    const startedAt = Date.now();
    const id = startedAt;
    this.emit({ type: 'start', id, kind: 'ingest', script: 'ingest', mode: 'python', scanned: 0 });
    const handle = runScript({
      mode: 'python', backendDir: this.env.backendDir, cwd: this.env.workspace, script: null, args, env,
      python: resolvePython(this.env, this.cfg),
      onLine: (line, stream) => {
        if (line.startsWith('CAP_INGEST ')) { try { this.emit({ type: 'ingest', id, info: JSON.parse(line.slice(11)) }); } catch (e) { /* ignore */ } return; }
        this.emit({ type: 'log', id, line, stream });
      },
    });
    this.active = { id, kind: 'ingest', cancel: handle.cancel };
    const finish = (code, msg) => {
      if (wroteKeyFile) clearTempKey(this.env.workspace, this.cfg);
      this.active = null;
      if (msg) this.emit({ type: 'log', id, line: msg, stream: 'stderr' });
      this.emit({ type: 'end', id, kind: 'ingest', code, ok: code === 0, ms: Date.now() - startedAt });
    };
    handle.promise.then((code) => finish(code)).catch((e) => finish(1, 'Error: ' + e.message));
    return { id, scanned: 0 };
  }

  /** Dialog / sound-effect jobs. 'audioparse' writes the text files; 'audio' sends them to ElevenLabs (only[] = the stems to remake). */
  startAudio(kind, { folder, force, dialog, fx, audioKind, only, dryRun }) {
    if (this.mode() !== 'python') throw new Error('Audio needs the Python engine.');
    if (!folder || !fs.existsSync(folder)) throw new Error('Choose a script or project folder first.');
    const args = kind === 'audioparse' ? ['audio-parse', folder] : ['audio', folder, '--kind', audioKind === 'fx' ? 'fx' : 'dialog'];
    if (kind === 'audioparse') { if (dialog) args.push('--dialog'); if (fx) args.push('--fx'); if (force) args.push('--force'); }
    else {
      const ok = (Array.isArray(only) ? only : []).map(String).filter((x) => /^[\w.\- ]{1,160}$/.test(x) && !x.includes(','));
      if (ok.length) args.push('--only', ok.join(','));
      if (dryRun) args.push('--dry-run');
    }
    const env = { CAP_WORKSPACE: this.env.workspace, CAP_BACKEND_DIR: this.env.backendDir, ...this.getExtraEnv() };
    Object.assign(env, this.keyEnv());
    const startedAt = Date.now();
    const id = startedAt;
    this.emit({ type: 'start', id, kind, script: kind, mode: 'python', scanned: 0 });
    const handle = runScript({
      mode: 'python', backendDir: this.env.backendDir, cwd: this.env.workspace, script: null, args, env,
      python: resolvePython(this.env, this.cfg),
      onLine: (line, stream) => {
        for (const [tag, type, key] of [['CAP_AUDIOPARSE ', 'audioparse', 'info'], ['CAP_AUDIO ', 'audio', 'result']]) {
          if (line.startsWith(tag)) { try { this.emit({ type, id, [key]: JSON.parse(line.slice(tag.length)) }); } catch (e) { /* ignore */ } return; }
        }
        this.emit({ type: 'log', id, line, stream });
      },
    });
    this.active = { id, kind, cancel: handle.cancel };
    const finish = (code, msg) => {
      this.active = null;
      if (msg) this.emit({ type: 'log', id, line: msg, stream: 'stderr' });
      this.emit({ type: 'end', id, kind, code, ok: code === 0, ms: Date.now() - startedAt });
    };
    handle.promise.then((code) => finish(code)).catch((e) => finish(1, 'Error: ' + e.message));
    return { id, scanned: 0 };
  }

  /** One-off engine call that is not a job (e.g. `models --json`). Resolves { code, lines } (stdout lines only). */
  callEngine(args, extra = {}, timeoutMs = 90000) {
    if (this.mode() !== 'python') return Promise.reject(new Error('The model picker needs the Python engine.'));
    const env = { CAP_WORKSPACE: this.env.workspace, ...this.keyEnv(), ...extra };
    const lines = [];
    const h = runScript({
      mode: 'python', backendDir: this.env.backendDir, cwd: this.env.workspace, script: null, args, env,
      python: resolvePython(this.env, this.cfg),
      onLine: (line, stream) => { if (stream === 'stdout') lines.push(line); else if (stream === 'stderr' && /Failed to start/.test(line)) lines.push(line); },
    });
    const timer = setTimeout(() => h.cancel(), timeoutMs);
    return h.promise.then((code) => { clearTimeout(timer); return { code, lines }; });
  }

  cancel() { if (this.active) this.active.cancel(); }
}

module.exports = { JobManager, expandArgs };
