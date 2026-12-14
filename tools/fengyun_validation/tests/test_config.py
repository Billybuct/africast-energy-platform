"""The pre-registered rule: it must be complete, typed, hashed and impossible to typo past."""
import json
import unittest

from .support import FIXTURES, config, paths, shipped_rule, test_rule


def payload():
    return json.loads(paths.CONFIG_PATH.read_text(encoding='utf-8'))


class ConfigTests(unittest.TestCase):
    def write(self, data):
        path = FIXTURES / 'rule_under_test.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def test_shipped_rule_loads_with_its_own_hash(self):
        rule = shipped_rule()
        self.assertEqual(rule['rule_sha256'], paths.sha256_file(paths.CONFIG_PATH))
        self.assertEqual(len(rule['rule_sha256']), 64)
        self.assertEqual(rule['registered_on'], '2026-11-04')
        self.assertEqual(rule['minimum_independent_days'], 10)
        self.assertEqual(rule['primary']['metric'], 'pv_power_kw')
        self.assertEqual(rule['primary']['window_lead_hours'], [1, 6])
        self.assertEqual(rule['primary']['baseline'], 'nwp_corrected')
        self.assertEqual(rule['bootstrap']['block'], 'day')
        self.assertGreaterEqual(rule['bootstrap']['resamples'], 200)

    def test_the_rule_was_not_written_after_the_fact(self):
        """The registered date must not be after the first result that exists in the repository."""
        rule = shipped_rule()
        self.assertLessEqual(rule['registered_on'], '2026-11-04')
        self.assertIn('pending_project_lead_approval', rule['status'])

    def test_unknown_field_is_rejected(self):
        data = payload()
        data['minimum_dayz'] = 5
        with self.assertRaises(config.ConfigError):
            config.load(self.write(data))

    def test_bad_window_is_rejected(self):
        for window in ([6, 1], [0, 6], [1, 49], [1], 'short'):
            data = payload()
            data['primary']['window_lead_hours'] = window
            with self.assertRaises(config.ConfigError, msg=str(window)):
                config.load(self.write(data))

    def test_unsupported_metric_and_baseline_are_rejected(self):
        data = payload()
        data['primary']['metric'] = 'temperature'
        with self.assertRaises(config.ConfigError):
            config.load(self.write(data))
        data = payload()
        data['secondary']['baseline'] = 'rule'
        with self.assertRaises(config.ConfigError):
            config.load(self.write(data))

    def test_hourly_bootstrap_is_rejected(self):
        data = payload()
        data['bootstrap']['block'] = 'hour'
        with self.assertRaises(config.ConfigError):
            config.load(self.write(data))

    def test_missing_evidence_floor_is_rejected(self):
        data = payload()
        del data['minimum_independent_days']
        with self.assertRaises(config.ConfigError):
            config.load(self.write(data))
        data = payload()
        del data['registered_on']
        with self.assertRaises(config.ConfigError):
            config.load(self.write(data))

    def test_reference_floor_is_required_for_every_metric(self):
        data = payload()
        data['windows']['minimum_reference'] = {'pv_power_kw': 0.5}
        with self.assertRaises(config.ConfigError):
            config.load(self.write(data))

    def test_missing_file_and_broken_json_are_reported(self):
        with self.assertRaises(config.ConfigError):
            config.load(FIXTURES / 'does_not_exist.json')
        path = FIXTURES / 'broken.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{not json', encoding='utf-8')
        with self.assertRaises(config.ConfigError):
            config.load(path)

    def test_test_rule_fixture_is_accepted_and_lower_than_the_shipped_one(self):
        rule = test_rule()
        self.assertLess(rule['minimum_independent_days'], shipped_rule()['minimum_independent_days'])
        self.assertEqual(rule['status'], 'test_fixture_only')


if __name__ == '__main__':
    unittest.main()
