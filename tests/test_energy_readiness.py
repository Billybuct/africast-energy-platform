"""Site evidence, accepted limitations, review readiness and the handover report that shows them."""
import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from html import escape
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from server.energy import EnergyService, SelectionConflict
from server.energy_readiness import (SITE_ORDER, apply_acceptances, basis, clean_evidence, readiness, site_items,
                                     summarize)
from server.energy_report import render_report
from server.energy_review import automatic_items
from server.main import create_app
from test_energy_review import SPEC, good_packet, good_rows, stamp

ORIGIN = {'Origin': 'http://testserver'}
OBSERVED = '2026-07-04T08:00:00+04:00'
CASE = {'case_id': 'amitie_07_04'}


def evidence(item='fuel', **overrides):
    values = {'item': item, 'status': 'confirmed', 'value': None, 'unit': None, 'observed_at': OBSERVED,
              'supplied_by': 'Shift log 14', 'reference': 'Log entry 2026-07-04 07:55', 'note': None}
    if item in ('fuel', 'critical_load', 'temporary_load'):
        values.update(value=1800.0 if item == 'fuel' else 60.0, unit='L' if item == 'fuel' else 'kW')
    values.update(overrides)
    return values


def record(item='fuel', index=1, **overrides):
    return {'evidence_id': index, **clean_evidence(**evidence(item, **overrides))}


def confirm_everything(service, actor, plan_id):
    for item in SITE_ORDER:
        service.record_evidence(actor, plan_id, **evidence(item))


class ValidationTests(unittest.TestCase):
    def clean(self, item='fuel', **overrides):
        return clean_evidence(**evidence(item, **overrides))

    def test_a_complete_observation_is_accepted_and_normalised(self):
        cleaned = self.clean(supplied_by='  Shift log 14  ', value=1800)
        self.assertEqual((cleaned['value'], cleaned['unit'], cleaned['supplied_by']), (1800.0, 'L', 'Shift log 14'))
        self.assertEqual(cleaned['observed_at'], '2026-07-04T08:00:00+04:00')

    def test_non_numeric_items_take_no_value(self):
        self.assertIsNone(self.clean('equipment')['value'])
        with self.assertRaises(ValueError):
            self.clean('equipment', value=3.0, unit='L')

    def test_a_confirmation_needs_the_value_who_and_a_reference_or_note(self):
        for bad in (dict(value=None, unit=None), dict(supplied_by=''), dict(supplied_by=None), dict(reference=None, note=None),
                    dict(reference='  ', note=' ')):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.clean(**bad)
        self.assertEqual(self.clean(reference=None, note='Read from the tank gauge')['note'], 'Read from the tank gauge')

    def test_value_and_unit_must_be_consistent_and_finite(self):
        for bad in (dict(unit=None), dict(value=None), dict(unit='kW'), dict(unit='l'), dict(value=-1), dict(value=float('nan')),
                    dict(value=float('inf')), dict(value=True), dict(value='1800'), dict(value=1e10)):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.clean(**bad)
        self.assertEqual(self.clean(value=0)['value'], 0.0)

    def test_value_and_unit_must_come_together_even_for_an_issue(self):
        for bad in (dict(value=None, unit='L'), dict(value=5.0, unit=None)):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.clean(status='issue', note='Low', **bad)
        with self.assertRaises(ValueError):
            self.clean('critical_load', unit='W', value=5.0)
        self.assertEqual(self.clean('critical_load', value=5.0, unit='kW')['unit'], 'kW')

    def test_an_issue_needs_a_note_and_may_omit_the_value(self):
        with self.assertRaises(ValueError):
            self.clean(status='issue', value=None, unit=None)
        cleaned = self.clean(status='issue', value=None, unit=None, note='Tank leaking', reference=None)
        self.assertEqual((cleaned['status'], cleaned['value']), ('issue', None))

    def test_time_must_carry_an_offset_and_not_lie_in_the_future(self):
        for bad in ('2026-07-04T08:00:00', '2026-07-04', 'yesterday', '', None, 5):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.clean(observed_at=bad)
        now = datetime(2026, 7, 4, 4, 0, tzinfo=timezone.utc)
        clean_evidence(**evidence(observed_at='2026-07-04T08:02:00+04:00'), now=now)
        with self.assertRaises(ValueError):
            clean_evidence(**evidence(observed_at='2026-07-04T09:00:00+04:00'), now=now)

    def test_unknown_items_statuses_and_overlong_text_are_rejected(self):
        for bad in (dict(item='boiler'), dict(status='ok'), dict(supplied_by='x' * 101), dict(reference='x' * 501), dict(note='x' * 1001)):
            with self.assertRaises(ValueError, msg=str(bad)):
                clean_evidence(**{**evidence(), **bad})


