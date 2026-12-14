"""Fengyun data contract: file inventory, geometry, valid values, time alignment, gate states and plan usage."""
import copy
import json
import math
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

from server import fengyun
from server.fengyun import (FengyunStore, ReaderUnavailable, check_alignment, haversine_km, nearest_pixel, parse_name, provisional_footprint,
                            scan, source_usage, valid_stats)
from server.main import create_app
from test_energy_review import good_packet

ORIGIN = {'Origin': 'http://testserver'}
CASE = {'case_id': 'amitie_07_04'}
# An illustrative name in the usual pattern of the product family; the real names come with the sample.
FIRST = 'FY4B-_AGRI--_N_REGC_1050E_L2-_SSR-_MULT_NOM_20260704060000_20260704061459_4000M_V0001.NC'
SECOND = 'FY4B-_AGRI--_N_REGC_1050E_L2-_SSR-_MULT_NOM_20260704061500_20260704062959_4000M_V0001.NC'
CONFIG = {'ssr_variable': 'SSR', 'latitude_variable': 'LAT', 'longitude_variable': 'LON', 'quality_variable': 'DQF', 'fill_value': -999.0,
          'valid_min': 0.0, 'valid_max': 1500.0, 'units': 'W m-2', 'latency_minutes': 30}


def grid():
    """A small grid whose nearest cell to the target is (1, 2), about 1.1 km away."""
    lat0, lon0 = -4.321022, 55.693361
    lats = np.array([[lat0 + 0.2, lat0 + 0.2, lat0 + 0.2], [lat0, lat0, lat0], [lat0 - 0.2, lat0 - 0.2, lat0 - 0.2]])
    lons = np.array([[lon0 - 0.2, lon0, lon0 + 0.2]] * 3)
    lons[1, 1] = lon0 - 0.05
    lons[1, 2] = lon0 + 0.01
    return lats, lons


def arrays(**overrides):
    lats, lons = grid()
    values = np.full(lats.shape, 500.0)
    values[0, 0] = -999.0
    values[2, 2] = 2000.0
    quality = np.zeros(lats.shape)
    quality[0, 1] = 1
    data = {'latitude': lats, 'longitude': lons, 'ssr': values, 'quality': quality}
    data.update(overrides)
    return data


def reader(path, config):
    return arrays()


class GeometryTests(unittest.TestCase):
    def test_distances_follow_the_sphere(self):
        self.assertAlmostEqual(float(haversine_km(0, 0, 0, 1)), 111.195, places=2)
        self.assertAlmostEqual(float(haversine_km(10, 20, 10, 20)), 0.0)
        self.assertAlmostEqual(float(haversine_km(0, 0, 90, 0)), 10007.5, delta=1.0)
        self.assertEqual(haversine_km(np.array([0.0, 0.0]), np.array([0.0, 1.0]), 0, 0).shape, (2,))

    def test_the_nearest_cell_and_its_distance_are_found(self):
        lats, lons = grid()
        pixel = nearest_pixel(lats, lons)
        self.assertEqual(pixel['index'], [1, 2])
        self.assertAlmostEqual(pixel['distance_km'], 1.11, delta=0.02)
        self.assertEqual((pixel['latitude'], pixel['longitude']), (float(lats[1, 2]), float(lons[1, 2])))

    def test_unusable_cells_are_skipped_and_bad_grids_are_refused(self):
        lats, lons = grid()
        lats[1, 2] = np.nan
        self.assertNotEqual(nearest_pixel(lats, lons)['index'], [1, 2])
        self.assertIsNone(nearest_pixel(np.full((2, 2), np.nan), np.full((2, 2), np.nan)))
        with self.assertRaises(ValueError):
            nearest_pixel(np.zeros((2, 2)), np.zeros((2, 3)))
        with self.assertRaises(ValueError):
            nearest_pixel([], [])

    def test_the_footprint_is_provisional_and_about_one_pixel_wide(self):
        box = provisional_footprint(-4.321022, 55.693361)
        self.assertTrue(box['provisional'])
        self.assertIn('nominal', box['basis'])
        lats = [corner[0] for corner in box['corners']]
        self.assertAlmostEqual((max(lats) - min(lats)) * 111.195, 4.0, places=2)
        lons = [corner[1] for corner in box['corners']]
        self.assertAlmostEqual((max(lons) - min(lons)) * 111.195 * math.cos(math.radians(4.321022)), 4.0, places=2)
        self.assertEqual(len(box['corners']), 4)


