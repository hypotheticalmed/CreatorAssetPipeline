// Full app + real Python engine, offline demo mode.  Run:  xvfb-run -a electron --no-sandbox test/smoke-python.js
const fs = require('fs');
const os = require('os');
const path = require('path');

const work = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-smokepy-'));
const proj = path.join(work, 'project');
const ENGINE = path.resolve(__dirname, '..', '..');
fs.mkdirSync(proj);
for (const d of ['src', 'config', 'sample_shots']) fs.cpSync(path.join(ENGINE, d), path.join(proj, d), { recursive: true, filter: (s) => !s.includes('__pycache__') });
fs.copyFileSync(path.join(ENGINE, 'requirements.txt'), path.join(proj, 'requirements.txt'));
process.env.CAP_PROJECT_ROOT = proj;
process.env.CAP_USER_DATA = path.join(work, 'userdata');
process.env.CAP_NO_SANDBOX = '1';
process.env.CAP_ALLOW_MULTI = '1';
process.env.CAP_OFFLINE_DEMO = '1';
delete process.env.CAP_ENGINE;
const shotsDir = path.join(work, 'my shots');
const outDir = path.join(work, 'my assets');
fs.cpSync(path.join(proj, 'sample_shots'), shotsDir, { recursive: true });
const shotsOut = path.join(ENGINE, '..', 'cap-shots-py');
fs.mkdirSync(shotsOut, { recursive: true });

const { app, nativeTheme, clipboard } = require('electron');
if (process.env.SMOKE_DARK) nativeTheme.themeSource = 'dark';
const { getWindow } = require('../main.js');
const results = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const check = (name, ok, detail) => { results.push({ name, ok: !!ok, detail }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : '  -> ' + JSON.stringify(detail))); };

