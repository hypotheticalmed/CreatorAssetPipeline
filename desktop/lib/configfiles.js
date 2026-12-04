'use strict';
const fs = require('fs');
const path = require('path');
const { findFirstExisting } = require('./paths');
const { readJsonSafe, writeJsonAtomic } = require('./assets');

const NAMES = ['project_style', 'approved_sources', 'brand_card'];

function locate(workspace, cfg, name) {
  if (!NAMES.includes(name)) throw new Error('Unknown config: ' + name);
  const candidates = cfg.configFiles[name];
  return findFirstExisting(workspace, candidates) || path.join(workspace, candidates[0]);
}

function readConfig(workspace, cfg, name) {
  const p = locate(workspace, cfg, name);
  if (!fs.existsSync(p)) return { path: p, exists: false, data: {} };
  const raw = fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '');
  try { return { path: p, exists: true, data: JSON.parse(raw) }; }
  catch (e) { return { path: p, exists: true, data: null, error: 'File is not valid JSON: ' + e.message }; }
}

function writeConfig(workspace, cfg, name, data) {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) throw new Error('Config must be a JSON object');
  const p = locate(workspace, cfg, name);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  if (fs.existsSync(p) && !fs.existsSync(p + '.bak')) fs.copyFileSync(p, p + '.bak'); // keep the very first original
  writeJsonAtomic(p, data);
  return p;
}

module.exports = { readConfig, writeConfig, locate, readJsonSafe };
