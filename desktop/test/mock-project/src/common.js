const fs = require('fs'), path = require('path');
const STEM = /^(\d+)_(\d{2}-\d{2}-\d{2})_(.+)\.txt$/;
exports.shots = (dir) => fs.readdirSync(dir).filter((f) => STEM.test(f)).sort().map((f) => ({ file: f, stem: f.replace(/\.txt$/, ''), text: fs.readFileSync(path.join(dir, f), 'utf8') }));
exports.vtype = (text) => { const m = /^visual type\s*:\s*(.+)$/im.exec(text); return m ? m[1].trim().toLowerCase() : 'image'; };
exports.sleep = (ms) => new Promise((r) => setTimeout(r, ms));
exports.assetsDir = () => path.resolve(process.cwd(), 'assets');
