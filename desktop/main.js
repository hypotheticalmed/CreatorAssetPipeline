'use strict';
const { app, BrowserWindow, ipcMain, dialog, shell, safeStorage, Menu, clipboard } = require('electron');
const { pathToFileURL } = require('url');
const os = require('os');
const fs = require('fs');
const path = require('path');

if (process.env.CAP_USER_DATA) app.setPath('userData', path.resolve(process.env.CAP_USER_DATA));
if (process.env.CAP_NO_SANDBOX) app.commandLine.appendSwitch('no-sandbox');

const { resolveEnvironment, ensureWorkspace } = require('./lib/paths');
const { loadAdapterConfig } = require('./lib/defaults');
const { Settings, PROVIDERS } = require('./lib/secrets');
const { JobManager } = require('./lib/jobs');
const { scanShotFolder } = require('./lib/shotscan');
const { scanAssets, setRating } = require('./lib/assets');
const { computeAnalytics } = require('./lib/analytics');
const { readConfig, writeConfig } = require('./lib/configfiles');
const { buildTimeline } = require('./lib/timeline');
const { syncDir } = require('./lib/sync');
const { brandInfo, brandEnv, setBrand } = require('./lib/brand');
const { clearTempKey } = require('./lib/keyfile');
const { buildReport } = require('./lib/diagnostics');
const { listShots, SCRIPT_EXT } = require('./lib/shotlist');
const { buildMedia, makeRenderer } = require('./lib/svgpng');
const { installTitles, titlesDir } = require('./lib/titles');
const { resolveProject, processedOf, rootOf } = require('./lib/project');
const { loadContributors } = require('./lib/contributors');

let win = null;
let env, cfg, settings, jobs, assetsDir, exportsDir;

// The folder the app shows, rates and analyses. Defaults to the backend's own assets folder.
const outputDir = () => settings.get('outputDir', null) || assetsDir;
const inputDir = () => settings.get('inputDir', null);
// Resolve files, notes and spreadsheets go to <project>/CAP_Processed, never to one shared folder.
const projectExportsDir = () => (inputDir() ? processedOf(inputDir()) : null);
const exportsNow = () => projectExportsDir() || exportsDir;
const EXTERNAL_OK = () => new Set([cfg.about && cfg.about.url, cfg.keyHelpUrl, ...loadContributors(__dirname).contributors.flatMap((c) => c.links.map((l) => l.url))].filter(Boolean));
// GitHub address comes from desktop.config.json "links.github". Until the owner fills it in, it is PLACEHOLDER-FOR-GITHUB.
const githubBase = () => { const g = String((cfg.links && cfg.links.github) || '').trim().replace(/\/+$/, ''); return /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+$/i.test(g) ? g : null; };
const githubUrl = (kind) => {
  const b = githubBase();
  if (!b) throw new Error('The GitHub address is not set yet (links.github in desktop.config.json).');
  return { repo: b, issues: b + '/issues/new', license: b + '/blob/main/LICENSE', releases: b + '/releases' }[kind] || b;
};
const imageModelSel = () => settings.get('imageModel', 'auto') || 'auto';

// 'auto' (default) lets the engine pick; anything else is passed to it as CAP_TEXT_MODEL.
const selectedModel = () => settings.get('textModel', 'auto') || 'auto';
// Provider choices (text vs image), model names and image quality: saved in settings, passed to the engine as env vars.
const PROV_DEFAULTS = { provider: 'gemini', imageProvider: 'gemini', anthropicModel: 'claude-sonnet-5-5', openaiTextModel: 'gpt-4.1-mini', openaiImageModel: 'auto', imageQuality: 'medium', imageCostUsd: '' };
const provSettings = () => Object.fromEntries(Object.entries(PROV_DEFAULTS).map(([k, d]) => [k, settings.get('prov_' + k, d)]));
function providerEnv() {
  const p = provSettings(), e = { CAP_PROVIDER: p.provider, CAP_IMAGE_PROVIDER: p.imageProvider, CAP_ANTHROPIC_MODEL: p.anthropicModel, CAP_OPENAI_TEXT_MODEL: p.openaiTextModel, CAP_OPENAI_IMAGE_MODEL: p.openaiImageModel, CAP_IMAGE_QUALITY: p.imageQuality };
  if (String(p.imageCostUsd).trim() !== '') e.CAP_IMAGE_COST_USD = String(p.imageCostUsd).trim();
  return e;
}
const modelEnv = () => ({ ...providerEnv(), ...(selectedModel() === 'auto' ? {} : { CAP_TEXT_MODEL: selectedModel() }), ...(imageModelSel() === 'auto' ? {} : { CAP_IMAGE_MODEL: imageModelSel() }) });
// ---- which shots to rasterize (chosen in Gallery / Timeline, remembered per project) ----
const STEM_OK = /^[\w.\- ]{1,160}$/;
const rasterKey = () => 'raster:' + (inputDir() ? rootOf(inputDir()) : '');
const rasterSel = () => (settings.get(rasterKey(), []) || []).filter((x) => STEM_OK.test(x));
const shotsDirNow = () => { const i = inputDir(); if (!i) return null; const m = path.join(rootOf(i), 'CAP_Media'); return fs.existsSync(m) ? m : i; };
function writeRasterSelection(stems) {
  const dir = processedOf(inputDir());
  fs.mkdirSync(dir, { recursive: true });
  const f = path.join(dir, 'raster_selection.txt');
  fs.writeFileSync(f, '# Shots CAP will rasterize (one per line). The dashboard rewrites this file; the engine reads it.\n' + stems.join('\n') + '\n', 'utf8');
  return f;
}
function retiredModels() {
  try { return JSON.parse(fs.readFileSync(path.join(env.workspace, 'config', 'model_cache.json'), 'utf8')).gone || []; } catch (e) { return []; }
}
function lastWorkedModel() {
  try { return JSON.parse(fs.readFileSync(path.join(env.workspace, 'config', 'model_cache.json'), 'utf8')).chosen_text || null; } catch (e) { return null; }
}

