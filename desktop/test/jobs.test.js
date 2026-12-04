const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const { tempProject, tempDir } = require('./helpers');
const { JobManager } = require('../lib/jobs');
const { loadAdapterConfig } = require('../lib/defaults');
const { scanAssets } = require('../lib/assets');
const { patch } = require('../tools/patch-package-json');

function makeManager(proj, { runner = 'npm', output, key = null, tweak } = {}) {
  const cfg = loadAdapterConfig(proj, 'npm');
  cfg.runner = runner;
  if (tweak) tweak(cfg);
  const events = [];
  const settings = { getApiKey: () => key };
  const jm = new JobManager({ env: { packaged: false, backendDir: proj, workspace: proj }, cfg, settings, emit: (e) => events.push(e), getOutputDir: () => output || path.join(proj, cfg.assetsDir) });
  const done = () => new Promise((res) => { const t = setInterval(() => { if (events.some((e) => e.type === 'end')) { clearInterval(t); res(events); } }, 25); });
  return { jm, events, done, cfg };
}
const lastProgress = (events) => [...events].reverse().find((e) => e.type === 'progress');

for (const runner of ['npm', 'embedded']) {
  test(`generate via ${runner}: progress, assets, one deliberate failure`, async () => {
    const proj = tempProject();
    const { jm, events, done } = makeManager(proj, { runner });
    const shots = path.join(proj, 'sample_shots');
    jm.start('generate', { folder: shots });
    await done();
    const p = lastProgress(events);
    assert.equal(p.scanned, 5);
    assert.equal(p.generated, 4, JSON.stringify(p));
    assert.equal(p.processed, 5);
    assert.ok(p.errors >= 1 && p.errorLines.join(' ').includes('429'));
    assert.equal(events.find((e) => e.type === 'end').ok, true);
    const assets = scanAssets(path.join(proj, 'assets'));
    assert.equal(assets.length, 4);
    assert.ok(events.some((e) => e.type === 'log' && /Processing 001_/.test(e.line)));
    // second run skips existing work
    const e2 = makeManager(proj, { runner });
    e2.jm.start('generate', { folder: shots }); await e2.done();
    assert.ok(e2.events.some((e) => e.type === 'log' && /Skipping existing 001_/.test(e.line)));
  });
}

test('different output folder: results copied there, existing assets there are reused', async () => {
  const proj = tempProject();
  const out = tempDir('cap-output-');
  // a finished asset already lives in the output folder; backend must see it and skip it
  fs.writeFileSync(path.join(out, '001_00-00-00_opening-question.svg'), '<svg xmlns="http://www.w3.org/2000/svg"/>');
  const { jm, events, done } = makeManager(proj, { runner: 'npm', output: out });
  jm.start('generate', { folder: path.join(proj, 'sample_shots') });
  await done();
  assert.ok(events.some((e) => e.type === 'log' && /Skipping existing 001_/.test(e.line)));
  assert.equal(scanAssets(out).length, 4);
  assert.ok(fs.existsSync(path.join(out, '002_00-00-12_mission-title.score.json')));
  assert.ok(events.find((e) => e.type === 'end').outputDir === out);
});

test('feedback: EDL marks used/unused and results reach the output folder', async () => {
  const proj = tempProject();
  const out = tempDir('cap-output-');
  let m = makeManager(proj, { runner: 'npm', output: out });
  m.jm.start('generate', { folder: path.join(proj, 'sample_shots') }); await m.done();
  m = makeManager(proj, { runner: 'npm', output: out });
  m.jm.start('feedback', { file: path.join(proj, 'resolve_exports', 'sample_cut.edl') }); await m.done();
  const by = Object.fromEntries(scanAssets(out).map((a) => [a.stem, a]));
  assert.equal(by['001_00-00-00_opening-question'].used, true);
  assert.equal(by['003_00-00-24_collaboration-timeline'].used, true);
  assert.equal(by['002_00-00-12_mission-title'].used, false);
  assert.equal(by['001_00-00-00_opening-question'].screenTimeSec, 3);
});

