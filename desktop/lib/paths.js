'use strict';
const fs = require('fs');
const path = require('path');

/**
 * dev:       backendDir = workspace = the project root (parent of /desktop). Commands run exactly like `npm run ...`.
 * packaged:  backendDir = <resources>/backend (read-only code), workspace = <userData>/workspace (config, assets, exports).
 * CAP_PROJECT_ROOT overrides both (used by tests and for pointing the app at another checkout).
 */
function resolveEnvironment(app) {
  const override = process.env.CAP_PROJECT_ROOT;
  if (override) {
    const root = path.resolve(override);
    return { packaged: false, backendDir: root, workspace: root, engineDir: null };
  }
  if (app.isPackaged) {
    return {
      packaged: true,
      backendDir: path.join(process.resourcesPath, 'backend'),
      workspace: path.join(app.getPath('userData'), 'workspace'),
      engineDir: path.join(process.resourcesPath, 'engine'),
    };
  }
  const root = path.resolve(__dirname, '..', '..');
  return { packaged: false, backendDir: root, workspace: root, engineDir: null };
}

function findFirstExisting(base, candidates) {
  for (const c of candidates) {
    const p = path.join(base, c);
    if (fs.existsSync(p)) return p;
  }
  return null;
}

const SECRET = /(^|\/)(config\.json|\.env.*|.*\.(key|pem|bak))$/i;

function copyMissing(srcDir, dstDir) {
  if (!fs.existsSync(srcDir)) return;
  for (const e of fs.readdirSync(srcDir, { withFileTypes: true })) {
    const src = path.join(srcDir, e.name);
    const dst = path.join(dstDir, e.name);
    if (SECRET.test(e.name)) continue;
    if (e.isDirectory()) { copyMissing(src, dst); continue; }
    if (!fs.existsSync(dst)) { fs.mkdirSync(path.dirname(dst), { recursive: true }); fs.copyFileSync(src, dst); }
  }
}

/** Packaged mode: make the workspace writable and seed default config files from the bundled backend. */
function ensureWorkspace(env, cfg) {
  fs.mkdirSync(env.workspace, { recursive: true });
  fs.mkdirSync(path.join(env.workspace, cfg.assetsDir), { recursive: true });
  fs.mkdirSync(path.join(env.workspace, cfg.resolveExportDir), { recursive: true });
  if (env.workspace === env.backendDir) return;
  for (const d of cfg.seedDirs || []) copyMissing(path.join(env.backendDir, d), path.join(env.workspace, d));
  for (const candidates of Object.values(cfg.configFiles)) {
    for (const rel of candidates) {
      const src = path.join(env.backendDir, rel);
      const dst = path.join(env.workspace, rel);
      if (fs.existsSync(src) && !fs.existsSync(dst)) {
        fs.mkdirSync(path.dirname(dst), { recursive: true });
        fs.copyFileSync(src, dst);
        break;
      }
    }
  }
}

module.exports = { resolveEnvironment, ensureWorkspace, findFirstExisting };
