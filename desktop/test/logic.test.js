const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { tempProject, tempDir } = require('./helpers');
const { ProgressTracker } = require('../lib/progress');
const { scanAssets, setRating } = require('../lib/assets');
const { computeAnalytics } = require('../lib/analytics');
const { buildTimeline } = require('../lib/timeline');
const { syncDir } = require('../lib/sync');
const { planEmbedded, tokenize, quoteArg } = require('../lib/runner');
const { expandArgs } = require('../lib/jobs');
const { readConfig, writeConfig } = require('../lib/configfiles');
const { loadAdapterConfig } = require('../lib/defaults');

const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>';

test('progress: counts stems seen, errors, generated, finish', () => {
  const t = new ProgressTracker({ stems: ['001_a', '002_b'], errorPattern: '\\berror\\b' });
  t.feed('Processing 001_a'); t.feed('Error: boom for 002_b'); t.markGenerated('001_a');
  let s = t.snapshot();
  assert.deepEqual([s.scanned, s.processed, s.generated, s.errors, s.percent], [2, 2, 1, 1, 100]);
  t.finish(1);
  assert.ok(t.snapshot().errors >= 1 && t.snapshot().ok === false);
});

test('progress: non-zero exit with no error lines still reports an error', () => {
  const t = new ProgressTracker({ stems: ['001_a'] }); t.finish(3);
  assert.equal(t.snapshot().errors, 1);
});

test('rating: updates only rating, preserves other keys, clears with 0, rejects bad input', () => {
  const d = tempDir();
  fs.writeFileSync(path.join(d, '001_00-00-00_x.svg'), svg);
  fs.writeFileSync(path.join(d, '001_00-00-00_x.score.json'), JSON.stringify({ rating: 2, used: true, screen_time_sec: 4, notes: 'keep me', extra: { a: 1 } }));
  setRating(d, '001_00-00-00_x', 5);
  let s = JSON.parse(fs.readFileSync(path.join(d, '001_00-00-00_x.score.json'), 'utf8'));
  assert.deepEqual(s, { rating: 5, used: true, screen_time_sec: 4, notes: 'keep me', extra: { a: 1 } });
  setRating(d, '001_00-00-00_x', 0);
  assert.equal(JSON.parse(fs.readFileSync(path.join(d, '001_00-00-00_x.score.json'), 'utf8')).rating, null);
  assert.throws(() => setRating(d, '001_00-00-00_x', 6));
  assert.throws(() => setRating(d, '../evil', 3));
  assert.throws(() => setRating(d, 'a/b', 3));
  // missing score file gets created with the standard template
  fs.writeFileSync(path.join(d, '002_00-00-05_y.png'), 'x');
  setRating(d, '002_00-00-05_y', 4);
  assert.equal(JSON.parse(fs.readFileSync(path.join(d, '002_00-00-05_y.score.json'), 'utf8')).rating, 4);
});

test('assets + analytics: kinds, charts, timelines, used/unused', () => {
  const d = tempDir();
  const mk = (stem, ext, meta, score) => {
    fs.writeFileSync(path.join(d, stem + ext), ext === '.svg' ? svg : 'bin');
    if (meta) fs.writeFileSync(path.join(d, stem + '.meta.json'), JSON.stringify(meta));
    if (score) fs.writeFileSync(path.join(d, stem + '.score.json'), JSON.stringify(score));
  };
  mk('001_00-00-00_intro', '.png', { visual_type: 'image' }, { rating: 5, used: true });
  mk('002_00-00-10_growth-chart', '.svg', null, { rating: 3, used: false });
  mk('003_00-00-20_steps', '.svg', { visual_type: 'timeline' }, { stars: 4 });
  mk('004_00-00-30_photo', '.jpeg', null, null);
  fs.writeFileSync(path.join(d, '009_00-01-00_orphan.score.json'), '{}'); // sidecar without asset is ignored
  const a = scanAssets(d);
  assert.equal(a.length, 4);
  const by = Object.fromEntries(a.map((x) => [x.stem, x]));
  assert.equal(by['004_00-00-30_photo'].kind, 'JPEG');
  assert.ok(by['002_00-00-10_growth-chart'].isChart);
  assert.ok(by['003_00-00-20_steps'].isTimeline);
  assert.equal(by['003_00-00-20_steps'].rating, 4); // legacy "stars" key still read
  const s = computeAnalytics(a);
  assert.equal(s.total, 4); assert.equal(s.ratedCount, 3); assert.equal(s.averageRating, 4);
  assert.equal(s.usedInResolve, 1); assert.equal(s.unused, 1); assert.equal(s.notYetChecked, 2);
  assert.equal(s.utilizationPct, 50);
});

test('timeline: from shot files + existing assets, and from assets alone', () => {
  const inp = tempDir();
  fs.writeFileSync(path.join(inp, '001_00-00-00_intro.txt'), 'x\nTime: 00:00:00 - 00:00:08\nVisual type: Title card\n');
  fs.writeFileSync(path.join(inp, '002_00-00-12_chart.txt'), 'x\nVisual type: Chart\n');
  fs.writeFileSync(path.join(inp, '001_00-00-00_intro.svg'), svg);
  fs.writeFileSync(path.join(inp, 'notes.txt'), 'ignore me');
  const tl = buildTimeline(inp, inp);
  assert.equal(tl.entries.length, 2);
  assert.equal(tl.entries[0].duration, 8);
  assert.equal(tl.entries[1].estimated, true);
  assert.equal(tl.counts.withAsset, 1); assert.equal(tl.counts.missingAsset, 1);
  assert.equal(tl.entries[1].visualType, 'chart');
  // assets only, no txt at all
  const onlyAssets = tempDir();
  for (const s of ['001_00-00-00_a', '002_00-00-30_b', '003_00-01-10_c']) fs.writeFileSync(path.join(onlyAssets, s + '.png'), 'x');
  const t2 = buildTimeline(onlyAssets, onlyAssets);
  assert.equal(t2.counts.shots, 3); assert.equal(t2.counts.withAsset, 3);
  assert.equal(t2.entries[0].duration, 30); assert.equal(t2.entries[1].duration, 40); assert.equal(t2.totalTc, '00:01:15');
});