function setup() {
  env = resolveEnvironment(app);
  cfg = loadAdapterConfig(env.workspace);
  ensureWorkspace(env, cfg);
  cfg = loadAdapterConfig(env.workspace);
  assetsDir = path.join(env.workspace, cfg.assetsDir);
  exportsDir = path.join(env.workspace, cfg.resolveExportDir);
  settings = new Settings(app.getPath('userData'), safeStorage);
  clearTempKey(env.workspace, cfg); // a crash mid-job must never leave a key on disk
  jobs = new JobManager({ env, cfg, settings, emit: (ev) => win && !win.isDestroyed() && win.webContents.send('job:event', ev), getOutputDir: outputDir, getExtraEnv: () => ({ ...brandEnv(brandInfo(env.workspace, cfg, settings), cfg), CAP_IMAGE_GENERATION: settings.get('imagesEnabled', false) ? '1' : '0', CAP_GENERATE_EVERY_SHOT: settings.get('everyShot', true) ? '1' : '0', CAP_STRETCH_AUDIO: settings.get('stretchToAudio', false) ? '1' : '0', ...modelEnv() }), getInputDir: inputDir, getExportsDir: projectExportsDir });
}

function handle(channel, fn) {
  ipcMain.handle(channel, async (_e, ...args) => {
    try { return { ok: true, data: await fn(...args) }; }
    catch (err) { return { ok: false, error: err && err.message ? err.message : String(err) }; }
  });
}

