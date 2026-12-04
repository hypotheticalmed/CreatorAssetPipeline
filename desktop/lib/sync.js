'use strict';
const fs = require('fs');
const path = require('path');

const KEEP = /\.(svg|png|jpe?g)$|\.(meta|score)\.json$/i;

function same(a, b) {
  const ra = path.resolve(a), rb = path.resolve(b);
  return process.platform === 'win32' ? ra.toLowerCase() === rb.toLowerCase() : ra === rb;
}

/**
 * One-way copy-if-newer of asset files and their .meta/.score sidecars. Never deletes, never overwrites a newer file, skips identical content.
 * Used when the chosen output folder differs from the folder the backend itself reads and writes.
 */
function syncDir(from, to) {
  if (!from || !to || same(from, to) || !fs.existsSync(from)) return 0;
  fs.mkdirSync(to, { recursive: true });
  let n = 0;
  for (const name of fs.readdirSync(from)) {
    if (!KEEP.test(name)) continue;
    const src = path.join(from, name);
    const dst = path.join(to, name);
    let st;
    try { st = fs.statSync(src); } catch (e) { continue; }
    if (!st.isFile()) continue;
    if (fs.existsSync(dst)) {
      const dt = fs.statSync(dst);
      if (st.mtimeMs <= dt.mtimeMs) continue;                       // destination is as new or newer
      if (st.size === dt.size && st.size < 20 * 1024 * 1024 && fs.readFileSync(src).equals(fs.readFileSync(dst))) continue; // identical content (coarse FS timestamps)
    }
    fs.copyFileSync(src, dst);
    fs.utimesSync(dst, st.atime, st.mtime); // keep timestamps so two-way sync stays stable
    n++;
  }
  return n;
}

module.exports = { syncDir, same };
