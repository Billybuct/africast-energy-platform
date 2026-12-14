"""Evidence filters (lead time, sample window, method, baseline) and the reading of 95% intervals."""
import csv
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.energy_api import register_energy
from server.energy_evidence import apply_filters, evidence, parse_filters, with_reading

METRIC_COLUMNS = ['split', 'method', 'lead_hours', 'target_days', 'n', 'mae_wm2', 'rmse_wm2', 'bias_wm2']
INTERVAL_COLUMNS = ['split', 'lead_hours', 'baseline', 'method', 'target_days', 'improvement_percent',
                    'ci95_low', 'ci95_high', 'bootstrap']


def metric(split, method, lead, mae=100.0):
    return dict(split=split, method=method, lead_hours=lead, target_days=28, n=56, mae_wm2=mae, rmse_wm2=mae + 20, bias_wm2=1.5)


def interval(split, method, lead, baseline, low, high):
    return dict(split=split, lead_hours=lead, baseline=baseline, method=method, target_days=28,
                improvement_percent=(low + high) / 2, ci95_low=low, ci95_high=high, bootstrap='paired target-day blocks')


METRICS = [metric('validation', 'hgb', 48), metric('july_test', 'hgb', 48), metric('july_test', 'hgb', 1),
           metric('july_test', 'lightgbm', 48), metric('august_test', 'lightgbm', 24), metric('august_test', 'smart_persistence', 48)]
INTERVALS = [interval('july_test', 'lightgbm', 48, 'smart_persistence', 1.89, 39.29),
             interval('august_test', 'lightgbm', 48, 'smart_persistence', -5.02, 29.12),
             interval('july_test', 'hgb', 1, 'smart_persistence', -51.6, -3.0),
             interval('july_test', 'hgb', 48, 'nwp_raw', 4.8, 31.0)]


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'research'
        (self.root / 'outputs').mkdir(parents=True)
        sibling = Path(self.temp.name) / 'energy_v2_20261102' / 'outputs'
        sibling.mkdir(parents=True)
        self.write(sibling / 'forecast_metrics.csv', METRIC_COLUMNS, METRICS)
        self.write(sibling / 'day_bootstrap.csv', INTERVAL_COLUMNS, INTERVALS)
        self.app = FastAPI()
        register_energy(self.app, Path(self.temp.name), Path(self.temp.name), lambda request, response=None: 'owner', lambda request: None, None)
        self.app.state.energy.root = self.root
        self.client = TestClient(self.app)

    @staticmethod
    def write(path, columns, rows):
        with path.open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)

    def get(self, **params):
        return self.client.get('/api/energy/evidence', params=params)

    def test_without_filters_everything_is_returned_unchanged(self):
        body = self.get().json()
        self.assertEqual((len(body['forecast_metrics']), len(body['forecast_intervals'])), (6, 4))
        self.assertEqual(body['filters'], {'lead_hours': None, 'split': None, 'method': None, 'baseline': None})
        self.assertEqual(body['forecast_intervals'][0]['ci95_low'], 1.89)

    def test_lead_time_filter_applies_to_metrics_and_intervals(self):
        body = self.get(lead_hours=48).json()
        self.assertEqual({row['lead_hours'] for row in body['forecast_metrics']}, {48.0})
        self.assertEqual(len(body['forecast_metrics']), 4)
        self.assertEqual(len(body['forecast_intervals']), 3)

    def test_sample_window_filter(self):
        body = self.get(split='july_test').json()
        self.assertEqual({row['split'] for row in body['forecast_metrics']}, {'july_test'})
        self.assertEqual({row['split'] for row in body['forecast_intervals']}, {'july_test'})

    def test_method_filter(self):
        body = self.get(method='lightgbm').json()
        self.assertEqual({row['method'] for row in body['forecast_metrics']}, {'lightgbm'})
        self.assertEqual(len(body['forecast_intervals']), 2)

    def test_baseline_filter_only_narrows_intervals(self):
        body = self.get(baseline='nwp_raw').json()
        self.assertEqual(len(body['forecast_metrics']), 6)
        self.assertEqual([(row['method'], row['baseline']) for row in body['forecast_intervals']], [('hgb', 'nwp_raw')])

    def test_filters_combine_as_an_intersection(self):
        body = self.get(lead_hours=48, split='july_test', method='hgb').json()
        self.assertEqual([(r['split'], r['method'], r['lead_hours']) for r in body['forecast_metrics']], [('july_test', 'hgb', 48.0)])
        self.assertEqual(len(body['forecast_intervals']), 1)
        self.assertEqual(body['filters'], {'lead_hours': 48, 'split': 'july_test', 'method': 'hgb', 'baseline': None})

    def test_valid_filter_without_matches_returns_empty_lists(self):
        response = self.get(lead_hours=1, split='validation', method='hgb', baseline='nwp_raw')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['forecast_intervals'], [])

    def test_unknown_filter_values_are_rejected(self):
        for params in ({'lead_hours': 5}, {'lead_hours': 'abc'}, {'split': 'train'}, {'method': '../private'},
                       {'method': 'rule'}, {'baseline': 'rule'}):
            self.assertEqual(self.get(**params).status_code, 422, params)

    def test_intervals_state_their_position_relative_to_zero(self):
        rows = {(r['split'], r['method'], r['lead_hours']): r for r in self.get().json()['forecast_intervals']}
        above = rows[('july_test', 'lightgbm', 48.0)]
        crossing = rows[('august_test', 'lightgbm', 48.0)]
        below = rows[('july_test', 'hgb', 1.0)]
        self.assertEqual((above['interval_position'], above['crosses_zero']), ('above', False))
        self.assertEqual((crossing['interval_position'], crossing['crosses_zero']), ('crosses', True))
        self.assertEqual((below['interval_position'], below['crosses_zero']), ('below', False))
        self.assertIn('includes zero', crossing['reading']['en'])
        self.assertIn('包含0', crossing['reading']['zh'])
        self.assertIn('above zero', above['reading']['en'])
        self.assertIn('worse than the baseline', below['reading']['en'])

    def test_plain_function_matches_the_endpoint(self):
        body = evidence(self.root, lead_hours=24, method='lightgbm')
        self.assertEqual([r['split'] for r in body['forecast_metrics']], ['august_test'])
        self.assertEqual(body['forecast_intervals'], [])