test('sync: copy-if-newer, never deletes, same folder is a no-op', () => {
  const a = tempDir(), b = tempDir();
  fs.writeFileSync(path.join(a, '001_x.svg'), svg); fs.writeFileSync(path.join(a, '001_x.score.json'), '{}'); fs.writeFileSync(path.join(a, 'readme.txt'), 'no');
  assert.equal(syncDir(a, b), 2);
  assert.equal(syncDir(a, b), 0);
  assert.ok(!fs.existsSync(path.join(b, 'readme.txt')));
  assert.equal(syncDir(a, a), 0);
  fs.writeFileSync(path.join(b, 'only-in-b.png'), 'x');
  syncDir(a, b); assert.ok(fs.existsSync(path.join(b, 'only-in-b.png')));
});

test('runner: tokenizer, quoting, embedded plan from package.json scripts', () => {
  assert.deepEqual(tokenize('node src/a.js "two words" \'x y\''), ['node', 'src/a.js', 'two words', 'x y']);
  assert.equal(quoteArg('C:\\My Folder\\x', 'win32'), '"C:\\My Folder\\x"');
  assert.equal(quoteArg("it's here", 'linux'), "'it'\\''s here'");
  const proj = tempProject();
  const plan = planEmbedded(proj, 'generate', ['/some folder']);
  assert.equal(plan.length, 1);
  assert.ok(plan[0].file.endsWith(path.join('src', 'generate.js')));
  assert.deepEqual(plan[0].args, ['/some folder']);
  // chained scripts, env assignment, cross-env, missing bin
  const p = path.join(proj, 'package.json'); const j = JSON.parse(fs.readFileSync(p, 'utf8'));
  j.scripts.multi = 'NODE_ENV=production node src/parse.js && cross-env FOO=bar node src/export.js';
  j.scripts.needsbin = 'tsx src/x.ts';
  fs.writeFileSync(p, JSON.stringify(j));
  const m = planEmbedded(proj, 'multi', ['ARG']);
  assert.equal(m.length, 2); assert.equal(m[0].env.NODE_ENV, 'production'); assert.deepEqual(m[0].args, []); assert.deepEqual(m[1].args, ['ARG']); assert.equal(m[1].env.FOO, 'bar');
  assert.throws(() => planEmbedded(proj, 'needsbin'), /without npm/);
  assert.throws(() => planEmbedded(proj, 'nope'), /no script/);
});

test('args templates expand and drop empties', () => {
  assert.deepEqual(expandArgs(['{folder}', '--out={output}', '{file}'], { folder: 'F', output: 'O', file: '' }), ['F', '--out=O']);
});

test('config files: read, write with backup, reject non-objects, locate fallback path', () => {
  const proj = tempProject();
  const cfg = loadAdapterConfig(proj, 'npm');
  const r = readConfig(proj, cfg, 'project_style');
  assert.ok(r.exists && r.data.fps);
  r.data.fps = 24;
  writeConfig(proj, cfg, 'project_style', r.data);
  assert.equal(readConfig(proj, cfg, 'project_style').data.fps, 24);
  assert.ok(fs.existsSync(r.path + '.bak'));
  assert.throws(() => writeConfig(proj, cfg, 'project_style', []), /object/);
  assert.throws(() => readConfig(proj, cfg, '../x'), /Unknown/);
  fs.writeFileSync(r.path, '{ broken');
  assert.ok(readConfig(proj, cfg, 'project_style').error);
});


test('runner (tsx-style): relative script paths resolve against the backend dir, tsconfig is passed on', () => {
  const proj = tempProject();
  fs.mkdirSync(path.join(proj, 'node_modules', 'tsx'), { recursive: true });
  fs.writeFileSync(path.join(proj, 'node_modules', 'tsx', 'package.json'), JSON.stringify({ name: 'tsx', bin: './cli.mjs' }));
  fs.writeFileSync(path.join(proj, 'node_modules', 'tsx', 'cli.mjs'), '');
  fs.writeFileSync(path.join(proj, 'tsconfig.json'), '{}');
  fs.mkdirSync(path.join(proj, 'src'), { recursive: true });
  fs.writeFileSync(path.join(proj, 'src', 'cli.ts'), '');
  const p = path.join(proj, 'package.json'); const j = JSON.parse(fs.readFileSync(p, 'utf8'));
  j.scripts['resolve:export'] = 'tsx src/cli.ts resolve-export';
  fs.writeFileSync(p, JSON.stringify(j));
  const [step] = planEmbedded(proj, 'resolve:export', ['/user folder']);
  assert.ok(step.file.endsWith(path.join('tsx', 'cli.mjs')));
  assert.equal(step.args[0], path.join(proj, 'src', 'cli.ts'));          // absolute, not relative to cwd
  assert.equal(step.args[1], 'resolve-export');                          // subcommand untouched
  assert.equal(step.args[2], '/user folder');                            // user argument untouched
  assert.equal(step.env.TSX_TSCONFIG_PATH, path.join(proj, 'tsconfig.json'));
});
