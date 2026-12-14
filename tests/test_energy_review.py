"""Automatic review items: input review and numerical-plan review derived from the saved snapshot."""
import copy
import hashlib
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from server.energy import EnergyService
from server.energy_readiness import SITE_ORDER, summarize
from server.energy_review import automatic_items
from server.energy_review_text import describe_review_item
from server.main import create_app
from test_energy import packet

SPEC_FILE = Path(__file__).resolve().parents[1] / 'research' / 'energy-model' / 'case_spec.json'
SPEC = json.loads(SPEC_FILE.read_text(encoding='utf-8'))
ORIGIN = {'Origin': 'http://testserver'}
START = datetime(2026, 7, 4)
CAPACITY, EFFICIENCY, CRITICAL = 1100.0, 0.95, 60.0
NUMERICAL = ['power_balance', 'soc_limits', 'soc_evolution', 'water_completion', 'terminal_energy', 'reserve', 'solver']
SITE = list(SITE_ORDER)
INPUT = ['input_availability', 'validity_interval', 'missing_data', 'parameter_source', 'facility_applicability']


def stamp(index):
    return (START + timedelta(hours=index)).strftime('%Y-%m-%dT%H:00:00+04:00')


def good_rows():
    """48 hours: diesel carries the load and a four-hour water batch each day; charge never changes."""
    rows = []
    for index in range(48):
        water = 20.0 if 9 <= index % 24 < 13 else 0.0
        rows.append({'time': stamp(index), 'pv_kw': 0.0, 'fixed_load_kw': 70.0, 'water_kw': water,
                     'diesel_kw': 70.0 + water, 'charge_kw': 0.0, 'discharge_kw': 0.0, 'soc': 0.6})
    return rows


def good_packet(rows=None):
    snapshot = packet()
    snapshot.update(origin=stamp(0), timezone='Indian/Mahe',
                    source={'station': 'Amitie, Praslin', 'weather': 'GFS via Open-Meteo', 'satellite': 'EUMETSAT IODC via Open-Meteo', 'fengyun_used': False,
                            'run_init_time': '2026-07-03 12:00:00+00:00', 'run_available_assumed': '2026-07-03 18:00:00+00:00',
                            'delay_basis': 'GFS init+6h; assumed, not receipt logs',
                            'model_sha256': '11f91cfdb6af0113a756906248c8b1e8ddbe0ffee798ebf07d36a164f6d76ab8'},
                    assumptions={'pv_dc_kwp': 360, 'pv_ac_kw': 300, 'battery_kwh': 1100, 'diesel_units_kw': [200, 200],
                                 'fuel_usd_l': 1.25, 'battery_wear_usd_kwh': 0.05, 'critical_load_kw': 60,
                                 'facility': 'synthetic reference, not measured site assets', 'terminal_soc': 0.6})
    snapshot['forecast'].update(missing_fallback_hours=0, hourly_start=[stamp(i) for i in range(48)])
    snapshot['plan'].update(hourly=rows if rows is not None else good_rows(), mip_gap=0.01, max_constraint_residual=1e-13,
                            critical_reserve_hours_at_min_soc=(0.6 - 0.2) * CAPACITY * EFFICIENCY / CRITICAL)
    return snapshot


def by_id(items):
    return {item['id']: item for item in items}


def check(snapshot, spec=SPEC):
    return by_id(automatic_items(snapshot, spec))