app.whenReady().then(async () => {
  try {
    await sleep(1500);
    const win = getWindow();
    const js = (c) => win.webContents.executeJavaScript(c);
    const waitFor = async (c, ms = 30000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await js(c)) return true; await sleep(150); } return false; };
    const shot = async (n) => { const img = await win.webContents.capturePage(); fs.writeFileSync(path.join(shotsOut, n + '.png'), img.toPNG()); };
    const doneState = '/Done|Failed/.test(document.getElementById("progress-state").textContent)';
    // idle again = this run wrote log lines (the log is cleared when a run starts), the Cancel button is hidden and the state is final
    const idle = 'document.getElementById("log").textContent.length > 0 && document.getElementById("btn-cancel").classList.contains("hidden") && document.getElementById("btn-stop").classList.contains("hidden") && /Done|Failed/.test(document.getElementById("progress-state").textContent)';

    await waitFor('!!window.__cap');
    check('engine detected as Python', (await js('window.cap.info()')).engine === 'python', await js('window.cap.info()'));
    await shot('01-start');
    check('Start Here has privacy note + license/bug box, GitHub address set', /Privacy/.test(await js('document.getElementById("card-privacy").innerText')) && (await js('window.cap.info()')).githubSet === true && await js('!!document.getElementById("btn-report-bug")'), null);
    // Gemini model picker (the engine answers from its offline demo list here)
    await js('window.__cap.go("settings")');
    await waitFor('document.querySelectorAll("#sel-model option").length > 1');
    check('model picker lists Auto plus the engine\'s models', await js('Array.from(document.querySelectorAll("#sel-model option")).map(o => o.value).join(",")') === 'auto,demo-model', await js('Array.from(document.querySelectorAll("#sel-model option")).map(o => o.value).join(",")'));
    await js('document.getElementById("sel-model").value = "demo-model"; document.getElementById("sel-model").dispatchEvent(new Event("change"))'); await sleep(400);
    check('chosen model is remembered', (await js('window.cap.modelState()')).selected === 'demo-model', await js('window.cap.modelState()'));
    await shot('01c-settings-model');
    await js('document.getElementById("sel-model").value = "auto"; document.getElementById("sel-model").dispatchEvent(new Event("change"))'); await sleep(300);


    // input + a DIFFERENT output folder
    await js('window.__cap.go("generate")');
    await js(`window.__cap.chooseInput(${JSON.stringify(shotsDir)})`);
    await waitFor('/14\\s*shot files/.test(document.getElementById("input-summary").innerText)');
    check('estimate line shows the next run before Generate', await waitFor('/Next run/.test(document.getElementById("estimate-line").textContent)', 20000), await js('document.getElementById("estimate-line").textContent'));
    check('input summary: 14 shot files', /14\s*shot files/.test(await js('document.getElementById("input-summary").innerText')), await js('document.getElementById("input-summary").innerText'));
    await js('document.getElementById("chk-linked").click()'); await sleep(300);
    await js(`window.cap.setOutput(${JSON.stringify(outDir)}, false)`);
    await js('document.querySelector("#output-path").textContent = ' + JSON.stringify(outDir));

    // key + style context (brand ON, documentary series)
    await js('document.getElementById("key-input").value = "AIzaTEST-demo-key-1234567890"; document.getElementById("btn-key-save").click()');
    await waitFor('document.getElementById("key-chip").textContent === "Saved"');
    check('key saved', (await js('document.getElementById("key-chip").textContent')) === 'Saved', null);
    // ---- 1.0.777 ----
    await js('window.__cap.go("settings")'); await waitFor('document.getElementById("prov-body").innerText.includes("Google Gemini key")', 8000);
    check('Settings Keys section has the Gemini key, saved like step 3', /Google Gemini key[\s\S]*Saved/.test(await js('document.getElementById("prov-body").innerText')) && /same key as step 3/.test(await js('document.getElementById("prov-body").innerText')), await js('document.getElementById("prov-body").innerText.slice(0, 600)'));
    await js('window.__cap.go("generate")');
    check('step 8 lists each button with a description, in the requested order', JSON.stringify(await js('Array.from(document.querySelectorAll("#card-more .arow .btn")).map(b => b.id)')) === JSON.stringify(['btn-parse','btn-export','btn-png','btn-titles','btn-open-exports','btn-feedback','btn-open-titles']) && (await js('Array.from(document.querySelectorAll("#card-more .adesc")).every(p => p.textContent.length > 30)')) === true, null);
    await js('document.getElementById("card-more").scrollIntoView(); 0'); await new Promise((r) => setTimeout(r, 600)); await shot('01b-step8');
    await js('document.getElementById("sel-series").value = "documentary"; document.getElementById("sel-series").dispatchEvent(new Event("change"))'); await sleep(400);
    check('style context ON with token estimate', (await js('document.getElementById("brand-chip").textContent')) === 'On' && /tokens/.test(await js('document.getElementById("brand-desc").textContent')), await js('document.getElementById("brand-desc").textContent'));
    await shot('02-generate-ready');

    // generate
    await js('document.getElementById("btn-generate").click()');
    check('generate finishes', await waitFor(idle), await js('document.getElementById("progress-state").textContent'));
    await js('document.querySelector("details").open = true');
    const log = await js('document.getElementById("log").textContent');
    check('log shows the exact engine command with --out', /-m cap scan .*--out/.test(log) || /cap scan .*--out/.test(log), log.slice(0, 200));
    const st = await js('["st-scanned","st-processed","st-generated","st-errors"].map(i=>document.getElementById(i).textContent)');
    check('tiles: scanned 14, generated >= 9, errors 0', st[0] === '14' && +st[2] >= 9 && st[3] === '0', st);
    check('assets in the chosen output folder, shot folder untouched', fs.existsSync(path.join(outDir, '004_00-00-36_collaboration-steps.svg')) && fs.readdirSync(shotsDir).every((f) => f.endsWith('.txt') || f === 'CAP_Media' || f === 'CAP_Processed'), fs.readdirSync(shotsDir));
    await shot('03-generate-done');
    check('run summary card appears and the raw CAP_SUMMARY line is hidden from the log', /Run summary/.test(await js('document.getElementById("run-summary").innerText')) && !/CAP_SUMMARY/.test(log), await js('document.getElementById("run-summary").innerText'));
    // Copy diagnostics: clipboard gets a report with no key and no folder names
    clipboard.writeText('');
    const dr = await js('window.cap.copyDiagnostics({ log: document.getElementById("log").textContent, note: "smoke" })');
    const clip = String(await Promise.resolve(clipboard.readText()));
    check('Copy diagnostics: report on clipboard, key and folder paths removed', dr.chars > 200 && /Creator Asset Pipeline diagnostics/.test(clip) && !/AIzaTEST-demo-key/.test(clip) && !clip.includes('my shots') && !clip.includes('my assets'), clip.slice(0, 300));

    // gallery
    await js('window.__cap.go("gallery")');
    await waitFor('document.querySelectorAll(".acard").length >= 9');
    check('gallery shows >= 9 assets', (await js('document.querySelectorAll(".acard").length')) >= 9, await js('document.querySelectorAll(".acard").length'));
    check('thumbnails loaded', await waitFor('Array.from(document.querySelectorAll(".acard img")).every(i=>i.complete && i.naturalWidth>0)', 6000), null);
    await js('document.querySelector(".acard .star[data-n=\\"4\\"]").click()'); await sleep(500);
    const rated = fs.readdirSync(outDir).filter((f) => f.endsWith('.score.json')).map((f) => JSON.parse(fs.readFileSync(path.join(outDir, f), 'utf8'))).filter((s) => s.rating === 4);
    check('rating written to .score.json in the output folder', rated.length === 1, rated.length);
    await shot('04-gallery');
    check('gallery cards have Open in browser + Regenerate buttons', (await js('document.querySelectorAll(".acard .abtns .btn").length')) >= 9, null);
    await js('window.confirm = () => true; Array.from(document.querySelectorAll(".acard .abtns .btn")).find(b => b.textContent === "Regenerate").click()');
    check('Regenerate runs just that shot with --force', await waitFor(idle) && /--only/.test(await js('document.getElementById("log").textContent')) && /--force/.test(await js('document.getElementById("log").textContent')), (await js('document.getElementById("log").textContent')).slice(0, 300));
    await js('window.__cap.go("gallery")'); await sleep(500);

    // timeline
    await js('window.__cap.go("timeline")');
    await waitFor('document.querySelectorAll(".tl-row").length > 0');
    check('timeline: 14 shots, >= 9 ready', (await js('document.querySelectorAll(".tl-row").length')) === 14 && (await js('document.querySelectorAll(".tl-row .chip.ok").length')) >= 9, await js('document.querySelectorAll(".tl-row .chip.ok").length'));
    await shot('05-timeline');

    // raster images option -> second run adds the PNG only
    await js('window.__cap.go("generate")'); await sleep(300);
    await js('document.getElementById("chk-images").click()'); await sleep(300);
    await js('document.getElementById("btn-generate").click()');
    await waitFor(idle);
    check('images option adds the PNG, finished shots are skipped (no repeat)', fs.existsSync(path.join(outDir, '001_00-00-00_opening-question.png')) && /skipped_exists/.test(await js('document.getElementById("log").textContent')), null);

    // Resolve export button
    await js('document.getElementById("btn-export").click()');
    await waitFor(idle);
    const exp = path.join(shotsDir, 'CAP_Processed');      // Resolve files go to the project's own CAP_Processed folder
    check('Export Resolve Data writes 4 files to the export folder', ['timeline.csv', 'markers.csv', 'markers.edl', 'subtitle.srt'].every((f) => fs.existsSync(path.join(exp, f))), fs.existsSync(exp) && fs.readdirSync(exp));
    const png = fs.readdirSync(path.join(outDir, 'resolve_media')).filter((f) => /\.png$/.test(f));
    const magic = png.length ? fs.readFileSync(path.join(outDir, 'resolve_media', png[0])).subarray(1, 4).toString() : '';
    check('export converted the SVG placeholders to real PNGs (Chromium render)', png.length >= 10 && magic === 'PNG' && fs.statSync(path.join(outDir, 'resolve_media', png[0])).size > 300, png.length);
    check('export also wrote timeline.xml (clips on V2), timeline.edl and the import notes', ['timeline.xml', 'timeline.edl', 'RESOLVE_IMPORT_NOTES.txt'].every((f) => fs.existsSync(path.join(exp, f))) && /<track>[^]*<track><clipitem/.test(fs.readFileSync(path.join(exp, 'timeline.xml'), 'utf8')), fs.readdirSync(exp));
    check('export page shows the Resolve import note incl. the start-timecode warning', /01:00:00:00/.test(await js('document.getElementById("progress-note").textContent')) && /track 2/.test(await js('document.getElementById("progress-note").textContent')), null);
    await shot('06-export-note');

    // EDL feedback + analytics
    const edl = path.join(proj, 'cut.edl');
    fs.writeFileSync(edl, 'TITLE: t\nFCM: NON-DROP FRAME\n\n001  AX  V  C  00:00:00:00 00:00:03:00 01:00:00:00 01:00:03:00\n* FROM CLIP NAME: 004_00-00-36_collaboration-steps.svg\n');
    await js(`window.__cap.start("feedback", { file: ${JSON.stringify(edl)} })`);
    await waitFor(idle);
    await js('window.__cap.go("analytics")');
    await waitFor('/Used in Resolve/.test(document.getElementById("an-body").innerText)');
    await sleep(300);
    const an = await js('document.getElementById("an-body").innerText');
    check('analytics: 1 used in Resolve, rest unused', /1\s*Used in Resolve/.test(an) && !/\bnull\b/.test(an), an.slice(0, 260));
    await shot('06-analytics');

    // settings
    await js('window.__cap.go("settings")');
    await waitFor('document.querySelectorAll("#form-brand_card .field, #form-brand_card fieldset").length > 0');
    check('brand card editor renders', (await js('document.querySelectorAll("#form-brand_card fieldset").length')) >= 1, null);
    check('installation panel names the Python engine', /Python engine/.test(await js('document.getElementById("about-install").innerText')), await js('document.getElementById("about-install").innerText'));
    check('image model (Nano Banana) picker is in Settings', await js('!!document.getElementById("sel-imgmodel")'), null);
    await js('window.cap.setImageModel("gemini-2.5-flash-image")');
    check('image model choice is remembered', (await js('window.cap.modelState()')).selectedImage === 'gemini-2.5-flash-image', null);
    await js('window.cap.setImageModel("auto")');
    await shot('07-settings');

    // ---- script -> shot list (offline demo planner) ----
    const scriptFile = path.join(work, 'My Script.txt');
    fs.writeFileSync(scriptFile, '[GUEST]\nHi, we are a small channel.\n\n[HOST]\nWhat if education was driven by real people & real stories?\nHere is how it works.\nStep one, send us a clip.\nStep two, we edit it with you.\nStep three, you approve it.\n');
    const insp = await js(`window.cap.inspectShots(${JSON.stringify(scriptFile)})`);
    check('dropping a script file is recognised as a script (not "use its folder")', insp.kind === 'script' && /My Script_CAP$/.test(insp.defaultOut), insp);
    await js('window.__cap.go("generate")');
    await js(`window.__cap.chooseInput(${JSON.stringify(scriptFile)})`);
    await waitFor('!document.getElementById("card-script").classList.contains("hidden")');
    check('script card shows style + pace fields', await js('document.getElementById("script-wpm").value') === '150' && /documentary/.test(await js('document.getElementById("script-style").value')), null);
    await shot('08-script-card');
    await js('document.getElementById("btn-script-go").click()');
    check('Shotlist opens by itself after the shot files are created', await waitFor('document.getElementById("page-shotlist").classList.contains("active") && document.querySelectorAll(".slcard").length >= 3', 40000), await js('document.getElementById("log").textContent'));
    const sd = path.join(work, 'My Script_CAP', 'CAP_Media');
    const sp = path.join(work, 'My Script_CAP', 'CAP_Processed');
    check('engine wrote shots to CAP_Media and _style.txt, master_shot_list.csv, script.txt to CAP_Processed', ['001_00-00-00_demo-beat-1.txt'].every((f) => fs.existsSync(path.join(sd, f))) && ['_style.txt', 'master_shot_list.csv', 'script.txt'].every((f) => fs.existsSync(path.join(sp, f))) && fs.readdirSync(path.join(work, 'My Script_CAP')).sort().join() === 'CAP_Media,CAP_Processed', fs.existsSync(sd) && fs.readdirSync(sd));
    check('input folder switched to the new shot folder', (await js('window.cap.info()')).inputDir === sd, await js('window.cap.info()'));
    await shot('09-shotlist');
    await js('document.querySelector(".slcard").click()');
    check('clicking a shot shows its full context + prompt', await waitFor('!document.getElementById("modal").classList.contains("hidden") && /AI PROMPT/i.test(document.getElementById("modal-body").innerText)') && /Script/i.test(await js('document.getElementById("modal-body").innerText')), await js('document.getElementById("modal-body").innerText'));
    await shot('10-shot-detail');
    await js('document.getElementById("modal-x").click()');
    // an unreadable script fails cleanly and the Clear button dismisses the error
    const oldDoc = path.join(work, 'old.doc'); fs.writeFileSync(oldDoc, 'x');
    await js('window.__cap.go("generate")');
    await js(`window.__cap.start("ingest", { file: ${JSON.stringify(oldDoc)}, outDir: ${JSON.stringify(path.join(work, 'x_shots'))}, wpm: 150, style: "" })`);
    check('a bad script shows a plain message and Copy diagnostics + Clear', await waitFor('/Failed/.test(document.getElementById("progress-state").textContent) && !document.getElementById("progress-diag").classList.contains("hidden")', 30000) && /docx/.test(await js('document.getElementById("progress-errors").textContent')), await js('document.getElementById("progress-errors").textContent'));
    await shot('11-error-clear');
    await js('document.getElementById("btn-clear").click()'); await sleep(300);
    check('Clear resets the progress panel and keeps the app usable', await js('document.getElementById("card-progress").classList.contains("hidden") && !document.getElementById("btn-generate").disabled'), null);

    // ---- 1.0.1: dialog + sound FX parsing, ElevenLabs voices, audio pages (offline demo audio) ----
    await js('window.confirm = () => true; 0');
    const navLabels = await js('[...document.querySelectorAll(".nav-btn")].map((b) => b.textContent.replace(/^\S+\s?/, "").trim())');
    check('left nav has the new names and tabs in order', ['Settings & Generate', 'Script: Shotlist', 'Visuals: Storyboard', 'Audio: Dialog', 'Audio: FX', 'Gallery', 'Analytics', 'Settings', 'About'].every((n, i) => navLabels.some((x) => x.slice(1) === n)) && navLabels.findIndex((x) => x.endsWith('Audio: Dialog')) < navLabels.findIndex((x) => x.endsWith('Audio: FX')), navLabels);
    check('Settings & Generate has steps 1 to 8 in order', await js('(() => { const n = [...document.querySelectorAll("#page-generate .card-head .num")].map((e) => e.textContent); return n.join(",") === "1,2,3,4,5,6,7,8"; })()'), await js('[...document.querySelectorAll("#page-generate .card-head .num")].map((e) => e.textContent).join(",")'));
    check('Visuals: Storyboard has the Open storyboard sheet button', !!(await js('document.getElementById("btn-tl-sheet")')), null);
    check('Visuals: Storyboard generate button carries the pre-parsed-script tooltip', /pre-parsed script from the shotlist/.test(await js('document.querySelector("#mini-timeline .btn.primary").title')), null);
    const script2 = path.join(work, 'Audio Script.txt');
    fs.writeFileSync(script2, '[HOST]\nWelcome to the show. Today we talk about airports.\n(a jet roars overhead)\n[JOE]\nAmy, I am at the airport and will be there soon.\n[HOST]\nThat is the whole story. Thanks for listening.\n');
    await js('window.__cap.go("generate")');
    await js(`window.__cap.chooseInput(${JSON.stringify(script2)})`);
    await waitFor('!document.getElementById("card-script").classList.contains("hidden")');
    await js('document.getElementById("chk-parse-dialog").click(); document.getElementById("chk-parse-fx").click()');
    await js('document.getElementById("btn-script-go").click()');
    const ad = path.join(work, 'Audio Script_CAP', 'CAP_Media');
    check('Parse dialog + Parse sound FX write dialog and fx text files', await waitFor(`document.getElementById("page-shotlist").classList.contains("active")`, 40000) && fs.existsSync(path.join(ad, 'dialog')) && fs.readdirSync(path.join(ad, 'dialog')).filter((f) => f.endsWith('.txt')).length >= 3 && fs.existsSync(path.join(ad, 'fx')), fs.existsSync(ad) ? fs.readdirSync(ad) : 'no folder');
    const dtxt = fs.readFileSync(path.join(ad, 'dialog', fs.readdirSync(path.join(ad, 'dialog')).filter((f) => f.endsWith('.txt'))[0]), 'utf8');
    check('dialog file has the context before the spoken text', dtxt.indexOf('Context:') > -1 && dtxt.indexOf('Context:') < dtxt.indexOf('Dialog:') && /eleven_v4/.test(dtxt), dtxt);
    await js('window.__cap.go("generate")');
    check('script parsing shows the audio-length estimate', await waitFor('/min:sec/.test(document.getElementById("parse-audio-plan").textContent)', 5000), await js('document.getElementById("parse-audio-plan").textContent'));
    await shot('12-generate-steps');
    // ElevenLabs key + voices (demo list), default voice
    await js('window.cap.setKey("sk_test_eleven_key_123", "elevenlabs").then(() => 0)');
    check('ElevenLabs key is stored separately and never returned', (await js('window.cap.keyStatus("elevenlabs")')).set === true && !JSON.stringify(await js('window.cap.providers()')).includes('sk_test_eleven_key_123'), null);
    await js('window.__cap.go("settings")');
    await waitFor('!!document.querySelector("#eleven-body button")');
    await js('[...document.querySelectorAll("#eleven-body button")].find((b) => /load my voices/i.test(b.textContent)).click()');
    check('Load voices shows the three groups with preview players', await waitFor('document.querySelectorAll("#eleven-body .vgroup").length === 3 && document.querySelectorAll("#eleven-body .vgroup .play").length === 3', 20000), await js('document.getElementById("eleven-msg").textContent'));
    await js('document.querySelector("#eleven-body .vgroup button.btn:not(.play)").click()');
    check('Use as default voice is saved to the project', await waitFor('!!window.__cap.state.voiceMap.default', 5000) && JSON.parse(fs.readFileSync(path.join(path.dirname(ad), 'CAP_Processed', 'audio_voices.json'), 'utf8')).default === 'demo-rachel', await js('JSON.stringify(window.__cap.state.voiceMap)'));
    await shot('13-settings-elevenlabs');
    // Audio: Dialog
    await js('window.__cap.go("audiodialog")');
    check('Audio: Dialog lists the parsed lines with a Reparse tick each', await waitFor('document.querySelectorAll("#ad-list .arow").length >= 3', 15000) && (await js('document.querySelectorAll("#ad-list .areparse input").length')) >= 3, null);
    await js('document.querySelector("#mini-audiodialog .btn.primary").click()');
    check('pre-flight panel shows key, voices, size and credits', await waitFor('!document.getElementById("preflight").classList.contains("hidden") && /98,800 credits left/.test(document.getElementById("pf-list").textContent)', 15000), await js('document.getElementById("pf-list").textContent'));
    await shot('13-preflight');
    await js('document.getElementById("pf-go").click()');
    check('Generate dialog audio makes playable clips', await waitFor('document.querySelectorAll("#ad-list audio").length >= 3', 40000), await js('document.getElementById("log").textContent.slice(-300)'));
    check('mp3 files and scores sit beside the dialog text', fs.readdirSync(path.join(ad, 'dialog')).filter((f) => f.endsWith('.mp3')).length >= 3 && fs.readdirSync(path.join(ad, 'dialog')).some((f) => f.endsWith('.score.json')), fs.readdirSync(path.join(ad, 'dialog')));
    await js('document.querySelector("#ad-list .stars .star:nth-child(4)").click()');
    check('a clip can be scored', await waitFor('document.querySelectorAll("#ad-list .stars .star.on").length === 4', 5000), null);
    const mtime = fs.statSync(path.join(ad, 'dialog', fs.readdirSync(path.join(ad, 'dialog')).filter((f) => f.endsWith('.mp3'))[0])).mtimeMs;
    await js('document.querySelector("#ad-list .areparse input").click()');
    check('ticking Reparse enables the Reparse button with a count', /\(1\)/.test(await js('document.getElementById("btn-ad-reparse").textContent')), null);
    await sleep(1100);
    const t0 = Date.now();
    await js('document.getElementById("btn-ad-reparse").click()');
    await waitFor('!document.getElementById("preflight").classList.contains("hidden")', 15000);
    await js('document.getElementById("pf-go").click()');
    await waitFor('window.__cap.state.running', 15000);
    check('Reparse remakes only the ticked clip', await waitFor('!window.__cap.state.running', 30000) && fs.readdirSync(path.join(ad, 'dialog')).filter((f) => f.endsWith('.mp3')).some((f) => fs.statSync(path.join(ad, 'dialog', f)).mtimeMs > mtime) && fs.readdirSync(path.join(ad, 'dialog')).filter((f) => f.endsWith('.mp3')).filter((f) => fs.statSync(path.join(ad, 'dialog', f)).mtimeMs > t0).length === 1, null);
    await shot('14-audio-dialog');
    // Audio: FX
    await js('window.__cap.go("audiofx")');
    await waitFor('!window.__cap.state.running', 20000);
    await waitFor('document.querySelectorAll("#af-list .arow").length >= 1', 15000);
    await js('document.querySelector("#mini-audiofx .btn.primary").click()');
    await waitFor('!document.getElementById("preflight").classList.contains("hidden")', 15000);
    await js('document.getElementById("pf-go").click()');
    check('Generate sound FX audio makes a playable effect', await waitFor('document.querySelectorAll("#af-list audio").length >= 1', 40000), [await js('document.getElementById("log").textContent.slice(-300)'), await js('[...document.querySelectorAll("#toasts div, .toast")].map((t) => t.textContent).join(" | ")'), fs.existsSync(path.join(ad, 'fx')) ? fs.readdirSync(path.join(ad, 'fx')) : 'no fx dir', await js('document.getElementById("af-plan").textContent + document.getElementById("af-empty").className')]);
    await shot('15-audio-fx');
    // ---- 1.0.73 ----
    check('sidebar mini log mirrors the job log', /\S/.test(await js('document.getElementById("side-log").textContent')) && /Done|Failed/.test(await js('document.getElementById("side-state").textContent')), await js('document.getElementById("side-state").textContent'));
    check('waveform canvas sits on each audio row', (await js('document.querySelectorAll("#af-list canvas.wave").length')) >= 1, null);
    await js('document.getElementById("preflight").classList.add("hidden"); 0');
    await js('window.__cap.go("generate")');
    await js('document.getElementById("chk-stretch").click()');
    check('stretch option is saved and mirrored to the timeline checkbox', await waitFor('document.getElementById("chk-stretch-tl").checked && window.cap.genOptions().then(g => g.stretch)', 5000) && (await js('window.cap.genOptions().then(g => g.stretch)')) === true, null);
    await js('document.getElementById("btn-export").click()');
    await waitFor('window.__cap.state.running', 15000);
    await waitFor('!window.__cap.state.running', 30000);
    check('export with stretch logs the new length and the EDL holds audio events', /Stretch to audio/.test(await js('document.getElementById("log").textContent')) && /AX\s+A\s+C/.test(fs.readFileSync(path.join(path.dirname(ad), 'CAP_Processed', 'timeline.edl'), 'utf8')), await js('document.getElementById("log").textContent.slice(-300)'));
    await js('document.getElementById("chk-stretch").click()');
    await shot('15b-sidebar-log');

    // ---- 1.0.2: Reset all but keys, and Get started does the same ----
    await js('window.__cap.go("generate")');
    check('a project is loaded before the reset', (await js('window.__cap.state.scan && window.__cap.state.scan.count')) > 0, null);
    await js('window.confirm = () => true; window.__old = 1; document.getElementById("btn-reset-all").click(); 0');
    await waitFor('!window.__old && !!window.__cap && !!window.__cap.state.info', 20000);
    check('Reset clears the loaded script, folders and parsed lists', !(await js('window.__cap.state.scan')) && (await js('document.getElementById("page-generate").classList.contains("active")')) && !(await js('window.__cap.state.lastScript')), await js('JSON.stringify(window.__cap.state.scan)'));
    check('Reset keeps the API keys', (await js('window.cap.keyStatus("elevenlabs")')).set === true && (await js('window.cap.keyStatus("gemini")')).set === true, null);
    await js('window.__cap.go("shotlist")');
    check('Script: Shotlist is empty after the reset', await waitFor('document.querySelectorAll("#page-shotlist .arow, #page-shotlist tbody tr").length === 0', 5000), null);
    await js('window.__cap.chooseInput(' + JSON.stringify(path.join(work, 'Audio Script_CAP', 'CAP_Media')) + ')');
    await waitFor('window.__cap.state.scan && window.__cap.state.scan.count > 0', 10000);
    await js('window.__cap.go("start")');
    await js('window.__old = 1; document.getElementById("start-go").click(); 0');
    await waitFor('!window.__old && !!window.__cap && !!window.__cap.state.info', 20000);
    await sleep(500);
    check('Get started also starts fresh and opens Settings & Generate', !(await js('window.__cap.state.scan')) && (await js('document.getElementById("page-generate").classList.contains("active")')), null);

    // Script Studio with the real engine (1.0.78)
    await js('window.__cap.go("studio")');
    await js('window.__cap.studioLoad("[AT 0:00]\\n[CHAPTER Start]\\n[FX] soft chime\\n[CARD welcome] Hello\\nHi there, welcome.\\n[AT 0:20]\\n[HIGHLIGHT] TWO\\nSecond part.", null)');
    check('Studio shows stats for a cue script', await waitFor('/shots/.test(document.getElementById("st-stats").innerText)', 8000), await js('document.getElementById("st-stats").innerText'));
    await js('window.__cap.studioSetView("table")');
    check('Studio table view lists rows with cue chips', await waitFor('document.querySelectorAll("#st-tbody tr").length >= 2 && document.querySelectorAll("#st-tbody .cue").length >= 3', 8000), await js('document.querySelectorAll("#st-tbody tr").length'));
    await js('window.__cap.studioSetView("table")'); await sleep(700); await shot('11-studio-table');
    check('Studio text area hidden in table view and back', (await js('document.getElementById("st-text").classList.contains("hidden")')) && !(await js('(window.__cap.studioSetView("text"), document.getElementById("st-text").classList.contains("hidden"))')), null);
  } catch (e) { check('smoke test ran without exception', false, e && e.stack); }
  const failed = results.filter((r) => !r.ok);
  console.log(`\nSMOKE (python engine) RESULT: ${results.length - failed.length}/${results.length} passed`);
  app.exit(failed.length ? 1 : 0);
});
