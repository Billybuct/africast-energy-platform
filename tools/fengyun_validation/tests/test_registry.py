"""The causality guard: a sample that was not observable at the origin must never be used."""
import copy
import unittest

import pandas as pd

from .support import (ORIGIN, clone, config, document, merged_registry, registry, sample, three_samples)


class RegistryShapeTests(unittest.TestCase):
    def test_merge_sorts_samples_and_records_provenance(self):
        first = document(three_samples())
        second = document([sample(pd.Timestamp('2026-07-04T05:00Z'))])
        merged = registry.merge([first, second])
        self.assertEqual(len(merged['samples']), 4)
        starts = [entry['observation_start_utc'] for entry in merged['samples']]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual(len(merged['source_registries']), 2)
        self.assertEqual(len(merged['registry_sha256']), 64)

    def test_same_sample_in_two_registries_is_merged_once(self):
        one = document(three_samples())
        two = document(three_samples())
        merged = registry.merge([one, two])
        self.assertEqual(len(merged['samples']), 3)

    def test_two_different_samples_with_one_start_are_rejected(self):
        one = document(three_samples())
        other = clone(one)
        other['samples'][0]['ssi_w_m2'] = 700.0
        other['samples'][0]['sha256'] = 'f' * 64
        with self.assertRaises(registry.RegistryError):
            registry.merge([one, other])

    def test_registries_with_different_pixels_are_rejected(self):
        one = document(three_samples())
        two = document(three_samples())
        two['pixel'] = dict(two['pixel'], row_zero_based=1)
        with self.assertRaises(registry.RegistryError):
            registry.merge([one, two])

    def test_inconsistent_sample_timestamps_are_rejected(self):
        broken = document([sample(ORIGIN - pd.Timedelta(minutes=30))])
        broken['samples'][0]['created_utc'] = (ORIGIN - pd.Timedelta(hours=2)).isoformat()
        with self.assertRaises(registry.RegistryError):
            registry.validate_registry(broken)

    def test_synthetic_flag_must_match_the_run(self):
        synthetic = document(three_samples(), synthetic=True)
        registry.validate_registry(synthetic, expect_synthetic=True)
        with self.assertRaises(registry.RegistryError):
            registry.validate_registry(synthetic, expect_synthetic=False)
        with self.assertRaises(registry.RegistryError):
            registry.validate_registry(document(three_samples()), expect_synthetic=True)