class CleanPlanTests(unittest.TestCase):
    def test_items_come_in_a_fixed_order_with_the_expected_states(self):
        items = automatic_items(good_packet(), SPEC)
        self.assertEqual([item['id'] for item in items], INPUT + NUMERICAL)
        states = {item['id']: item['state'] for item in items}
        self.assertEqual(states['input_availability'], 'unverified')
        self.assertEqual(states['facility_applicability'], 'unverified')
        for item_id in ['validity_interval', 'missing_data', 'parameter_source'] + NUMERICAL:
            self.assertEqual(states[item_id], 'passed', item_id)
        self.assertEqual(summarize(items), {'passed': 10, 'failed': 0, 'unverified': 2, 'limitation': 0, 'confirmed': 0, 'unconfirmed': 0, 'issue': 0})

    def test_every_item_states_layer_mode_responsible_reason_source_and_criterion(self):
        for item in automatic_items(good_packet(), SPEC):
            self.assertIn(item['layer'], ('input', 'numerical'))
            self.assertEqual((item['mode'], item['responsible']), ('automatic', 'system'))
            for key in ('title', 'why', 'criterion'):
                self.assertTrue(item[key]['zh'] and item[key]['en'], (item['id'], key))
            self.assertTrue(item['source'])

    def test_layers_match_the_review_process(self):
        layers = {item['id']: item['layer'] for item in automatic_items(good_packet(), SPEC)}
        self.assertEqual({k for k, v in layers.items() if v == 'input'}, set(INPUT))
        self.assertEqual({k for k, v in layers.items() if v == 'numerical'}, set(NUMERICAL))

    def test_input_availability_is_unverified_because_the_time_is_assumed(self):
        item = check(good_packet())['input_availability']
        self.assertEqual(item['values']['run_available_assumed'], '2026-07-03 18:00:00+00:00')
        self.assertEqual(item['values']['reason'], 'assumed_not_recorded')
        self.assertIn('no receipt record', describe_review_item(item, 'en'))

    def test_the_snapshot_is_not_modified(self):
        snapshot = good_packet()
        before = copy.deepcopy(snapshot)
        automatic_items(snapshot, SPEC)
        self.assertEqual(snapshot, before)


class PowerBalanceTests(unittest.TestCase):
    def test_unserved_load_is_a_failed_check_with_hour_and_value(self):
        rows = good_rows()
        rows[5]['diesel_kw'] = 20.0
        item = check(good_packet(rows))['power_balance']
        self.assertEqual(item['state'], 'failed')
        self.assertEqual((item['values']['kind'], item['values']['index'], item['values']['time']), ('deficit', 5, stamp(5)))
        self.assertAlmostEqual(item['values']['residual_kw'], -50.0)
        self.assertIn('Unserved load of 50.00 kW in the hour starting 2026-07-04 05:00', describe_review_item(item, 'en'))

    def test_surplus_within_the_hours_pv_is_curtailment_not_a_failure(self):
        rows = good_rows()
        rows[20].update(pv_kw=100.0, diesel_kw=0.0)
        # supply 100, demand 70: 30 kW surplus, below the PV of 100 kW
        item = check(good_packet(rows))['power_balance']
        self.assertEqual(item['state'], 'passed')
        self.assertEqual(item['values']['curtailed_hours'], 1)
        self.assertAlmostEqual(item['values']['curtailed_kwh'], 30.0)
        self.assertAlmostEqual(item['values']['peak_curtailed_kw'], 30.0)
        self.assertIn('curtailed in 1 hour(s), 30.00 kWh', describe_review_item(item, 'en'))

    def test_surplus_above_the_hours_pv_is_a_failed_check(self):
        rows = good_rows()
        rows[3]['diesel_kw'] = 140.0
        item = check(good_packet(rows))['power_balance']
        self.assertEqual((item['state'], item['values']['kind'], item['values']['index']), ('failed', 'excess', 3))
        self.assertAlmostEqual(item['values']['residual_kw'], 70.0)

    def test_the_tolerance_separates_rounding_from_a_real_gap(self):
        rows = good_rows()
        rows[0]['diesel_kw'] = 70.0 - 0.005
        self.assertEqual(check(good_packet(rows))['power_balance']['state'], 'passed')
        rows[0]['diesel_kw'] = 70.0 - 0.02
        self.assertEqual(check(good_packet(rows))['power_balance']['state'], 'failed')

    def test_a_missing_value_makes_the_check_unverified_rather_than_passed(self):
        rows = good_rows()
        del rows[7]['pv_kw']
        item = check(good_packet(rows))['power_balance']
        self.assertEqual((item['state'], item['values']['reason']), ('unverified', 'missing_data'))


