// Map projection, tiles, scale, labels and the page structure of the site and source map.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const map = require(path.join(__dirname, '../frontend/static/energy-map.js'));
const bounds = { south: -4.85, north: -4.2, west: 55.35, east: 55.85 };
let count = 0;
function test(name, body) { body(); count += 1; console.log('PASS ' + name); }

test('the frame maps its corners and centre to the corners and centre of the picture', () => {
  assert.deepEqual(map.project(bounds.north, bounds.west, bounds), { x: 0, y: 0 });
  const far = map.project(bounds.south, bounds.east, bounds);
  assert.ok(Math.abs(far.x - map.WIDTH) < 1e-9 && Math.abs(far.y - map.HEIGHT) < 1e-9);
  const middle = map.project(-4.525, 55.6, bounds);
  assert.ok(Math.abs(middle.x - map.WIDTH / 2) < 1e-9 && Math.abs(middle.y - map.HEIGHT / 2) < 1e-9);
});

test('north is up and east is right, and the verified station lies on the frame', () => {
  const amitie = map.project(-4.321022, 55.693361, bounds), anse = map.project(-4.708333, 55.483333, bounds);
  assert.ok(anse.y > amitie.y && anse.x < amitie.x);
  for (const p of [amitie, anse]) assert.ok(p.x > 0 && p.x < map.WIDTH && p.y > 0 && p.y < map.HEIGHT);
});

test('the tile that covers a point contains it, and the range covers the bounds', () => {
  const range = map.tileRange(bounds, map.TILE_ZOOM);
  assert.ok(range.x1 >= range.x0 && range.y1 >= range.y0);
  let found = false;
  for (let x = range.x0; x <= range.x1; x += 1) for (let y = range.y0; y <= range.y1; y += 1) {
    const box = map.tileBounds(x, y, map.TILE_ZOOM);
    if (-4.321022 <= box.north && -4.321022 >= box.south && 55.693361 >= box.west && 55.693361 <= box.east) found = true;
  }
  assert.ok(found);
  const first = map.tileBounds(range.x0, range.y0, map.TILE_ZOOM), last = map.tileBounds(range.x1, range.y1, map.TILE_ZOOM);
  assert.ok(first.west <= bounds.west && first.north >= bounds.north && last.east >= bounds.east && last.south <= bounds.south);
  assert.ok(range.x1 - range.x0 < 6 && range.y1 - range.y0 < 8);
});

test('tile boxes of the whole world at zoom 0 and the URL template are exact', () => {
  const world = map.tileBounds(0, 0, 0);
  assert.equal(world.west, -180); assert.equal(world.east, 180);
  assert.ok(Math.abs(world.north - 85.0511) < 1e-3 && Math.abs(world.south + 85.0511) < 1e-3);
  assert.equal(map.tileUrl('https://t.example/{z}/{x}/{y}.png', 5, 7, 11), 'https://t.example/11/5/7.png');
});

test('the scale bar is a round number of kilometres that fits in the frame', () => {
  const bar = map.scaleBar(bounds);
  assert.ok([1, 2, 5, 10, 20, 50].includes(bar.km));
  assert.ok(bar.length > 0 && bar.length < map.WIDTH / 4 + 1);
  const kmPerUnit = (0.5 * 111.32 * Math.cos((-4.525 * Math.PI) / 180)) / map.WIDTH;
  assert.ok(Math.abs(bar.length * kmPerUnit - bar.km) < 1e-9);
});

test('graticule lines sit on tenths of a degree inside the bounds', () => {
  const lines = map.graticule(bounds);
  const lons = lines.filter(l => l.axis === 'lon').map(l => l.value), lats = lines.filter(l => l.axis === 'lat').map(l => l.value);
  assert.deepEqual(lons, [55.4, 55.5, 55.6, 55.7, 55.8]);
  assert.deepEqual(lats, [-4.8, -4.7, -4.6, -4.5, -4.4, -4.3, -4.2]);
});

test('coordinates keep their hemisphere and marker shapes follow the position status', () => {
  assert.equal(map.formatCoordinate(-4.321022, 55.693361), '4.321022° S, 55.693361° E');
  assert.equal(map.formatCoordinate(4.5, -55.25), '4.500000° N, 55.250000° W');
  assert.deepEqual(['project_sources', 'approximate', 'region', 'other'].map(map.markerShape), ['circle', 'ring', 'diamond', 'diamond']);
  for (const key of ['project_sources', 'approximate', 'region']) assert.equal(map.STATUS[key].length, 2);
  for (const key of ['observation_station', 'research_reference_facility', 'customer_facility']) assert.equal(map.KIND[key].length, 2);
});

test('only https links are followed', () => {
  assert.equal(map.safeLink('https://www.geonames.org/search.html?q=Anse'), 'https://www.geonames.org/search.html?q=Anse');
  for (const bad of ['javascript:alert(1)', 'http://example.com', 'https://a b', '', null, undefined, 5, '//example.com', 'data:text/html,x']) assert.equal(map.safeLink(bad), null, String(bad));
});

test('the footprint text says pending, unavailable or provisional', () => {
  assert.equal(map.describeFootprint(null, 'en'), '');
  assert.match(map.describeFootprint({ footprint: null, note: { en: 'No Fengyun sample is available', zh: '尚无风云样本' } }, 'en'), /No Fengyun sample/);
  assert.match(map.describeFootprint({ footprint: { corners: [] }, note: { en: 'Provisional geometry', zh: '临时几何' } }, 'en'), /^Provisional footprint drawn\. Provisional geometry/);
  assert.match(map.describeFootprint({ footprint: { corners: [] }, note: { zh: '临时几何' } }, 'zh'), /已绘制临时像元范围/);
});

test('the page has every element the map uses once, loads it before the main script and keeps tiles off by default', () => {
  const html = fs.readFileSync(path.join(__dirname, '../frontend/static/energy.html'), 'utf8');
  const source = fs.readFileSync(path.join(__dirname, '../frontend/static/energy-map.js'), 'utf8');
  const ids = new Set([...source.matchAll(/\$\('#([A-Za-z]+)'\)/g)].map(match => match[1]));
  assert.ok(ids.size >= 10);
  for (const id of ids) assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1, `#${id}`);
  const order = [...html.matchAll(/src="\/static\/([a-z-]+\.js)/g)].map(match => match[1]);
  assert.ok(order.indexOf('energy-map.js') > 0 && order.indexOf('energy-map.js') < order.indexOf('energy.js'));
  assert.equal(/id="mapTiles" type="checkbox" checked/.test(html), false);
  assert.equal(/openstreetmap|tile\./i.test(source.replace(/attribution/gi, '')), false, 'no provider host is hard-coded in the script');
  assert.ok(source.includes("localStorage.getItem('africast.map.tiles') === 'on'"));
  assert.equal(/innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(/.test(source), false);
});

test('long unbreakable file names of a source card cannot widen the page on a narrow screen', () => {
  const css = fs.readFileSync(path.join(__dirname, '../frontend/static/energy-extra.css'), 'utf8');
  assert.ok(css.includes('.source-grid>*{min-width:0}'), 'grid items may shrink below their longest word');
  assert.ok(css.includes('.source-card p,.source-card strong{overflow-wrap:anywhere}'), 'long words wrap inside the card');
});

console.log(`V6 map: ${count} tests passed`);