class SiteItemTests(unittest.TestCase):
    def test_without_evidence_every_site_item_is_unconfirmed_and_in_a_fixed_order(self):
        items = site_items(good_packet(), [])
        self.assertEqual([item['id'] for item in items], list(SITE_ORDER))
        for item in items:
            self.assertEqual((item['layer'], item['mode'], item['responsible'], item['state'], item['values']),
                             ('site', 'operator', 'site_operator', 'unconfirmed', {}))
            self.assertTrue(item['why']['zh'] and item['criterion']['en'])

    def test_an_infeasible_plan_has_no_site_items(self):
        self.assertEqual(site_items({**good_packet(), 'feasible': False, 'plan': None}, []), [])
        self.assertEqual(site_items(None, []), [])

    def test_unconfirmed_items_tell_the_operator_what_to_record_in_both_languages(self):
        from server.energy_review_text import describe_review_item
        item = site_items(good_packet(), [])[1]
        self.assertIn('No site evidence recorded yet', describe_review_item(item, 'en'))
        self.assertIn('尚无现场证据', describe_review_item(item, 'zh'))

    def test_the_latest_record_of_an_item_is_the_current_one(self):
        records = [record('fuel', 1, value=900), record('fuel', 2, value=1800), record('equipment', 3)]
        by_id = {item['id']: item for item in site_items(good_packet(), records)}
        self.assertEqual((by_id['fuel']['state'], by_id['fuel']['values']['value'], by_id['fuel']['values']['evidence_id']), ('confirmed', 1800.0, 2))
        self.assertEqual(by_id['equipment']['state'], 'confirmed')
        self.assertEqual(by_id['maintenance']['state'], 'unconfirmed')

    def test_a_reported_issue_is_its_own_state(self):
        item = site_items(good_packet(), [record('equipment', note='Unit 2 out of service', status='issue')])[0]
        self.assertEqual((item['state'], item['values']['note']), ('issue', 'Unit 2 out of service'))

    def test_an_observed_critical_load_that_differs_from_the_plan_is_a_limitation_with_both_values(self):
        by_id = {item['id']: item for item in site_items(good_packet(), [record('critical_load', value=85.0)])}
        item = by_id['critical_load']
        self.assertEqual((item['state'], item['values']['reason'], item['values']['plan_value'], item['values']['value']),
                         ('limitation', 'differs_from_plan', 60.0, 85.0))
        same = site_items(good_packet(), [record('critical_load', value=60.0)])[2]
        self.assertEqual(same['state'], 'confirmed')

    def test_fuel_and_temporary_load_have_no_plan_value_to_compare_with(self):
        records = [record('fuel', 1, value=1.0), record('temporary_load', 2, value=500.0)]
        states = {item['id']: item['state'] for item in site_items(good_packet(), records)}
        self.assertEqual((states['fuel'], states['temporary_load']), ('confirmed', 'confirmed'))


