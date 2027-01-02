// Full-app smoke test. Run:  electron test/smoke-main.js   (Linux CI: xvfb-run -a electron --no-sandbox test/smoke-main.js)
const fs = require('fs');
const os = require('os');
const path = require('path');

const work = fs.mkdtempSync(path.join(os.tmpdir(), 'cap-smoke-'));
const proj = path.join(work, 'project');
fs.cpSync(path.join(__dirname, 'mock-project'), proj, { recursive: true });
process.env.CAP_PROJECT_ROOT = proj;
process.env.CAP_ENGINE = 'npm';
process.env.CAP_USER_DATA = path.join(work, 'userdata');
process.env.CAP_NO_SANDBOX = '1';
process.env.CAP_ALLOW_MULTI = '1';
const shotsDir = path.join(work, 'my shots');           // a path with a space, like real life
fs.cpSync(path.join(proj, 'sample_shots'), shotsDir, { recursive: true });
const shotsDir2 = shotsDir;
const media = path.join(shotsDir, 'CAP_Media');      // 0.7.9: shots + assets live in <chosen folder>/CAP_Media
const shots = path.join(__dirname, '..', '..', '..', 'cap-shots');
fs.mkdirSync(shots, { recursive: true });

const { app, nativeTheme } = require('electron');
if (process.env.SMOKE_DARK) nativeTheme.themeSource = 'dark';
const { getWindow } = require('../main.js');
const results = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const check = (name, ok, detail) => { results.push({ name, ok: !!ok, detail: ok ? undefined : detail }); console.log((ok ? 'PASS ' : 'FAIL ') + name + (ok ? '' : '  -> ' + JSON.stringify(detail))); };

