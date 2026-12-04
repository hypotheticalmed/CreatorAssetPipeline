// Dashboard driving the REAL Python engine (offline demo mode: no key, no network).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { JobManager } = require('../lib/jobs');
const { loadAdapterConfig } = require('../lib/defaults');
const { scanAssets } = require('../lib/assets');
const { brandInfo, brandEnv } = require('../lib/brand');
const { check } = require('../tools/check-backend');

const ENGINE_SRC = path.resolve(__dirname, '..', '..');
process.env.CAP_OFFLINE_DEMO = '1';

function engineProject() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-engine-'));
  for (const d of ['src', 'config', 'sample_shots']) fs.cpSync(path.join(ENGINE_SRC, d), path.join(dir, d), { recursive: true, filter: (s) => !s.includes('__pycache__') });
  fs.copyFileSync(path.join(ENGINE_SRC, 'requirements.txt'), path.join(dir, 'requirements.txt'));
  const shots = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-shots-'));
  fs.cpSync(path.join(dir, 'sample_shots'), shots, { recursive: true });
  return { dir, shots, out: fs.mkdtempSync(path.join(os.tmpdir(), 'cap-out-')) };
}

function manager({ dir, shots, out }, extraEnv = {}) {
  const cfg = loadAdapterConfig(dir);                       // python profile (default)
  assert.equal(cfg.engine, 'python'); assert.equal(cfg.runner, 'python');
  const events = [];
  const jm = new JobManager({
    env: { packaged: false, backendDir: dir, workspace: dir, engineDir: null }, cfg,
    settings: { getApiKey: () => null, get: (k, d) => d, set() {} },
    emit: (e) => events.push(e), getOutputDir: () => out, getInputDir: () => shots, getExtraEnv: () => extraEnv,
  });
  const done = () => new Promise((res) => { const t = setInterval(() => { if (events.some((e) => e.type === 'end')) { clearInterval(t); res(events); } }, 25); });
  return { jm, events, done };
}
const last = (events) => [...events].reverse().find((e) => e.type === 'progress');
const logs = (events) => events.filter((e) => e.type === 'log').map((e) => e.line).join('\n');

test('generate: assets land in the OUTPUT folder, shot folder stays clean, progress counts are right', async () => {
  const p = engineProject();
  const m = manager(p, { CAP_BRAND_CONTEXT: 'on', CAP_BRAND_SERIES: 'none' });
  m.jm.start('generate', { folder: p.shots });
  await m.done();
  const end = m.events.find((e) => e.type === 'end');
  assert.equal(end.ok, true, logs(m.events));
  const pr = last(m.events);
  assert.equal(pr.scanned, 14, JSON.stringify(pr));
  assert.ok(pr.generated >= 9, JSON.stringify(pr));
  assert.equal(pr.errors, 0, pr.errorLines.join('\n'));
  assert.equal(pr.percent, 100);
  assert.ok(fs.existsSync(path.join(p.out, '004_00-00-36_collaboration-steps.svg')));
  assert.ok(fs.existsSync(path.join(p.out, '004_00-00-36_collaboration-steps.meta.json')));
  assert.equal(fs.readdirSync(p.shots).filter((f) => /\.(svg|png|json)$/.test(f)).length, 0, 'nothing written beside the shots');
  assert.ok(scanAssets(p.out).length >= 9);
  assert.match(logs(m.events), /> py|> python3/, 'first log line shows the exact command');
});

