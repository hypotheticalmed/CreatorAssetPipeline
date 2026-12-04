'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { resolveProject, rootOf, processedOf, mediaOf } = require('../lib/project');
const { listShots } = require('../lib/shotlist');
const PAT = '^\\d+_\\d{2}-\\d{2}-\\d{2}_.+\\.txt$';
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'cap-proj-'));

test('rootOf / mediaOf / processedOf accept the root or either subfolder', () => {
  const r = path.join(path.sep, 'x', 'proj');
  for (const p of [r, path.join(r, 'CAP_Media'), path.join(r, 'CAP_Processed')]) {
    assert.strictEqual(rootOf(p), r); assert.strictEqual(mediaOf(p), path.join(r, 'CAP_Media')); assert.strictEqual(processedOf(p), path.join(r, 'CAP_Processed'));
  }
});

test('old layout is COPIED into CAP_Media / CAP_Processed and originals stay', () => {
  const d = tmp();
  for (const f of ['001_00-00-00_a.txt', '001_00-00-00_a.svg', '001_00-00-00_a.meta.json', 'master_shot_list.csv', 'notes.txt']) fs.writeFileSync(path.join(d, f), 'x');
  const r = resolveProject(d, PAT);
  assert.deepStrictEqual(r.migrated, { shots: 1, assets: 2, docs: 1 });
  assert.ok(fs.existsSync(path.join(d, 'CAP_Media', '001_00-00-00_a.svg')) && fs.existsSync(path.join(d, 'CAP_Processed', 'master_shot_list.csv')));
  assert.ok(fs.existsSync(path.join(d, '001_00-00-00_a.txt')), 'original untouched');
  assert.ok(!fs.existsSync(path.join(d, 'CAP_Media', 'notes.txt')), 'unrelated files are not copied');
  assert.deepStrictEqual(resolveProject(d, PAT).migrated, { shots: 0, assets: 0, docs: 0 }, 'second look copies nothing');
});

test('choosing CAP_Media directly works, and a new folder is not created for an empty one', () => {
  const d = tmp();
  const r = resolveProject(d, PAT);
  assert.strictEqual(r.hasMedia, false); assert.ok(!fs.existsSync(path.join(d, 'CAP_Media')));
  fs.mkdirSync(path.join(d, 'CAP_Media'));
  assert.strictEqual(resolveProject(path.join(d, 'CAP_Media'), PAT).root, d);
});

test('listShots reads helper files from the sibling CAP_Processed', () => {
  const d = tmp(); fs.mkdirSync(path.join(d, 'CAP_Media')); fs.mkdirSync(path.join(d, 'CAP_Processed'));
  fs.writeFileSync(path.join(d, 'CAP_Media', '001_00-00-00_a.txt'), 'Shot name: a\n');
  fs.writeFileSync(path.join(d, 'CAP_Processed', '_style.txt'), 'Style: warm\n');
  fs.writeFileSync(path.join(d, 'CAP_Processed', 'sources.txt'), 's');
  const r = listShots(path.join(d, 'CAP_Media'), PAT);
  assert.strictEqual(r.shots.length, 1); assert.strictEqual(r.extras.style, 'warm'); assert.ok(r.extras.hasSources && r.extras.hasStyle);
});
