'use strict';
const fs = require('fs');
const path = require('path');

const BASE = path.join(__dirname, '..', 'desktop.config.json');

function readJson(p) {
  return JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, ''));
}

function merge(a, b) {
  if (Array.isArray(a) || Array.isArray(b) || typeof a !== 'object' || typeof b !== 'object' || !a || !b) return b === undefined ? a : b;
  const out = { ...a };
  for (const k of Object.keys(b)) out[k] = merge(a[k], b[k]);
  return out;
}

/**
 * Bundled adapter config, optionally overridden by <workspace>/desktop.config.json.
 * The "engine" (python | npm) selects a profile that is merged over the shared settings.
 * Order: explicit argument, env CAP_ENGINE, config "engine", default python.
 */
function loadAdapterConfig(workspace, engineOverride) {
  let cfg = readJson(BASE);
  const override = workspace && path.join(workspace, 'desktop.config.json');
  if (override && fs.existsSync(override)) {
    try { cfg = merge(cfg, readJson(override)); } catch (e) { /* ignore a broken override, keep defaults */ }
  }
  const engine = engineOverride || process.env.CAP_ENGINE || cfg.engine || 'python';
  const { profiles = {}, ...shared } = cfg;
  const out = merge(shared, profiles[engine] || {});
  out.engine = engine;
  return out;
}

module.exports = { loadAdapterConfig, readJson, merge };
