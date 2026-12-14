// Regression: a value that rounds to zero must never be displayed as "-0".
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../frontend/static/energy-workspace.js'), 'utf8');
const match = source.match(/const fmt = \(value, digits = 1\) =>[\s\S]*?: '—';/);
assert.ok(match, 'fmt definition not found in energy-workspace.js; update this test if it was renamed');
const build = language => new Function('language', `${match[0]}\nreturn fmt;`)(language);

for (const language of ['en', 'zh']) {
  const fmt = build(language);
  assert.equal(fmt(-4.4e-14, 2), '0', 'tiny negative difference');
  assert.equal(fmt(-0, 2), '0', 'negative zero');
  assert.equal(fmt(-0.004, 2), '0', 'rounds to zero at two digits');
  assert.equal(fmt(0.004, 2), '0');
  assert.equal(fmt(-0.4, 0), '0', 'rounds to zero at zero digits');
  assert.equal(fmt(-0.006, 2), '-0.01', 'smallest visible negative value is kept');
  assert.equal(fmt(-188.32, 2), '-188.32');
  assert.equal(fmt(658.65, 2), '658.65');
  assert.equal(fmt(null), '—');
  assert.equal(fmt(Number.NaN), '—');
}
assert.equal(build('en')(1961.52, 2), '1,961.52');
console.log('Number format: no negative zero, other values unchanged');
