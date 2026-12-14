"""The written artefacts: valid JSON without NaN, a visible synthetic banner, every file present."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from .support import config, paths, pipeline, report, shipped_rule, sources, test_rule

DIRECTORY = Path(tempfile.gettempdir()) / 'fengyun_validation_report_tests'


class JsonTests(unittest.TestCase):
    def test_absent_numbers_become_null(self):
        payload = report.jsonable({'a': float('nan'), 'b': [1.0, float('inf')], 'c': np.float64(2.5), 'd': np.int64(3)})
        self.assertEqual(payload, {'a': None, 'b': [1.0, None], 'c': 2.5, 'd': 3})

    def test_written_json_cannot_contain_nan(self):
        DIRECTORY.mkdir(parents=True, exist_ok=True)
        path = report.write_json(DIRECTORY / 'nan.json', {'value': float('nan')})
        text = path.read_text(encoding='utf-8')
        self.assertNotIn('NaN', text)
        self.assertEqual(json.loads(text), {'value': None})

    def test_grouping_keeps_long_input_lists_readable(self):
        many = {f'gfs/file_{index}.body': 'a' * 64 for index in range(30)}
        rows = report.input_table(many)
        self.assertEqual(len(rows), 1)
        self.assertIn('30 file(s)', rows[0][0])
        short = {'one': 'b' * 64, 'two': 'c' * 64}
        self.assertEqual(len(report.input_table(short)), 2)


class RunOutputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rule = test_rule()
        cls.case = sources.SyntheticCase(days=4, training_days=3, seed=31)
        cls.bundle = pipeline.run(cls.case, cls.rule, stride_hours=3)
        cls.directory = DIRECTORY / 'synthetic'
        cls.written = report.write_all(cls.directory, cls.bundle, cls.rule,
                                       'python tools/fengyun_validation/run_validation.py synthetic')

    def test_every_expected_file_exists(self):
        names = {path.name for path in self.written}
        for expected in ('result.json', 'per_origin.csv', 'per_origin_lead_pv_power_kw.csv',
                         'per_origin_lead_radiation_w_m2.csv', 'per_lead_mae.csv', 'report.md'):
            self.assertIn(expected, names)
        plots = {path.name for path in (self.directory / 'plots').glob('*.png')}
        self.assertEqual(len(plots), 4)
        for plot in plots:
            self.assertTrue((self.directory / 'plots' / plot).read_bytes().startswith(b'\x89PNG'))

    def test_the_result_is_flagged_synthetic_and_carries_the_rule_hash(self):
        payload = json.loads((self.directory / 'result.json').read_text(encoding='utf-8'))
        self.assertTrue(payload['run']['synthetic'])
        self.assertEqual(payload['decision_rule']['rule_sha256'], self.rule['rule_sha256'])
        self.assertEqual(payload['tool']['code_digest'], paths.tool_digest())
        self.assertTrue(payload['inputs'])
        self.assertIn('verdict', payload)
        self.assertIn('checks', payload['verdict'])

    def test_the_report_shows_the_banner_the_verdict_and_the_rule(self):
        text = (self.directory / 'report.md').read_text(encoding='utf-8')
        self.assertIn(report.BANNER, text)
        self.assertIn(self.bundle['result']['verdict']['verdict'], text)
        self.assertIn(self.rule['rule_sha256'], text)
        self.assertIn('synthetic generator', text)
        self.assertIn('Fallback sensitivity', text)
        self.assertIn('says nothing', text)

    def test_the_csv_files_carry_one_row_per_origin_and_per_pair(self):
        origin_rows = (self.directory / 'per_origin.csv').read_text(encoding='utf-8').strip().split('\n')
        self.assertEqual(len(origin_rows), 1 + len(self.bundle['per_origin']))
        pair_rows = (self.directory / 'per_origin_lead_pv_power_kw.csv').read_text(encoding='utf-8')
        self.assertIn('candidate_used', pair_rows)
        self.assertGreater(len(pair_rows.split('\n')), 50)

    def test_a_real_style_result_has_no_banner(self):
        bundle = dict(self.bundle)
        bundle['result'] = json.loads(json.dumps(report.jsonable(self.bundle['result'])))
        copy = json.loads(json.dumps(bundle['result']))
        copy['run']['synthetic'] = False
        copy['run']['mode'] = 'real'
        copy['data']['origins_with_candidate'] = 0
        copy['tool']['recipe_version'] = 'fy-clear-blend-v1'
        bundle['result'] = copy
        text = report.markdown(bundle, self.rule, 'command')
        self.assertNotIn(report.BANNER, text)
        self.assertIn('baseline pipeline on real data', text)


if __name__ == '__main__':
    unittest.main()
