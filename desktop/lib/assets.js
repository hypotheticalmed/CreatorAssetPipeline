'use strict';
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

const IMAGE_EXT = { '.svg': 'SVG', '.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG' };

function readJsonSafe(p) {
  try { return JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '')); } catch (e) { return null; }
}

function writeJsonAtomic(p, data) {
  const tmp = p + '.tmp-' + process.pid;
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2) + '\n', 'utf8');
  fs.renameSync(tmp, p);
}

function pick(obj, keys, fallback = null) {
  if (!obj) return fallback;
  for (const k of keys) if (obj[k] !== undefined && obj[k] !== null) return obj[k];
  return fallback;
}

/** NNN_HH-MM-SS_slug -> slug (used only when no meta.json says what the visual type is) */
function slugOf(stem) {
  const m = /^\d+_\d{2}-\d{2}-\d{2}_(.+)$/.exec(stem);
  return (m ? m[1] : stem).toLowerCase();
}

function inferVisualType(stem, meta) {
  const v = pick(meta, ['visual_type', 'visualType', 'type']);
  if (v) return String(v).toLowerCase();
  const slug = slugOf(stem);
  for (const t of ['timeline', 'chart', 'graph', 'infographic', 'headline', 'title', 'lower-third', 'diagram', 'map']) {
    if (slug.includes(t)) return t === 'headline' ? 'news-headline' : t === 'title' ? 'title-card' : t;
  }
  return 'image';
}

/** One card per shot: when a rasterized PNG sits beside its SVG, the PNG is shown (it is what Resolve will use) and the SVG is kept as hasSvg. */
function scanAssets(assetsDir) {
  if (!fs.existsSync(assetsDir)) return [];
  const out = [];
  const names = fs.readdirSync(assetsDir);
  const svgStems = new Set(names.filter((n) => /\.svg$/i.test(n)).map((n) => n.replace(/\.svg$/i, '')));
  const pngStems = new Set(names.filter((n) => /\.png$/i.test(n)).map((n) => n.replace(/\.png$/i, '')));
  const RS = '-rasterized';                                        // <stem>-rasterized.png: made by Rasterize from the prompt; the SVG is kept
  const rastOf = new Set([...pngStems].filter((s) => s.endsWith(RS)).map((s) => s.slice(0, -RS.length)));
  for (const name of names) {
    const ext = path.extname(name).toLowerCase();
    if (!IMAGE_EXT[ext]) continue;
    const full = path.join(assetsDir, name);
    let st;
    try { st = fs.statSync(full); } catch (e) { continue; }
    if (!st.isFile()) continue;
    let stem = path.basename(name, path.extname(name));
    const isRast = ext === '.png' && stem.endsWith(RS) && /^\d/.test(stem);
    if (isRast) stem = stem.slice(0, -RS.length);
    else if (ext === '.png' && rastOf.has(stem)) continue;       // the SVG's own PNG sits behind the rasterized one
    if (ext === '.svg' && (pngStems.has(stem) || rastOf.has(stem))) continue;          // the raster PNG represents this shot
    const meta = readJsonSafe(path.join(assetsDir, stem + (isRast ? RS : '') + '.meta.json')) || readJsonSafe(path.join(assetsDir, stem + '.meta.json'));
    const score = readJsonSafe(path.join(assetsDir, stem + '.score.json'));
    const visualType = inferVisualType(stem, meta);
    const slug = slugOf(stem);
    const rating = pick(score, ['rating', 'stars']);
    const used = pick(score, ['used', 'usedInResolve', 'used_in_resolve']);
    out.push({
      stem,
      file: name,
      path: full,
      url: pathToFileURL(full).href + '?v=' + Math.round(st.mtimeMs),
      ext: ext.slice(1),
      kind: IMAGE_EXT[ext],
      visualType,
      isChart: visualType === 'chart' || visualType === 'graph' || slug.includes('chart') || slug.includes('graph'),
      isTimeline: visualType === 'timeline' || slug.includes('timeline'),
      rating: Number.isInteger(rating) && rating >= 1 && rating <= 5 ? rating : null,
      used: typeof used === 'boolean' ? used : null,
      screenTimeSec: pick(score, ['screen_time_sec', 'screenTimeSec', 'screenTime']),
      notes: pick(score, ['notes'], ''),
      generator: pick(meta, ['generator'], null),
      hasSvg: svgStems.has(stem),
      rasterized: isRast || (!!(meta && meta.raster) && ext === '.png'),
      raster: ext === '.png' && meta && meta.raster ? meta.raster : (isRast ? {} : null),
      hasSetting: svgStems.has(stem) && fs.existsSync(path.join(assetsDir, stem + '.setting')),
      mtime: st.mtimeMs,
      size: st.size,
    });
  }
  out.sort((a, b) => a.stem.localeCompare(b.stem));
  return out;
}

/** Updates ONLY the rating field; every other key in the score file is preserved. rating 0/null clears it. */
function setRating(assetsDir, stem, rating) {
  if (typeof stem !== 'string' || !stem || stem !== path.basename(stem) || /[\\/]/.test(stem)) throw new Error('Invalid asset name');
  const r = rating === null || rating === 0 ? null : Number(rating);
  if (r !== null && !(Number.isInteger(r) && r >= 1 && r <= 5)) throw new Error('Rating must be 1-5');
  const p = path.join(assetsDir, stem + '.score.json');
  const current = readJsonSafe(p) || { rating: null, used: null, screen_time_sec: null, notes: '' };
  if ('stars' in current && !('rating' in current)) current.stars = r; else current.rating = r;
  writeJsonAtomic(p, current);
  return { stem, rating: r };
}

/** Stems whose asset file was written at/after sinceMs (used for live "assets generated" counting). */
function generatedSince(assetsDir, sinceMs) {
  const stems = new Set();
  if (!fs.existsSync(assetsDir)) return stems;
  for (const name of fs.readdirSync(assetsDir)) {
    const ext = path.extname(name).toLowerCase();
    if (!IMAGE_EXT[ext]) continue;
    try {
      if (fs.statSync(path.join(assetsDir, name)).mtimeMs >= sinceMs) stems.add(path.basename(name, path.extname(name)));
    } catch (e) { /* file vanished */ }
  }
  return stems;
}

module.exports = { scanAssets, setRating, generatedSince, readJsonSafe, writeJsonAtomic, inferVisualType };
