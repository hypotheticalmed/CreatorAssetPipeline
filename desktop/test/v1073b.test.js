'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
const { scanAssets } = require('../lib/assets');
const { buildMedia } = require('../lib/svgpng');

test('a -rasterized png represents the shot in the gallery; svg and its own png are kept on disk', async () => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-r-'));
  const s = '001_00-00-00_a';
  fs.writeFileSync(path.join(d, s + '.svg'), '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 9"/>');
  fs.writeFileSync(path.join(d, s + '-rasterized.png'), Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3]));
  fs.writeFileSync(path.join(d, s + '-rasterized.meta.json'), JSON.stringify({ raster: { model: 'm' } }));
  const a = scanAssets(d);
  assert.strictEqual(a.length, 1);
  assert.strictEqual(a[0].stem, s); assert.strictEqual(a[0].rasterized, true); assert.strictEqual(a[0].hasSvg, true);
  assert.strictEqual(a[0].file, s + '-rasterized.png'); assert.strictEqual(a[0].raster.model, 'm');
  const dest = path.join(d, 'resolve_media');
  const fakeRender = async () => 'data:image/png;base64,' + Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47]), Buffer.alloc(100)]).toString('base64');
  const r = await buildMedia({ srcDir: d, destDir: dest, render: fakeRender });
  assert.ok(fs.existsSync(path.join(dest, s + '.png')), 'the svg still gets its own png');
  assert.ok(fs.existsSync(path.join(dest, s + '-rasterized.png')), 'the rasterized png is copied too');
  assert.strictEqual(r.failed.length, 0);
});
