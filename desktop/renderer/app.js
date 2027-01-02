'use strict';
(function () {
  const $ = (id) => document.getElementById(id);
  const cap = window.cap;
  const state = {
    info: null, scan: null, tl: null,
    running: false, runKind: null,
    assets: [], filter: 'all', sort: 'name', search: '',
    keySet: false,
    raster: new Set(), rasterReady: false, shown: [],
  };

  // ---------- helpers ----------
  function toast(msg, kind) {
    const t = h('div', { class: 'toast ' + (kind || ''), text: msg.length > 220 ? msg.slice(0, 217) + '...' : msg, title: 'Click to dismiss' });
    t.addEventListener('click', () => t.remove());
    const box = $('toasts');
    while (box.children.length >= 3) box.firstChild.remove();       // never pile up
    box.append(t);
    setTimeout(() => t.remove(), kind === 'bad' ? 5500 : 3500);
  }
  async function guard(fn) { try { return await fn(); } catch (e) { toast(e.message || String(e), 'bad'); return undefined; } }
  const fmtDur = (s) => { s = Math.round(s); const m = Math.floor(s / 60); return m ? `${m}m ${String(s % 60).padStart(2, '0')}s` : `${s}s`; };
  // replaceChildren() would print the word "null" for empty conditionals, so always filter.
  const put = (parent, ...kids) => parent.replaceChildren(...kids.flat().filter((k) => k != null && k !== false));
  const baseName = (p) => (p || '').split(/[\\/]/).filter(Boolean).pop() || p;

  // ---------- navigation ----------
  function go(page) {
    document.querySelectorAll('.page').forEach((p) => p.classList.toggle('active', p.id === 'page-' + page));
    document.querySelectorAll('.nav-btn').forEach((b) => b.classList.toggle('active', b.dataset.page === page));
    if (page === 'generate') { loadBrand(); loadModelLine(); }
    if (page === 'shotlist') loadShotlist();
    if (page === 'timeline') loadTimeline();
    if (page === 'audiodialog') loadAudioPage('dialog');
    if (page === 'audiofx') loadAudioPage('fx');
    if (page === 'generate') loadAudioPlan();
    refreshMini();
    if (page === 'gallery') loadGallery();
    if (page === 'analytics') loadAnalytics();
    if (page === 'settings') { loadSettings(); loadModels(false); loadProviders(); loadEleven(); }
    if (page === 'generate') loadRaster();
  }
  document.querySelectorAll('.nav-btn').forEach((b) => b.addEventListener('click', () => go(b.dataset.page)));

  // ---------- start page ----------
  function fillAbout() {
    const a = state.info.about || {};
    $('about-link').classList.toggle('hidden', !a.url);
    $('about-link').addEventListener('click', () => guard(() => cap.openLink(a.url)));
    // About page: collapsible H-Med details + one tab per additional contributor
    const more = (open) => { $('about-more').classList.toggle('hidden', !open); $('about-why').classList.toggle('hidden', open); $('about-more-btn').setAttribute('aria-expanded', String(open)); $('about-more-btn').textContent = open ? 'Back to how it works' : 'More about H-Med'; };
    $('about-more-btn').addEventListener('click', () => more($('about-more').classList.contains('hidden')));
    $('about-more-x').addEventListener('click', () => more(false));
    const c = state.info.contributors || { placeholder: '', contributors: [] };
    const tabs = $('about-tabs');
    const entries = c.contributors.length ? c.contributors.map((x) => ({ id: 'c-' + x.name, label: x.name, body: x })) : [{ id: 'c-placeholder', label: 'Additional contributors', body: null }];
    const show = (id) => {
      tabs.querySelectorAll('.tab').forEach((t) => { const on = t.dataset.tab === id; t.classList.toggle('active', on); t.setAttribute('aria-selected', String(on)); });
      $('about-pane-main').classList.toggle('hidden', id !== 'main');
      $('about-pane-contrib').classList.toggle('hidden', id === 'main');
      const e = entries.find((x) => x.id === id);
      if (!e) return;
      const b = e.body;
      $('about-pane-contrib').replaceChildren(h('div', { class: 'card contrib-card' },
        h('h2', { text: b ? b.name : 'Additional contributors' }),
        b && b.role ? h('p', { class: 'muted', text: b.role }) : null,
        ...(b ? b.summary : c.placeholder).split(/\n\s*\n/).map((para) => h('p', { text: para })),
        b ? null : (c.builtWith ? h('p', { text: c.builtWith }) : null),
        b && b.links.length ? h('div', { class: 'contrib-links' }, ...b.links.map((l) => h('button', { class: 'btn', type: 'button', text: l.label, onclick: () => guard(() => cap.openLink(l.url)) }))) : null,
        b ? null : h('p', { class: 'muted small', text: 'To add yourself, edit about-contributors.json in the desktop folder (see its _readme line).' })));
    };
    tabs.querySelectorAll('.tab').forEach((t) => { if (t.dataset.tab !== 'main') t.remove(); });
    tabs.querySelector('[data-tab="main"]').addEventListener('click', () => show('main'));
    for (const e of entries) tabs.appendChild(h('button', { class: 'tab', type: 'button', role: 'tab', 'data-tab': e.id, 'aria-selected': 'false', text: e.label, onclick: () => show(e.id) }));
    $('gh-note').textContent = state.info.githubSet ? '' : '(GitHub address not set yet)';
  }
  // Fresh start: forget the project and page settings (keys, provider/model choices and files on disk stay), then reload so every page is empty.
  async function freshStart(goTo) {
    try { sessionStorage.setItem('cap-go', goTo || 'generate'); } catch (e) { /* ignore */ }
    const r = await guard(() => cap.resetAll());     // the window reloads itself when this succeeds
    if (!r) { try { sessionStorage.removeItem('cap-go'); } catch (e) { /* ignore */ } return false; }
    return true;
  }
  $('btn-reset-all').addEventListener('click', () => {
    if (state.running) { toast('A job is running. Cancel it or wait, then reset.', 'bad'); return; }
    if (confirm('Start fresh?\n\nThis forgets the loaded script, folders, style choices, parsed shot lists, storyboard, audio lists and Rasterize ticks.\nIt keeps your API keys, provider and model choices, and does NOT delete any files on your computer.')) freshStart('generate');
  });
  $('btn-tl-sheet').addEventListener('click', async () => { const r = await guard(() => cap.openStoryboard()); if (r) toast('Storyboard sheet opened in your browser.', 'good'); });
  $('start-go').addEventListener('click', () => { if (state.running) go('generate'); else freshStart('generate'); });
  $('btn-license').addEventListener('click', () => guard(() => cap.openGithub('license')));
  $('btn-report-bug').addEventListener('click', () => guard(() => cap.openGithub('issues')));
  $('btn-diag-start').addEventListener('click', () => copyDiag(''));
  async function copyDiag(note) {
    const t = await guard(() => cap.copyDiagnostics({ log: $('log').textContent, summary: state.summary || null, note }));
    if (t) toast('Diagnostics copied (' + t.chars + ' characters). Paste them into your bug report. Your key and file paths were removed.', 'good');
  }
  $('btn-diag').addEventListener('click', () => copyDiag('from the error panel'));
  $('btn-diag-model').addEventListener('click', () => copyDiag('model list problem'));

  // ---------- input / output ----------
  function renderOutput() {
    const linked = $('chk-linked').checked;
    $('output-path').textContent = state.info.outputDir || 'No folder chosen yet';
    $('btn-pick-output').disabled = linked;
  }

  async function renderInputSummary() {
    const box = $('input-summary');
    if (!state.scan) { box.classList.add('hidden'); return; }
    const s = state.scan;
    let existing = 0;
    try { state.tl = await cap.timeline(); existing = state.tl.counts.withAsset; } catch (e) { /* ignore */ }
    box.classList.remove('hidden');
    put(box,
      h('div', { class: 'p', text: s.folder }),
      h('div', { class: 'meta' },
        h('span', { class: 'pill' }, h('b', { text: String(s.count) }), ' shot files'),
        h('span', { class: 'pill' }, h('b', { text: String(existing) }), ' existing assets'),
        s.skipped.length ? h('span', { class: 'pill muted', text: `${s.skipped.length} other .txt file(s) ignored` }) : null,
      ),
      existing ? h('div', { class: 'row', style: undefined }, h('span', { class: 'muted', text: 'Existing assets will be reused and show in the Storyboard and Gallery.' }), h('button', { class: 'btn', type: 'button', onclick: () => go('timeline'), text: 'View Storyboard' })) : null,
      s.count === 0 && !existing ? h('div', { class: 'note bad', text: 'No shot files named like 001_00-00-00_name.txt were found here.' }) : null,
    );
    updateButtons();
  }

  async function chooseInput(p, keepScript) {
    const scan = await guard(() => cap.inspectShots(p));
    if (!scan) return;
    if (scan.kind === 'script') { showScript(scan); return; }
    if (!keepScript) state.lastScript = null;
    $('card-script').classList.add('hidden');
    const r = await guard(() => cap.setInput(scan.folder, $('chk-linked').checked));
    if (!r) return;
    state.scan = scan;
    state.info.inputDir = r.inputDir; state.info.outputDir = r.outputDir; state.info.outputLinked = r.outputLinked;
    if (scan.fromFile) toast('Using the folder that contains that file', '');
    const mg = scan.migrated;
    if (mg && (mg.shots || mg.assets || mg.docs)) toast(`Copied ${mg.shots} shot file(s) and ${mg.assets} asset file(s) into CAP_Media${mg.docs ? ` and ${mg.docs} notes/spreadsheet(s) into CAP_Processed` : ''}. Your originals were not changed.`, 'good');
    renderOutput();
    await renderInputSummary();
    loadEstimate();
  }

  // ---------- script -> shot list ----------
  function showScript(sc) {
    state.script = sc; state.lastScript = sc; refreshMini();
    $('script-name').textContent = sc.name;
    $('script-style').value = sc.style || '';
    $('script-wpm').value = sc.wpm || 150;
    $('script-out').textContent = sc.defaultOut;
    $('chk-script-replace').checked = false;
    $('script-cue-note').classList.toggle('hidden', !sc.cue);
    $('card-script').classList.remove('hidden');
  }
  $('btn-script-cancel').addEventListener('click', () => { state.script = null; $('card-script').classList.add('hidden'); });
  $('btn-pick-script').addEventListener('click', async () => { const p = await guard(() => cap.pickScript()); if (p) chooseInput(p); });
  async function parseScript({ dialog, fx, stay }) {
    const sc = state.script || state.lastScript;
    if (!sc) { toast('Choose a script first (a .txt, .md, .docx or .pdf file).', 'bad'); return; }
    const style = state.script ? $('script-style').value.trim() : (sc.style || '');
    const wpm = state.script ? (parseInt($('script-wpm').value, 10) || 150) : (sc.wpm || 150);
    let force = state.script ? $('chk-script-replace').checked : false;
    if (!force && state.scan && state.scan.count > 0 && state.scan.folder && state.scan.folder.replace(/\\/g, '/').startsWith(sc.defaultOut.replace(/\\/g, '/'))) {
      if (!confirm('This script already has shot files. Replace them with a fresh parse?')) return;
      force = true;
    }
    await guard(() => cap.scriptOpts({ style, wpm }));
    start('ingest', { file: sc.file, outDir: sc.defaultOut, wpm, style, force, dialog: !!dialog, fx: !!fx, stay });
  }
  $('btn-script-go').addEventListener('click', () => { if (state.script) parseScript({ dialog: $('chk-parse-dialog').checked, fx: $('chk-parse-fx').checked }); });

  const dz = $('dropzone');
  ['dragenter', 'dragover'].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add('over'); }));
  ['dragleave', 'drop'].forEach((ev) => dz.addEventListener(ev, () => dz.classList.remove('over')));
  dz.addEventListener('drop', (e) => {
    e.preventDefault();
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (!f) return;
    const p = cap.pathForFile(f);
    if (!p) { toast('Could not read that path. Use Choose Folder instead.', 'bad'); return; }
    chooseInput(p);
  });
  // Dropping anywhere else must not navigate the window.
  ['dragover', 'drop'].forEach((ev) => document.addEventListener(ev, (e) => e.preventDefault()));
  $('btn-pick-input').addEventListener('click', async () => { const p = await guard(() => cap.pickFolder()); if (p) chooseInput(p); });

  $('chk-linked').addEventListener('change', async () => {
    const linked = $('chk-linked').checked;
    const r = await guard(() => cap.linkOutput(linked));
    if (r) { state.info.outputDir = r.outputDir; state.info.outputLinked = r.outputLinked; }
    renderOutput();
  });
  $('btn-pick-output').addEventListener('click', async () => {
    const p = await guard(() => cap.pickOutput());
    if (!p) return;
    const r = await guard(() => cap.setOutput(p, false));
    if (r) { state.info.outputDir = r.outputDir; renderOutput(); toast('Output folder set', 'good'); }
  });
  $('btn-open-assets').addEventListener('click', () => guard(() => cap.openAssets()));
  const backupMsg = (t, bad) => { const m = $('backup-msg'); m.textContent = t; m.className = 'note' + (bad ? ' bad' : ''); };
  $('btn-backup-save').addEventListener('click', async () => { const r = await guard(() => cap.backupSave()); if (r) backupMsg(`Saved ${r.settings} setting(s) and ${r.projectFiles} project file(s) to ${r.file}. No API keys are in it.`); });
  $('btn-backup-restore').addEventListener('click', async () => { if (!confirm('Restore settings from a backup?\n\nThis replaces your current folders, style and choices. Your saved API keys are not touched.')) return; const r = await guard(() => cap.backupRestore()); if (r) toast(`Restored ${r.settings} setting(s)${r.skipped ? `, skipped ${r.skipped}` : ''}. Reloading…`, 'good'); });
  $('btn-open-exports').addEventListener('click', () => guard(() => cap.openExports()));
  $('btn-open-titles').addEventListener('click', async () => { const r = await guard(() => cap.openTitles()); if (r && !r.isCap) toast('The CAP folder is not there yet, so this opened the main Titles folder. Be careful: do not delete anything here.', 'bad'); });

  // ---------- API key ----------
  function showKeyState(set) {
    state.keySet = set;
    $('key-set-view').classList.toggle('hidden', !set);
    $('key-entry-view').classList.toggle('hidden', set);
    const chip = $('key-chip');
    chip.textContent = set ? 'Saved' : 'Not set';
    chip.className = 'chip ' + (set ? 'ok' : 'warn');
  }
  function keyMsg(text, kind) {
    const n = $('key-msg');
    n.textContent = text;
    n.className = 'note ' + (kind || '');
    n.classList.toggle('hidden', !text);
  }
  $('btn-key-eye').addEventListener('click', () => {
    const i = $('key-input');
    const show = i.type === 'password';
    i.type = show ? 'text' : 'password';
    $('btn-key-eye').textContent = show ? 'Hide' : 'Show';
  });
  $('btn-key-save').addEventListener('click', async () => {
    const v = $('key-input').value.trim();
    if (!v) { keyMsg('Paste your key first.', 'bad'); return; }
    const st = await guard(() => cap.setKey(v));
    if (!st) return;
    $('key-input').value = '';
    showKeyState(true);
    keyMsg(st.encrypted ? 'Key saved and encrypted on this computer.' : 'Key saved on this computer.', 'good');
    updateButtons();
    if (state.provLoaded) loadProviders();
  });
  async function testKey(candidate) {
    keyMsg('Checking with Google…', '');
    try {
      const r = await cap.testKey(candidate);
      keyMsg(r.message, r.valid ? 'good' : 'bad');
    } catch (e) { keyMsg(e.message, 'bad'); }
  }
  $('btn-key-test').addEventListener('click', () => testKey());
  $('btn-key-test2').addEventListener('click', () => { const v = $('key-input').value.trim(); if (!v) keyMsg('Paste a key to test.', 'bad'); else testKey(v); });
  $('btn-key-replace').addEventListener('click', () => { showKeyState(false); keyMsg('', ''); $('key-input').focus(); });
  $('btn-key-remove').addEventListener('click', async () => {
    if (!confirm('Remove the saved API key from this computer?')) return;
    await guard(() => cap.clearKey());
    showKeyState(false); keyMsg('Key removed.', '');
    if (state.provLoaded) loadProviders();
    updateButtons();
  });
  $('btn-key-get').addEventListener('click', () => guard(() => cap.openLink(state.info.keyHelpUrl)));

  // ---------- style context (brand card on/off) ----------
  async function loadBrand() {
    const b = await guard(() => cap.brand());
    if (!b) return;
    state.brand = b;
    const chk = $('chk-brand'), sel = $('sel-series');
    chk.checked = b.enabled;
    chk.disabled = !b.available;
    sel.replaceChildren(h('option', { value: 'none', text: 'None (general)' }), ...b.seriesList.map((x) => h('option', { value: x.id, text: x.label })));
    sel.value = b.series;
    sel.disabled = !b.enabled;
    const chip = $('brand-chip');
    chip.textContent = !b.available ? 'No card' : b.enabled ? 'On' : 'Off (fresh)';
    chip.className = 'chip ' + (!b.available ? 'warn' : b.enabled ? 'purple' : '');
    $('brand-desc').textContent = !b.available
      ? 'No brand card found at config/brand/brand_card.json. Add one in Settings, or copy brand_card.example.json.'
      : b.enabled
        ? `Your palette, rules and the series direction are added to each prompt: about ${b.tokens.estimate} tokens per asset (card version ${b.cardVersion || 'unknown'}).`
        : 'Fresh start: only each shot\'s own prompt is used. No brand colours, rules or style notes are added.';
  }
  $('chk-brand').addEventListener('change', async () => { await guard(() => cap.setBrand({ enabled: $('chk-brand').checked })); loadBrand(); });
  $('sel-series').addEventListener('change', async () => { await guard(() => cap.setBrand({ series: $('sel-series').value })); loadBrand(); });

  $('chk-images').addEventListener('change', async () => { await guard(() => cap.setGenOptions({ images: $('chk-images').checked })); loadEstimate(); });
  $('chk-everyshot').addEventListener('change', async () => { await guard(() => cap.setGenOptions({ everyShot: $('chk-everyshot').checked })); loadEstimate(); });
  async function loadGenOptions() { const g = await guard(() => cap.genOptions()); if (g) { $('chk-images').checked = g.images; $('chk-everyshot').checked = g.everyShot; $('chk-stretch').checked = $('chk-stretch-tl').checked = !!g.stretch; } }
  ['chk-stretch', 'chk-stretch-tl'].forEach((id) => $(id).addEventListener('change', async (e) => { const on = e.target.checked; $('chk-stretch').checked = $('chk-stretch-tl').checked = on; await guard(() => cap.setGenOptions({ stretch: on })); }));

  // ---------- estimate (no API calls) ----------
  async function loadEstimate() {
    const line = $('estimate-line');
    if (!state.scan || state.scan.count === 0 || state.running) { line.classList.add('hidden'); return; }
    let e = null;
    try { e = await cap.estimate(); } catch (err) { /* needs the python engine; stay quiet */ }
    if (!e) { line.classList.add('hidden'); return; }
    const mins = e.est_seconds >= 90 ? `about ${Math.round(e.est_seconds / 60)} min` : `about ${Math.max(e.est_seconds, 1)} s`;
    const bits = [e.would_generate ? `Next run: ${e.would_generate} to draw (${e.placeholders} placeholders), ${mins}` : 'Next run: nothing new to draw'];
    if (e.images) bits.push(`${e.images} raster image(s), est. $${e.est_image_cost_usd}`);
    if (e.already_done) bits.push(`${e.already_done} already done`);
    if (e.nothing_to_draw) bits.push(`${e.nothing_to_draw} skipped (audio, research or fact-check rows)`);
    line.textContent = bits.join(' · ') + '. Free tier waits between requests, so it is slower than it looks.';
    line.classList.remove('hidden');
  }

  // ---------- running jobs ----------
  function updateButtons() {
    const has = state.scan && state.scan.count > 0;
    $('btn-generate').disabled = !has || state.running;
    $('btn-parse').disabled = !has || state.running;
    $('btn-export').disabled = state.running;
    $('btn-png').disabled = state.running;
    $('btn-titles').disabled = state.running;
    $('btn-open-titles').disabled = false;
    $('btn-feedback').disabled = state.running;
    $('btn-tl-export').disabled = state.running;
    updateAudioButtons();
    updateRasterUI();
    $('btn-cancel').classList.toggle('hidden', !state.running);
    $('btn-stop').classList.toggle('hidden', !state.running);
    if (!state.running) $('stop-hint').classList.add('hidden');
  }

  const TITLES = { ingest: 'Planning shots from your script', generate: 'Generating assets', parse: 'Checking files', export: 'Exporting Resolve data', feedback: 'Importing Resolve EDL', rasterize: 'Making raster images', audioparse: 'Planning dialog and sound FX', audio: 'Recording audio with ElevenLabs' };

  async function start(kind, opts, onlyStem) {
    if (onlyStem) { opts = undefined; }
    const cueRun = kind === 'ingest' && state.lastScript && state.lastScript.cue;
    if ((kind === 'generate' || kind === 'ingest') && !state.keySet && !cueRun) {
      if (!confirm('No API key is saved. Continue only if your backend has its own key configured.\n\nContinue anyway?')) return;
    }
    $('log').textContent = '';
    state.summary = null;
    $('run-summary').classList.add('hidden');
    $('progress-diag').classList.add('hidden');
    state.trouble = 0;
    $('stop-hint').textContent = 'Google keeps returning errors. Pressing Stop now is safe: finished assets are kept and you can run again later.';
    $('stop-hint').classList.add('hidden');
    const r = await guard(() => onlyStem ? cap.regenerate(onlyStem) : kind === 'rasterize' ? cap.rasterRun() : cap.startJob(kind, opts));
    if (!r) return;
    state.running = true; state.runKind = kind;
    $('progress-note').classList.add('hidden');
    if (r.media && (r.media.converted || r.media.failed.length)) toast(`Converted ${r.media.converted} SVG(s) to PNG for Resolve${r.media.failed.length ? ` (${r.media.failed.length} failed)` : ''}.`, r.media.failed.length ? 'bad' : 'good');
    $('card-progress').classList.remove('hidden');
    $('card-progress').classList.toggle('ingest-run', kind === 'ingest');
    if (kind === 'ingest' || kind === 'audioparse' || kind === 'audio') { const c = $('progress-state'); c.textContent = 'Running'; c.className = 'chip warn'; }
    $('progress-title').textContent = TITLES[kind];
    $('progress-after').classList.add('hidden');
    $('progress-errors').classList.add('hidden');
    $('bar-fill').classList.remove('failed');
    updateButtons();
    if (!(opts && opts.stay)) go('generate');
    jobBar(true, TITLES[kind] || kind);
  }

  $('btn-generate').addEventListener('click', () => start('generate', { folder: state.scan.folder }));
  $('btn-parse').addEventListener('click', () => start('parse', { folder: state.scan.folder }));
  const exportRun = () => start('export', { folder: state.scan ? state.scan.folder : undefined });
  $('btn-export').addEventListener('click', exportRun);
  $('btn-tl-export').addEventListener('click', exportRun);
  $('btn-png').addEventListener('click', async () => {
    const r = await guard(() => cap.buildPngs());
    if (!r) return;
    toast(`PNG copies ready: ${r.converted} converted, ${r.copied} raster copied, ${r.upToDate} already up to date${r.failed.length ? `, ${r.failed.length} failed (${r.failed[0].error})` : ''}.`, r.failed.length ? 'bad' : 'good');
    guard(() => cap.openMedia());
  });
  $('btn-titles').addEventListener('click', async () => {
    const r = await guard(() => cap.installTitles());
    if (!r) return;
    toast(r.copied ? `${r.copied} title(s) installed. Restart DaVinci Resolve, then open Effects > Titles > CAP${r.project ? ' > ' + r.project : ''}. Delete that subfolder when the video is finished.` : 'No text titles found yet: generate on-screen-text, lower-third, title-card, quote-card or callout shots first.', r.copied ? 'good' : 'bad');
  });
  $('btn-feedback').addEventListener('click', async () => {
    const f = await guard(() => cap.pickEdl());
    if (f) start('feedback', { file: f });
  });
  const stopJob = () => { $('stop-hint').textContent = 'Stopping...'; $('stop-hint').classList.remove('hidden'); cap.cancelJob(); };
  $('btn-cancel').addEventListener('click', stopJob);
  $('btn-stop').addEventListener('click', stopJob);
  $('btn-view-gallery').addEventListener('click', () => go('gallery'));
  $('btn-view-timeline').addEventListener('click', () => go('timeline'));

  function renderSummary(sm) {
    const box = $('run-summary');
    const retry = (sm.failed || 0) + (sm.aborted || 0);
    const models = Object.entries(sm.models || {}).map(([m, n]) => `${m} x${n}`).join(', ');
    const num = (n, l) => h('div', {}, h('b', { text: String(n) }), l);
    put(box,
      h('h3', { text: 'Run summary' }),
      h('div', { class: 'sum-grid' }, num(sm.generated, 'made'), num(sm.placeholders, 'placeholders'), num(sm.images, 'raster images'), num(sm.failed + (sm.aborted || 0), 'not done'), num(sm.skipped_exists, 'already existed'), num(fmtDur(sm.seconds), 'time')),
      h('div', { class: 'sum-line muted', text: 'Image cost (estimate): $' + sm.est_image_cost_usd + (models ? '   Models used: ' + models : '') }),
      sm.abort_reason ? h('div', { class: 'note bad', text: 'Run stopped: ' + sm.abort_reason }) : null,
      retry ? h('div', { class: 'row' },
        h('button', { class: 'btn primary', type: 'button', text: `Retry ${retry} failed shot${retry > 1 ? 's' : ''} only`, onclick: () => start('generate', { folder: state.scan.folder }) }),
        h('span', { class: 'muted small', text: 'Finished shots are skipped, so this only does the ones that did not make it.' })) : null);
    box.classList.remove('hidden');
  }

  function setProgress(p) {
    $('st-scanned').textContent = p.scanned;
    $('st-processed').textContent = p.processed;
    $('st-generated').textContent = p.generated;
    $('st-errors').textContent = p.errors;
    $('bar-fill').style.width = p.percent + '%';
    const chip = $('progress-state');
    if (!p.finished) { chip.textContent = 'Running'; chip.className = 'chip warn'; }
    else if (p.ok && p.errors === 0) { chip.textContent = 'Done'; chip.className = 'chip ok'; }
    else if (p.ok) { chip.textContent = 'Done with warnings'; chip.className = 'chip warn'; }
    else { chip.textContent = 'Failed'; chip.className = 'chip bad'; $('bar-fill').classList.add('failed'); }
    const eb = $('progress-errors');
    if (p.errorLines && p.errorLines.length) { eb.textContent = p.errorLines.join('\n'); eb.classList.remove('hidden'); } else eb.classList.add('hidden');
  }

  cap.onJobEvent((ev) => {
    if (ev.type === 'log') {
      const log = $('log');
      log.textContent += ev.line + '\n';
      if (/retrying in|\sfailed - |used up|out of quota/.test(ev.line) && ++state.trouble >= 2 && state.running) $('stop-hint').classList.remove('hidden');
      if (log.textContent.length > 200000) log.textContent = log.textContent.slice(-150000);
      log.scrollTop = log.scrollHeight;
    } else if (ev.type === 'ingest') {
      state.ingestInfo = ev.info;
    } else if (ev.type === 'raster') {
      const r = ev.result || {}, c = r.counts || {};
      const done = c.rasterized || 0, bad = c.failed || 0;
      toast(done ? `${done} image(s) rasterized from the prompt and saved as <name>-rasterized.png (your SVG and its PNG are kept)${bad ? `, ${bad} failed` : ''}${r.estimated_spent_usd ? `, about $${r.estimated_spent_usd} (estimate)` : ''}. Run Export Resolve Data so Resolve uses them.${r.abort_reason ? ' STOPPED: ' + r.abort_reason : ''}` : `No image was made${bad ? ` (${bad} failed)` : ''}. Nothing was saved.${r.abort_reason ? ' ' + r.abort_reason : ' See the log for the reason.'}`, bad || r.abort_reason ? 'bad' : 'good');
    } else if (ev.type === 'summary') {
      state.summary = ev.summary;
      renderSummary(ev.summary);
    } else if (ev.type === 'progress') {
      setProgress(ev);
    } else if (ev.type === 'end') {
      state.running = false;
      updateButtons();
      if (ev.kind === 'ingest') {
        const c = $('progress-state'); c.textContent = ev.ok ? 'Done' : 'Failed'; c.className = 'chip ' + (ev.ok ? 'ok' : 'bad');
        const eb = $('progress-errors');
        if (!ev.ok) { eb.textContent = $('log').textContent.trim().split('\n').filter(Boolean).slice(-6).join('\n'); eb.classList.remove('hidden'); $('progress-diag').classList.remove('hidden'); toast('Could not create the shot list. See the message under the progress bar.', 'bad'); return; }
        eb.classList.add('hidden');
        const info = state.ingestInfo;
        $('card-script').classList.add('hidden');
        if (info && info.audio) showAudioPlan(info.audio);
        if (info) {
          toast(`Created ${info.shots} shot files${info.needs_sourced ? ` (${info.needs_sourced} need a real sourced asset)` : ''}. Review them, then press Generate.`, 'good');
          chooseInput(info.folder, true).then(() => go('shotlist'));
        }
        return;
      }
      if (ev.ok && ev.kind === 'export') {
        const n = $('progress-note');
        n.textContent = 'Your Resolve files are in the CAP_Processed folder of this project. In Resolve: first import the CAP_Media > resolve_media folder into the Media Pool, then File > Import > Timeline... > timeline.xml puts the clips on video track 2 (timeline.edl puts them on V1 and only links if the pictures are already in the Media Pool). Then right-click the timeline in the Media Pool > Timelines > Import > Timeline Markers from EDL... > markers.edl (the top Timeline menu can be missing), and File > Import > Subtitle... > subtitle.srt (spoken words only). If your timeline does not start at 01:00:00:00, delete the first hour of blank space on that track. Resolve cannot import SVG, so the clips are PNG copies from the resolve_media folder. Full steps: RESOLVE_IMPORT_NOTES.txt in the export folder.';
        n.classList.remove('hidden');
      }
      if (ev.ok) {
        toast(`${TITLES[ev.kind]}: finished in ${fmtDur(ev.ms / 1000)}`, 'good');
        if (ev.kind === 'generate' || ev.kind === 'feedback') $('progress-after').classList.remove('hidden');
      } else toast(`${TITLES[ev.kind]} failed. See the log for details.`, 'bad');
      if (!ev.ok || (state.summary && (state.summary.failed || state.summary.aborted || state.summary.abort_reason))) $('progress-diag').classList.remove('hidden');
      if (ev.kind === 'generate') loadEstimate();
      if (ev.kind === 'rasterize') { loadGallery(); if (ev.ok) $('progress-after').classList.remove('hidden'); }
    }
  });

  $('btn-clear').addEventListener('click', () => {
    if (state.running) { toast('A job is running. Press Stop now first.', 'bad'); return; }
    state.summary = null; state.ingestInfo = null;
    $('log').textContent = '';
    ['run-summary', 'progress-diag', 'progress-errors', 'progress-after', 'stop-hint', 'card-progress'].forEach((id) => $(id).classList.add('hidden'));
    ['st-scanned', 'st-processed', 'st-generated', 'st-errors'].forEach((id) => { $(id).textContent = '0'; });
    $('bar-fill').style.width = '0%'; $('bar-fill').classList.remove('failed');
    $('progress-state').textContent = ''; $('progress-state').className = 'chip';
    updateButtons(); loadEstimate();
  });

  // ---------- shotlist ----------
  async function loadShotlist() {
    const r = await guard(() => cap.shotlist());
    if (!r) return;
    state.sl = r;
    renderShotlist();
  }
  function renderShotlist() {
    const r = state.sl || { shots: [], extras: {} };
    const empty = !r.shots.length;
    $('sl-empty').classList.toggle('hidden', !empty);
    $('sl-body').classList.toggle('hidden', empty);
    if (empty) return;
    const q = ($('sl-search').value || '').toLowerCase().trim();
    const list = r.shots.filter((s) => !q || [s.stem, s.prompt, s.script, s.visualType, s.why].join(' ').toLowerCase().includes(q));
    $('sl-count').textContent = `${list.length} of ${r.shots.length} shots`;
    const x = r.extras || {};
    $('sl-extras').textContent = `Also in CAP_Processed: ${x.hasStyle ? '_style.txt' : ''}${x.hasCsv ? ', master_shot_list.csv' : ''}${x.hasScript ? ', script.txt' : ''}${x.hasSources ? ', sources.txt' : ''}`.replace(/: ,/, ':').replace(/: $/, ': nothing else yet') + (x.style ? `   ·   Style: ${x.style}` : '');
    put($('sl-list'), list.map((s) => h('button', { class: 'slcard', type: 'button', onclick: () => openShot(s) },
      h('div', { class: 'slhead' },
        h('span', { class: 'slnum', text: s.index != null ? '#' + s.index : '' }),
        h('span', { class: 'sltime', text: s.start ? `${s.start} – ${s.end}` : '' }),
        s.visualType ? h('span', { class: 'chip', text: s.visualType }) : null,
        s.needsSourced ? h('span', { class: 'chip warn', text: 'needs sourced asset' }) : null),
      h('div', { class: 'slname', text: s.stem }),
      h('div', { class: 'slprompt', text: s.prompt || '(no AI prompt in this file)' }))));
  }
  function openShot(s) {
    const sec = (title, text) => text ? [h('h4', { text: title }), h('pre', { text })] : [];
    $('modal-body').replaceChildren(h('div', { class: 'sl-detail' },
      h('h3', { text: s.stem }),
      h('div', { class: 'muted small', text: [s.start ? `${s.start} – ${s.end}` : '', s.visualType].filter(Boolean).join('  ·  ') }),
      ...sec('Why this visual', s.why),
      ...(s.needsSourced ? sec('Needs a real sourced asset', s.needsSourced) : []),
      ...sec('Script', s.script),
      ...sec('Style', s.style),
      ...sec('AI prompt', s.prompt),
      h('div', { class: 'row' },
        h('button', { class: 'btn primary', type: 'button', text: 'Copy AI prompt', onclick: async () => { try { await navigator.clipboard.writeText(s.prompt || ''); toast('Prompt copied', 'good'); } catch (e) { toast('Could not copy. Select the text and press Ctrl+C.', 'bad'); } } }),
        h('button', { class: 'btn', type: 'button', text: 'Close', onclick: () => $('modal').classList.add('hidden') }))));
    $('modal').classList.remove('hidden');
  }
  $('sl-search').addEventListener('input', renderShotlist);
  $('btn-sl-refresh').addEventListener('click', loadShotlist);
  $('btn-sl-open').addEventListener('click', () => guard(() => cap.openShotFolder()));

  // ---------- timeline ----------
  async function loadTimeline() {
    const tl = await guard(() => cap.timeline());
    if (!tl) return;
    state.tl = tl;
    const empty = tl.entries.length === 0;
    $('tl-empty').classList.toggle('hidden', !empty);
    $('tl-body').classList.toggle('hidden', empty);
    if (empty) return;
    const c = tl.counts;
    $('tl-stats').replaceChildren(
      ...[['Shots', c.shots], ['With asset', c.withAsset], ['Missing asset', c.missingAsset], ['Total length', tl.totalTc]].map(([l, n]) =>
        h('div', { class: 'stat' }, h('div', { class: 'stat-n', text: String(n) }), h('div', { class: 'stat-l', text: l }))));
    $('tl-strip').replaceChildren(...tl.entries.map((e) => {
      const seg = h('div', { class: 'seg ' + (e.asset ? 'have' : 'miss'), title: `${e.stem} (${fmtDur(e.duration)})` });
      seg.style.flexGrow = String(Math.max(e.duration, 1));
      seg.style.flexBasis = '0';
      return seg;
    }));
    $('tl-list').replaceChildren(...tl.entries.map((e) => h('div', { class: 'tl-row' },
      h('div', { class: 'tl-pick' + (e.hasShot ? '' : ' off') }, pickBox(e.stem, e.hasShot, 'Rasterize')),
      h('div', { class: 'tl-tc' }, e.startTc, h('small', { text: `${fmtDur(e.duration)}${e.estimated ? ' (est.)' : ''}` })),
      h('div', { class: 'tl-thumb' }, e.asset ? h('img', { src: e.asset.url, alt: '' }) : 'no asset'),
      h('div', {}, h('div', { class: 'aname', text: e.stem }), h('div', { class: 'muted small', text: e.visualType + (e.hasShot ? '' : ' · no shot file') })),
      h('span', { class: 'chip ' + (e.asset ? 'ok' : ''), text: e.asset ? (e.asset.rasterized ? 'rasterized' : 'ready') : 'missing' }))));
    updateRasterUI();
  }
  $('btn-tl-refresh').addEventListener('click', loadTimeline);


  // ---------- rasterize selection (shared by Gallery, Storyboard and Settings & Generate) ----------
  const canRaster = (a) => !!a && (a.hasSvg || a.rasterized || a.kind === 'PNG' || a.kind === 'SVG');
  let saveTimer = null;
  function saveRaster() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => guard(() => cap.rasterSet([...state.raster])), 250);
  }
  function setPicked(stem, on) {
    if (on) state.raster.add(stem); else state.raster.delete(stem);
    saveRaster();
    document.querySelectorAll('.pickbox').forEach((el) => { if (el.dataset.stem === stem) el.checked = on; });
    document.querySelectorAll('.acard').forEach((el) => { const b = el.querySelector('.pickbox'); if (b) el.classList.toggle('picked', b.checked); });
    updateRasterUI();
  }
  function pickBox(stem, enabled, label) {
    const box = h('input', { type: 'checkbox', class: 'pickbox', 'data-stem': stem, onchange: (ev) => { ev.stopPropagation(); setPicked(stem, box.checked); } });
    box.checked = state.raster.has(stem);
    box.disabled = !enabled;
    return h('label', { class: 'pick', title: 'Tick to make a paid raster image of this shot. Only ticked shots are sent to the image provider.' }, box, label || 'Rasterize');
  }
  function updateRasterUI() {
    const n = state.raster.size;
    for (const id of ['btn-raster', 'btn-gal-raster', 'btn-tl-raster']) {
      const b = $(id);
      b.textContent = `Rasterize selected (${n})`;
      b.disabled = state.running || n === 0;
    }
    $('gal-raster-count').textContent = n ? `${n} shot(s) selected for rasterizing. Nothing is spent until you press Rasterize and confirm the price.` : 'Tick Rasterize on the cards you want as paid images. Placeholders you leave unticked stay free SVGs.';
  }
  async function loadRaster() {
    const r = await guard(() => cap.rasterGet());
    if (r) { state.raster = new Set(r.selected); updateRasterUI(); }
  }
  async function rasterizeSelected() {
    if (state.running) { toast('A job is already running.', 'bad'); return; }
    if (!state.raster.size) { toast('Tick Rasterize on the shots you want first.', 'bad'); return; }
    clearTimeout(saveTimer);
    await guard(() => cap.rasterSet([...state.raster]));
    const e = await guard(() => cap.rasterEstimate());
    if (!e || e.empty) return;
    if (!e.keyOk) { toast('No key saved for the image provider (' + e.provider + '). Add it first.', 'bad'); return; }
    if (!e.images) { toast('None of the selected shots can be rasterized' + (e.notFound.length ? ' (no shot file for: ' + e.notFound.slice(0, 3).join(', ') + ')' : '') + '.', 'bad'); return; }
    const q = e.quality ? `, ${e.quality} quality` : '';
    const msg = `Make ${e.images} raster image(s) with ${e.provider}${e.model ? ' (' + e.model + ')' : ''}${q}?\n\n` +
      `Estimated cost: $${e.total_usd.toFixed(2)}  ($${e.per_image_usd} per image)\n${e.note}\n\n` +
      'This spends your own credit. Each PNG is saved next to its SVG (the SVG is kept) and replaces an older PNG of the same name.' +
      (e.notFound.length ? `\n\nSkipped (no shot file): ${e.notFound.slice(0, 5).join(', ')}` : '');
    if (!confirm(msg)) return;
    start('rasterize');
  }
  ['btn-raster', 'btn-gal-raster', 'btn-tl-raster'].forEach((id) => $(id).addEventListener('click', rasterizeSelected));
  $('btn-gal-selall').addEventListener('click', () => { state.shown.forEach((st) => state.raster.add(st)); saveRaster(); renderGallery(); });
  $('btn-gal-selnone').addEventListener('click', () => { state.raster.clear(); saveRaster(); renderGallery(); if (state.tl) loadTimeline(); });

  // ---------- AI providers (Settings) ----------
  const PROV_LABEL = { gemini: 'Google Gemini', anthropic: 'Anthropic Claude', openai: 'OpenAI', elevenlabs: 'ElevenLabs' };
  const provState = { cfg: null };
  function provMsg(text, kind) { const n = $('prov-msg'); n.textContent = text; n.className = 'note ' + (kind || ''); n.classList.toggle('hidden', !text); }
  async function refreshPrice() {
    let p = null;
    try { p = await cap.imagePrice(); } catch (e) { /* engine unavailable */ }
    const line = $('prov-price');
    if (!line) return;
    line.textContent = p ? `Estimated price: $${p.per_image_usd} per image (${p.note}). This is an estimate from a built-in table, not a quote.` : '';
  }
  async function saveProv(patch) {
    const r = await guard(() => cap.setProviders(patch));
    if (r) { provState.cfg = r; refreshPrice(); }
    return r;
  }
  function keyRow(p) {
    const st = (provState.cfg.keys || {})[p] || {};
    const chip = h('span', { class: 'chip ' + (st.set ? 'ok' : 'warn'), text: st.set ? 'Saved' : 'Not set' });
    const input = h('input', { type: 'password', placeholder: `Paste your ${PROV_LABEL[p]} API key`, autocomplete: 'off', spellcheck: 'false' });
    const test = async (cand) => { provMsg(`Checking with ${PROV_LABEL[p]}...`, ''); try { const r = await cap.testKey(cand, p); provMsg(r.message, r.valid ? 'good' : 'bad'); } catch (e) { provMsg(e.message, 'bad'); } };
    return h('div', { class: 'prov-row' }, h('label', { text: `${PROV_LABEL[p]} key` }),
      h('div', { class: 'row' }, chip, input,
        h('button', { class: 'btn primary', type: 'button', text: 'Save', onclick: async () => { const v = input.value.trim(); if (!v) { provMsg('Paste a key first.', 'bad'); return; } const r = await guard(() => cap.setKey(v, p)); if (r) { input.value = ''; provState.cfg.keys[p] = r; chip.textContent = 'Saved'; chip.className = 'chip ok'; provMsg(`${PROV_LABEL[p]} key saved on this computer${r.encrypted ? ' (encrypted)' : ''}.`, 'good'); if (p === 'gemini') { showKeyState(true); keyMsg(r.encrypted ? 'Key saved and encrypted on this computer.' : 'Key saved on this computer.', 'good'); updateButtons(); loadProviders(); } } } }),
        h('button', { class: 'btn', type: 'button', text: 'Test', onclick: () => test(input.value.trim() || undefined) }),
        h('button', { class: 'btn danger', type: 'button', text: 'Remove', onclick: async () => { if (!confirm(`Remove the saved ${PROV_LABEL[p]} key?`)) return; const r = await guard(() => cap.clearKey(p)); if (r) { provState.cfg.keys[p] = r; chip.textContent = 'Not set'; chip.className = 'chip warn'; provMsg('Key removed.', ''); if (p === 'gemini') { showKeyState(false); keyMsg('Key removed.', ''); updateButtons(); loadProviders(); } } } })),
      p === 'gemini' ? h('p', { class: 'muted small', text: st.set ? 'Your key is saved on this computer. It is never shown again and only sent to Google when you generate. This is the same key as step 3 on Settings & Generate.' : 'This is the same key as step 3 on Settings & Generate: saving it in either place fills both.' }) : null);
  }
  function textField(label, field, hint) {
    const inp = h('input', { type: 'text', value: provState.cfg[field] || '', spellcheck: 'false', autocomplete: 'off' });
    inp.addEventListener('change', async () => { const r = await saveProv({ [field]: inp.value }); if (!r) inp.value = provState.cfg[field] || ''; else provMsg(label + ' saved.', 'good'); });
    return h('div', { class: 'prov-row' }, h('label', { text: label }), h('div', {}, inp, hint ? h('div', { class: 'muted small', text: hint }) : null));
  }
  function selectField(label, field, options, hint) {
    const sel = h('select', {}, ...options.map(([v, t]) => h('option', { value: v, text: t })));
    sel.value = provState.cfg[field];
    sel.addEventListener('change', async () => { const r = await saveProv({ [field]: sel.value }); if (!r) sel.value = provState.cfg[field]; else provMsg(label + ' saved.', 'good'); });
    return h('div', { class: 'prov-row' }, h('label', { text: label }), h('div', {}, sel, hint ? h('div', { class: 'muted small', text: hint }) : null));
  }
  async function loadProviders() {
    const r = await guard(() => cap.providers());
    if (!r) return;
    provState.cfg = r; state.provLoaded = true;
    put($('prov-body'),
      selectField('Text provider', 'provider', [['gemini', 'Google Gemini'], ['anthropic', 'Anthropic Claude'], ['openai', 'OpenAI']], 'Writes the SVG graphics, plans shots from a script, tidies captions.'),
      selectField('Image provider', 'imageProvider', [['gemini', 'Google Gemini'], ['openai', 'OpenAI']], 'Used by Rasterize selected. Claude is not offered because it cannot generate images.'),
      selectField('Image quality', 'imageQuality', [['low', 'Draft (cheapest)'], ['medium', 'Standard'], ['high', 'High (most expensive)']], 'OpenAI only. This is the biggest driver of price.'),
      h('div', { class: 'prov-sub' }, h('h3', { text: 'Keys' }), keyRow('gemini'), keyRow('anthropic'), keyRow('openai'), h('p', { class: 'muted small', text: 'The Google Gemini key here is the same one as step 3 on Settings & Generate. The ElevenLabs key is in its own card below. Keys are stored encrypted on this computer and sent only to their own provider.' })),
      h('div', { class: 'prov-sub' }, h('h3', { text: 'Models and price' }),
        textField('Claude model', 'anthropicModel', 'Default claude-sonnet-5-5. Any model id your Anthropic account lists.'),
        textField('OpenAI text model', 'openaiTextModel', 'Default gpt-4.1-mini.'),
        textField('OpenAI image model', 'openaiImageModel', '"auto" = the newest gpt-image model your account lists. Names change, so type the exact id if you want a specific one.'),
        textField('My price per image (USD)', 'imageCostUsd', 'Optional. Leave empty to use the built-in table. A number here overrides it in every estimate.'),
        h('p', { class: 'small', id: 'prov-price' }),
        h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', text: 'List my OpenAI models', onclick: async () => { provMsg('Asking OpenAI...', ''); const m = await guard(() => cap.providerModels('openai')); if (m) provMsg(m.ok ? 'Image models: ' + ((m.image || []).map((x) => x.name).join(', ') || '(none listed)') : (m.error || 'No models.'), m.ok ? 'good' : 'bad'); } }))));
    refreshPrice();
  }

  // ---------- gallery ----------
  const FILTERS = [['all', 'All', () => true], ['SVG', 'SVG', (a) => a.kind === 'SVG'], ['PNG', 'PNG', (a) => a.kind === 'PNG'], ['JPEG', 'JPEG', (a) => a.kind === 'JPEG'], ['chart', 'Charts', (a) => a.isChart], ['timeline', 'Timelines', (a) => a.isTimeline]];

  async function loadGallery() {
    const res = await guard(() => cap.listAssets());
    if (!res) return;
    state.assets = res.assets;
    renderGallery();
  }

  function starRow(asset) {
    const wrap = h('div', { class: 'stars' });
    const paint = () => wrap.querySelectorAll('.star').forEach((s, i) => s.classList.toggle('on', asset.rating !== null && i < asset.rating));
    for (let n = 1; n <= 5; n++) {
      wrap.append(h('button', { class: 'star', type: 'button', title: `${n} star${n > 1 ? 's' : ''}`, text: '★', 'data-n': String(n), onclick: async (ev) => {
        ev.stopPropagation();
        const next = asset.rating === n ? 0 : n; // clicking the current rating clears it
        const r = await guard(() => cap.rateAsset(asset.stem, next));
        if (r) { asset.rating = r.rating; paint(); }
      } }));
    }
    paint();
    return wrap;
  }

  function renderGallery() {
    const bar = $('gal-filters');
    bar.replaceChildren(...FILTERS.map(([key, label, fn]) => {
      const n = state.assets.filter(fn).length;
      return h('button', { class: 'fchip' + (state.filter === key ? ' active' : ''), type: 'button', text: `${label} ${n}`, onclick: () => { state.filter = key; renderGallery(); } });
    }));
    const fn = FILTERS.find((f) => f[0] === state.filter)[2];
    const q = state.search.toLowerCase();
    let list = state.assets.filter(fn).filter((a) => !q || a.stem.toLowerCase().includes(q) || a.visualType.includes(q));
    if (state.sort === 'rating') list.sort((a, b) => (b.rating || 0) - (a.rating || 0) || a.stem.localeCompare(b.stem));
    else if (state.sort === 'new') list.sort((a, b) => b.mtime - a.mtime);
    $('gal-empty').classList.toggle('hidden', state.assets.length > 0);
    state.shown = list.filter(canRaster).map((a) => a.stem);
    $('gal-grid').replaceChildren(...list.map((a) => h('div', { class: 'acard' + (state.raster.has(a.stem) ? ' picked' : '') },
      h('button', { class: 'thumb', type: 'button', title: 'Click to enlarge', onclick: () => openModal(a) }, h('img', { src: a.url, alt: a.stem, loading: 'lazy' })),
      h('div', { class: 'ainfo' },
        h('div', { class: 'aname', text: a.stem }),
        h('div', { class: 'ameta' }, h('span', { class: 'chip info', text: a.kind }), a.rasterized ? h('span', { class: 'chip ok', title: a.raster ? `${a.raster.provider} ${a.raster.model} (estimated $${a.raster.estimated_usd})` : '', text: 'rasterized' }) : null, h('span', { class: 'chip', text: a.visualType }), a.hasSetting ? h('span', { class: 'chip ok', title: 'A Resolve MultiText .setting file sits beside this SVG', text: '.setting' }) : null, a.used === true ? h('span', { class: 'chip ok', text: 'used in Resolve' }) : a.used === false ? h('span', { class: 'chip warn', text: 'not used' }) : null),
        starRow(a),
        pickBox(a.stem, canRaster(a)),
        assetButtons(a)))));
    updateRasterUI();
  }
  function assetButtons(a) {
    return h('div', { class: 'abtns' },
      a.kind === 'SVG' ? h('button', { class: 'btn', type: 'button', text: 'Open in browser', title: 'See this SVG in your web browser', onclick: (ev) => { ev.stopPropagation(); guard(() => cap.previewAsset(a.file)); } }) : null,
      h('button', { class: 'btn', type: 'button', text: 'Regenerate', title: 'Make this one again (replaces the file)', onclick: (ev) => {
        ev.stopPropagation();
        if (state.running) { toast('A job is already running.', 'bad'); return; }
        if (!confirm('Regenerate ' + a.stem + '?\n\nThis asks Gemini again and replaces the current file. Other shots are not touched.')) return;
        start('generate', undefined, a.stem);
      } }));
  }
  $('gal-search').addEventListener('input', (e) => { state.search = e.target.value; renderGallery(); });
  $('gal-sort').addEventListener('change', (e) => { state.sort = e.target.value; renderGallery(); });
  $('btn-gal-refresh').addEventListener('click', loadGallery);
  $('btn-gal-open').addEventListener('click', () => guard(() => cap.openAssets()));

  function openModal(a) {
    $('modal-body').replaceChildren(
      h('img', { src: a.url, alt: a.stem }),
      h('div', { class: 'aname', text: a.file, style: undefined }),
      h('div', { class: 'muted small', text: `${a.kind} · ${a.visualType} · ${(a.size / 1024).toFixed(0)} KB${a.screenTimeSec ? ' · screen time ' + a.screenTimeSec + 's' : ''}` }),
      starRow(a),
      h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', text: 'Show in folder', onclick: () => guard(() => cap.showAsset(a.file)) }), a.kind === 'SVG' ? h('button', { class: 'btn', type: 'button', text: 'Open in browser', onclick: () => guard(() => cap.previewAsset(a.file)) }) : null, a.hasSetting ? h('button', { class: 'btn', type: 'button', text: 'Show .setting', onclick: () => guard(() => cap.showSetting(a.file)) }) : null, h('button', { class: 'btn', type: 'button', text: 'Regenerate', onclick: () => { if (state.running) { toast('A job is already running.', 'bad'); return; } if (!confirm('Regenerate ' + a.stem + '? This replaces the current file.')) return; $('modal').classList.add('hidden'); start('generate', undefined, a.stem); } })));
    $('modal').classList.remove('hidden');
  }
  const closeModal = () => { $('modal').classList.add('hidden'); renderGallery(); };
  $('modal-x').addEventListener('click', closeModal);
  $('modal').addEventListener('click', (e) => { if (e.target === $('modal')) closeModal(); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !$('modal').classList.contains('hidden')) closeModal(); });

  // ---------- analytics ----------
  async function loadAnalytics() {
    const a = await guard(() => cap.analytics());
    if (!a) return;
    const tile = (l, n, extra) => h('div', { class: 'stat' }, h('div', { class: 'stat-n', text: String(n) }), h('div', { class: 'stat-l', text: l }), extra || null);
    const max = Math.max(1, ...a.types.map((t) => t.count));
    const hmax = Math.max(1, ...a.histogram.map((x) => x.count));
    put($('an-body'),
      h('div', { class: 'stats' },
        tile('Total assets', a.total),
        tile('Average rating', a.averageRating === null ? '–' : a.averageRating.toFixed(1), h('div', { class: 'stat-l', text: `${a.ratedCount} rated` })),
        tile('Used in Resolve', a.usedInResolve),
        tile('Unused', a.unused)),
      a.notYetChecked === a.total && a.total > 0
        ? h('div', { class: 'note', text: 'No Resolve data yet. Use Import Resolve EDL on the Settings & Generate screen to mark which assets made it into your edit.' }) : null,
      h('div', { class: 'two' },
        h('div', { class: 'card' }, h('h2', { text: 'Most-used visual types' }),
          h('div', { class: 'rows' }, ...(a.types.length ? a.types.slice(0, 10).map((t) => {
            const fill = h('div', { class: 'fill' }); fill.style.width = (t.count / max * 100) + '%';
            return h('div', { class: 'r' }, h('span', { text: t.type }), h('div', { class: 'track' }, fill), h('span', { class: 'muted', text: `${t.count}${t.avgRating !== null ? ' · ' + t.avgRating + '★' : ''}` }));
          }) : [h('p', { class: 'muted', text: 'Nothing yet.' })]))),
        h('div', { class: 'card' }, h('h2', { text: 'Ratings' }),
          h('div', { class: 'hist' }, ...a.histogram.map((x) => {
            const bar = h('div', { class: 'hbar' }); bar.style.height = (x.count / hmax * 90) + 'px';
            return h('div', { class: 'hcol' }, h('span', { text: String(x.count) }), bar, h('span', { text: x.stars + '★' }));
          })),
          h('p', { class: 'muted small', text: a.utilizationPct === null ? 'Utilization appears after you import a Resolve EDL.' : `Utilization: ${a.utilizationPct}% of checked assets were used in Resolve.` }))),
      a.unusedList.length ? h('div', { class: 'card' }, h('h2', { text: `Unused assets (${a.unusedList.length})` }), h('p', { class: 'muted small', text: a.unusedList.join(', ') })) : null);
  }
  $('btn-an-refresh').addEventListener('click', loadAnalytics);

  // ---------- settings ----------
  const forms = {};
  async function loadSettings() {
    for (const name of ['project_style', 'approved_sources', 'brand_card']) {
      if (!forms[name]) forms[name] = createConfigForm($('form-' + name), name, $('path-' + name), toast);
      await guard(() => forms[name].load());
    }
    const i = state.info;
    $('about-install').replaceChildren(...[
      ['Version', i.version], ['Engine', i.engine === 'python' ? (i.packaged ? 'Python engine (bundled cap.exe)' : 'Python engine (py -m cap)') : (i.runner === 'npm' ? 'npm backend (npm run)' : 'npm backend (bundled Node)')],
      ['Workspace', i.workspace], ['Input folder', i.inputDir || '(none)'], ['Output folder', i.outputDir],
      ['Resolve exports', i.exportsDir],
      ['Commands', Object.values(i.scripts).join(', ')],
    ].flatMap(([k, v]) => [h('dt', { text: k }), h('dd', { text: v })]));
  }

  // ---------- 1.0.1: mini bars, audio pages, ElevenLabs voices ----------
  const minis = {};
  function miniBar(host, goLabel, goTip, onGo) {
    const name = h('span', { class: 'muted small mini-name', text: 'Nothing chosen yet' });
    const go = h('button', { class: 'btn primary', type: 'button', text: goLabel, title: goTip, onclick: onGo });
    put($(host),
      h('button', { class: 'btn', type: 'button', text: 'Choose script…', onclick: async () => { const p = await guard(() => cap.pickScript()); if (p) chooseInput(p); } }),
      h('button', { class: 'btn', type: 'button', text: 'Choose folder…', onclick: async () => { const p = await guard(() => cap.pickFolder()); if (p) chooseInput(p); } }),
      name, go);
    minis[host] = { name, go };
  }
  function refreshMini() {
    const label = state.lastScript ? 'Script: ' + state.lastScript.name + (state.scan && state.scan.count ? ` · ${state.scan.count} shots parsed` : '')
      : state.scan ? 'Folder: ' + baseName(state.scan.folder) + ` · ${state.scan.count} shots` : 'Nothing chosen yet';
    Object.values(minis).forEach((m) => { m.name.textContent = label; m.go.disabled = state.running; });
  }
  const needShots = (msg) => { if (!state.scan || !state.scan.count) { toast(msg || 'Parse a script on Script: Shotlist first.', 'bad'); return false; } return true; };
  miniBar('mini-shotlist', 'Create shot list (text only)', 'Parses ONLY the script text into shot files. No pictures and no audio.', () => parseScript({ dialog: false, fx: false, stay: true }));
  miniBar('mini-timeline', 'Generate visuals', 'Must have pre-parsed script from the shotlist', () => { if (needShots('Must have a pre-parsed script from the shotlist. Create it on Script: Shotlist first.')) start('generate', { folder: state.scan.folder, stay: true }); });
  miniBar('mini-audiodialog', 'Generate dialog audio', 'Parses the spoken lines (if needed), then records each one with ElevenLabs.', () => audioFlow('dialog'));
  miniBar('mini-audiofx', 'Generate sound FX audio', 'Finds sounds in the script (if needed), then makes each one with ElevenLabs.', () => audioFlow('fx'));
  $('btn-gen-dialog').addEventListener('click', () => audioFlow('dialog'));
  $('btn-gen-fx').addEventListener('click', () => audioFlow('fx'));

  // top-of-window job bar, so a job started from any tab can be followed
  function jobBar(on, text) { $('jobbar').classList.toggle('hidden', !on); if (text) $('jobbar-text').textContent = text + '…'; if (on && !state.sideOn) { state.sideOn = true; $('side-log').textContent = ''; $('side-bar').dataset.pct = ''; $('side-bar').style.width = ''; } sideState(on ? 'run' : null, text); }
  // small status bar + log under About in the left menu, so nobody has to scroll to see what is happening
  function sideState(mode, text) {
    const chip = $('side-state'), bar = $('side-bar');
    if (mode === 'run') { chip.textContent = 'Running'; chip.className = 'chip warn'; bar.classList.remove('failed'); if (!bar.dataset.pct) bar.classList.add('run'); $('side-title').textContent = text || ''; }
    else if (mode === 'ok' || mode === 'warn' || mode === 'bad') { chip.textContent = mode === 'ok' ? 'Done' : mode === 'warn' ? 'Done, warnings' : 'Failed'; chip.className = 'chip ' + mode; bar.classList.remove('run'); bar.classList.toggle('failed', mode === 'bad'); if (mode !== 'bad') bar.style.width = '100%'; }
  }
  function sideLog(line) { const l = $('side-log'); l.textContent += line + '\n'; if (l.textContent.length > 20000) l.textContent = l.textContent.slice(-12000); l.scrollTop = l.scrollHeight; }
  cap.onJobEvent((ev) => {
    if (ev.type === 'log') { if (!state.sideOn) { state.sideOn = true; $('side-log').textContent = ''; $('side-bar').dataset.pct = ''; $('side-bar').style.width = ''; sideState('run', TITLES[state.runKind] || ''); } sideLog(ev.line); }
    else if (ev.type === 'progress') { const b = $('side-bar'); if (typeof ev.percent === 'number' && ev.percent > 0) { b.dataset.pct = '1'; b.classList.remove('run'); b.style.width = ev.percent + '%'; } }
    else if (ev.type === 'end') { state.sideOn = false; $('side-bar').dataset.pct = ''; sideState(ev.ok === false ? 'bad' : 'ok'); }
  });
  $('jobbar-show').addEventListener('click', () => go('generate'));

  // ---- ElevenLabs key / voices state ----
  state.voiceMap = {}; state.voices = null; state.elevenKey = false; state.pick = { dialog: new Set(), fx: new Set() }; state.audioItems = { dialog: [], fx: [] };
  async function loadAudioKey() {
    const st = await cap.keyStatus('elevenlabs').catch(() => null);
    state.elevenKey = !!(st && st.set);
    const c = $('audio-key-chip'); c.textContent = state.elevenKey ? 'ElevenLabs key saved' : 'ElevenLabs key not set'; c.className = 'chip ' + (state.elevenKey ? 'ok' : 'warn');
    state.voices = await cap.voicesCached().catch(() => null);
    state.voiceMap = await cap.voiceMapGet().catch(() => ({})) || {};
  }
  const fmtMS = (sec) => { sec = Math.round(sec || 0); return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`; };
  function updateAudioButtons() {
    const has = !!(state.scan && state.scan.count > 0);
    ['btn-gen-dialog', 'btn-gen-fx'].forEach((id) => { $(id).disabled = !has || state.running; });
    refreshMini();
  }
  function showAudioPlan(a) {
    const d = a.dialog || {}, f = a.fx || {};
    const t = [];
    if (d.files) t.push(`Dialog: ${d.files} lines, about ${d.est_text} (min:sec) of speech`);
    if (f.files) t.push(`Sound FX: ${f.files} effects, about ${f.est_text} (min:sec)`);
    $('parse-audio-plan').textContent = t.length ? t.join('   ·   ') + '. Estimates of audio length, not credits.' : '';
    $('parse-audio-plan-row').classList.toggle('hidden', !t.length);
    loadAudioPlan();
  }
  async function loadAudioPlan() {
    const el = $('audio-plan');
    if (!state.scan || !state.scan.count) { el.textContent = 'Parse a script with Parse dialog / Parse sound FX ticked (step 5) to plan the audio.'; return; }
    const parts = [];
    for (const k of ['dialog', 'fx']) {
      const e = await cap.audioEstimate(k, []).catch(() => null);
      if (e && e.files) parts.push(`${k === 'dialog' ? 'Dialog' : 'Sound FX'}: ${e.files} to record, about ${e.est_text} (min:sec) of audio`);
    }
    el.textContent = parts.length ? parts.join('   ·   ') + ' (estimates of audio length, not credits).' : 'Nothing left to record. Parse more with step 5 (tick Parse dialog / Parse sound FX), or use the Audio tabs to remake clips.';
  }

  // ---- generate audio: parse first when needed, then confirm the size, then record ----
  // pre-flight panel: key, voices, size, credits left; nothing is spent until "Record now"
  function preflight(kind, e, items, only) {
    return new Promise(async (resolve) => {
      const list = $('pf-list'), go = $('pf-go');
      const li = (cls, mark, text) => h('li', {}, h('span', { class: cls, text: mark }), h('span', { text }));
      const voices = allVoices ? allVoices() : [];
      const nameOf = (id) => { const v = voices.find((x) => (x.id || x.voice_id) === id); return v ? v.name : id; };
      const todo = items.filter((i) => !i.hasAudio || only.includes(i.stem));
      const rows = [li('ok', '✓', 'ElevenLabs key is saved.')];
      let blocked = false;
      if (kind === 'dialog') {
        const sp = [...new Set(todo.map((i) => i.speaker).filter(Boolean))];
        rows.push(li('ok', '✓', `Default voice: ${nameOf(state.voiceMap.default)}.`));
        sp.forEach((s) => rows.push(li('ok', '•', `${s}: ${state.voiceMap[s] ? nameOf(state.voiceMap[s]) : 'default voice'}`)));
      }
      rows.push(li('ok', '✓', kind === 'dialog' ? `${e.files} line(s), about ${e.est_text} (min:sec) of speech, ${e.characters} characters.` : `${e.files} sound effect(s), about ${e.est_text} (min:sec) of sound.`));
      const credits = li('warn', '…', 'Checking your remaining credits…');
      rows.push(credits);
      put(list, ...rows);
      $('pf-title').textContent = kind === 'dialog' ? 'Ready to record dialog?' : 'Ready to make sound effects?';
      $('pf-note').textContent = 'Recording spends credits from your ElevenLabs plan. Lengths and costs are estimates (about one credit per character for speech; sound effects are not estimated).';
      go.disabled = false;
      $('preflight').classList.remove('hidden'); go.focus();
      const close = (v) => { $('preflight').classList.add('hidden'); go.onclick = $('pf-cancel').onclick = null; document.removeEventListener('keydown', esc); resolve(v); };
      const esc = (k) => { if (k.key === 'Escape') close(false); };
      document.addEventListener('keydown', esc);
      go.onclick = () => close(true); $('pf-cancel').onclick = () => close(false);
      const c = await guard(() => cap.audioCredits());
      const fresh = li('warn', '?', 'Remaining credits unknown.');
      if (c && c.remaining != null) {
        const short = kind === 'dialog' && e.characters > c.remaining;
        const t = `${c.remaining.toLocaleString()} credits left of ${(c.limit || 0).toLocaleString()}${c.tier ? ' (' + c.tier + ' plan)' : ''}.` + (short ? ' This run needs more than that; it will stop when you run out.' : '');
        credits.replaceWith(li(short ? 'bad' : 'ok', short ? '!' : '✓', t));
      } else credits.replaceWith(li('warn', '?', 'Remaining credits unknown. ' + ((c && c.reason) || '')));
      void fresh;
    });
  }
  async function audioFlow(kind, only) {
    if (!needShots('Parse a script first (Script: Shotlist), then come back.')) return;
    if (!state.elevenKey) { toast('Add your ElevenLabs key first: Settings tab > ElevenLabs.', 'bad'); return; }
    if (kind === 'dialog' && !state.voiceMap.default) { toast('Choose a default voice first: Settings tab > ElevenLabs > Load my voices > Use as default.', 'bad'); return; }
    const items = await guard(() => cap.audioList(kind));
    if (!items) return;
    if (!items.length) {
      state.after = () => audioFlow(kind);
      const r = await guard(() => cap.audioParse({ dialog: kind === 'dialog', fx: kind === 'fx' }));
      if (r) { state.running = true; state.runKind = 'audioparse'; $('card-progress').classList.remove('hidden'); $('log').textContent = ''; jobBar(true, TITLES.audioparse); updateButtons(); }
      else state.after = null;
      return;
    }
    const e = await guard(() => cap.audioEstimate(kind, only || []));
    if (!e) return;
    if (!e.files) { toast(kind === 'dialog' ? 'Every dialog line already has audio. Tick Reparse on the lines to remake.' : 'Every sound effect already has audio. Tick Reparse to remake.', ''); return; }
    if (!(await preflight(kind, e, items, only || []))) return;
    const r = await guard(() => cap.audioRun(kind, only || []));
    if (!r) return;
    state.running = true; state.runKind = 'audio'; state.audioKind = kind;
    $('card-progress').classList.remove('hidden'); $('log').textContent = '';
    jobBar(true, TITLES.audio); updateButtons();
  }
  cap.onJobEvent((ev) => {
    if (ev.type === 'audioparse') { state.audioInfo = ev.info; showAudioPlan(ev.info); }
    else if (ev.type === 'audio') {
      const r = ev.result || {};
      if (!r.dry_run) toast(`${r.generated || 0} clip(s) made${r.failed ? `, ${r.failed} failed` : ''}${r.abort_reason ? '. Stopped: ' + r.abort_reason : ''}.`, r.failed || r.abort_reason ? 'bad' : 'good');
    } else if (ev.type === 'end') {
      jobBar(false);
      if (ev.kind === 'audioparse' || ev.kind === 'audio') {
        const after = state.after; state.after = null;
        if (ev.kind === 'audioparse' && ev.ok && after) after();
        loadAudioPlan(); ['dialog', 'fx'].forEach((k) => { if ($('page-audio' + (k === 'dialog' ? 'dialog' : 'fx')).classList.contains('active')) loadAudioPage(k); });
      }
      refreshMini();
    }
  });

  // ---- voice dropdown with preview (shared by the Settings card and the Dialog page) ----
  const allVoices = () => { const g = (state.voices && state.voices.groups) || {}; return [].concat(g.custom || [], g.library || [], g.default_community || []); };
  const voiceById = (id) => allVoices().find((v) => v.id === id);
  let previewAudio = null;
  function playPreview(url) {
    if (!url) { toast('This voice has no preview sample.', ''); return; }
    try { if (previewAudio) previewAudio.pause(); previewAudio = new Audio(url); previewAudio.play().catch((e) => toast('Could not play the sample: ' + e.message, 'bad')); } catch (e) { toast('Could not play the sample.', 'bad'); }
  }
  function voiceSelect(list, current, onChange, withBlank) {
    const sel = h('select', {}, withBlank ? h('option', { value: '', text: withBlank }) : null, ...list.map((v) => h('option', { value: v.id, text: v.name + (v.desc ? ' · ' + v.desc : '') })));
    sel.value = current && list.some((v) => v.id === current) ? current : (withBlank ? '' : (list[0] ? list[0].id : ''));
    sel.addEventListener('change', () => onChange(sel.value));
    const play = h('button', { class: 'btn play', type: 'button', title: 'Play the sample (free: no credits used)', text: '▶', onclick: () => { const v = voiceById(sel.value); playPreview(v && v.preview_url); } });
    return { sel, el: h('span', { class: 'row vsel' }, sel, play) };
  }

  // ---- Settings > ElevenLabs ----
  const eMsg = (t, k) => { const n = $('eleven-msg'); n.textContent = t; n.className = 'note ' + (k || ''); n.classList.toggle('hidden', !t); };
  async function loadEleven() {
    await loadAudioKey();
    const st = { keys: { elevenlabs: { set: state.elevenKey } } };
    if (!provState.cfg) provState.cfg = { keys: {} };
    provState.cfg.keys = Object.assign({}, provState.cfg.keys, st.keys);
    const groups = [['default_community', 'Default & community voices'], ['library', 'Voices saved in my Voice Lab'], ['custom', 'My custom instant voice clones']];
    const shown = state.elevenShown || (state.elevenShown = { default_community: true, library: true, custom: true });
    const g = (state.voices && state.voices.groups) || {};
    const defV = voiceById(state.voiceMap.default);
    const body = [keyRow('elevenlabs'),
      h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', text: state.voices ? 'Reload my voices' : 'Test and load my voices', onclick: async () => {
        eMsg('Asking ElevenLabs for your voices…', '');
        const v = await guard(() => cap.voicesLoad());
        if (v) { state.voices = v; eMsg(`Found ${v.counts.default_community} default/community, ${v.counts.library} Voice Lab and ${v.counts.custom} custom voices. Their sample links were saved, so playing them uses no credits.${(v.notes || []).length ? ' ' + v.notes.join(' ') : ''}`, 'good'); loadEleven(); }
        else eMsg('Could not load voices. Check the key (Test) and that it may read voices.', 'bad');
      } }), h('span', { class: 'muted small', text: state.voices ? 'Voices loaded ' + new Date(state.voices.at).toLocaleString() : 'One call; it uses no credits.' })),
      h('p', { class: 'small', text: defV ? `Default voice: ${defV.name}` : (state.voiceMap.default ? 'Default voice is saved (not in the loaded list).' : 'No default voice chosen yet.') })];
    if (state.voices) {
      for (const [key, label] of groups) {
        const list = g[key] || [];
        const box = h('input', { type: 'checkbox', ...(shown[key] ? { checked: true } : {}) });
        const holder = h('div', { class: 'vgroup-body' });
        const paint = () => {
          holder.replaceChildren();
          if (!shown[key]) return;
          if (!list.length) { holder.append(h('span', { class: 'muted small', text: 'None found.' })); return; }
          const vs = voiceSelect(list, state.voiceMap.default, () => {});
          holder.append(vs.el, h('button', { class: 'btn', type: 'button', text: 'Use as default voice', onclick: async () => { const m = await guard(() => cap.voiceMapSet({ ...state.voiceMap, default: vs.sel.value })); if (m) { state.voiceMap = m; toast('Default voice saved.', 'good'); loadEleven(); } } }));
        };
        box.addEventListener('change', () => { shown[key] = box.checked; paint(); });
        body.push(h('div', { class: 'vgroup' }, h('label', { class: 'check' }, box, ` ${label} (${list.length})`), holder));
        paint();
      }
    }
    put($('eleven-body'), body);
  }

  // ---- Audio pages ----
  const AP = { dialog: { list: 'ad-list', empty: 'ad-empty', reparse: 'ad-reparse', btn: 'btn-ad-reparse', plan: 'ad-plan' }, fx: { list: 'af-list', empty: 'af-empty', reparse: 'af-reparse', btn: 'btn-af-reparse', plan: 'af-plan' } };
  function audioStars(kind, it) {
    const wrap = h('div', { class: 'stars' });
    const paint = () => wrap.querySelectorAll('.star').forEach((s, i) => s.classList.toggle('on', it.rating !== null && i < it.rating));
    for (let n = 1; n <= 5; n++) wrap.append(h('button', { class: 'star', type: 'button', title: `${n} star${n > 1 ? 's' : ''}`, text: '★', onclick: async () => { const r = await guard(() => cap.audioRate(kind, it.stem, it.rating === n ? 0 : n)); if (r) { it.rating = r.rating; paint(); } } }));
    paint();
    return wrap;
  }
  function paintReparse(kind) {
    const n = state.pick[kind].size, b = $(AP[kind].btn);
    b.textContent = `Reparse ticked (${n})`; b.disabled = !n || state.running;
  }
  // waveform strip: the main process hands over the mp3 bytes, Web Audio decodes them, a canvas draws the peaks
  let actx = null; let waveChain = Promise.resolve();
  function waveCanvas(kind, it) {
    const cv = h('canvas', { class: 'wave', width: 260, height: 30, title: 'Waveform' });
    waveChain = waveChain.then(async () => {
      const g = cv.getContext('2d'); const mid = 15;
      const line = (c) => { g.fillStyle = c; g.fillRect(0, mid, 260, 1); };
      try {
        const bytes = await cap.audioBytes(kind, it.stem);
        actx = actx || new (window.AudioContext || window.webkitAudioContext)();
        const buf = await actx.decodeAudioData(new Uint8Array(bytes).buffer);
        const d = buf.getChannelData(0), step = Math.max(1, Math.floor(d.length / 260));
        g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#4aa3ff';
        for (let x = 0; x < 260; x++) { let m = 0; for (let i = x * step, e = Math.min(d.length, i + step); i < e; i += 8) m = Math.max(m, Math.abs(d[i])); const hh = Math.max(1, m * 28); g.fillRect(x, mid - hh / 2, 1, hh); }
      } catch (e) { line('#888'); cv.title = 'Waveform not available for this clip'; }
    });
    return cv;
  }
  async function loadAudioPage(kind) {
    const a = AP[kind];
    await loadAudioKey();
    const items = (await guard(() => cap.audioList(kind))) || [];
    state.audioItems[kind] = items;
    $(a.empty).classList.toggle('hidden', items.length > 0);
    $(a.reparse).classList.toggle('hidden', items.length === 0);
    state.pick[kind] = new Set([...state.pick[kind]].filter((s) => items.some((i) => i.stem === s)));
    const made = items.filter((i) => i.hasAudio).length;
    const secs = items.reduce((t, i) => t + (i.seconds || 0), 0);
    $(a.plan).textContent = items.length ? `${items.length} ${kind === 'dialog' ? 'lines' : 'effects'}, ${made} with audio${secs ? `, about ${fmtMS(secs)} (min:sec) recorded so far (estimate)` : ''}.` : '';
    if (kind === 'dialog') renderDialogVoices(items);
    put($(a.list), items.map((it) => h('div', { class: 'arow' },
      h('label', { class: 'check areparse', title: 'Remake only the ticked clips' }, h('input', { type: 'checkbox', ...(state.pick[kind].has(it.stem) ? { checked: true } : {}), onchange: (e) => { if (e.target.checked) state.pick[kind].add(it.stem); else state.pick[kind].delete(it.stem); paintReparse(kind); } }), ' Reparse'),
      h('div', { class: 'abody' },
        h('div', { class: 'aname', text: it.stem + (it.speaker ? ' · ' + it.speaker : '') }),
        h('div', { class: 'muted small', text: it.time + (it.est ? ` · est. ${it.est}` : '') + (it.duration ? ` · ${it.duration}s` : '') }),
        h('div', { class: 'atext', text: it.text })),
      h('div', { class: 'aplay' }, it.hasAudio ? waveCanvas(kind, it) : null, it.hasAudio ? h('audio', { controls: true, preload: 'none', src: it.url }) : h('span', { class: 'chip warn', text: 'no audio yet' }), it.hasAudio ? audioStars(kind, it) : null))));
    paintReparse(kind);
  }
  function renderDialogVoices(items) {
    const box = $('ad-voices');
    const speakers = [...new Set(items.map((i) => i.speaker).filter(Boolean))];
    const list = allVoices();
    box.classList.toggle('hidden', !items.length);
    if (!items.length) return;
    if (!list.length) { put(box, h('p', { class: 'small', text: 'Load your voices first: Settings tab > ElevenLabs > Test and load my voices.' })); return; }
    const row = (label, key, blank) => {
      const vs = voiceSelect(list, state.voiceMap[key], async (v) => { const m = await guard(() => cap.voiceMapSet({ ...state.voiceMap, [key]: v || undefined })); if (m) state.voiceMap = m; }, blank);
      return h('div', { class: 'prov-row' }, h('label', { text: label }), vs.el);
    };
    put(box, h('h3', { text: 'Voices for this script' }), row('Default voice', 'default'), ...speakers.map((sp) => row(sp, sp, 'Use the default voice')),
      h('p', { class: 'muted small', text: 'Each speaker in the script can have its own voice. Press ▶ to hear a free sample. Changing a voice does not remake clips: tick Reparse on the lines you want redone.' }));
  }
  ['dialog', 'fx'].forEach((k) => {
    $(AP[k].btn).addEventListener('click', () => audioFlow(k, [...state.pick[k]]));
    $(k === 'dialog' ? 'btn-ad-none' : 'btn-af-none').addEventListener('click', () => { state.pick[k].clear(); loadAudioPage(k); });
    $(k === 'dialog' ? 'btn-ad-refresh' : 'btn-af-refresh').addEventListener('click', () => loadAudioPage(k));
  });

  // ---------- boot ----------
  // ---------- Gemini model picker ----------
  const MODEL_BADGE = { ok: 'works', rate_limit: 'works (busy)', busy: 'works (busy)', no_quota: 'no free quota', gone: 'retired', auth: 'key problem', error: 'error' };
  async function loadModelLine() {
    const m = await cap.modelState().catch(() => null);
    const line = $('model-line');
    if (!m || !m.supported) { line.textContent = ''; return; }
    const shown = m.selected === 'auto' ? 'Auto' + (m.lastWorked ? ' (last worked: ' + m.lastWorked + ')' : '')
      : (m.retired && m.lastWorked ? m.selected + ' was retired by Google, using ' + m.lastWorked : m.selected);
    line.textContent = 'Model: ' + shown + '. Change it in Settings.';
  }
  function modelMsg(text, kind) {
    const n = $('model-msg'); n.textContent = text; n.className = 'note ' + (kind || ''); n.classList.toggle('hidden', !text);
  }
  function fillModelSelect(res) {
    const sel = $('sel-model');
    const status = Object.fromEntries((res.probe || []).map((p) => [p.model, p.status]));
    const names = (res.text || []).map((m) => m.name);
    const opts = [h('option', { value: 'auto', text: 'Auto (recommended)' + (res.lastWorked ? ' - last worked: ' + res.lastWorked : '') })];
    const all = names.includes(res.selected) || res.selected === 'auto' ? names : [res.selected, ...names];
    for (const n of all) {
      const meta = (res.text || []).find((m) => m.name === n) || {};
      opts.push(h('option', { value: n, text: n + (meta.preview ? ' (preview)' : '') + (status[n] ? '  -  ' + (MODEL_BADGE[status[n]] || status[n]) : '') + (names.includes(n) ? '' : '  -  not in Google\'s list') }));
    }
    sel.replaceChildren(...opts);
    sel.value = res.selected;
  }
  function fillImageSelect(res) {
    const sel = $('sel-imgmodel');
    const names = (res.image || []).map((m) => m.name);
    const cur = res.selectedImage || 'auto';
    const opts = [h('option', { value: 'auto', text: 'Auto (recommended)' })];
    for (const n of (names.includes(cur) || cur === 'auto' ? names : [cur, ...names])) opts.push(h('option', { value: n, text: n }));
    sel.replaceChildren(...opts);
    sel.value = cur;
    if (!names.length) sel.title = 'Press "Refresh list from Google" above to load the image models your key can see.';
  }
  $('sel-imgmodel').addEventListener('change', async () => {
    const r = await guard(() => cap.setImageModel($('sel-imgmodel').value));
    if (r) toast(r.selectedImage === 'auto' ? 'Image model: Auto' : 'Image model set to ' + r.selectedImage, 'good');
  });
  async function loadModels(opts) {
    const o = opts || {};
    const st = await cap.modelState().catch(() => null);
    if (st && !st.supported) { $('card-model').classList.add('hidden'); return; }
    $('card-model').classList.remove('hidden');
    modelMsg(o.probe ? 'Testing models with Google... this can take up to a minute.' : 'Asking Google which models your key can use...', '');
    try {
      const res = await cap.listModels(o);
      fillModelSelect(res);
      state.models = res;
      $('model-diag').classList.toggle('hidden', !!res.ok);
      fillImageSelect(res);
      if (!res.ok) modelMsg(res.error || 'Google returned no models for this key.', 'bad');
      else {
        const good = (res.probe || []).filter((p) => ['ok', 'rate_limit', 'busy'].includes(p.status)).length;
        modelMsg((res.source === 'cache' ? 'Saved list (press Refresh to ask Google again). ' : 'List from Google. ') + res.text.length + ' models.' + (o.probe ? ` ${good} of ${res.probe.length} tested work for you.` : ''), 'good');
      }
    } catch (e) {
      const cur = st || { selected: 'auto', lastWorked: null };
      fillModelSelect({ text: [], selected: cur.selected, lastWorked: cur.lastWorked });
      $('model-diag').classList.remove('hidden');
      modelMsg(e.message + ' You can still use Auto.', 'bad');
    }
  }
  $('btn-model-refresh').addEventListener('click', () => loadModels({ refresh: true }));
  $('btn-model-test').addEventListener('click', () => loadModels({ refresh: true, probe: true }));
  $('sel-model').addEventListener('change', async () => {
    const r = await guard(() => cap.setModel($('sel-model').value));
    if (r) toast(r.selected === 'auto' ? 'Model: Auto' : 'Model set to ' + r.selected, 'good');
  });


  // ---------- Script Studio (v1.0.78): cue scripts, plain/table views, 3-column import ----------
  const CUE_TEMPLATES = [
    ['[AT 00:00:00]', 'Time: start the next line at'], ['[PAUSE 2s]', 'Time: silence'], ['[CHAPTER Name]', 'Time: chapter marker'], ['[PACE slow]', 'Time: speaking speed'],
    ['[FX] a soft chime', 'Sound: effect here'], ['[AMBIENCE] quiet room tone', 'Sound: background bed'], ['[MUSIC in, calm piano]', 'Sound: music cue'], ['[MUSIC duck]', 'Sound: lower the music'], ['[MUSIC out]', 'Sound: music ends'],
    ['[CARD] Your card text', 'Screen: full-screen text card'], ['[CARD name] Your card text', 'Screen: named card (reusable)'], ['[REPEAT name]', 'Screen: bring a named card back'],
    ['[LOWER-THIRD] Name or label', 'Screen: lower third'], ['[CAPTION] Words on screen', 'Screen: caption'], ['[CALLOUT] Short label', 'Screen: callout'],
    ['[BAR] ONE | TWO | THREE', 'Screen: word bar along the bottom'], ['[HIGHLIGHT] ONE', 'Screen: light one word in the bar'], ['[TIP] Title | body | pinned note', 'Screen: tip card'],
    ['[COUNTDOWN 5-1]', 'Screen: numeral cards for spoken numbers'], ['[DISCLAIMER] Not medical advice', 'Screen: reusable disclaimer'],
    ['[BROLL] what to cut to', 'Edit: b-roll idea'], ['[TRANSITION] dissolve', 'Edit: transition'], ['[STYLE] warm documentary look', 'Edit: look for the shots that follow'],
    ['[NOTE] note to self', 'Notes: never exported'], ['[TODO] fix this', 'Notes: flagged in the warnings'], ['[SOURCE] https://', 'Notes: saved to sources.txt'],
  ];
  const studio = { path: null, dirty: false, view: 'text', timer: null, seq: 0 };
  function studioSetView(v) {
    studio.view = v;
    $('st-view-text').classList.toggle('seg-on', v === 'text'); $('st-view-text').setAttribute('aria-pressed', String(v === 'text'));
    $('st-view-table').classList.toggle('seg-on', v === 'table'); $('st-view-table').setAttribute('aria-pressed', String(v === 'table'));
    $('st-text').classList.toggle('hidden', v !== 'text');
    $('st-table-wrap').classList.toggle('hidden', v !== 'table');
    studioPreview();
  }
  function studioFileLine() { $('st-file').textContent = (studio.path ? baseName(studio.path) : 'Unsaved script') + (studio.dirty ? '  (changes not saved)' : ''); }
  function studioLoad(text, pathOrNull, note) {
    $('st-text').value = text; studio.path = pathOrNull; studio.dirty = !pathOrNull; studioFileLine(); studioPreview();
    if (note) toast(note, 'good');
  }
  async function studioPreview() {
    const my = ++studio.seq;
    const text = $('st-text').value;
    if (!text.trim()) { put($('st-stats')); put($('st-tbody')); $('st-warn').classList.add('hidden'); return; }
    const r = await guard(() => cap.studioPreview(text, parseInt($('st-wpm').value, 10) || 150));
    if (!r || my !== studio.seq) return;
    const mins = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
    put($('st-stats'),
      h('span', { class: 'pill', text: `${r.shots} shots` }), h('span', { class: 'pill', text: `${r.words} words` }),
      h('span', { class: 'pill', text: `about ${mins(r.dialogSeconds)} of speech` }), h('span', { class: 'pill', text: `runs to ${mins(r.runSeconds)}` }),
      ...Object.entries(r.cueCounts || {}).map(([k, n]) => h('span', { class: 'cue k-' + k, text: `${k} ${n}` })));
    const warn = $('st-warn');
    warn.classList.toggle('hidden', !(r.warnings && r.warnings.length));
    warn.className = 'note' + (r.warnings && r.warnings.length ? ' bad' : ' hidden');
    put(warn, ...(r.warnings || []).slice(0, 12).map((w) => h('div', { text: w })), (r.warnings || []).length > 12 ? h('div', { text: `…and ${r.warnings.length - 12} more` }) : null);
    put($('st-tbody'), ...r.rows.map((x) => h('tr', {},
      h('td', { class: 'tc', text: x.time }),
      h('td', { text: x.dialog || '(no dialog)' }),
      h('td', { class: 'cu' }, ...x.cues.map((c) => h('span', { class: 'cue k-' + c.kind, title: c.text, text: `${c.kind}${c.text ? ': ' + (c.text.length > 46 ? c.text.slice(0, 44) + '…' : c.text) : ''}` })),
        h('div', { class: 'muted small', text: x.visual })))));
  }
  function studioDebounced() { studio.dirty = true; studioFileLine(); clearTimeout(studio.timer); studio.timer = setTimeout(studioPreview, 900); }
  $('st-text').addEventListener('input', studioDebounced);
  $('st-wpm').addEventListener('change', studioPreview);
  $('st-view-text').addEventListener('click', () => studioSetView('text'));
  $('st-view-table').addEventListener('click', () => studioSetView('table'));
  put($('st-insert'), h('option', { value: '', text: 'Choose…' }), ...CUE_TEMPLATES.map(([t, d], i) => h('option', { value: String(i), text: d + '   ' + t })));
  $('st-insert').addEventListener('change', () => {
    const i = $('st-insert').value; if (i === '') return;
    const ta = $('st-text'), t = CUE_TEMPLATES[+i][0], a = ta.selectionStart;
    const before = ta.value.slice(0, a), nl = before && !before.endsWith('\n') ? '\n' : '';
    ta.value = before + nl + t + '\n' + ta.value.slice(ta.selectionEnd);
    ta.focus(); ta.selectionStart = ta.selectionEnd = a + nl.length + t.length + 1; $('st-insert').value = ''; studioSetView('text'); studioDebounced();
  });
  $('st-open').addEventListener('click', async () => { const r = await guard(() => cap.studioOpen()); if (r) studioLoad(r.text, r.path, 'Opened ' + r.name); });
  $('st-import').addEventListener('click', async () => {
    const r = await guard(() => cap.studioImport());
    if (r) { studioLoad(r.text, null, `Imported ${r.rows} rows, ${r.cues} cue cards and ${r.words} words from ${r.name}. Review it: PDF imports are a careful draft.`); studioSetView('table'); }
  });
  async function studioSave(saveAs) {
    const r = await guard(() => cap.studioSave($('st-text').value, studio.path, saveAs));
    if (r) { studio.path = r.path; studio.dirty = false; studioFileLine(); toast('Saved ' + r.name, 'good'); }
    return r;
  }
  $('st-save').addEventListener('click', () => studioSave(false));
  $('st-saveas').addEventListener('click', () => studioSave(true));
  $('st-make').addEventListener('click', async () => {
    if (!$('st-text').value.trim()) { toast('The script is empty.', 'bad'); return; }
    const r = await studioSave(false); if (!r) return;
    go('generate'); await chooseInput(r.path);
    toast('Press Create shot list. Cue scripts are not sent to an AI.', 'good');
  });
  $('st-demo').addEventListener('click', async () => { const t = await guard(() => cap.studioSample()); if (t) { studioLoad(t, null, 'Demo script loaded. It is fictional and safe to film.'); studioSetView('table'); } });
  $('st-rec-toggle').addEventListener('click', () => setUi({ recording: !state.ui.recording }));

  // ---------- recording mode + creator tools (both off by default) ----------
  state.ui = { recording: false, creator: false, explainer: false };
  const PAGE_NAMES = { start: 'Start Here', generate: 'Settings & Generate', studio: 'Script: Studio', shotlist: 'Script: Shotlist', timeline: 'Visuals: Storyboard', audiodialog: 'Audio: Dialog', audiofx: 'Audio: FX', gallery: 'Gallery', analytics: 'Analytics', settings: 'Settings', about: 'About' };
  function applyUi() {
    document.documentElement.classList.toggle('rec', !!state.ui.recording);
    const b = $('rec-banner'); b.classList.toggle('hidden', !state.ui.recording);
    const cur = (document.querySelector('.nav-btn.active') || {}).dataset;
    b.textContent = 'REC  ·  ' + (PAGE_NAMES[cur && cur.page] || 'CAP');
    $('chk-rec').checked = !!state.ui.recording; $('chk-creator').checked = !!state.ui.creator;
    $('st-creator').classList.toggle('hidden', !state.ui.creator);
    if (state.ui.creator) loadExplainer(); else put($('st-explainer'));
  }
  async function setUi(p) { const r = await guard(() => cap.uiSet(p)); if (r) { state.ui = r; applyUi(); } }
  async function loadExplainer() {
    const files = await guard(() => cap.studioExplainer()) || [];
    put($('st-explainer'), files.length ? h('h3', { text: 'Explainer pack (private, not part of the public repo)' }) : h('p', { class: 'muted small', text: 'No explainer pack found next to the app. (It lives in an ignored explainer folder and is never installed for other people.)' }),
      ...files.map((f) => h('details', {}, h('summary', { text: f.name }), h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', text: 'Open in the Studio', onclick: () => { studioLoad(f.text, null, 'Loaded ' + f.name); studioSetView('table'); go('studio'); } })), h('pre', { class: 'explainer-pre', text: f.text.slice(0, 6000) }))));
  }
  $('chk-rec').addEventListener('change', () => setUi({ recording: $('chk-rec').checked }));
  $('chk-creator').addEventListener('change', () => setUi({ creator: $('chk-creator').checked }));
  document.querySelectorAll('.nav-btn').forEach((b) => b.addEventListener('click', () => { if (state.ui && state.ui.recording) applyUi(); }));

  (async function boot() {
    const info = await guard(() => cap.info());
    if (!info) return;
    state.info = info;
    $('ver').textContent = 'v' + info.version;
    const chip = $('runner-chip');
    chip.textContent = info.packaged ? 'app' : 'dev';
    $('chk-linked').checked = info.outputLinked !== false;
    fillAbout();
    renderOutput();
    showKeyState(!!(info.key && info.key.set));
    if (info.inputDir) {
      const scan = await guard(() => cap.inspectShots(info.inputDir)).catch(() => null);
      if (scan) { state.scan = scan; await renderInputSummary(); }
    }
    state.ui = (await guard(() => cap.uiGet())) || state.ui; applyUi();
    await loadBrand();
    await loadRaster();
    await loadGenOptions();
    updateButtons();
    loadModelLine();
    refreshMini(); loadAudioKey(); loadAudioPlan();
    window.__cap = { chooseInput, go, state, start, loadModels, studioLoad, studioSetView };
    try { const g = sessionStorage.getItem('cap-go'); if (g) { sessionStorage.removeItem('cap-go'); go(g); } } catch (e) { /* ignore */ }
  })();
})();
