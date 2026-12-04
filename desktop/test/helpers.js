const fs = require('fs');
const os = require('os');
const path = require('path');

/** Fresh copy of the mock backend project in a temp dir. */
function tempProject() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-test-'));
  fs.cpSync(path.join(__dirname, 'mock-project'), dir, { recursive: true });
  return dir;
}
function tempDir(prefix = 'cap-out-') { return fs.mkdtempSync(path.join(os.tmpdir(), prefix)); }
module.exports = { tempProject, tempDir };
