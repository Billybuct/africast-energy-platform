// Critical events, handover actions, forecast-evidence helpers and the interval-based time axis.
const assert = require('node:assert/strict');
const path = require('node:path');
const charts = require(path.join(__dirname, '../frontend/static/energy-charts.js'));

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
const fresh = () => new Element('svg', document);
const all = node => [node, ...node.children.flatMap(all)];
const byTag = (svg, tag) => all(svg).filter(node => node.tagName === tag);
const texts = svg => byTag(svg, 'text').map(node => node.textContent);
const noBadNumbers = svg => all(svg).every(node => !Object.values(node.attributes).some(value => /NaN|Infinity|undefined/.test(value)));
const points = polyline => polyline.attributes.points.split(' ').map(pair => pair.split(',').map(Number));

const hourly = Array.from({ length: 48 }, (_, i) => ({ time: `2026-07-04T${String(i % 24).padStart(2, '0')}:00:00+04:00`, pv_kw: 50 + i, fixed_load_kw: 70, water_kw: 0, diesel_kw: i === 3 ? 120 : 0, charge_kw: 0, discharge_kw: 0, soc: .6 - i / 200 }));

// --- helpers ---------------------------------------------------------------------------------
assert.equal(charts.eventIndex({ index: 7 }), 7);
assert.equal(charts.eventIndex({ start_index: 18, end_index: 20 }), 18);
assert.equal(charts.eventIndex({ index: 0 }), 0);
for (const event of [null, {}, { type: 'infeasible' }, { index: -1 }, { index: 1.5 }, { index: '3' }, { start_index: NaN }]) assert.equal(charts.eventIndex(event), null, JSON.stringify(event));

const pages = { adopt_plan: 'compare', complete_review: 'review', provide_additional_data: 'review', confirm_check: 'review', review_solver_gap: 'data', check_forecast_fallback: 'data', resolve_infeasible: 'overview' };
for (const [code, page] of Object.entries(pages)) assert.equal(charts.actionPage({ code }), page, code);
assert.equal(charts.actionPage({ code: 'unknown' }), 'overview');
assert.equal(charts.actionPage(null), 'overview');

assert.equal(charts.evidenceQuery(), '');
assert.equal(charts.evidenceQuery({ lead_hours: '', split: '', method: '', baseline: '' }), '');
assert.equal(charts.evidenceQuery({ lead_hours: '48', split: 'july_test', method: 'hgb', baseline: 'nwp_raw' }), '?lead_hours=48&split=july_test&method=hgb&baseline=nwp_raw');
assert.equal(charts.evidenceQuery({ method: 'lightgbm' }), '?method=lightgbm');
for (const bad of [{ lead_hours: 5 }, { lead_hours: 'abc' }, { split: 'train' }, { method: 'rule' }, { method: '../x' }, { baseline: 'rule' }]) assert.throws(() => charts.evidenceQuery(bad), /Unknown/, JSON.stringify(bad));

assert.equal(charts.intervalPosition({ interval_position: 'crosses', ci95_low: 5, ci95_high: 9 }), 'crosses', 'backend reading wins');
assert.equal(charts.intervalPosition({ ci95_low: 1.89, ci95_high: 39.29 }), 'above');
assert.equal(charts.intervalPosition({ ci95_low: -5, ci95_high: 29 }), 'crosses');
assert.equal(charts.intervalPosition({ ci95_low: -9, ci95_high: -2 }), 'below');
assert.equal(charts.intervalPosition({ ci95_low: 0, ci95_high: 4 }), 'crosses');
assert.equal(charts.intervalPosition({}), null);

// --- overview summary ------------------------------------------------------------------------
const events = [
  { type: 'minimum_soc', text: { zh: '最低SOC', en: 'Lowest battery charge: 35.0% at 2026-07-05 08:00.' } },
  { type: 'diesel_window', energy_kwh: 209, text: { zh: 'd1', en: 'd1' } }, { type: 'diesel_window', energy_kwh: 545, text: { zh: 'd2', en: 'd2' } },
  { type: 'water_window', text: { zh: 'w1', en: 'w1' } }
];
const record = { packet: { feasible: true, forecast: { pv_kwh_48h: 3629.86 }, plan: { cost_usd_48h: 658.65 } }, events };
const english = charts.overviewSummary(record, 'en');
for (const part of ['forecast PV 3,630 kWh', '658.65 USD', 'Lowest battery charge: 35.0% at 2026-07-05 08:00.', '2 window(s), 754 kWh in total', 'Water treatment is scheduled in 1 window(s).']) assert.ok(english.includes(part), part + ' | ' + english);
const chinese = charts.overviewSummary(record, 'zh');
for (const part of ['预测光伏3,630 kWh', '2个时段发电，合计754 kWh', '水处理安排在1个时段']) assert.ok(chinese.includes(part), part + ' | ' + chinese);
assert.ok(charts.overviewSummary({ ...record, events: [] }, 'en').includes('No diesel generation is planned.'));
assert.equal(charts.overviewSummary(null, 'en'), '');
assert.equal(charts.overviewSummary({ packet: { feasible: false, plan: null }, events: [{ type: 'infeasible', text: { en: 'No feasible plan was produced.', zh: 'x' } }] }, 'en'), 'No feasible plan was produced.');
assert.ok(charts.overviewSummary({ ...record, events: [...events, { type: 'solver_limited', text: { en: 'Solver limited at 3.00%.', zh: 'y' } }] }, 'en').endsWith('Solver limited at 3.00%.'));

