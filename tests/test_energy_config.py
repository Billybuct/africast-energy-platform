"""Facility configuration identity recorded with each plan and the same-condition comparison of two plans."""
import copy
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from server.energy import SPEC_FOLDER, EnergyService
from server.energy_config import compare_plans, configuration_record
from server.main import create_app
from test_energy_review import SPEC, SPEC_FILE, good_packet, good_rows

ORIGIN = {'Origin': 'http://testserver'}
CASE = {'case_id': 'amitie_07_04'}


def record(plan_id='a' * 36, config='hash-1', **top):
    """A plan record as the service returns it, reduced to what a comparison reads."""
    packet = good_packet()
    packet.update(top)
    configuration = {'recorded': True, 'version': '0.1-design', 'sha256': config} if config else {'recorded': False}
    return {'id': plan_id, 'packet': packet, 'configuration': configuration}


class ConfigurationRecordTests(unittest.TestCase):
    REFERENCE = {'file': 'case_spec.json', 'case_id': 'SC-1', 'version': '1', 'sha256': 'abc'}

    def test_record_carries_identity_hash_parameters_and_the_case_status(self):
        config = configuration_record(SPEC, self.REFERENCE)
        self.assertEqual((config['config_id'], config['version'], config['sha256'], config['source_file']), ('SC-1', '1', 'abc', 'case_spec.json'))
        self.assertEqual(config['parameters'], SPEC['simulation_parameters'])
        self.assertEqual((config['case_type'], config['live_control_enabled']), ('research_reference_not_customer_deployment', False))

    def test_without_parameters_or_a_hash_there_is_no_record(self):
        for spec, reference in ((None, self.REFERENCE), ({}, self.REFERENCE), ({'simulation_parameters': 5}, self.REFERENCE),
                                (SPEC, None), (SPEC, {}), (SPEC, {**self.REFERENCE, 'sha256': ''}), (SPEC, 'x')):
            self.assertIsNone(configuration_record(spec, reference))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / 'energy.sqlite3'
        # a private copy of the case specification, so tests can change it
        self.root = Path(self.temp.name) / 'cases' / 'energy'
        self.root.mkdir(parents=True)
        (self.root / 'operating_windows.json').write_text('[{"name": "amitie_07_04"}]', encoding='utf-8')
        folder = self.root.parent / SPEC_FOLDER
        folder.mkdir()
        self.spec_path = folder / 'case_spec.json'
        shutil.copy(SPEC_FILE, self.spec_path)
        self.snapshot = good_packet()
        self.service = EnergyService(self.db, runner=lambda payload: copy.deepcopy(self.snapshot), root=self.root)

    def plan(self, actor='alice'):
        return self.service.calculate(actor, CASE)

    def change_spec(self, **battery):
        spec = json.loads(self.spec_path.read_text(encoding='utf-8'))
        spec['simulation_parameters']['battery'].update(battery)
        spec['version'] = '0.2-test'
        self.spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding='utf-8')

    def test_a_plan_records_the_configuration_it_was_calculated_with(self):
        plan = self.plan()
        config = plan['configuration']
        self.assertTrue(config['recorded'])
        self.assertEqual((config['config_id'], config['version'], config['source_file']), ('SC-PRASLIN-OFFGRID-001', '0.1-design', 'case_spec.json'))
        self.assertEqual(config['sha256'], hashlib.sha256(self.spec_path.read_bytes()).hexdigest())
        self.assertEqual(config['parameters'], SPEC['simulation_parameters'])
        self.assertEqual((config['matches_current'], config['live_control_enabled'], config['case_type']),
                         (True, False, 'research_reference_not_customer_deployment'))
        self.assertEqual(plan['review_source'], {'file': 'case_spec.json', 'case_id': 'SC-PRASLIN-OFFGRID-001', 'version': '0.1-design', 'sha256': config['sha256']})

    def test_the_record_is_written_once_and_survives_a_changed_specification(self):
        first = self.plan()
        self.change_spec(nominal_energy_kwh=1200)
        second = self.plan()
        reread = self.service.get_plan('alice', first['id'])
        self.assertEqual(reread['configuration']['sha256'], first['configuration']['sha256'])
        self.assertEqual(reread['configuration']['parameters']['battery']['nominal_energy_kwh'], 1100)
        self.assertFalse(reread['configuration']['matches_current'])
        self.assertEqual((second['configuration']['version'], second['configuration']['matches_current']), ('0.2-test', True))
        self.assertNotEqual(first['configuration']['sha256'], second['configuration']['sha256'])

    def test_review_items_are_checked_against_the_recorded_configuration_not_the_current_file(self):
        first = self.plan()
        self.change_spec(nominal_energy_kwh=1200)
        second = self.plan()
        states = lambda plan: {item['id']: item['state'] for item in plan['review_items']}
        self.assertEqual(states(self.service.get_plan('alice', first['id']))['parameter_source'], 'passed')
        self.assertEqual(states(second)['parameter_source'], 'failed')
        self.assertEqual(second['review_source']['version'], '0.2-test')

    def test_a_specification_that_changes_during_the_calculation_is_refused_and_nothing_is_stored(self):
        def runner(payload):
            self.change_spec(nominal_energy_kwh=900)
            return copy.deepcopy(self.snapshot)
        service = EnergyService(Path(self.temp.name) / 'racing.sqlite3', runner=runner, root=self.root)
        with self.assertRaises(RuntimeError):
            service.calculate('alice', CASE)
        with closing(sqlite3.connect(service.path)) as db:
            counts = [db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in ('energy_plans', 'energy_plan_configs')]
        self.assertEqual(counts, [0, 0])

    def test_a_missing_specification_still_calculates_and_says_the_configuration_is_unrecorded(self):
        self.spec_path.unlink()
        plan = self.plan()
        self.assertEqual(plan['configuration'], {'recorded': False})
        self.assertIsNone(plan['review_source'])

    def test_plans_from_before_configurations_were_recorded_stay_readable(self):
        plan = self.plan()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute('DROP TABLE energy_plan_configs')
            db.commit()
        restarted = EnergyService(self.db, runner=lambda payload: self.snapshot, root=self.root)
        legacy = restarted.get_plan('alice', plan['id'])
        self.assertEqual(legacy['configuration'], {'recorded': False})
        self.assertEqual(legacy['review_source']['version'], '0.1-design')
        self.assertEqual({item['id']: item['state'] for item in legacy['review_items']}['parameter_source'], 'passed')

    def test_the_configuration_record_is_owner_scoped_and_not_part_of_the_numerical_snapshot(self):
        plan = self.plan()
        with closing(sqlite3.connect(self.db)) as db:
            stored = db.execute('SELECT packet FROM energy_plans WHERE id=?', (plan['id'],)).fetchone()[0]
        self.assertNotIn('simulation_parameters', stored)
        self.assertEqual(json.loads(stored), self.snapshot)
        with self.assertRaises(KeyError):
            self.service.get_plan('bob', plan['id'])

    def test_comparison_of_two_plans_of_the_same_conditions(self):
        first = self.plan()
        self.snapshot = good_packet()
        self.snapshot['input']['method'] = 'hgb'
        self.snapshot['plan']['cost_usd_48h'] = 90.0
        second = self.plan()
        result = self.service.compare('alice', first['id'], second['id'])
        self.assertTrue(result['same_condition'], result['differing'])
        self.assertEqual(result['differing'], [])
        self.assertEqual(result['methods'], {'a': 'nwp_corrected', 'b': 'hgb'})
        self.assertEqual(result['metrics']['cost_usd_48h'], {'a': 100.0, 'b': 90.0, 'difference': -10.0})

    def test_a_changed_configuration_makes_plans_incomparable(self):
        first = self.plan()
        self.change_spec(nominal_energy_kwh=1200)
        second = self.plan()
        result = self.service.compare('alice', first['id'], second['id'])
        self.assertFalse(result['same_condition'])
        self.assertEqual(result['differing'], ['configuration'])
        self.assertEqual(next(c for c in result['checks'] if c['name'] == 'configuration')['a']['version'], '0.1-design')

    def test_comparison_is_owner_scoped(self):
        mine, theirs = self.plan('alice'), self.plan('bob')
        with self.assertRaises(KeyError):
            self.service.compare('alice', mine['id'], theirs['id'])
        with self.assertRaises(KeyError):
            self.service.compare('alice', mine['id'], '0' * 36)
        self.assertTrue(self.service.compare('alice', mine['id'], mine['id'])['same_condition'])


