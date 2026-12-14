"""Derived plan events, review state, outstanding actions, handover report and event questions."""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from server.energy import EnergyService
from server.energy_assistant import EnergyAssistant
from server.energy_events import (describe_action, describe_event, outstanding_actions,
                                  plan_events, review_state)
from server.energy_report import render_report
from server.main import create_app
from test_energy import packet

ORIGIN = {'Origin': 'http://testserver'}
ALL_CHECKS = {'equipment': True, 'fuel': True, 'water': True}


def hourly(**overrides):
    """48 hourly rows from 2026-07-04 00:00 local; overrides map a column to {index: value}."""
    start = datetime(2026, 7, 4)
    rows = []
    for index in range(48):
        rows.append({'time': (start + timedelta(hours=index)).strftime('%Y-%m-%dT%H:00:00+04:00'),
                     'pv_kw': 0.0, 'fixed_load_kw': 70.0, 'water_kw': 0.0, 'diesel_kw': 0.0,
                     'charge_kw': 0.0, 'discharge_kw': 0.0, 'soc': 0.6})
    for column, values in overrides.items():
        for index, value in values.items():
            rows[index][column] = value
    return rows


def plan_packet(rows=None, **top):
    snapshot = packet()
    snapshot['plan'].update(hourly=rows if rows is not None else hourly(), critical_reserve_hours_at_min_soc=2.61)
    snapshot['forecast']['missing_fallback_hours'] = 0
    snapshot.update(top)
    return snapshot


def types(events):
    return [event['type'] for event in events]


class EventTests(unittest.TestCase):
    def test_minimum_soc_uses_the_first_lowest_row(self):
        rows = hourly(soc={7: 0.35, 30: 0.35, 10: 0.5})
        event = next(e for e in plan_events(plan_packet(rows)) if e['type'] == 'minimum_soc')
        self.assertEqual((event['index'], event['soc'], event['time']), (7, 0.35, rows[7]['time']))
        self.assertEqual(event['reserve_hours'], 2.61)

    def test_diesel_windows_are_contiguous_runs_above_one_kilowatt(self):
        rows = hourly(diesel_kw={3: 0.5, 18: 120.0, 19: 160.0, 20: 80.0, 40: 90.0})
        windows = [e for e in plan_events(plan_packet(rows)) if e['type'] == 'diesel_window']
        self.assertEqual([(w['start_index'], w['end_index']) for w in windows], [(18, 20), (40, 40)])
        first = windows[0]
        self.assertEqual((first['hours'], first['peak_kw'], first['energy_kwh']), (3.0, 160.0, 360.0))
        self.assertEqual((first['start_time'], first['end_time']), (rows[18]['time'], rows[20]['time']))

    def test_window_that_runs_to_the_last_hour_is_closed(self):
        windows = [e for e in plan_events(plan_packet(hourly(diesel_kw={46: 50.0, 47: 50.0}))) if e['type'] == 'diesel_window']
        self.assertEqual([(w['start_index'], w['end_index']) for w in windows], [(46, 47)])

    def test_water_window(self):
        rows = hourly(water_kw={10: 20.0, 11: 20.0, 12: 20.0, 13: 20.0})
        window = next(e for e in plan_events(plan_packet(rows)) if e['type'] == 'water_window')
        self.assertEqual((window['start_index'], window['end_index'], window['hours'], window['energy_kwh']), (10, 13, 4.0, 80.0))

    def test_events_are_ordered_warnings_first_then_facts(self):
        rows = hourly(soc={7: 0.35}, diesel_kw={18: 100.0}, water_kw={10: 20.0})
        snapshot = plan_packet(rows, quality='limited')
        snapshot['plan']['mip_gap'] = 0.03
        snapshot['forecast']['missing_fallback_hours'] = 4
        self.assertEqual(types(plan_events(snapshot)),
                         ['solver_limited', 'forecast_fallback', 'minimum_soc', 'diesel_window', 'water_window'])

    def test_solver_limit_and_fallback_carry_their_values(self):
        snapshot = plan_packet(quality='limited')
        snapshot['plan']['mip_gap'] = 0.03
        snapshot['forecast']['missing_fallback_hours'] = 4
        events = {e['type']: e for e in plan_events(snapshot)}
        self.assertEqual(events['solver_limited']['mip_gap'], 0.03)
        self.assertEqual(events['forecast_fallback']['hours'], 4)

    def test_converged_plan_without_missing_inputs_has_no_warnings(self):
        self.assertEqual(types(plan_events(plan_packet())), ['minimum_soc'])

    def test_infeasible_plan_reports_only_the_infeasibility_and_fallback(self):
        snapshot = plan_packet(feasible=False, quality='failed', plan=None)
        snapshot['forecast']['missing_fallback_hours'] = 2
        self.assertEqual(types(plan_events(snapshot)), ['infeasible', 'forecast_fallback'])

    def test_defective_snapshots_never_raise(self):
        bad_rows = [None, 'x', {'soc': None, 'diesel_kw': 'a', 'water_kw': float('nan'), 'time': 5}, {}]
        for snapshot in (None, {}, {'plan': None}, {'plan': {'hourly': 'nope'}}, {'plan': {'hourly': bad_rows}}, plan_packet(bad_rows)):
            self.assertIsInstance(plan_events(snapshot), list)

    def test_values_are_not_taken_from_anywhere_but_the_snapshot(self):
        snapshot = plan_packet(hourly(diesel_kw={5: 100.0}))
        self.assertEqual(plan_events(snapshot), plan_events(snapshot))
        snapshot['plan']['hourly'][5]['diesel_kw'] = 0.0
        self.assertNotIn('diesel_window', types(plan_events(snapshot)))


