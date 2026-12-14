const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const target = path.join(__dirname, '../frontend/static/energy-charts.js');
assert.ok(fs.existsSync(target), 'EnergyCharts module exists');
const charts = require(target);
const hourly = Array.from({ length: 48 }, (_, i) => ({ time: new Date(Date.UTC(2025, 0, 1, i)).toISOString(), pv_kw: 10, diesel_kw: 20, water_kw: 5, soc: .8 - i / 100 }));
assert.deepEqual(charts.summarize(hourly), { pv_kwh: 480, diesel_kwh: 960, water_kwh: 240, min_soc: .33000000000000007, end_soc: .33000000000000007 });
const quarters = Array.from({ length: 96 }, (_, i) => ({ time: new Date(Date.UTC(2025, 0, 1, 0, i * 15)).toISOString(), pv_kw: 10, diesel_kw: 20, water_kw: 5, soc: .6 }));
assert.deepEqual(charts.summarize(quarters), { pv_kwh: 240, diesel_kwh: 480, water_kwh: 120, min_soc: .6, end_soc: .6 });
assert.deepEqual(charts.summarize([]), { pv_kwh: 0, diesel_kwh: 0, water_kwh: 0, min_soc: null, end_soc: null });
assert.deepEqual(charts.summarize([{ pv_kw: NaN, diesel_kw: null, soc: null }]), { pv_kwh: 0, diesel_kwh: 0, water_kwh: 0, min_soc: null, end_soc: null });
assert.equal(charts.reserveHours(.6), (.6 - .2) * 1100 * .95 / 60);
assert.equal(charts.reserveHours(.1), 0);
assert.equal(charts.reserveHours(null), null);
assert.equal(charts.reserveHours(.6, 1100, .2, .95, 0), null);
assert.deepEqual(charts.delta({ plan: { cost_usd_48h: 12, min_soc: .5, critical_reserve_hours_at_min_soc: 4 } }, { plan: { cost_usd_48h: 10, min_soc: .4, critical_reserve_hours_at_min_soc: 3 } }), { cost_usd: 2, min_soc: .5 - .4, reserve_hours: 1 });
assert.deepEqual(charts.delta({}, null), { cost_usd: null, min_soc: null, reserve_hours: null });
class Element {
  constructor(tag, document) { this.tagName = tag; this.ownerDocument = document; this.children = []; this.attributes = {}; this.listeners = {}; this.textContent = ''; this.style = {}; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener(type, callback) { this.listeners[type] = callback; }
  getBoundingClientRect() { return { left: 0, width: 900 }; }
  contains(target) { return this === target || this.children.some(child => child.contains(target)); }
  focus() { this.ownerDocument.activeElement = this; }
}
const document = { createElementNS: (ns, tag) => new Element(tag, document) };
const svg = new Element('svg', document);
let selected = null;
charts.draw(svg, hourly, { kind: 'power', selectedIndex: 3, language: 'en', onSelect: i => { selected = i; } });
assert.equal(selected, null, 'render does not emit selection');
assert.equal(svg.attributes.viewBox, '0 0 900 250');
const all = node => [node, ...node.children.flatMap(all)];
assert.equal(all(svg).filter(node => node.tagName === 'path' && node.attributes.stroke !== 'none').length, 5);
assert.ok(all(svg).every(node => !Object.values(node.attributes).some(value => /NaN|Infinity/.test(value))));
const hit = all(svg).find(node => node.listeners.pointermove);
hit.listeners.pointermove({ clientX: 836 });
assert.equal(selected, 47);
hit.focus();
charts.draw(svg, hourly, { kind: 'power', selectedIndex: 47 });
assert.notEqual(document.activeElement, hit, 'redraw focuses the replacement slider');
assert.equal(document.activeElement.attributes.role, 'slider');
assert.ok(svg.contains(document.activeElement), 'focus stays inside the selected chart');
charts.draw(svg, hourly, { kind: 'soc' });
assert.equal(svg.attributes.viewBox, '0 0 900 180');
assert.ok(all(svg).some(node => node.textContent.includes('20%')));
assert.ok(all(svg).some(node => node.textContent.includes('60%')));
charts.draw(svg, hourly, { kind: 'tasks' });
assert.equal(svg.attributes.viewBox, '0 0 900 174');
charts.draw(svg, [], {});
assert.ok(all(svg).some(node => node.textContent.includes('暂无')));
charts.draw(svg, [{ time: null, pv_kw: Infinity, soc: NaN }], { kind: 'power' });
assert.ok(all(svg).every(node => !Object.values(node.attributes).some(value => /NaN|Infinity/.test(value))));
const container = new Element('div', document);
charts.drawFlow(container, hourly[0], 'en');
assert.equal(container.children[0].attributes.viewBox, '0 0 600 320');
assert.ok(all(container).some(node => node.textContent === '00:00'));
assert.ok(all(container).some(node => node.textContent.includes('PV')));
assert.ok(all(container).some(node => node.textContent.includes('Water')));
charts.drawFlow(container, null, 'en');
assert.ok(all(container).some(node => node.textContent.includes('No')));
console.log('EnergyCharts tests passed');



