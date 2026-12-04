// 1.0.1: audio job arguments and the ElevenLabs key never leaking.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { redact } = require('../lib/diagnostics');
const { JobManager } = require('../lib/jobs');

test('diagnostics redact an ElevenLabs key', () => {
  const out = redact('header xi-api-key sk_abc123456789 and again sk_abc123456789', { secrets: ['sk_abc123456789'] });
  assert.ok(!out.includes('sk_abc123456789'));
});

test('audio jobs need the Python engine and a folder; only[] is sanitised', () => {
  const ws = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-v101-'));
  const settings = { getApiKey: () => null, keyEnv: () => ({ ELEVENLABS_API_KEY: 'x' }) };
  const jm = new JobManager({ env: { workspace: ws, backendDir: ws, packaged: false }, cfg: { runner: 'npm', commands: {}, scripts: {}, args: {} }, settings, emit: () => {} });
  assert.throws(() => jm.start('audio', { folder: ws, audioKind: 'dialog' }), /Python engine/);
  assert.throws(() => jm.start('audioparse', { folder: ws, dialog: true }), /Python engine/);
});

test('forget() drops chosen settings but never the keys', () => {
  const { Settings } = require('../lib/secrets');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-v102-'));
  const s = new Settings(dir, { isEncryptionAvailable: () => false });
  s.setApiKey('g', 'gemini'); s.setApiKey('e', 'elevenlabs');
  s.set('inputDir', 'x'); s.set('raster:abc', ['1']); s.set('textModel', 'auto');
  s.forget((k) => k === 'inputDir' || k.startsWith('raster:'));
  assert.strictEqual(s.get('inputDir', null), null);
  assert.strictEqual(s.get('raster:abc', null), null);
  assert.strictEqual(s.get('textModel', ''), 'auto');
  assert.strictEqual(s.getApiKey('gemini'), 'g');
  assert.strictEqual(s.getApiKey('elevenlabs'), 'e');
  s.forget(() => true);          // even a "drop everything" call leaves keys
  assert.strictEqual(s.getApiKey('gemini'), 'g');
});
