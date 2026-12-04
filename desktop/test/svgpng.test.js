'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
const { parseSize, targetSize, buildMedia } = require('../lib/svgpng');

test('size comes from viewBox, then width/height, then 1920x1080', () => {
  assert.deepEqual(parseSize('<svg viewBox="0 0 1000 500">'), { w: 1000, h: 500 });
  assert.deepEqual(parseSize('<svg width="800" height="450px">'), { w: 800, h: 450 });
  assert.deepEqual(parseSize('<svg>'), { w: 1920, h: 1080 });
  assert.deepEqual(targetSize(1000, 500), { W: 1920, H: 960 });
});

const PNG = Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), Buffer.alloc(100, 1)]);
const fakeRender = async () => 'data:image/png;base64,' + PNG.toString('base64');

test('buildMedia renders SVGs, copies raster PNGs (which win), skips unrelated files and reruns cheaply', async () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-png-'));
  const dest = path.join(d, 'resolve_media');
  fs.writeFileSync(path.join(d, '001_00-00-00_a.svg'), '<svg viewBox="0 0 1920 1080"></svg>');
  fs.writeFileSync(path.join(d, '002_00-00-05_b.svg'), '<svg></svg>');
  fs.writeFileSync(path.join(d, '002_00-00-05_b.png'), PNG);          // raster exists for 002
  fs.writeFileSync(path.join(d, 'logo.svg'), '<svg></svg>');           // not a shot file
  const r1 = await buildMedia({ srcDir: d, destDir: dest, render: fakeRender });
  assert.equal(r1.converted, 1); assert.equal(r1.copied, 1); assert.deepEqual(r1.failed, []);
  assert.deepEqual(fs.readdirSync(dest).sort(), ['001_00-00-00_a.png', '002_00-00-05_b.png']);
  const r2 = await buildMedia({ srcDir: d, destDir: dest, render: fakeRender });
  assert.equal(r2.converted, 0); assert.equal(r2.upToDate, 2);
});

test('a render failure is reported per file and does not stop the rest', async () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-png-'));
  fs.writeFileSync(path.join(d, '001_00-00-00_a.svg'), '<svg></svg>');
  fs.writeFileSync(path.join(d, '002_00-00-05_b.svg'), '<svg></svg>');
  let n = 0;
  const r = await buildMedia({ srcDir: d, destDir: path.join(d, 'm'), render: async () => { if (++n === 1) throw new Error('boom'); return 'data:image/png;base64,' + PNG.toString('base64'); } });
  assert.equal(r.converted, 1); assert.equal(r.failed.length, 1); assert.equal(r.failed[0].error, 'boom');
});
