"""Named identities: stable ownership across sign-ins and restarts, and unchanged restrictions for everyone else."""
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import httpx
from fastapi.testclient import TestClient

from server.access import create_gateway
from server.identities import (ID_PATTERN, add_identity, hash_code, load_identities, verify_code, verify_identity)
from server.main import create_app
from test_energy_review import good_packet

BASE = 'https://example.test'
ORIGIN = {'Origin': BASE}
CASE = {'case_id': 'amitie_07_04'}
OBSERVED = '2026-07-04T08:00:00+04:00'


class HashTests(unittest.TestCase):
    def test_hash_has_the_stored_format_and_a_fresh_salt_each_time(self):
        first, second = hash_code('a long access code 1'), hash_code('a long access code 1')
        self.assertTrue(first.startswith('scrypt$'))
        self.assertEqual(len(first.split('$')), 3)
        self.assertNotEqual(first, second)
        self.assertNotIn('a long access code 1', first)

    def test_only_the_right_code_verifies(self):
        stored = hash_code('correct horse battery')
        self.assertTrue(verify_code('correct horse battery', stored))
        for wrong in ('correct horse batterz', '', ' correct horse battery', 'x' * 257, None, 5):
            self.assertFalse(verify_code(wrong, stored), repr(wrong))

    def test_a_code_longer_than_the_limit_never_verifies_even_when_it_matches_the_hash(self):
        long_code = 'x' * 300
        self.assertFalse(verify_code(long_code, hash_code(long_code)))
        self.assertTrue(verify_code('x' * 256, hash_code('x' * 256)))

    def test_malformed_stored_values_never_verify(self):
        for stored in (None, '', 'scrypt$zz$zz', 'plain', 'bcrypt$00$00', 'scrypt$00', 5):
            self.assertFalse(verify_code('correct horse battery', stored), repr(stored))

    def test_unknown_ids_and_wrong_codes_give_no_role(self):
        identities = {'ops-1': {'role': 'editor', 'hash': hash_code('correct horse battery')}}
        self.assertEqual(verify_identity(identities, 'ops-1', 'correct horse battery'), 'editor')
        for identity, code in (('ops-1', 'wrong'), ('ops-2', 'correct horse battery'), (None, 'x'), (5, 'x'), (['ops-1'], 'x')):
            self.assertIsNone(verify_identity(identities, identity, code), repr(identity))


class FileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'sub' / 'identities.json'

    def test_adding_identities_stores_hashes_and_returns_the_code_once(self):
        code = add_identity(self.path, 'ops-1', 'editor')
        self.assertGreaterEqual(len(code), 16)
        add_identity(self.path, 'viewer_1', 'viewer', 'a long access code 2')
        text = self.path.read_text(encoding='utf-8')
        self.assertNotIn(code, text)
        self.assertNotIn('a long access code 2', text)
        identities = load_identities(self.path)
        self.assertEqual({key: value['role'] for key, value in identities.items()}, {'ops-1': 'editor', 'viewer_1': 'viewer'})
        self.assertTrue(verify_code(code, identities['ops-1']['hash']))
        self.assertTrue(verify_code('a long access code 2', identities['viewer_1']['hash']))

    def test_invalid_additions_are_rejected_and_change_nothing(self):
        add_identity(self.path, 'ops-1', 'editor')
        before = self.path.read_bytes()
        for args in (('ops-1', 'editor'), ('Ops', 'editor'), ('a b', 'editor'), ('', 'editor'), ('x' * 33, 'editor'), ('ops-2', 'admin'),
                     ('ops-2', 'editor', 'short'), ('ops-2', 'editor', 'x' * 257), ('../x', 'editor')):
            with self.assertRaises(ValueError, msg=str(args)):
                add_identity(self.path, *args)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.glob('*.tmp')), [])

    def test_an_untrustworthy_file_stops_the_gateway_instead_of_being_ignored(self):
        good = {'id': 'ops-1', 'role': 'editor', 'hash': hash_code('correct horse battery')}
        for content in ('', '{', '[]', '{"identities": []}', '{"identities": "x"}', json.dumps({'identities': [{**good, 'role': 'admin'}]}),
                        json.dumps({'identities': [{**good, 'hash': 'plain'}]}), json.dumps({'identities': [good, good]}),
                        json.dumps({'identities': [{**good, 'id': 'Bad Id'}]}), json.dumps({'identities': [{'id': 'ops-1'}]}),
                        json.dumps({'identities': [5]})):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(content, encoding='utf-8')
            with self.assertRaises(RuntimeError, msg=content[:40]):
                load_identities(self.path)
        with self.assertRaises(RuntimeError):
            load_identities(Path(self.temp.name) / 'missing.json')

    def test_identity_ids_cannot_contain_the_cookie_separator(self):
        self.assertIsNone(ID_PATTERN.match('a:b'))
        self.assertIsNotNone(ID_PATTERN.match('ops-1_a'))


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.identity_file = Path(self.temp.name) / 'identities.json'
        self.codes = {name: add_identity(self.identity_file, name, role) for name, role in
                      (('ops-1', 'editor'), ('ops-2', 'editor'), ('guest-1', 'viewer'))}
        self.db = Path(self.temp.name) / 'api' / 'energy.sqlite3'

    def boot(self, **options):
        """A fresh application and gateway on the same data directory: what a restart does."""
        app = create_app(self.db)
        app.state.energy.runner = lambda payload: good_packet()
        identities = options.pop('identities', load_identities(self.identity_file))
        return create_gateway(identities=identities, transport=httpx.ASGITransport(app=app), **options)

    def login(self, gateway, name, code=None):
        client = TestClient(gateway, base_url=BASE)
        response = client.post('/access/login', json={'identity': name, 'password': code or self.codes[name]})
        return client, response

    def post(self, client, path, body, **headers):
        return client.post(path, json=body, headers={**ORIGIN, **headers})

    def test_the_same_identity_reopens_its_records_after_a_restart(self):
        gateway = self.boot()
        client, response = self.login(gateway, 'ops-1')
        self.assertEqual((response.status_code, response.json()), (200, {'role': 'editor'}))
        client.get('/api/energy/status')
        plan = self.post(client, '/api/energy/plans', CASE).json()
        pid = plan['id']
        self.assertEqual(self.post(client, '/api/energy/selections', {'plan_id': pid, 'rationale': 'Chosen for the evening peak'}).status_code, 200)
        self.assertEqual(self.post(client, '/api/energy/reviews', {'plan_id': pid, 'status': 'reviewed', 'reviewer': 'Shift lead', 'note': 'Checked', 'checks': {'equipment': True, 'fuel': True, 'water': True}}).status_code, 200)
        evidence = {'plan_id': pid, 'item': 'fuel', 'status': 'confirmed', 'value': 2400, 'unit': 'L', 'observed_at': OBSERVED, 'supplied_by': 'Shift log 21', 'reference': 'Log 21'}
        self.assertEqual(self.post(client, '/api/energy/site-evidence', evidence).status_code, 200)
        self.assertEqual(self.post(client, '/api/energy/acceptances', {'plan_id': pid, 'item': 'input_availability', 'accepted_by': 'Shift lead', 'rationale': 'Reference case'}).status_code, 200)
        conversation = '11111111-1111-1111-1111-111111111111'
        asked = self.post(client, '/api/energy/assistant', {'plan_id': pid, 'question': 'When is the lowest charge?', 'conversation_id': conversation, 'language': 'en', 'use_llm': False})
        self.assertEqual(asked.status_code, 200, asked.text)
        before = client.get('/api/energy/plans/' + pid).json()
        # restart: new application, new gateway, new signing key; the old cookie no longer works
        restarted = self.boot()
        stale = TestClient(restarted, base_url=BASE, cookies=client.cookies)
        self.assertEqual(stale.get('/api/energy/plans/' + pid).status_code, 401)
        again, response = self.login(restarted, 'ops-1')
        self.assertEqual(response.status_code, 200)
        after = again.get('/api/energy/plans/' + pid)
        self.assertEqual(after.status_code, 200)
        after = after.json()
        for key in ('selection', 'reviews', 'review_evidence', 'review_acceptances', 'review_readiness', 'packet', 'input_hash'):
            self.assertEqual(after[key], before[key], key)
        self.assertEqual(after['selection']['rationale'], 'Chosen for the evening peak')
        history = again.get('/api/energy/assistant/' + pid, params={'conversation_id': conversation}).json()
        self.assertEqual([entry['question'] for entry in history], ['When is the lowest charge?'])
        report = again.get('/api/energy/plans/' + pid + '/report', params={'lang': 'en'})
        self.assertEqual(report.status_code, 200)
        for part in ('Chosen for the evening peak', 'Shift log 21', 'Reference case', 'Shift lead'):
            self.assertIn(part, report.text)

    def test_another_identity_keeps_the_existing_restrictions(self):
        gateway = self.boot()
        owner, _ = self.login(gateway, 'ops-1')
        owner.get('/api/energy/status')
        pid = self.post(owner, '/api/energy/plans', CASE).json()['id']
        for name in ('ops-2', 'guest-1'):
            other, response = self.login(gateway, name)
            self.assertEqual(response.status_code, 200)
            other.get('/api/energy/status')
            self.assertEqual(other.get('/api/energy/plans/' + pid).status_code, 404, name)
            self.assertEqual(other.get('/api/energy/plans/' + pid + '/report').status_code, 404, name)
        editor, _ = self.login(gateway, 'ops-2')
        evidence = {'plan_id': pid, 'item': 'fuel', 'status': 'confirmed', 'value': 1, 'unit': 'L', 'observed_at': OBSERVED, 'supplied_by': 'x', 'reference': 'y'}
        self.assertEqual(self.post(editor, '/api/energy/site-evidence', evidence).status_code, 404)
        self.assertEqual(self.post(editor, '/api/energy/selections', {'plan_id': pid, 'rationale': 'Not mine'}).status_code, 404)

    def test_a_viewer_identity_reads_its_own_records_but_cannot_write(self):
        gateway = self.boot()
        viewer, _ = self.login(gateway, 'guest-1')
        viewer.get('/api/energy/status')
        pid = self.post(viewer, '/api/energy/plans', CASE).json()['id']
        self.assertEqual(viewer.get('/api/energy/plans/' + pid).status_code, 200)
        self.assertEqual(self.post(viewer, '/api/energy/selections', {'plan_id': pid, 'rationale': 'No'}).status_code, 403)
        self.assertEqual(self.post(viewer, '/api/energy/acceptances', {'plan_id': pid, 'item': 'input_availability', 'accepted_by': 'a', 'rationale': 'b'}).status_code, 403)
        self.assertEqual(self.post(viewer, '/api/energy/site-evidence', {'plan_id': pid, 'item': 'equipment'}).status_code, 403)

    def test_records_belong_to_the_identity_not_to_the_session(self):
        gateway = self.boot()
        first, _ = self.login(gateway, 'ops-1')
        first.get('/api/energy/status')
        pid = self.post(first, '/api/energy/plans', CASE).json()['id']
        second, _ = self.login(gateway, 'ops-1')
        self.assertNotEqual(first.cookies.get('africast_session'), second.cookies.get('africast_session'))
        self.assertEqual(second.get('/api/energy/plans/' + pid).status_code, 200)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT actor FROM energy_plans WHERE id=?', (pid,)).fetchone()[0], 'gateway:user-ops-1')

    def test_wrong_codes_unknown_identities_and_malformed_logins_are_refused(self):
        gateway = self.boot()
        for body in ({'identity': 'ops-1', 'password': 'wrong'}, {'identity': 'ops-9', 'password': self.codes['ops-1']},
                     {'identity': 'ops-1', 'password': self.codes['ops-2']}, {'identity': 'ops-1'}, {'identity': 5, 'password': 'x'},
                     {'identity': ['ops-1'], 'password': 'x'}, {'identity': 'ops-1', 'password': 5}, {'identity': 'ops-1', 'password': ''}):
            client = TestClient(gateway, base_url=BASE)
            self.assertEqual(client.post('/access/login', json=body).status_code, 401, str(body))
            self.assertEqual(client.get('/api/energy/status').status_code, 401)

    def test_logout_ends_the_session_and_a_copied_cookie_stops_working(self):
        gateway = self.boot()
        client, _ = self.login(gateway, 'ops-1')
        copied = client.cookies.get('africast_session')
        self.assertEqual(client.get('/api/energy/status').status_code, 200)
        self.assertEqual(client.post('/access/logout', headers=ORIGIN, follow_redirects=False).status_code, 303)
        thief = TestClient(gateway, base_url=BASE, cookies={'africast_session': copied})
        self.assertEqual(thief.get('/api/energy/status').status_code, 401)

    def test_form_logins_work_with_and_without_an_identity(self):
        gateway = create_gateway(viewer_password='viewer-energy-long', editor_password='editor-energy-long', identities=load_identities(self.identity_file),
                                 transport=httpx.ASGITransport(app=create_app(self.db)))
        named = TestClient(gateway, base_url=BASE)
        response = named.post('/access/login', data={'role': 'viewer', 'identity': 'ops-1', 'password': self.codes['ops-1']}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(named.get('/access/status').json()['role'], 'editor')
        legacy = TestClient(gateway, base_url=BASE)
        response = legacy.post('/access/login', data={'role': 'editor', 'identity': '', 'password': 'editor-energy-long'}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(legacy.get('/access/status').json()['role'], 'editor')

    def test_role_passwords_keep_working_next_to_identities_and_stay_anonymous(self):
        app = create_app(self.db)
        app.state.energy.runner = lambda payload: good_packet()
        gateway = create_gateway(viewer_password='viewer-energy-long', editor_password='editor-energy-long', identities=load_identities(self.identity_file),
                                 transport=httpx.ASGITransport(app=app))
        client = TestClient(gateway, base_url=BASE)
        self.assertEqual(client.post('/access/login', json={'role': 'editor', 'password': 'editor-energy-long'}).status_code, 200)
        client.get('/api/energy/status')
        created = client.post('/api/energy/plans', json=CASE, headers=ORIGIN)
        self.assertEqual(created.status_code, 200, created.text)
        with closing(sqlite3.connect(self.db)) as db:
            actors = [row[0] for row in db.execute('SELECT actor FROM energy_plans')]
        self.assertEqual(len(actors), 1)
        self.assertRegex(actors[0], r'^gateway:[0-9a-f]{64}$')

    def test_without_role_passwords_only_identities_can_sign_in(self):
        gateway = self.boot()
        client = TestClient(gateway, base_url=BASE)
        for role in ('viewer', 'editor'):
            for password in ('', 'editor-energy-long', 'viewer-energy-long'):
                self.assertEqual(client.post('/access/login', json={'role': role, 'password': password}).status_code, 401)

    def test_a_cookie_of_a_removed_identity_stops_working(self):
        identities = load_identities(self.identity_file)
        gateway = self.boot(identities=identities)
        client, _ = self.login(gateway, 'ops-1')
        self.assertEqual(client.get('/access/status').json()['role'], 'editor')
        del identities['ops-1']
        self.assertIsNone(client.get('/access/status').json()['role'])

    def test_configuration_rules(self):
        identities = load_identities(self.identity_file)
        create_gateway(identities=identities)
        for options in (dict(identities=identities, viewer_password='short'), dict(identities=identities, editor_password='x' * 15),
                        dict(identities=identities, viewer_password='same-long-code-1234', editor_password='same-long-code-1234')):
            with self.assertRaises(RuntimeError, msg=str(options)):
                create_gateway(**options)
        for options in (dict(identities={}), dict(identities={}, viewer_password='viewer-energy-long'),
                        dict(identities={}, viewer_password='same-long-code-1234', editor_password='same-long-code-1234')):
            with self.assertRaises(RuntimeError, msg=str(options)):
                create_gateway(**options)

    def test_the_identity_file_can_be_configured_through_the_environment(self):
        with mock.patch.dict(os.environ, {'AFRICAST_IDENTITIES_FILE': str(self.identity_file)}, clear=False):
            gateway = create_gateway(transport=httpx.ASGITransport(app=create_app(self.db)))
            client, response = self.login(gateway, 'ops-1')
            self.assertEqual(response.status_code, 200)
        with mock.patch.dict(os.environ, {'AFRICAST_IDENTITIES_FILE': str(Path(self.temp.name) / 'absent.json')}, clear=False):
            with self.assertRaises(RuntimeError):
                create_gateway()

    def test_role_code_sessions_and_loopback_sessions_do_not_keep_an_owner(self):
        def stubbed():
            app = create_app(self.db)
            app.state.energy.runner = lambda payload: good_packet()
            return app
        app = stubbed()
        gateway = create_gateway(viewer_password='viewer-energy-long', editor_password='editor-energy-long', transport=httpx.ASGITransport(app=app))
        first = TestClient(gateway, base_url=BASE)
        first.post('/access/login', json={'role': 'editor', 'password': 'editor-energy-long'})
        first.get('/api/energy/status')
        pid = first.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()['id']
        second = TestClient(gateway, base_url=BASE)
        second.post('/access/login', json={'role': 'editor', 'password': 'editor-energy-long'})
        self.assertEqual(second.get('/api/energy/plans/' + pid).status_code, 404)
        loopback = TestClient(stubbed())
        loopback.get('/api/energy/status')
        local = loopback.post('/api/energy/plans', json=CASE, headers={'Origin': 'http://testserver'}).json()['id']
        restarted = TestClient(stubbed())
        restarted.get('/api/energy/status')
        self.assertEqual(restarted.get('/api/energy/plans/' + local).status_code, 404)

    def test_the_login_page_offers_the_identity_field(self):
        page = TestClient(self.boot(), base_url=BASE).get('/')
        self.assertIn('name="identity"', page.text)


if __name__ == '__main__':
    unittest.main()
