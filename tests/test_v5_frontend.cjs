// Review readiness and evidence forms, knowledge-graph layout and assistant trace helpers, and the page structure they need.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const review = require(path.join(__dirname, '../frontend/static/energy-review.js'));
const knowledge = require(path.join(__dirname, '../frontend/static/energy-knowledge.js'));

let count = 0;
function test(name, body) { body(); count += 1; console.log('PASS ' + name); }
const throwsMessage = (fn, pattern) => assert.throws(fn, error => pattern.test(error.message));

test('local times become ISO times with the UTC offset of the browser', () => {
  assert.equal(review.toOffsetISO('2026-07-04T08:00', 240), '2026-07-04T08:00:00+04:00');
  assert.equal(review.toOffsetISO('2026-07-04T08:00:30', 0), '2026-07-04T08:00:30+00:00');
  assert.equal(review.toOffsetISO('2026-07-04T08:00', -330), '2026-07-04T08:00:00-05:30');
  assert.equal(review.toOffsetISO('2026-07-04T08:00', 345), '2026-07-04T08:00:00+05:45');
  for (const bad of ['', null, undefined, 'x', '2026-07-04', '2026-07-04 08:00', '04/07/2026T08:00']) assert.equal(review.toOffsetISO(bad, 240), null, String(bad));
  assert.equal(review.toOffsetISO('2026-07-04T08:00', NaN), null);
});

const fields = overrides => ({ status: 'confirmed', value: '2400', observed_at: '2026-07-04T08:00', supplied_by: ' Shift log 21 ', reference: ' Log 21 ', note: '', ...overrides });

test('a complete fuel observation becomes the payload the server expects', () => {
  assert.deepEqual(review.evidencePayload('p'.repeat(36), 'fuel', fields(), 240), {
    plan_id: 'p'.repeat(36), item: 'fuel', status: 'confirmed', observed_at: '2026-07-04T08:00:00+04:00', supplied_by: 'Shift log 21', value: 2400, unit: 'L', reference: 'Log 21' });
  const load = review.evidencePayload('p', 'critical_load', fields({ value: '60.5', reference: '', note: 'Panel meter' }), 240);
  assert.deepEqual([load.value, load.unit, load.note, 'reference' in load], [60.5, 'kW', 'Panel meter', false]);
  assert.equal(review.evidencePayload('p', 'temporary_load', fields({ value: '0' }), 240).value, 0);
});

test('items without a number never send one', () => {
  const payload = review.evidencePayload('p', 'equipment', fields({ value: '99' }), 240);
  assert.equal('value' in payload || 'unit' in payload, false);
  assert.equal(review.NUMERIC.equipment, undefined);
  assert.deepEqual(Object.keys(review.NUMERIC).sort(), ['critical_load', 'fuel', 'temporary_load']);
});

test('what the server would reject is explained first, in both languages', () => {
  const cases = [[{ supplied_by: '  ' }, /Enter who or what/, /提供者/], [{ observed_at: '' }, /observation time/, /观测时间/],
    [{ value: '' }, /measured value/, /实测数值/], [{ value: '-1' }, /finite number/, /有限数/], [{ value: 'abc' }, /finite number/, /有限数/],
    [{ value: '1e10' }, /finite number/, /有限数/], [{ reference: '', note: '' }, /reference or a note/, /依据或说明/],
    [{ supplied_by: 'x'.repeat(101) }, /limited to 100/, /最多100/], [{ reference: 'x'.repeat(501) }, /too long/, /过长/], [{ note: 'x'.repeat(1001) }, /too long/, /过长/]];
  for (const [overrides, en, zh] of cases) {
    throwsMessage(() => review.evidencePayload('p', 'fuel', fields(overrides), 240, 'en'), en);
    throwsMessage(() => review.evidencePayload('p', 'fuel', fields(overrides), 240, 'zh'), zh);
  }
});

test('an issue needs a note but no value, and a confirmation needs a reference or a note', () => {
  throwsMessage(() => review.evidencePayload('p', 'fuel', fields({ status: 'issue', value: '', note: '' }), 240, 'en'), /needs a note/);
  const issue = review.evidencePayload('p', 'fuel', fields({ status: 'issue', value: '', reference: '', note: 'Tank leaking' }), 240);
  assert.deepEqual([issue.status, issue.note, 'value' in issue], ['issue', 'Tank leaking', false]);
  const unknown = review.evidencePayload('p', 'equipment', fields({ status: 'whatever', value: '' }), 240);
  assert.equal(unknown.status, 'confirmed');
});

