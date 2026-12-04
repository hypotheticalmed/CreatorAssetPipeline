'use strict';
/** Reads the shot files (NNN_HH-MM-SS_slug.txt) for the Shotlist page. Same layout the engine's parser accepts. */
const fs = require('fs');
const path = require('path');
const { MEDIA, PROCESSED } = require('./project');

const HEADER = /^\s*(shot name|name|time|visual type|fallback|why|script|style|ai prompt|prompt|facts|sources|notes)\s*:\s*(.*)$/i;
const ALIAS = { 'shot name': 'name', name: 'name', time: 'time', 'visual type': 'visualType', fallback: 'fallback', why: 'why', script: 'script', style: 'style', 'ai prompt': 'prompt', prompt: 'prompt', facts: 'facts', sources: 'sources', notes: 'notes' };
const SCRIPT_EXT = ['.txt', '.md', '.markdown', '.text', '.docx', '.pdf', '.doc'];

function parseShotText(text, stem) {
  const lines = String(text).replace(/^﻿/, '').replace(/\r\n?/g, '\n').split('\n');
  const f = {};
  let cur = null;
  for (const line of lines) {
    const m = HEADER.exec(line);
    if (m) { cur = ALIAS[m[1].toLowerCase()]; f[cur] = f[cur] || []; if (m[2].trim()) f[cur].push(m[2].trim()); } else if (cur) f[cur].push(line.replace(/\s+$/, ''));
  }
  const get = (k) => (f[k] || []).join('\n').trim();
  const t = /(\d{1,2}:\d{2}:\d{2})\s*(?:-|–|—|to)\s*(\d{1,2}:\d{2}:\d{2})/.exec(get('time'));
  const notes = get('notes');
  const needs = /needs sourced asset\s*:\s*(.*)/i.exec(notes);
  const idx = /^(\d+)_/.exec(stem);
  return {
    stem, index: idx ? parseInt(idx[1], 10) : null, start: t ? t[1] : '', end: t ? t[2] : '',
    visualType: get('visualType'), why: get('why'), script: get('script'), style: get('style'), prompt: get('prompt'),
    notes, needsSourced: needs ? needs[1].trim() || 'yes' : '',
  };
}

function listShots(folder, pattern) {
  if (!folder || !fs.existsSync(folder)) return { folder, shots: [], extras: {} };
  const re = new RegExp(pattern, 'i');
  const names = fs.readdirSync(folder).filter((n) => /\.txt$/i.test(n) && re.test(n)).sort();
  const shots = names.map((n) => {
    try { return { file: n, ...parseShotText(fs.readFileSync(path.join(folder, n), 'utf8'), n.replace(/\.txt$/i, '')) }; } catch (e) { return { file: n, stem: n.replace(/\.txt$/i, ''), error: e.message }; }
  });
  // helper files live in the sibling CAP_Processed folder (0.7.9 layout); older projects keep them beside the shots
  const docs = path.basename(folder) === MEDIA ? path.join(path.dirname(folder), PROCESSED) : folder;
  const has = (n) => fs.existsSync(path.join(docs, n)) || fs.existsSync(path.join(folder, n));
  const docPath = (n) => (fs.existsSync(path.join(docs, n)) ? path.join(docs, n) : path.join(folder, n));
  let style = '';
  try { style = fs.readFileSync(docPath('_style.txt'), 'utf8').replace(/^\s*style\s*:\s*/i, '').trim(); } catch (e) { /* none */ }
  return { folder, shots, extras: { style, hasCsv: has('master_shot_list.csv'), hasScript: has('script.txt'), hasSources: has('sources.txt'), hasStyle: has('_style.txt') } };
}

module.exports = { parseShotText, listShots, SCRIPT_EXT };