class AcceptanceTests(unittest.TestCase):
    def items(self, snapshot=None, records=()):
        return automatic_items(snapshot or good_packet(), SPEC) + site_items(snapshot or good_packet(), list(records))

    def accepted(self, items, item_id, accepted_basis=None):
        entry = next(item for item in items if item['id'] == item_id)
        return [{'acceptance_id': 1, 'item': item_id, 'basis': accepted_basis or basis(entry), 'accepted_by': 'Engineer',
                 'rationale': 'Reference case', 'created_at': '2026-07-04T05:00:00+00:00'}]

    def test_basis_follows_the_values_not_the_object(self):
        items = self.items()
        first = next(item for item in items if item['id'] == 'missing_data')
        self.assertEqual(basis(first), basis(copy.deepcopy(first)))
        changed = copy.deepcopy(first)
        changed['values']['hours'] = 9
        self.assertNotEqual(basis(first), basis(changed))

    def test_unverified_and_limitation_items_can_be_accepted_and_then_stop_being_open(self):
        snapshot = good_packet()
        snapshot['forecast']['missing_fallback_hours'] = 3
        items = self.items(snapshot)
        accepted = apply_acceptances(items, self.accepted(items, 'missing_data'))
        entry = next(item for item in accepted if item['id'] == 'missing_data')
        self.assertEqual((entry['state'], entry['acceptable'], entry['accepted'], entry['acceptance']['accepted_by']), ('limitation', True, True, 'Engineer'))
        self.assertNotIn('missing_data', readiness(accepted)['open'])
        self.assertIn('missing_data', readiness(accepted)['accepted'])

    def test_the_latest_acceptance_is_the_one_that_counts(self):
        snapshot = good_packet()
        snapshot['forecast']['missing_fallback_hours'] = 3
        items = self.items(snapshot)
        valid = self.accepted(items, 'missing_data')[0]
        stale = {**valid, 'basis': 'old'}
        newest_valid = apply_acceptances(items, [{**stale, 'acceptance_id': 1}, {**valid, 'acceptance_id': 2}])
        newest_stale = apply_acceptances(items, [{**valid, 'acceptance_id': 1}, {**stale, 'acceptance_id': 2}])
        for result, expected in ((newest_valid, True), (newest_stale, False)):
            self.assertEqual(next(item for item in result if item['id'] == 'missing_data')['accepted'], expected)

    def test_a_passed_or_failed_item_cannot_be_accepted_even_if_a_record_exists(self):
        items = self.items()
        for item_id in ('solver', 'equipment'):
            entry = next(item for item in apply_acceptances(items, self.accepted(items, item_id)) if item['id'] == item_id)
            self.assertFalse(entry['accepted'], item_id)
        rows = good_rows()
        rows[5]['diesel_kw'] = 20.0
        failing = self.items(good_packet(rows))
        entry = next(item for item in apply_acceptances(failing, self.accepted(failing, 'power_balance')) if item['id'] == 'power_balance')
        self.assertEqual((entry['state'], entry['acceptable'], entry['accepted']), ('failed', False, False))

    def test_an_acceptance_does_not_carry_over_to_changed_values(self):
        snapshot = good_packet()
        snapshot['forecast']['missing_fallback_hours'] = 3
        given = self.accepted(self.items(snapshot), 'missing_data')
        snapshot['forecast']['missing_fallback_hours'] = 5
        entry = next(item for item in apply_acceptances(self.items(snapshot), given) if item['id'] == 'missing_data')
        self.assertEqual((entry['accepted'], entry['acceptance_stale']), (False, True))
        self.assertIn('missing_data', readiness([entry])['open'])

    def test_readiness_is_blocked_by_failures_and_issues_incomplete_by_open_items_and_ready_otherwise(self):
        def item(state, accepted=False):
            return {'id': state, 'state': state, 'accepted': accepted}
        self.assertEqual(readiness([item('passed'), item('confirmed')])['state'], 'ready')
        self.assertEqual(readiness([item('passed'), item('unverified')])['state'], 'incomplete')
        self.assertEqual(readiness([item('unconfirmed')])['state'], 'incomplete')
        self.assertEqual(readiness([item('limitation', True), item('unverified', True)])['state'], 'ready')
        self.assertEqual(readiness([item('failed'), item('unverified')])['state'], 'blocked')
        self.assertEqual(readiness([item('issue')])['state'], 'blocked')
        result = readiness([item('failed'), item('unverified'), item('limitation', True)])
        self.assertEqual((result['blocking'], result['open'], result['accepted']), (['failed'], ['unverified'], ['limitation']))

    def test_unconfirmed_site_items_are_never_acceptable(self):
        items = apply_acceptances(site_items(good_packet(), []), [])
        self.assertFalse(any(item['acceptable'] for item in items))

    def test_summary_counts_every_state(self):
        counts = summarize(self.items(records=[record('equipment', 1), record('fuel', 2, status='issue', note='Low', value=None, unit=None)]))
        self.assertEqual(counts, {'passed': 10, 'failed': 0, 'unverified': 2, 'limitation': 0, 'confirmed': 1, 'unconfirmed': 4, 'issue': 1})


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.snapshot = good_packet()
        self.db = Path(self.temp.name) / 'energy.sqlite3'
        self.service = EnergyService(self.db, runner=lambda payload: self.snapshot)

    def plan(self, actor='alice'):
        return self.service.calculate(actor, CASE)

    def items(self, plan):
        return {item['id']: item for item in plan['review_items']}

    def test_new_plan_is_incomplete_and_names_what_is_open(self):
        plan = self.plan()
        state = plan['review_readiness']
        self.assertEqual(state['state'], 'incomplete')
        self.assertEqual(state['blocking'], [])
        self.assertEqual(state['open'], ['input_availability', 'facility_applicability'] + list(SITE_ORDER))
        self.assertIn('Incomplete: Open items: Input availability', state['text']['en'])
        self.assertIn('未完成：', state['text']['zh'])
        self.assertEqual((plan['review_evidence'], plan['review_acceptances']), ([], []))

    def test_recording_evidence_confirms_the_item_and_is_returned_with_the_plan(self):
        plan = self.plan()
        stored = self.service.record_evidence('alice', plan['id'], **evidence('fuel'))
        self.assertEqual((stored['item'], stored['value'], stored['unit'], stored['plan_id']), ('fuel', 1800.0, 'L', plan['id']))
        record_ = self.service.get_plan('alice', plan['id'])
        fuel = self.items(record_)['fuel']
        self.assertEqual((fuel['state'], fuel['values']['supplied_by'], fuel['values']['evidence_id']), ('confirmed', 'Shift log 14', stored['evidence_id']))
        self.assertIn('Confirmed (2026-07-04 08:00 (UTC+04:00), Shift log 14), 1800 L', fuel['text']['en'])
        self.assertEqual(record_['review_evidence'][0]['evidence_id'], stored['evidence_id'])
        self.assertNotIn('fuel', record_['review_readiness']['open'])

    def test_evidence_history_is_kept_and_the_latest_record_is_current(self):
        plan = self.plan()
        self.service.record_evidence('alice', plan['id'], **evidence('fuel', value=900.0))
        self.service.record_evidence('alice', plan['id'], **evidence('fuel', value=1800.0))
        record_ = self.service.get_plan('alice', plan['id'])
        self.assertEqual([entry['value'] for entry in record_['review_evidence']], [900.0, 1800.0])
        self.assertEqual(self.items(record_)['fuel']['values']['value'], 1800.0)

    def test_the_numerical_snapshot_is_never_modified(self):
        plan = self.plan()
        def stored():
            with closing(sqlite3.connect(self.db)) as db:
                return db.execute('SELECT packet,input_hash FROM energy_plans WHERE id=?', (plan['id'],)).fetchone()
        before = stored()
        confirm_everything(self.service, 'alice', plan['id'])
        self.service.accept('alice', plan['id'], 'input_availability', 'Engineer', 'Reference case')
        self.assertEqual(stored(), before)
        for name in ('review_readiness', 'review_evidence', 'review_acceptances'):
            self.assertNotIn(name, before[0])

    def test_invalid_evidence_is_rejected_and_stores_nothing(self):
        plan = self.plan()
        for bad in (evidence('fuel', value=None, unit=None), evidence('fuel', unit='kW'), evidence('fuel', observed_at='2026-07-04T08:00:00'),
                    evidence('boiler'), evidence('equipment', value=1.0, unit='L')):
            with self.assertRaises(ValueError):
                self.service.record_evidence('alice', plan['id'], **bad)
        self.assertEqual(self.service.get_plan('alice', plan['id'])['review_evidence'], [])

    def test_evidence_is_owner_scoped(self):
        plan = self.plan()
        with self.assertRaises(KeyError):
            self.service.record_evidence('bob', plan['id'], **evidence('fuel'))
        self.service.record_evidence('alice', plan['id'], **evidence('fuel'))
        with self.assertRaises(KeyError):
            self.service.get_plan('bob', plan['id'])
        self.assertEqual(len(self.service.get_plan('alice', plan['id'])['review_evidence']), 1)

    def test_an_infeasible_plan_takes_no_site_evidence(self):
        self.snapshot = {**good_packet(), 'feasible': False, 'plan': None, 'quality': 'infeasible'}
        plan = self.plan()
        self.assertEqual(plan['review_readiness']['state'], 'blocked')
        with self.assertRaises(SelectionConflict):
            self.service.record_evidence('alice', plan['id'], **evidence('fuel'))

    def test_accepting_a_limitation_is_stored_with_person_and_rationale(self):
        plan = self.plan()
        accepted = self.service.accept('alice', plan['id'], 'input_availability', ' Engineer ', ' Reference scenario, no receipt logs exist ')
        self.assertEqual((accepted['item'], accepted['accepted_by'], accepted['rationale']), ('input_availability', 'Engineer', 'Reference scenario, no receipt logs exist'))
        item = self.items(self.service.get_plan('alice', plan['id']))['input_availability']
        self.assertEqual((item['state'], item['accepted'], item['acceptance']['rationale']), ('unverified', True, 'Reference scenario, no receipt logs exist'))
        self.assertNotIn('input_availability', self.service.get_plan('alice', plan['id'])['review_readiness']['open'])

    def test_only_open_limitations_can_be_accepted(self):
        plan = self.plan()
        for item_id in ('solver', 'equipment', 'power_balance'):
            with self.assertRaises(SelectionConflict, msg=item_id):
                self.service.accept('alice', plan['id'], item_id, 'Engineer', 'Because')
        with self.assertRaises(ValueError):
            self.service.accept('alice', plan['id'], 'boiler', 'Engineer', 'Because')
        for bad in (('', 'Because'), ('Engineer', ''), ('Engineer', '   '), ('x' * 101, 'Because'), ('Engineer', 'x' * 1001)):
            with self.assertRaises(ValueError, msg=str(bad)):
                self.service.accept('alice', plan['id'], 'input_availability', *bad)
        self.assertEqual(self.service.get_plan('alice', plan['id'])['review_acceptances'], [])

    def test_a_failed_check_cannot_be_accepted_and_blocks_readiness(self):
        rows = good_rows()
        rows[5]['diesel_kw'] = 20.0
        self.snapshot = good_packet(rows)
        plan = self.plan()
        self.assertEqual(plan['review_readiness']['state'], 'blocked')
        self.assertEqual(plan['review_readiness']['blocking'], ['power_balance'])
        with self.assertRaises(SelectionConflict):
            self.service.accept('alice', plan['id'], 'power_balance', 'Engineer', 'Looks fine')

    def test_a_changed_observation_invalidates_an_earlier_acceptance(self):
        plan = self.plan()
        self.service.record_evidence('alice', plan['id'], **evidence('critical_load', value=85.0))
        self.service.accept('alice', plan['id'], 'critical_load', 'Engineer', 'Accept 85 kW against 60 kW')
        item = self.items(self.service.get_plan('alice', plan['id']))['critical_load']
        self.assertEqual((item['state'], item['accepted']), ('limitation', True))
        self.service.record_evidence('alice', plan['id'], **evidence('critical_load', value=95.0))
        item = self.items(self.service.get_plan('alice', plan['id']))['critical_load']
        self.assertEqual((item['state'], item['accepted'], item['acceptance_stale']), ('limitation', False, True))
        self.service.record_evidence('alice', plan['id'], **evidence('critical_load', value=60.0))
        item = self.items(self.service.get_plan('alice', plan['id']))['critical_load']
        self.assertEqual((item['state'], item['acceptable']), ('confirmed', False))

    def test_records_survive_a_restart_of_the_service(self):
        plan = self.plan()
        self.service.record_evidence('alice', plan['id'], **evidence('fuel'))
        self.service.accept('alice', plan['id'], 'facility_applicability', 'Engineer', 'Reference facility only')
        restarted = EnergyService(self.db, runner=lambda payload: self.snapshot)
        record_ = restarted.get_plan('alice', plan['id'])
        self.assertEqual(self.items(record_)['fuel']['state'], 'confirmed')
        self.assertTrue(self.items(record_)['facility_applicability']['accepted'])
        with self.assertRaises(KeyError):
            restarted.get_plan('bob', plan['id'])

    def test_a_database_without_the_new_tables_is_upgraded_in_place(self):
        old = Path(self.temp.name) / 'old.sqlite3'
        with closing(sqlite3.connect(old)) as db:
            db.execute('CREATE TABLE energy_plans(id TEXT PRIMARY KEY, actor TEXT NOT NULL, input_hash TEXT NOT NULL, packet TEXT NOT NULL, created_at TEXT NOT NULL)')
            db.execute('INSERT INTO energy_plans VALUES (?,?,?,?,?)', ('p' * 36, 'alice', 'hash', json.dumps(good_packet()), '2026-07-03T00:00:00+00:00'))
            db.commit()
        service = EnergyService(old, runner=lambda payload: self.snapshot)
        record_ = service.get_plan('alice', 'p' * 36)
        self.assertEqual((record_['review_evidence'], record_['review_readiness']['state']), ([], 'incomplete'))


