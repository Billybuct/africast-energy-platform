"""Seychelles site and source map: objects, position status, linked records and the pending Fengyun footprint."""
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

from server import sites
from server.main import create_app
from test_energy_review import SPEC, good_packet
from test_fengyun_gate import CONFIG, FIRST, arrays

ORIGIN = {'Origin': 'http://testserver'}
CASE = {'case_id': 'amitie_07_04'}


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.objects = sites.registry()

    def test_the_three_objects_have_their_kind_and_the_verified_station_position(self):
        self.assertEqual(set(self.objects), {'station:amitie', 'station:anse-boileau', 'facility:praslin-reference'})
        amitie = self.objects['station:amitie']
        self.assertEqual((amitie['kind'], amitie['latitude'], amitie['longitude'], amitie['position_status']), ('observation_station', -4.321022, 55.693361, 'project_sources'))
        self.assertEqual(self.objects['station:anse-boileau']['kind'], 'observation_station')
        self.assertEqual(self.objects['facility:praslin-reference']['kind'], 'research_reference_facility')

    def test_only_positions_with_a_project_source_are_called_established(self):
        status = {key: value['position_status'] for key, value in self.objects.items()}
        self.assertEqual(status, {'station:amitie': 'project_sources', 'station:anse-boileau': 'approximate', 'facility:praslin-reference': 'region'})
        for item in self.objects.values():
            self.assertTrue(item['position_basis']['zh'] and item['position_basis']['en'])
        self.assertIn('not the sensor position', self.objects['station:anse-boileau']['position_basis']['en'])
        self.assertIn('not the position of a facility', self.objects['facility:praslin-reference']['position_basis']['en'])

    def test_approximate_coordinates_cite_where_they_were_read(self):
        for key in self.objects['station:anse-boileau']['external'] + self.objects['facility:praslin-reference']['external']:
            reference = sites.EXTERNAL[key]
            self.assertTrue(reference['url'].startswith('https://'))
            self.assertEqual(reference['retrieved'], '2026-11-04')
            self.assertIn('S', reference['read_as'])
        self.assertAlmostEqual(self.objects['station:anse-boileau']['latitude'], -4.708333, places=5)
        self.assertAlmostEqual(self.objects['station:anse-boileau']['longitude'], 55.483333, places=5)
        self.assertAlmostEqual(self.objects['facility:praslin-reference']['latitude'], -4.33, places=5)
        self.assertAlmostEqual(self.objects['facility:praslin-reference']['longitude'], 55.746667, places=5)

    def test_degrees_minutes_seconds_keep_their_hemisphere(self):
        self.assertEqual((sites._dms(-4, 42, 30), sites._dms(55, 29), sites._dms(-4, 19, 48), sites._dms(4, 30)), (-4.708333, 55.483333, -4.33, 4.5))

    def test_every_object_lies_inside_the_map_bounds_and_has_a_graph_entity(self):
        for item in self.objects.values():
            self.assertTrue(sites.BOUNDS['south'] < item['latitude'] < sites.BOUNDS['north'], item['id'])
            self.assertTrue(sites.BOUNDS['west'] < item['longitude'] < sites.BOUNDS['east'], item['id'])
            self.assertTrue(item['graph_entity'])

    def test_the_basemap_carries_its_attribution_and_can_be_switched_off(self):
        settings = sites.tile_settings()
        self.assertEqual((settings['attribution'], settings['default']), ('© OpenStreetMap contributors', 'schematic'))
        self.assertTrue(settings['attribution_url'].startswith('https://www.openstreetmap.org'))
        self.assertIn('{z}', settings['tiles'])
        with mock.patch.dict(os.environ, {'AFRICAST_MAP_TILES': 'OFF'}):
            off = sites.tile_settings()
        self.assertIsNone(off['tiles'])
        self.assertIn('disabled', off['note'])
        self.assertEqual(settings['tiles'], sites.tile_settings()['tiles'])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patcher = mock.patch.dict(os.environ, {'AFRICAST_FENGYUN_ROOT': str(Path(self.temp.name) / 'fy')})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        self.app.state.energy.runner = lambda payload: copy.deepcopy(good_packet())
        self.client = TestClient(self.app)
        self.client.get('/api/energy/status')
        self.plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()

    def get(self, object_id, **params):
        return self.client.get('/api/energy/sites/object', params={'id': object_id, **params})

    def test_the_overview_lists_objects_categories_basemap_and_a_pending_footprint(self):
        body = self.client.get('/api/energy/sites').json()
        self.assertEqual([o['id'] for o in body['objects']], ['station:amitie', 'station:anse-boileau', 'facility:praslin-reference'])
        categories = {c['kind']: c for c in body['categories']}
        self.assertEqual((categories['observation_station']['count'], categories['research_reference_facility']['count']), (2, 1))
        self.assertEqual((categories['customer_facility']['count'], categories['customer_facility']['state']), (0, 'pending external authorization'))
        self.assertEqual(body['basemap']['attribution'], '© OpenStreetMap contributors')
        self.assertEqual((body['fengyun']['state'], body['fengyun']['footprint']), ('pending', None))
        self.assertIn('No Fengyun sample', body['fengyun']['note']['en'])
        self.assertEqual(len(body['graph_version']), 64)
        self.assertEqual(self.client.get('/api/energy/sites').json()['objects'][0]['latitude'], -4.321022)

    def test_the_overview_needs_a_session(self):
        self.assertEqual(TestClient(self.app).get('/api/energy/sites').status_code, 401)
        self.assertEqual(TestClient(self.app).get('/api/energy/sites/object', params={'id': 'station:amitie'}).status_code, 401)

    def test_a_station_shows_its_identity_sources_and_plans_but_no_equipment(self):
        body = self.get('station:amitie', plan_id=self.plan['id']).json()
        self.assertEqual((body['object']['id'], body['equipment'], body['graph_entity']), ('station:amitie', [], 'source:amitie-station'))
        self.assertIn('no equipment configuration', body['equipment_note']['en'])
        self.assertEqual([s['id'] for s in body['sources']], ['source:amitie-station', 'source:gfs-open-meteo', 'source:iodc-open-meteo', 'source:fengyun-fy4b-agri-ssr'])
        station = body['sources'][0]
        self.assertEqual(station['source']['id'], 'observation-quality')
        self.assertTrue(station['attributes']['quality']['rows'] > 0)
        self.assertEqual([p['id'] for p in body['plans']], [self.plan['id']])
        self.assertEqual(body['plans'][0]['case_id'], 'amitie_07_04')
        self.assertTrue(body['current_plan_linked'])
        self.assertEqual(body['fengyun']['state'], 'pending')

    def test_the_facility_shows_its_equipment_with_parameters_and_the_plans_that_used_it(self):
        body = self.get('facility:praslin-reference', plan_id=self.plan['id']).json()
        self.assertEqual({e['id'] for e in body['equipment']}, {'equipment:pv', 'equipment:battery', 'equipment:diesel-1', 'equipment:diesel-2', 'equipment:fixed-load', 'equipment:critical-load', 'equipment:water-task'})
        battery = next(e for e in body['equipment'] if e['id'] == 'equipment:battery')
        capacity = next(p for p in battery['parameters'] if p['key'] == 'nominal_energy_kwh')
        self.assertEqual((capacity['value'], battery['source']), (SPEC['simulation_parameters']['battery']['nominal_energy_kwh'], 'spec'))
        self.assertIsNone(body['equipment_note'])
        self.assertEqual((body['plans'][0]['configuration_version'], body['current_plan_linked']), ('0.1-design', True))
        self.assertEqual(body['external_references'][0]['id'], 'wikipedia-praslin')

    def test_a_station_without_plans_or_equipment_has_none_of_the_facilitys_records(self):
        body = self.get('station:anse-boileau', plan_id=self.plan['id']).json()
        self.assertEqual((body['equipment'], body['plans'], body['current_plan_linked'], body['fengyun']), ([], [], False, None))
        self.assertEqual([s['id'] for s in body['sources']], ['source:anse-boileau-station'])
        self.assertEqual(body['external_references'][0]['id'], 'geonames-anse-boileau')
        self.assertEqual(body['object']['position_status'], 'approximate')
        amitie = self.get('station:amitie').json()
        self.assertNotIn('source:anse-boileau-station', [s['id'] for s in amitie['sources']])
        self.assertNotEqual(body['object']['latitude'], amitie['object']['latitude'])

    def test_another_identity_sees_the_objects_but_none_of_the_plans(self):
        other = TestClient(self.app)
        other.get('/api/energy/status')
        for object_id in ('station:amitie', 'facility:praslin-reference'):
            body = other.get('/api/energy/sites/object', params={'id': object_id}).json()
            self.assertEqual((body['plans'], body['current_plan_linked']), ([], False))
        self.assertEqual(other.get('/api/energy/sites/object', params={'id': 'station:amitie', 'plan_id': self.plan['id']}).status_code, 404)

    def test_a_station_links_only_plans_of_the_windows_it_observes_while_the_facility_links_all(self):
        rows = [{'id': 'a' * 36, 'created_at': 'x', 'case_id': 'amitie_07_04', 'method': 'hgb', 'quality': 'converged', 'adopted': False, 'configuration_version': None},
                {'id': 'b' * 36, 'created_at': 'y', 'case_id': 'mahe_01_01', 'method': 'hgb', 'quality': 'converged', 'adopted': False, 'configuration_version': None}]
        with mock.patch.object(self.app.state.energy, 'list_plans', return_value=rows):
            amitie = self.get('station:amitie').json()
            facility = self.get('facility:praslin-reference').json()
        self.assertEqual([p['id'] for p in amitie['plans']], ['a' * 36])
        self.assertEqual([p['id'] for p in facility['plans']], ['a' * 36, 'b' * 36])

    def test_unknown_and_malformed_requests_are_refused(self):
        self.assertEqual(self.get('station:nowhere').status_code, 404)
        for bad in ('nonsense', 'station:Bad Id', 'station:', 'x:' + 'a' * 61):
            self.assertEqual(self.get(bad).status_code, 422, bad)
        self.assertEqual(self.get('station:amitie', plan_id='x').status_code, 422)
        self.assertEqual(self.get('station:amitie', plan_id='0' * 36).status_code, 404)

    def test_plans_are_listed_newest_first_with_adoption_and_configuration(self):
        second = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()
        self.client.post('/api/energy/selections', json={'plan_id': self.plan['id'], 'rationale': 'Chosen'}, headers=ORIGIN)
        body = self.get('facility:praslin-reference').json()
        self.assertEqual([p['id'] for p in body['plans']], [second['id'], self.plan['id']])
        self.assertEqual([p['adopted'] for p in body['plans']], [False, True])

    def test_the_footprint_appears_only_with_a_gate_report_and_is_labelled_provisional(self):
        root = Path(self.temp.name) / 'fy'
        (root / 'raw').mkdir(parents=True)
        (root / 'raw' / FIRST).write_bytes(b'one')
        service = self.app.state.energy
        body = self.client.get('/api/energy/sites').json()['fengyun']
        self.assertEqual((body['state'], body['footprint']), ('configuration_pending', None))
        self.assertIn('not available', body['note']['en'])
        (root / 'docs').mkdir()
        (root / 'docs' / 'product_variables.json').write_text(json.dumps(CONFIG), encoding='utf-8')
        service.fengyun_reader = lambda path, config: arrays()
        body = self.client.get('/api/energy/sites').json()['fengyun']
        self.assertEqual(body['state'], 'provisional')
        self.assertTrue(body['footprint']['provisional'])
        self.assertEqual(len(body['footprint']['corners']), 4)
        self.assertEqual(body['observation']['start'], '2026-07-04T06:00:00+00:00')
        self.assertIn('Provisional geometry', body['note']['en'])
        self.assertEqual(self.get('station:amitie').json()['fengyun']['state'], 'provisional')
        self.assertIsNone(self.get('station:anse-boileau').json()['fengyun'])


if __name__ == '__main__':
    unittest.main()