test('brand toggle reaches the engine: ON puts brand green in the SVG, OFF (fresh) does not', async () => {
  const p = engineProject();
  const info = brandInfo(p.dir, loadAdapterConfig(p.dir), { get: (k, d) => d, set() {} });
  assert.equal(info.available, true);
  const read = (out) => fs.readFileSync(path.join(out, '004_00-00-36_collaboration-steps.svg'), 'utf8');
  const on = manager(p, brandEnv({ ...info, enabled: true, series: 'documentary' }, loadAdapterConfig(p.dir)));
  on.jm.start('generate', { folder: p.shots }); await on.done();
  assert.match(read(p.out), /#119B15/);
  const off = { ...p, out: fs.mkdtempSync(path.join(os.tmpdir(), 'cap-out2-')) };
  const m2 = manager(off, brandEnv({ ...info, enabled: false, series: 'documentary' }, loadAdapterConfig(p.dir)));
  m2.jm.start('generate', { folder: p.shots }); await m2.done();
  assert.doesNotMatch(read(off.out), /#119B15/);
  const meta = JSON.parse(fs.readFileSync(path.join(off.out, '004_00-00-36_collaboration-steps.meta.json'), 'utf8'));
  assert.equal(meta.brand_context.enabled, false);
});

test('raster images only when the option is on', async () => {
  const p = engineProject();
  const a = manager(p, { CAP_IMAGE_GENERATION: '0' }); a.jm.start('generate', { folder: p.shots }); await a.done();
  assert.equal(fs.readdirSync(p.out).filter((f) => f.endsWith('.png')).length, 0);
  const b = { ...p, out: fs.mkdtempSync(path.join(os.tmpdir(), 'cap-out3-')) };
  const m = manager(b, { CAP_IMAGE_GENERATION: '1' }); m.jm.start('generate', { folder: p.shots }); await m.done();
  assert.ok(fs.existsSync(path.join(b.out, '001_00-00-00_opening-question.png')));
});

test('export + feedback work with the input folder remembered, and the full loop marks used/unused', async () => {
  const p = engineProject();
  let m = manager(p); m.jm.start('generate', { folder: p.shots }); await m.done();
  m = manager(p);
  m.jm.start('export', {}); await m.done();                                // no folder passed: uses the remembered input folder
  assert.equal(m.events.find((e) => e.type === 'end').ok, true, logs(m.events));
  for (const f of ['timeline.csv', 'markers.csv', 'markers.edl', 'subtitle.srt']) assert.ok(fs.existsSync(path.join(p.dir, 'resolve_exports', f)), f);
  const edl = path.join(p.dir, 'cut.edl');
  fs.writeFileSync(edl, 'TITLE: t\nFCM: NON-DROP FRAME\n\n001  AX  V  C  00:00:00:00 00:00:03:00 01:00:00:00 01:00:03:00\n* FROM CLIP NAME: 004_00-00-36_collaboration-steps.svg\n');
  m = manager(p); m.jm.start('feedback', { file: edl }); await m.done();
  assert.equal(m.events.find((e) => e.type === 'end').ok, true, logs(m.events));
  const by = Object.fromEntries(scanAssets(p.out).map((a) => [a.stem, a]));
  assert.equal(by['004_00-00-36_collaboration-steps'].used, true);
  assert.equal(by['002_00-00-12_mission-title'].used, false);
});

test('guards: no input folder, empty folder', () => {
  const p = engineProject();
  const cfg = loadAdapterConfig(p.dir);
  const jm = new JobManager({ env: { packaged: false, backendDir: p.dir, workspace: p.dir, engineDir: null }, cfg, settings: { getApiKey: () => null }, emit() {}, getOutputDir: () => p.out });
  assert.throws(() => jm.start('export', {}), /Choose an input folder/);
  assert.throws(() => jm.start('generate', { folder: fs.mkdtempSync(path.join(os.tmpdir(), 'cap-empty-')) }), /No shot files/);
});

test('check-backend (python profile) passes on the real engine project', () => {
  const res = check(ENGINE_SRC);
  assert.equal(res.filter((r) => r.level === 'FAIL').length, 0, JSON.stringify(res.filter((r) => r.level !== 'PASS')));
  assert.ok(res.some((r) => /Creator Asset Pipeline engine: python v[01]\.[0-9]/.test(r.msg)));
});

const ENGINE_EXE = path.join(__dirname, '..', 'engine', process.platform === 'win32' ? 'cap.exe' : 'cap');
test('installed-app mode: bundled engine executable, separate writable workspace, config seeded from the bundle',
  { skip: !fs.existsSync(ENGINE_EXE) && 'run `npm run build:engine` first' }, async () => {
    const { ensureWorkspace } = require('../lib/paths');
    const backend = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-bundle-'));          // what electron-builder bundles: config + samples only
    for (const d of ['config', 'sample_shots']) fs.cpSync(path.join(ENGINE_SRC, d), path.join(backend, d), { recursive: true });
    fs.rmSync(path.join(backend, 'config', 'config.json'), { force: true });
    const workspace = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'cap-userdata-')), 'workspace');
    const env = { packaged: true, backendDir: backend, workspace, engineDir: path.dirname(ENGINE_EXE) };
    const cfg = loadAdapterConfig(workspace);
    ensureWorkspace(env, cfg);
    assert.ok(fs.existsSync(path.join(workspace, 'config', 'brand', 'brand_card.json')), 'brand card seeded into the workspace');
    const shots = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-shots-')); fs.cpSync(path.join(backend, 'sample_shots'), shots, { recursive: true });
    const out = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-out-'));
    const events = [];
    const jm = new JobManager({ env, cfg, settings: { getApiKey: () => null, get: (k, d) => d, set() {} }, emit: (e) => events.push(e),
      getOutputDir: () => out, getInputDir: () => shots, getExtraEnv: () => ({ CAP_BRAND_CONTEXT: 'on', CAP_BRAND_SERIES: 'documentary' }) });
    jm.start('generate', { folder: shots });
    await new Promise((r) => { const t = setInterval(() => { if (events.some((e) => e.type === 'end')) { clearInterval(t); r(); } }, 25); });
    assert.equal(events.find((e) => e.type === 'end').ok, true, logs(events));
    assert.match(logs(events), /> cap /);                                                 // ran the bundled executable, not python
    assert.ok(fs.existsSync(path.join(out, '004_00-00-36_collaboration-steps.svg')));
    assert.match(fs.readFileSync(path.join(out, '004_00-00-36_collaboration-steps.svg'), 'utf8'), /#119B15/);
    assert.equal(last(events).errors, 0);
  });
