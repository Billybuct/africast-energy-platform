import copy
import importlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

RESEARCH = Path(__file__).resolve().parents[1] / 'research' / 'energy-model'
sys.path.insert(0, str(RESEARCH))


def registry():
    samples = []
    for minute in (0, 15, 30):
        start = pd.Timestamp('2026-07-04T06:00Z') + pd.Timedelta(minutes=minute)
        samples.append({
            'filename': f'{minute}.NC', 'sha256': 'a' * 64,
            'observation_start_utc': start.isoformat(),
            'observation_end_utc': (start + pd.Timedelta(minutes=13)).isoformat(),
            'created_utc': (start + pd.Timedelta(minutes=23)).isoformat(),
            'available_time_assumed': (start + pd.Timedelta(minutes=53)).isoformat(),
            'ssi_w_m2': 600., 'dqf': 3, 'quality_status': 'good',
        })
    return {'samples': samples, 'station': {'latitude': -4.321022, 'longitude': 55.693361},
            'pixel': {'row_zero_based': 1485, 'column_zero_based': 245},
            'registry_sha256': 'b' * 64}


class FengyunTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('fengyun_forecast'), 'Fengyun candidate module is required')
        return importlib.import_module('fengyun_forecast')

    def blend(self, document, origin='2026-07-04T08:00Z'):
        return self.module().blend_irradiance(np.full(48, 500.), np.full(48, 800.), pd.Timestamp(origin), document)

    def test_available_samples_change_only_first_six_hours_with_provenance(self):
        values, trace = self.blend(registry())
        self.assertTrue(trace['used'])
        self.assertEqual(len(trace['used_samples']), 3)
        self.assertTrue(np.any(values[:6] != 500.))
        np.testing.assert_array_equal(values[6:], 500.)
        self.assertEqual(len(trace['hourly']), 48)
        self.assertEqual(trace['recipe_version'], 'fy-clear-blend-v1')

    def test_future_creation_and_availability_are_never_used(self):
        for field in ('created_utc', 'available_time_assumed'):
            document = registry()
            for sample in document['samples']:
                sample[field] = '2026-07-04T09:00Z'
            values, trace = self.blend(document)
            np.testing.assert_array_equal(values, 500.)
            self.assertFalse(trace['used'])
            self.assertEqual(trace['fallback_reason'], 'insufficient_eligible_samples')

    def test_stale_invalid_and_duplicate_samples_do_not_supply_coverage(self):
        for kind in ('stale', 'invalid', 'conditional', 'duplicate'):
            document = registry()
            if kind == 'duplicate':
                document['samples'] = [copy.deepcopy(document['samples'][0])] * 3
            elif kind == 'stale':
                document['samples'] = registry()['samples']
                for sample in document['samples']:
                    sample['observation_end_utc'] = '2026-07-03T06:00Z'
            else:
                for sample in document['samples']:
                    sample['dqf'] = 2 if kind == 'conditional' else 0
            values, trace = self.blend(document)
            self.assertFalse(trace['used'], kind)
            np.testing.assert_array_equal(values, 500.)

    def test_night_and_missing_registry_have_explicit_fallback(self):
        for document, origin, reason in [(None, '2026-07-04T08:00Z', 'missing_registry'),
                                         (registry(), '2026-07-04T00:00Z', 'night_origin')]:
            values, trace = self.blend(document, origin)
            self.assertFalse(trace['used'])
            self.assertEqual(trace['fallback_reason'], reason)
            np.testing.assert_array_equal(values, 500.)

    def test_bad_or_nonfinite_input_is_not_silently_accepted(self):
        with self.assertRaises(ValueError):
            self.module().blend_irradiance(np.full(47, 500.), np.full(48, 800.), pd.Timestamp('2026-07-04T08:00Z'), registry())
        document = registry()
        document['samples'][0]['ssi_w_m2'] = float('nan')
        values, trace = self.blend(document)
        self.assertFalse(trace['used'])
        self.assertTrue(np.isfinite(values).all())

    def test_registry_ingestion_and_tamper_detection(self):
        self.assertIsNotNone(importlib.util.find_spec('fengyun_data'), 'Fengyun registry module is required')
        module = importlib.import_module('fengyun_data')
        actual = Path(__file__).resolve().parents[2] / 'AfriCast_Data' / 'fengyun' / 'FY4B_AGRI_SSR'
        if not actual.exists():
            self.skipTest('Downloaded external sample directory is unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'registry.json'
            document = module.ingest(actual, output)
            self.assertEqual(len(document['samples']), 5)
            self.assertTrue(all(s['dqf'] == 3 for s in document['samples']))
            loaded = module.load_registry(actual, output)
            self.assertAlmostEqual(loaded['pixel']['station_distance_km'], 2.25887468, places=5)
            envelope = json.loads(output.read_text())
            envelope['content']['samples'][0]['ssi_w_m2'] = 123.
            output.write_text(json.dumps(envelope))
            with self.assertRaises(ValueError):
                module.load_registry(actual, output)

    def test_service_accepts_candidate_method_and_persists_trace(self):
        from server.energy import EnergyService
        with tempfile.TemporaryDirectory() as tmp:
            packet = {'input': {}, 'source': {'fengyun_used': True, 'fengyun': {'used': True, 'registry_sha256': 'b'*64}},
                      'feasible': True, 'forecast': {}, 'plan': {}}
            service = EnergyService(Path(tmp) / 'store.sqlite3', runner=lambda _: packet)
            result = service.calculate('owner', {'case_id': 'amitie_fy_07_04_noon', 'method': 'fengyun_blend'})
            self.assertTrue(result['packet']['source']['fengyun_used'])
            self.assertEqual(service.get_plan('owner', result['id'])['packet']['source'], packet['source'])
            with self.assertRaises(KeyError):
                service.get_plan('another-owner', result['id'])

    def test_selected_samples_themselves_must_span_minimum_interval(self):
        document = registry()
        for minute in (31, 32):
            sample = copy.deepcopy(document['samples'][-1])
            for field in ('observation_start_utc', 'observation_end_utc', 'created_utc', 'available_time_assumed'):
                sample[field] = (pd.Timestamp(sample[field]) + pd.Timedelta(minutes=minute-30)).isoformat()
            sample['filename'] = f'new-{minute}.NC'
            document['samples'].append(sample)
        values, trace = self.blend(document)
        self.assertFalse(trace['used'])
        np.testing.assert_array_equal(values, 500.)

    def test_public_api_accepts_candidate_case_and_method(self):
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from server.main import create_app
        packet = {'feasible': True, 'source': {'fengyun_used': True}, 'forecast': {}, 'plan': {}}
        with tempfile.TemporaryDirectory() as tmp, patch('server.energy.EnergyService._run', return_value=packet):
            with TestClient(create_app(Path(tmp)/'api.sqlite3')) as client:
                client.get('/api/energy/status')
                for case in ('amitie_fy_07_04_noon', 'amitie_fy_08_10_noon', 'amitie_fy_09_09_noon'):
                    with self.subTest(case=case):
                        response = client.post('/api/energy/plans', headers={'Origin': 'http://testserver'},
                                               json={'case_id': case, 'method': 'fengyun_blend'})
                        self.assertEqual(response.status_code, 200, response.text)

    def test_public_case_list_includes_all_three_real_sample_dates(self):
        from fastapi.testclient import TestClient
        from server.main import create_app
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(create_app(Path(tmp)/'api.sqlite3')) as client:
                cases = {row['name']: row for row in client.get('/api/energy/status').json()['cases']}
                for suffix, date in (('07_04', '2026-07-04'), ('08_10', '2026-08-10'), ('09_09', '2026-09-09')):
                    with self.subTest(date=date):
                        case = cases.get(f'amitie_fy_{suffix}_noon')
                        self.assertIsNotNone(case)
                        self.assertEqual(case['start'], date + 'T12:00:00+04:00')
                        self.assertTrue(case['experimental'])

    def test_public_api_rejects_unregistered_fengyun_dates(self):
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from server.main import create_app
        with tempfile.TemporaryDirectory() as tmp, patch('server.energy.EnergyService._run') as runner:
            with TestClient(create_app(Path(tmp)/'api.sqlite3')) as client:
                client.get('/api/energy/status')
                response = client.post('/api/energy/plans', headers={'Origin': 'http://testserver'},
                                       json={'case_id': 'amitie_fy_08_11_noon', 'method': 'fengyun_blend'})
                self.assertEqual(response.status_code, 400)
                runner.assert_not_called()

    def test_local_source_answer_reads_actual_fengyun_usage(self):
        from server.energy import EnergyService
        from server.energy_assistant import EnergyAssistant
        packet = {'feasible': True, 'forecast': {}, 'plan': {},
                  'source': {'fengyun_used': True, 'fengyun': {'used': True, 'recipe_version': 'fy-clear-blend-v1',
                             'used_samples': [{'filename': 'proof.NC'}], 'fallback_reason': None}}}
        with tempfile.TemporaryDirectory() as tmp:
            service = EnergyService(Path(tmp)/'assistant.sqlite3', runner=lambda _:packet)
            record = service.calculate('owner', {'case_id':'amitie_07_04'})
            for language, question in [('zh','风云数据来源'), ('en','Fengyun source')]:
                answer = EnergyAssistant(service).ask('owner', record['id'], question, 'proof', language)['answer']
                self.assertIn('proof.NC', answer)
                self.assertIn('fy-clear-blend-v1', answer)

    def test_lut_must_match_verified_official_digest(self):
        module = importlib.import_module('fengyun_data')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/module.LUT_NAME
            with path.open('wb') as output:
                output.seek(2748*2748*2*8-1)
                output.write(b'\0')
            with self.assertRaisesRegex(ValueError, 'LUT SHA256'):
                module.nearest_pixel(path)

    def test_raw_quality_special_values_and_bad_metadata(self):
        import h5py
        module = importlib.import_module('fengyun_data')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sample.NC'
            with h5py.File(path, 'w') as data:
                data.attrs.update(platform_ID='FY4B', dataset_name='SSR', processing_level='L2',
                                  time_coverage_start='2026-07-04T06:00Z', time_coverage_end='2026-07-04T06:13Z',
                                  date_created='2026-07-04T06:23Z')
                data.create_dataset('nominal_satellite_subpoint_lon', data=[105.])
                extent=data.create_dataset('geospatial_lat_lon_extent', data=[0])
                extent.attrs.update(begin_line_number=0, begin_pixel_number=0)
                ssi=data.create_dataset('SSI', shape=(2748,2748), dtype='f4', chunks=True, fillvalue=600.)
                ssi.attrs.update(units='W/m2', valid_range=[0.,1500.], scale_factor=1., add_offset=0.)
                dqf=data.create_dataset('DQF', shape=(2748,2748), dtype='i1', chunks=True, fillvalue=3)
                dqf.attrs['flag_meanings']='3:good_pixel, 2:conditionally_usable_pixel'
            pixel={'row_zero_based':0,'column_zero_based':0}
            self.assertEqual(module.read_sample(path,Path(tmp),pixel)['quality_status'],'good')
            with h5py.File(path,'r+') as data:
                data['SSI'][0,0]=65535.
            self.assertEqual(module.read_sample(path,Path(tmp),pixel)['quality_status'],'invalid')
            with h5py.File(path,'r+') as data:
                data['SSI'][0,0]=600.
                data['DQF'][0,0]=2
            self.assertEqual(module.read_sample(path,Path(tmp),pixel)['quality_status'],'conditional')
            with h5py.File(path,'r+') as data:
                data.attrs['date_created']='2026-07-04T05:00Z'
            with self.assertRaises(ValueError):module.read_sample(path,Path(tmp),pixel)
            with h5py.File(path,'r+') as data:
                data.attrs['date_created']='2026-07-04T06:23Z'
                data['SSI'].attrs['units']='kWh'
            with self.assertRaises(ValueError):module.read_sample(path,Path(tmp),pixel)

    def test_loader_rejects_changed_raw_source(self):
        from unittest.mock import patch
        module=importlib.import_module('fengyun_data')
        content={'processor_version':module.PROCESSOR,'units':'W/m2','variable':'SSI',
                 'station':{'latitude':module.LATITUDE,'longitude':module.LONGITUDE},
                 'lut':{'relative_path':'auxiliary/'+module.LUT_NAME,'sha256':'a'*64},
                 'samples':[{'relative_path':'raw/changed.NC','sha256':'b'*64}]}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'registry.json'
            path.write_text(json.dumps({'schema':module.SCHEMA,'sha256':module.content_digest(content),'content':content}))
            with patch.object(module,'digest_file',side_effect=['a'*64,'c'*64]):
                with self.assertRaisesRegex(ValueError,'Source path/hash mismatch'):
                    module.load_registry(Path(tmp),path)