test('honours-output mode passes the output path to the backend instead of syncing', async () => {
  const proj = tempProject();
  const out = tempDir('cap-output-');
  const m = makeManager(proj, { runner: 'npm', output: out, tweak: (c) => { c.backendHonorsOutput = true; } });
  m.jm.start('generate', { folder: path.join(proj, 'sample_shots') }); await m.done();
  // mock backend ignores the env var and writes to ./assets, so nothing may have been copied
  assert.equal(scanAssets(out).length, 0);
  assert.equal(scanAssets(path.join(proj, 'assets')).length, 4);
});

test('api key reaches the backend only through the environment', async () => {
  const proj = tempProject();
  fs.writeFileSync(path.join(proj, 'src', 'generate.js'), "console.log('KEYLEN=' + (process.env.GEMINI_API_KEY||'').length); console.log('ARGV=' + process.argv.slice(2).join('|'));");
  const m = makeManager(proj, { runner: 'embedded', key: 'abcdef1234' });
  m.jm.start('generate', { folder: path.join(proj, 'sample_shots') }); await m.done();
  const logs = m.events.filter((e) => e.type === 'log').map((e) => e.line).join('\n');
  assert.match(logs, /KEYLEN=10/);
  assert.ok(!logs.includes('abcdef1234'), 'key must never be echoed to the log');
});

test('guards: busy, empty folder, missing EDL, no script', async () => {
  const proj = tempProject();
  const empty = tempDir('cap-empty-');
  const m = makeManager(proj, { runner: 'npm' });
  assert.throws(() => m.jm.start('generate', { folder: empty }), /No shot files/);
  assert.throws(() => m.jm.start('feedback', { file: '/nope.edl' }), /EDL file not found/);
  assert.throws(() => m.jm.start('generate', { folder: '/definitely/not/here' }), /Folder not found/);
  m.jm.start('generate', { folder: path.join(proj, 'sample_shots') });
  assert.throws(() => m.jm.start('parse', { folder: path.join(proj, 'sample_shots') }), /already running/);
  await m.done();
  const bad = makeManager(proj, { runner: 'embedded', tweak: (c) => { c.scripts.generate = 'missing-script'; } });
  bad.jm.start('generate', { folder: path.join(proj, 'sample_shots') }); await bad.done();
  const end = bad.events.find((e) => e.type === 'end');
  assert.equal(end.ok, false);
  assert.ok(bad.events.some((e) => e.type === 'log' && /no script/.test(e.line)));
});

test('cancel stops a running job', async () => {
  const proj = tempProject();
  fs.writeFileSync(path.join(proj, 'src', 'generate.js'), "console.log('started'); setInterval(()=>{}, 1000);");
  const m = makeManager(proj, { runner: 'embedded' });
  m.jm.start('generate', { folder: path.join(proj, 'sample_shots') });
  await new Promise((r) => setTimeout(r, 400));
  m.jm.cancel();
  await m.done();
  assert.equal(m.events.find((e) => e.type === 'end').ok, false);
});

test('patch tool: adds scripts, keeps existing ones, backs up, refuses to overwrite without --force', () => {
  const dir = tempDir('cap-pkg-');
  const p = path.join(dir, 'package.json');
  fs.writeFileSync(p, JSON.stringify({ name: 'x', scripts: { parse: 'tsx a.ts', 'build:exe': 'mine' } }, null, 4));
  const r = patch(p);
  const j = JSON.parse(fs.readFileSync(p, 'utf8'));
  assert.equal(j.scripts.parse, 'tsx a.ts');
  assert.equal(j.scripts['build:exe'], 'mine');
  assert.ok(j.scripts.desktop.includes('ensure-deps') && j.scripts['build:installer']);
  assert.ok(r.skipped.some((s) => s.startsWith('build:exe')));
  assert.ok(fs.existsSync(p + '.bak-desktop'));
  assert.match(fs.readFileSync(p, 'utf8'), /\n    "name"/); // 4-space indent preserved
  patch(p, true);
  assert.ok(JSON.parse(fs.readFileSync(p, 'utf8')).scripts['build:exe'].includes('dist:portable'));
  const again = patch(p, true);
  assert.equal(again.added.length + again.replaced.length, 0);
});

