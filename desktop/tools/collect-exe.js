#!/usr/bin/env node
// After a build, copy the finished exe to <project>/dist/ so it is easy to find.
const fs = require('fs');
const path = require('path');

const release = path.resolve(__dirname, '..', 'release');
const target = path.resolve(__dirname, '..', '..', 'dist');
const wanted = fs.existsSync(release) ? fs.readdirSync(release).filter((f) => /\.exe$/i.test(f) && !/uninstall/i.test(f)) : [];
if (!wanted.length) { console.error('No .exe found in desktop/release. The build may have failed above.'); process.exit(1); }
fs.mkdirSync(target, { recursive: true });
for (const f of wanted) {
  fs.copyFileSync(path.join(release, f), path.join(target, f));
  console.log('Built: ' + path.join(target, f));
}