class ComparisonTests(unittest.TestCase):
    def differing(self, other):
        result = compare_plans(record('a' * 36), other)
        return result['same_condition'], result['differing']

    def test_identical_conditions_are_the_same_condition(self):
        self.assertEqual(self.differing(record('b' * 36)), (True, []))

    def test_every_condition_is_checked_on_its_own(self):
        def changed(**top):
            return record('b' * 36, **top)

        def inputs(**values):
            other = record('b' * 36)
            other['packet']['input'].update(values)
            return other

        def assumptions(**values):
            other = record('b' * 36)
            other['packet']['assumptions'].update(values)
            return other
        cases = {
            'window': (inputs(case_id='amitie_07_19'), {'window'}),
            'window origin': (changed(origin='2026-07-05T00:00:00+04:00'), {'window'}),
            'load_factor': (inputs(load_factor=1.2), {'load_factor'}),
            'initial_soc': (inputs(initial_soc=0.5), {'initial_soc'}),
            'terminal_soc': (assumptions(terminal_soc=0.5), {'terminal_soc', 'assumptions'}),
            'fuel price': (assumptions(fuel_usd_l=1.5), {'cost_assumptions', 'assumptions'}),
            'wear cost': (assumptions(battery_wear_usd_kwh=0.1), {'cost_assumptions', 'assumptions'}),
            'other assumption': (assumptions(pv_ac_kw=250), {'assumptions'}),
            'configuration': (record('b' * 36, config='hash-2'), {'configuration'}),
        }
        for name, (other, expected) in cases.items():
            same, differing = self.differing(other)
            self.assertFalse(same, name)
            self.assertEqual(set(differing), expected, name)

    def test_a_window_without_a_case_or_origin_is_never_the_same(self):
        a, b = record(), record('b' * 36)
        for plan in (a, b):
            plan['packet'].pop('origin')
            plan['packet']['input'].pop('case_id')
        self.assertIn('window', compare_plans(a, b)['differing'])

    def test_the_method_may_differ(self):
        other = record('b' * 36)
        other['packet']['input']['method'] = 'lightgbm'
        self.assertTrue(compare_plans(record(), other)['same_condition'])

    def test_the_timeline_must_be_complete_and_identical(self):
        short = record('b' * 36)
        short['packet']['plan']['hourly'] = good_rows()[:47]
        self.assertEqual(self.differing(short), (False, ['timeline']))
        shifted = record('b' * 36)
        shifted['packet']['plan']['hourly'] = [{**row, 'time': row['time'].replace('+04:00', '+05:00')} for row in good_rows()]
        self.assertEqual(self.differing(shifted), (False, ['timeline']))
        both_short = record('a' * 36)
        both_short['packet']['plan']['hourly'] = good_rows()[:47]
        other = copy.deepcopy(both_short)
        self.assertFalse(compare_plans(both_short, other)['same_condition'])
        self.assertEqual(compare_plans(both_short, other)['differing'], ['timeline'])

    def test_plans_without_a_recorded_configuration_are_compared_through_their_parameters(self):
        self.assertEqual(self.differing(record('b' * 36, config=None))[1], ['configuration'])
        a, b = record(config=None), record('b' * 36, config=None)
        self.assertTrue(compare_plans(a, b)['same_condition'])
        b['packet']['assumptions']['pv_ac_kw'] = 250
        self.assertEqual(set(compare_plans(a, b)['differing']), {'configuration', 'assumptions'})
        empty_a, empty_b = record(config=None), record('b' * 36, config=None)
        for plan in (empty_a, empty_b):
            plan['packet']['assumptions'] = {}
        self.assertFalse(compare_plans(empty_a, empty_b)['same_condition'])

    def test_missing_or_invalid_values_never_count_as_the_same(self):
        for key, value in (('load_factor', None), ('initial_soc', float('nan')), ('load_factor', True)):
            a, b = record(), record('b' * 36)
            a['packet']['input'][key] = value
            b['packet']['input'][key] = value
            self.assertIn(key, compare_plans(a, b)['differing'], (key, value))
        for plan in (record(), record('b' * 36)):
            plan['packet']['assumptions'].pop('fuel_usd_l')
        a, b = record(), record('b' * 36)
        a['packet']['assumptions'].pop('fuel_usd_l')
        b['packet']['assumptions'].pop('fuel_usd_l')
        self.assertIn('cost_assumptions', compare_plans(a, b)['differing'])
        self.assertFalse(compare_plans({'id': 'x'}, {'id': 'y'})['same_condition'])

    def test_metrics_report_the_difference_b_minus_a_and_none_when_a_value_is_missing(self):
        a, b = record(), record('b' * 36)
        a['packet']['plan'].update(cost_usd_48h=100.0, mip_gap=0.01)
        b['packet']['plan'].update(cost_usd_48h=92.5)
        b['packet']['plan'].pop('mip_gap')
        metrics = compare_plans(a, b)['metrics']
        self.assertEqual(metrics['cost_usd_48h'], {'a': 100.0, 'b': 92.5, 'difference': -7.5})
        self.assertEqual(metrics['mip_gap'], {'a': 0.01, 'b': None, 'difference': None})

    def test_an_infeasible_plan_has_no_metrics_and_no_complete_timeline(self):
        infeasible = record('b' * 36, feasible=False, plan=None)
        result = compare_plans(record(), infeasible)
        self.assertFalse(result['same_condition'])
        self.assertIn('timeline', result['differing'])
        self.assertTrue(all(value['b'] is None and value['difference'] is None for value in result['metrics'].values()))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        app.state.energy.runner = lambda payload: good_packet()
        self.client = TestClient(app)
        self.client.get('/api/energy/status')

    def plan(self, client=None):
        return (client or self.client).post('/api/energy/plans', json=CASE, headers=ORIGIN).json()

    def test_plan_and_comparison_endpoints_expose_the_configuration_and_the_verdict(self):
        first, second = self.plan(), self.plan()
        self.assertTrue(first['configuration']['recorded'])
        response = self.client.get('/api/energy/comparison', params={'plan_a': first['id'], 'plan_b': second['id']})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual((body['same_condition'], body['plan_a'], body['plan_b']), (True, first['id'], second['id']))
        self.assertEqual([check['name'] for check in body['checks']],
                         ['window', 'load_factor', 'initial_soc', 'terminal_soc', 'configuration', 'cost_assumptions', 'assumptions', 'timeline'])
        self.assertEqual(self.client.get('/api/energy/plans/' + first['id']).json()['configuration'], first['configuration'])

    def test_invalid_unknown_and_foreign_plans_are_refused(self):
        mine = self.plan()
        other = TestClient(self.client.app)
        other.get('/api/energy/status')
        theirs = self.plan(other)
        for params in ({}, {'plan_a': mine['id']}, {'plan_a': 'x', 'plan_b': mine['id']}, {'plan_a': mine['id'], 'plan_b': 'z' * 36}):
            self.assertEqual(self.client.get('/api/energy/comparison', params=params).status_code, 422, str(params))
        self.assertEqual(self.client.get('/api/energy/comparison', params={'plan_a': mine['id'], 'plan_b': '0' * 36}).status_code, 404)
        self.assertEqual(self.client.get('/api/energy/comparison', params={'plan_a': mine['id'], 'plan_b': theirs['id']}).status_code, 404)

    def test_a_gateway_identity_cannot_compare_plans_it_does_not_own(self):
        first, second = self.plan(), self.plan()
        viewer = {'x-afri-gateway-role': 'viewer', 'x-afri-request-actor': 'viewer-1', 'x-afri-public-origin': 'http://testserver'}
        self.assertEqual(self.client.get('/api/energy/comparison', params={'plan_a': first['id'], 'plan_b': second['id']}, headers=viewer).status_code, 404)


if __name__ == '__main__':
    unittest.main()
