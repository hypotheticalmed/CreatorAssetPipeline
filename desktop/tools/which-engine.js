#!/usr/bin/env node
/** Tells you which engine a folder contains.   node desktop/tools/which-engine.js [folder] */
const fs = require('fs');
const path = require('path');
const dir = path.resolve(process.argv[2] || process.cwd());
const py = fs.existsSync(path.join(dir, 'src', 'cap', '__init__.py'));
const pkgPath = path.join(dir, 'package.json');
const pkg = fs.existsSync(pkgPath) ? JSON.parse(fs.readFileSync(pkgPath, 'utf8').replace(/^\uFEFF/, '')) : null;
const npmEngine = !!(pkg && pkg.scripts && (pkg.scripts.generate || pkg.scripts.parse) && (fs.existsSync(path.join(dir, 'src', 'cli.ts')) || fs.existsSync(path.join(dir, 'src', 'cli.js'))));
console.log(`Folder: ${dir}`);
if (py) {
  const v = /__version__\s*=\s*"([^"]+)"/.exec(fs.readFileSync(path.join(dir, 'src', 'cap', '__init__.py'), 'utf8'));
  console.log(`FOUND  Python engine ${v ? 'v' + v[1] : ''}  (src/cap)  -> dashboard profile: python (default)`);
  if (v && !/^0\.[2-9]|^[1-9]/.test(v[1])) console.log('       This is an OLD engine. Use the latest package (v0.3+): it has the live model picker, retry on "Gemini busy", --out, brand toggle, selftest.');
}
if (npmEngine) console.log('FOUND  npm/TypeScript engine (package.json + src/cli.ts)  -> set "engine": "npm" in desktop/desktop.config.json');
if (!py && !npmEngine) console.log('NOT FOUND  neither the Python engine (src\\cap) nor an npm engine (package.json + src\\cli.ts).\n           You are probably in the wrong folder.');
if (py && npmEngine) console.log('NOTE   both engines are here; the dashboard uses the Python one unless you set "engine": "npm".');