// --- interval time axis: smooth visual curves preserve hourly samples and SOC boundaries -------
const power = fresh();
charts.draw(power, hourly, { kind: 'power', selectedIndex: 9, language: 'en' });
const curves = byTag(power, 'path').filter(node => node.attributes.stroke && node.attributes.stroke !== 'none');
assert.equal(curves.length, 5);
assert.equal((curves[0].attributes.d.match(/ C /g) || []).length, 47, 'one smooth segment between each hourly average');
const band = byTag(power, 'rect').find(node => node.attributes.fill === '#e3f4ef');
assert.ok(band, 'selected interval band');
assert.ok(Math.abs(Number(band.attributes.width) - (836 - 64) / 48) < 1e-9, 'band spans exactly one interval');
assert.ok(Math.abs(Number(band.attributes.x) - (64 + (836 - 64) * 9 / 48)) < 1e-9, 'band starts at the interval start');
assert.ok(noBadNumbers(power));

const soc = fresh();
charts.draw(soc, hourly, { kind: 'soc', initialSoc: 0.6, language: 'en' });
const socLine = byTag(soc, 'path').find(node => node.attributes.stroke === '#0c9f91').attributes.d;
assert.equal((socLine.match(/ C /g) || []).length, 48, 'initial point plus one end-of-interval value per row');
assert.ok(socLine.startsWith('M 64 '), 'initial SOC sits on the start boundary');
assert.ok(socLine.endsWith(' 836 74.7') || socLine.includes(' 836 '), 'last value sits on the end boundary');
assert.equal(byTag(soc, 'circle').length, 2, 'initial and selected-hour markers');
assert.ok(texts(soc).includes('Initial SOC at hour 0; later values are interval-end values'));
assert.ok(texts(soc).some(content => content.includes('20%')) && texts(soc).some(content => content.includes('60%')));
const socZh = fresh();
charts.draw(socZh, hourly, { kind: 'soc', initialSoc: 0.6, language: 'zh' });
assert.ok(texts(socZh).includes('初始SOC在0时；其余SOC为区间末值'));
const socWithout = fresh();
charts.draw(socWithout, hourly, { kind: 'soc' });
assert.equal((byTag(socWithout, 'path').find(node => node.attributes.stroke === '#0c9f91').attributes.d.match(/ C /g) || []).length, 47);
assert.equal(byTag(socWithout, 'circle').length, 1);
for (const bad of [null, NaN, 'x', Infinity]) { const s = fresh(); charts.draw(s, hourly, { kind: 'soc', initialSoc: bad }); assert.equal(byTag(s, 'circle').length, 1, String(bad)); assert.ok(noBadNumbers(s)); }

// pointer and keyboard selection map to intervals
let selected = null;
const picker = fresh();
charts.draw(picker, hourly, { kind: 'power', selectedIndex: 0, onSelect: index => { selected = index; } });
const hit = all(picker).find(node => node.listeners.pointermove);
const intervalWidth = (836 - 64) / 48;
hit.listeners.pointermove({ clientX: 64 + intervalWidth * 9.5 });
assert.equal(selected, 9, 'middle of interval 9 selects row 9');
hit.listeners.pointermove({ clientX: 64 + intervalWidth * 9.99 });
assert.equal(selected, 9);
hit.listeners.pointermove({ clientX: 64 + intervalWidth * 10.01 });
assert.equal(selected, 10);
hit.listeners.pointermove({ clientX: 900 });
assert.equal(selected, 47, 'right edge clamps to the last interval');
hit.listeners.pointermove({ clientX: 0 });
assert.equal(selected, 0, 'left edge clamps to the first interval');

