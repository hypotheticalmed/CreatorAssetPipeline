// 0.9.9: per-provider keys, one-card-per-shot asset scan, rasterize job through the real engine (offline demo).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { Settings, KEY_ENV } = require('../lib/secrets');
const { scanAssets } = require('../lib/assets');
const { JobManager } = require('../lib/jobs');
const { loadAdapterConfig } = require('../lib/defaults');

const tmp = (p) => fs.mkdtempSync(path.join(os.tmpdir(), p));
const fakeSafe = { isEncryptionAvailable: () => true, encryptString: (s) => Buffer.from('E' + s), decryptString: (b) => b.toString().slice(1) };

test('settings keep a separate key per provider; gemini keeps the original slot', () => {
  const dir = tmp('cap-sec-');
  const s = new Settings(dir, fakeSafe);
  s.setApiKey('g-key'); s.setApiKey('o-key', 'openai'); s.setApiKey('a-key', 'anthropic'); s.setApiKey('e-key', 'elevenlabs');
  assert.deepStrictEqual(s.allKeyStatus(), { gemini: { set: true, encrypted: true }, anthropic: { set: true, encrypted: true }, openai: { set: true, encrypted: true }, elevenlabs: { set: true, encrypted: true } });
  assert.ok(JSON.parse(fs.readFileSync(path.join(dir, 'settings.json'), 'utf8')).apiKey, 'legacy slot name kept for Gemini');
  assert.deepStrictEqual(s.keyEnv(), { GEMINI_API_KEY: 'g-key', ANTHROPIC_API_KEY: 'a-key', OPENAI_API_KEY: 'o-key', ELEVENLABS_API_KEY: 'e-key' });
  assert.deepStrictEqual(KEY_ENV, { gemini: 'GEMINI_API_KEY', anthropic: 'ANTHROPIC_API_KEY', openai: 'OPENAI_API_KEY', elevenlabs: 'ELEVENLABS_API_KEY' });
  s.clearApiKey('openai');
  assert.strictEqual(s.getApiKey('openai'), null);
  assert.strictEqual(s.getApiKey(), 'g-key');
  assert.strictEqual(s.allKeys().length, 3);
  assert.throws(() => s.getApiKey('nope'), /Unknown provider/);
  const again = new Settings(dir, fakeSafe);
  assert.strictEqual(again.getApiKey('anthropic'), 'a-key');
  assert.ok(!fs.readFileSync(path.join(dir, 'settings.json'), 'utf8').includes('a-key'), 'keys are not stored as plain text');
});

test('scanAssets shows ONE card per shot: the raster PNG replaces its SVG and is flagged', () => {
  const d = tmp('cap-as-');
  fs.writeFileSync(path.join(d, '001_a.svg'), '<svg/>');
  fs.writeFileSync(path.join(d, '002_b.svg'), '<svg/>'); fs.writeFileSync(path.join(d, '002_b.png'), 'x');
  fs.writeFileSync(path.join(d, '002_b.meta.json'), JSON.stringify({ raster: { provider: 'openai', model: 'gpt-image-1', estimated_usd: 0.063 } }));
  const list = scanAssets(d);
  assert.deepStrictEqual(list.map((a) => [a.stem, a.kind, a.hasSvg, a.rasterized]), [['001_a', 'SVG', true, false], ['002_b', 'PNG', true, true]]);
  assert.strictEqual(list[1].raster.model, 'gpt-image-1');
});

test('rasterize job: only the selected shot is rasterized, SVG kept, CAP_RASTER result emitted, keys passed as env', async () => {
  const ENGINE = path.resolve(__dirname, '..', '..');
  process.env.CAP_OFFLINE_DEMO = '1';
  const dir = tmp('cap-rj-');
  for (const d of ['src', 'config', 'sample_shots']) fs.cpSync(path.join(ENGINE, d), path.join(dir, d), { recursive: true, filter: (s) => !s.includes('__pycache__') });
  const shots = tmp('cap-rjs-'); fs.cpSync(path.join(dir, 'sample_shots'), shots, { recursive: true });
  const stems = fs.readdirSync(shots).filter((n) => /^\d+_.*\.txt$/.test(n)).map((n) => n.replace(/\.txt$/, ''));
  for (const st of stems) fs.writeFileSync(path.join(shots, st + '.svg'), '<svg xmlns="http://www.w3.org/2000/svg"/>');
  const out = shots;
  const sel = path.join(tmp('cap-sel-'), 'sel.txt'); fs.writeFileSync(sel, stems[1] + '\n');
  const cfg = loadAdapterConfig(dir);
  const events = [];
  const settings = { getApiKey: () => null, keyEnv: () => ({ OPENAI_API_KEY: 'sk-test' }), get: (k, d) => d, set() {} };
  const jm = new JobManager({ env: { packaged: false, backendDir: dir, workspace: dir, engineDir: null }, cfg, settings, emit: (e) => events.push(e),
    getOutputDir: () => out, getInputDir: () => shots, getExtraEnv: () => ({ CAP_IMAGE_PROVIDER: 'openai' }) });
  jm.start('rasterize', { folder: shots, extraArgs: ['--only-file', sel] });
  await new Promise((r) => { const t = setInterval(() => { if (events.some((e) => e.type === 'end')) { clearInterval(t); r(); } }, 25); });
  const end = events.find((e) => e.type === 'end');
  assert.ok(end.ok, events.filter((e) => e.type === 'log').map((e) => e.line).join('\n'));
  const pngs = fs.readdirSync(out).filter((n) => n.endsWith('.png'));
  assert.deepStrictEqual(pngs, [stems[1] + '-rasterized.png']);
  assert.ok(fs.existsSync(path.join(out, stems[1] + '.svg')));
  const r = events.find((e) => e.type === 'raster');
  assert.strictEqual(r.result.counts.rasterized, 1);
  assert.ok(!events.some((e) => e.type === 'log' && /CAP_RASTER/.test(e.line)), 'machine line is not shown in the log');
  assert.deepStrictEqual(scanAssets(out).filter((a) => a.rasterized).map((a) => a.stem), [stems[1]]);
});

test('rasterize needs the python engine', () => {
  const dir = tmp('cap-rn-');
  const cfg = loadAdapterConfig(dir, 'npm'); cfg.runner = 'npm';
  const jm = new JobManager({ env: { packaged: false, backendDir: dir, workspace: dir }, cfg, settings: { getApiKey: () => null }, emit() {}, getOutputDir: () => dir });
  assert.throws(() => jm.start('rasterize', { folder: dir }), /Python engine/);
});
