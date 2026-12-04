'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { redact, buildReport } = require('../lib/diagnostics');

test('redact removes the saved key, key-shaped strings, emails and user names', () => {
  const key = 'AIza' + 'Sy'.padEnd(36, 'q');
  const out = redact(`key=${key} url?key=${key}&x=1 mail me@example.com C:\\Users\\Alice\\Docs /home/bob/x`, { secrets: [key] });
  assert.ok(!out.includes('AIza'));
  assert.ok(!out.includes('me@example.com'));
  assert.ok(!/Alice|bob/.test(out));
});

test('redact swaps known folders for labels, either slash style', () => {
  const out = redact('reading D:\\Shots\\Ep1\\001.txt and D:/Shots/Ep1/002.txt', { paths: [['D:\\Shots\\Ep1', '<input folder>']] });
  assert.equal(out, 'reading <input folder>\\001.txt and <input folder>/002.txt');
});

test('buildReport never contains the key or folder names, and keeps the version', () => {
  const key = 'AIza' + 'Sy'.padEnd(36, 'Z');
  const r = buildReport({ version: '0.6.0', runner: 'python', packaged: false, settings: { textModel: 'auto' }, doctor: 'ok ' + key, log: 'fail in /data/Secret Show/001.txt', redactWith: { secrets: [key], paths: [['/data/Secret Show', '<input folder>']] } });
  assert.ok(r.includes('0.6.0'));
  assert.ok(!r.includes(key));
  assert.ok(!r.includes('Secret Show'));
  assert.ok(r.includes('<input folder>/001.txt'));
});
