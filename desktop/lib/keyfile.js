'use strict';
const fs = require('fs');
const path = require('path');

const MARK = '_cap_desktop_temp';

function target(workspace, cfg) {
  return cfg.keyFile && cfg.keyFile.path ? path.join(workspace, cfg.keyFile.path) : null;
}

/**
 * Installed exe only: some backends read the key from config/config.json. Write it there for the duration of a job,
 * never touching a key file the user placed themselves. Returns true if we wrote it.
 */
function writeTempKey(workspace, backendDir, cfg, key) {
  const p = target(workspace, cfg);
  if (!p || !key || workspace === backendDir) return false;
  let data = {};
  if (fs.existsSync(p)) {
    try { data = JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, '')); } catch (e) { return false; }
    if (data[cfg.keyFile.field] && !data[MARK]) return false;          // user-managed key: leave alone
  }
  data[cfg.keyFile.field] = key;
  data[MARK] = true;
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, JSON.stringify(data, null, 2), 'utf8');
  return true;
}

/** Removes only what writeTempKey added. Safe to call any time (job end, app start, app quit). */
function clearTempKey(workspace, cfg) {
  const p = target(workspace, cfg);
  if (!p || !fs.existsSync(p)) return;
  try {
    const data = JSON.parse(fs.readFileSync(p, 'utf8'));
    if (!data[MARK]) return;
    delete data[cfg.keyFile.field];
    delete data[MARK];
    if (Object.keys(data).length === 0) fs.unlinkSync(p);
    else fs.writeFileSync(p, JSON.stringify(data, null, 2), 'utf8');
  } catch (e) { /* unreadable: leave it */ }
}

module.exports = { writeTempKey, clearTempKey, MARK };