test('an acceptance needs a name and a rationale within the limits', () => {
  assert.deepEqual(review.acceptancePayload('p', 'solver', { accepted_by: ' Engineer ', rationale: ' Reference case ' }), { plan_id: 'p', item: 'solver', accepted_by: 'Engineer', rationale: 'Reference case' });
  for (const bad of [{ accepted_by: '', rationale: 'x' }, { accepted_by: 'x', rationale: '  ' }, { accepted_by: 'x'.repeat(101), rationale: 'x' }, { accepted_by: 'x', rationale: 'x'.repeat(1001) }, {}]) {
    assert.throws(() => review.acceptancePayload('p', 'solver', bad, 'en'), /Enter/);
    assert.throws(() => review.acceptancePayload('p', 'solver', bad, 'zh'), /请填写|接受理由/);
  }
});

test('items are grouped by layer in the order of the review process and empty layers are left out', () => {
  const items = [{ id: 'a', layer: 'site' }, { id: 'b', layer: 'input' }, { id: 'c', layer: 'numerical' }, { id: 'd', layer: 'input' }];
  assert.deepEqual(review.groupItems(items).map(group => [group.layer, group.items.map(item => item.id)]), [['input', ['b', 'd']], ['numerical', ['c']], ['site', ['a']]]);
  assert.deepEqual(review.groupItems([{ id: 'x', layer: 'site' }]).map(group => group.layer), ['site']);
  assert.deepEqual(review.groupItems(null), []);
  assert.deepEqual(review.groupItems([{ id: 'x', layer: 'unknown' }]), []);
});

test('only the derived review fields of a fresh plan are copied onto the current one', () => {
  const target = { id: 'one', packet: { keep: true }, review_items: [] };
  const fresh = { id: 'two', packet: { keep: false }, review_items: [1], review_readiness: { state: 'ready' }, review_evidence: [2], review_acceptances: [3], review_summary: {}, review_source: null, configuration: { recorded: true }, outstanding: [], events: [], review_state: 'pending' };
  review.applyDerived(target, fresh);
  assert.deepEqual([target.id, target.packet.keep, target.review_items, target.review_readiness.state, target.review_evidence, target.configuration.recorded], ['one', true, [1], 'ready', [2], true]);
  assert.deepEqual(review.applyDerived({ a: 1 }, {}), { a: 1 });
  assert.equal(review.DERIVED.includes('packet'), false);
});

test('a retried request keeps its key until the payload changes', () => {
  const attempts = new Map(); let next = 0;
  const make = () => 'key-' + (next += 1);
  assert.equal(review.attemptKey(attempts, 'a', make), 'key-1');
  assert.equal(review.attemptKey(attempts, 'a', make), 'key-1');
  assert.equal(review.attemptKey(attempts, 'b', make), 'key-2');
  attempts.delete('a');
  assert.equal(review.attemptKey(attempts, 'a', make), 'key-3');
});

test('a file is checked for name, type and size before it is read, in both languages', () => {
  assert.deepEqual(review.checkFile({ name: 'Gauge.PNG', size: 10 }), { name: 'Gauge.PNG', size: 10 });
  assert.deepEqual(review.checkFile({ name: 'a.csv', size: review.MAX_FILE_BYTES }, 'en'), { name: 'a.csv', size: 5 * 1024 * 1024 });
  const bad = [[{ name: '', size: 1 }, /Choose a file/, /请选择文件/], [{ name: 'run.exe', size: 1 }, /Allowed file types: pdf, png, jpg, jpeg, txt, csv/, /文件类型/],
    [{ name: 'noextension', size: 1 }, /Allowed file types/, /文件类型/], [{ name: 'a.pdf', size: 0 }, /empty/, /为空/], [{ name: 'a.pdf', size: 5 * 1024 * 1024 + 1 }, /larger than 5 MB/, /5 MB/], [null, /Choose a file/, /请选择文件/]];
  for (const [file, en, zh] of bad) {
    assert.throws(() => review.checkFile(file, 'en'), error => en.test(error.message));
    assert.throws(() => review.checkFile(file, 'zh'), error => zh.test(error.message));
  }
});