class StateOfChargeTests(unittest.TestCase):
    def test_soc_outside_the_planning_limits_is_failed_with_hour_and_limits(self):
        rows = good_rows()
        rows[10]['soc'] = 0.3
        item = check(good_packet(rows))['soc_limits']
        self.assertEqual((item['state'], item['values']['index'], item['values']['minimum'], item['values']['maximum']),
                         ('failed', 10, 0.35, 0.9))
        self.assertIn('30.0%', describe_review_item(item, 'en'))
        rows[10]['soc'] = 0.91
        self.assertEqual(check(good_packet(rows))['soc_limits']['state'], 'failed')

    def test_limits_are_inclusive(self):
        rows = good_rows()
        rows[10]['soc'] = 0.35
        rows[11]['soc'] = 0.9
        self.assertEqual(check(good_packet(rows))['soc_limits']['state'], 'passed')

    def test_charge_that_changes_without_charging_is_an_evolution_failure(self):
        rows = good_rows()
        rows[8]['soc'] = 0.62
        item = check(good_packet(rows))['soc_evolution']
        self.assertEqual((item['state'], item['values']['index'], item['values']['time']), ('failed', 8, stamp(8)))
        self.assertAlmostEqual(item['values']['max_error_kwh'], 0.02 * CAPACITY)

    def test_charging_is_converted_with_the_charge_efficiency(self):
        rows = good_rows()
        rows[4].update(charge_kw=50.0, diesel_kw=120.0, soc=0.6 + 50.0 * 0.95 / CAPACITY)
        rows[5].update(discharge_kw=50.0 * 0.95 * 0.95, diesel_kw=70.0 - 50.0 * 0.95 * 0.95, soc=0.6)
        self.assertEqual(check(good_packet(rows))['soc_evolution']['state'], 'passed')
        rows[4]['soc'] = 0.6 + 50.0 / CAPACITY  # ignores the charge efficiency
        item = check(good_packet(rows))['soc_evolution']
        self.assertEqual((item['state'], item['values']['index']), ('failed', 4))
        self.assertAlmostEqual(item['values']['max_error_kwh'], 2.5)

    def test_the_initial_charge_comes_from_the_plan_input(self):
        snapshot = good_packet()
        snapshot['input']['initial_soc'] = 0.5
        item = check(snapshot)['soc_evolution']
        self.assertEqual(item['state'], 'failed')
        self.assertEqual(item['values']['index'], 0)


class WaterAndTerminalTests(unittest.TestCase):
    def test_incomplete_water_task_names_the_day_and_energy(self):
        rows = good_rows()
        for index in range(33, 37):
            rows[index].update(water_kw=0.0, diesel_kw=70.0)
        item = check(good_packet(rows))['water_completion']
        self.assertEqual((item['state'], item['values']['day']), ('failed', '2026-07-05'))
        self.assertAlmostEqual(item['values']['energy_kwh'], 0.0)
        self.assertAlmostEqual(item['values']['required_kwh'], 80.0)

    def test_complete_days_are_counted_and_summed(self):
        item = check(good_packet())['water_completion']
        self.assertEqual((item['state'], item['values']['days']), ('passed', 2))
        self.assertAlmostEqual(item['values']['energy_kwh'], 160.0)

    def test_terminal_charge_must_equal_the_specified_value(self):
        rows = good_rows()
        rows[47]['soc'] = 0.55
        item = check(good_packet(rows))['terminal_energy']
        self.assertEqual((item['state'], item['values']['end_soc'], item['values']['required_soc']), ('failed', 0.55, 0.6))


class ReserveTests(unittest.TestCase):
    def test_recomputed_reserve_uses_the_specification_and_shows_the_formula(self):
        rows = good_rows()
        rows[7]['soc'] = 0.35
        rows[8]['soc'] = 0.35
        snapshot = good_packet(rows)
        snapshot['plan']['critical_reserve_hours_at_min_soc'] = (0.35 - 0.2) * 1100 * 0.95 / 60
        item = check(snapshot)['reserve']
        values = item['values']
        self.assertEqual((values['physical_floor'], values['capacity_kwh'], values['discharge_efficiency'], values['critical_load_kw']),
                         (0.2, 1100.0, 0.95, 60.0))
        self.assertAlmostEqual(values['recomputed_hours'], 2.6125)
        self.assertEqual(item['state'], 'passed')
        text = describe_review_item(item, 'en')
        for part in ('35.0%', '20.0%', '1100 kWh', '0.95', '60 kW', '2.61 h'):
            self.assertIn(part, text)

    def test_a_reserve_that_disagrees_with_the_snapshot_is_failed(self):
        snapshot = good_packet()
        snapshot['plan']['critical_reserve_hours_at_min_soc'] = 2.61
        item = check(snapshot)['reserve']
        self.assertEqual(item['state'], 'failed')
        self.assertAlmostEqual(item['values']['recomputed_hours'], 6.96666667, places=6)
        self.assertEqual(item['values']['recorded_hours'], 2.61)


