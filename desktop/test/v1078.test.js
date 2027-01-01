'use strict';
// 1.0.78: Script Studio wiring (renderer ids, IPC channels, preload bridge) stays consistent.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const read = (p) => fs.readFileSync(path.join(__dirname, '..', p), 'utf8');
const html = read('renderer/index.html');
const app = read('renderer/app.js');
const main = read('main.js');
const preload = read('preload.js');

test('every id the Studio code looks up exists in the page', () => {
  const ids = [...app.matchAll(/\$\('((?:st|chk|rec)-[a-z-]+|script-cue-note)'\)/g)].map((m) => m[1]);
  assert.ok(ids.length > 10);
  for (const id of new Set(ids)) assert.ok(html.includes(`id="${id}"`), `missing id ${id}`);
});

test('every Studio IPC channel is handled in main and exposed in preload', () => {
  for (const ch of ['studio:preview', 'studio:open', 'studio:import', 'studio:save', 'studio:sample', 'studio:explainer', 'ui:get', 'ui:set']) {
    assert.ok(main.includes(`handle('${ch}'`), `main is missing ${ch}`);
    assert.ok(preload.includes(`'${ch}'`), `preload is missing ${ch}`);
  }
});

test('creator tools and recording mode default to off', () => {
  assert.ok(/id="st-creator"[^>]*class="[^"]*hidden/.test(html) || /class="[^"]*hidden[^"]*"[^>]*id="st-creator"/.test(html));
  assert.ok(/rec-banner[^>]*hidden/.test(html));
  assert.ok(!/id="chk-creator"[^>]*checked/.test(html) && !/id="chk-rec"[^>]*checked/.test(html));
});

test('the explainer folder is ignored by git and never shipped in the installer', () => {
  const root = path.join(__dirname, '..', '..');
  assert.ok(/^explainer\/?$/m.test(fs.readFileSync(path.join(root, '.gitignore'), 'utf8')));
  assert.ok(!read('package.json').includes('explainer'));
});

test('the cue-script detector sees cues and ignores plain scripts', () => {
  const m = main.match(/const CUE_RE = (\/.*\/[a-z]*);/);
  assert.ok(m);
  const re = eval(m[1]); // eslint-disable-line no-eval
  assert.ok(re.test('Hello\n[AT 0:10]\nLine'));
  assert.ok(!re.test('Hello there.\n[whispers] soft\nbye'));
});
