"""The pipeline: identical to the frozen runtime, causal per origin, and stable over reruns."""
import unittest

import json

import numpy as np
import pandas as pd

from .support import paths, sources, test_rule

from fengyun_validation import forecasts, pipeline, registry, report

paths.research_path()

import run_energy  # noqa: E402  (frozen runtime, used as the reference implementation)

REAL_START = '2026-05-01T00:00:00Z'
REAL_END = '2026-05-03T00:00:00Z'


class RealDataPlumbingTests(unittest.TestCase):
    """The tool must not invent its own numbers: it must reproduce ``run_energy.forecast_pv``."""

    @classmethod
    def setUpClass(cls):
        cls.case = sources.RealCase(REAL_START, REAL_END)
        cls.origin = pd.Timestamp('2026-05-02T06:00:00Z')

    def frozen(self, method):
        values, missing = run_energy.forecast_pv(self.case.obs, self.case.nwp, self.case.sat, self.case.models,
                                                 self.origin, method)
        return np.asarray(values, dtype=float), missing

    def test_every_baseline_matches_the_frozen_forecast(self):
        baseline = forecasts.baseline_radiation(self.case.obs, self.case.nwp, self.case.sat, self.origin,
                                                self.case.corrector)
        temperature = baseline['matrix'][:, 18]
        wind = baseline['matrix'][:, 19]
        for method in forecasts.BASELINES:
            expected, _ = self.frozen(method)
            quarter, _ = forecasts.hourly_power(baseline['radiation'][method], self.origin, temperature, wind)
            np.testing.assert_allclose(quarter, expected, rtol=0, atol=1e-9, err_msg=method)

    def test_the_candidate_matches_the_frozen_fallback_path(self):
        """Without a registry the frozen runtime falls back; the tool must produce the same curve."""
        baseline = forecasts.baseline_radiation(self.case.obs, self.case.nwp, self.case.sat, self.origin,
                                                self.case.corrector)
        candidate, trace = forecasts.candidate_radiation(baseline['radiation']['nwp_corrected'], baseline['clear'],
                                                         self.origin, None)
        self.assertFalse(trace['used'])
        self.assertEqual(trace['fallback_reason'], 'missing_registry')
        np.testing.assert_array_equal(candidate, baseline['radiation']['nwp_corrected'])

    def test_the_real_case_has_no_registry_by_default(self):
        self.assertIsNone(self.case.registry)
        self.assertFalse(self.case.synthetic)
        hashes = self.case.input_hashes()
        self.assertIn('models/trained_models.joblib', hashes)
        self.assertIn('research/features.py', hashes)
        self.assertTrue(all(len(value) == 64 for value in hashes.values()))


class SyntheticPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = sources.SyntheticCase(days=4, training_days=3, seed=21)

    def test_candidate_uses_samples_and_keeps_the_baseline_after_six_hours(self):
        origin = next(iter(pipeline.select_origins(self.case, test_rule())))
        record = pipeline.one_origin(self.case, origin)
        self.assertTrue(record['candidate_used'])
        self.assertIsNone(record['fallback_reason'])
        self.assertGreaterEqual(record['registry_audit']['eligible'], 3)
        self.assertEqual(record['recipe_version'], 'fy-clear-blend-v1')
        self.assertEqual(len(record['leads']), 48)
        self.assertTrue(all(weight == 0.0 for weight in record['weights'][6:]))
        self.assertGreater(record['weights'][0], 0.0)

    def test_the_truth_is_the_observed_value_not_the_forecast(self):
        origin = next(iter(pipeline.select_origins(self.case, test_rule())))
        record = pipeline.one_origin(self.case, origin)
        observed = self.case.obs.at[origin + pd.Timedelta(hours=1), 'ghi']
        self.assertAlmostEqual(record['leads'][1]['truth']['radiation_w_m2'], float(observed), places=6)

    def test_without_a_registry_the_run_says_so(self):
        self.case.registry = None
        try:
            origin = next(iter(pipeline.select_origins(self.case, test_rule())))
            record = pipeline.one_origin(self.case, origin)
        finally:
            self.case = sources.SyntheticCase(days=4, training_days=3, seed=21)
        self.assertFalse(record['candidate_used'])
        self.assertEqual(record['fallback_reason'], 'missing_registry')

    def test_origins_are_daytime_and_respect_the_stride(self):
        rule = test_rule()
        origins = pipeline.select_origins(self.case, rule, stride_hours=3)
        self.assertGreater(len(origins), 3)
        for origin in origins:
            self.assertGreaterEqual(float(self.case.obs.at[origin, 'clear']), 50.0)
        gaps = {(b - a) / pd.Timedelta(hours=1) for a, b in zip(origins, origins[1:])}
        self.assertTrue(all(gap % 3 == 0 for gap in gaps))
        limited = pipeline.select_origins(self.case, rule, stride_hours=3, day_limit=2)
        self.assertEqual(len({moment.date() for moment in limited}), 2)

    def test_a_doctored_registry_stops_the_run(self):
        forged = dict(self.case.registry)
        samples = [dict(entry) for entry in forged['samples']]
        victim = samples[-1]  # observed near the end of the window, so every origin comes before it
        start = pd.Timestamp(self.case.eval_start)
        victim['created_utc'] = (start - pd.Timedelta(minutes=30)).isoformat()
        victim['available_time_assumed'] = (start - pd.Timedelta(minutes=10)).isoformat()
        forged['samples'] = samples
        original = self.case.registry
        self.case.registry = forged
        try:
            with self.assertRaises(registry.CausalityError):
                pipeline.run(self.case, test_rule(), stride_hours=3, day_limit=2)
        finally:
            self.case.registry = original

    def test_the_pipeline_verifies_what_the_recipe_claims_to_have_used(self):
        """A trace that names a sample from the future must stop the run, whoever wrote the trace."""
        from unittest import mock

        case = sources.SyntheticCase(days=4, training_days=3, seed=23)
        origin = next(iter(pipeline.select_origins(case, test_rule())))
        real = forecasts.candidate_radiation

        def forged(baseline, clear, moment, document):
            values, trace = real(baseline, clear, moment, document)
            if trace['used']:
                sample = dict(trace['used_samples'][0])
                moment = pd.Timestamp(moment)
                sample['observation_end_utc'] = (moment + pd.Timedelta(hours=1)).isoformat()
                sample['created_utc'] = (moment + pd.Timedelta(hours=2)).isoformat()
                sample['available_time_assumed'] = (moment + pd.Timedelta(hours=3)).isoformat()
                trace['used_samples'] = [sample]
            return values, trace

        with mock.patch.object(forecasts, 'candidate_radiation', forged):
            with self.assertRaises(registry.CausalityError):
                pipeline.one_origin(case, origin)

    def test_a_run_reaches_a_verdict_and_stays_reproducible(self):
        rule = test_rule()
        first = pipeline.run(self.case, rule, stride_hours=3)
        second = pipeline.run(self.case, rule, stride_hours=3)
        self.assertEqual(first['result']['verdict'], second['result']['verdict'])
        self.assertEqual(first['result']['data'], second['result']['data'])
        # Compared through the JSON form, because absent numbers are written as null and NaN never
        # equals itself; two runs must still agree exactly.
        self.assertEqual(json.dumps(report.jsonable(first['result']['metrics']), sort_keys=True),
                         json.dumps(report.jsonable(second['result']['metrics']), sort_keys=True))
        self.assertIn(first['result']['verdict']['verdict'],
                      ('supported', 'not_supported', 'insufficient_evidence'))
        table = first['tables']['pv_power_kw']
        self.assertGreater(len(table), 50)
        self.assertTrue((table['lead'].min(), table['lead'].max()) == (1, 48))
        self.assertIn('origins_with_candidate', first['result']['data'])

    def test_the_run_reports_fallbacks_instead_of_hiding_them(self):
        case = sources.SyntheticCase(days=4, training_days=3, seed=22)
        case.registry = registry.merge([{'samples': [], 'synthetic': True}], synthetic=True)
        result = pipeline.run(case, test_rule(), stride_hours=3)['result']
        self.assertEqual(result['data']['origins_with_candidate'], 0)
        self.assertEqual(result['verdict']['verdict'], 'insufficient_evidence')
        self.assertIn('insufficient_eligible_samples', result['data']['fallback_reasons'])
        self.assertTrue(any('never used a satellite sample' in note for note in result['notes']))


class ReferenceValueTests(unittest.TestCase):
    def test_power_conversion_masks_missing_radiation(self):
        ghi = np.full(48, 800.0)
        ghi[10] = np.nan
        quarter, hourly = forecasts.hourly_power(ghi, pd.Timestamp('2026-07-05T04:00Z'), np.full(48, 27.0),
                                                np.full(48, 5.0))
        self.assertTrue(np.isnan(hourly[10]))
        self.assertTrue(np.isfinite(hourly[5]))
        self.assertEqual(len(quarter), 192)

    def test_a_wrong_length_is_refused(self):
        with self.assertRaises(ValueError):
            forecasts.hourly_power(np.full(47, 800.0), pd.Timestamp('2026-07-05T04:00Z'), np.full(47, 27.0),
                                   np.full(47, 5.0))


if __name__ == '__main__':
    unittest.main()