class WalkthroughTests(unittest.TestCase):
    """A questionable input leads to its review item, evidence is recorded and the handover shows it."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.snapshot = good_packet()
        self.snapshot['forecast']['missing_fallback_hours'] = 3
        self.service = EnergyService(Path(self.temp.name) / 'energy.sqlite3', runner=lambda payload: self.snapshot)

    def test_missing_forecast_hours_to_an_updated_handover(self):
        plan = self.service.calculate('alice', CASE)
        item = next(entry for entry in plan['review_items'] if entry['id'] == 'missing_data')
        self.assertEqual((item['layer'], item['state'], item['values']['hours']), ('input', 'limitation', 3))
        before = render_report(plan, 'en')
        self.assertIn('Incomplete', before)
        self.assertIn('3 forecast hour(s) used a clear-sky fallback value.', before)
        self.assertIn('No site evidence recorded.', before)
        self.service.record_evidence('alice', plan['id'], **evidence('fuel', note='Gauge read by the shift lead'))
        self.service.accept('alice', plan['id'], 'missing_data', 'Engineer', 'Three clear-sky hours are acceptable for this reference case')
        for entry in ('input_availability', 'facility_applicability'):
            self.service.accept('alice', plan['id'], entry, 'Engineer', 'Reference scenario')
        for entry in SITE_ORDER:
            if entry != 'fuel':
                self.service.record_evidence('alice', plan['id'], **evidence(entry))
        final = self.service.get_plan('alice', plan['id'])
        self.assertEqual(final['review_readiness'], {**final['review_readiness'], 'state': 'ready', 'open': [], 'blocking': []})
        for lang, expected in (('en', ['Ready', 'Accepted: Engineer', 'Three clear-sky hours are acceptable for this reference case',
                                       'Gauge read by the shift lead', '1800 L', 'Shift log 14', '2026-07-04 08:00 (UTC+04:00)',
                                       'case_spec.json 0.1-design']),
                               ('zh', ['就绪', '已接受：Engineer', '燃油储量', '1800 L', '规格'])):
            html = render_report(final, lang)
            for part in expected:
                self.assertIn(part, html, (lang, part))

    def test_a_numerical_inconsistency_is_a_traceable_finding_in_the_report(self):
        rows = good_rows()
        rows[5]['diesel_kw'] = 20.0
        self.snapshot = good_packet(rows)
        plan = self.service.calculate('alice', CASE)
        finding = next(entry for entry in plan['review_items'] if entry['id'] == 'power_balance')
        self.assertEqual((finding['layer'], finding['state'], finding['values']['time'], finding['source']), ('numerical', 'failed', stamp(5), ['plan.hourly[]']))
        for lang, sentence in (('en', 'Unserved load of 50.00 kW in the hour starting 2026-07-04 05:00'), ('zh', '2026-07-04 05:00 起的小时出现负荷缺口 50.00 kW')):
            html = render_report(plan, lang)
            self.assertIn(sentence, html)
            self.assertIn('Blocked' if lang == 'en' else '受阻', html)

    def test_the_report_says_when_an_earlier_acceptance_no_longer_applies(self):
        plan = self.service.calculate('alice', CASE)
        self.service.record_evidence('alice', plan['id'], **evidence('critical_load', value=85.0))
        self.service.accept('alice', plan['id'], 'critical_load', 'Engineer', 'Accept 85 kW')
        self.service.record_evidence('alice', plan['id'], **evidence('critical_load', value=95.0))
        html = render_report(self.service.get_plan('alice', plan['id']), 'en')
        self.assertIn('An earlier acceptance no longer applies because the item changed.', html)
        self.assertNotIn('Accepted: Engineer', html)

    def test_report_escapes_evidence_text(self):
        plan = self.service.calculate('alice', CASE)
        self.service.record_evidence('alice', plan['id'], **evidence('equipment', supplied_by='<b>Log</b>', reference='<script>alert(1)</script>'))
        self.service.accept('alice', plan['id'], 'input_availability', '<i>Eng</i>', '<img src=x onerror=1>')
        html = render_report(self.service.get_plan('alice', plan['id']), 'en')
        for raw in ('<script>alert(1)</script>', '<b>Log</b>', '<i>Eng</i>', '<img src=x onerror=1>'):
            self.assertNotIn(raw, html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)

    def test_the_report_states_configuration_source_usage_and_graph_version(self):
        plan = self.service.calculate('alice', CASE)
        for lang, parts in (('en', ['Configuration and source usage', 'SC-PRASLIN-OFFGRID-001 · 0.1-design', 'GFS forecast: Used (GFS via Open-Meteo)',
                                    'FY-4B AGRI L2 SSR (Fengyun): Pending, not used', 'Knowledge graph version']),
                            ('zh', ['配置与数据来源使用', 'GFS 预报: 已使用', '风云四号B AGRI SSR: 待核验，未使用', '知识图谱版本'])):
            html = render_report(plan, lang)
            for part in parts:
                self.assertIn(part, html, (lang, part))
        self.assertIn(plan['graph_version'][:12], render_report(plan, 'en'))

    def test_report_for_a_record_without_review_items_still_renders(self):
        plan = self.service.calculate('alice', CASE)
        for key in ('review_items', 'review_readiness', 'review_evidence', 'review_acceptances', 'review_source'):
            plan.pop(key)
        self.assertIn('<h2>Reviews</h2>', render_report(plan, 'en'))

    def test_report_wording_equals_the_wording_of_the_items(self):
        plan = self.service.calculate('alice', CASE)
        html = render_report(plan, 'en')
        self.assertIn(escape(plan['review_readiness']['text']['en']), html)
        for entry in plan['review_items']:
            self.assertIn(escape(entry['text']['en']), html, entry['id'])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.snapshot = good_packet()
        app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        app.state.energy.runner = lambda payload: self.snapshot
        self.client = TestClient(app)
        self.client.get('/api/energy/status')
        self.plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()

    def body(self, **overrides):
        return {'plan_id': self.plan['id'], 'item': 'fuel', 'status': 'confirmed', 'value': 1800, 'unit': 'L', 'observed_at': OBSERVED,
                'supplied_by': 'Shift log 14', 'reference': 'Log 14', **overrides}

    def test_evidence_round_trip_through_the_plan_endpoint_and_report(self):
        response = self.client.post('/api/energy/site-evidence', json=self.body(), headers=ORIGIN)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()['item'], response.json()['value']), ('fuel', 1800.0))
        fetched = self.client.get('/api/energy/plans/' + self.plan['id']).json()
        self.assertEqual(len(fetched['review_evidence']), 1)
        self.assertEqual({i['id']: i['state'] for i in fetched['review_items']}['fuel'], 'confirmed')
        report = self.client.get('/api/energy/plans/' + self.plan['id'] + '/report?lang=en').text
        self.assertIn('Shift log 14', report)

    def test_invalid_evidence_is_rejected_with_a_reason(self):
        cases = [(self.body(unit='kW'), 422, 'Unit must be L'), (self.body(observed_at='2026-07-04T08:00:00'), 422, 'UTC offset'),
                 (self.body(item='boiler'), 422, None), (self.body(extra=1), 422, None), (self.body(value='1800'), 422, None),
                 (self.body(status='issue', note=None), 422, 'needs a note'), (self.body(plan_id='x'), 422, None)]
        for payload, status, reason in cases:
            response = self.client.post('/api/energy/site-evidence', json=payload, headers=ORIGIN)
            self.assertEqual(response.status_code, status, payload)
            if reason:
                self.assertIn(reason, response.text)
        self.assertEqual(self.client.get('/api/energy/plans/' + self.plan['id']).json()['review_evidence'], [])

    def test_unknown_plan_is_not_found_and_origin_and_role_are_enforced(self):
        self.assertEqual(self.client.post('/api/energy/site-evidence', json=self.body(plan_id='0' * 36), headers=ORIGIN).status_code, 404)
        self.assertEqual(self.client.post('/api/energy/site-evidence', json=self.body()).status_code, 403)
        viewer = {**ORIGIN, 'x-afri-gateway-role': 'viewer', 'x-afri-request-actor': 'viewer-1', 'x-afri-public-origin': 'http://testserver'}
        self.assertEqual(self.client.post('/api/energy/site-evidence', json=self.body(), headers=viewer).status_code, 403)
        self.assertEqual(self.client.post('/api/energy/acceptances', json={'plan_id': self.plan['id'], 'item': 'input_availability', 'accepted_by': 'E', 'rationale': 'R'}, headers=viewer).status_code, 403)
        self.assertEqual(self.client.get('/api/energy/plans/' + self.plan['id']).json()['review_evidence'], [])

    def test_another_identity_cannot_read_or_write_the_records(self):
        self.client.post('/api/energy/site-evidence', json=self.body(), headers=ORIGIN)
        other = TestClient(self.client.app)
        other.get('/api/energy/status')
        self.assertEqual(other.get('/api/energy/plans/' + self.plan['id']).status_code, 404)
        self.assertEqual(other.post('/api/energy/site-evidence', json=self.body(), headers=ORIGIN).status_code, 404)
        self.assertEqual(other.post('/api/energy/acceptances', json={'plan_id': self.plan['id'], 'item': 'input_availability', 'accepted_by': 'E', 'rationale': 'R'}, headers=ORIGIN).status_code, 404)

    def test_acceptance_endpoint(self):
        payload = {'plan_id': self.plan['id'], 'item': 'input_availability', 'accepted_by': 'Engineer', 'rationale': ' Reference case '}
        response = self.client.post('/api/energy/acceptances', json=payload, headers=ORIGIN)
        self.assertEqual((response.status_code, response.json()['rationale']), (200, 'Reference case'))
        fetched = self.client.get('/api/energy/plans/' + self.plan['id']).json()
        self.assertTrue(next(i for i in fetched['review_items'] if i['id'] == 'input_availability')['accepted'])
        self.assertEqual(self.client.post('/api/energy/acceptances', json={**payload, 'item': 'solver'}, headers=ORIGIN).status_code, 409)
        self.assertEqual(self.client.post('/api/energy/acceptances', json={**payload, 'item': 'boiler'}, headers=ORIGIN).status_code, 422)
        self.assertEqual(self.client.post('/api/energy/acceptances', json={**payload, 'rationale': '   '}, headers=ORIGIN).status_code, 422)
        self.assertEqual(self.client.post('/api/energy/acceptances', json={**payload, 'plan_id': '0' * 36}, headers=ORIGIN).status_code, 404)
        self.assertEqual(len(fetched['review_acceptances']), 1)

    def test_the_same_idempotency_key_stores_one_record(self):
        headers = {**ORIGIN, 'Idempotency-Key': 'evidence-1'}
        first = self.client.post('/api/energy/site-evidence', json=self.body(), headers=headers)
        second = self.client.post('/api/energy/site-evidence', json=self.body(), headers=headers)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.json()['evidence_id'], second.json()['evidence_id'])
        self.assertEqual(len(self.client.get('/api/energy/plans/' + self.plan['id']).json()['review_evidence']), 1)

    def test_the_same_idempotency_key_stores_one_acceptance(self):
        headers = {**ORIGIN, 'Idempotency-Key': 'acceptance-key-0001'}
        payload = {'plan_id': self.plan['id'], 'item': 'input_availability', 'accepted_by': 'Engineer', 'rationale': 'Reference case'}
        first = self.client.post('/api/energy/acceptances', json=payload, headers=headers)
        second = self.client.post('/api/energy/acceptances', json=payload, headers=headers)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.json()['acceptance_id'], second.json()['acceptance_id'])
        self.assertEqual(len(self.client.get('/api/energy/plans/' + self.plan['id']).json()['review_acceptances']), 1)

    def test_schema_errors_use_the_standard_list_and_rule_errors_use_a_sentence(self):
        schema = self.client.post('/api/energy/site-evidence', json={'plan_id': self.plan['id'], 'item': 'boiler'}, headers=ORIGIN)
        self.assertEqual((schema.status_code, type(schema.json()['detail']).__name__), (422, 'list'))
        rule = self.client.post('/api/energy/site-evidence', json=self.body(unit='kW'), headers=ORIGIN)
        self.assertEqual((rule.status_code, rule.json()['detail']), (422, 'Unit must be L'))

    def test_infeasible_plan_conflicts(self):
        self.snapshot = {**good_packet(), 'feasible': False, 'plan': None, 'quality': 'infeasible'}
        plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()
        response = self.client.post('/api/energy/site-evidence', json=self.body(plan_id=plan['id']), headers=ORIGIN)
        self.assertEqual(response.status_code, 409)


if __name__ == '__main__':
    unittest.main()
