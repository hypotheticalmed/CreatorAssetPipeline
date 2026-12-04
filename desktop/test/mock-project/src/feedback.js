const fs = require('fs'), path = require('path');
const { assetsDir } = require('./common');
const edl = process.argv[2];
if (!edl || !fs.existsSync(edl)) { console.error('Error: EDL not found'); process.exit(2); }
const text = fs.readFileSync(edl, 'utf8');
for (const f of fs.readdirSync(assetsDir()).filter((x) => x.endsWith('.score.json'))) {
  const stem = f.replace('.score.json', '');
  const p = path.join(assetsDir(), f); const s = JSON.parse(fs.readFileSync(p, 'utf8'));
  s.used = text.includes(stem); s.screen_time_sec = s.used ? 3 : 0;
  fs.writeFileSync(p, JSON.stringify(s, null, 2));
  console.log(`${stem}: ${s.used ? 'used' : 'not used'}`);
}
