import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path
import sqlite3
from contextlib import closing
import os
import httpx
from fastapi.testclient import TestClient


class PersonalModelsTests(unittest.TestCase):
    def test_gateway_personal_sessions_logout_and_anonymous_denial(self):
        from server.main import create_app
        from server.access import create_gateway
        with tempfile.TemporaryDirectory() as temp:
            origin = create_app(Path(temp) / 'tasks.db', Path(temp) / 'cache.json')
            gateway = create_gateway(viewer_password='viewer-long-password', editor_password='editor-long-password', transport=httpx.ASGITransport(app=origin))
            alice, bob = TestClient(gateway, base_url='https://example.test'), TestClient(gateway, base_url='https://example.test')
            headers = {'Origin': 'https://example.test'}
            self.assertEqual(alice.get('/api/model-settings').status_code, 401)
            for client in [alice, bob]:
                client.post('/access/login', json={'role': 'viewer', 'password': 'viewer-long-password'})
            cookie = alice.cookies.get('africast_session')
            with patch('server.personal_models.requests.get') as get:
                get.return_value.json.return_value = {'data': [{'id': 'deepseek-flash'}]}
                self.assertEqual(alice.post('/api/model-settings', json={'api_key': 'secret-alice'}, headers=headers).status_code, 200)
                self.assertEqual(bob.post('/api/model-settings', json={'api_key': 'secret-bob'}, headers=headers).status_code, 200)
            self.assertEqual(len(origin.state.personal_models._entries), 2)
            self.assertEqual(alice.post('/access/logout', headers=headers, follow_redirects=False).status_code, 303)
            self.assertEqual(len(origin.state.personal_models._entries), 1)
            self.assertTrue(bob.get('/api/model-settings').json()['configured'])
            alice.cookies.set('africast_session', cookie)
            self.assertEqual(alice.get('/api/model-settings').status_code, 401)

    def test_http_sessions_no_receipts_or_key_echo_and_clear(self):
        from server.main import create_app
        with tempfile.TemporaryDirectory() as temp:
            app = create_app(Path(temp) / 'tasks.db', Path(temp) / 'cache.json')
            alice, bob = TestClient(app), TestClient(app)
            headers = {'Origin': 'http://testserver', 'Idempotency-Key': 'private-key-test'}
            with patch('server.personal_models.requests.get') as get:
                get.return_value.json.return_value = {'data': [{'id': 'deepseek-flash'}]}
                saved = alice.post('/api/model-settings', json={'api_key': 'secret-alice'}, headers=headers)
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertNotIn('secret-alice', saved.text)
                self.assertTrue(alice.get('/api/model-settings').json()['configured'])
                self.assertFalse(bob.get('/api/model-settings').json()['configured'])
                self.assertEqual(alice.post('/api/model-settings', json={'api_key': 'secret'}, headers={'Origin': 'https://evil.test'}).status_code, 403)
                get.side_effect = RuntimeError('Provider echoed secret-alice')
                failed = alice.post('/api/model-settings', json={'api_key': 'secret-alice'}, headers=headers)
                self.assertNotIn('secret-alice', failed.text)
                alice.delete('/api/model-settings', headers=headers)
                self.assertFalse(alice.get('/api/model-settings').json()['configured'])
            with closing(sqlite3.connect(Path(temp) / 'request_receipts.sqlite3')) as db:
                self.assertEqual(db.execute('select count(*) from request_receipts').fetchone()[0], 0)

    def test_vault_isolation_expiry_and_delete(self):
        from server.personal_models import PersonalModels
        now = [100]
        vault = PersonalModels(clock=lambda: now[0])
        vault.configure('alice', 'secret-alice', 'deepseek-flash', ['deepseek-flash'])
        vault.configure('bob', 'secret-bob', 'deepseek-v4-pro', ['deepseek-v4-pro'])
        self.assertEqual(vault.credentials('alice'), ('secret-alice', 'deepseek-flash'))
        self.assertNotIn('secret', str(vault.status('alice')))
        vault.delete('alice')
        self.assertIsNone(vault.credentials('alice')[0])
        self.assertEqual(vault.credentials('bob')[0], 'secret-bob')
        now[0] += 28801
        self.assertFalse(vault.status('bob')['configured'])

    def test_provider_uses_fixed_url_exact_credentials_and_tool_probe(self):
        from server.personal_models import PersonalModels
        vault = PersonalModels()
        with patch('server.personal_models.requests.get') as get, patch('server.personal_models.requests.post') as post:
            get.return_value.json.return_value = {'data': [{'id': 'deepseek-flash'}, {'id': 'deepseek-v4-pro'}]}
            self.assertEqual(vault.models('unique-secret'), ['deepseek-flash', 'deepseek-v4-pro'])
            vault.configure('a', 'unique-secret', 'deepseek-v4-pro', ['deepseek-v4-pro'])
            post.return_value.json.return_value = {'choices': [{'message': {'tool_calls': [{'function': {'name': 'connection_check', 'arguments': '{"ok":true}'}}]}}]}
            self.assertTrue(vault.test('a')['tested'])
            self.assertEqual(get.call_args.args[0], 'https://api.deepseek.com/models')
            self.assertEqual(post.call_args.kwargs['json']['model'], 'deepseek-v4-pro')
            self.assertEqual(post.call_args.kwargs['headers']['Authorization'], 'Bearer unique-secret')