test('bytes become the same base64 as the platform produces, including across the chunk size', () => {
  for (const size of [0, 1, 2, 3, 4, 100, 0x8000 - 1, 0x8000, 0x8000 + 1, 70000, 200000]) {
    const bytes = new Uint8Array(size).map((_, index) => (index * 31 + 7) % 256);
    assert.equal(review.bytesToBase64(bytes), Buffer.from(bytes).toString('base64'), String(size));
  }
});

test('an upload carries the plan, the evidence record, the name and the data, and leaves the content type to the server', () => {
  const body = review.attachmentBody('p'.repeat(36), 3, 'gauge.png', new Uint8Array([137, 80, 78, 71]));
  assert.deepEqual(body, { plan_id: 'p'.repeat(36), evidence_id: 3, name: 'gauge.png', data_base64: 'iVBORw==' });
  assert.equal('content_type' in body, false);
});

test('only a whole positive number makes a download link', () => {
  assert.equal(review.attachmentHref(7), '/api/energy/attachments/7');
  for (const bad of [0, -1, 1.5, '7', null, undefined, NaN, '../x', {}]) assert.equal(review.attachmentHref(bad), null, String(bad));
});

test('the trace says who asked for each tool', () => {
  const entries = knowledge.traceEntries({ tools: [{ tool: 'a', args: {}, caller: 'model' }, { tool: 'b', args: {}, caller: 'template' }, { tool: 'c', args: {} }] });
  assert.deepEqual(entries.map(entry => entry.caller), ['model', 'template', null]);
});

test('every state and readiness has a label in both languages', () => {
  for (const state of ['passed', 'failed', 'unverified', 'limitation', 'confirmed', 'unconfirmed', 'issue']) {
    assert.equal(review.STATE[state].length, 2); assert.ok(review.STATE[state].every(Boolean));
  }
});

test('graph nodes sit on one ring, or two when there are many, around the centre and stay inside the picture', () => {
  assert.deepEqual(knowledge.circleLayout(0, 720, 520), []);
  const one = knowledge.circleLayout(1, 720, 520)[0];
  assert.equal(one.x, 360);
  assert.ok(one.y < 260);
  const distance = spot => Math.hypot(spot.x - 360, spot.y - 260);
  const few = knowledge.circleLayout(12, 720, 520);
  assert.ok(few.every(spot => Math.abs(distance(spot) - distance(few[0])) < 0.2));
  const many = knowledge.circleLayout(23, 720, 520);
  assert.equal(new Set(many.map(spot => spot.x + ',' + spot.y)).size, 23);
  const rings = new Set(many.map(spot => Math.round(distance(spot))));
  assert.equal(rings.size, 2);
  const inner = many.filter(spot => distance(spot) < 200), outer = many.filter(spot => distance(spot) >= 200);
  assert.deepEqual([inner.length, outer.length], [7, 16]);
  for (const spot of many) assert.ok(spot.x > 0 && spot.x < 720 && spot.y > 0 && spot.y < 520);
  assert.ok(knowledge.circleLayout(5, 10, 10).every(spot => Number.isFinite(spot.x) && Number.isFinite(spot.y)));
});

test('the picture shows the centre first, respects the limit and says how many entities are hidden', () => {
  const entities = [{ id: 'z:last', type: 'person' }, { id: 'c', type: 'facility' }, { id: 'a:equip', type: 'equipment' }, { id: 'b:equip', type: 'equipment' }, { id: 'r:rule', type: 'review_rule' }];
  const relations = [{ subject: 'c', object: 'a:equip' }, { subject: 'c', object: 'r:rule' }, { subject: 'a:equip', object: 'z:last' }];
  const all = knowledge.pickNodes({ center: 'c', entities, relations }, 24);
  assert.deepEqual(all.nodes.map(entity => entity.id), ['c', 'a:equip', 'b:equip', 'r:rule', 'z:last']);
  assert.equal(all.hidden, 0);
  assert.equal(all.edges.length, 3);
  const limited = knowledge.pickNodes({ center: 'c', entities, relations }, 3);
  assert.deepEqual(limited.nodes.map(entity => entity.id), ['c', 'a:equip', 'b:equip']);
  assert.equal(limited.hidden, 2);
  assert.deepEqual(limited.edges, [{ subject: 'c', object: 'a:equip' }]);
  assert.deepEqual(knowledge.pickNodes({ center: 'missing', entities: [], relations: [] }).nodes, []);
  assert.equal(knowledge.pickNodes({ center: 'c' }).hidden, 0);
});

