'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { expandArgs } = require('../lib/jobs');

test('expandArgs still fills the generate template', () => {
  assert.deepEqual(expandArgs(['scan', '{folder}', '--out', '{output}'], { folder: 'F', output: 'O' }), ['scan', 'F', '--out', 'O']);
});
