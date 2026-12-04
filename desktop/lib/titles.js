'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');

/** Where DaVinci Resolve looks for user Titles on this OS. */
function titlesDir(platform = process.platform, env = process.env, home = os.homedir()) {
  if (platform === 'win32') {
    const base = env.APPDATA || path.join(home, 'AppData', 'Roaming');
    return path.join(base, 'Blackmagic Design', 'DaVinci Resolve', 'Support', 'Fusion', 'Templates', 'Edit', 'Titles');
  }
  if (platform === 'darwin') return path.join(home, 'Library', 'Application Support', 'Blackmagic Design', 'DaVinci Resolve', 'Fusion', 'Templates', 'Edit', 'Titles');
  return path.join(home, '.local', 'share', 'DaVinciResolve', 'Fusion', 'Templates', 'Edit', 'Titles');
}

const safeName = (n) => String(n || '').replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').replace(/[. ]+$/, '').trim().slice(0, 80);

/** Copy every *.setting from srcDir into <titles>/CAP/<projectName>/ so Resolve shows one collapsible CAP bin with a
 *  subfolder per video that can be deleted when the video is done. Never deletes anything. */
function installTitles(srcDir, { dest = titlesDir(), folderName = 'CAP', projectName = '' } = {}) {
  const files = fs.existsSync(srcDir) ? fs.readdirSync(srcDir).filter((f) => f.toLowerCase().endsWith('.setting')) : [];
  const target = path.join(dest, folderName, safeName(projectName) || '');
  if (!files.length) return { copied: 0, dest: target, files };
  fs.mkdirSync(target, { recursive: true });
  for (const f of files) fs.copyFileSync(path.join(srcDir, f), path.join(target, f));
  return { copied: files.length, dest: target, files };
}

module.exports = { titlesDir, installTitles, safeName };
