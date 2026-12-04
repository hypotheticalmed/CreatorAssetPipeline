'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
const { parseShotText, listShots } = require('../lib/shotlist');

const SAMPLE = `028_00-04-38_ocean-wave-metaphor
Time: 00:04:38 - 00:05:00
Visual type: stock or AI-generated video
Why: Metaphor.
Notes: Needs sourced asset: real logo

Script:
[HOST]
We plan to gain hundreds.

Style: clean documentary style

AI prompt:
Wide shot of waves, 6 seconds
`;

test('parses the example shot file layout', () => {
  const s = parseShotText(SAMPLE, '028_00-04-38_ocean-wave-metaphor');
  assert.equal(s.index, 28); assert.equal(s.start, '00:04:38'); assert.equal(s.end, '00:05:00');
  assert.equal(s.visualType, 'stock or AI-generated video');
  assert.equal(s.script, '[HOST]\nWe plan to gain hundreds.');
  assert.equal(s.prompt, 'Wide shot of waves, 6 seconds');
  assert.equal(s.needsSourced, 'real logo');
});

test('listShots ignores helper files and reads _style.txt', () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-sl-'));
  fs.writeFileSync(path.join(d, '028_00-04-38_x.txt'), SAMPLE);
  fs.writeFileSync(path.join(d, 'script.txt'), 'x');
  fs.writeFileSync(path.join(d, '_style.txt'), 'Style: warm\n');
  const r = listShots(d, '^\\d+_\\d{2}-\\d{2}-\\d{2}_.+\\.txt$');
  assert.equal(r.shots.length, 1); assert.equal(r.extras.style, 'warm'); assert.ok(r.extras.hasScript);
});
