'use strict';
const fs = require('fs');
const path = require('path');

/**
 * Local-only settings. The API key is encrypted with the OS keychain (Windows DPAPI) via Electron safeStorage
 * when available. It is only ever passed to the backend as an environment variable; the renderer never receives it.
 */
class Settings {
  constructor(dir, safeStorage) {
    this.file = path.join(dir, 'settings.json');
    this.safe = safeStorage;
    fs.mkdirSync(dir, { recursive: true });
    this.data = {};
    try { this.data = JSON.parse(fs.readFileSync(this.file, 'utf8')); } catch (e) { this.data = {}; }
  }

  /** Provider keys. Gemini keeps the original slot name (apiKey) so existing installs keep their saved key. */
  _slot(provider) {
    const p = String(provider || 'gemini');
    if (p === 'gemini') return 'apiKey';
    if (p === 'anthropic' || p === 'openai' || p === 'elevenlabs') return 'apiKey_' + p;
    throw new Error('Unknown provider: ' + p);
  }

  /** Electron 45 deprecates safeStorage.decryptString/encryptString. Use the async versions when they exist and cache the key. */
  async warm() {
    this._cache = {};
    for (const p of PROVIDERS) {
      const a = this.data[this._slot(p)];
      if (!a || !a.enc || !this.safe || typeof this.safe.decryptStringAsync !== 'function') continue;
      try {
        const r = await this.safe.decryptStringAsync(Buffer.from(a.v, 'base64'));
        this._cache[p] = typeof r === 'string' ? r : (r && typeof r.result === 'string' ? r.result : null);
      } catch (e) { delete this._cache[p]; }       // fall back to the sync call below
    }
  }

  async setApiKeyAsync(key, provider = 'gemini') {
    const k = String(key || '').trim();
    if (k && this.safe && typeof this.safe.encryptStringAsync === 'function' && this.safe.isEncryptionAvailable()) {
      try {
        const buf = await this.safe.encryptStringAsync(k);
        this.data[this._slot(provider)] = { enc: true, v: Buffer.from(buf).toString('base64') };
        this._save(); (this._cache = this._cache || {})[provider] = k;
        return;
      } catch (e) { /* use the sync path */ }
    }
    this.setApiKey(key, provider);
  }

  _save() { fs.writeFileSync(this.file, JSON.stringify(this.data, null, 2), 'utf8'); }

  /** Forget every stored value whose name `drop(name)` accepts. Keys (apiKey*) are never touched. */
  forget(drop) {
    for (const k of Object.keys(this.data)) if (!/^apiKey/.test(k) && drop(k)) delete this.data[k];
    this._save();
  }

  get(key, fallback) { return this.data[key] === undefined ? fallback : this.data[key]; }
  set(key, value) { this.data[key] = value; this._save(); }

  setApiKey(key, provider = 'gemini') {
    const k = String(key || '').trim();
    if (!k) return this.clearApiKey(provider);
    const slot = this._slot(provider);
    if (this.safe && this.safe.isEncryptionAvailable()) {
      this.data[slot] = { enc: true, v: this.safe.encryptString(k).toString('base64') };
    } else {
      this.data[slot] = { enc: false, v: Buffer.from(k, 'utf8').toString('base64') }; // obfuscation only; flagged in the UI
    }
    this._save();
    (this._cache = this._cache || {})[provider] = k;
  }

  clearApiKey(provider = 'gemini') { delete this.data[this._slot(provider)]; if (this._cache) delete this._cache[provider]; this._save(); }

  getApiKey(provider = 'gemini') {
    const a = this.data[this._slot(provider)];
    if (!a) return null;
    if (this._cache && this._cache[provider] !== undefined) return this._cache[provider];
    try {
      const buf = Buffer.from(a.v, 'base64');
      return a.enc ? this.safe.decryptString(buf) : buf.toString('utf8');
    } catch (e) { return null; }
  }

  keyStatus(provider = 'gemini') {
    const a = this.data[this._slot(provider)];
    return { set: !!a, encrypted: !!(a && a.enc) };
  }

  /** { gemini:{set,encrypted}, anthropic:{...}, openai:{...} } (never the keys themselves) */
  allKeyStatus() { return Object.fromEntries(PROVIDERS.map((p) => [p, this.keyStatus(p)])); }

  /** Environment variables the engine reads, for every saved key. */
  keyEnv() {
    const env = {};
    for (const p of PROVIDERS) { const k = this.getApiKey(p); if (k) env[KEY_ENV[p]] = k; }
    return env;
  }

  /** Every saved key, so log/diagnostic redaction can scrub all of them. */
  allKeys() { return PROVIDERS.map((p) => this.getApiKey(p)).filter(Boolean); }
}

const PROVIDERS = ['gemini', 'anthropic', 'openai', 'elevenlabs'];
const KEY_ENV = { gemini: 'GEMINI_API_KEY', anthropic: 'ANTHROPIC_API_KEY', openai: 'OPENAI_API_KEY', elevenlabs: 'ELEVENLABS_API_KEY' };

module.exports = { Settings, PROVIDERS, KEY_ENV };