class StateTests(unittest.TestCase):
    def test_review_state_follows_the_latest_review(self):
        self.assertEqual(review_state([]), 'pending')
        self.assertEqual(review_state([{'status': 'needs_data'}]), 'needs_data')
        self.assertEqual(review_state([{'status': 'needs_data'}, {'status': 'reviewed'}]), 'reviewed')
        self.assertEqual(review_state([{'status': 'reviewed'}, {'status': 'needs_data'}]), 'needs_data')

    def test_fresh_plan_needs_adoption_and_review(self):
        codes = [a['code'] for a in outstanding_actions(plan_packet(), [], None)]
        self.assertEqual(codes, ['adopt_plan', 'complete_review'])

    def test_completed_handover_has_no_outstanding_actions(self):
        reviews = [{'status': 'reviewed', 'checks': ALL_CHECKS}]
        self.assertEqual(outstanding_actions(plan_packet(), reviews, {'selection_id': 1}), [])

    def test_unconfirmed_check_is_outstanding(self):
        reviews = [{'status': 'reviewed', 'checks': {**ALL_CHECKS, 'water': False}}]
        actions = outstanding_actions(plan_packet(), reviews, {'selection_id': 1})
        self.assertEqual(actions, [{'code': 'confirm_check', 'check': 'water'}])

    def test_review_without_checks_is_not_blamed_for_missing_checks(self):
        reviews = [{'status': 'reviewed', 'checks': None}]
        self.assertEqual(outstanding_actions(plan_packet(), reviews, {'selection_id': 1}), [])

    def test_additional_data_request_replaces_review_pending(self):
        reviews = [{'status': 'needs_data', 'checks': None}]
        codes = [a['code'] for a in outstanding_actions(plan_packet(), reviews, {'selection_id': 1})]
        self.assertEqual(codes, ['provide_additional_data'])

    def test_solver_limit_and_fallback_are_outstanding(self):
        snapshot = plan_packet(quality='limited')
        snapshot['plan']['mip_gap'] = 0.03
        snapshot['forecast']['missing_fallback_hours'] = 4
        reviews = [{'status': 'reviewed', 'checks': ALL_CHECKS}]
        actions = outstanding_actions(snapshot, reviews, {'selection_id': 1})
        self.assertEqual(actions, [{'code': 'review_solver_gap', 'gap': 0.03}, {'code': 'check_forecast_fallback', 'hours': 4}])

    def test_infeasible_plan_cannot_be_adopted_so_it_is_not_asked_to_be(self):
        snapshot = plan_packet(feasible=False, quality='failed', plan=None)
        codes = [a['code'] for a in outstanding_actions(snapshot, [], None)]
        self.assertEqual(codes, ['resolve_infeasible', 'complete_review'])