test('packaged layout: read-only backend dir + separate writable workspace, seeded config, Electron-as-node runner', async () => {
  const { ensureWorkspace } = require('../lib/paths');
  const backend = tempProject();
  const workspace = path.join(tempDir('cap-userdata-'), 'workspace');
  fs.rmSync(path.join(backend, 'assets'), { recursive: true, force: true });
  const cfg = loadAdapterConfig(workspace, 'npm');
  ensureWorkspace({ packaged: true, backendDir: backend, workspace }, cfg);
  // defaults were copied from the bundled backend into the writable workspace
  assert.ok(fs.existsSync(path.join(workspace, 'config', 'project_style.json')));
  assert.ok(fs.existsSync(path.join(workspace, 'assets')) && fs.existsSync(path.join(workspace, 'resolve_exports')));
  // lock the backend dir read-only-ish by checking nothing is written there during a run
  const before = fs.readdirSync(backend).sort().join();
  const events = [];
  // Use the real Electron binary as the "node" when available (what the shipped exe does); else plain node.
  let execPath = process.execPath;
  try { const e = require('electron'); if (typeof e === 'string' && fs.existsSync(e)) execPath = e; } catch (err) { /* plain node */ }
  const { runScript } = require('../lib/runner');
  const shots = tempDir('cap-shots-');
  fs.writeFileSync(path.join(shots, '001_00-00-00_a.txt'), 'x\nVisual type: Chart\n');
  const h = runScript({ mode: 'embedded', backendDir: backend, cwd: workspace, script: 'generate', args: [shots], execPath, onLine: (l) => events.push(l) });
  const code = await h.promise;
  assert.equal(code, 0, events.join('\n'));
  assert.ok(fs.existsSync(path.join(workspace, 'assets', '001_00-00-00_a.svg')), 'assets must land in the workspace');
  assert.equal(fs.readdirSync(backend).sort().join(), before, 'backend folder must stay untouched');
  assert.ok(events.some((l) => /Generated 001_/.test(l)));
});

test('check-backend: passes on a compatible project, flags missing scripts with a fix', () => {
  const { check } = require('../tools/check-backend');
  const proj = tempProject();
  let res = check(proj, 'npm');
  assert.equal(res.filter((r) => r.level === 'FAIL').length, 0, JSON.stringify(res.filter((r) => r.level !== 'PASS')));
  assert.ok(res.some((r) => r.msg.includes('can run inside the packaged exe')));
  const p = path.join(proj, 'package.json'); const j = JSON.parse(fs.readFileSync(p, 'utf8'));
  delete j.scripts['resolve:export']; j.scripts['resolve:feedback'] = 'tsx src/feedback.ts'; fs.writeFileSync(p, JSON.stringify(j));
  res = check(proj, 'npm');
  assert.ok(res.some((r) => r.level === 'FAIL' && /resolve:export/.test(r.msg) && r.fix));
  assert.ok(res.some((r) => r.level === 'WARN' && /cannot be unpacked/.test(r.msg)));
});

test('brand context: toggle + series reach the backend as env; default follows project_style; app choice overrides', async () => {
  const { brandInfo, brandEnv, setBrand } = require('../lib/brand');
  const proj = tempProject();
  const cfg = loadAdapterConfig(proj, 'npm');
  const store = {}; const settings = { get: (k, d) => (k in store ? store[k] : d), set: (k, v) => { store[k] = v; }, getApiKey: () => null };

  let info = brandInfo(proj, cfg, settings);
  assert.equal(info.available, true); assert.equal(info.enabled, true); assert.ok(info.seriesList.some((s) => s.id === 'cannabliss'));
  assert.ok(info.tokens.core > 350 && info.tokens.core < 600, 'core tokens ' + info.tokens.core);
  assert.ok(info.tokens.estimate < 750);

  // project_style default off -> app follows it until the user chooses
  const sp = path.join(proj, 'config', 'project_style.json'); const style = JSON.parse(fs.readFileSync(sp, 'utf8')); style.brand_context.enabled = false; fs.writeFileSync(sp, JSON.stringify(style));
  assert.equal(brandInfo(proj, cfg, settings).enabled, false);
  info = setBrand(proj, cfg, settings, { enabled: true, series: 'documentary' });
  assert.equal(info.enabled, true); assert.equal(info.series, 'documentary');
  assert.equal(setBrand(proj, cfg, settings, { series: 'not-a-series' }).series, 'none'); // invalid series falls back

  // the backend actually receives it
  setBrand(proj, cfg, settings, { enabled: false, series: 'cannabliss' });
  const m = makeManager(proj, { runner: 'npm' });
  m.jm.getExtraEnv = () => brandEnv(brandInfo(proj, cfg, settings), cfg);
  m.jm.start('generate', { folder: path.join(proj, 'sample_shots') }); await m.done();
  assert.ok(m.events.some((e) => e.type === 'log' && /BrandEnv toggle=off series=cannabliss/.test(e.line)));

  // no card at all -> unavailable and forced off
  fs.rmSync(path.join(proj, 'config', 'brand'), { recursive: true });
  info = brandInfo(proj, cfg, settings);
  assert.equal(info.available, false); assert.equal(info.enabled, false); assert.equal(brandEnv(info, cfg).CAP_BRAND_CONTEXT, 'off');
});