function registerIpc() {
  handle('app:info', () => ({
    version: require('./package.json').version, // app.getVersion() reports Electron's own version when launched by path
    packaged: env.packaged,
    workspace: env.workspace,
    backendDir: env.backendDir,
    assetsDir,
    exportsDir: exportsNow(),
    outputDir: outputDir(),
    inputDir: inputDir(),
    outputLinked: settings.get('outputLinked', true),
    runner: jobs.mode(),
    about: cfg.about,
    contributors: loadContributors(__dirname),
    keyHelpUrl: cfg.keyHelpUrl,
    githubSet: !!githubBase(),
    links: { github: (cfg.links && cfg.links.github) || '' },
    key: settings.keyStatus(),
    keys: settings.allKeyStatus(),
    prov: provSettings(),
    engine: cfg.engine,
    scripts: cfg.scripts || Object.fromEntries(Object.entries(cfg.commands || {}).map(([k, v]) => [k, v[0]])),
  }));

  handle('dialog:folder', async () => {
    const r = await dialog.showOpenDialog(win, { title: 'Choose shotlist folder', properties: ['openDirectory'] });
    return r.canceled ? null : r.filePaths[0];
  });
  handle('dialog:edl', async () => {
    fs.mkdirSync(exportsNow(), { recursive: true });
    const r = await dialog.showOpenDialog(win, {
      title: 'Choose Resolve EDL export',
      defaultPath: exportsNow(),
      properties: ['openFile'],
      filters: [{ name: 'EDL / timeline exports', extensions: ['edl', 'xml', 'fcpxml', 'drt'] }, { name: 'All files', extensions: ['*'] }],
    });
    return r.canceled ? null : r.filePaths[0];
  });

  const CUE_RE = /^\s*\[\s*(AT|PAUSE|CHAPTER|SCENE|VOICE|PACE|FX|MUSIC|AMBIENCE|CARD|LOWER-THIRD|BAR|HIGHLIGHT|TIP|CAPTION|CALLOUT|BROLL|TRANSITION|STYLE|REPEAT|NOTE|TODO|SOURCE|DISCLAIMER|COUNTDOWN)\b[^\]]*\]\s*\S?/im;
  // Accepts a dropped path. A folder is used as-is; a file means "use its folder".
  handle('shots:inspect', (p) => {
    if (!p || !fs.existsSync(p)) throw new Error('That path no longer exists');
    const isDir = fs.statSync(p).isDirectory();
    const ext = path.extname(p).toLowerCase();
    // A single file that is not itself a shot file (NNN_HH-MM-SS_name.txt) is a script to turn into shots.
    if (!isDir && SCRIPT_EXT.includes(ext) && !new RegExp(cfg.shotFilePattern, 'i').test(path.basename(p))) {
      const base = path.basename(p, ext);
      let cue = false;
      if (['.md', '.txt'].includes(ext)) { try { cue = CUE_RE.test(fs.readFileSync(p, 'utf8').slice(0, 400000)); } catch (e) { /* unreadable: treated as a plain script */ } }
      return { kind: 'script', file: p, name: path.basename(p), ext, cue, defaultOut: path.join(path.dirname(p), base + '_CAP'), ...settingsScript() };
    }
    const folder = isDir ? p : path.dirname(p);
    // Everything lives in <folder>/CAP_Media (shots, assets) and <folder>/CAP_Processed (Resolve files, notes). An older folder is copied in.
    const proj = resolveProject(folder, cfg.shotFilePattern);
    const shotsIn = proj.hasMedia ? proj.media : folder;
    return { ...scanShotFolder(shotsIn, cfg.shotFilePattern), fromFile: !isDir, root: proj.root, migrated: proj.migrated };
  });

  // ---- script -> shot list ----
  const DEFAULT_STYLE = 'clean documentary style with natural lighting, steady handheld or tripod framing, and a warm, inviting tone';
  function settingsScript() { return { style: settings.get('scriptStyle', DEFAULT_STYLE), wpm: settings.get('scriptWpm', 150) }; }
  handle('script:opts', (o) => {
    if (o) {
      if (typeof o.style === 'string') settings.set('scriptStyle', o.style.slice(0, 600));
      if (o.wpm) settings.set('scriptWpm', Math.min(300, Math.max(60, parseInt(o.wpm, 10) || 150)));
    }
    return settingsScript();
  });
  handle('script:pick', async () => {
    const r = await dialog.showOpenDialog(win, { title: 'Choose your script', properties: ['openFile'], filters: [{ name: 'Scripts', extensions: ['txt', 'md', 'docx', 'pdf'] }, { name: 'All files', extensions: ['*'] }] });
    return r.canceled ? null : r.filePaths[0];
  });
  // ---- Script Studio (v1.0.78): cue scripts, table view, 3-column import ----
  const studioKnown = new Set();
  const studioTmp = () => { const d = path.join(app.getPath('temp'), 'cap-studio'); fs.mkdirSync(d, { recursive: true }); return d; };
  const lastLine = (lines, tag) => { const ln = [...lines].reverse().find((l) => l.startsWith(tag + ' ')); return ln ? JSON.parse(ln.slice(tag.length + 1)) : null; };
  handle('studio:preview', async (text, wpm) => {
    const f = path.join(studioTmp(), 'preview.md');
    fs.writeFileSync(f, String(text || '').slice(0, 2000000), 'utf8');
    const { lines } = await jobs.callEngine(['cues-preview', f, '--wpm', String(Math.min(300, Math.max(60, parseInt(wpm, 10) || 150)))], {}, 30000);
    return lastLine(lines, 'CAP_CUES') || { rows: [], warnings: ['The preview returned nothing.'], cueCounts: {}, words: 0, shots: 0 };
  });
  handle('studio:open', async () => {
    const r = await dialog.showOpenDialog(win, { title: 'Open a script', properties: ['openFile'], filters: [{ name: 'Scripts', extensions: ['md', 'txt'] }] });
    if (r.canceled) return null;
    const f = r.filePaths[0];
    if (fs.statSync(f).size > 4 * 1024 * 1024) throw new Error('That file is too large for the Studio (4 MB limit).');
    studioKnown.add(f);
    return { path: f, name: path.basename(f), text: fs.readFileSync(f, 'utf8').replace(/^\uFEFF/, '') };
  });
  handle('studio:import', async () => {
    const r = await dialog.showOpenDialog(win, { title: 'Import a 3-column script (Timecode | Dialog | Cue cards)', properties: ['openFile'], filters: [{ name: '3-column scripts', extensions: ['docx', 'pdf', 'txt'] }] });
    if (r.canceled) return null;
    const out = path.join(studioTmp(), 'import.md');
    try { fs.unlinkSync(out); } catch (e) { /* none */ }
    const { lines } = await jobs.callEngine(['cues-import', r.filePaths[0], '--out', out], {}, 120000);
    const info = lastLine(lines, 'CAP_CUEIMPORT');
    if (!info || !fs.existsSync(out)) throw new Error((lines.slice(-2).join(' ') || 'Nothing could be imported.').slice(0, 300));
    return { ...info, name: path.basename(r.filePaths[0]), text: fs.readFileSync(out, 'utf8') };
  });
  handle('studio:save', async (text, file, saveAs) => {
    let target = file && studioKnown.has(file) && !saveAs ? file : null;
    if (!target) {
      const r = await dialog.showSaveDialog(win, { title: 'Save script', defaultPath: file ? path.basename(file) : 'my_script.md', filters: [{ name: 'Script', extensions: ['md', 'txt'] }] });
      if (r.canceled || !r.filePath) return null;
      target = r.filePath;
    }
    fs.writeFileSync(target, String(text || ''), 'utf8');
    studioKnown.add(target);
    return { path: target, name: path.basename(target) };
  });
  const bundled = (name) => [path.join(env.backendDir, name), path.join(env.workspace, name)].find((f) => fs.existsSync(f));
  handle('studio:sample', () => { const f = bundled('sample_cue_script.md'); if (!f) throw new Error('The demo script is not in this install.'); return fs.readFileSync(f, 'utf8'); });
  // The private explainer pack lives in <project>/explainer (git-ignored, never bundled), so it only exists on the author's machine.
  const explainerDir = () => path.join(env.backendDir, 'explainer');
  handle('ui:get', () => ({ recording: !!settings.get('uiRecording', false), creator: !!settings.get('uiCreator', false), explainer: fs.existsSync(explainerDir()) }));
  handle('ui:set', (p) => { if (p && p.recording !== undefined) settings.set('uiRecording', !!p.recording); if (p && p.creator !== undefined) settings.set('uiCreator', !!p.creator); return { recording: !!settings.get('uiRecording', false), creator: !!settings.get('uiCreator', false), explainer: fs.existsSync(explainerDir()) }; });
  handle('studio:explainer', () => {
    if (!settings.get('uiCreator', false)) throw new Error('Turn on Creator tools in Settings first.');
    const d = explainerDir();
    if (!fs.existsSync(d)) return [];
    return fs.readdirSync(d).filter((n) => /^[\w. -]+\.(md|txt)$/i.test(n)).sort().slice(0, 20).map((n) => ({ name: n, text: fs.readFileSync(path.join(d, n), 'utf8').slice(0, 400000) }));
  });
  handle('shotlist:get', () => ({ ...listShots(inputDir(), cfg.shotFilePattern), inputDir: inputDir() }));
  handle('shotlist:open', async () => { if (!inputDir()) throw new Error('No shot folder chosen yet'); const e = await shell.openPath(inputDir()); if (e) throw new Error(e); });

  // ---- Resolve-ready PNGs (Resolve cannot import .svg into the Media Pool or an Edit timeline) ----
  const mediaDir = () => path.join(outputDir(), 'resolve_media');
  async function buildResolveMedia() {
    const r = await makeRenderer(BrowserWindow);
    try { return await buildMedia({ srcDir: outputDir(), destDir: mediaDir(), render: r.render }); } finally { r.close(); }
  }
  handle('png:build', async () => buildResolveMedia());
  handle('titles:install', async () => {
    // Make sure every text-style SVG has its .setting (older runs did not), then copy them into Resolve's Titles folder.
    let made = 0;
    try { const r = await jobs.callEngine(['settings', outputDir()]); const ln = r.lines.find((l) => l.startsWith('CAP_SETTINGS ')); if (ln) made = JSON.parse(ln.slice(13)).made.length; } catch (e) { /* engine unavailable: install what already exists */ }
    const proj = inputDir() ? path.basename(rootOf(inputDir())) : '';
    return { ...installTitles(outputDir(), { projectName: proj }), made, project: proj };
  });
  handle('titles:show', async (file) => { shell.showItemInFolder(path.resolve(outputDir(), path.basename(file).replace(/\.svg$/i, '.setting'))); });
  handle('titles:folder', () => titlesDir());
  // Opens CAP's own folder inside Resolve's Titles folder (where only the finished project's folder should be deleted).
  handle('titles:open', async () => {
    const root = titlesDir(), cap = path.join(root, 'CAP');
    const target = fs.existsSync(cap) ? cap : fs.existsSync(root) ? root : null;
    if (!target) throw new Error('No Resolve Titles folder found yet. Press Install Titles Into Resolve first (and open Resolve once).');
    const err = await shell.openPath(target);
    if (err) throw new Error(err);
    return { path: target, isCap: target === cap };
  });
  handle('media:open', async () => { fs.mkdirSync(mediaDir(), { recursive: true }); const e = await shell.openPath(mediaDir()); if (e) throw new Error(e); });

  handle('job:start', async (kind, opts) => {
    opts = opts || {};
    if (kind === 'export') {
      // Convert SVG placeholders to PNG first, then let the engine write timeline.xml/.edl that point at them.
      const media = await buildResolveMedia();
      const res = jobs.start(kind, { ...opts, extraArgs: ['--media-dir', mediaDir(), '--captions-ai'] });
      return { ...res, media };
    }
    return jobs.start(kind, opts);
  });
  handle('job:cancel', () => jobs.cancel());
  handle('job:busy', () => jobs.busy());

  handle('assets:list', () => ({ assetsDir: outputDir(), assets: scanAssets(outputDir()) }));
  handle('assets:rate', (stem, rating) => setRating(outputDir(), stem, rating));
  handle('assets:show', (file) => {
    shell.showItemInFolder(path.resolve(outputDir(), path.basename(file)));
  });
  handle('analytics:get', () => computeAnalytics(scanAssets(outputDir())));

  // ---- fresh start: forget the project and the page settings, keep keys, provider/model choices and the voice list. Files on disk are never touched. ----
  const RESET_KEYS = new Set(['inputDir', 'outputDir', 'outputLinked', 'scriptStyle', 'scriptWpm', 'brandEnabled', 'brandSeries', 'imagesEnabled', 'everyShot', 'stretchToAudio']);
  handle('app:reset', () => {
    if (jobs.active) throw new Error('A job is still running. Cancel it or wait for it to finish, then reset.');
    settings.forget((k) => RESET_KEYS.has(k) || k.startsWith('raster:'));
    setTimeout(() => { if (win && !win.isDestroyed()) win.webContents.reload(); }, 60);   // from here, not location.reload(): will-navigate is blocked on purpose
    return { ok: true };
  });

  // ---- input / output folders -------------------------------------------------------------
  handle('input:set', (folder, linked) => {
    if (!folder || !fs.existsSync(folder) || !fs.statSync(folder).isDirectory()) throw new Error('Folder not found');
    settings.set('inputDir', folder);
    if (linked !== undefined) settings.set('outputLinked', !!linked);
    if (settings.get('outputLinked', true)) settings.set('outputDir', folder);
    return { inputDir: folder, outputDir: outputDir(), outputLinked: settings.get('outputLinked', true) };
  });
  handle('output:set', (folder, linked) => {
    if (!folder) throw new Error('No folder given');
    fs.mkdirSync(folder, { recursive: true });
    try { fs.accessSync(folder, fs.constants.W_OK); } catch (e) { throw new Error('That folder is not writable. Choose another output folder.'); }
    settings.set('outputDir', folder);
    if (linked !== undefined) settings.set('outputLinked', !!linked);
    return { outputDir: folder, outputLinked: settings.get('outputLinked', true) };
  });
  handle('output:link', (linked) => {
    settings.set('outputLinked', !!linked);
    if (linked && inputDir()) settings.set('outputDir', inputDir());
    return { outputDir: outputDir(), outputLinked: !!linked };
  });
  handle('dialog:output', async () => {
    const r = await dialog.showOpenDialog(win, { title: 'Choose output folder for assets', properties: ['openDirectory', 'createDirectory'], defaultPath: outputDir() });
    return r.canceled ? null : r.filePaths[0];
  });
  handle('timeline:build', () => buildTimeline(inputDir(), outputDir()));
  handle('link:open', async (url) => {
    if (!EXTERNAL_OK().has(url)) throw new Error('Link not allowed');
    await shell.openExternal(url);
  });

  handle('config:read', (name) => readConfig(env.workspace, cfg, name));
  handle('config:write', (name, data) => ({ path: writeConfig(env.workspace, cfg, name, data) }));

  handle('folder:openAssets', async () => { const d = outputDir(); fs.mkdirSync(d, { recursive: true }); const e = await shell.openPath(d); if (e) throw new Error(e); return d; });
  handle('folder:openExports', async () => { const d = exportsNow(); fs.mkdirSync(d, { recursive: true }); const e = await shell.openPath(d); if (e) throw new Error(e); return d; });

  handle('gen:get', () => ({ images: !!settings.get('imagesEnabled', false), everyShot: !!settings.get('everyShot', true), stretch: !!settings.get('stretchToAudio', false) }));
  handle('gen:set', (patch) => { if (patch && patch.images !== undefined) settings.set('imagesEnabled', !!patch.images); if (patch && patch.everyShot !== undefined) settings.set('everyShot', !!patch.everyShot); if (patch && patch.stretch !== undefined) settings.set('stretchToAudio', !!patch.stretch); return { images: !!settings.get('imagesEnabled', false), everyShot: !!settings.get('everyShot', true), stretch: !!settings.get('stretchToAudio', false) }; });
  handle('brand:get', () => brandInfo(env.workspace, cfg, settings));
  handle('brand:set', (patch) => setBrand(env.workspace, cfg, settings, patch || {}));

  handle('models:get', () => ({ selectedImage: imageModelSel(), selected: selectedModel(), lastWorked: lastWorkedModel(), retired: retiredModels().includes(selectedModel()), supported: jobs.mode() === 'python' }));
  handle('models:set', (name) => {
    const n = String(name || '').trim();
    if (n !== 'auto' && !/^[A-Za-z0-9._-]{3,80}$/.test(n)) throw new Error('That is not a valid model name');
    settings.set('textModel', n);
    return { selected: n, lastWorked: lastWorkedModel() };
  });
  // Asks the engine (and so Google) which models this key can use. opts: { refresh, probe }
  handle('models:list', async (opts = {}) => {
    const args = ['models', '--json'];
    if (opts.refresh) args.push('--refresh');
    if (opts.probe) args.push('--probe');
    const { code, lines } = await jobs.callEngine(args);
    const json = [...lines].reverse().find((l) => l.startsWith('{'));
    if (!json) throw new Error(lines.join(' ').slice(0, 200) || `The engine returned nothing (exit ${code}). Is Python installed?`);
    const out = JSON.parse(json);
    return { ...out, selected: selectedModel(), selectedImage: imageModelSel(), lastWorked: lastWorkedModel() };
  });
  handle('models:setImage', (name) => {
    const n = String(name || '').trim();
    if (n !== 'auto' && !/^[A-Za-z0-9._-]{3,80}$/.test(n)) throw new Error('That is not a valid model name');
    settings.set('imageModel', n);
    return { selectedImage: n };
  });

  // ---- what the next run would do (no API calls, no cost) ----
  handle('estimate:get', async () => {
    const folder = inputDir();
    if (!folder) return null;
    const { lines } = await jobs.callEngine(['estimate', folder, '--out', outputDir()], jobs.getExtraEnv(), 40000);
    const json = [...lines].reverse().find((l) => l.startsWith('{'));
    return json ? JSON.parse(json) : null;
  });

  // ---- regenerate one asset (re-runs just that shot, replacing its file) ----
  handle('asset:regenerate', (stem) => {
    if (!/^[\w.\- ]{1,120}$/.test(String(stem || ''))) throw new Error('Bad asset name');
    const folder = inputDir();
    if (!folder) throw new Error('Choose the input folder on the Settings & Generate screen first (the shot file is needed).');
    return jobs.start('generate', { folder, extraArgs: ['--only', String(stem), '--force'] });
  });

  // ---- open an SVG in the default browser (a small wrapper page, so it renders instead of opening an editor) ----
  handle('asset:preview', async (file) => {
    const full = path.resolve(outputDir(), path.basename(String(file || '')));
    if (!fs.existsSync(full)) throw new Error('That file is no longer in the output folder.');
    const esc = (x) => String(x).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    const html = `<!doctype html><meta charset="utf-8"><title>${esc(path.basename(full))}</title><body style="margin:0;background:#1b1e24;display:flex;min-height:100vh;align-items:center;justify-content:center"><img src="${esc(pathToFileURL(full).href)}" style="max-width:96vw;max-height:96vh;background:#fff"></body>`;
    const tmp = path.join(app.getPath('temp'), 'cap-preview-' + path.basename(full).replace(/[^\w.-]/g, '_') + '.html');
    fs.writeFileSync(tmp, html, 'utf8');
    const e = await shell.openPath(tmp);
    if (e) throw new Error(e);
    return true;
  });

  // ---- GitHub links (issues / license / repo) ----
  handle('github:open', async (kind) => { await shell.openExternal(githubUrl(kind)); });

  // ---- Copy diagnostics: version, settings summary, engine check and last log; key and paths removed ----
  handle('diag:copy', async (payload = {}) => {
    let doctor = '';
    try {
      const r = await jobs.callEngine(['doctor'], {}, 40000);
      doctor = r.lines.join('\n');
    } catch (e) { doctor = '(engine check unavailable: ' + e.message + ')'; }
    const text = buildReport({
      version: require('./package.json').version, runner: jobs.mode(), packaged: env.packaged,
      settings: { imagesEnabled: !!settings.get('imagesEnabled', false), everyShot: !!settings.get('everyShot', true), textModel: selectedModel(), imageModel: imageModelSel(), keySaved: !!(settings.keyStatus() || {}).set, lastWorkedModel: lastWorkedModel() || '-' },
      doctor, log: String(payload.log || '').slice(-30000), summary: payload.summary || null, note: String(payload.note || '').slice(0, 300),
      redactWith: { secrets: settings.allKeys(), paths: [[inputDir() || '', '<input folder>'], [outputDir() || '', '<output folder>'], [env.workspace, '<workspace>'], [env.backendDir, '<app>']] },
    });
    clipboard.writeText(text);
    return { chars: text.length };
  });

  const provOf = (p) => { const n = String(p || 'gemini'); if (!PROVIDERS.includes(n)) throw new Error('Unknown provider'); return n; };
  handle('key:status', (p) => settings.keyStatus(provOf(p)));
  handle('key:set', async (k, p) => { await settings.setApiKeyAsync(k, provOf(p)); return settings.keyStatus(provOf(p)); });
  handle('key:clear', (p) => { settings.clearApiKey(provOf(p)); return settings.keyStatus(provOf(p)); });
  // Validates a key against the provider's model-list endpoint (no tokens spent). The key goes only to that provider.
  const KEY_TESTS = {
    gemini: { label: 'Google', url: 'https://generativelanguage.googleapis.com/v1beta/models?pageSize=1', headers: (k) => ({ 'x-goog-api-key': k }) },
    openai: { label: 'OpenAI', url: 'https://api.openai.com/v1/models', headers: (k) => ({ Authorization: 'Bearer ' + k }) },
    elevenlabs: { label: 'ElevenLabs', url: 'https://api.elevenlabs.io/v2/voices?page_size=1', headers: (k) => ({ 'xi-api-key': k }) },
    anthropic: { label: 'Anthropic', url: 'https://api.anthropic.com/v1/models?limit=1', headers: (k) => ({ 'x-api-key': k, 'anthropic-version': '2023-06-01' }) },
  };
  handle('key:test', async (candidate, p) => {
    const prov = provOf(p), t = KEY_TESTS[prov];
    const key = (candidate && String(candidate).trim()) || settings.getApiKey(prov);
    if (!key) throw new Error('No key to test. Paste your key first.');
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 15000);
    try {
      const res = await fetch(t.url, { headers: t.headers(key), signal: ctrl.signal });
      if (res.ok) return { valid: true, message: `Key accepted by ${t.label}.` };
      if (res.status === 400 || res.status === 401 || res.status === 403) return { valid: false, message: `${t.label} rejected this key. Check that you copied the whole key.` };
      if (res.status === 429) return { valid: true, message: 'Key looks valid but you are rate-limited right now.' };
      return { valid: false, message: `Unexpected response from ${t.label} (HTTP ${res.status}).` };
    } catch (e) {
      throw new Error(e.name === 'AbortError' ? `Timed out reaching ${t.label}. Check your internet connection.` : `Could not reach ${t.label}: ` + e.message);
    } finally { clearTimeout(timer); }
  });

  // ---- providers: who writes text, who makes raster images ----
  handle('prov:get', () => ({ ...provSettings(), keys: settings.allKeyStatus(), canImage: ['gemini', 'openai'] }));
  handle('prov:set', (patch = {}) => {
    const checks = {
      provider: (v) => ['gemini', 'anthropic', 'openai'].includes(v),
      imageProvider: (v) => ['gemini', 'openai'].includes(v),
      anthropicModel: (v) => /^[A-Za-z0-9._:-]{3,80}$/.test(v),
      openaiTextModel: (v) => /^[A-Za-z0-9._:-]{3,80}$/.test(v),
      openaiImageModel: (v) => v === 'auto' || /^[A-Za-z0-9._:-]{3,80}$/.test(v),
      imageQuality: (v) => ['low', 'medium', 'high'].includes(v),
      imageCostUsd: (v) => v === '' || (Number.isFinite(Number(v)) && Number(v) >= 0 && Number(v) < 100),
    };
    for (const [k, v] of Object.entries(patch)) {
      if (!checks[k]) continue;
      const val = typeof v === 'string' ? v.trim() : v;
      if (!checks[k](val)) throw new Error('That value is not valid for ' + k);
      settings.set('prov_' + k, val);
    }
    return { ...provSettings(), keys: settings.allKeyStatus() };
  });
  handle('prov:price', async () => {
    const { lines } = await jobs.callEngine(['price'], jobs.getExtraEnv(), 30000);
    const json = [...lines].reverse().find((l) => l.startsWith('{'));
    return json ? JSON.parse(json) : null;
  });
  handle('prov:models', async (provider) => {
    const prov = provOf(provider);
    const { lines } = await jobs.callEngine(['models', '--json', '--provider', prov], jobs.getExtraEnv(), 40000);
    const json = [...lines].reverse().find((l) => l.startsWith('{'));
    if (!json) throw new Error('Could not list models. Is the key saved?');
    return JSON.parse(json);
  });

  // ---- pre-flight for audio: credits left (needs the key's User permission), and the waveform bytes ----
  handle('audio:credits', async () => {
    if (!settings.getApiKey('elevenlabs')) return null;
    try {
      const { lines } = await jobs.callEngine(['credits'], {}, 30000);
      const ln = [...lines].reverse().find((l) => l.startsWith('CAP_CREDITS '));
      return ln ? JSON.parse(ln.slice(12)) : { remaining: null, reason: 'Could not read the account.' };
    } catch (e) { return { remaining: null, reason: String(e.message || e).slice(0, 160) }; }
  });
  handle('audio:bytes', (kind, stem) => {
    const dir = audioDir(AUDIO_KIND(kind));
    if (!dir || !STEM_OK.test(stem)) throw new Error('No such clip.');
    const f = path.join(dir, stem + '.mp3');
    const st = fs.statSync(f);
    if (st.size > 40 * 1024 * 1024) throw new Error('Clip too large to draw.');
    return fs.readFileSync(f);
  });

  // ---- backup / restore of settings (never the keys) ----
  const BACKUP_KEYS = ['inputDir', 'outputDir', 'outputLinked', 'scriptStyle', 'scriptWpm', 'brandEnabled', 'brandSeries', 'imagesEnabled', 'everyShot', 'stretchToAudio', 'textModel', 'imageModel', 'elevenDefaultVoice'];
  const backupKeyOk = (k) => BACKUP_KEYS.includes(k) || /^prov_[A-Za-z]{1,24}$/.test(k) || /^raster:.{0,400}$/.test(k);
  const backupValOk = (v) => v === null || ['string', 'boolean', 'number'].includes(typeof v) && String(v).length < 700 || (Array.isArray(v) && v.length < 5000 && v.every((x) => typeof x === 'string' && x.length < 200));
  const PROJECT_FILES = ['audio_voices.json', 'audio_context.txt'];
  handle('backup:save', async () => {
    const data = { format: 'cap-settings-backup', appVersion: app.getVersion(), at: new Date().toISOString(), settings: {}, project: {} };
    for (const k of Object.keys(settings.data)) if (backupKeyOk(k) && backupValOk(settings.data[k])) data.settings[k] = settings.data[k];
    if (inputDir()) for (const f of PROJECT_FILES) { try { data.project[f] = fs.readFileSync(path.join(processedOf(inputDir()), f), 'utf8'); } catch (e) { /* not made yet */ } }
    const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-');
    const r = await dialog.showSaveDialog(win, { title: 'Save a backup of your CAP settings', defaultPath: path.join(app.getPath('documents'), `cap-settings-backup-${stamp}.json`), filters: [{ name: 'CAP settings backup', extensions: ['json'] }] });
    if (r.canceled || !r.filePath) return null;
    fs.writeFileSync(r.filePath, JSON.stringify(data, null, 2), 'utf8');
    return { file: r.filePath, settings: Object.keys(data.settings).length, projectFiles: Object.keys(data.project).length };
  });
  handle('backup:restore', async () => {
    if (jobs.active) throw new Error('A job is running. Wait for it to finish, then restore.');
    const r = await dialog.showOpenDialog(win, { title: 'Choose a CAP settings backup', properties: ['openFile'], filters: [{ name: 'CAP settings backup', extensions: ['json'] }] });
    if (r.canceled || !r.filePaths[0]) return null;
    let data;
    try { data = JSON.parse(fs.readFileSync(r.filePaths[0], 'utf8')); } catch (e) { throw new Error('That file is not a readable CAP backup.'); }
    if (!data || data.format !== 'cap-settings-backup' || typeof data.settings !== 'object') throw new Error('That file is not a CAP settings backup.');
    let n = 0, skipped = 0;
    for (const [k, v] of Object.entries(data.settings)) {
      if (!backupKeyOk(k) || !backupValOk(v) || /^apiKey/.test(k)) { skipped++; continue; }
      if (k === 'inputDir' && !(typeof v === 'string' && fs.existsSync(v))) { skipped++; continue; }
      if (k === 'outputDir' && typeof v === 'string' && v) { try { fs.mkdirSync(v, { recursive: true }); } catch (e) { skipped++; continue; } }
      settings.set(k, v); n++;
    }
    let files = 0;
    if (inputDir() && data.project && typeof data.project === 'object') {
      for (const f of PROJECT_FILES) {
        const t = data.project[f];
        if (typeof t !== 'string' || t.length > 200000) continue;
        if (f === 'audio_voices.json') { try { const m = JSON.parse(t); if (!m || typeof m !== 'object' || Object.values(m).some((x) => !VOICE_OK.test(String(x)))) continue; } catch (e) { continue; } }
        try { fs.mkdirSync(processedOf(inputDir()), { recursive: true }); fs.writeFileSync(path.join(processedOf(inputDir()), f), t, 'utf8'); files++; } catch (e) { /* skip */ }
      }
    }
    setTimeout(() => { if (win && !win.isDestroyed()) win.webContents.reload(); }, 60);
    return { settings: n, skipped, projectFiles: files };
  });

  // ---- printable storyboard sheet (CAP_Processed/storyboard.html) ----
  handle('storyboard:open', async () => {
    const folder = shotsDirNow();
    if (!folder || !fs.existsSync(folder)) throw new Error('Parse a script or choose a folder of shot files first.');
    const { lines } = await jobs.callEngine(['storyboard', folder, '--out', outputDir()], {}, 60000);
    const ln = [...lines].reverse().find((l) => l.startsWith('CAP_STORYBOARD '));
    if (!ln) throw new Error('Could not make the storyboard sheet. ' + lines.slice(-3).join(' ').slice(0, 250));
    const file = ln.slice(15).trim();
    const err = await shell.openPath(file);
    if (err) throw new Error('The sheet was made but could not be opened: ' + err);
    return { file };
  });

  // ---- ElevenLabs: voices (one pull, then cached with their preview links), voice choices, audio lists / runs ----
  const audioDir = (kind) => { const m = shotsDirNow(); return m ? path.join(m, kind === 'fx' ? 'fx' : 'dialog') : null; };
  const voiceFile = () => (inputDir() ? path.join(processedOf(inputDir()), 'audio_voices.json') : null);
  const AUDIO_KIND = (k) => (k === 'fx' ? 'fx' : 'dialog');
  const VOICE_OK = /^[A-Za-z0-9_-]{3,64}$/;
  handle('eleven:cached', () => settings.get('elevenVoices', null));
  handle('eleven:voices', async () => {
    if (!settings.getApiKey('elevenlabs')) throw new Error('Add your ElevenLabs key first (Settings > ElevenLabs), then try again.');
    const { code, lines } = await jobs.callEngine(['voices'], {}, 90000);
    const ln = [...lines].reverse().find((l) => l.startsWith('CAP_VOICES '));
    if (!ln) throw new Error((lines.filter((l) => !l.startsWith('Voices found')).join(' ') || 'The engine could not load voices.').slice(0, 300) + (code ? '' : ''));
    const v = { ...JSON.parse(ln.slice(11)), at: Date.now() };
    settings.set('elevenVoices', v);
    return v;
  });
  handle('audio:voices:get', () => {
    let m = {};
    try { const f = voiceFile(); if (f && fs.existsSync(f)) m = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { m = {}; }
    if (!m.default && settings.get('elevenDefaultVoice', '')) m.default = settings.get('elevenDefaultVoice', '');
    return m;
  });
  handle('audio:voices:set', (map) => {
    const clean = {};
    for (const [k, v] of Object.entries(map || {})) {
      if (!/^[\w .'-]{1,40}$/.test(k) || !VOICE_OK.test(String(v || ''))) continue;
      clean[k] = String(v);
    }
    if (clean.default) settings.set('elevenDefaultVoice', clean.default);
    const f = voiceFile();
    if (f) { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, JSON.stringify(clean, null, 2) + '\n', 'utf8'); }
    return clean;
  });
  handle('audio:list', async (kind) => {
    kind = AUDIO_KIND(kind);
    const folder = shotsDirNow(), dir = audioDir(kind);
    if (!folder || !dir || !fs.existsSync(dir)) return [];
    const { lines } = await jobs.callEngine(['audio-list', folder, '--kind', kind], {}, 30000);
    const ln = [...lines].reverse().find((l) => l.startsWith('CAP_AUDIOLIST '));
    const items = ln ? JSON.parse(ln.slice(14)) : [];
    return items.map((it) => {
      const mp3 = path.join(dir, it.stem + '.mp3');
      let rating = null, meta = null;
      try { const sc = JSON.parse(fs.readFileSync(path.join(dir, it.stem + '.score.json'), 'utf8')); rating = Number.isInteger(sc.rating) ? sc.rating : null; } catch (e) { /* none yet */ }
      try { meta = JSON.parse(fs.readFileSync(path.join(dir, it.stem + '.audio.json'), 'utf8')); } catch (e) { /* none yet */ }
      return { stem: it.stem, speaker: it.speaker, text: it.text, time: it.time, est: it.est, duration: it.duration, hasAudio: it.audio, url: it.audio ? require('url').pathToFileURL(mp3).href : '', rating, seconds: meta ? meta.seconds_est : null };
    });
  });
  handle('audio:rate', (kind, stem, rating) => { const dir = audioDir(AUDIO_KIND(kind)); if (!dir || !STEM_OK.test(stem)) throw new Error('Nothing to rate.'); return setRating(dir, stem, rating); });
  handle('audio:estimate', async (kind, only) => {
    kind = AUDIO_KIND(kind);
    const folder = shotsDirNow();
    if (!folder) throw new Error('Choose a script or project folder first.');
    const ok = (Array.isArray(only) ? only : []).filter((x) => STEM_OK.test(x) && !String(x).includes(','));
    const args = ['audio', folder, '--kind', kind, '--dry-run'].concat(ok.length ? ['--only', ok.join(',')] : []);
    const { lines } = await jobs.callEngine(args, {}, 30000);
    const ln = [...lines].reverse().find((l) => l.startsWith('CAP_AUDIO '));
    if (!ln) throw new Error('The engine could not estimate this. ' + lines.join(' ').slice(0, 200));
    return JSON.parse(ln.slice(10));
  });
  handle('audio:run', (kind, only) => {
    kind = AUDIO_KIND(kind);
    if (!settings.getApiKey('elevenlabs')) throw new Error('No ElevenLabs key saved. Add it in Settings > ElevenLabs first.');
    const folder = shotsDirNow();
    if (!folder) throw new Error('Choose a script or project folder first.');
    return jobs.start('audio', { folder, audioKind: kind, only: (Array.isArray(only) ? only : []).filter((x) => STEM_OK.test(x)) });
  });
  handle('audio:parse', (o = {}) => {
    const folder = shotsDirNow();
    if (!folder) throw new Error('Parse a script on the Script: Shotlist page first.');
    if (!o.dialog && !o.fx) throw new Error('Tick "Parse dialog" and/or "Parse sound FX" first.');
    return jobs.start('audioparse', { folder, dialog: !!o.dialog, fx: !!o.fx, force: !!o.force });
  });

  // ---- rasterize: choose shots, see the price, then spend ----
  handle('raster:get', () => ({ selected: rasterSel() }));
  handle('raster:set', (stems) => {
    if (!inputDir()) throw new Error('Choose an input folder on the Settings & Generate screen first.');
    const clean = [...new Set((Array.isArray(stems) ? stems : []).map(String).filter((x) => STEM_OK.test(x)))];
    settings.set(rasterKey(), clean);
    writeRasterSelection(clean);
    return { selected: clean };
  });
  handle('raster:estimate', async () => {
    const stems = rasterSel();
    if (!stems.length) return { empty: true };
    const folder = shotsDirNow();
    const f = writeRasterSelection(stems);
    const { lines } = await jobs.callEngine(['rasterize', folder, '--out', outputDir(), '--only-file', f, '--dry-run'], jobs.getExtraEnv(), 40000);
    const ln = [...lines].reverse().find((l) => l.startsWith('CAP_RASTER '));
    if (!ln) throw new Error('The engine could not estimate this. ' + lines.join(' ').slice(0, 200));
    const r = JSON.parse(ln.slice(11));
    return { ...r.estimate, notFound: r.results.filter((x) => x.status === 'not_found').map((x) => x.shot), keyOk: !!settings.getApiKey(provSettings().imageProvider) };
  });
  handle('raster:run', async () => {
    const stems = rasterSel();
    if (!stems.length) throw new Error('Nothing is selected. Tick Rasterize on the shots you want in the Gallery or Storyboard.');
    const prov = provSettings().imageProvider;
    if (!settings.getApiKey(prov)) throw new Error(`No ${prov === 'openai' ? 'OpenAI' : 'Gemini'} key saved. Add it first (Settings for OpenAI, the API key card for Gemini).`);
    const folder = shotsDirNow();
    const f = writeRasterSelection(stems);
    return jobs.start('rasterize', { folder, extraArgs: ['--only-file', f] });
  });
}

function createWindow() {
  win = new BrowserWindow({
    width: 1280, height: 820, minWidth: 980, minHeight: 640,
    backgroundColor: '#0e1014',
    title: 'Creator Asset Pipeline',
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      spellcheck: false,
    },
  });
  win.once('ready-to-show', () => win.show());
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  win.on('closed', () => { win = null; });
}