class NameAndValueTests(unittest.TestCase):
    def test_times_and_resolution_come_from_the_original_name_as_an_inference(self):
        parsed = parse_name(FIRST)
        self.assertEqual((parsed['parse'], parsed['start'], parsed['end'], parsed['resolution_m']),
                         ('inferred_from_filename', '2026-07-04T06:00:00+00:00', '2026-07-04T06:14:59+00:00', 4000))
        self.assertIn('to be confirmed', parsed['time_zone_assumption'])

    def test_names_without_a_usable_interval_are_unrecognized(self):
        for name in ('readme.txt', 'FY4B_20260704.NC', 'x_20261301000000_20261301001459_.NC', ''):
            self.assertEqual(parse_name(name)['parse'], 'unrecognized', name)
        self.assertIsNone(parse_name('x_20260704060000_20260704061459_.NC')['resolution_m'])

    def test_the_limits_of_the_valid_range_are_valid(self):
        stats = valid_stats([0.0, 1500.0, -0.001, 1500.001], None, 0.0, 1500.0)
        self.assertEqual((stats['valid'], stats['out_of_range']), (2, 2))

    def test_valid_values_are_counted_by_reason(self):
        stats = valid_stats(arrays()['ssr'], -999.0, 0.0, 1500.0, arrays()['quality'])
        self.assertEqual((stats['cells'], stats['fill'], stats['out_of_range'], stats['quality_flagged'], stats['non_finite'], stats['valid']), (9, 1, 1, 1, 0, 6))
        self.assertAlmostEqual(stats['valid_fraction'], 6 / 9)
        values = np.array([1.0, np.nan, np.inf, 5.0])
        self.assertEqual(valid_stats(values)['non_finite'], 2)
        self.assertEqual(valid_stats(values)['valid'], 2)
        self.assertIsNone(valid_stats([])['valid_fraction'])
        mismatched = valid_stats([1.0, 2.0], quality=[1.0])
        self.assertEqual(mismatched['quality_flagged'], 0)


