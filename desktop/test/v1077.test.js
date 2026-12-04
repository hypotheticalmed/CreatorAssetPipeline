'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs'); const path = require('path');
const root = path.resolve(__dirname, '..', '..');
const read = (f) => fs.readFileSync(path.join(root, f), 'utf8');

test('Apache License 2.0 is the license everywhere', () => {
  assert.match(read('LICENSE'), /Apache License\s+Version 2\.0, January 2004/);
  assert.ok(!/MIT License/.test(read('LICENSE')));
  assert.strictEqual(JSON.parse(read('package.json')).license, 'Apache-2.0');
  assert.strictEqual(JSON.parse(read('desktop/package.json')).license, 'Apache-2.0');
});

test('NOTICE keeps the original creator attribution and CONTRIBUTING explains it', () => {
  const n = read('NOTICE'), c = read('CONTRIBUTING.md');
  assert.match(n, /H-Med\.tv/); assert.match(n, /About page/); assert.match(n, /must keep this NOTICE/);
  assert.match(c, /about-contributors\.json/); assert.match(c, /original creator/i); assert.match(c, /section 6/);
});

test('the original creator About block exists and the GitHub address is set', () => {
  const cfg = JSON.parse(read('desktop/desktop.config.json'));
  assert.ok(cfg.about && /Hypothetical Medical/.test(cfg.about.title));
  assert.match(cfg.links.github, /^https:\/\/github\.com\/HypotheticalMed\/[\w.-]+$/);
  assert.ok(/LICENSE/.test(JSON.stringify(JSON.parse(read('desktop/package.json')).build.extraResources)), 'LICENSE and NOTICE travel inside the exe');
});
