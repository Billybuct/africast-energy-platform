"""Integration of the Fengyun research-package registry and plan trace into the product layers: gate report, review item, source usage and knowledge graph."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from server.fengyun import FengyunStore, REGISTRY_PROCESSOR, REGISTRY_SCHEMA, TARGET, canonical_digest, source_usage
from server.energy_review import automatic_items
from server.knowledge import KnowledgeBase
from server.knowledge_plan import plan_layer
from test_energy_review import SPEC, good_packet
from test_fengyun_gate import FIRST, SECOND

APP = Path(__file__).resolve().parents[1]
RESEARCH = APP / 'research' / 'energy-model'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_registry(root, tamper=None):
    """A synthetic registry whose referenced files exist under the data root; returns (path, content)."""
    raw = Path(root) / 'raw'
    raw.mkdir(parents=True, exist_ok=True)
    (Path(root) / 'lut').mkdir(exist_ok=True)
    (Path(root) / 'processed').mkdir(exist_ok=True)
    samples = []
    for number, name in enumerate((FIRST, SECOND)):
        data = f'synthetic sample {number}'.encode()
        (raw / name).write_bytes(data)
        samples.append({'filename': name, 'relative_path': f'raw/{name}', 'sha256': digest(data), 'observation_start_utc': f'2026-07-04T06:{number * 15:02d}:00Z',
                        'observation_end_utc': f'2026-07-04T06:{number * 15 + 14:02d}:59Z', 'created_utc': '2026-07-04T06:30:00Z',
                        'available_time_assumed': '2026-07-04T07:00:00Z', 'ssi_w_m2': 700.0 + number, 'dqf': 0, 'quality_status': 'good'})
    lut = b'synthetic lookup table'
    (Path(root) / 'lut' / 'lut.dat').write_bytes(lut)
    content = {'processor_version': REGISTRY_PROCESSOR, 'variable': 'SSI', 'units': 'W/m2', 'station': {'latitude': TARGET['latitude'], 'longitude': TARGET['longitude']},
               'lut': {'relative_path': 'lut/lut.dat', 'sha256': digest(lut)}, 'samples': samples,
               'pixel': {'row_zero_based': 10, 'column_zero_based': 20, 'latitude': -4.32, 'longitude': 55.7, 'station_distance_km': 1.5},
               'availability_basis': 'product creation plus 30 minutes', 'availability_delay_minutes': 30}
    if tamper:
        tamper(content)
    path = Path(root) / 'processed' / 'forecast_registry.json'
    path.write_text(json.dumps({'schema': REGISTRY_SCHEMA, 'sha256': canonical_digest(content), 'content': content}, sort_keys=True), encoding='utf-8')
    return path, content


def trace(used=True, **extra):
    base = {'used': used, 'experimental': True, 'recipe_version': 'fy-clear-blend-v1', 'registry_sha256': 'b' * 64, 'availability_basis': 'product creation plus 30 minutes',
            'latest_age_hours': 1.5, 'clear_sky_index': 0.8,
            'used_samples': [{'filename': FIRST, 'sha256': 'c' * 64, 'observation_start_utc': '2026-07-04T06:00:00Z', 'observation_end_utc': '2026-07-04T06:14:59Z',
                              'available_time_assumed': '2026-07-04T07:00:00Z', 'ssi_w_m2': 700.0, 'dqf': 0}]}
    if not used:
        base.update(used_samples=[], fallback_reason='night_origin')
    base.update(extra)
    return base


def packet_with(fy):
    snapshot = good_packet()
    snapshot['source']['fengyun'] = fy
    snapshot['source']['fengyun_used'] = bool(fy and fy.get('used'))
    return snapshot


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'data'
        self.store = FengyunStore(Path(self.tmp.name) / 'fengyun.sqlite3', self.root)

    def test_absent_registry_changes_nothing(self):
        self.assertEqual(self.store.registry(), (None, None))
        self.assertIsNone(self.store.registry_summary())
        self.assertIsNone(self.store.registry_stamp())
        self.assertEqual(self.store.report()['state'], 'pending_samples')

    def test_valid_registry_is_reported_without_a_pass_mark(self):
        write_registry(self.root)
        summary, why = self.store.registry()
        self.assertIsNone(why)
        self.assertEqual(len(summary['samples']), 2)
        report = self.store.report()
        self.assertEqual((report['state'], report['source']), ('reported', 'registry'))
        self.assertEqual(len(report['results']), 2)
        self.assertTrue(report['provisional_geometry'])
        self.assertTrue(all(row['field_valid'] is None for row in report['results']))
        self.assertTrue(all('assumed' in row['availability_basis'] for row in report['time_alignment']['files']))
        self.assertNotIn('verified', report['state'])

    def test_every_tamper_is_refused(self):
        def edit_sample(content):
            content['samples'][0]['ssi_w_m2'] = 1.0
        write_registry(self.root)
        path = self.root / 'processed' / 'forecast_registry.json'
        envelope = json.loads(path.read_text(encoding='utf-8'))
        cases = {}
        changed = copy.deepcopy(envelope)
        changed['content']['samples'][0]['ssi_w_m2'] = 1.0
        cases['content changed, hash kept'] = changed
        changed = copy.deepcopy(envelope)
        changed['schema'] = 'other'
        cases['schema'] = changed
        for label, mutate in (('processor', lambda c: c.update(processor_version='x')), ('unit', lambda c: c.update(units='kW/m2')), ('variable', lambda c: c.update(variable='T')),
                              ('station', lambda c: c['station'].update(latitude=1.0)), ('no samples', lambda c: c.update(samples=[])),
                              ('lut hash', lambda c: c['lut'].update(sha256='0' * 64)), ('sample hash', lambda c: c['samples'][0].update(sha256='0' * 64)),
                              ('sample outside root', lambda c: c['samples'][0].update(relative_path='../x')), ('pixel', lambda c: c['pixel'].pop('row_zero_based'))):
            changed = copy.deepcopy(envelope)
            mutate(changed['content'])
            changed['sha256'] = canonical_digest(changed['content'])
            cases[label] = changed
        for label, document in cases.items():
            path.write_text(json.dumps(document), encoding='utf-8')
            summary, why = self.store.registry()
            self.assertIsNone(summary, label)
            self.assertTrue(why, label)
            self.assertEqual(self.store.report()['state'], 'failed', label)

    def test_a_sample_changed_after_ingest_is_refused(self):
        write_registry(self.root)
        self.assertIsNotNone(self.store.registry()[0])
        (self.root / 'raw' / FIRST).write_bytes(b'tampered')
        summary, why = self.store.registry()
        self.assertIsNone(summary)
        self.assertIn('differs', why)

    def test_oversized_or_unreadable_registry_is_refused(self):
        write_registry(self.root)
        path = self.root / 'processed' / 'forecast_registry.json'
        path.write_text('not json', encoding='utf-8')
        self.assertTrue(self.store.registry()[1])
        path.write_bytes(b' ' * (10 * 1024 * 1024 + 1))
        self.assertIn('size', self.store.registry()[1])


class PlanLayerTests(unittest.TestCase):
    def test_plans_without_a_trace_have_no_fengyun_review_item(self):
        ids = [item['id'] for item in automatic_items(good_packet(), SPEC)]
        self.assertNotIn('fengyun_inputs', ids)

    def test_used_trace_is_unverified_experimental(self):
        item = {i['id']: i for i in automatic_items(packet_with(trace()), SPEC)}['fengyun_inputs']
        self.assertEqual(item['state'], 'unverified')
        self.assertEqual(item['values']['reason'], 'experimental_assumed_availability')
        self.assertEqual(item['values']['used_samples'], [FIRST])

    def test_fallback_trace_is_a_limitation_with_its_reason(self):
        item = {i['id']: i for i in automatic_items(packet_with(trace(False)), SPEC)}['fengyun_inputs']
        self.assertEqual(item['state'], 'limitation')
        self.assertEqual(item['values']['fallback_reason'], 'night_origin')

    def test_a_trace_that_claims_use_without_the_flag_is_not_counted_as_used(self):
        snapshot = packet_with(trace())
        snapshot['source']['fengyun_used'] = False
        item = {i['id']: i for i in automatic_items(snapshot, SPEC)}['fengyun_inputs']
        self.assertEqual(item['state'], 'limitation')

    def test_source_usage_states(self):
        def row(snapshot, state='pending'):
            return [r for r in source_usage(snapshot, state) if r['source'] == 'fengyun-fy4b-agri-ssr'][0]
        used = row(packet_with(trace()))
        self.assertEqual((used['used'], used['state']), (True, 'used'))
        self.assertEqual(used['details']['used_samples'][0]['filename'], FIRST)
        fallback = row(packet_with(trace(False)))
        self.assertEqual((fallback['used'], fallback['state']), (False, 'fallback'))
        self.assertEqual(fallback['details']['fallback_reason'], 'night_origin')
        self.assertEqual(row(good_packet())['state'], 'pending')
        self.assertEqual(row(good_packet(), 'verified')['state'], 'available_not_used')


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'data'
        self.store = FengyunStore(Path(self.tmp.name) / 'fengyun.sqlite3', self.root)

    def graph(self):
        return KnowledgeBase(Path(self.tmp.name) / 'knowledge.sqlite3', RESEARCH, APP, self.store)

    def test_graph_has_no_samples_without_a_registry(self):
        kb = self.graph()
        self.assertIsNone(kb.entity('pixel:fy4b-amitie'))
        self.assertEqual([e for e in kb.search('satellite_sample')['matches'] if e['type'] == 'satellite_sample'], [])

    def test_registry_creates_the_pixel_and_sample_entities(self):
        kb = self.graph()
        write_registry(self.root)
        kb.graph_version
        self.assertIsNotNone(kb.entity('pixel:fy4b-amitie'))
        samples = [e for e in kb.search('satellite_sample')['matches'] if e['type'] == 'satellite_sample']
        self.assertEqual(len(samples), 2)

    def test_registry_adds_samples_and_a_change_refreshes_the_graph(self):
        kb = self.graph()
        before = kb.graph_version
        write_registry(self.root)
        after = kb.graph_version
        self.assertNotEqual(before, after)
        self.assertEqual(after, kb.graph_version)
        write_registry(self.root, tamper=lambda c: c['samples'][0].update(ssi_w_m2=5.0))
        self.assertNotEqual(after, kb.graph_version)

    def test_an_invalid_registry_adds_nothing(self):
        kb = self.graph()
        before = kb.graph_version
        write_registry(self.root, tamper=lambda c: c.update(units='kW/m2'))
        self.assertEqual(before, kb.graph_version)


class PlanGraphTests(unittest.TestCase):
    GENERAL = {'source:fengyun-fy4b-agri-ssr', 'satellite_sample:' + 'c' * 12}

    def layer(self, fy):
        record = {'id': 'p1', 'packet': packet_with(fy), 'created_at': '2026-07-04T00:00:00Z', 'input_hash': 'h' * 64}
        found = plan_layer(record, self.GENERAL)
        return {(r['subject'], r['predicate'], r['object']): r for r in found['relations']}, found['entities']

    def test_used_samples_are_linked_to_the_plan_and_the_registry_sample(self):
        relations, entities = self.layer(trace())
        self.assertIn(('plan:p1', 'uses_source', 'source:fengyun-fy4b-agri-ssr'), relations)
        used = 'used_sample:p1:' + 'c' * 12
        self.assertIn(('plan:p1', 'uses_sample', used), relations)
        self.assertIn((used, 'instance_of', 'satellite_sample:' + 'c' * 12), relations)
        self.assertIn(used, entities)

    def test_fallback_is_recorded_with_its_reason(self):
        relations, entities = self.layer(trace(False))
        key = ('plan:p1', 'fell_back_from', 'source:fengyun-fy4b-agri-ssr')
        self.assertIn(key, relations)
        self.assertEqual(relations[key]['attributes']['reason'], 'night_origin')
        self.assertFalse([k for k in relations if k[1] in ('uses_source', 'uses_sample')])

    def test_plans_without_a_trace_do_not_use_fengyun(self):
        relations, _ = self.layer(None)
        self.assertIn(('plan:p1', 'does_not_use', 'source:fengyun-fy4b-agri-ssr'), relations)

    def test_a_trace_claiming_use_without_the_flag_is_not_linked_as_used(self):
        record = {'id': 'p1', 'packet': packet_with(trace()), 'created_at': '2026-07-04T00:00:00Z', 'input_hash': 'h' * 64}
        record['packet']['source']['fengyun_used'] = False
        found = plan_layer(record, self.GENERAL)
        self.assertFalse([r for r in found['relations'] if r['predicate'] in ('uses_source', 'uses_sample')])


if __name__ == '__main__':
    unittest.main()
