"""Plan selection records and structured review checks (V3 backend)."""
import json
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from server.access import create_gateway
from server.energy import EnergyService, SelectionConflict
from server.energy_report import render_report
from server.main import create_app
from test_energy import packet

ORIGIN = {'Origin': 'http://testserver'}
CHECKS = {'equipment': True, 'fuel': True, 'water': False}


def limited_packet():
    snapshot = packet()
    snapshot['quality'] = 'limited'
    snapshot['plan']['mip_gap'] = 0.03
    return snapshot


def infeasible_packet():
    snapshot = packet()
    snapshot.update(feasible=False, quality='failed', plan=None)
    return snapshot


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'energy.sqlite3'
        self.service = EnergyService(self.path, runner=lambda payload: packet())

    def plan(self, actor='alice'):
        return self.service.calculate(actor, {'case_id': 'amitie_07_04'})

    def test_new_plan_has_no_selection(self):
        self.assertIsNone(self.plan()['selection'])

    def test_selection_is_stored_and_returned_with_the_plan(self):
        plan = self.plan()
        record = self.service.select('alice', plan['id'], '  Lowest cost within reserve  ')
        self.assertEqual(record['plan_id'], plan['id'])
        self.assertEqual(record['input_hash'], plan['input_hash'])
        self.assertEqual(record['rationale'], 'Lowest cost within reserve')
        self.assertEqual(record['quality'], 'converged')
        self.assertEqual(record['mip_gap'], 0.01)
        self.assertEqual(self.service.get_plan('alice', plan['id'])['selection'], record)

    def test_latest_selection_wins_and_history_is_kept(self):
        plan = self.plan()
        first = self.service.select('alice', plan['id'], 'First choice')
        second = self.service.select('alice', plan['id'], 'Second choice')
        self.assertGreater(second['selection_id'], first['selection_id'])
        self.assertEqual(self.service.get_plan('alice', plan['id'])['selection']['rationale'], 'Second choice')
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM energy_selections').fetchone()[0], 2)

    def test_limited_plan_can_be_adopted_and_keeps_its_gap(self):
        self.service.runner = lambda payload: limited_packet()
        plan = self.plan()
        record = self.service.select('alice', plan['id'], 'Acceptable gap for the shift')
        self.assertEqual((record['quality'], record['mip_gap']), ('limited', 0.03))

    def test_infeasible_plan_cannot_be_adopted(self):
        self.service.runner = lambda payload: infeasible_packet()
        plan = self.plan()
        with self.assertRaises(SelectionConflict):
            self.service.select('alice', plan['id'], 'Should be refused')
        self.assertIsNone(self.service.get_plan('alice', plan['id'])['selection'])

    def test_selection_is_owner_scoped(self):
        plan = self.plan()
        with self.assertRaises(KeyError):
            self.service.select('bob', plan['id'], 'Not my plan')
        self.service.select('alice', plan['id'], 'Mine')
        with self.assertRaises(KeyError):
            self.service.get_plan('bob', plan['id'])

    def test_blank_rationale_is_rejected(self):
        plan = self.plan()
        for value in ('', '   ', 'x' * 1001):
            with self.assertRaises(ValueError):
                self.service.select('alice', plan['id'], value)

    def test_numerical_packet_is_not_modified_by_selection_or_review(self):
        plan = self.plan()
        before = self.service.get_plan('alice', plan['id'])['packet']
        self.service.select('alice', plan['id'], 'Chosen')
        self.service.review('alice', plan['id'], 'reviewed', 'Engineer', 'Checked', CHECKS)
        self.assertEqual(before, self.service.get_plan('alice', plan['id'])['packet'])

    def test_review_checks_are_stored_and_returned(self):
        plan = self.plan()
        record = self.service.review('alice', plan['id'], 'reviewed', 'Engineer', 'Checked on site', CHECKS)
        self.assertEqual(record['checks'], CHECKS)
        stored = self.service.get_plan('alice', plan['id'])['reviews']
        self.assertEqual(stored[0]['checks'], CHECKS)
        self.assertEqual(stored[0]['input_hash'], plan['input_hash'])

    def test_review_without_checks_keeps_working(self):
        plan = self.plan()
        self.service.review('alice', plan['id'], 'needs_data', 'Engineer', 'Waiting for fuel data')
        self.assertIsNone(self.service.get_plan('alice', plan['id'])['reviews'][0]['checks'])

    def test_malformed_checks_are_rejected(self):
        plan = self.plan()
        for checks in ({'equipment': True}, {**CHECKS, 'extra': True}, {**CHECKS, 'fuel': 'yes'}, ['equipment']):
            with self.assertRaises(ValueError):
                self.service.review('alice', plan['id'], 'reviewed', 'Engineer', 'Checked', checks)

    def test_database_created_before_v3_is_migrated_in_place(self):
        legacy = Path(self.temp.name) / 'legacy.sqlite3'
        snapshot = json.dumps(packet())
        with closing(sqlite3.connect(legacy)) as db:
            db.executescript(
                'CREATE TABLE energy_plans(id TEXT PRIMARY KEY, actor TEXT NOT NULL, input_hash TEXT NOT NULL, packet TEXT NOT NULL, created_at TEXT NOT NULL);'
                'CREATE TABLE energy_messages(id INTEGER PRIMARY KEY, actor TEXT, plan_id TEXT, conversation TEXT, question TEXT, answer TEXT, trace TEXT, mode TEXT, created_at TEXT);'
                'CREATE TABLE energy_reviews(id INTEGER PRIMARY KEY, actor TEXT, plan_id TEXT, input_hash TEXT, status TEXT, reviewer TEXT, note TEXT, created_at TEXT);')
            db.execute('INSERT INTO energy_plans VALUES (?,?,?,?,?)', ('p1', 'alice', 'hash', snapshot, '2026-11-01T00:00:00+00:00'))
            db.execute('INSERT INTO energy_reviews(actor,plan_id,input_hash,status,reviewer,note,created_at) VALUES (?,?,?,?,?,?,?)',
                       ('alice', 'p1', 'hash', 'reviewed', 'Engineer', 'Old note', '2026-11-01T01:00:00+00:00'))
            db.commit()
        migrated = EnergyService(legacy, runner=lambda payload: packet())
        record = migrated.get_plan('alice', 'p1')
        self.assertIsNone(record['selection'])
        self.assertEqual(record['reviews'][0]['note'], 'Old note')
        self.assertIsNone(record['reviews'][0]['checks'])
        EnergyService(legacy, runner=lambda payload: packet())  # second start must not fail
        migrated.review('alice', 'p1', 'reviewed', 'Engineer', 'New note', CHECKS)
        self.assertEqual(migrated.get_plan('alice', 'p1')['reviews'][1]['checks'], CHECKS)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app(Path(self.temp.name) / 'energy.sqlite3')
        self.app.state.energy.runner = lambda payload: packet()
        self.client = TestClient(self.app)
        self.client.get('/api/energy/status')

    def plan(self):
        return self.client.post('/api/energy/plans', json={'case_id': 'amitie_07_04'}, headers=ORIGIN).json()

    def select(self, plan_id, rationale='Best trade-off', **extra):
        return self.client.post('/api/energy/selections', json={'plan_id': plan_id, 'rationale': rationale, **extra}, headers=ORIGIN)

    def test_selection_round_trip_through_the_plan_endpoint(self):
        plan = self.plan()
        self.assertIsNone(plan['selection'])
        response = self.select(plan['id'], '  Keeps the reserve above two hours  ')
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body['rationale'], 'Keeps the reserve above two hours')
        self.assertEqual(body['input_hash'], plan['input_hash'])
        fetched = self.client.get('/api/energy/plans/' + plan['id']).json()
        self.assertEqual(fetched['selection'], body)

    def test_infeasible_plan_returns_conflict(self):
        self.app.state.energy.runner = lambda payload: infeasible_packet()
        plan = self.plan()
        response = self.select(plan['id'])
        self.assertEqual(response.status_code, 409)
        self.assertIsInstance(response.json()['detail'], str)

    def test_unknown_or_foreign_plan_is_not_found(self):
        self.assertEqual(self.select(str(uuid.uuid4())).status_code, 404)
        plan = self.plan()
        other = TestClient(self.app)
        other.get('/api/energy/status')
        response = other.post('/api/energy/selections', json={'plan_id': plan['id'], 'rationale': 'Mine now'}, headers=ORIGIN)
        self.assertEqual(response.status_code, 404)

    def test_invalid_requests_are_rejected_before_storage(self):
        plan = self.plan()
        self.assertEqual(self.select(plan['id'], '').status_code, 422)
        self.assertEqual(self.select(plan['id'], '   ').status_code, 422)
        self.assertEqual(self.select(plan['id'], 'x' * 1001).status_code, 422)
        self.assertEqual(self.select(plan['id'], 'Fine', approved=True).status_code, 422)
        self.assertEqual(self.select('not-a-uuid').status_code, 422)
        self.assertIsNone(self.client.get('/api/energy/plans/' + plan['id']).json()['selection'])

    def test_same_origin_is_required(self):
        plan = self.plan()
        response = self.client.post('/api/energy/selections', json={'plan_id': plan['id'], 'rationale': 'No origin'})
        self.assertEqual(response.status_code, 403)

    def test_viewer_role_cannot_select_but_can_still_read(self):
        plan = self.plan()
        headers = {**ORIGIN, 'x-afri-gateway-role': 'viewer', 'x-afri-request-actor': 'viewer-1',
                   'x-afri-public-origin': 'http://testserver'}
        denied = self.client.post('/api/energy/selections', json={'plan_id': plan['id'], 'rationale': 'Viewer'}, headers=headers)
        self.assertEqual(denied.status_code, 403)

    def test_gateway_viewer_is_blocked_and_editor_is_allowed(self):
        gateway = create_gateway(viewer_password='viewer-energy-long', editor_password='editor-energy-long',
                                 transport=httpx.ASGITransport(app=self.app))
        origin = {'Origin': 'https://example.test'}
        viewer = TestClient(gateway, base_url='https://example.test')
        viewer.post('/access/login', json={'role': 'viewer', 'password': 'viewer-energy-long'})
        viewer.get('/api/energy/status')
        created = viewer.post('/api/energy/plans', json={'case_id': 'amitie_07_04'}, headers=origin)
        self.assertEqual(created.status_code, 200, created.text)
        self.assertEqual(viewer.post('/api/energy/selections', json={'plan_id': created.json()['id'], 'rationale': 'Viewer'}, headers=origin).status_code, 403)
        editor = TestClient(gateway, base_url='https://example.test')
        editor.post('/access/login', json={'role': 'editor', 'password': 'editor-energy-long'})
        editor.get('/api/energy/status')
        plan = editor.post('/api/energy/plans', json={'case_id': 'amitie_07_04'}, headers=origin).json()
        allowed = editor.post('/api/energy/selections', json={'plan_id': plan['id'], 'rationale': 'Editor'}, headers=origin)
        self.assertEqual(allowed.status_code, 200, allowed.text)

    def count(self, table):
        with closing(sqlite3.connect(self.app.state.energy.path)) as db:
            return db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def test_repeated_selection_with_the_same_idempotency_key_is_stored_once(self):
        plan = self.plan()
        headers = {**ORIGIN, 'Idempotency-Key': 'selection-key-0001'}
        body = {'plan_id': plan['id'], 'rationale': 'Chosen once'}
        first = self.client.post('/api/energy/selections', json=body, headers=headers)
        second = self.client.post('/api/energy/selections', json=body, headers=headers)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.count('energy_selections'), 1)

    def test_idempotency_key_with_a_different_selection_body_is_a_conflict(self):
        plan = self.plan()
        headers = {**ORIGIN, 'Idempotency-Key': 'selection-key-0002'}
        self.client.post('/api/energy/selections', json={'plan_id': plan['id'], 'rationale': 'First text'}, headers=headers)
        changed = self.client.post('/api/energy/selections', json={'plan_id': plan['id'], 'rationale': 'Other text'}, headers=headers)
        self.assertEqual(changed.status_code, 409)
        self.assertEqual(self.count('energy_selections'), 1)

    def test_repeated_review_with_the_same_idempotency_key_is_stored_once(self):
        plan = self.plan()
        headers = {**ORIGIN, 'Idempotency-Key': 'review-key-00001'}
        body = {'plan_id': plan['id'], 'status': 'reviewed', 'reviewer': 'Engineer', 'note': 'Checked', 'checks': CHECKS}
        first = self.client.post('/api/energy/reviews', json=body, headers=headers)
        second = self.client.post('/api/energy/reviews', json=body, headers=headers)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.count('energy_reviews'), 1)

    def test_different_idempotency_keys_are_different_requests(self):
        plan = self.plan()
        body = {'plan_id': plan['id'], 'rationale': 'Chosen twice on purpose'}
        for key in ('selection-key-0003', 'selection-key-0004'):
            self.assertEqual(self.client.post('/api/energy/selections', json=body, headers={**ORIGIN, 'Idempotency-Key': key}).status_code, 200)
        self.assertEqual(self.count('energy_selections'), 2)

    def test_review_accepts_structured_checks(self):
        plan = self.plan()
        body = {'plan_id': plan['id'], 'status': 'reviewed', 'reviewer': 'Engineer', 'note': 'Checked', 'checks': CHECKS}
        response = self.client.post('/api/energy/reviews', json=body, headers=ORIGIN)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['checks'], CHECKS)
        self.assertEqual(self.client.get('/api/energy/plans/' + plan['id']).json()['reviews'][0]['checks'], CHECKS)

    def test_review_without_checks_is_still_accepted(self):
        plan = self.plan()
        body = {'plan_id': plan['id'], 'status': 'reviewed', 'reviewer': 'Engineer', 'note': 'Checked'}
        response = self.client.post('/api/energy/reviews', json=body, headers=ORIGIN)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()['checks'])

    def test_review_rejects_malformed_checks(self):
        plan = self.plan()
        base = {'plan_id': plan['id'], 'status': 'reviewed', 'reviewer': 'Engineer', 'note': 'Checked'}
        for checks in ({'equipment': True}, {**CHECKS, 'extra': True}, {**CHECKS, 'fuel': 'yes'}, 'all'):
            response = self.client.post('/api/energy/reviews', json={**base, 'checks': checks}, headers=ORIGIN)
            self.assertEqual(response.status_code, 422, checks)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = EnergyService(Path(self.temp.name) / 'energy.sqlite3', runner=lambda payload: packet())

    def record(self):
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        self.service.select('alice', plan['id'], '<b>Lowest cost</b> & reserve kept')
        self.service.review('alice', plan['id'], 'reviewed', 'Engineer', 'Checked', CHECKS)
        return self.service.get_plan('alice', plan['id'])

    def test_report_shows_selection_rationale_and_checks_in_both_languages(self):
        record = self.record()
        english = render_report(record, 'en')
        self.assertIn('Selection rationale', english)
        self.assertIn('Site checks', english)
        self.assertIn('Equipment availability and maintenance', english)
        chinese = render_report(record, 'zh')
        self.assertIn('采纳理由', chinese)
        self.assertIn('现场核对', chinese)

    def test_report_escapes_the_rationale(self):
        english = render_report(self.record(), 'en')
        self.assertIn('&lt;b&gt;Lowest cost&lt;/b&gt; &amp; reserve kept', english)
        self.assertNotIn('<b>Lowest cost</b>', english)

    def test_report_for_a_plan_without_selection_is_unchanged_in_structure(self):
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        english = render_report(plan, 'en')
        self.assertNotIn('Selection rationale', english)
        self.assertNotIn('Site checks', english)

    def test_report_of_a_review_without_checks_renders(self):
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        self.service.review('alice', plan['id'], 'needs_data', 'Engineer', 'Waiting')
        english = render_report(self.service.get_plan('alice', plan['id']), 'en')
        self.assertIn('Waiting', english)
        self.assertNotIn('Site checks', english)


if __name__ == '__main__':
    unittest.main()
