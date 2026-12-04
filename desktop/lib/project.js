'use strict';
/** Project layout (0.7.9): everything CAP makes lives in two subfolders of the folder the user chose.
 *    CAP_Media/      shot .txt files, SVGs, images, .setting files, sidecars, resolve_media/ (PNG copies for Resolve)
 *    CAP_Processed/  timeline.xml/.edl, markers, subtitles, import notes, master_shot_list.csv, script.txt, sources.txt, _style.txt
 *  A folder in the old layout (shot files loose in it) is COPIED into this layout; the originals are never touched. */
const fs = require('fs');
const path = require('path');

const MEDIA = 'CAP_Media';
const PROCESSED = 'CAP_Processed';
const ASSET_RE = /\.(svg|png|jpe?g|setting)$|\.(meta|score)\.json$|^cap_run_log\.jsonl$/i;
const DOC_NAMES = new Set(['master_shot_list.csv', 'script.txt', 'sources.txt', '_style.txt']);

const rootOf = (p) => { const b = path.basename(p); return b === MEDIA || b === PROCESSED ? path.dirname(p) : p; };
const mediaOf = (p) => path.join(rootOf(p), MEDIA);
const processedOf = (p) => path.join(rootOf(p), PROCESSED);

function copyMissing(from, to) {
  if (fs.existsSync(to)) return false;
  fs.copyFileSync(from, to);
  return true;
}

/** -> { root, media, processed, migrated: { shots, assets, docs } }. Creates folders only when it has something to copy in. */
function resolveProject(chosen, shotPattern) {
  const root = rootOf(chosen);
  const media = path.join(root, MEDIA);
  const processed = path.join(root, PROCESSED);
  const re = new RegExp(shotPattern, 'i');
  const migrated = { shots: 0, assets: 0, docs: 0 };
  let names = [];
  try { names = fs.readdirSync(root, { withFileTypes: true }).filter((e) => e.isFile()).map((e) => e.name); } catch (e) { /* unreadable: nothing to migrate */ }
  if (names.some((n) => /\.txt$/i.test(n) && re.test(n))) {
    fs.mkdirSync(media, { recursive: true });
    fs.mkdirSync(processed, { recursive: true });
    for (const n of names) {
      const src = path.join(root, n);
      if (/\.txt$/i.test(n) && re.test(n)) { if (copyMissing(src, path.join(media, n))) migrated.shots++; }
      else if (ASSET_RE.test(n)) { if (copyMissing(src, path.join(media, n))) migrated.assets++; }
      else if (DOC_NAMES.has(n)) { if (copyMissing(src, path.join(processed, n))) migrated.docs++; }
    }
  }
  return { root, media, processed, hasMedia: fs.existsSync(media), migrated };
}

module.exports = { MEDIA, PROCESSED, rootOf, mediaOf, processedOf, resolveProject };