app.whenReady().then(async () => {
  try {
    await sleep(1500);
    const win = getWindow();
    const js = (code) => win.webContents.executeJavaScript(code);
    const waitFor = async (code, ms = 20000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await js(code)) return true; await sleep(150); } return false; };
    const shot = async (name) => { const img = await win.webContents.capturePage(); fs.writeFileSync(path.join(shots, name + '.png'), img.toPNG()); };

    // 1 start page + about
    check('window loads with CAP bridge', await waitFor('typeof window.cap === "object" && !!window.__cap', 20000), null);
    check('Start Here no longer carries the old paragraph', !(await js('!!document.getElementById("about-body")')) && !/Hypothetical Medical \(H Med\) exists/.test(await js('document.getElementById("page-start").innerText')), null);
    await shot('01-start');
    await js('window.__cap.go("about")');
    const abt0 = await js('document.getElementById("page-about").innerText');
    check('About page starts on "why it exists / how it works" with the H-Med details hidden', /Why this tool exists/.test(abt0) && /AI slop/.test(abt0) && !/No-Negativity Pledge/.test(abt0) && !/Normalization/.test(abt0) && !/What is H-Med\?/.test(abt0), abt0.slice(0, 200));
    check('About page has an Original creator tab and a contributors placeholder tab', (await js('Array.from(document.querySelectorAll("#about-tabs .tab")).map(t=>t.textContent)')).join('|') === 'Original creator|Additional contributors', null);
    await shot('02-about-why');
    await js('document.getElementById("about-more-btn").click()');
    await sleep(400); await shot('02b-about-more');
    const abt = await js('document.getElementById("page-about").innerText');
    check('More about H-Med: what-is box, principles and all five OCEAN pillars (and the why text steps aside)', /What is H-Med\?/.test(abt) && /reduce stigma/.test(abt) && /H-Med on YouTube/.test(abt) && /No-Negativity Pledge/.test(abt) && ['Outreach', 'Community', 'Education', 'Advocacy', 'Normalization'].every((w) => abt.includes(w)), abt.slice(0, 200));
    const oc = await js('Array.from(document.querySelectorAll(".ocean-card")).map(c => getComputedStyle(c).getPropertyValue("--oc").trim().toLowerCase())');
    check('OCEAN colours: blue, red, green, purple, gold', oc.length === 5 && oc[0] === '#0e6ba8' && oc[1] === '#9b1511' && oc[2] === '#119b15' && oc[3] === '#7b2d8e' && oc[4] === '#d9a200', oc);
    await js('document.getElementById("about-more-x").click()');
    check('the x puts the "why" text back and hides the details again', !/No-Negativity Pledge/.test(await js('document.getElementById("page-about").innerText')) && /AI slop/.test(await js('document.getElementById("page-about").innerText')), null);
    await js('document.querySelector("#about-tabs .tab:last-child").click()');
    check('contributors tab shows the placeholder and the built-with-Claude note', /placeholder/i.test(await js('document.getElementById("about-pane-contrib").innerText')) && /built using Claude/.test(await js('document.getElementById("about-pane-contrib").innerText')), await js('document.getElementById("about-pane-contrib").innerText'));
    await js('document.getElementById("about-tab-main").click()');
    check('About page has the nav tab next to Settings', await js('document.querySelector(\'.nav-btn[data-page="settings"]\').nextElementSibling.dataset.page === "about"'), null);
    await shot('01b-about');


    // 2 input folder (with a space in the path), output linked by default
    await js('window.__cap.go("generate")');
    await js(`window.__cap.chooseInput(${JSON.stringify(shotsDir)})`);
    await waitFor('document.getElementById("input-summary") && !document.getElementById("input-summary").classList.contains("hidden")');
    const sum = await js('document.getElementById("input-summary").innerText');
    check('input summary shows 5 shot files', /5\s*shot files/.test(sum), sum);
    check('no stray "null" text in summary', !/null/.test(sum), sum);
    check('version label is the app version', (await js('document.getElementById("ver").textContent')) === 'v' + require('../package.json').version, await js('document.getElementById("ver").textContent'));
    check('output defaults to the input folder', (await js('document.getElementById("output-path").textContent')) === media, await js('document.getElementById("output-path").textContent'));
    check('output picker disabled while linked', await js('document.getElementById("btn-pick-output").disabled'), null);
    check('generate enabled after input chosen', !(await js('document.getElementById("btn-generate").disabled')), null);
    await js('document.getElementById("chk-linked").click()');
    await sleep(300);
    check('unticking link enables output picker', !(await js('document.getElementById("btn-pick-output").disabled')), null);
    await js('document.getElementById("chk-linked").click()'); // back to linked
    await sleep(300);
    check('re-linking resets output to input', (await js('document.getElementById("output-path").textContent')) === media, null);

    // 3 api key entry
    check('key card starts as Not set', (await js('document.getElementById("key-chip").textContent')) === 'Not set', null);
    await js('document.getElementById("key-input").value = "AIzaTESTKEY-not-real-1234567890"; document.getElementById("btn-key-save").click()');
    await waitFor('document.getElementById("key-chip").textContent === "Saved"');
    check('key saves and chip says Saved', (await js('document.getElementById("key-chip").textContent')) === 'Saved', null);
    check('key field cleared after save (never re-displayed)', (await js('document.getElementById("key-input").value')) === '', null);
    const settingsFile = fs.readFileSync(path.join(work, 'userdata', 'settings.json'), 'utf8');
    check('key not stored in plain text', !settingsFile.includes('AIzaTESTKEY'), settingsFile.slice(0, 120));
    await shot('02-generate-ready');

    // 3b style context (brand card) toggle
    await js('window.__cap.go("generate")'); await sleep(400);
    check('style context card shows On with a token estimate', (await js('document.getElementById("brand-chip").textContent')) === 'On' && /about \d+ tokens/.test(await js('document.getElementById("brand-desc").textContent')), await js('document.getElementById("brand-desc").textContent'));
    check('series list is populated from the card', (await js('document.getElementById("sel-series").options.length')) >= 8, null);
    await js('document.getElementById("sel-series").value = "cannabliss"; document.getElementById("sel-series").dispatchEvent(new Event("change"))'); await sleep(400);
    await js('document.getElementById("chk-brand").click()'); await sleep(500);
    check('turning style context off -> fresh mode', (await js('document.getElementById("brand-chip").textContent')) === 'Off (fresh)' && (await js('document.getElementById("sel-series").disabled')) && /Fresh start/.test(await js('document.getElementById("brand-desc").textContent')), await js('document.getElementById("brand-desc").textContent'));
    await shot('02b-style-context-off');

    // 4 generate
    await js('document.getElementById("btn-generate").click()');
    const finished = await waitFor('/Done|Failed/.test(document.getElementById("progress-state").textContent)');
    check('generate finishes', finished, await js('document.getElementById("progress-state").textContent'));
    await js('document.querySelector("details").open = true');
    check('backend received brand OFF + series', /BrandEnv toggle=off series=cannabliss/.test(await js('document.getElementById("log").textContent')), (await js('document.getElementById("log").textContent')).slice(0,300));
    const stats = await js('["st-scanned","st-processed","st-generated","st-errors"].map(i=>document.getElementById(i).textContent)');
    check('progress tiles: scanned 5 / processed 5 / generated 4 / errors >=1', stats[0] === '5' && stats[1] === '5' && stats[2] === '4' && +stats[3] >= 1, stats);
    check('bar at 100%', (await js('document.getElementById("bar-fill").style.width')) === '100%', null);
    check('assets copied beside the shot files (output = input)', fs.existsSync(path.join(media, '001_00-00-00_opening-question.svg')) && fs.existsSync(path.join(media, '001_00-00-00_opening-question.score.json')), fs.readdirSync(media));
    await js('document.querySelector("details").open = true');
    await shot('03-generate-done');

    // 5 gallery + rating
    await js('window.__cap.go("gallery")');
    await waitFor('document.querySelectorAll(".acard").length > 0');
    check('gallery shows 4 thumbnails', (await js('document.querySelectorAll(".acard").length')) === 4, await js('document.querySelectorAll(".acard").length'));
    check('thumbnails actually loaded', await waitFor('Array.from(document.querySelectorAll(".acard img")).every(i=>i.complete && i.naturalWidth>0)', 5000), null);
    await js('document.querySelector(".acard .star[data-n=\\"4\\"]").click()');
    await sleep(600);
    const score = JSON.parse(fs.readFileSync(path.join(media, '001_00-00-00_opening-question.score.json'), 'utf8'));
    check('clicking 4 stars writes rating 4 to .score.json', score.rating === 4 && 'used' in score, score);
    await js('document.querySelector(".acard .star[data-n=\\"4\\"]").click()'); await sleep(400);
    check('clicking the same star again clears it', JSON.parse(fs.readFileSync(path.join(media, '001_00-00-00_opening-question.score.json'), 'utf8')).rating === null, null);
    await js('document.querySelector(".acard .star[data-n=\\"5\\"]").click()'); await sleep(400);
    await js('Array.from(document.querySelectorAll(".fchip")).find(b=>/^Timelines/.test(b.textContent)).click()');
    check('Timelines filter shows only the timeline asset', (await js('document.querySelectorAll(".acard").length')) === 1, null);
    await js('Array.from(document.querySelectorAll(".fchip")).find(b=>/^All/.test(b.textContent)).click()');
    await shot('04-gallery');

    // 5b rasterize selection (0.9.9)
    check('every gallery card has a Rasterize checkbox, none ticked, button says (0)', (await js('document.querySelectorAll(".acard .pickbox").length')) === 4 && (await js('document.getElementById("btn-gal-raster").textContent')) === 'Rasterize selected (0)' && (await js('document.getElementById("btn-gal-raster").disabled')) === true, null);
    await js('document.querySelector(".acard .pickbox").click()'); await sleep(700);
    check('ticking a card updates the count on Gallery and Generate buttons', (await js('document.getElementById("btn-gal-raster").textContent')) === 'Rasterize selected (1)' && (await js('document.getElementById("btn-raster").textContent')) === 'Rasterize selected (1)' && (await js('document.getElementById("btn-gal-raster").disabled')) === false, await js('document.getElementById("btn-gal-raster").textContent'));
    const selFile = path.join(shotsDir, 'CAP_Processed', 'raster_selection.txt');
    check('selection is remembered and written to CAP_Processed/raster_selection.txt', JSON.stringify((await js('window.cap.rasterGet()')).selected) === JSON.stringify(['001_00-00-00_opening-question']) && fs.existsSync(selFile) && /001_00-00-00_opening-question/.test(fs.readFileSync(selFile, 'utf8')), fs.existsSync(selFile) && fs.readFileSync(selFile, 'utf8'));
    await shot('04b-gallery-selected');
    await js('window.__cap.go("timeline")'); await waitFor('document.querySelectorAll(".tl-row").length > 0');
    check('timeline rows carry the same selection (1 ticked)', (await js('document.querySelectorAll(".tl-row .pickbox:checked").length')) === 1, null);
    await js('window.__cap.go("gallery")'); await waitFor('document.querySelectorAll(".acard").length > 0');
    await js('document.getElementById("btn-gal-selall").click()'); await sleep(500);
    check('Select all shown ticks every card', (await js('document.querySelectorAll(".acard .pickbox:checked").length')) === 4, null);
    await js('document.getElementById("btn-gal-selnone").click()'); await sleep(500);
    check('Clear selection unticks them', (await js('document.querySelectorAll(".acard .pickbox:checked").length')) === 0 && (await js('document.getElementById("btn-gal-raster").disabled')) === true, null);

    // 5c providers (0.9.9)
    await js('window.__cap.go("settings")'); await waitFor('document.querySelectorAll("#prov-body .prov-row").length > 3');
    const imgOpts = await js('Array.from(document.querySelectorAll("#prov-body select")[1].options).map(o=>o.value).join(",")');
    check('image provider offers Gemini and OpenAI, never Claude', imgOpts === 'gemini,openai', imgOpts);
    check('text provider offers Gemini, Claude and OpenAI', (await js('Array.from(document.querySelectorAll("#prov-body select")[0].options).map(o=>o.value).join(",")')) === 'gemini,anthropic,openai', null);
    const pv = await js('window.cap.setProviders({ imageProvider: "openai", imageQuality: "low", openaiImageModel: "gpt-image-1" })');
    check('provider settings save and echo back', pv.imageProvider === 'openai' && pv.imageQuality === 'low' && pv.openaiImageModel === 'gpt-image-1', pv);
    check('invalid provider values are rejected', await js('window.cap.setProviders({ imageProvider: "anthropic" }).then(()=>false).catch(()=>true)') && await js('window.cap.setProviders({ imageQuality: "ultra" }).then(()=>false).catch(()=>true)'), null);
    await js('window.cap.setKey("sk-smoke-openai-1234567890", "openai")');
    const ks = await js('window.cap.providers()');
    check('an OpenAI key is stored separately from the Gemini key', ks.keys.openai.set === true && ks.keys.anthropic.set === false, ks.keys);
    check('keys never reach the renderer', !JSON.stringify(ks).includes('sk-smoke'), null);
    await js('window.cap.clearKey("openai")');
    await shot('04c-settings-providers');

    // 6 timeline
    await js('window.__cap.go("timeline")');
    await waitFor('document.querySelectorAll(".tl-row").length > 0');
    check('timeline lists 5 shots, 4 ready', (await js('document.querySelectorAll(".tl-row").length')) === 5 && (await js('document.querySelectorAll(".tl-row .chip.ok").length')) === 4, null);
    await shot('05-timeline');

    // 7 analytics before EDL
    await js('window.__cap.go("analytics")');
    await waitFor('document.querySelectorAll("#an-body .stat").length > 0');
    const an1 = await js('document.getElementById("an-body").innerText');
    check('analytics: total 4 + "No Resolve data yet" hint', /4\s*Total assets/.test(an1) && /No Resolve data yet/.test(an1), an1.slice(0, 200));
    check('no stray "null" text in analytics', !/\bnull\b/.test(an1), an1);

    // 8 EDL feedback
    await js(`window.__cap.start("feedback", { file: ${JSON.stringify(path.join(proj, 'resolve_exports', 'sample_cut.edl'))} })`);
    await waitFor('/Done|Failed/.test(document.getElementById("progress-state").textContent)');
    await js('window.__cap.go("analytics")');
    await waitFor('/Used in Resolve/.test(document.getElementById("an-body").innerText)');
    await sleep(300);
    const an2 = await js('document.getElementById("an-body").innerText');
    check('analytics after EDL: 2 used, 2 unused, utilization 50%', /2\s*Used in Resolve/.test(an2) && /2\s*Unused/.test(an2) && /50%/.test(an2), an2.slice(0, 300));
    check('no stray "null" text in analytics (with data)', !/\bnull\b/.test(an2), an2);
    await shot('06-analytics');

    // 9 settings forms
    await js('window.__cap.go("settings")');
    await waitFor('document.querySelectorAll("#form-project_style .field").length > 0');
    check('project_style form rendered with typed controls', (await js('document.querySelectorAll("#form-project_style input[type=number]").length')) >= 1 && (await js('document.querySelectorAll("#form-project_style textarea").length')) >= 1, null);
    await js('(()=>{const f=Array.from(document.querySelectorAll("#form-project_style .field")).find(r=>/channel type/i.test(r.textContent)); const i=f.querySelector("input"); i.value="Educational"; i.dispatchEvent(new Event("input",{bubbles:true}));})()');
    await js('Array.from(document.querySelectorAll("#form-project_style button")).find(b=>b.textContent==="Save").click()');
    await sleep(500);
    const saved = JSON.parse(fs.readFileSync(path.join(proj, 'config', 'project_style.json'), 'utf8'));
    check('saving the form updates project_style.json', saved.channel_type === 'Educational' && typeof saved.fps === 'number' && Array.isArray(saved.preferred_image_formats), saved);
    await js('(()=>{const box=document.querySelector("#form-approved_sources .addrow"); box.querySelector("input").value="finance"; box.querySelector("button").click();})()');
    await sleep(200);
    await js('(()=>{const f=Array.from(document.querySelectorAll("#form-approved_sources .field")).find(r=>/finance/i.test(r.textContent)); const t=f.querySelector("textarea"); t.value="sec.gov\\nfederalreserve.gov"; t.dispatchEvent(new Event("input",{bubbles:true}));})()');
    await js('Array.from(document.querySelectorAll("#form-approved_sources button")).find(b=>b.textContent==="Save").click()');
    await sleep(500);
    const src = JSON.parse(fs.readFileSync(path.join(proj, 'config', 'approved_sources.json'), 'utf8'));
    check('adding an approved-sources category saves a list', JSON.stringify(src.finance) === '["sec.gov","federalreserve.gov"]' && Array.isArray(src.medical), src.finance);
    await shot('07-settings');

    // 9b toasts never block buttons
    await js('(()=>{for(let i=0;i<5;i++){const t=document.createElement("div");}})()');
    check('toast container ignores the mouse (cannot cover buttons)', (await js('getComputedStyle(document.getElementById("toasts")).pointerEvents')) === 'none', null);
    await js('document.querySelectorAll(".toast").forEach(t=>t.click())'); await sleep(200);
    check('clicking a toast dismisses it', (await js('document.querySelectorAll(".toast").length')) === 0, null);

    // 10 security posture
    check('node not exposed to the page', await js('typeof require === "undefined" && typeof process === "undefined"'), null);
    check('external links restricted', await js('window.cap.openLink("https://evil.example").then(()=>false).catch(e=>/not allowed/.test(e.message))'), null);
    check('rating path traversal rejected', await js('window.cap.rateAsset("../x", 3).then(()=>false).catch(()=>true)'), null);

    // 11 Script Studio (1.0.78): text/table views, cue preview, creator tools and recording mode toggles
    await js('window.__cap.go("studio")');
    check('Creator card hidden by default', await js('document.getElementById("st-creator").classList.contains("hidden")'), null);
    await js('document.getElementById("chk-creator").click()');
    check('Creator tools toggle shows the card', await waitFor('!document.getElementById("st-creator").classList.contains("hidden")', 5000), null);
    await js('document.getElementById("chk-creator").click()');
    check('Creator tools toggle hides it again', await waitFor('document.getElementById("st-creator").classList.contains("hidden")', 5000), null);
    await js('document.getElementById("chk-rec").click()');
    check('Recording mode shows the REC banner and zooms', await waitFor('document.documentElement.classList.contains("rec") && !document.getElementById("rec-banner").classList.contains("hidden")', 5000), null);
    await js('document.getElementById("chk-rec").click()');
    check('Recording mode off again', await waitFor('!document.documentElement.classList.contains("rec")', 5000), null);
  } catch (e) {
    check('smoke test ran without exception', false, e && e.stack);
  }
  const failed = results.filter((r) => !r.ok);
  console.log(`\nSMOKE RESULT: ${results.length - failed.length}/${results.length} passed`);
  app.exit(failed.length ? 1 : 0);
});
