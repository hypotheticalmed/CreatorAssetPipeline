'use strict';
const path = require('path');

/**
 * How to start the Python engine.
 *  - installed exe: the bundled cap.exe (resources/engine), no Python needed on the user's PC
 *  - development:   `py -m cap` (Windows) / `python3 -m cap`, with PYTHONPATH pointing at <project>/src
 */
function resolvePython(env, cfg, platform = process.platform) {
  if (env.engineDir) {
    return { file: path.join(env.engineDir, platform === 'win32' ? 'cap.exe' : 'cap'), prefix: [], env: {} };
  }
  const cmd = (cfg.python && cfg.python.command) || (platform === 'win32' ? 'py' : 'python3');
  return { file: cmd, prefix: ['-m', 'cap'], env: { PYTHONPATH: path.join(env.backendDir, 'src') } };
}

module.exports = { resolvePython };
