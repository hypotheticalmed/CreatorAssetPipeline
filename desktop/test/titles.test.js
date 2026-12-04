'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { titlesDir, installTitles } = require('../lib/titles');

test('titlesDir per OS', () => {
  assert.match(titlesDir('win32', { APPDATA: 'C:\\U\\AppData\\Roaming' }, 'C:\\U').replace(/\\/g, '/'), /Roaming\/Blackmagic Design\/DaVinci Resolve\/Support\/Fusion\/Templates\/Edit\/Titles$/);
  assert.match(titlesDir('darwin', {}, '/Users/a'), /Library\/Application Support\/Blackmagic Design/);
});

test('installTitles copies only .setting files into a CAP folder and keeps existing ones', () => {
  const src = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-t-src-'));
  const dest = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-t-dst-'));
  fs.writeFileSync(path.join(src, 'a.setting'), '{}');
  fs.writeFileSync(path.join(src, 'a.svg'), '<svg/>');
  fs.mkdirSync(path.join(dest, 'CAP'));
  fs.writeFileSync(path.join(dest, 'CAP', 'mine.setting'), 'x');
  const r = installTitles(src, { dest, projectName: 'My Video: Part 1' });
  assert.strictEqual(r.copied, 1);
  assert.deepStrictEqual(fs.readdirSync(path.join(dest, 'CAP', 'My Video_ Part 1')), ['a.setting']);
  assert.deepStrictEqual(fs.readdirSync(path.join(dest, 'CAP')).sort(), ['My Video_ Part 1', 'mine.setting']);
  assert.strictEqual(installTitles(path.join(src, 'nope'), { dest }).copied, 0);
});

test('scanAssets flags SVGs that have a mating .setting', () => {
  const { scanAssets } = require('../lib/assets');
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-t-as-'));
  fs.writeFileSync(path.join(d, '001_a.svg'), '<svg/>'); fs.writeFileSync(path.join(d, '001_a.setting'), '{}');
  fs.writeFileSync(path.join(d, '002_b.svg'), '<svg/>');
  const m = Object.fromEntries(scanAssets(d).map((a) => [a.stem, a.hasSetting]));
  assert.deepStrictEqual(m, { '001_a': true, '002_b': false });
});
