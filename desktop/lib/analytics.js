'use strict';

function computeAnalytics(assets) {
  const total = assets.length;
  const rated = assets.filter((a) => a.rating !== null);
  const avg = rated.length ? rated.reduce((s, a) => s + a.rating, 0) / rated.length : null;
  const byType = {};
  const byKind = {};
  for (const a of assets) {
    const t = (byType[a.visualType] = byType[a.visualType] || { type: a.visualType, count: 0, ratingSum: 0, rated: 0, used: 0 });
    t.count++;
    if (a.rating !== null) { t.ratingSum += a.rating; t.rated++; }
    if (a.used === true) t.used++;
    byKind[a.kind] = (byKind[a.kind] || 0) + 1;
  }
  const types = Object.values(byType)
    .map((t) => ({ type: t.type, count: t.count, avgRating: t.rated ? Math.round((t.ratingSum / t.rated) * 10) / 10 : null, used: t.used }))
    .sort((a, b) => b.count - a.count || a.type.localeCompare(b.type));
  const used = assets.filter((a) => a.used === true).length;
  const unused = assets.filter((a) => a.used === false).length;
  const unchecked = total - used - unused;
  const histogram = [1, 2, 3, 4, 5].map((n) => ({ stars: n, count: rated.filter((a) => a.rating === n).length }));
  return {
    total,
    ratedCount: rated.length,
    averageRating: avg === null ? null : Math.round(avg * 100) / 100,
    histogram,
    types,
    kinds: byKind,
    usedInResolve: used,
    unused,
    notYetChecked: unchecked,
    utilizationPct: used + unused ? Math.round((used / (used + unused)) * 1000) / 10 : null,
    unusedList: assets.filter((a) => a.used === false).map((a) => a.stem),
  };
}

module.exports = { computeAnalytics };
