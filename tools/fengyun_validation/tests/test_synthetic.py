"""The synthetic generator: known truth, controllable skill, reproducible for a seed."""
import unittest

import numpy as np
import pandas as pd

from .support import synthetic


class GeneratorTests(unittest.TestCase):
    def dataset(self, **overrides):
        return synthetic.generate(**dict({'days': 4, 'training_days': 3, 'seed': 11}, **overrides))

    def test_the_same_seed_gives_the_same_series(self):
        first, second = self.dataset(), self.dataset()
        np.testing.assert_array_equal(first.truth_kt, second.truth_kt)
        self.assertEqual(first.input_hashes(), second.input_hashes())
        self.assertEqual(first.mergeable['registry_sha256'], second.mergeable['registry_sha256'])

    def test_a_different_seed_gives_a_different_series(self):
        first, second = self.dataset(), self.dataset(seed=12)
        self.assertFalse(np.array_equal(first.truth_kt, second.truth_kt))

    def test_the_evaluation_window_starts_after_the_training_period(self):
        dataset = self.dataset()
        self.assertEqual(dataset.training_end, dataset.eval_start - pd.Timedelta(hours=1))
        self.assertGreaterEqual(dataset.eval_start, dataset.timeline[3 * 24])
        self.assertAlmostEqual((dataset.eval_end - dataset.eval_start).total_seconds() / 86400, 4 - 1 / 24, places=6)

    def test_training_pairs_are_causal(self):
        dataset = self.dataset()
        kt_nwp, kt_observed = dataset.training_pairs()
        self.assertGreaterEqual(len(kt_nwp), 24)
        self.assertEqual(len(kt_nwp), len(kt_observed))
        self.assertTrue(np.isfinite(kt_nwp).all())
        self.assertTrue(np.isfinite(kt_observed).all())
        window = dataset.timeline[dataset.timeline <= dataset.training_end]
        self.assertLess(window[-1], dataset.eval_start)

    def test_observations_have_the_shape_the_feature_builder_expects(self):
        dataset = self.dataset()
        for column in ('ghi', 'temperature', 'wind', 'zenith', 'clear', 'night_zero_derived'):
            self.assertIn(column, dataset.obs.columns)
        self.assertTrue(dataset.obs.index.tz is not None)
        self.assertTrue((dataset.obs['clear'] >= 0).all())
        self.assertTrue((dataset.obs['ghi'].max() <= 1500).all())
        for column in ('valid_time', 'init_time', 'available_time_assumed', 'shortwave_radiation',
                       'diffuse_radiation', 'cloud_cover', 'temperature_2m', 'wind_speed_10m',
                       'lead_hours', 'interval_minutes'):
            self.assertIn(column, dataset.nwp.columns)

    def test_the_weather_archive_is_issued_twice_a_day(self):
        dataset = self.dataset()
        initials = sorted(dataset.nwp['init_time'].unique())
        self.assertEqual(len(initials), 2 * (3 + 4 + 4))
        gaps = {(b - a) / pd.Timedelta(hours=1) for a, b in zip(initials, initials[1:])}
        self.assertEqual(gaps, {12.0})

    def test_samples_are_consistent_and_marked_synthetic(self):
        dataset = self.dataset()
        document = dataset.registry_document
        self.assertTrue(document['synthetic'])
        self.assertGreater(len(document['samples']), 300)
        for entry in document['samples'][:20]:
            self.assertEqual(entry['dqf'], 3)
            self.assertEqual(entry['quality_status'], 'good')
            created = pd.Timestamp(entry['created_utc'])
            available = pd.Timestamp(entry['available_time_assumed'])
            self.assertEqual((available - created), pd.Timedelta(minutes=30))
            self.assertLessEqual(pd.Timestamp(entry['observation_end_utc']), created)
            self.assertTrue(0 <= entry['ssi_w_m2'] <= 1500)

    def test_sample_bias_shifts_the_samples(self):
        plain = self.dataset()
        biased = self.dataset(sample_bias=0.3)
        average = lambda document: sum(entry['ssi_w_m2'] for entry in document['samples']) / len(document['samples'])
        self.assertGreater(average(biased.registry_document), average(plain.registry_document) + 50.0)

    def test_missing_truth_creates_holes(self):
        step = self.dataset(missing_truth_fraction=0.2)
        plain = self.dataset()
        self.assertTrue(step.obs['ghi'].isna().any())
        self.assertFalse(plain.obs['ghi'].isna().any())

    def test_sample_noise_changes_the_samples_but_not_the_truth(self):
        quiet = self.dataset()
        loud = self.dataset(sample_noise=0.5)
        np.testing.assert_array_equal(quiet.truth_kt, loud.truth_kt)
        self.assertNotEqual(quiet.mergeable['registry_sha256'], loud.mergeable['registry_sha256'])

    def test_parameters_are_validated(self):
        with self.assertRaises(ValueError):
            synthetic.parameters(dayz=3)
        with self.assertRaises(ValueError):
            synthetic.parameters(kt_phi=1.0)
        with self.assertRaises(ValueError):
            synthetic.parameters(sample_noise=-1.0)
        with self.assertRaises(ValueError):
            synthetic.parameters(sample_bias=4.0)

    def test_the_scenarios_are_different_from_each_other(self):
        self.assertNotEqual(synthetic.SCENARIOS['helpful']['sample_noise'],
                            synthetic.SCENARIOS['noisy_samples']['sample_noise'])
        self.assertLess(synthetic.SCENARIOS['too_few_days']['days'], 10)


if __name__ == '__main__':
    unittest.main()
