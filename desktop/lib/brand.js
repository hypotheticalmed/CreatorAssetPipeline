'use strict';
const { readConfig } = require('./configfiles');

const est = (s) => Math.ceil(s.length / 4);

/** Mirrors the text assembled by brand-kit/src/brand/brandContext.ts (used only for the token estimate shown in the UI). */
function coreText(card) {
  const pal = Object.entries(card.core.palette || {}).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(', ');
  return [
    `BRAND CONTEXT (${card.name || 'brand'}). Follow unless the shot prompt explicitly overrides.`,
    `Identity: ${card.core.identity}`, pal ? `Palette: ${pal}.` : '', `Look: ${card.core.look}`, 'Rules:',
    ...(card.core.rules || []).map((r) => `- ${r}`),
  ].filter(Boolean).join('\n');
}

function brandInfo(workspace, cfg, settings) {
  const cardRes = readConfig(workspace, cfg, 'brand_card');
  const card = cardRes.data;
  const available = !!(cardRes.exists && card && card.core && Array.isArray(card.core.rules));
  const style = readConfig(workspace, cfg, 'project_style').data || {};
  const styleDefault = !(style.brand_context && style.brand_context.enabled === false);
  const stored = settings.get('brandEnabled', null);
  const enabled = available && (stored === null ? styleDefault : !!stored);
  const seriesList = available ? Object.entries(card.by_series || {}).map(([id, v]) => ({ id, label: v.label || id })) : [];
  let series = settings.get('brandSeries', 'none');
  if (series !== 'none' && !seriesList.some((s) => s.id === series)) series = 'none';

  let tokens = { core: 0, estimate: 0 };
  if (available) {
    const core = est(coreText(card));
    const typeTexts = Object.values(card.by_type || {}).map((t) => est(String(t)));
    const typeAvg = typeTexts.length ? Math.round(typeTexts.reduce((a, b) => a + b, 0) / typeTexts.length) : 0;
    const s = series !== 'none' && card.by_series[series] ? est(card.by_series[series].text) : 0;
    tokens = { core, estimate: core + typeAvg + s };
  }
  return { available, cardVersion: available ? card.version || null : null, cardPath: cardRes.path, enabled, styleDefault, series, seriesList, tokens };
}

function setBrand(workspace, cfg, settings, patch) {
  if (patch.enabled !== undefined) settings.set('brandEnabled', !!patch.enabled);
  if (patch.series !== undefined) settings.set('brandSeries', String(patch.series));
  return brandInfo(workspace, cfg, settings);
}

/** Environment handed to the backend: the on/off switch and the chosen series. */
function brandEnv(info, cfg) {
  const names = (cfg && cfg.brand) || { envToggle: 'CAP_BRAND_CONTEXT', envSeries: 'CAP_BRAND_SERIES' };
  return { [names.envToggle]: info.enabled ? 'on' : 'off', [names.envSeries]: info.series || 'none' };
}

module.exports = { brandInfo, brandEnv, setBrand, coreText };
