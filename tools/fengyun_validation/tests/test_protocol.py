"""The training-manifest overlap: it must be found and it must be impossible to miss in the report."""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from .support import pipeline, protocol, report, sources, test_rule

MANIFEST = {
    'splits': {
        'train': {'origin_first': '2026-05-03 00:00:00+00:00', 'origin_last': '2026-05-31 12:00:00+00:00'},
        'validation': {'origin_first': '2026-06-01 00:00:00+00:00', 'origin_last': '2026-06-15 12:00:00+00:00'},
        'september_test': {'origin_first': '2026-09-01 00:00:00+00:00', 'origin_last': '2026-09-10 12:00:00+00:00'},
    }
}
DIRECTORY = Path(tempfile.gettempdir()) / 'fengyun_validation_protocol_tests'


def write_manifest(payload=MANIFEST):
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    path = DIRECTORY / 'training_manifest.json'
    path.write_text(json.dumps(payload), encoding='utf-8')
    return path


class OverlapTests(unittest.TestCase):
    def test_a_window_inside_the_training_period_is_flagged(self):
        result = protocol.overlap('2026-05-10T00:00:00Z', '2026-05-20T00:00:00Z', manifest=MANIFEST,
                                  path=write_manifest())
        self.assertTrue(result['checked'])
        self.assertTrue(result['affects_independence'])
        self.assertIn('fitted or selected', result['warning'])
        self.assertEqual([item['split'] for item in result['overlaps']], ['train'])
        self.assertEqual(result['overlaps'][0]['overlap_days'], 11)
        self.assertEqual(result['overlaps'][0]['kind'], 'fitted')

    def test_a_window_over_the_validation_period_is_also_flagged(self):
        result = protocol.overlap('2026-06-01T00:00:00Z', '2026-06-30T00:00:00Z', manifest=MANIFEST,
                                  path=write_manifest())
        self.assertTrue(result['affects_independence'])
        self.assertEqual([item['split'] for item in result['overlaps']], ['validation'])

    def test_a_window_touching_several_splits_lists_them_all(self):
        result = protocol.overlap('2026-05-01T00:00:00Z', '2026-06-30T00:00:00Z', manifest=MANIFEST,
                                  path=write_manifest())
        self.assertEqual([item['split'] for item in result['overlaps']], ['train', 'validation'])
        self.assertIn('train', result['warning'])
        self.assertIn('validation', result['warning'])

    def test_a_held_out_test_period_is_noted_but_does_not_end_independence(self):
        result = protocol.overlap('2026-09-02T00:00:00Z', '2026-09-20T00:00:00Z', manifest=MANIFEST,
                                  path=write_manifest())
        self.assertFalse(result['affects_independence'])
        self.assertIsNone(result['warning'])
        self.assertIn('held-out test', result['note'])
        self.assertEqual(result['overlaps'][0]['kind'], 'held_out_test')

    def test_a_window_outside_every_period_says_so(self):
        result = protocol.overlap('2026-10-01T00:00:00Z', '2026-10-31T00:00:00Z', manifest=MANIFEST,
                                  path=write_manifest())
        self.assertTrue(result['checked'])
        self.assertEqual(result['overlaps'], [])
        self.assertEqual(result['overlapping_days'], 0)
        self.assertIn('does not overlap', result['note'])

    def test_boundaries_are_inclusive(self):
        result = protocol.overlap('2026-05-31T00:00:00Z', '2026-06-01T00:00:00Z', manifest=MANIFEST,
                                  path=write_manifest())
        self.assertEqual([item['split'] for item in result['overlaps']], ['train', 'validation'])

    def test_a_missing_manifest_is_reported_and_not_fatal(self):
        result = protocol.overlap('2026-05-01T00:00:00Z', '2026-06-30T00:00:00Z',
                                  path=DIRECTORY / 'not_there.json')
        self.assertFalse(result['checked'])
        self.assertIsNone(result['warning'])
        self.assertIn('not found', result['note'])

    def test_the_real_manifest_is_read_and_hashed(self):
        result = protocol.overlap('2026-05-01T00:00:00Z', '2026-06-30T00:00:00Z')
        self.assertTrue(result['checked'])
        self.assertTrue(result['affects_independence'])
        self.assertEqual(len(result.get('manifest_sha256')), 64)
        names = {item['split'] for item in result['overlaps']}
        self.assertIn('train', names)
        self.assertIn('validation', names)