class AlignmentTests(unittest.TestCase):
    WINDOW = ('2026-07-04T06:00:00+00:00', '2026-07-04T07:00:00+00:00')

    def test_files_are_placed_against_the_requested_window(self):
        files = [{'name': 'a', 'start': '2026-07-04T06:00:00+00:00', 'end': '2026-07-04T06:15:00+00:00'},
                 {'name': 'b', 'start': '2026-07-04T06:50:00+00:00', 'end': '2026-07-04T07:10:00+00:00'},
                 {'name': 'c', 'start': '2026-07-04T08:00:00+00:00', 'end': '2026-07-04T08:15:00+00:00'},
                 {'name': 'd', 'start': None, 'end': None}, {'name': 'e', 'start': '2026-07-04T06:30:00+00:00', 'end': '2026-07-04T06:30:00+00:00'}]
        report = check_alignment(files, *self.WINDOW, latency_minutes=30)
        self.assertEqual([row['state'] for row in report['files']], ['inside_window', 'partly_outside_window', 'outside_window', 'unreadable_interval', 'unreadable_interval'])
        self.assertEqual(report['files'][0]['available_at'], '2026-07-04T06:45:00+00:00')
        self.assertIn('assumed', report['files'][0]['availability_basis'])
        self.assertEqual(report['uncovered'], [{'start': '2026-07-04T06:15:00+00:00', 'end': '2026-07-04T06:50:00+00:00'}])

    def test_without_a_latency_rule_availability_is_not_defined_rather_than_guessed(self):
        row = check_alignment([{'name': 'a', 'start': self.WINDOW[0], 'end': '2026-07-04T06:15:00+00:00'}], *self.WINDOW)['files'][0]
        self.assertIsNone(row['available_at'])
        self.assertIn('not defined', row['availability_basis'])

    def test_a_window_with_no_files_is_one_gap(self):
        self.assertEqual(check_alignment([], *self.WINDOW)['uncovered'], [{'start': self.WINDOW[0], 'end': self.WINDOW[1]}])

    def test_full_coverage_leaves_no_gap(self):
        files = [{'name': 'a', 'start': self.WINDOW[0], 'end': '2026-07-04T06:30:00+00:00'}, {'name': 'b', 'start': '2026-07-04T06:30:00+00:00', 'end': self.WINDOW[1]}]
        self.assertEqual(check_alignment(files, *self.WINDOW)['uncovered'], [])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'fengyun' / 'FY4B_AGRI_SSR'
        self.store = FengyunStore(Path(self.temp.name) / 'data' / 'fengyun.sqlite3', self.root)

    def add_raw(self, name=FIRST, content=b'sample-one'):
        folder = self.root / 'raw' / '2026' / '07' / '04'
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content)
        return folder / name

    def write_config(self, **overrides):
        (self.root / 'docs').mkdir(parents=True, exist_ok=True)
        (self.root / 'docs' / 'product_variables.json').write_text(json.dumps({**CONFIG, **overrides}), encoding='utf-8')

    def test_the_scan_describes_folders_and_files_and_writes_nothing(self):
        for sub in ('docs', 'orders'):
            (self.root / sub).mkdir(parents=True)
        path = self.add_raw()
        before = path.stat().st_mtime_ns
        found = scan(self.root)
        self.assertEqual({k: (v['exists'], v['files']) for k, v in found['folders'].items()},
                         {'raw': (True, 1), 'auxiliary': (False, 0), 'docs': (True, 0), 'orders': (True, 0), 'processed': (False, 0)})
        item = found['raw_files'][0]
        self.assertEqual((item['path'], item['name'], item['bytes'], len(item['sha256']), item['parse']),
                         (f'raw/2026/07/04/{FIRST}', FIRST, 10, 64, 'inferred_from_filename'))
        self.assertEqual(path.stat().st_mtime_ns, before)
        self.assertEqual(scan(Path(self.temp.name) / 'nowhere'), {'root_exists': False, 'folders': {k: {'exists': False, 'files': 0} for k in fengyun.SUBDIRS}, 'raw_files': []})

    def test_the_root_is_configurable_through_the_environment(self):
        with mock.patch.dict(os.environ, {'AFRICAST_FENGYUN_ROOT': str(self.root)}):
            self.assertEqual(fengyun.default_root(Path('/app')), self.root)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('AFRICAST_FENGYUN_ROOT', None)
            self.assertEqual(fengyun.default_root(Path('/app')), Path('/app') / 'data' / 'fengyun' / 'FY4B_AGRI_SSR')

    def test_files_are_recorded_once_and_unchanged_files_are_not_rehashed(self):
        self.add_raw()
        self.store.inventory()
        with mock.patch('server.fengyun.sha256_file', side_effect=AssertionError('rehashed')):
            again = self.store.inventory()
        self.assertEqual((again['changed'], again['missing']), ([], []))
        with closing(sqlite3.connect(self.store.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM fengyun_files').fetchone()[0], 1)

    def test_a_changed_raw_file_is_reported_as_an_immutability_failure(self):
        path = self.add_raw()
        self.store.inventory()
        path.write_bytes(b'different-content!')
        found = self.store.inventory()
        self.assertEqual([c['path'] for c in found['changed']], [f'raw/2026/07/04/{FIRST}'])
        self.assertNotEqual(found['changed'][0]['recorded_sha256'], found['changed'][0]['current_sha256'])
        report = self.store.report(reader)
        self.assertEqual(report['state'], 'failed')
        self.assertIn('immutable', report['reason'])

    def test_a_change_that_keeps_the_size_is_still_detected_by_the_hash(self):
        path = self.add_raw(content=b'sample-one')
        self.store.inventory()
        stat = path.stat()
        path.write_bytes(b'sample-two')
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
        self.assertEqual(len(self.store.inventory()['changed']), 1)

    def test_a_target_pixel_far_from_the_point_is_not_within_the_nominal_pixel(self):
        self.add_raw()
        self.write_config()
        far = arrays(latitude=grid()[0] + 0.5, longitude=grid()[1])
        self.assertFalse(self.store.report(lambda path, config: far)['results'][0]['within_nominal_pixel'])

    def test_a_removed_raw_file_is_reported_as_missing(self):
        path = self.add_raw()
        self.store.inventory()
        path.unlink()
        self.assertEqual(self.store.inventory()['missing'], [f'raw/2026/07/04/{FIRST}'])

    def test_state_is_pending_until_files_exist(self):
        report = self.store.report(reader)
        self.assertEqual((report['state'], report['results'], report['root_exists']), ('pending_samples', [], False))
        self.assertIn('pending', report['reason'])
        self.assertEqual(self.store.quick_state(), 'pending_samples')
        self.assertEqual(report['request']['start'], '2026-07-04T06:00:00+00:00')
        self.assertEqual(report['target']['latitude'], -4.321022)

    def test_state_is_configuration_pending_without_the_product_variables(self):
        self.add_raw()
        self.assertEqual(self.store.report(reader)['state'], 'configuration_pending')
        self.assertEqual(self.store.quick_state(), 'samples_unverified')
        self.write_config(ssr_variable='')
        report = self.store.report(reader)
        self.assertEqual(report['state'], 'configuration_pending')
        self.assertIn('ssr_variable', report['reason'])
        (self.root / 'docs' / 'product_variables.json').write_text('{bad', encoding='utf-8')
        self.assertEqual(self.store.report(reader)['state'], 'configuration_pending')

    def test_state_is_reader_unavailable_without_a_reader(self):
        self.add_raw()
        self.write_config()
        report = self.store.report(None)
        self.assertEqual(report['state'], 'reader_unavailable')
        self.assertIn('HDF5 or NetCDF', report['reason'])
        def missing_reader(path, config):
            raise ReaderUnavailable('h5py is not installed')
        self.assertEqual(self.store.report(missing_reader)['reason'], 'h5py is not installed')

    def test_the_report_computes_position_valid_values_and_alignment(self):
        self.add_raw(FIRST, b'one')
        self.add_raw(SECOND, b'two')
        self.write_config()
        report = self.store.report(reader)
        self.assertEqual((report['state'], report['provisional_geometry'], report['failures']), ('reported', True, []))
        self.assertIn('no pass mark', report['reason'])
        first = report['results'][0]
        self.assertEqual(first['pixel']['index'], [1, 2])
        self.assertAlmostEqual(first['distance_km'], 1.11, delta=0.02)
        self.assertTrue(first['within_nominal_pixel'])
        self.assertTrue(first['footprint']['provisional'])
        self.assertEqual((first['field_valid']['valid'], first['field_valid']['fill'], first['field_valid']['out_of_range'], first['field_valid']['quality_flagged']), (6, 1, 1, 1))
        self.assertTrue(first['target_pixel_valid'])
        self.assertEqual(first['units'], 'W m-2')
        alignment = report['time_alignment']
        self.assertEqual([row['state'] for row in alignment['files']], ['inside_window', 'inside_window'])
        self.assertEqual(alignment['files'][0]['available_at'], '2026-07-04T06:44:59+00:00')
        # the names end one second before the next interval starts, and nothing covers the rest of the hour
        self.assertEqual(alignment['uncovered'], [{'start': '2026-07-04T06:14:59+00:00', 'end': '2026-07-04T06:15:00+00:00'},
                                                  {'start': '2026-07-04T06:29:59+00:00', 'end': '2026-07-04T07:00:00+00:00'}])
        self.assertEqual(len(report['fingerprint']), 64)
        self.assertEqual(report['fingerprint'], self.store.report(reader)['fingerprint'])

    def test_an_invalid_target_pixel_is_stated_not_hidden(self):
        self.add_raw()
        self.write_config()
        bad = arrays()
        bad['ssr'][1, 2] = -999.0
        report = self.store.report(lambda path, config: bad)
        self.assertFalse(report['results'][0]['target_pixel_valid'])

    def test_files_that_cannot_be_evaluated_make_the_report_failed(self):
        self.add_raw()
        self.write_config()
        for broken in (lambda p, c: {'latitude': np.zeros((2, 2))}, lambda p, c: arrays(latitude=np.zeros((2, 2)), longitude=np.zeros((3, 3))),
                       lambda p, c: arrays(latitude=np.full((3, 3), np.nan), longitude=np.full((3, 3), np.nan))):
            report = self.store.report(broken)
            self.assertEqual((report['state'], len(report['failures'])), ('failed', 1))
            self.assertNotIn('fingerprint', report)

    def test_the_fingerprint_changes_when_the_data_changes(self):
        self.add_raw()
        self.write_config()
        first = self.store.report(reader)['fingerprint']
        changed = arrays()
        changed['ssr'][1, 1] = -999.0
        self.assertNotEqual(self.store.report(lambda p, c: changed)['fingerprint'], first)

    def test_integration_stays_pending_until_the_owner_verifies_the_current_report(self):
        self.add_raw()
        self.write_config()
        status = self.store.status(reader)
        self.assertEqual((status['integration'], status['verification'], status['verification_current']), ('pending', None, False))
        with self.assertRaises(ValueError):
            self.store.verify('owner', 'verified', 'f' * 64, 'Checked', reader)
        with self.assertRaises(ValueError):
            self.store.verify('owner', 'maybe', status['fingerprint'], 'Checked', reader)
        with self.assertRaises(ValueError):
            self.store.verify('owner', 'verified', status['fingerprint'], '   ', reader)
        self.store.verify('owner', 'verified', status['fingerprint'], 'Position and times checked against the order record', reader)
        done = self.store.status(reader)
        self.assertEqual((done['integration'], done['verification_current'], done['verification']['recorded_by']), ('verified', True, 'owner'))
        self.assertEqual(self.store.quick_state(), 'verified')
        changed = arrays()
        changed['ssr'][1, 1] = -999.0
        stale = self.store.status(lambda p, c: changed)
        self.assertEqual((stale['integration'], stale['verification_current']), ('pending', False))
        self.store.verify('owner', 'rejected', stale['fingerprint'], 'Distance too large', lambda p, c: changed)
        self.assertEqual(self.store.status(lambda p, c: changed)['integration'], 'pending')
        self.assertEqual(self.store.quick_state(), 'samples_unverified')

    def test_the_verification_cannot_be_given_before_a_report_exists(self):
        with self.assertRaises(ValueError):
            self.store.verify('owner', 'verified', 'a' * 64, 'Checked', reader)


class UsageTests(unittest.TestCase):
    def test_a_plan_that_did_not_use_fengyun_says_pending_or_available_but_not_used(self):
        packet = good_packet()
        rows = {row['source']: row for row in source_usage(packet, 'pending_samples')}
        self.assertEqual((rows['gfs-open-meteo']['used'], rows['gfs-open-meteo']['recorded_as']), (True, 'GFS via Open-Meteo'))
        self.assertEqual((rows['iodc-open-meteo']['used'], rows['fengyun-fy4b-agri-ssr']['used'], rows['fengyun-fy4b-agri-ssr']['state']), (True, False, 'pending'))
        self.assertEqual(source_usage(packet, 'samples_unverified')[2]['state'], 'pending')
        self.assertEqual(source_usage(packet, 'verified')[2]['state'], 'available_not_used')

    def test_usage_is_taken_from_the_snapshot_never_assumed(self):
        packet = good_packet()
        packet['source']['fengyun_used'] = True
        self.assertEqual((source_usage(packet, 'verified')[2]['used'], source_usage(packet, 'verified')[2]['state']), (True, 'used'))
        self.assertEqual(source_usage(None, 'pending_samples')[0]['used'], False)
        self.assertEqual(source_usage({'source': {'fengyun_used': 'yes'}}, 'verified')[2]['used'], False)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'fy'
        patcher = mock.patch.dict(os.environ, {'AFRICAST_FENGYUN_ROOT': str(self.root)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        self.app.state.energy.runner = lambda payload: copy.deepcopy(good_packet())
        self.client = TestClient(self.app)
        self.client.get('/api/energy/status')

    def test_the_status_is_pending_without_samples_and_the_root_is_the_configured_one(self):
        body = self.client.get('/api/energy/fengyun/status').json()
        self.assertEqual((body['state'], body['integration'], body['contract_version']), ('pending_samples', 'pending', '1.0'))
        self.assertEqual(self.app.state.energy.fengyun.root, self.root)
        self.assertIn('FY-4B AGRI L2 SSR', body['request']['product'])
        self.assertIn('only after', body['integration_note'])

    def test_plan_records_show_actual_usage_and_no_fengyun_usage_records(self):
        plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()
        usage = {row['source']: row for row in plan['source_usage']}
        self.assertEqual((usage['fengyun-fy4b-agri-ssr']['used'], usage['fengyun-fy4b-agri-ssr']['state'], plan['fengyun_usage']), (False, 'pending', []))
        self.assertTrue(usage['gfs-open-meteo']['used'])

    def test_files_make_the_state_move_and_the_decision_needs_an_editor(self):
        folder = self.root / 'raw' / '2026' / '07' / '04'
        folder.mkdir(parents=True)
        (folder / FIRST).write_bytes(b'one')
        body = self.client.get('/api/energy/fengyun/status').json()
        self.assertEqual((body['state'], body['files'][0]['name'], len(body['files'][0]['sha256'])), ('configuration_pending', FIRST, 64))
        plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()
        self.assertEqual({r['source']: r for r in plan['source_usage']}['fengyun-fy4b-agri-ssr']['state'], 'pending')
        payload = {'decision': 'verified', 'report_sha256': 'a' * 64, 'note': 'Checked'}
        self.assertEqual(self.client.post('/api/energy/fengyun/verification', json=payload, headers=ORIGIN).status_code, 409)
        viewer = {**ORIGIN, 'x-afri-gateway-role': 'viewer', 'x-afri-request-actor': 'v', 'x-afri-public-origin': 'http://testserver'}
        self.assertEqual(self.client.post('/api/energy/fengyun/verification', json=payload, headers=viewer).status_code, 403)
        self.assertEqual(self.client.post('/api/energy/fengyun/verification', json=payload).status_code, 403)
        for bad in ({**payload, 'decision': 'maybe'}, {**payload, 'report_sha256': 'x'}, {**payload, 'note': ''}, {**payload, 'extra': 1}):
            self.assertEqual(self.client.post('/api/energy/fengyun/verification', json=bad, headers=ORIGIN).status_code, 422)

    def test_the_status_needs_a_session(self):
        self.assertEqual(TestClient(self.app).get('/api/energy/fengyun/status').status_code, 401)

    def test_a_decision_through_the_api_binds_to_the_report(self):
        folder = self.root / 'raw'
        folder.mkdir(parents=True)
        (folder / FIRST).write_bytes(b'one')
        (self.root / 'docs').mkdir()
        (self.root / 'docs' / 'product_variables.json').write_text(json.dumps(CONFIG), encoding='utf-8')
        self.app.state.energy.fengyun_reader = reader
        report = self.client.get('/api/energy/fengyun/status').json()
        self.assertEqual(report['state'], 'reported')
        response = self.client.post('/api/energy/fengyun/verification', json={'decision': 'verified', 'report_sha256': report['fingerprint'], 'note': 'Checked'}, headers=ORIGIN)
        self.assertEqual(response.status_code, 200, response.text)
        after = self.client.get('/api/energy/fengyun/status').json()
        self.assertEqual((after['integration'], after['verification']['decision']), ('verified', 'verified'))
        plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()
        self.assertEqual({r['source']: r for r in plan['source_usage']}['fengyun-fy4b-agri-ssr']['state'], 'available_not_used')


if __name__ == '__main__':
    unittest.main()