// --- interval chart --------------------------------------------------------------------------
const intervalRows = [
  { split: 'july_test', method: 'lightgbm', lead_hours: 48, improvement_percent: 22.57, ci95_low: 1.89, ci95_high: 39.29 },
  { split: 'august_test', method: 'lightgbm', lead_hours: 48, improvement_percent: 12.47, ci95_low: -5.02, ci95_high: 29.12, interval_position: 'crosses' },
  { split: 'july_test', method: 'hgb', lead_hours: 1, improvement_percent: -17.9, ci95_low: -51.6, ci95_high: -3.0 },
  { split: 'bad', method: 'hgb', lead_hours: 1, improvement_percent: NaN, ci95_low: 0, ci95_high: 1 }
];
const intervals = fresh();
charts.drawIntervals(intervals, intervalRows, { language: 'en', label: row => `${row.split} · ${row.method} · ${row.lead_hours} h` });
const bars = byTag(intervals, 'line').filter(node => node.attributes['data-position']);
assert.deepEqual(bars.map(node => node.attributes['data-position']), ['above', 'crosses', 'below'], 'rows with non-finite values are skipped');
assert.ok(texts(intervals).includes('july_test · lightgbm · 48 h'));
assert.ok(texts(intervals).includes('22.6% [1.9, 39.3]'));
assert.ok(texts(intervals).includes('Interval includes zero (not established)'));
assert.ok(byTag(intervals, 'line').some(node => node.attributes.stroke === '#244c65'), 'zero reference line');
assert.ok(noBadNumbers(intervals));
const barAbove = bars[0], barCrossing = bars[1];
assert.ok(Number(barAbove.attributes.x1) > Number(barCrossing.attributes.x1), 'lower limit position follows the value');
const intervalsZh = fresh();
charts.drawIntervals(intervalsZh, intervalRows, { language: 'zh' });
assert.ok(texts(intervalsZh).includes('区间包含0（尚未确认）'));
const emptyIntervals = fresh();
charts.drawIntervals(emptyIntervals, [], { language: 'en' });
assert.ok(texts(emptyIntervals).includes('No interval data for the selected filters'));
charts.drawIntervals(emptyIntervals, undefined);
charts.drawIntervals(null, intervalRows);

// --- lead-time error chart -------------------------------------------------------------------
const metricRows = [];
for (const split of ['july_test', 'august_test']) for (const method of ['hgb', 'lightgbm']) for (const lead of [1, 3, 6, 24, 48]) metricRows.push({ split, method, lead_hours: lead, mae_wm2: 90 + lead });
metricRows.push({ split: 'july_test', method: 'hgb', lead_hours: 99, mae_wm2: 500 }, { split: 'july_test', method: 'hgb', lead_hours: 3, mae_wm2: NaN });
const errorsChart = fresh();
charts.drawLeadErrors(errorsChart, metricRows, { language: 'en', selectedLead: 48, label: row => `${row.split} · ${row.method}` });
const series = byTag(errorsChart, 'polyline');
assert.equal(series.length, 4, 'one line per window and method');
assert.deepEqual(series.map(node => points(node).length), [5, 5, 5, 5], 'unknown leads and non-finite values are skipped');
assert.ok(series.some(node => node.attributes['stroke-dasharray'] === '7 4') && series.some(node => node.attributes['stroke-dasharray'] === '2 4'), 'windows differ by dash');
assert.ok(texts(errorsChart).includes('48 h') && texts(errorsChart).includes('july_test · hgb'));
const highlight = byTag(errorsChart, 'rect').filter(node => node.attributes.fill === '#dcebea');
assert.equal(highlight.length, 1, 'selected lead highlighted once');
assert.equal(Number(highlight[0].attributes.width), 36, 'highlight has a visible width');
const unselected = fresh();
charts.drawLeadErrors(unselected, metricRows, { language: 'en', selectedLead: null });
assert.equal(byTag(unselected, 'rect').filter(node => node.attributes.fill === '#dcebea').length, 0, 'no highlight without a selected lead');
assert.ok(noBadNumbers(errorsChart));
const emptyErrors = fresh();
charts.drawLeadErrors(emptyErrors, [], { language: 'zh' });
assert.ok(texts(emptyErrors).includes('所选条件下没有误差数据'));
charts.drawLeadErrors(null, metricRows);

// --- page structure used by the workspace ----------------------------------------------------
const fs = require('node:fs');
const html = fs.readFileSync(path.join(__dirname, '../frontend/static/energy.html'), 'utf8');
const ids = ['overviewSummary', 'eventList', 'outstandingList', 'reviewOutstanding', 'filterLead', 'filterSplit', 'filterMethod', 'filterBaseline', 'filterReset', 'evidenceStatus', 'leadErrorChart', 'intervalChart', 'forecastMetrics', 'socChart'];
for (const id of ids) assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1, `exactly one #${id}`);
for (const page of ['overview', 'data', 'review']) assert.ok(html.includes(`id="page-${page}"`));
const scripts = [...html.matchAll(/src="\/static\/([a-z-]+\.js)\?v=([^"]+)"/g)].map(match => match.slice(1));
assert.equal(new Set(scripts.filter(([name]) => name.startsWith('energy')).map(([, version]) => version)).size, 1, 'one cache version for the energy scripts');
assert.ok(scripts.findIndex(([name]) => name === 'energy-charts.js') < scripts.findIndex(([name]) => name === 'energy-workspace.js'), 'charts load before the workspace');

console.log('V3 insights: events, actions, evidence helpers and interval time axis passed');