class ReportWarningTests(unittest.TestCase):
    def bundle(self, overlap):
        record = {'origin_utc': '2026-05-10T06:00:00Z', 'day': '2026-05-10', 'candidate_used': True,
                  'fallback_reason': None, 'recipe_version': 'fy-clear-blend-v1', 'registry_audit': {'eligible': 3},
                  'weights': [0.4] * 48, 'nwp_init_time': '2026-05-09T18:00:00Z',
                  'filled_hours': {'nwp_corrected': 0, 'nwp_raw': 0, 'smart_persistence': 0},
                  'used_samples': 3, 'leads': {}}
        statistics = pipeline.statistics([record], test_rule())
        result = {'run': {'mode': 'real', 'case': 'x', 'synthetic': False,
                          'evaluation_window': {'start': '2026-05-01T00:00:00+00:00',
                                                'end': '2026-06-30T00:00:00+00:00'},
                          'origins_selected': 0, 'origins_evaluated': 0, 'origin_stride_hours': 3},
                  'tool': {'code_digest': 'a' * 64, 'recipe_version': 'fy-clear-blend-v1'},
                  'inputs': {}, 'decision_rule': test_rule(), 'data': {
                      'origins_evaluated': 0, 'origins_with_candidate': 0, 'origins_with_fallback': 0,
                      'fallback_reasons': {}, 'skipped_origins': {}, 'independent_days_short_window': 0,
                      'independent_days_long_window': 0, 'independent_days_with_candidate': 0,
                      'samples_visible_per_origin_mean': 0.0, 'samples_used_per_origin_mean': 0.0,
                      'mean_weight_lead_1': 0.0, 'filled_hours': {}, 'pairs_excluded_below_reference': {},
                      'minimum_reference': {}, 'origins_dropped_for_coverage': {}},
                  'metrics': {metric: {'per_lead': statistics['per_lead'][metric].to_dict(orient='records'),
                                       'windows': statistics['window_mae'][metric],
                                       'paired': statistics['paired'][metric]}
                              for metric in ('pv_power_kw', 'radiation_w_m2')},
                  'protocol_overlap': overlap,
                  'verdict': {'verdict': 'insufficient_evidence', 'checks': [], 'reasons': []},
                  'headline': 'x', 'evidence': {'primary': {'difference': 0.0, 'interval': [0.0, 0.0], 'pairs': 0}},
                  'notes': []}
        return {'result': result, 'per_lead': statistics['per_lead'], 'daily': statistics['daily'],
                'per_origin': pd.DataFrame(), 'tables': statistics['tables'], 'paired': statistics['paired'],
                'window_mae': statistics['window_mae'], 'dropped_origins_for_coverage': {},
                'excluded_below_reference': {}}

    def test_the_warning_is_at_the_top_of_the_report(self):
        overlap = protocol.overlap('2026-05-01T00:00:00Z', '2026-06-30T00:00:00Z', manifest=MANIFEST,
                                   path=write_manifest())
        text = report.markdown(self.bundle(overlap), test_rule(), 'command')
        self.assertIn('WARNING - the evaluation window overlaps', text)
        self.assertIn('`train` (fitted)', text)
        self.assertLess(text.index('WARNING'), text.index('## Verdict'))

    def test_a_held_out_test_overlap_is_a_note_not_a_warning(self):
        overlap = protocol.overlap('2026-09-02T00:00:00Z', '2026-09-20T00:00:00Z', manifest=MANIFEST,
                                   path=write_manifest())
        text = report.markdown(self.bundle(overlap), test_rule(), 'command')
        self.assertIn('**Note -', text)
        self.assertNotIn('WARNING - the evaluation window overlaps', text)

    def test_the_run_line_always_says_whether_it_was_checked(self):
        overlap = protocol.overlap('2026-05-01T00:00:00Z', '2026-06-30T00:00:00Z', manifest=MANIFEST,
                                   path=write_manifest())
        text = report.markdown(self.bundle(overlap), test_rule(), 'command')
        self.assertIn('trained baseline periods: checked against the training manifest', text)


class PipelineOverlapTests(unittest.TestCase):
    def test_a_run_inside_the_training_period_carries_the_warning(self):
        # A synthetic series placed on the trained model's training days: the run must say so.
        case = sources.SyntheticCase(start='2026-05-01T00:00:00Z', days=4, training_days=3, seed=43)
        result = pipeline.run(case, test_rule(), stride_hours=3)['result']
        overlap = result['protocol_overlap']
        self.assertTrue(overlap['affects_independence'])
        self.assertTrue(overlap['warning'])
        self.assertTrue(any('MODEL PROTOCOL' in note for note in result['notes']))
        self.assertEqual(overlap['overlaps'][0]['split'], 'train')

    def test_a_run_carries_the_overlap_block(self):
        case = sources.SyntheticCase(days=3, training_days=3, seed=41)
        result = pipeline.run(case, test_rule(), stride_hours=3)['result']
        self.assertIn('protocol_overlap', result)
        self.assertTrue(result['protocol_overlap']['checked'])
        self.assertEqual(result['protocol_overlap']['overlaps'], [])
        self.assertTrue(any('MODEL PROTOCOL' in note for note in result['notes']))


if __name__ == '__main__':
    unittest.main()