if (!app.requestSingleInstanceLock() && !process.env.CAP_ALLOW_MULTI) {
  app.quit();
} else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  // Last line of defence: a stray error is logged and shown once instead of silently killing the window.
  let shownCrash = false;
  const crash = (e) => { try { console.error('CAP unexpected error:', e && e.stack || e); if (!shownCrash) { shownCrash = true; dialog.showErrorBox('Creator Asset Pipeline', 'Something unexpected went wrong:\n\n' + String((e && e.message) || e).slice(0, 300) + '\n\nYour files are safe. If it keeps happening, use Copy diagnostics on the Start Here page and report it.'); } } catch (x) { /* nothing more to do */ } };
  process.on('uncaughtException', crash);
  process.on('unhandledRejection', crash);
  app.whenReady().then(async () => {
    if (!process.env.CAP_DEVTOOLS) Menu.setApplicationMenu(null);
    setup();
    try { await settings.warm(); } catch (e) { /* key is read the old way instead */ }
    registerIpc();
    createWindow();
    app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
  });
  app.on('window-all-closed', () => { if (jobs) jobs.cancel(); app.quit(); });
  app.on('will-quit', () => { try { clearTempKey(env.workspace, cfg); } catch (e) { /* ignore */ } });
}

module.exports = { getWindow: () => win };