class DescriptionTests(unittest.TestCase):
    def setUp(self):
        rows = hourly(soc={7: 0.35}, diesel_kw={18: 120.0, 19: 160.0}, water_kw={10: 20.0, 11: 20.0})
        self.events = {e['type']: e for e in plan_events(plan_packet(rows))}

    def test_english_descriptions_cite_the_values(self):
        soc = describe_event(self.events['minimum_soc'], 'en')
        for part in ('35.0%', '2026-07-04 08:00', 'end of the hour starting 07:00', '2.61'):
            self.assertIn(part, soc)
        diesel = describe_event(self.events['diesel_window'], 'en')
        for part in ('2026-07-04 18:00 to 2026-07-04 20:00', '2 h', '160 kW', '280 kWh'):
            self.assertIn(part, diesel)
        water = describe_event(self.events['water_window'], 'en')
        self.assertIn('2 h', water)
        self.assertIn('40 kWh', water)

    def test_chinese_descriptions_cite_the_values(self):
        soc = describe_event(self.events['minimum_soc'], 'zh')
        for part in ('35.0%', '2026-07-04 08:00', '07:00时段结束时'):
            self.assertIn(part, soc)
        self.assertIn('柴油', describe_event(self.events['diesel_window'], 'zh'))
        self.assertIn('水处理', describe_event(self.events['water_window'], 'zh'))

    def test_window_end_is_the_end_of_its_last_hour_including_midnight_rollover(self):
        rows = hourly(diesel_kw={3: 200.0, 23: 100.0})
        windows = [e for e in plan_events(plan_packet(rows)) if e['type'] == 'diesel_window']
        self.assertIn('2026-07-04 03:00 to 2026-07-04 04:00 (1 h', describe_event(windows[0], 'en'))
        self.assertIn('2026-07-04 23:00 to 2026-07-05 00:00 (1 h', describe_event(windows[1], 'en'))
        self.assertIn('2026-07-04 03:00 至 2026-07-04 04:00', describe_event(windows[0], 'zh'))

    def test_warnings_have_wording_in_both_languages(self):
        for event in ({'type': 'infeasible'}, {'type': 'solver_limited', 'mip_gap': 0.03}, {'type': 'forecast_fallback', 'hours': 4}):
            self.assertTrue(describe_event(event, 'en'))
            self.assertTrue(describe_event(event, 'zh'))
        self.assertIn('3.00%', describe_event({'type': 'solver_limited', 'mip_gap': 0.03}, 'en'))

    def test_every_action_code_is_described_in_both_languages(self):
        actions = [{'code': 'adopt_plan'}, {'code': 'complete_review'}, {'code': 'provide_additional_data'},
                   {'code': 'confirm_check', 'check': 'fuel'}, {'code': 'review_solver_gap', 'gap': 0.03},
                   {'code': 'check_forecast_fallback', 'hours': 4}, {'code': 'resolve_infeasible'}]
        for action in actions:
            self.assertTrue(describe_action(action, 'en'))
            self.assertTrue(describe_action(action, 'zh'))
        self.assertIn('Fuel and critical load', describe_action({'code': 'confirm_check', 'check': 'fuel'}, 'en'))


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        rows = hourly(soc={7: 0.35}, diesel_kw={18: 120.0, 19: 160.0}, water_kw={10: 20.0, 11: 20.0, 12: 20.0, 13: 20.0})
        self.snapshot = plan_packet(rows)
        self.service = EnergyService(Path(self.temp.name) / 'energy.sqlite3', runner=lambda payload: self.snapshot)

    def plan(self):
        return self.service.calculate('alice', {'case_id': 'amitie_07_04'})

    def test_plan_record_carries_derived_fields(self):
        plan = self.plan()
        self.assertEqual(types(plan['events']), ['minimum_soc', 'diesel_window', 'water_window'])
        self.assertEqual(plan['review_state'], 'pending')
        self.assertEqual([a['code'] for a in plan['outstanding']], ['adopt_plan', 'complete_review'])

    def test_derived_fields_follow_selection_and_reviews(self):
        plan = self.plan()
        self.service.select('alice', plan['id'], 'Chosen')
        self.service.review('alice', plan['id'], 'needs_data', 'Engineer', 'Need fuel data')
        record = self.service.get_plan('alice', plan['id'])
        self.assertEqual(record['review_state'], 'needs_data')
        self.assertEqual([a['code'] for a in record['outstanding']], ['provide_additional_data'])
        self.service.review('alice', plan['id'], 'reviewed', 'Engineer', 'Done', ALL_CHECKS)
        record = self.service.get_plan('alice', plan['id'])
        self.assertEqual((record['review_state'], record['outstanding']), ('reviewed', []))

    def test_derived_items_carry_the_same_wording_as_the_report_and_assistant(self):
        plan = self.plan()
        for item in plan['events']:
            self.assertEqual(item['text'], {'zh': describe_event(item, 'zh'), 'en': describe_event(item, 'en')})
            self.assertTrue(item['text']['zh'] and item['text']['en'])
        for item in plan['outstanding']:
            self.assertEqual(item['text']['en'], describe_action(item, 'en'))

    def test_derived_fields_are_not_stored(self):
        plan = self.plan()
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.service.path)) as db:
            stored = db.execute('SELECT packet FROM energy_plans WHERE id=?', (plan['id'],)).fetchone()[0]
        self.assertNotIn('events', stored)
        self.assertNotIn('outstanding', stored)

    def test_api_returns_the_derived_fields(self):
        app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        app.state.energy.runner = lambda payload: self.snapshot
        client = TestClient(app)
        client.get('/api/energy/status')
        plan = client.post('/api/energy/plans', json={'case_id': 'amitie_07_04'}, headers=ORIGIN).json()
        self.assertEqual(plan['review_state'], 'pending')
        fetched = client.get('/api/energy/plans/' + plan['id']).json()
        self.assertEqual(fetched['events'], plan['events'])


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        rows = hourly(soc={7: 0.35}, diesel_kw={18: 120.0, 19: 160.0}, water_kw={10: 20.0, 11: 20.0, 12: 20.0, 13: 20.0})
        self.snapshot = plan_packet(rows)
        self.service = EnergyService(Path(self.temp.name) / 'energy.sqlite3', runner=lambda payload: self.snapshot)
        self.assistant = EnergyAssistant(self.service)

    def ask(self, question, language):
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        return self.assistant.ask('alice', plan['id'], question, 'events', language)

    def test_lowest_battery_question_cites_the_event(self):
        for language, question in (('en', 'When is the lowest battery level?'), ('zh', '最低电量出现在什么时候？')):
            result = self.ask(question, language)
            self.assertEqual(result['mode'], 'local_retrieval')
            for part in ('35.0%', '2026-07-04 08:00'):
                self.assertIn(part, result['answer'])

    def test_diesel_question_cites_the_window(self):
        for language, question in (('en', 'When does the diesel run?'), ('zh', '柴油什么时候运行？')):
            answer = self.ask(question, language)['answer']
            for part in ('2026-07-04 18:00', '160'):
                self.assertIn(part, answer)

    def test_water_question_cites_the_window(self):
        for language, question in (('en', 'When does water treatment run?'), ('zh', '水处理安排在什么时候？')):
            answer = self.ask(question, language)['answer']
            for part in ('2026-07-04 10:00', '80'):
                self.assertIn(part, answer)

    def test_question_about_an_event_that_does_not_exist_says_so(self):
        self.snapshot = plan_packet(hourly())
        self.service.runner = lambda payload: self.snapshot
        self.assertIn('No diesel', self.ask('When does the diesel run?', 'en')['answer'])
        self.assertIn('没有', self.ask('柴油什么时候运行？', 'zh')['answer'])

    def test_existing_selected_hour_questions_still_win(self):
        answer = self.ask('Why schedule charging, diesel and water at 2026-07-04 12:00?', 'en')['answer']
        self.assertIn('local time', answer)
        self.assertIn('2026-07-04 12:00', answer)

    def test_selected_hour_answer_never_shows_negative_zero(self):
        rows = hourly(diesel_kw={12: -1e-14}, charge_kw={12: -3e-15}, pv_kw={12: 200.0}, soc={12: 0.595})
        self.snapshot = plan_packet(rows)
        self.service.runner = lambda payload: self.snapshot
        for language, question in (('en', 'Why schedule charging, diesel and water at 2026-07-04 12:00?'), ('zh', '为什么在2026-07-04 12:00这样安排充放电、柴油和水处理？')):
            answer = self.ask(question, language)['answer']
            self.assertNotIn('-0.00', answer)
            self.assertIn('diesel generation 0.00 kW' if language == 'en' else '柴油机出力 0.00 kW', answer)

    def test_plan_tool_exposes_events_to_the_model(self):
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        from unittest.mock import Mock, patch
        first = Mock()
        first.json.return_value = {'choices': [{'message': {'content': None, 'tool_calls': [
            {'id': 'c1', 'type': 'function', 'function': {'name': 'energy_plan', 'arguments': '{}'}}]}}]}
        second = Mock()
        second.json.return_value = {'choices': [{'message': {'content': 'The lowest charge is 35.0%.'}}]}
        with patch('server.energy_assistant.requests.post', side_effect=[first, second]):
            result = self.assistant.ask('alice', plan['id'], 'Explain', 'events', 'en', 'test-personal-key', 'deepseek-chat')
        tool_value = next(item['result'] for item in result['tools'] if item['tool'] == 'energy_plan')
        self.assertIn('minimum_soc', types(tool_value['events']))


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        rows = hourly(soc={7: 0.35}, diesel_kw={18: 120.0, 19: 160.0}, water_kw={10: 20.0, 11: 20.0})
        self.service = EnergyService(Path(self.temp.name) / 'energy.sqlite3', runner=lambda payload: plan_packet(rows))

    def test_report_lists_important_windows_and_outstanding_actions(self):
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        english = render_report(self.service.get_plan('alice', plan['id']), 'en')
        for part in ('Important windows', '35.0%', '2026-07-04 18:00', 'Outstanding actions',
                     'Adopt a plan and record the rationale.', 'Complete the operator review.'):
            self.assertIn(part, english)
        chinese = render_report(self.service.get_plan('alice', plan['id']), 'zh')
        for part in ('关键时段', '待办事项'):
            self.assertIn(part, chinese)

    def test_report_of_a_completed_handover_says_nothing_is_outstanding(self):
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        self.service.select('alice', plan['id'], 'Chosen')
        self.service.review('alice', plan['id'], 'reviewed', 'Engineer', 'Done', ALL_CHECKS)
        record = self.service.get_plan('alice', plan['id'])
        self.assertIn('No outstanding actions', render_report(record, 'en'))
        self.assertIn('没有待办事项', render_report(record, 'zh'))

    def test_report_for_an_infeasible_plan_explains_instead_of_listing_windows(self):
        self.service.runner = lambda payload: plan_packet(feasible=False, quality='failed', plan=None)
        plan = self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        english = render_report(self.service.get_plan('alice', plan['id']), 'en')
        self.assertIn('No feasible plan was produced.', english)
        self.assertIn('Resolve the infeasible conditions and recalculate.', english)
        self.assertNotIn('Diesel generation', english)

    def test_report_still_renders_for_records_without_derived_fields(self):
        record = {'id': 'p', 'input_hash': 'h', 'packet': plan_packet(), 'reviews': []}
        self.assertIn('Important windows', render_report(record, 'en'))


if __name__ == '__main__':
    unittest.main()
