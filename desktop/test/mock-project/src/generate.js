const fs = require('fs'), path = require('path');
const { shots, vtype, sleep, assetsDir } = require('./common');
(async () => {
  const dir = process.argv[2];
  if (!dir) { console.error('Error: no folder given'); process.exit(2); }
  const out = assetsDir(); fs.mkdirSync(out, { recursive: true });
  const list = shots(dir);
  console.log(`Found ${list.length} shots`);
  console.log(`BrandEnv toggle=${process.env.CAP_BRAND_CONTEXT} series=${process.env.CAP_BRAND_SERIES}`);
  for (const s of list) {
    console.log(`Processing ${s.stem}`);
    await sleep(120);
    const asset = path.join(out, s.stem + '.svg');
    if (fs.existsSync(asset)) { console.log(`Skipping existing ${s.stem}`); continue; }
    if (s.stem.includes('fail')) { console.error(`Error: provider returned 429 for ${s.stem}`); continue; }
    const t = vtype(s.text);
    fs.writeFileSync(asset, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080"><rect width="1920" height="1080" fill="#123"/><text x="80" y="160" font-size="72" fill="#fff">${s.stem}</text></svg>`);
    fs.writeFileSync(path.join(out, s.stem + '.meta.json'), JSON.stringify({ stem: s.stem, visual_type: t, generator: 'mock' }, null, 2));
    fs.writeFileSync(path.join(out, s.stem + '.score.json'), JSON.stringify({ rating: null, used: null, screen_time_sec: null, notes: '' }, null, 2));
    console.log(`Generated ${s.stem}.svg`);
  }
  console.log('Done');
})();
