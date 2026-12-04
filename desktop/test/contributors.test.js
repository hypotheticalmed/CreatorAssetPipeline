'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { loadContributors } = require('../lib/contributors');

test('shipped about-contributors.json is valid and has a placeholder', () => {
  const r = loadContributors(path.join(__dirname, '..'));
  assert.ok(r.placeholder.length > 40); assert.match(r.builtWith, /built using Claude/); assert.ok(Array.isArray(r.contributors));
});

test('bad entries dropped, only https links kept, missing file falls back', () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-c-'));
  fs.writeFileSync(path.join(d, 'about-contributors.json'), JSON.stringify({ contributors: [
    { name: 'Ana', summary: 'why', links: [{ label: 'Site', url: 'https://example.com' }, { label: 'Bad', url: 'javascript:alert(1)' }, { label: 'Http', url: 'http://x.com' }] },
    { summary: 'no name' }, null] }));
  const r = loadContributors(d);
  assert.strictEqual(r.contributors.length, 1);
  assert.deepStrictEqual(r.contributors[0].links, [{ label: 'Site', url: 'https://example.com' }]);
  assert.ok(loadContributors(path.join(d, 'nope')).placeholder);
});
