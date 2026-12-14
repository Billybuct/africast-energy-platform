const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../frontend/static/energy.js'), 'utf8');
const savedId = '11111111-1111-4111-8111-111111111111';
const status = { available: true, cases: [{ name: 'amitie_07_04', start: '2025-07-04' }] };

function deferred() {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
}

function record() {
  return {
    id: savedId,
    input_hash: 'test-fingerprint',
    reviews: [],
    packet: {
      input: { case_id: 'amitie_07_04', method: 'nwp_corrected', load_factor: 1, initial_soc: 0.6 },
      forecast: { pv_kwh_48h: 120, missing_fallback_hours: 0 },
      plan: null,
      feasible: false,
      quality: 'infeasible',
      source: {},
      assumptions: {},
    },
  };
}

class Element {
  constructor() {
    this.listeners = new Map();
    this.children = [];
    this.value = '';
    this.disabled = false;
    this.dataset = {};
  }
  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) || [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }
  fire(type) {
    return Promise.all((this.listeners.get(type) || []).map(listener => listener({ preventDefault() {} })));
  }
  requestSubmit() { return this.fire('submit'); }
  replaceChildren(...children) { this.children = children; }
  append(...children) { this.children.push(...children); }
  setAttribute() {}
  close() {}
  focus() {}
}

function workspace({ code = source, saved = false, respond }) {
  const elements = new Map();
  const element = selector => {
    if (!elements.has(selector)) elements.set(selector, new Element());
    return elements.get(selector);
  };
  for (const [selector, value] of Object.entries({ '#case': 'amitie_07_04', '#method': 'nwp_corrected', '#load': '1', '#soc': '60' })) {
    element(selector).value = value;
  }
  const storage = new Map(saved ? [['africast.energy.plan', savedId]] : []);
  const events = [];
  const calls = [];
  const window = {
    dispatchEvent(event) { events.push(event); },
  };
  vm.runInNewContext(code, {
    window,
    document: {
      documentElement: {},
      querySelector: element,
      querySelectorAll: () => [],
      getElementById: id => element('#' + id),
      createElement: () => new Element(),
      createElementNS: () => new Element(),
    },
    localStorage: {
      getItem: key => storage.get(key) || null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
    crypto: { randomUUID: () => '22222222-2222-4222-8222-222222222222' },
    fetch: async (url, options) => {
      calls.push({ url, options });
      const body = await respond(url, options);
      return { ok: true, json: async () => body };
    },
  }, { filename: 'energy.js' });
  return { element, events, calls, storage, window };
}

async function settle() {
  for (let index = 0; index < 4; index++) await new Promise(resolve => setImmediate(resolve));
}

async function firstCalculationIsolation(code) {
  const calculation = deferred();
  const app = workspace({ code, respond: url => url === '/api/energy/status' ? status : calculation.promise });
  await settle();
  assert.equal(app.calls.filter(call => call.url === '/api/energy/plans').length, 1);
  app.element('#load').value = '1.2';
  await app.element('#scenarioForm').fire('input');
  calculation.resolve(record());
  await settle();
  assert.equal(app.events.filter(event => event.type === 'energy:plan').length, 0, 'Edited first calculation must not publish its stale plan');
  assert.equal(app.storage.has('africast.energy.plan'), false);
  const controls = app.events.filter(event => event.type === 'energy:controls').at(-1).detail;
  assert.equal(controls.dirty, true);
  assert.equal(controls.busy, false);
  assert.equal(controls.hasPlan, false);
}

async function savedPlanSurvivesHistoryFailure() {
  const app = workspace({ saved: true, respond: url => {
    if (url === '/api/energy/status') return status;
    if (url === '/api/energy/plans/' + savedId) return record();
    if (url.startsWith('/api/energy/assistant/')) throw Error('History unavailable');
    throw Error('Unexpected request ' + url);
  } });
  await settle();
  assert.equal(app.storage.get('africast.energy.plan'), savedId);
  assert.equal(app.calls.filter(call => call.url === '/api/energy/plans').length, 0, 'History failure must not recalculate the restored plan');
  assert.equal(app.events.filter(event => event.type === 'energy:plan').at(-1).detail.plan.id, savedId);
  assert.equal(app.element('#reviewForm button').disabled, false);
}

async function reviewCannotDuplicateDuringLanguageChange() {
  const review = deferred();
  const app = workspace({ saved: true, respond: url => {
    if (url === '/api/energy/status') return status;
    if (url === '/api/energy/plans/' + savedId) return record();
    if (url.startsWith('/api/energy/assistant/')) return [];
    if (url === '/api/energy/reviews') return review.promise;
    throw Error('Unexpected request ' + url);
  } });
  await settle();
  app.element('#reviewStatus').value = 'reviewed';
  app.element('#reviewer').value = 'Operator';
  app.element('#reviewNote').value = 'Equipment checked';
  const firstSubmit = app.element('#reviewForm').fire('submit');
  app.window.AfriI18n.setLanguage('en');
  assert.equal(app.element('#reviewForm button').disabled, true, 'Language rendering must preserve the pending review lock');
  await app.element('#reviewForm').fire('submit');
  assert.equal(app.calls.filter(call => call.url === '/api/energy/reviews').length, 1);
  review.resolve({ reviewer: 'Operator', status: 'reviewed', note: 'Equipment checked' });
  await firstSubmit;
  assert.equal(app.element('#reviewForm button').disabled, false);
  assert.equal(app.events.filter(event => event.type === 'energy:plan').at(-1).detail.plan.reviews.length, 1);
}

module.exports = async () => {
  await firstCalculationIsolation(source);
  const previousInputGuard = source.replace('if(plan||busy){dirty=true;', 'if(plan){dirty=true;');
  assert.notEqual(previousInputGuard, source, 'Regression mutation must match the production guard');
  await assert.rejects(() => firstCalculationIsolation(previousInputGuard), /Edited first calculation must not publish its stale plan/);
  await savedPlanSurvivesHistoryFailure();
  await reviewCannotDuplicateDuringLanguageChange();
  return 'Energy state: first-calculation isolation, history failure recovery and review submission lock passed; old input guard reproduces regression';
};

if (require.main === module) module.exports().then(console.log).catch(error => { console.error(error); process.exitCode = 1; });