class CausalityTests(unittest.TestCase):
    def test_only_samples_available_at_the_origin_are_visible(self):
        merged = merged_registry()
        subset, audit = registry.slice_for_origin(merged, ORIGIN - pd.Timedelta(minutes=45))
        self.assertLessEqual(len(subset['samples']), 3)
        self.assertEqual(audit['eligible'], len(subset['samples']))
        self.assertGreaterEqual(audit['not_yet_available'], 1)
        for entry in subset['samples']:
            self.assertLessEqual(pd.Timestamp(entry['available_time_assumed']), ORIGIN - pd.Timedelta(minutes=45))

    def test_a_sample_available_exactly_at_the_origin_is_visible(self):
        header = document([sample(ORIGIN - pd.Timedelta(minutes=53))])
        merged = registry.merge([header])
        subset, audit = registry.slice_for_origin(merged, ORIGIN)
        self.assertEqual(audit['eligible'], 1)
        self.assertEqual(len(subset['samples']), 1)

    def test_a_leaked_registry_is_rejected_loudly(self):
        """The shape a leak takes: forged availability in the past, observation after the origin."""
        forged = sample(ORIGIN + pd.Timedelta(minutes=30))
        forged['created_utc'] = (ORIGIN - pd.Timedelta(minutes=30)).isoformat()
        forged['available_time_assumed'] = (ORIGIN - pd.Timedelta(minutes=10)).isoformat()
        leaked = document(three_samples() + [forged])
        with self.assertRaises(registry.CausalityError) as caught:
            registry.slice_for_origin(leaked, ORIGIN)
        self.assertIn('after the origin', str(caught.exception))
        # The same document is refused already when it is merged, before any forecast is made.
        with self.assertRaises(registry.RegistryError):
            registry.merge([leaked])

    def test_a_sample_observed_in_the_future_is_rejected(self):
        """An observation that starts after the origin cannot be available before it."""
        leaked = document([sample(ORIGIN + pd.Timedelta(hours=2), available_minutes=10)])
        leaked['samples'][0]['created_utc'] = (ORIGIN - pd.Timedelta(hours=1)).isoformat()
        with self.assertRaises(registry.RegistryError):
            registry.merge([leaked])

    def test_the_subset_hash_changes_with_the_origin(self):
        later = sample(ORIGIN + pd.Timedelta(hours=2), available_minutes=40)
        merged = registry.merge([document(three_samples() + [later])])
        early, _ = registry.slice_for_origin(merged, ORIGIN)
        late, _ = registry.slice_for_origin(merged, ORIGIN + pd.Timedelta(hours=3))
        self.assertEqual(len(early['samples']), 3)
        self.assertEqual(len(late['samples']), 4)
        self.assertNotEqual(early['registry_sha256'], late['registry_sha256'])
        self.assertGreater(len(late['samples']), len(early['samples']))
        self.assertNotEqual(early['registry_sha256'], merged['registry_sha256'])

    def test_an_empty_view_is_still_a_registry(self):
        merged = merged_registry()
        subset, audit = registry.slice_for_origin(merged, ORIGIN - pd.Timedelta(days=1))
        self.assertEqual(subset['samples'], [])
        self.assertEqual(audit['eligible'], 0)
        self.assertEqual(len(subset['registry_sha256']), 64)

    def test_the_trace_is_checked_independently(self):
        merged = merged_registry()
        subset, _ = registry.slice_for_origin(merged, ORIGIN)
        future = copy.deepcopy(subset['samples'])
        for entry in future:
            entry['observation_end_utc'] = (ORIGIN + pd.Timedelta(hours=1)).isoformat()
            entry['created_utc'] = (ORIGIN + pd.Timedelta(hours=2)).isoformat()
            entry['available_time_assumed'] = (ORIGIN + pd.Timedelta(hours=3)).isoformat()
        trace = {'used_samples': future}
        with self.assertRaises(registry.CausalityError):
            registry.check_trace(trace, ORIGIN)
        self.assertEqual(registry.check_trace({'used_samples': subset['samples']}, ORIGIN), 3)

    def test_a_sample_observed_after_the_origin_is_refused_even_when_it_claims_to_be_available_before_it(self):
        """The second condition of the trace check on its own: availability alone must not let a future observation through."""
        merged = merged_registry()
        subset, _ = registry.slice_for_origin(merged, ORIGIN)
        impossible = copy.deepcopy(subset['samples'])
        for entry in impossible:
            entry['observation_end_utc'] = (ORIGIN + pd.Timedelta(minutes=30)).isoformat()
            entry['created_utc'] = (ORIGIN + pd.Timedelta(minutes=40)).isoformat()
            entry['available_time_assumed'] = (ORIGIN - pd.Timedelta(minutes=5)).isoformat()
        with self.assertRaises(registry.CausalityError) as caught:
            registry.check_trace({'used_samples': impossible}, ORIGIN)
        self.assertIn('observation window ends after', str(caught.exception))

    def test_a_fallback_trace_uses_nothing(self):
        self.assertEqual(registry.check_trace({'used_samples': [], 'used': False}, ORIGIN), 0)

    def test_coverage_span_between_samples(self):
        samples = three_samples()
        self.assertAlmostEqual(registry.coverage_minutes(samples), 40.0)
        self.assertEqual(registry.coverage_minutes(samples[:1]), 0.0)


class FrozenRecipeTests(unittest.TestCase):
    """The frozen recipe keeps its own rule; the tool's checks must not contradict it."""

    def test_blend_uses_only_the_sliced_samples(self):
        import numpy as np
        from fengyun_validation import forecasts

        merged = merged_registry()
        subset, _ = registry.slice_for_origin(merged, ORIGIN)
        values, trace = forecasts.candidate_radiation(np.full(48, 300.0), np.full(48, 900.0), ORIGIN, subset)
        self.assertTrue(trace['used'])
        self.assertEqual(len(trace['used_samples']), 3)
        self.assertTrue(np.all(values[6:] == 300.0))
        registry.check_trace(trace, ORIGIN)

    def test_no_registry_yields_the_documented_fallback(self):
        import numpy as np
        from fengyun_validation import forecasts

        values, trace = forecasts.candidate_radiation(np.full(48, 300.0), np.full(48, 900.0), ORIGIN, None)
        self.assertFalse(trace['used'])
        self.assertEqual(trace['fallback_reason'], 'missing_registry')
        self.assertTrue(np.all(values == 300.0))


if __name__ == '__main__':
    unittest.main()
