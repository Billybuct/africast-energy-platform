"""Files attached to site evidence: validation, storage, access, download headers, gateway limits and recovery."""
import base64
import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from server.access import create_gateway
from server.backup import backup_data, restore_data
from server.energy import EnergyService
from server.energy_attachments import MAX_BYTES, clean_attachment, clean_name, disposition
from server.energy_report import render_report
from server.main import create_app
from test_energy_review import good_packet

ORIGIN = {'Origin': 'http://testserver'}
CASE = {'case_id': 'amitie_07_04'}
PDF = b'%PDF-1.4\n%test document\n'
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 20
JPG = b'\xff\xd8\xff\xe0' + b'\x00' * 20
OBSERVED = '2026-07-04T08:00:00+04:00'


def evidence(item='fuel'):
    return dict(item=item, status='confirmed', value=2400.0, unit='L', observed_at=OBSERVED, supplied_by='Shift log 21', reference='Log 21', note=None)


class ValidationTests(unittest.TestCase):
    def test_a_file_name_is_reduced_to_a_safe_base_name(self):
        cases = {'report.pdf': 'report.pdf', '../../etc/passwd.txt': 'passwd.txt', 'C:\\Users\\x\\gauge.png': 'gauge.png', 'a<b>c:d|e?.txt': 'a_b_c_d_e_.txt',
                 'line\nbreak\x00.csv': 'line_break_.csv', ' spaced name .pdf ': 'spaced name .pdf', 'Müller-Tankanzeige.jpg': 'Müller-Tankanzeige.jpg'}
        for raw, expected in cases.items():
            self.assertEqual(clean_name(raw), expected, repr(raw))
        for bad in ('', '   ', '.', '..', '.hidden', '/', 'x' * 121, None, 5, ['a']):
            with self.assertRaises(ValueError, msg=repr(bad)):
                clean_name(bad)

    def test_each_allowed_type_needs_content_that_matches_it(self):
        for name, data, kind in (('a.pdf', PDF, 'application/pdf'), ('a.PNG', PNG, 'image/png'), ('a.jpg', JPG, 'image/jpeg'), ('a.jpeg', JPG, 'image/jpeg'),
                                 ('a.txt', 'Tank reading 2400 L ✓'.encode(), 'text/plain'), ('a.csv', b'time,litres\n08:00,2400\n', 'text/csv')):
            meta = clean_attachment(name, None, data)
            self.assertEqual((meta['content_type'], meta['size'], meta['sha256']), (kind, len(data), hashlib.sha256(data).hexdigest()), name)
        for name, data in (('a.pdf', PNG), ('a.png', PDF), ('a.jpg', PNG), ('a.pdf', b'MZ\x90\x00'), ('a.png', b'')):
            with self.assertRaises(ValueError, msg=name):
                clean_attachment(name, None, data)

    def test_other_types_and_hidden_executables_are_refused(self):
        for name in ('run.exe', 'page.html', 'script.js', 'x.svg', 'x.pdf.exe', 'noextension', 'x.zip', 'x.docx', 'x.'):
            with self.assertRaises(ValueError, msg=name):
                clean_attachment(name, None, PDF)

    def test_a_claimed_content_type_must_agree(self):
        clean_attachment('a.pdf', 'application/pdf', PDF)
        clean_attachment('a.pdf', 'Application/PDF; charset=binary', PDF)
        for claimed in ('text/html', 'image/png', 'application/octet-stream'):
            with self.assertRaises(ValueError, msg=claimed):
                clean_attachment('a.pdf', claimed, PDF)

    def test_size_and_text_rules(self):
        clean_attachment('a.txt', None, b'x' * MAX_BYTES)
        with self.assertRaises(ValueError):
            clean_attachment('a.txt', None, b'x' * (MAX_BYTES + 1))
        with self.assertRaises(ValueError):
            clean_attachment('a.txt', None, b'')
        with self.assertRaises(ValueError):
            clean_attachment('a.txt', None, b'\xff\xfe\x00bad')
        with self.assertRaisesRegex(ValueError, 'UTF-8'):
            clean_attachment('a.txt', None, b'\xff\xfe not text')
        with self.assertRaises(ValueError):
            clean_attachment('a.csv', None, b'a,b\x00c')
        with self.assertRaises(ValueError):
            clean_attachment('a.txt', None, 'text')

    def test_the_download_header_is_always_an_attachment_with_a_safe_name(self):
        for name in ('plain.pdf', 'Müller Tank.pdf', 'we"ird;name.txt', 'x\r\nSet-Cookie: a=b.txt'):
            value = disposition(clean_name(name) if '\n' not in name else 'x__Set-Cookie_ a=b.txt')
            self.assertTrue(value.startswith('attachment; filename="'), value)
            self.assertNotIn('\n', value)
            self.assertNotIn('\r', value)
        self.assertIn("filename*=UTF-8''M%C3%BCller%20Tank.pdf", disposition('Müller Tank.pdf'))
        self.assertIn('filename="M_ller_Tank.pdf"', disposition('Müller Tank.pdf'))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'data' / 'energy.sqlite3'
        self.service = EnergyService(self.db, runner=lambda payload: copy.deepcopy(good_packet()))
        self.plan = self.service.calculate('alice', CASE)
        self.pid = self.plan['id']
        self.evidence = self.service.record_evidence('alice', self.pid, **evidence())

    def attach(self, name='gauge.png', data=PNG, actor='alice', evidence_id=...):
        return self.service.add_attachment(actor, self.pid, self.evidence['evidence_id'] if evidence_id is ... else evidence_id, name, None, data)

    def test_an_attachment_is_stored_listed_with_the_plan_and_returned_byte_for_byte(self):
        meta = self.attach()
        self.assertEqual((meta['name'], meta['content_type'], meta['size'], meta['evidence_id']), ('gauge.png', 'image/png', len(PNG), self.evidence['evidence_id']))
        record = self.service.get_plan('alice', self.pid)
        self.assertEqual([a['attachment_id'] for a in record['review_attachments']], [meta['attachment_id']])
        self.assertEqual(record['review_attachments'][0]['sha256'], hashlib.sha256(PNG).hexdigest())
        self.assertNotIn('data', record['review_attachments'][0])
        self.assertEqual([a['name'] for a in record['review_evidence'][0]['attachments']], ['gauge.png'])
        found, data = self.service.get_attachment('alice', meta['attachment_id'])
        self.assertEqual((data, found['sha256'], found['plan_id']), (PNG, meta['sha256'], self.pid))

    def test_an_attachment_never_changes_the_state_of_the_item(self):
        before = {i['id']: (i['state'], i['values']) for i in self.service.get_plan('alice', self.pid)['review_items']}
        self.attach()
        after = {i['id']: (i['state'], i['values']) for i in self.service.get_plan('alice', self.pid)['review_items']}
        self.assertEqual(before, after)

    def test_only_the_owner_reads_or_adds_files_and_the_evidence_must_exist(self):
        meta = self.attach()
        with self.assertRaises(KeyError):
            self.service.get_attachment('bob', meta['attachment_id'])
        with self.assertRaises(KeyError):
            self.attach(actor='bob')
        with self.assertRaises(KeyError):
            self.service.get_attachment('alice', 999)
        for bad in (999, 0, -1, None):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.attach(evidence_id=bad)

    def test_evidence_of_another_plan_cannot_carry_the_file(self):
        other = self.service.calculate('alice', CASE)
        with self.assertRaises(ValueError):
            self.service.add_attachment('alice', other['id'], self.evidence['evidence_id'], 'a.png', None, PNG)

    def test_invalid_files_store_nothing(self):
        for name, data in (('a.exe', PDF), ('a.pdf', PNG), ('a.txt', b'')):
            with self.assertRaises(ValueError):
                self.attach(name, data)
        self.assertEqual(self.service.get_plan('alice', self.pid)['review_attachments'], [])

    def test_a_plan_holds_at_most_twenty_files(self):
        for index in range(20):
            self.attach(f'f{index}.txt', b'x')
        with self.assertRaisesRegex(ValueError, 'at most 20 files'):
            self.attach('f20.txt', b'x')
        self.assertEqual(len(self.service.get_plan('alice', self.pid)['review_attachments']), 20)

    def test_a_plan_holds_at_most_twenty_megabytes(self):
        for index in range(4):
            self.attach(f'big{index}.txt', b'x' * MAX_BYTES)
        with self.assertRaisesRegex(ValueError, '20 MB'):
            self.attach('one-more.txt', b'x')

    def test_files_survive_a_restart_and_a_verified_backup_restore(self):
        meta = self.attach()
        restarted = EnergyService(self.db, runner=lambda p: None)
        self.assertEqual(restarted.get_attachment('alice', meta['attachment_id'])[1], PNG)
        backup_data(self.db.parent, Path(self.temp.name) / 'backup')
        restore_data(Path(self.temp.name) / 'backup', Path(self.temp.name) / 'restored')
        restored = EnergyService(Path(self.temp.name) / 'restored' / 'energy.sqlite3', runner=lambda p: None)
        self.assertEqual(restored.get_attachment('alice', meta['attachment_id'])[1], PNG)
        with self.assertRaises(KeyError):
            restored.get_attachment('bob', meta['attachment_id'])

    def test_a_database_without_the_table_is_upgraded_in_place(self):
        old = Path(self.temp.name) / 'old.sqlite3'
        with closing(sqlite3.connect(old)) as db:
            db.execute('CREATE TABLE energy_plans(id TEXT PRIMARY KEY, actor TEXT NOT NULL, input_hash TEXT NOT NULL, packet TEXT NOT NULL, created_at TEXT NOT NULL)')
            db.execute('INSERT INTO energy_plans VALUES (?,?,?,?,?)', ('p' * 36, 'alice', 'h', json.dumps(good_packet()), '2026-07-03T00:00:00+00:00'))
            db.commit()
        record = EnergyService(old, runner=lambda p: None).get_plan('alice', 'p' * 36)
        self.assertEqual((record['review_attachments'], record['review_evidence']), ([], []))

    def test_attachments_are_not_part_of_the_numerical_snapshot(self):
        self.attach()
        with closing(sqlite3.connect(self.db)) as db:
            stored = db.execute('SELECT packet FROM energy_plans WHERE id=?', (self.pid,)).fetchone()[0]
        self.assertNotIn('gauge.png', stored)
        self.assertEqual(json.loads(stored), good_packet())


class ReportAndGraphTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = EnergyService(Path(self.temp.name) / 'data' / 'energy.sqlite3', runner=lambda payload: copy.deepcopy(good_packet()))
        self.pid = self.service.calculate('alice', CASE)['id']
        self.evidence = self.service.record_evidence('alice', self.pid, **evidence())

    def test_the_report_lists_each_file_with_its_item_link_size_and_hash_in_both_languages(self):
        meta = self.service.add_attachment('alice', self.pid, self.evidence['evidence_id'], '<img src=x>.txt', None, b'tank 2400')
        record = self.service.get_plan('alice', self.pid)
        for lang, parts in (('en', ['Attached files', 'Fuel stock', f'href="/api/energy/attachments/{meta["attachment_id"]}"', '_img src=x_.txt', '9 B', 'SHA256 ' + meta['sha256'][:16], 'Files download only after sign-in']),
                            ('zh', ['附件', '燃油储量', '附件须登录后下载'])):
            html = render_report(record, lang)
            for part in parts:
                self.assertIn(part, html, (lang, part))
            self.assertNotIn('<img src=x>', html)

    def test_a_report_without_files_has_no_file_section(self):
        self.assertNotIn('Attached files', render_report(self.service.get_plan('alice', self.pid), 'en'))

    def test_a_file_is_an_entity_that_supports_its_evidence_in_the_knowledge_graph(self):
        meta = self.service.add_attachment('alice', self.pid, self.evidence['evidence_id'], 'gauge.png', None, PNG)
        found = self.service.knowledge.graph(plan=self.service.get_plan('alice', self.pid), depth=3)
        entities = {e['id']: e for e in found['entities']}
        entity = entities[f'attachment:{self.pid}:{meta["attachment_id"]}']
        self.assertEqual((entity['type'], entity['attributes']['sha256'], entity['attributes']['size'], entity['attributes']['name']), ('attachment', meta['sha256'], len(PNG), 'gauge.png'))
        relations = {(r['subject'], r['predicate'], r['object'], r['kind']) for r in found['relations']}
        self.assertIn((entity['id'], 'supports', f'evidence:{self.pid}:{self.evidence["evidence_id"]}', 'observation'), relations)
        self.assertNotIn('data', entity['attributes'])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        self.app.state.energy.runner = lambda payload: copy.deepcopy(good_packet())
        self.client = TestClient(self.app)
        self.client.get('/api/energy/status')
        self.plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()
        self.evidence = self.client.post('/api/energy/site-evidence', json={**evidence(), 'plan_id': self.plan['id']}, headers=ORIGIN).json()

    def body(self, data=PNG, **overrides):
        return {'plan_id': self.plan['id'], 'evidence_id': self.evidence['evidence_id'], 'name': 'gauge.png', 'content_type': 'image/png',
                'data_base64': base64.b64encode(data).decode(), **overrides}

    def upload(self, **kwargs):
        return self.client.post('/api/energy/attachments', json=self.body(**kwargs), headers=ORIGIN)

    def test_upload_download_and_the_plan_record(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200, response.text)
        meta = response.json()
        self.assertEqual((meta['name'], meta['size'], meta['sha256']), ('gauge.png', len(PNG), hashlib.sha256(PNG).hexdigest()))
        fetched = self.client.get(f'/api/energy/attachments/{meta["attachment_id"]}')
        self.assertEqual((fetched.status_code, fetched.content), (200, PNG))
        self.assertEqual(fetched.headers['content-type'], 'image/png')
        self.assertTrue(fetched.headers['content-disposition'].startswith('attachment; filename="gauge.png"'))
        self.assertEqual((fetched.headers['x-content-type-options'], fetched.headers['cache-control']), ('nosniff', 'private, no-store'))
        self.assertIn('sandbox', fetched.headers['content-security-policy'])
        self.assertEqual(fetched.headers['x-attachment-sha256'], meta['sha256'])
        plan = self.client.get('/api/energy/plans/' + self.plan['id']).json()
        self.assertEqual(plan['review_evidence'][0]['attachments'][0]['attachment_id'], meta['attachment_id'])

    def test_a_script_named_as_a_document_is_never_served_as_html(self):
        meta = self.client.post('/api/energy/attachments', json=self.body(b'<html><script>alert(1)</script></html>', name='note.txt', content_type='text/plain'), headers=ORIGIN).json()
        fetched = self.client.get(f'/api/energy/attachments/{meta["attachment_id"]}')
        self.assertEqual(fetched.headers['content-type'].split(';')[0], 'text/plain')
        self.assertIn('attachment', fetched.headers['content-disposition'])
        self.assertEqual(self.upload(name='page.html', content_type='text/html').status_code, 422)

    def test_invalid_uploads_are_refused_with_a_reason(self):
        cases = [(dict(data_base64='***not base64***'), 'base64'), (dict(name='x.exe'), 'Allowed file types'), (dict(content_type='text/html'), 'content type'),
                 (dict(data=PDF), 'does not match'), (dict(name='../../x.png'), None), (dict(evidence_id=999), 'Unknown evidence'), (dict(evidence_id=0), None),
                 (dict(extra=1), None), (dict(plan_id='x'), None), (dict(data_base64=''), None)]
        for overrides, reason in cases:
            response = self.upload(**overrides)
            if overrides == dict(name='../../x.png'):
                self.assertEqual(response.status_code, 200, 'a path in the name is reduced to its base name')
                self.assertEqual(response.json()['name'], 'x.png')
                continue
            self.assertEqual(response.status_code, 422, (overrides, response.text))
            if reason:
                self.assertIn(reason, response.text)

    def test_base64_with_stray_characters_is_refused_instead_of_silently_repaired(self):
        good = base64.b64encode(PDF).decode()
        for bad in (good[:6] + '*' + good[6:], good[:6] + '\n' + good[6:], good + '!'):
            response = self.upload(data_base64=bad, name='a.pdf', content_type='application/pdf')
            self.assertEqual(response.status_code, 422, bad)
            self.assertIn('base64', response.text)
        self.assertEqual(self.upload(data_base64=good, name='a.pdf', content_type='application/pdf').status_code, 200)

    def test_a_file_over_five_megabytes_is_refused(self):
        response = self.client.post('/api/energy/attachments', json=self.body(b'x' * (MAX_BYTES + 1), name='big.txt', content_type='text/plain'), headers=ORIGIN)
        self.assertEqual(response.status_code, 422)
        self.assertIn('larger than 5 MB', response.text)
        ok = self.client.post('/api/energy/attachments', json=self.body(b'x' * MAX_BYTES, name='edge.txt', content_type='text/plain'), headers=ORIGIN)
        self.assertEqual(ok.status_code, 200)

    def test_origin_role_and_owner_are_enforced(self):
        self.assertEqual(self.client.post('/api/energy/attachments', json=self.body()).status_code, 403)
        viewer = {**ORIGIN, 'x-afri-gateway-role': 'viewer', 'x-afri-request-actor': 'v', 'x-afri-public-origin': 'http://testserver'}
        self.assertEqual(self.client.post('/api/energy/attachments', json=self.body(), headers=viewer).status_code, 403)
        meta = self.upload().json()
        other = TestClient(self.app)
        other.get('/api/energy/status')
        self.assertEqual(other.get(f'/api/energy/attachments/{meta["attachment_id"]}').status_code, 404)
        self.assertEqual(other.post('/api/energy/attachments', json=self.body(), headers=ORIGIN).status_code, 404)
        self.assertEqual(TestClient(self.app).get(f'/api/energy/attachments/{meta["attachment_id"]}').status_code, 401)
        self.assertEqual(self.client.get('/api/energy/attachments/99999').status_code, 404)
        self.assertEqual(self.client.get('/api/energy/attachments/abc').status_code, 422)

    def test_the_same_idempotency_key_stores_one_file(self):
        headers = {**ORIGIN, 'Idempotency-Key': 'attachment-key-0001'}
        first = self.client.post('/api/energy/attachments', json=self.body(), headers=headers)
        second = self.client.post('/api/energy/attachments', json=self.body(), headers=headers)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.json()['attachment_id'], second.json()['attachment_id'])
        self.assertEqual(len(self.client.get('/api/energy/plans/' + self.plan['id']).json()['review_attachments']), 1)


