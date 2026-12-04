'use strict';
/** SVG -> PNG for DaVinci Resolve (it cannot import .svg into the Media Pool or an Edit timeline).
 *  Rendering is done by Chromium (already inside Electron), so no extra software is needed. */
const fs = require('fs');
const path = require('path');

const SHOT_RE = /^\d+_\d{2}-\d{2}-\d{2}_.+/;

function parseSize(svg) {
  const head = (/<svg\b[^>]*>/i.exec(svg) || [''])[0];
  const vb = /viewBox\s*=\s*["']\s*([-\d.]+)[\s,]+([-\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)/i.exec(head);
  if (vb && +vb[3] > 0 && +vb[4] > 0) return { w: +vb[3], h: +vb[4] };
  const w = /\swidth\s*=\s*["']([\d.]+)(?:px)?["']/i.exec(head);
  const h = /\sheight\s*=\s*["']([\d.]+)(?:px)?["']/i.exec(head);
  if (w && h && +w[1] > 0 && +h[1] > 0) return { w: +w[1], h: +h[1] };
  return { w: 1920, h: 1080 };
}

/** Output pixels: 1920 wide, same aspect, never taller than 4320. */
function targetSize(w, h) {
  const W = 1920;
  const H = Math.min(4320, Math.max(1, Math.round((W * h) / w)));
  return { W, H };
}

/** Make the folder of Resolve-importable PNGs: raster PNG assets are copied, SVGs are rendered. Raster wins over SVG. */
async function buildMedia({ srcDir, destDir, render, force = false }) {
  const res = { converted: 0, copied: 0, upToDate: 0, failed: [], destDir };
  if (!srcDir || !fs.existsSync(srcDir)) return res;
  fs.mkdirSync(destDir, { recursive: true });
  const names = fs.readdirSync(srcDir);
  const stat = (p) => { try { return fs.statSync(p); } catch (e) { return null; } };
  const rasters = new Set();
  for (const n of names) {
    if (!/\.png$/i.test(n) || !SHOT_RE.test(n)) continue;
    const stem = n.replace(/\.png$/i, '');
    rasters.add(stem);
    const src = path.join(srcDir, n); const dst = path.join(destDir, n);
    const d = stat(dst);
    if (force || !d || d.mtimeMs < stat(src).mtimeMs) { fs.copyFileSync(src, dst); res.copied++; } else res.upToDate++;
  }
  for (const n of names) {
    if (!/\.svg$/i.test(n) || !SHOT_RE.test(n)) continue;
    const stem = n.replace(/\.svg$/i, '');
    if (rasters.has(stem)) continue;
    const src = path.join(srcDir, n); const dst = path.join(destDir, stem + '.png');
    const d = stat(dst);
    if (!force && d && d.mtimeMs >= stat(src).mtimeMs) { res.upToDate++; continue; }
    try {
      const svg = fs.readFileSync(src, 'utf8');
      const { w, h } = parseSize(svg);
      const { W, H } = targetSize(w, h);
      const dataUrl = await render(svg, W, H);
      const b64 = String(dataUrl).replace(/^data:image\/png;base64,/, '');
      const buf = Buffer.from(b64, 'base64');
      if (buf.length < 80 || buf.readUInt32BE(0) !== 0x89504e47) throw new Error('renderer returned no image');
      fs.writeFileSync(dst, buf);
      res.converted++;
    } catch (e) { res.failed.push({ file: n, error: e.message }); }
  }
  return res;
}

/** Hidden Chromium window that draws an SVG onto a canvas and returns a PNG data URL. */
async function makeRenderer(BrowserWindow) {
  const win = new BrowserWindow({ show: false, width: 800, height: 600, webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false, backgroundThrottling: false } });
  await win.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent('<!doctype html><meta charset="utf-8"><body></body>'));
  const render = (svg, W, H) => win.webContents.executeJavaScript(`(async () => {
    const img = new Image();
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(${JSON.stringify(svg)});
    await img.decode();
    const c = document.createElement('canvas'); c.width = ${W}; c.height = ${H};
    c.getContext('2d').drawImage(img, 0, 0, ${W}, ${H});
    return c.toDataURL('image/png');
  })()`);
  return { render, close: () => { try { win.destroy(); } catch (e) { /* ignore */ } } };
}

module.exports = { parseSize, targetSize, buildMedia, makeRenderer, SHOT_RE };