class SolverTests(unittest.TestCase):
    def test_converged_plan_passes(self):
        item = check(good_packet())['solver']
        self.assertEqual((item['state'], item['values']['quality'], item['values']['mip_gap']), ('passed', 'converged', 0.01))

    def test_time_limited_solve_is_a_limitation_an_operator_can_accept(self):
        snapshot = good_packet()
        snapshot['quality'] = 'limited'
        snapshot['plan']['mip_gap'] = 0.034
        item = check(snapshot)['solver']
        self.assertEqual(item['state'], 'limitation')
        self.assertIn('3.40%', describe_review_item(item, 'en'))

    def test_a_large_residual_is_a_failure_even_when_converged(self):
        snapshot = good_packet()
        snapshot['plan']['max_constraint_residual'] = 0.001
        self.assertEqual(check(snapshot)['solver']['state'], 'failed')

    def test_unknown_quality_is_unverified(self):
        snapshot = good_packet()
        snapshot['quality'] = 'whatever'
        self.assertEqual(check(snapshot)['solver']['state'], 'unverified')

    def test_infeasible_plan_reports_inputs_and_the_failed_solve_only(self):
        snapshot = good_packet()
        snapshot.update(feasible=False, plan=None, quality='infeasible')
        items = automatic_items(snapshot, SPEC)
        self.assertEqual([item['id'] for item in items], ['input_availability', 'missing_data', 'parameter_source',
                                                          'facility_applicability', 'solver'])
        self.assertEqual(items[-1]['state'], 'failed')
        self.assertEqual(describe_review_item(items[-1], 'en'), 'The solve produced no feasible plan.')


class InputTests(unittest.TestCase):
    def test_fallback_hours_are_a_limitation_with_their_count(self):
        snapshot = good_packet()
        snapshot['forecast']['missing_fallback_hours'] = 3
        item = check(snapshot)['missing_data']
        self.assertEqual((item['state'], item['values']['hours']), ('limitation', 3))
        self.assertIn('3 forecast hour(s)', describe_review_item(item, 'en'))

    def test_unrecorded_fallback_hours_are_unverified(self):
        snapshot = good_packet()
        del snapshot['forecast']['missing_fallback_hours']
        self.assertEqual(check(snapshot)['missing_data']['state'], 'unverified')

    def test_plan_rows_must_cover_the_horizon_from_the_origin(self):
        shortened = good_packet(good_rows()[:47])
        self.assertEqual(check(shortened)['validity_interval']['state'], 'failed')
        without_forecast = good_packet(good_rows()[:47])
        del without_forecast['forecast']['hourly_start']
        self.assertEqual(check(without_forecast)['validity_interval']['state'], 'failed')
        shifted = good_packet()
        shifted['origin'] = stamp(1)
        self.assertEqual(check(shifted)['validity_interval']['state'], 'failed')
        mismatched = good_packet()
        mismatched['forecast']['hourly_start'][10] = stamp(11)
        self.assertEqual(check(mismatched)['validity_interval']['state'], 'failed')

    def test_valid_interval_reports_start_end_and_row_count(self):
        item = check(good_packet())['validity_interval']
        self.assertEqual((item['values']['start'], item['values']['end'], item['values']['rows']), (stamp(0), stamp(47), 48))

    def test_parameters_that_differ_from_the_specification_are_listed(self):
        snapshot = good_packet()
        snapshot['assumptions']['battery_kwh'] = 1000
        snapshot['assumptions']['diesel_units_kw'] = [200]
        item = check(snapshot)['parameter_source']
        self.assertEqual(item['state'], 'failed')
        self.assertEqual({d['name']: (d['plan'], d['specification']) for d in item['values']['differences']},
                         {'battery_kwh': (1000, 1100.0), 'diesel_units_kw': ([200], [200.0, 200.0])})
        self.assertIn('battery_kwh', describe_review_item(item, 'en'))

    def test_matching_parameters_pass_and_count_what_was_checked(self):
        item = check(good_packet())['parameter_source']
        self.assertEqual((item['state'], item['values']['checked']), ('passed', 8))

    def test_reference_facility_is_never_presented_as_verified(self):
        item = check(good_packet())['facility_applicability']
        self.assertEqual(item['state'], 'unverified')
        self.assertEqual(item['values']['scope'], 'historical_reference')
        self.assertIn('not confirmed against a real site', describe_review_item(item, 'en'))


