'use strict';

/**
 * Backend-agnostic progress. Needs no special log format:
 *  - scanned    = shot files found in the dropped folder (known before the run)
 *  - processed  = distinct shot names that appear in the backend's output
 *  - generated  = assets written during the run (found by watching the assets folder; optional regex too)
 *  - errors     = output lines matching errorPattern (+1 if the process exits non-zero with none seen)
 */
class ProgressTracker {
  constructor({ stems = [], errorPattern, generatedPattern } = {}) {
    this.stems = stems;
    this.total = stems.length;
    this.processed = new Set();
    this.generated = new Set();
    this.errorLines = [];
    this.errorRe = errorPattern ? new RegExp(errorPattern, 'i') : null;
    this.generatedRe = generatedPattern ? new RegExp(generatedPattern, 'i') : null;
    this.finished = false;
    this.exitOk = null;
  }

  feed(line) {
    const low = line.toLowerCase();
    for (const s of this.stems) {
      if (low.includes(s.toLowerCase())) this.processed.add(s);
    }
    if (this.errorRe && this.errorRe.test(line)) this.errorLines.push(line.trim().slice(0, 300));
    if (this.generatedRe && this.generatedRe.test(line)) {
      for (const s of this.stems) if (low.includes(s.toLowerCase())) this.generated.add(s);
    }
  }

  markGenerated(stem) {
    this.generated.add(stem);
    this.processed.add(stem);
  }

  finish(code) {
    this.finished = true;
    this.exitOk = code === 0;
    if (code !== 0 && this.errorLines.length === 0) this.errorLines.push(`Backend exited with code ${code}`);
  }

  snapshot() {
    const done = Math.max(this.processed.size, this.generated.size);
    let percent = this.total ? Math.min(100, Math.round((done / this.total) * 100)) : 0;
    if (this.finished && this.exitOk) percent = 100;
    return {
      scanned: this.total,
      processed: Math.max(this.processed.size, this.generated.size),
      generated: this.generated.size,
      errors: this.errorLines.length,
      percent,
      finished: this.finished,
      ok: this.exitOk,
      errorLines: this.errorLines.slice(-20),
    };
  }
}

module.exports = { ProgressTracker };
