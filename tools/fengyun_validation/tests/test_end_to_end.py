"""End to end: yes when the blend truly helps, no when it does not, an open answer when it is thin."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from .support import config, paths, pipeline, report, shipped_rule, sources, test_rule

DIRECTORY = Path(tempfile.gettempdir()) / 'fengyun_validation_end_to_end'
SYNTHETIC = sources.synthetic


class ScenarioTests(unittest.TestCase):
    """Three generator settings whose correct verdict is known in advance."""

    @classmethod
    def setUpClass(cls):
        cls.rule = test_rule()
        cls.helpful = pipeline.run(sources.SyntheticCase(days=12, **SYNTHETIC.SCENARIOS['helpful']), cls.rule,
                                   stride_hours=3)
        cls.noisy = pipeline.run(sources.SyntheticCase(days=12, **SYNTHETIC.SCENARIOS['noisy_samples']), cls.rule,
                                 stride_hours=3)
        cls.thin = pipeline.run(sources.SyntheticCase(**SYNTHETIC.SCENARIOS['too_few_days']), shipped_rule(),
                                stride_hours=3)

    def test_a_blend_that_truly_helps_is_called_supported(self):
        result = self.helpful['result']
        self.assertEqual(result['verdict']['verdict'], 'supported')
        primary = result['evidence']['primary']
        self.assertLess(primary['interval'][1], 0)
        self.assertGreater(primary['skill_score'], 0)
        self.assertGreaterEqual(result['evidence']['independent_days'], self.rule['minimum_independent_days'])
        self.assertEqual(result['data']['origins_with_fallback'], 0)

    def test_samples_that_carry_no_skill_do_not_earn_a_supported(self):
        result = self.noisy['result']
        self.assertNotEqual(result['verdict']['verdict'], 'supported')
        self.assertEqual(result['verdict']['verdict'], 'not_supported')
        primary = result['evidence']['primary']
        self.assertGreaterEqual(primary['interval'][1], 0)

    def test_too_few_days_never_produce_a_verdict_either_way(self):
        result = self.thin['result']
        self.assertEqual(result['verdict']['verdict'], 'insufficient_evidence')
        self.assertTrue(any('independent_days' in reason for reason in result['verdict']['reasons']))
        self.assertGreater(result['evidence']['primary']['pairs'], 0)

    def test_every_scenario_labels_its_numbers_as_synthetic(self):
        for bundle in (self.helpful, self.noisy, self.thin):
            self.assertTrue(bundle['result']['run']['synthetic'])
            self.assertIn('synthetic', bundle['result']['run']['mode'])

    def test_the_two_recommended_runs_write_the_same_numbers_twice(self):
        DIRECTORY.mkdir(parents=True, exist_ok=True)
        first = report.write_all(DIRECTORY / 'first', self.helpful, self.rule, 'same command')
        second = report.write_all(DIRECTORY / 'second', self.helpful, self.rule, 'same command')
        self.assertEqual([path.name for path in first], [path.name for path in second])
        for one, other in zip(first, second):
            self.assertEqual(one.name, other.name)
            self.assertEqual(one.read_bytes(), other.read_bytes(), one.name)

    def test_the_command_line_runs_a_whole_validation(self):
        output = DIRECTORY / 'cli'
        if output.exists():
            for path in sorted(output.rglob('*'), reverse=True):
                path.unlink() if path.is_file() else path.rmdir()
        script = paths.TOOL_ROOT / 'run_validation.py'
        command = [sys.executable, str(script), 'synthetic', '--scenario', 'too_few_days',
                   '--out', str(output), '--quiet']
        finished = subprocess.run(command, capture_output=True, text=True, cwd=str(paths.TOOL_ROOT))
        self.assertEqual(finished.returncode, 0, finished.stderr[-2000:])
        summary = json.loads(finished.stdout.strip().splitlines()[-1])
        self.assertEqual(summary['verdict'], 'insufficient_evidence')
        for name in ('result.json', 'report.md', 'per_origin.csv'):
            self.assertTrue((output / name).exists(), name)


if __name__ == '__main__':
    unittest.main()
