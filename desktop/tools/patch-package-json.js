#!/usr/bin/env node
/**
 * Adds the desktop scripts to your project's package.json WITHOUT touching your existing scripts.
 *   node desktop/tools/patch-package-json.js [path/to/package.json] [--force]
 * A backup is written to package.json.bak-desktop the first time.
 */
const fs = require('fs');
const path = require('path');

const args = process.argv.slice(2);
const argvForce = args.includes('--force');
const target = path.resolve(args.find((a) => !a.startsWith('--')) || path.join(__dirname, '..', '..', 'package.json'));

const SCRIPTS = {
  desktop: 'node desktop/tools/ensure-deps.js && npm --prefix desktop start',
  'build:exe': 'node desktop/tools/ensure-deps.js --builder && npm --prefix desktop run dist:portable && node desktop/tools/collect-exe.js',
  'build:installer': 'node desktop/tools/ensure-deps.js --builder && npm --prefix desktop run dist:installer && node desktop/tools/collect-exe.js',
  'desktop:test': 'npm --prefix desktop test',
};

function patch(pkgPath, force = argvForce) {
  if (!fs.existsSync(pkgPath)) throw new Error('package.json not found: ' + pkgPath);
  const raw = fs.readFileSync(pkgPath, 'utf8');
  const pkg = JSON.parse(raw.replace(/^\uFEFF/, ''));
  pkg.scripts = pkg.scripts || {};
  const added = [], skipped = [], replaced = [];
  for (const [k, v] of Object.entries(SCRIPTS)) {
    if (!(k in pkg.scripts)) { pkg.scripts[k] = v; added.push(k); }
    else if (pkg.scripts[k] === v) skipped.push(k + ' (already set)');
    else if (force) { replaced.push(k + '  was: ' + pkg.scripts[k]); pkg.scripts[k] = v; }
    else skipped.push(k + ' (you already have one; use --force to replace)');
  }
  const bak = pkgPath + '.bak-desktop';
  if ((added.length || replaced.length) && !fs.existsSync(bak)) fs.writeFileSync(bak, raw);
  const indent = /^\{\r?\n(\s+)"/.exec(raw);
  fs.writeFileSync(pkgPath, JSON.stringify(pkg, null, indent ? indent[1] : 2) + '\n');
  return { added, skipped, replaced };
}

if (require.main === module) {
  try {
    const r = patch(target);
    console.log('Patched ' + target);
    r.added.forEach((x) => console.log('  + ' + x));
    r.replaced.forEach((x) => console.log('  ~ ' + x));
    r.skipped.forEach((x) => console.log('  - skipped ' + x));
    console.log('\nNext: npm run desktop   (development)   |   npm run build:exe   (Windows exe)');
  } catch (e) { console.error('Error: ' + e.message); process.exit(1); }
}
module.exports = { patch, SCRIPTS };
