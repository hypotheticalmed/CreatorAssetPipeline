const { shots, vtype } = require('./common');
const dir = process.argv[2];
if (!dir) { console.error('Error: no folder given'); process.exit(2); }
for (const s of shots(dir)) console.log(`Parsed ${s.stem} [${vtype(s.text)}]`);
