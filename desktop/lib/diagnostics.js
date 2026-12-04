'use strict';
/** Builds the text behind the "Copy diagnostics" button. Everything is redacted: no key, no paths, no e-mail addresses. */
const os = require('os');

const escRe = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** secrets: literal strings to blank out. paths: [[absolutePath, label]] swapped for a label (both slash styles). */
function redact(text, { secrets = [], paths = [] } = {}) {
  let t = String(text == null ? '' : text);
  for (const s of secrets.filter((x) => x && String(x).length >= 8)) t = t.split(String(s)).join('[KEY REMOVED]');
  const ordered = paths.filter(([p]) => p && p.length > 3).sort((a, b) => b[0].length - a[0].length);
  for (const [p, label] of ordered) {
    const variants = new Set([p, p.replace(/\\/g, '/'), p.replace(/\//g, '\\')]);
    for (const v of variants) t = t.replace(new RegExp(escRe(v), 'gi'), label);
  }
  t = t.replace(/AIza[0-9A-Za-z_-]{20,}/g, '[KEY REMOVED]')
    .replace(/\b(?:sk|key)-[A-Za-z0-9_-]{16,}/g, '[KEY REMOVED]')
    .replace(/([?&](?:key|api_key|token)=)[^&\s"']+/gi, '$1[KEY REMOVED]')
    .replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, '[email removed]')
    .replace(/([A-Za-z]:[\\/]+Users[\\/]+)[^\\/\s"']+/gi, '$1<user>')
    .replace(/(\/(?:home|Users)\/)[^/\s"']+/g, '$1<user>');
  return t;
}

const lastLines = (text, n) => String(text || '').split(/\r?\n/).slice(-n).join('\n');

function buildReport({ version, engineVersion, runner, packaged, settings = {}, doctor = '', log = '', summary = null, note = '', redactWith = {} }) {
  const parts = [
    '=== Creator Asset Pipeline diagnostics ===',
    `App version: ${version}${engineVersion ? `   Engine: ${engineVersion}` : ''}`,
    `Packaged: ${packaged ? 'yes' : 'no'}   Runner: ${runner}`,
    `System: ${os.platform()} ${os.release()} ${os.arch()}   Electron ${process.versions.electron || '?'}   Node ${process.versions.node}`,
    '',
    '--- Settings (no paths, no key) ---',
    ...Object.entries(settings).map(([k, v]) => `${k}: ${v}`),
    '',
    '--- Engine check (py run_cap.py doctor) ---',
    doctor ? lastLines(doctor, 60) : '(not available)',
    '',
    '--- Last run summary ---',
    summary ? JSON.stringify(summary) : '(none)',
    '',
    '--- Last run log (last 120 lines) ---',
    log ? lastLines(log, 120) : '(empty)',
  ];
  if (note) parts.splice(5, 0, `Note: ${note}`);
  const secrets = (redactWith.secrets || []).concat(redactWith.home ? [] : []);
  const paths = (redactWith.paths || []).concat([[os.homedir(), '~']]);
  return redact(parts.join('\n'), { secrets, paths }).slice(0, 40000);
}

module.exports = { redact, buildReport, lastLines };
