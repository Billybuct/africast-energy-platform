const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname, '../frontend/static/energy.html'), 'utf8');
for (const page of ['overview', 'schedule', 'compare', 'data', 'review']) {
  assert.ok(html.includes(`data-page="${page}"`), `Missing ${page} navigation`);
  assert.ok(html.includes(`id="page-${page}"`), `Missing ${page} page`);
}
for (const id of ['flow', 'socChart', 'taskChart', 'compareResults', 'historyResults', 'sourceCards', 'reportLink']) {
  assert.ok(html.includes(`id="${id}"`), `Missing ${id}`);
}
console.log('Five-area workspace structure passed');