test('installed-exe key handling: temp config.json during the job only, user-managed key untouched, folders seeded', async () => {
  const { ensureWorkspace } = require('../lib/paths');
  const { writeTempKey, clearTempKey } = require('../lib/keyfile');
  const backend = tempProject();
  // backend that reads its key from config/config.json relative to cwd (the original setup instructions)
  fs.writeFileSync(path.join(backend, 'src', 'generate.js'),
    "const fs=require('fs');const c=JSON.parse(fs.readFileSync('config/config.json','utf8'));console.log('KEYFILE len='+(c.gemini_api_key||'').length+' envlen='+(process.env.GEMINI_API_KEY||'').length+' backenddir='+!!process.env.CAP_BACKEND_DIR);");
  fs.mkdirSync(path.join(backend, 'prompts'), { recursive: true }); fs.writeFileSync(path.join(backend, 'prompts', 'p.md'), 'hello');
  fs.writeFileSync(path.join(backend, 'config', 'config.json'), '{"gemini_api_key":"SHOULD-NEVER-BE-COPIED"}');
  const workspace = path.join(tempDir('cap-ws-'), 'workspace');
  const cfg = loadAdapterConfig(workspace, 'npm'); cfg.runner = 'embedded'; cfg.seedDirs = ['config', 'prompts'];
  ensureWorkspace({ packaged: true, backendDir: backend, workspace }, cfg);
  assert.ok(fs.existsSync(path.join(workspace, 'prompts', 'p.md')), 'extra seed folder copied');
  assert.ok(!fs.existsSync(path.join(workspace, 'config', 'config.json')), 'secret config.json is never seeded');

  const events = [];
  const jm = new JobManager({ env: { packaged: true, backendDir: backend, workspace }, cfg, settings: { getApiKey: () => 'k'.repeat(39) }, emit: (e) => events.push(e), getOutputDir: () => path.join(workspace, 'assets') });
  jm.start('generate', { folder: path.join(backend, 'sample_shots') });
  await new Promise((r) => { const t = setInterval(() => { if (events.some((e) => e.type === 'end')) { clearInterval(t); r(); } }, 25); });
  const log = events.filter((e) => e.type === 'log').map((e) => e.line).join('\n');
  assert.match(log, /KEYFILE len=39 envlen=39 backenddir=true/, log);
  assert.ok(!fs.existsSync(path.join(workspace, 'config', 'config.json')), 'temp key file removed after the job');

  // a key file the user placed themselves is never overwritten or deleted
  fs.writeFileSync(path.join(workspace, 'config', 'config.json'), '{"gemini_api_key":"USERS-OWN","other":1}');
  assert.equal(writeTempKey(workspace, backend, cfg, 'abc'), false);
  clearTempKey(workspace, cfg);
  assert.match(fs.readFileSync(path.join(workspace, 'config', 'config.json'), 'utf8'), /USERS-OWN/);
  // extra fields in a marked temp file survive cleanup
  fs.writeFileSync(path.join(workspace, 'config', 'config.json'), '{"other":1}');
  assert.equal(writeTempKey(workspace, backend, cfg, 'abc'), true);
  clearTempKey(workspace, cfg);
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(workspace, 'config', 'config.json'), 'utf8')), { other: 1 });
  // dev mode (workspace == backend) never writes a key file
  assert.equal(writeTempKey(backend, backend, cfg, 'abc'), false);
});