class UnitTests(unittest.TestCase):
    def test_parse_filters_accepts_only_known_values(self):
        self.assertEqual(parse_filters(48, 'july_test', 'hgb', 'nwp_raw'),
                         {'lead_hours': 48, 'split': 'july_test', 'method': 'hgb', 'baseline': 'nwp_raw'})
        for args in ((2,), (None, 'x'), (None, None, 'x'), (None, None, None, 'x'), (True,)):
            with self.assertRaises(ValueError):
                parse_filters(*args)

    def test_boundary_zero_counts_as_crossing(self):
        self.assertEqual(with_reading({'ci95_low': 0.0, 'ci95_high': 5.0})['interval_position'], 'crosses')
        self.assertEqual(with_reading({'ci95_low': -5.0, 'ci95_high': 0.0})['interval_position'], 'crosses')

    def test_rows_without_numeric_limits_are_left_alone(self):
        for row in ({}, {'ci95_low': None, 'ci95_high': 1.0}, {'ci95_low': float('nan'), 'ci95_high': 1.0}, {'ci95_low': True, 'ci95_high': 2.0}):
            self.assertEqual(with_reading(row), row)

    def test_apply_filters_ignores_rows_without_the_key(self):
        rows = [{'lead_hours': 48.0}, {'lead_hours': None}, {}, {'lead_hours': 24.0}]
        self.assertEqual(apply_filters(rows, parse_filters(48), ('lead_hours',)), [{'lead_hours': 48.0}])


if __name__ == '__main__':
    unittest.main()
