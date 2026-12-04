const fs = require('fs'), path = require('path');
const out = path.resolve(process.cwd(), 'resolve_exports'); fs.mkdirSync(out, { recursive: true });
fs.writeFileSync(path.join(out, 'timeline.csv'), 'index,shot\n');
console.log('Wrote resolve_exports/timeline.csv');
