'use strict';
const fs = require('fs');
const path = require('path');

function scanShotFolder(folder, pattern) {
  const re = new RegExp(pattern, 'i');
  const entries = fs.readdirSync(folder, { withFileTypes: true }).filter((e) => e.isFile());
  const shots = [];
  const skipped = [];
  for (const e of entries) {
    if (!/\.txt$/i.test(e.name)) continue;
    (re.test(e.name) ? shots : skipped).push(e.name);
  }
  shots.sort();
  return { folder, count: shots.length, shots, skipped };
}

module.exports = { scanShotFolder, stemOf: (f) => f.replace(/\.[^.]+$/, '') };