class DefectiveInputTests(unittest.TestCase):
    def test_without_the_specification_dependent_items_are_unverified_not_passed(self):
        items = check(good_packet(), spec=None)
        for item_id in ('parameter_source', 'soc_limits', 'soc_evolution', 'water_completion', 'terminal_energy', 'reserve'):
            self.assertEqual((items[item_id]['state'], items[item_id]['values']['reason']), ('unverified', 'missing_data'), item_id)
        self.assertEqual(items['power_balance']['state'], 'passed')
        self.assertEqual(items['solver']['state'], 'passed')

    def test_defective_snapshots_never_raise_and_never_pass_what_they_cannot_show(self):
        for snapshot in (None, [], {}, {'plan': 5}, {'plan': {'hourly': 'x'}}, {'plan': {'hourly': [None, 3]}, 'feasible': True},
                         packet(), {**good_packet(), 'forecast': None, 'assumptions': 7, 'source': 'x'}):
            items = automatic_items(snapshot, SPEC)
            for item in items:
                self.assertIn(item['state'], ('passed', 'failed', 'unverified', 'limitation'))
                self.assertTrue(describe_review_item(item, 'en') is not None)
        rowless = {item['id']: item['state'] for item in automatic_items(packet(), SPEC)}
        for item_id in ('power_balance', 'soc_limits', 'soc_evolution', 'water_completion', 'terminal_energy', 'reserve'):
            self.assertEqual(rowless[item_id], 'unverified', item_id)

    def test_non_finite_values_are_treated_as_missing(self):
        rows = good_rows()
        rows[2]['soc'] = float('nan')
        rows[3]['diesel_kw'] = float('inf')
        items = check(good_packet(rows))
        self.assertEqual(items['soc_limits']['state'], 'unverified')
        self.assertEqual(items['power_balance']['state'], 'unverified')


