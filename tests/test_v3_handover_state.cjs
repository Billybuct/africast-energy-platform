// After a review is saved, the derived handover state (events, review state, outstanding actions)
// must be read back from the server instead of staying at the values from before the review.
const assert = require('node:assert/strict');
const { record, status, clone } = require('./helpers/v3-fixtures.cjs');
const { harness, settle } = require('./helpers/v3-harness.cjs');

const tests = [];
const test = (name, fn) => tests.push({ name, fn });
const pending = () => [{ code: 'complete_review', text: { en: 'Complete the operator review.', zh: '完成运行人员复核。' } }];

function server({ failRefresh = false } = {}) {
  const plan = record(0);
  plan.events = [{ type: 'minimum_soc', index: 7, text: { en: 'Lowest battery charge', zh: '最低荷电状态' } }];
  plan.review_state = 'pending';
  plan.outstanding = pending();
  const plans = new Map([[plan.id, plan]]);
  const state = { reviews: 0, planReads: 0, failNextRead: false };
  const respond = async (url, options) => {
    if (url === '/api/energy/status') return status;
    if (url.startsWith('/api/energy/assistant/')) return [];
    if (url.startsWith('/api/energy/plans/')) {
      state.planReads += 1;
      if (state.failNextRead) { state.failNextRead = false; throw Error('Network down'); }
      return clone(plans.get(url.split('/').at(-1)));
    }
    if (url === '/api/energy/reviews') {
      const payload = JSON.parse(options.body), target = plans.get(payload.plan_id);
      const review = { ...payload, created_at: '2026-11-03T12:00:00Z' };
      target.reviews.push(review);
      target.review_state = payload.status;
      target.outstanding = payload.status === 'reviewed' ? [] : [{ code: 'provide_additional_data', text: { en: 'Provide the additional data requested in the latest review.', zh: '补充资料。' } }];
      state.reviews += 1;
      if (failRefresh) state.failNextRead = true;
      return clone(review);
    }
    throw Error('Unexpected request ' + url);
  };
  return { plan, respond, state };
}

async function submit(app, outcome, note) {
  app.checks.forEach(box => { box.checked = true; });
  app.element('#reviewer').value = 'QA reviewer';
  app.element('#reviewStatus').value = outcome;
  app.element('#reviewNote').value = note;
  await app.element('#reviewForm').fire('submit');
  await settle();
}

test('a completed review clears the outstanding review action', async () => {
  const backend = server(), app = harness(backend.respond, { saved: backend.plan.id });
  await settle();
  assert.deepEqual(app.current().outstanding.map(action => action.code), ['complete_review']);
  assert.equal(app.current().review_state, 'pending');
  await submit(app, 'reviewed', 'All checks confirmed');
  assert.equal(backend.state.reviews, 1);
  assert.equal(app.current().review_state, 'reviewed');
  assert.deepEqual(app.current().outstanding, []);
  assert.equal(app.current().reviews.length, 1);
  assert.deepEqual(app.current().events.map(event => event.type), ['minimum_soc'], 'events survive the refresh');
});

test('a request for more data replaces the outstanding action', async () => {
  const backend = server(), app = harness(backend.respond, { saved: backend.plan.id });
  await settle();
  await submit(app, 'needs_data', 'Waiting for fuel data');
  assert.equal(app.current().review_state, 'needs_data');
  assert.deepEqual(app.current().outstanding.map(action => action.code), ['provide_additional_data']);
});

test('a failed refresh keeps the saved review and tells the user to reload', async () => {
  const backend = server({ failRefresh: true }), app = harness(backend.respond, { saved: backend.plan.id });
  await settle();
  await submit(app, 'reviewed', 'All checks confirmed');
  assert.equal(backend.state.reviews, 1, 'the review itself was saved once');
  assert.equal(app.current().reviews.length, 1, 'the saved review is shown');
  assert.match(app.element('#notice').textContent, /could not be refreshed/);
  assert.equal(app.controls().busy, false);
});

test('a stale refresh cannot overwrite a plan that changed in the meantime', async () => {
  const backend = server(), app = harness(backend.respond, { saved: backend.plan.id });
  await settle();
  app.checks.forEach(box => { box.checked = true; });
  app.element('#reviewer').value = 'QA reviewer';
  app.element('#reviewStatus').value = 'reviewed';
  app.element('#reviewNote').value = 'Done';
  const pendingSubmit = app.element('#reviewForm').fire('submit');
  app.element('#load').value = '1.2';
  await app.element('#scenarioForm').fire('input');
  await pendingSubmit;
  await settle();
  assert.equal(app.controls().dirty, true, 'edited conditions stay dirty');
  assert.equal(app.current().review_state, 'pending', 'the old plan view is not updated after the inputs changed');
});

(async () => {
  for (const { name, fn } of tests) {
    try { await fn(); console.log('PASS ' + name); }
    catch (error) { console.error('FAIL ' + name + '\n' + (error.stack || error)); process.exitCode = 1; }
  }
  if (!process.exitCode) console.log(`V3 handover state: ${tests.length} tests passed`);
})();