test('the general layer and the plan layer are labelled apart', () => {
  assert.equal(knowledge.scopeLabel({ scope: 'plan' }, 'en'), 'This plan only');
  assert.equal(knowledge.scopeLabel({ scope: 'general' }, 'en'), 'General');
  assert.equal(knowledge.scopeLabel({ scope: 'plan' }, 'zh'), '仅本计划');
  for (const type of knowledge.TYPE_ORDER) assert.equal(knowledge.TYPE_LABEL[type].length, 2, type);
  for (const kind of ['general_rule', 'parameter', 'status', 'observation', 'plan_result']) assert.equal(knowledge.KIND_LABEL[kind].length, 2, kind);
});

test('an answer written against an older version warns, a current or old one without context does not', () => {
  assert.match(knowledge.describeStaleness({ citations_current: false }, 'en'), /earlier version/);
  assert.match(knowledge.describeStaleness({ citations_current: false }, 'zh'), /较早版本/);
  for (const row of [{ citations_current: true }, { citations_current: null }, {}, null]) assert.equal(knowledge.describeStaleness(row, 'en'), '');
});

test('trace entries expose arguments, entities, unresolved items and citations, and older entries are flagged', () => {
  const row = { tools: [{ tool: 'energy_plan', result: { a: 1 } }, { tool: 'knowledge_equipment', args: { equipment: 'battery' }, entities: ['equipment:battery'], unresolved: [{ status: 'x' }], result: { citations: [{ entity: 'equipment:battery' }] } }] };
  const entries = knowledge.traceEntries(row);
  assert.deepEqual([entries[0].legacy, entries[0].args, entries[0].entities, entries[0].citations], [true, {}, [], []]);
  assert.deepEqual([entries[1].legacy, entries[1].args, entries[1].entities, entries[1].unresolved.length, entries[1].citations.length], [false, { equipment: 'battery' }, ['equipment:battery'], 1, 1]);
  assert.deepEqual(knowledge.traceEntries({}), []);
  assert.deepEqual(knowledge.traceEntries(null), []);
});

test('long tool output is cut and says so', () => {
  assert.equal(knowledge.limitedJSON({ a: 1 }).truncated, false);
  const big = knowledge.limitedJSON({ text: 'x'.repeat(9000) });
  assert.equal(big.truncated, true);
  assert.equal(big.text.length, 4000);
  assert.equal(knowledge.shorten('abcdef', 4), 'abc…');
  assert.equal(knowledge.shorten('abc', 4), 'abc');
  assert.equal(knowledge.shorten(null, 4), '');
});

test('the page has every element the new scripts use, once, and loads them before the main script', () => {
  const html = fs.readFileSync(path.join(__dirname, '../frontend/static/energy.html'), 'utf8');
  for (const file of ['energy-review.js', 'energy-knowledge.js']) {
    const source = fs.readFileSync(path.join(__dirname, '../frontend/static', file), 'utf8');
    const ids = new Set([...source.matchAll(/\$\('#([A-Za-z]+)'\)/g)].map(match => match[1]));
    assert.ok(ids.size > 5, file);
    for (const id of ids) assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1, `${file} uses #${id}`);
  }
  assert.equal((html.match(/id="serverVerdict"/g) || []).length, 1);
  const order = [...html.matchAll(/src="\/static\/([a-z-]+\.js)/g)].map(match => match[1]);
  for (const file of ['energy-review.js', 'energy-knowledge.js']) assert.ok(order.indexOf(file) >= 0 && order.indexOf(file) < order.indexOf('energy.js'), file);
  assert.ok(html.includes('/static/energy-extra.css'));
  const workspace = fs.readFileSync(path.join(__dirname, '../frontend/static/energy-workspace.js'), 'utf8');
  assert.ok(workspace.includes('/api/energy/comparison?plan_a='));
  const main = fs.readFileSync(path.join(__dirname, '../frontend/static/energy.js'), 'utf8');
  assert.ok(main.includes('window.EnergyTrace.render(row,lang)'));
});

test('no script inserts markup from data: text is always set as text', () => {
  for (const file of ['energy-review.js', 'energy-knowledge.js']) {
    const source = fs.readFileSync(path.join(__dirname, '../frontend/static', file), 'utf8');
    assert.equal(/innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(/.test(source), false, file);
  }
});

console.log(`V5 frontend: ${count} tests passed`);
