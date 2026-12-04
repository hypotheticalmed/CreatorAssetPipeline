'use strict';
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const { readJsonSafe, inferVisualType } = require('./assets');

const STEM = /^(\d+)_(\d{2})-(\d{2})-(\d{2})_(.+)$/;
const IMG = /\.(svg|png|jpe?g)$/i;
const DEFAULT_LAST_SHOT_SEC = 5;

function secs(h, m, s) { return (+h) * 3600 + (+m) * 60 + (+s); }
function hms(t) { t = Math.round(t); return [Math.floor(t / 3600), Math.floor((t % 3600) / 60), t % 60].map((x) => String(x).padStart(2, '0')).join(':'); }

function readShotText(file) {
  try {
    const txt = fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '');
    const vt = /^\s*visual type\s*:\s*(.+)$/im.exec(txt);
    const tm = /^\s*time\s*:\s*(\d{1,2}):(\d{2}):(\d{2})\s*(?:-|–|—|to)\s*(\d{1,2}):(\d{2}):(\d{2})/im.exec(txt);
    return {
      visualTypeRaw: vt ? vt[1].trim() : null,
      end: tm ? secs(tm[4], tm[5], tm[6]) : null,
    };
  } catch (e) { return {}; }
}

/**
 * Builds a timeline from whatever is in the input folder: shot .txt files, existing assets, or both.
 * Order and timing come from the file names (NNN_HH-MM-SS_slug), nothing is generated.
 */
function buildTimeline(inputDir, outputDir) {
  const entries = new Map();
  const ensure = (stem) => {
    const m = STEM.exec(stem);
    if (!m) return null;
    if (!entries.has(stem)) {
      entries.set(stem, { stem, index: +m[1], start: secs(m[2], m[3], m[4]), slug: m[5], hasShot: false, asset: null, end: null, visualTypeRaw: null });
    }
    return entries.get(stem);
  };

  if (inputDir && fs.existsSync(inputDir)) {
    for (const name of fs.readdirSync(inputDir)) {
      const stem = name.replace(/\.[^.]+$/, '');
      if (/\.txt$/i.test(name)) {
        const e = ensure(stem);
        if (e) { e.hasShot = true; Object.assign(e, readShotText(path.join(inputDir, name))); }
      }
    }
  }
  // assets: look in the output folder first, then the input folder
  for (const dir of [outputDir, inputDir]) {
    if (!dir || !fs.existsSync(dir)) continue;
    for (const name of fs.readdirSync(dir)) {
      if (!IMG.test(name)) continue;
      const stem = name.replace(/\.[^.]+$/, '');
      const e = ensure(stem);
      if (e && !e.asset) {
        const full = path.join(dir, name);
        const meta = readJsonSafe(path.join(dir, stem + '.meta.json'));
        e.asset = { file: name, url: pathToFileURL(full).href + '?v=' + Math.round(fs.statSync(full).mtimeMs), visualType: meta && (meta.visual_type || meta.visualType), rasterized: !!(meta && meta.raster) && /\.png$/i.test(name) };
      }
    }
  }

  const list = [...entries.values()].sort((a, b) => a.index - b.index || a.start - b.start);
  list.forEach((e, i) => {
    const next = list[i + 1];
    let end = e.end;
    let estimated = false;
    if (!end || end <= e.start) {
      if (next && next.start > e.start) end = next.start;
      else { end = e.start + DEFAULT_LAST_SHOT_SEC; estimated = true; }
    }
    e.end = end;
    e.estimated = estimated;
    e.duration = end - e.start;
    e.startTc = hms(e.start);
    e.endTc = hms(end);
    const fake = e.asset && e.asset.visualType ? { visual_type: e.asset.visualType } : (e.visualTypeRaw ? { visual_type: e.visualTypeRaw } : null);
    e.visualType = inferVisualType(e.stem, fake);
  });
  const total = list.length ? Math.max(...list.map((e) => e.end)) : 0;
  return {
    entries: list,
    totalSeconds: total,
    totalTc: hms(total),
    counts: { shots: list.length, withShotFile: list.filter((e) => e.hasShot).length, withAsset: list.filter((e) => e.asset).length, missingAsset: list.filter((e) => !e.asset).length },
  };
}

module.exports = { buildTimeline };