class WordingTests(unittest.TestCase):
    def variants(self):
        rows = good_rows()
        rows[5]['diesel_kw'] = 20.0
        rows[10]['soc'] = 0.3
        rows[47]['soc'] = 0.55
        snapshots = [good_packet(), good_packet(rows)]
        curtailing = good_rows()
        curtailing[12].update(pv_kw=100.0, diesel_kw=0.0)
        limited = good_packet()
        limited.update(quality='limited')
        limited['forecast']['missing_fallback_hours'] = 2
        limited['assumptions']['pv_ac_kw'] = 250
        infeasible = good_packet()
        infeasible.update(feasible=False, plan=None)
        return snapshots + [good_packet(curtailing), limited, infeasible, packet()]

    def test_every_item_has_a_sentence_in_both_languages_without_placeholders(self):
        seen = 0
        for snapshot in self.variants():
            for item in automatic_items(snapshot, SPEC):
                for lang in ('zh', 'en'):
                    text = describe_review_item(item, lang)
                    seen += 1
                    self.assertTrue(text, (item['id'], item['state'], lang))
                    self.assertIsNone(re.search(r'\b(None|nan|inf)\b|-0\.00|[{}]', text), (item['id'], lang, text))
        self.assertGreater(seen, 100)

    def test_chinese_and_english_sentences_state_the_same_numbers(self):
        rows = good_rows()
        rows[5]['diesel_kw'] = 20.0
        item = check(good_packet(rows))['power_balance']
        self.assertIn('50.00 kW', describe_review_item(item, 'zh'))
        self.assertIn('50.00 kW', describe_review_item(item, 'en'))


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.snapshot = good_packet()
        self.service = EnergyService(Path(self.temp.name) / 'energy.sqlite3', runner=lambda payload: self.snapshot)

    def plan(self):
        return self.service.calculate('alice', {'case_id': 'amitie_07_04'})

    def test_plan_record_carries_items_summary_and_the_exact_specification_used(self):
        plan = self.plan()
        self.assertEqual([item['id'] for item in plan['review_items']], INPUT + NUMERICAL + SITE)
        self.assertEqual(plan['review_summary'], {'passed': 10, 'failed': 0, 'unverified': 2, 'limitation': 0, 'confirmed': 0, 'unconfirmed': 6, 'issue': 0})
        source = plan['review_source']
        self.assertEqual((source['file'], source['case_id'], source['version']), ('case_spec.json', 'SC-PRASLIN-OFFGRID-001', '0.1-design'))
        self.assertEqual(source['sha256'], hashlib.sha256(SPEC_FILE.read_bytes()).hexdigest())

    def test_items_carry_the_wording_in_both_languages(self):
        for item in self.plan()['review_items']:
            self.assertEqual(item['text'], {'zh': describe_review_item(item, 'zh'), 'en': describe_review_item(item, 'en')})

    def test_items_are_derived_on_every_read_and_never_stored(self):
        import sqlite3
        from contextlib import closing
        plan = self.plan()
        with closing(sqlite3.connect(self.service.path)) as db:
            stored = db.execute('SELECT packet FROM energy_plans WHERE id=?', (plan['id'],)).fetchone()[0]
        for name in ('review_items', 'review_summary', 'review_source', 'soc_evolution'):
            self.assertNotIn(name, stored)
        self.assertEqual(self.service.get_plan('alice', plan['id'])['review_items'], plan['review_items'])

    def test_a_failed_check_in_a_saved_plan_is_reported_with_its_hour(self):
        self.snapshot = good_packet()
        self.snapshot['plan']['hourly'][5]['diesel_kw'] = 20.0
        plan = self.plan()
        balance = next(item for item in plan['review_items'] if item['id'] == 'power_balance')
        self.assertEqual((balance['state'], balance['values']['time']), ('failed', stamp(5)))
        self.assertEqual(plan['review_summary']['failed'], 1)

    def test_unreadable_specification_degrades_to_unverified_without_failing_the_read(self):
        root = Path(self.temp.name) / 'root'
        root.mkdir()
        (root / 'operating_windows.json').write_text('[{"name": "amitie_07_04"}]', encoding='utf-8')
        service = EnergyService(Path(self.temp.name) / 'other.sqlite3', runner=lambda payload: self.snapshot, root=root)
        plan = service.calculate('alice', {'case_id': 'amitie_07_04'})
        self.assertIsNone(plan['review_source'])
        states = {item['id']: item['state'] for item in plan['review_items']}
        self.assertEqual(states['reserve'], 'unverified')
        self.assertEqual(states['parameter_source'], 'unverified')

    def test_corrupt_specification_degrades_the_same_way(self):
        folder = Path(self.temp.name) / 'cases' / '塞舌尔能源_首个案例_20261102'
        folder.mkdir(parents=True)
        (folder / 'case_spec.json').write_text('{not json', encoding='utf-8')
        root = Path(self.temp.name) / 'cases' / 'energy'
        root.mkdir()
        (root / 'operating_windows.json').write_text('[{"name": "amitie_07_04"}]', encoding='utf-8')
        service = EnergyService(Path(self.temp.name) / 'corrupt.sqlite3', runner=lambda payload: self.snapshot, root=root)
        plan = service.calculate('alice', {'case_id': 'amitie_07_04'})
        self.assertIsNone(plan['review_source'])
        self.assertEqual(plan['review_summary']['failed'], 0)

    def test_api_returns_the_items(self):
        app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        app.state.energy.runner = lambda payload: self.snapshot
        client = TestClient(app)
        client.get('/api/energy/status')
        plan = client.post('/api/energy/plans', json={'case_id': 'amitie_07_04'}, headers=ORIGIN).json()
        self.assertEqual(len(plan['review_items']), 18)
        fetched = client.get('/api/energy/plans/' + plan['id']).json()
        self.assertEqual(fetched['review_items'], plan['review_items'])
        self.assertEqual(fetched['review_source']['version'], '0.1-design')


if __name__ == '__main__':
    unittest.main()