class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        self.app.state.energy.runner = lambda payload: copy.deepcopy(good_packet())
        gateway = create_gateway(viewer_password='viewer-energy-long', editor_password='editor-energy-long', transport=httpx.ASGITransport(app=self.app))
        self.client = TestClient(gateway, base_url='https://example.test')
        self.client.post('/access/login', json={'role': 'editor', 'password': 'editor-energy-long'})
        self.client.get('/api/energy/status')
        self.headers = {'Origin': 'https://example.test'}
        self.plan = self.client.post('/api/energy/plans', json=CASE, headers=self.headers).json()
        self.evidence = self.client.post('/api/energy/site-evidence', json={**evidence(), 'plan_id': self.plan['id']}, headers=self.headers).json()

    def payload(self, size):
        return {'plan_id': self.plan['id'], 'evidence_id': self.evidence['evidence_id'], 'name': 'big.txt', 'data_base64': base64.b64encode(b'x' * size).decode()}

    def test_a_file_passes_the_gateway_while_other_requests_keep_the_small_limit(self):
        response = self.client.post('/api/energy/attachments', json=self.payload(1_000_000), headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text[:200])
        meta = response.json()
        self.assertEqual(self.client.get(f'/api/energy/attachments/{meta["attachment_id"]}').content, b'x' * 1_000_000)
        too_big = self.client.post('/api/energy/acceptances', json={'plan_id': self.plan['id'], 'item': 'input_availability', 'accepted_by': 'e', 'rationale': 'r' * 70000}, headers=self.headers)
        self.assertEqual(too_big.status_code, 413)
        small = self.client.post('/api/energy/acceptances', json={'plan_id': self.plan['id'], 'item': 'input_availability', 'accepted_by': 'e', 'rationale': 'ok'}, headers=self.headers)
        self.assertEqual(small.status_code, 200)

    def test_an_upload_larger_than_the_attachment_limit_is_refused_by_the_gateway(self):
        response = self.client.post('/api/energy/attachments', content=b'{"x":"' + b'a' * (7 * 1024 * 1024 + 10) + b'"}',
                                    headers={**self.headers, 'Content-Type': 'application/json'})
        self.assertEqual(response.status_code, 413)

    def test_a_viewer_cannot_upload_through_the_gateway(self):
        viewer = TestClient(self.client.app, base_url='https://example.test')
        viewer.post('/access/login', json={'role': 'viewer', 'password': 'viewer-energy-long'})
        self.assertEqual(viewer.post('/api/energy/attachments', json=self.payload(10), headers=self.headers).status_code, 403)


if __name__ == '__main__':
    unittest.main()
