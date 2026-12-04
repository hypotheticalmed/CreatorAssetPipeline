'use strict';
const fs = require('fs');
const path = require('path');

const FALLBACK = 'This is a placeholder. Whenever additional contributors update this app, we ask that you leave the original creator\'s About tab intact and add your own link and information in a new tab here.';

/** Reads about-contributors.json (shipped beside main.js). Never throws; bad entries are dropped, links must be https. */
function loadContributors(dir) {
  let raw = {};
  try { raw = JSON.parse(fs.readFileSync(path.join(dir, 'about-contributors.json'), 'utf8').replace(/^﻿/, '')); } catch (e) { raw = {}; }
  const text = (v, n) => (typeof v === 'string' ? v.trim().slice(0, n) : '');
  const list = (Array.isArray(raw.contributors) ? raw.contributors : []).slice(0, 12).map((c) => ({
    name: text(c && c.name, 40),
    role: text(c && c.role, 80),
    summary: text(c && (c.summary || c.reason), 3000),
    links: (Array.isArray(c && c.links) ? c.links : []).slice(0, 8)
      .map((l) => ({ label: text(l && l.label, 60), url: text(l && l.url, 300) }))
      .filter((l) => l.label && /^https:\/\/[^\s]+$/i.test(l.url)),
  })).filter((c) => c.name);
  return { placeholder: text(raw.placeholder, 3000) || FALLBACK, builtWith: text(raw.built_with, 1500), contributors: list };
}

module.exports = { loadContributors };
