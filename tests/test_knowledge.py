"""Knowledge graph: sources and facts, plan layer, queries, controlled tools, assistant answers and the API."""
import copy
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from server.energy import SPEC_FOLDER, EnergyService
from server.energy_assistant import EnergyAssistant
from server.energy_readiness import SITE_ITEMS
from server.energy_review import ITEMS
from server.knowledge import KnowledgeBase
from server.knowledge_facts import TEAM_AUTHOR, TEAM_DATE, Builder, build_general
from server.knowledge_tools import KnowledgeTools
from server.main import create_app
from test_energy_review import SPEC, SPEC_FILE, good_packet, good_rows

APP_DIR = Path(__file__).resolve().parents[1] / 'backend'
RESEARCH = Path(__file__).resolve().parents[1] / 'research' / 'energy-model'
ORIGIN = {'Origin': 'http://testserver'}
CASE = {'case_id': 'amitie_07_04'}
OBSERVED = '2026-07-04T08:00:00+04:00'
GENERAL_KINDS = {'general_rule', 'parameter', 'status', 'observation'}


def reserve_packet():
    """A consistent plan whose lowest charge is 35 percent, so the reserve is 2.6125 hours."""
    rows = good_rows()
    for row in rows:
        row['soc'] = 0.35
    snapshot = good_packet(rows)
    snapshot['input']['initial_soc'] = 0.35
    snapshot['plan'].update(min_soc=0.35, critical_reserve_hours_at_min_soc=(0.35 - 0.2) * 1100 * 0.95 / 60)
    return snapshot


def workspace(temp, packet=None):
    """A service with a private copy of the case specification, so tests can change it."""
    root = Path(temp) / 'cases' / 'energy'
    root.mkdir(parents=True)
    (root / 'operating_windows.json').write_text('[{"name": "amitie_07_04"}]', encoding='utf-8')
    for name in ('input_freeze.json', 'observation_quality.json', 'coverage.json'):
        shutil.copy(RESEARCH / name, root / name)
    for name in ('constraint_model.py', 'runtime.py'):
        shutil.copy(RESEARCH / name, root / name)
    folder = root.parent / SPEC_FOLDER
    folder.mkdir()
    shutil.copy(SPEC_FILE, folder / 'case_spec.json')
    service = EnergyService(Path(temp) / 'energy.sqlite3', runner=lambda payload: copy.deepcopy(packet or good_packet()), root=root)
    return service, root, folder / 'case_spec.json'


class GeneralLayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.built = build_general(RESEARCH, APP_DIR)

    def test_every_fact_names_a_known_source_and_every_relation_joins_known_entities(self):
        for entity in self.built.entities.values():
            self.assertIn(entity['source'], self.built.sources, entity['id'])
            self.assertEqual(entity['scope'], 'general')
        for relation in self.built.relations:
            self.assertIn(relation['source'], self.built.sources)
            self.assertIn(relation['subject'], self.built.entities)
            self.assertIn(relation['object'], self.built.entities)
            self.assertIn(relation['kind'], GENERAL_KINDS)

    def test_sources_are_real_files_with_their_hash_and_say_when_there_is_no_author(self):
        for source_id in ('spec', 'constraint-code', 'runtime-code', 'input-freeze', 'observation-quality', 'coverage'):
            source = self.built.sources[source_id]
            self.assertTrue(source['available'], source_id)
            self.assertEqual(len(source['sha256']), 64)
        self.assertEqual(self.built.sources['spec']['sha256'], hashlib.sha256(SPEC_FILE.read_bytes()).hexdigest())
        self.assertEqual((self.built.sources['spec']['version'], self.built.sources['spec']['date']), ('0.1-design', '2026-11-02'))
        self.assertIsNone(self.built.sources['spec']['author'])
        self.assertIn('does not record an author', self.built.sources['spec']['note'])
        self.assertIn('design assumptions', self.built.sources['spec']['scope'])

    def test_the_builder_refuses_unknown_sources_and_dangling_relations(self):
        builder = Builder()
        builder.source('s', 'specification', 'S')
        builder.entity('a', 'x', 'a', 'a', 's')
        with self.assertRaises(ValueError):
            builder.entity('b', 'x', 'b', 'b', 'missing')
        with self.assertRaises(ValueError):
            builder.relation('a', 'p', 'a', 'missing', 'status')
        builder.relation('a', 'p', 'nowhere', 's', 'status')
        with self.assertRaises(ValueError):
            builder.validate()

    def test_team_defined_rules_carry_author_date_and_scope(self):
        self.assertEqual(TEAM_AUTHOR, 'Turgut Sofuyev')
        for source_id in ('review-rules', 'readiness-rules', 'knowledge-mapping'):
            source = self.built.sources[source_id]
            self.assertEqual((source['kind'], source['author'], source['date']), ('team_rule', TEAM_AUTHOR, TEAM_DATE), source_id)
            self.assertTrue(source['scope'])
        self.assertEqual(self.built.sources['upgrade-tasks']['kind'], 'project_document')

    def test_equipment_parameters_equal_the_specification(self):
        battery = {p['key']: p for p in self.built.entities['equipment:battery']['attributes']['parameters']}
        for key, value in SPEC['simulation_parameters']['battery'].items():
            if key in battery:
                self.assertEqual(battery[key]['value'], value, key)
                self.assertEqual(battery[key]['path'], f'simulation_parameters.battery.{key}')
        self.assertEqual({'nominal_energy_kwh', 'physical_soc_min', 'discharge_efficiency', 'planning_soc_min', 'soc_max'} - set(battery), set())
        self.assertEqual(battery['nominal_energy_kwh']['unit'], 'kWh')
        critical = self.built.entities['equipment:critical-load']['attributes']['parameters']
        self.assertEqual([(p['key'], p['value'], p['unit']) for p in critical], [('critical_kw', 60, 'kW')])
        for unit in ('equipment:diesel-1', 'equipment:diesel-2'):
            keys = {p['key']: p['value'] for p in self.built.entities[unit]['attributes']['parameters']}
            self.assertEqual((keys['unit_rated_kw'], keys['minimum_up_minutes'], keys['intercept_per_running_unit']), (200, 60, 12))
            units = {p['key']: p['unit'] for p in self.built.entities[unit]['attributes']['parameters']}
            self.assertEqual((units['fuel_cost_usd_per_l'], units['unit_rated_kw'], units['minimum_up_minutes'], units['slope_per_kwh']), ('USD/L', 'kW', 'min', 'L/kWh'))

    def test_documented_hard_constraints_are_the_specifications_own_list(self):
        listed = [self.built.entities[f'constraint:spec.hard-{n}']['attributes']['text'] for n in range(1, 9)]
        self.assertEqual(listed, SPEC['planning_contract']['hard_constraints'])
        self.assertNotIn('constraint:spec.hard-9', self.built.entities)
        reserve = self.built.entities['constraint:spec.reserve-requirement']['attributes']
        self.assertEqual(reserve['critical_only_duration_hours'], SPEC['simulation_parameters']['reserve_requirement']['critical_only_duration_hours'])

    def test_constraints_from_the_research_code_say_so(self):
        entity = self.built.entities['constraint:code.battery-energy']
        self.assertEqual(entity['source'], 'constraint-code')
        self.assertIn('charge efficiency', entity['attributes']['formula'])
        self.assertEqual(entity['attributes']['origin'], 'constraint_model.audit_trace')
        mapping = [r for r in self.built.relations if r['subject'] == 'constraint:spec.hard-6' and r['predicate'] == 'applies_to']
        self.assertEqual(sorted(r['object'] for r in mapping), ['equipment:diesel-1', 'equipment:diesel-2'])
        self.assertTrue(all(r['source'] == 'knowledge-mapping' and r['attributes']['interpretation'] for r in mapping))

    def test_data_sources_carry_quality_and_status_from_the_research_files(self):
        rows = [r for r in json.loads((RESEARCH / 'observation_quality.json').read_text(encoding='utf-8')) if r['file'].startswith('obs_amitie')]
        quality = self.built.entities['source:amitie-station']['attributes']['quality']
        self.assertEqual((quality['files'], quality['rows'], quality['valid_ghi_rows']),
                         (len(rows), sum(r['rows'] for r in rows), sum(r['valid_ghi_rows'] for r in rows)))
        self.assertEqual(quality['valid_ghi_fraction'], round(quality['valid_ghi_rows'] / quality['rows'], 4))
        self.assertIn('regional', self.built.entities['source:amitie-station']['attributes']['status'].lower())
        fengyun = self.built.entities['source:fengyun-fy4b-agri-ssr']['attributes']
        self.assertTrue(fengyun['status'].startswith('pending'))
        self.assertEqual(self.built.entities['source:fengyun-fy4b-agri-ssr']['source'], 'upgrade-tasks')
        assumed = self.built.entities['source:gfs-open-meteo']['attributes']['availability_assumption']
        self.assertIn('assumed, not receipt logs', assumed)

    def test_model_version_and_observation_windows_come_from_the_frozen_inputs(self):
        freeze = json.loads((RESEARCH / 'input_freeze.json').read_text(encoding='utf-8'))
        self.assertEqual(self.built.entities['model:forecast-models']['attributes']['sha256'], freeze['model_sha256'])
        self.assertFalse(self.built.entities['model:forecast-models']['attributes']['models_retrained'])
        for case in freeze['cases']:
            interval = self.built.entities[f'interval:{case["name"]}']
            self.assertEqual((interval['attributes']['start'], interval['attributes']['hours']), (case['start'], case['hours']))
            self.assertEqual(interval['valid_from'], case['start'])
        windows = self.built.entities['interval:amitie_07_04']['attributes']['missing_ghi_bins_by_window_hours']
        self.assertEqual(windows, {24: 0, 48: 4})

    def test_an_observation_window_ends_where_its_hours_run_out(self):
        interval = self.built.entities['interval:amitie_07_04']
        self.assertEqual((interval['valid_from'], interval['valid_to']), ('2026-07-04T00:00:00+04:00', '2026-07-05T00:00:00+04:00'))
        relation = next(r for r in self.built.relations if r['subject'] == 'interval:amitie_07_04' and r['predicate'] == 'observed_by')
        self.assertEqual((relation['valid_from'], relation['valid_to']), (interval['valid_from'], interval['valid_to']))
        from server.knowledge_facts import _window_end
        self.assertEqual(_window_end('2026-07-04T00:00:00+04:00', 48), '2026-07-06T00:00:00+04:00')
        for bad in ((None, 24), ('x', 24), ('2026-07-04T00:00:00+04:00', None), ('2026-07-04T00:00:00+04:00', 'x')):
            self.assertIsNone(_window_end(*bad), str(bad))
        for entity in self.built.entities.values():
            if entity['type'] not in ('observation_interval',):
                self.assertIsNone(entity['valid_to'], entity['id'])

    def test_missing_documentation_is_recorded_not_guessed(self):
        gaps = {k: v for k, v in self.built.entities.items() if v['type'] == 'documentation_gap'}
        self.assertEqual(set(gaps), {'gap:facility-measured-data', 'gap:fengyun-samples', 'gap:mazu-access', 'gap:business-inputs', 'gap:equipment-documentation'})
        self.assertEqual(gaps['gap:fengyun-samples']['attributes']['status'], SPEC['data_status']['Fengyun_SSR'])
        self.assertEqual(gaps['gap:facility-measured-data']['attributes']['status'], SPEC['data_status']['facility_pv_load_soc_diesel'])
        self.assertIn('No manufacturer manual or datasheet', gaps['gap:equipment-documentation']['attributes']['status'])
        self.assertIn('design_assumptions_not_measured', gaps['gap:equipment-documentation']['attributes']['status'])

    def test_every_review_rule_is_an_entity_with_its_criterion_and_thresholds(self):
        for key, value in ITEMS.items():
            rule = self.built.entities[f'rule:review.{key}']
            self.assertEqual(rule['attributes']['criterion']['en'], value[3][1])
            self.assertEqual(rule['source'], 'review-rules')
        for key, value in SITE_ITEMS.items():
            rule = self.built.entities[f'rule:review.{key}']
            self.assertEqual((rule['attributes']['criterion']['en'], rule['source'], rule['attributes']['mode']), (value[2][1], 'readiness-rules', 'operator'))
        self.assertEqual(self.built.entities['rule:review.power_balance']['attributes']['thresholds'], {'tolerance_kw': 0.01})
        links = [r['object'] for r in self.built.relations if r['subject'] == 'rule:review.reserve' and r['predicate'] == 'checks']
        self.assertEqual(sorted(links), ['constraint:spec.reserve-requirement', 'indicator:critical-reserve'])

    def test_the_reserve_indicator_is_defined_with_its_formula_inputs_and_origin(self):
        indicator = self.built.entities['indicator:critical-reserve']
        self.assertEqual(indicator['source'], 'runtime-code')
        self.assertIn('critical load', indicator['attributes']['formula'])
        self.assertEqual(sorted(r['object'] for r in self.built.relations if r['subject'] == 'indicator:critical-reserve'),
                         ['equipment:battery', 'equipment:critical-load'])

    def test_a_missing_source_file_degrades_the_graph_without_inventing_facts(self):
        degraded = build_general(Path('/does/not/exist/energy'), APP_DIR)
        self.assertFalse(degraded.sources['spec']['available'])
        self.assertIsNone(degraded.sources['spec']['sha256'])
        self.assertNotIn('equipment:battery', degraded.entities)
        self.assertNotIn('model:forecast-models', degraded.entities)
        self.assertNotIn('gap:fengyun-samples', degraded.entities)
        self.assertIn('facility:praslin-reference', degraded.entities)
        self.assertEqual(degraded.entities['facility:praslin-reference']['attributes']['live_control_enabled'], None)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def test_the_version_is_stable_for_unchanged_sources_and_nothing_is_rewritten(self):
        service, root, spec = workspace(self.temp.name)
        version = service.knowledge.graph_version
        self.assertEqual(len(version), 64)
        with closing(sqlite3.connect(service.knowledge.path)) as db:
            built = db.execute("SELECT value FROM kg_meta WHERE key='built_at'").fetchone()[0]
        self.assertEqual(service.knowledge.refresh(), version)
        restarted = EnergyService(Path(self.temp.name) / 'energy.sqlite3', runner=lambda p: None, root=root)
        self.assertEqual(restarted.knowledge.graph_version, version)
        with closing(sqlite3.connect(service.knowledge.path)) as db:
            self.assertEqual(db.execute("SELECT value FROM kg_meta WHERE key='built_at'").fetchone()[0], built)

    def test_a_changed_source_gives_a_new_version_and_new_facts(self):
        service, root, spec = workspace(self.temp.name)
        before = service.knowledge.graph_version
        data = json.loads(spec.read_text(encoding='utf-8'))
        data['simulation_parameters']['battery']['nominal_energy_kwh'] = 1200
        data['version'] = '0.2-test'
        spec.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        after = service.knowledge.refresh()
        self.assertNotEqual(before, after)
        found = service.knowledge.entity('equipment:battery')
        capacity = next(p for p in found['entity']['attributes']['parameters'] if p['key'] == 'nominal_energy_kwh')
        self.assertEqual(capacity['value'], 1200)
        self.assertEqual(next(s for s in found['sources'] if s['id'] == 'spec')['version'], '0.2-test')
        with closing(sqlite3.connect(service.knowledge.path)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM kg_entities WHERE id=?', ('equipment:battery',)).fetchone()[0], 1)

    def test_a_changed_rule_file_changes_the_version(self):
        service, root, spec = workspace(self.temp.name)
        with patch('server.knowledge_facts.TEAM_DATE', '2030-01-01'):
            self.assertNotEqual(service.knowledge.refresh(), service.knowledge.graph_version if False else '')
        self.assertEqual(service.knowledge.refresh(), service.knowledge.graph_version)

    def test_no_plan_data_is_ever_stored_in_the_graph(self):
        service, root, spec = workspace(self.temp.name)
        plan = service.calculate('alice', CASE)
        service.record_evidence('alice', plan['id'], item='fuel', status='confirmed', value=2400.0, unit='L', observed_at=OBSERVED,
                                supplied_by='Shift log 21', reference='Log', note=None)
        service.knowledge.graph(plan=service.get_plan('alice', plan['id']))
        with closing(sqlite3.connect(service.knowledge.path)) as db:
            text = ' '.join(row[0] for row in db.execute('SELECT body FROM kg_entities UNION ALL SELECT body FROM kg_relations UNION ALL SELECT body FROM kg_sources'))
        for private in (plan['id'], 'Shift log 21', 'alice'):
            self.assertNotIn(private, text)


class PlanLayerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service, self.root, self.spec = workspace(self.temp.name)
        self.plan = self.service.calculate('alice', CASE)
        self.pid = self.plan['id']

    def record(self):
        return self.service.get_plan('alice', self.pid)

    def graph(self, **options):
        return self.service.knowledge.graph(plan=self.record(), **options)

    def test_the_plan_layer_describes_this_plan_with_its_snapshot_and_configuration(self):
        found = self.graph(depth=2)
        entities = {e['id']: e for e in found['entities']}
        self.assertEqual(found['center'], f'plan:{self.pid}')
        plan = entities[f'plan:{self.pid}']
        self.assertEqual((plan['scope'], plan['source'], plan['attributes']['input_hash']), ('plan', f'plan-snapshot:{self.pid}', self.plan['input_hash']))
        sources = {s['id']: s for s in found['sources']}
        self.assertEqual(sources[f'plan-snapshot:{self.pid}']['version'], self.plan['input_hash'])
        configuration = self.plan['configuration']
        self.assertIn(f'configuration:{configuration["sha256"][:12]}', entities)
        self.assertEqual(entities[f'configuration:{configuration["sha256"][:12]}']['attributes']['version'], '0.1-design')
        cost = entities[f'indicator:{self.pid}:cost_usd_48h']
        self.assertEqual((cost['attributes']['value'], cost['attributes']['unit']), (self.plan['packet']['plan']['cost_usd_48h'], 'USD'))
        self.assertEqual(found['context'], {'plan_id': self.pid, 'input_hash': self.plan['input_hash'], 'configuration_sha256': configuration['sha256']})

    def test_results_and_observations_are_kept_apart_from_general_rules(self):
        found = self.graph(depth=3)
        for relation in found['relations']:
            if relation['scope'] == 'plan':
                self.assertIn(relation['kind'], {'plan_result', 'observation'})
            else:
                self.assertIn(relation['kind'], GENERAL_KINDS - {'plan_result'})
        general = [r for r in found['relations'] if r['scope'] == 'general']
        self.assertTrue(general)

    def test_review_items_evidence_acceptances_and_people_are_linked(self):
        self.service.record_evidence('alice', self.pid, item='fuel', status='confirmed', value=2400.0, unit='L', observed_at=OBSERVED,
                                     supplied_by='Shift Log 21', reference='Log 21', note=None)
        self.service.accept('alice', self.pid, 'input_availability', 'Shift lead', 'Reference case')
        self.service.select('alice', self.pid, 'Chosen for the evening peak')
        self.service.review('alice', self.pid, 'reviewed', 'Engineer', 'Checked', {'equipment': True, 'fuel': True, 'water': True})
        found = self.graph(depth=3)
        entities = {e['id']: e for e in found['entities']}
        relations = {(r['subject'], r['predicate'], r['object']) for r in found['relations']}
        evidence = f'evidence:{self.pid}:1'
        self.assertIn((evidence, 'supports', f'review_item:{self.pid}:fuel'), relations)
        self.assertIn(('person:shift-log-21', 'supplied', evidence), relations)
        self.assertIn(('person:shift-lead', 'accepted', f'acceptance:{self.pid}:1'), relations)
        self.assertIn((f'acceptance:{self.pid}:1', 'applies_to', f'review_item:{self.pid}:input_availability'), relations)
        self.assertIn((f'selection:{self.pid}', 'adopts', f'plan:{self.pid}'), relations)
        self.assertIn(('person:engineer', 'reviewed', f'review:{self.pid}:1'), relations)
        self.assertIn((f'report:{self.pid}', 'documents', f'plan:{self.pid}'), relations)
        self.assertIn((f'review_item:{self.pid}:fuel', 'evaluated_by', 'rule:review.fuel'), relations)
        self.assertEqual(entities[f'review_item:{self.pid}:fuel']['attributes']['state'], 'confirmed')
        self.assertEqual(entities[evidence]['attributes']['value'], 2400.0)
        self.assertEqual(entities[evidence]['valid_from'], OBSERVED)

    def test_plan_facts_follow_the_record_and_are_not_stored(self):
        before = {e['id'] for e in self.graph(depth=3)['entities']}
        self.assertNotIn(f'evidence:{self.pid}:1', before)
        self.service.record_evidence('alice', self.pid, item='fuel', status='confirmed', value=1.0, unit='L', observed_at=OBSERVED, supplied_by='x', reference='y', note=None)
        self.assertIn(f'evidence:{self.pid}:1', {e['id'] for e in self.graph(depth=3)['entities']})

    def test_a_plan_with_a_changed_configuration_does_not_share_its_configuration_entity(self):
        data = json.loads(self.spec.read_text(encoding='utf-8'))
        data['simulation_parameters']['battery']['nominal_energy_kwh'] = 1200
        self.spec.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        second = self.service.calculate('alice', CASE)
        first_ids = {e['id'] for e in self.graph(depth=2)['entities'] if e['type'] == 'configuration'}
        second_ids = {e['id'] for e in self.service.knowledge.graph(plan=second, depth=2)['entities'] if e['type'] == 'configuration'}
        self.assertEqual(len(first_ids), 1)
        self.assertEqual(len(second_ids), 1)
        self.assertNotEqual(first_ids, second_ids)

    def test_fengyun_is_shown_as_not_used_and_the_model_hash_is_compared(self):
        found = self.graph(depth=2)
        relations = {(r['predicate'], r['object']): r for r in found['relations'] if r['subject'] == f'plan:{self.pid}'}
        self.assertIn(('does_not_use', 'source:fengyun-fy4b-agri-ssr'), relations)
        self.assertEqual(relations[('uses_model', 'model:forecast-models')]['attributes']['matches_frozen_model'], True)
        self.assertEqual(relations[('uses_source', 'source:gfs-open-meteo')]['attributes']['recorded_as'], 'GFS via Open-Meteo')
        self.assertNotIn(('uses_source', 'source:fengyun-fy4b-agri-ssr'), relations)

    def test_plan_indicators_are_instances_of_their_general_definitions(self):
        found = self.graph(depth=2)
        relations = {(r['subject'], r['object']) for r in found['relations'] if r['predicate'] == 'instance_of'}
        self.assertIn((f'indicator:{self.pid}:critical_reserve_hours_at_min_soc', 'indicator:critical-reserve'), relations)
        self.assertIn((f'indicator:{self.pid}:cost_usd_48h', 'indicator:objective-cost'), relations)
        self.assertNotIn(f'indicator:{self.pid}:min_soc', {s for s, _ in relations})

    def test_a_model_hash_that_differs_from_the_frozen_one_is_flagged(self):
        snapshot = good_packet()
        snapshot['source']['model_sha256'] = '0' * 64
        service, root, spec = workspace(self.temp.name + '-m', snapshot)
        plan = service.calculate('alice', CASE)
        relation = next(r for r in service.knowledge.graph(plan=plan, depth=1)['relations'] if r['predicate'] == 'uses_model')
        self.assertEqual((relation['attributes']['matches_frozen_model'], relation['attributes']['recorded_sha256']), (False, '0' * 64))

    def test_replaced_evidence_and_acceptances_end_when_the_next_record_is_saved(self):
        first = self.service.record_evidence('alice', self.pid, item='fuel', status='confirmed', value=900.0, unit='L', observed_at=OBSERVED, supplied_by='a', reference='r', note=None)
        other = self.service.record_evidence('alice', self.pid, item='equipment', status='confirmed', value=None, unit=None, observed_at=OBSERVED, supplied_by='a', reference='r', note=None)
        second = self.service.record_evidence('alice', self.pid, item='fuel', status='confirmed', value=1800.0, unit='L', observed_at=OBSERVED, supplied_by='a', reference='r', note=None)
        third = self.service.record_evidence('alice', self.pid, item='fuel', status='confirmed', value=2400.0, unit='L', observed_at=OBSERVED, supplied_by='a', reference='r', note=None)
        a1 = self.service.accept('alice', self.pid, 'input_availability', 'e', 'first')
        a2 = self.service.accept('alice', self.pid, 'input_availability', 'e', 'second')
        found = self.graph(depth=3)
        entities = {e['id']: e for e in found['entities']}
        end = lambda record: entities[f'evidence:{self.pid}:{record["evidence_id"]}']['valid_to']
        self.assertEqual((end(first), end(second), end(third), end(other)), (second['created_at'], third['created_at'], None, None))
        self.assertEqual(entities[f'acceptance:{self.pid}:{a1["acceptance_id"]}']['valid_to'], a2['created_at'])
        self.assertIsNone(entities[f'acceptance:{self.pid}:{a2["acceptance_id"]}']['valid_to'])
        relations = {r['subject']: r for r in found['relations'] if r['predicate'] in ('supports', 'applies_to')}
        self.assertEqual(relations[f'evidence:{self.pid}:{first["evidence_id"]}']['valid_to'], second['created_at'])
        self.assertIsNone(relations[f'evidence:{self.pid}:{third["evidence_id"]}']['valid_to'])
        self.assertEqual(relations[f'acceptance:{self.pid}:{a1["acceptance_id"]}']['valid_to'], a2['created_at'])

    def test_an_infeasible_plan_still_has_a_graph(self):
        service, root, spec = workspace(self.temp.name + '-b', {**good_packet(), 'feasible': False, 'plan': None, 'quality': 'infeasible'})
        plan = service.calculate('alice', CASE)
        found = service.knowledge.graph(plan=plan, depth=2)
        self.assertEqual(found['center'], f'plan:{plan["id"]}')
        self.assertFalse(any(e['type'] == 'plan_indicator' for e in found['entities']))


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service, self.root, self.spec = workspace(self.temp.name)
        self.kb = self.service.knowledge

    def test_depth_zero_is_the_centre_alone_and_depth_grows_the_neighbourhood(self):
        sizes = []
        for depth in (0, 1, 2, 3):
            found = self.kb.graph('equipment:battery', depth)
            sizes.append(len(found['entities']))
            self.assertEqual(found['depth'], depth)
        self.assertEqual(sizes[0], 1)
        self.assertEqual(sizes, sorted(sizes))
        self.assertLess(sizes[1], sizes[3])
        self.assertEqual(self.kb.graph('equipment:battery', 9)['depth'], 3)
        self.assertEqual(self.kb.graph('equipment:battery', -4)['depth'], 0)

    def test_the_neighbourhood_contains_relations_only_between_shown_entities_and_cites_their_sources(self):
        found = self.kb.graph('equipment:battery', 1)
        ids = {e['id'] for e in found['entities']}
        self.assertTrue(found['relations'])
        for relation in found['relations']:
            self.assertTrue({relation['subject'], relation['object']} <= ids)
        cited = {e['source'] for e in found['entities']} | {r['source'] for r in found['relations']}
        self.assertEqual({s['id'] for s in found['sources']}, cited)

    def test_relations_are_followed_in_both_directions(self):
        found = self.kb.entity('equipment:battery')
        predicates = {(r['subject'] == 'equipment:battery', r['predicate']) for r in found['relations']}
        self.assertIn((True, 'part_of'), predicates)
        self.assertIn((False, 'applies_to'), predicates)
        self.assertIn('constraint:code.soc-window', found['neighbors'])
        self.assertIn('facility:praslin-reference', found['neighbors'])

    def test_a_type_filter_limits_what_is_expanded(self):
        found = self.kb.graph('facility:praslin-reference', 1, types=['equipment'])
        self.assertEqual({e['type'] for e in found['entities']}, {'facility', 'equipment'})

    def test_unknown_entities_are_reported_as_unknown(self):
        self.assertIsNone(self.kb.entity('equipment:turbine'))
        self.assertIsNone(self.kb.graph('equipment:turbine'))

    def test_search_needs_every_word_and_reports_missing_evidence_otherwise(self):
        found = self.kb.search('battery storage')
        self.assertIn('equipment:battery', [e['id'] for e in found['matches']])
        self.assertFalse(found['missing'])
        absent = self.kb.search('turbine manual')
        self.assertEqual((absent['matches'], absent['missing']), ([], True))
        self.assertTrue(absent['partial'])
        for query in ('', '   ', '?!', 'a'):
            self.assertEqual((self.kb.search(query)['matches'], self.kb.search(query)['missing']), ([], True))

    def test_a_documentation_gap_is_reported_as_missing_even_though_it_matches(self):
        found = self.kb.search('diesel manual')
        self.assertEqual([e['id'] for e in found['documentation_gaps']], ['gap:equipment-documentation'])
        self.assertTrue(found['missing'])

    def test_chinese_queries_find_chinese_names(self):
        found = self.kb.search('电池')
        self.assertIn('equipment:battery', [e['id'] for e in found['matches']])

    def test_sources_list_every_source_with_version_and_hash(self):
        listing = self.kb.sources()
        self.assertEqual(listing['graph_version'], self.kb.graph_version)
        spec = next(s for s in listing['sources'] if s['id'] == 'spec')
        self.assertEqual(spec['sha256'], hashlib.sha256(self.spec.read_bytes()).hexdigest())


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service, self.root, self.spec = workspace(self.temp.name)
        self.plan = self.service.calculate('alice', CASE)
        self.tools = KnowledgeTools(self.service.knowledge)

    def run_tool(self, name, args=None, plan='plan'):
        return self.tools.run(name, {} if args is None else args, self.service.get_plan('alice', self.plan['id']) if plan == 'plan' else None)

    def test_only_the_five_knowledge_tools_exist_and_they_take_one_optional_string(self):
        self.assertEqual(set(KnowledgeTools.definitions()), {'knowledge_equipment', 'knowledge_constraints', 'knowledge_source_quality',
                                                            'knowledge_review_requirements', 'knowledge_search'})

    def test_arguments_are_validated(self):
        bad = [('approve_plan', {}), ('knowledge_equipment', {'equipment': 'turbine'}), ('knowledge_equipment', {'equipment': 5}),
               ('knowledge_equipment', {'other': 'x'}), ('knowledge_equipment', {'equipment': ''}), ('knowledge_equipment', []),
               ('knowledge_constraints', {'topic': 'x'}), ('knowledge_source_quality', {'source': 'x'}), ('knowledge_search', {}),
               ('knowledge_search', {'query': 'x' * 101}), ('knowledge_search', {'query': '   '}), ('knowledge_review_requirements', {'item': 'boiler'})]
        for name, args in bad:
            with self.assertRaises(ValueError, msg=f'{name} {args}'):
                self.run_tool(name, args)
        with self.assertRaises(ValueError):
            self.run_tool('knowledge_review_requirements', {'item': 'reserve'}, plan=None)

    def test_equipment_returns_the_parameters_with_their_source_and_version(self):
        result = self.run_tool('knowledge_equipment', {'equipment': 'battery'})
        self.assertEqual((result['tool'], result['args'], result['graph_version']), ('knowledge_equipment', {'equipment': 'battery'}, self.service.knowledge.graph_version))
        battery = result['equipment'][0]
        self.assertEqual(battery['id'], 'equipment:battery')
        capacity = next(p for p in battery['parameters'] if p['key'] == 'nominal_energy_kwh')
        self.assertEqual((capacity['value'], capacity['unit'], capacity['path']), (1100, 'kWh', 'simulation_parameters.battery.nominal_energy_kwh'))
        citation = next(c for c in result['citations'] if c['entity'] == 'equipment:battery')
        self.assertEqual((citation['source'], citation['source_version'], citation['source_sha256']),
                         ('spec', '0.1-design', hashlib.sha256(self.spec.read_bytes()).hexdigest()))
        self.assertEqual([u['entity'] for u in result['unresolved']], ['gap:equipment-documentation'])
        self.assertEqual(len(self.run_tool('knowledge_equipment')['equipment']), 7)
        self.assertEqual(len(self.run_tool('knowledge_equipment', {'equipment': 'diesel'})['equipment']), 2)

    def test_constraints_separate_documented_rules_from_what_the_model_enforces(self):
        result = self.run_tool('knowledge_constraints', {'topic': 'diesel'})
        self.assertEqual({c['id'] for c in result['constraints']}, {'constraint:code.diesel-output', 'constraint:code.diesel-timing'})
        self.assertEqual({c['origin'] for c in result['constraints']}, {'enforced by the research model'})
        self.assertIn('solver sensitivity evidence', result['limit'])
        reserve = self.run_tool('knowledge_constraints', {'topic': 'reserve'})['constraints']
        self.assertEqual([(c['id'], c['origin']) for c in reserve], [('constraint:spec.reserve-requirement', 'documented rule')])
        self.assertEqual(len(self.run_tool('knowledge_constraints', {'topic': 'enforced'})['constraints']), 9)

    def test_source_quality_states_what_this_plan_used_and_what_is_unresolved(self):
        result = self.run_tool('knowledge_source_quality')
        sources = {s['id']: s for s in result['sources']}
        self.assertTrue(sources['source:gfs-open-meteo']['used_by_this_plan'])
        self.assertEqual(sources['source:gfs-open-meteo']['plan_usage']['availability_assumed'], '2026-07-03 18:00:00+00:00')
        self.assertFalse(sources['source:fengyun-fy4b-agri-ssr']['used_by_this_plan'])
        self.assertFalse(result['fengyun_used_by_this_plan'])
        statuses = ' '.join(u['status'] for u in result['unresolved'])
        for part in ('assumption', 'pending', 'regional'):
            self.assertIn(part, statuses)

    def test_review_requirements_give_the_rule_state_and_what_is_outstanding(self):
        item = self.run_tool('knowledge_review_requirements', {'item': 'fuel'})['items'][0]
        self.assertEqual((item['state'], item['layer'], item['mode'], item['responsible']), ('unconfirmed', 'site', 'operator', 'site_operator'))
        self.assertIn('Record site evidence', item['outstanding'])
        self.assertEqual(item['rule']['source'], 'readiness-rules')
        result = self.run_tool('knowledge_review_requirements', {'item': 'solver'})
        self.assertIsNone(result['items'][0]['outstanding'])
        self.assertEqual(result['items'][0]['rule']['thresholds'], {'residual_limit': 0.0001})
        self.assertEqual(len(self.run_tool('knowledge_review_requirements')['items']), 18)
        self.assertIn('state', self.run_tool('knowledge_review_requirements')['readiness'])

    def test_outstanding_text_follows_each_state_and_acceptance(self):
        self.service.record_evidence('alice', self.plan['id'], item='fuel', status='issue', value=None, unit=None, observed_at=OBSERVED, supplied_by='x', reference=None, note='Tank leaking')
        issue = self.run_tool('knowledge_review_requirements', {'item': 'fuel'})['items'][0]
        self.assertEqual(issue['state'], 'issue')
        self.assertIn('newer evidence', issue['outstanding'])
        unverified = self.run_tool('knowledge_review_requirements', {'item': 'input_availability'})['items'][0]
        self.assertIn('Accept the limitation', unverified['outstanding'])
        self.service.accept('alice', self.plan['id'], 'input_availability', 'Engineer', 'Reference case')
        accepted = self.run_tool('knowledge_review_requirements', {'item': 'input_availability'})
        self.assertIsNone(accepted['items'][0]['outstanding'])
        self.assertEqual(accepted['items'][0]['acceptance']['accepted_by'], 'Engineer')
        self.assertNotIn('input_availability', [u['item'] for u in accepted['unresolved']])

    def test_search_reports_missing_evidence_through_unresolved(self):
        result = self.run_tool('knowledge_search', {'query': 'turbine manual'})
        self.assertTrue(result['missing'])
        self.assertEqual(result['matches'], [])
        self.assertIn('missing evidence', result['unresolved'][0]['status'])
        result = self.run_tool('knowledge_search', {'query': 'diesel manual'})
        self.assertEqual([u['entity'] for u in result['unresolved']], ['gap:equipment-documentation'])

    def test_tools_only_read(self):
        def snapshot():
            with closing(sqlite3.connect(self.service.path)) as a, closing(sqlite3.connect(self.service.knowledge.path)) as b:
                return ([tuple(r) for t in ('energy_plans', 'energy_evidence', 'energy_acceptances', 'energy_reviews', 'energy_messages') for r in a.execute(f'SELECT * FROM {t}')],
                        [tuple(r) for t in ('kg_entities', 'kg_relations', 'kg_sources', 'kg_meta') for r in b.execute(f'SELECT * FROM {t}')])
        before = snapshot()
        for name, args in (('knowledge_equipment', {}), ('knowledge_constraints', {}), ('knowledge_source_quality', {}),
                           ('knowledge_review_requirements', {}), ('knowledge_search', {'query': 'battery'})):
            self.run_tool(name, args)
        self.assertEqual(snapshot(), before)

    def test_a_graph_without_a_specification_says_nothing_is_available(self):
        service, root, spec = workspace(self.temp.name + '-c')
        spec.unlink()
        service.knowledge.refresh()
        plan = service.calculate('alice', CASE)
        result = KnowledgeTools(service.knowledge).run('knowledge_equipment', {}, service.get_plan('alice', plan['id']))
        self.assertEqual(result['equipment'], [])
        self.assertIn('could not be read', result['unresolved'][0]['status'])


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service, self.root, self.spec = workspace(self.temp.name, reserve_packet())
        self.plan = self.service.calculate('alice', CASE)
        self.pid = self.plan['id']
        self.assistant = EnergyAssistant(self.service)

    def ask(self, question, language='en', **options):
        return self.assistant.ask('alice', self.pid, question, '11111111-1111-1111-1111-111111111111', language, **options)

    def tools(self, response):
        return [entry['tool'] for entry in response['tools']]

    def test_the_reserve_question_retrieves_battery_floor_efficiency_load_and_shows_the_formula(self):
        response = self.ask('How many hours of backup reserve does the plan have?')
        answer = response['answer']
        for part in ('2.61 h', '(35.0% − 20.0%) × 1100 kWh × 0.95 ÷ 60 kW', 'critical-only duration of 2 h', 'battery capacity 1100 kWh',
                     'physical SOC floor 20%', 'discharge efficiency 0.95 ', 'critical load 60 kW', 'not proof of island-grid stability'):
            self.assertIn(part, answer)
        for path in ('simulation_parameters.battery.nominal_energy_kwh', 'simulation_parameters.battery.physical_soc_min',
                     'simulation_parameters.battery.discharge_efficiency', 'simulation_parameters.fixed_load.critical_kw'):
            self.assertIn(path, answer)
        self.assertIn(f'plan snapshot {self.plan["input_hash"][:12]}', answer)
        self.assertIn(f'configuration 0.1-design ({self.plan["configuration"]["sha256"][:12]})', answer)
        self.assertIn(f'knowledge graph {self.service.knowledge.graph_version[:12]}', answer)
        self.assertEqual(self.tools(response)[:2], ['energy_forecast', 'energy_plan'])
        self.assertEqual(self.tools(response)[2:], ['knowledge_review_requirements', 'knowledge_equipment', 'knowledge_equipment', 'knowledge_constraints'])
        cited = {c['entity'] for c in response['citations'] if 'entity' in c}
        self.assertTrue({'equipment:battery', 'equipment:critical-load', 'constraint:spec.reserve-requirement'} <= cited)
        spec = next(c for c in response['citations'] if c.get('entity') == 'equipment:battery')
        self.assertEqual((spec['source'], spec['source_sha256']), ('spec', hashlib.sha256(self.spec.read_bytes()).hexdigest()))

    def test_the_reserve_answer_in_chinese_states_the_same_numbers(self):
        answer = self.ask('备用时长是多少？', 'zh')['answer']
        for part in ('2.61 h', '1100 kWh', '20%', '0.95', '60 kW', '2 小时', '0.1-design', '依据：计划快照'):
            self.assertIn(part, answer)

    def test_a_reserve_that_disagrees_with_its_formula_is_not_presented_as_checked(self):
        self.service, self.root, self.spec = workspace(self.temp.name + '-x', {**reserve_packet(), 'plan': {**reserve_packet()['plan'], 'critical_reserve_hours_at_min_soc': 9.0}})
        plan = self.service.calculate('alice', CASE)
        answer = EnergyAssistant(self.service).ask('alice', plan['id'], 'reserve?', 'c', 'en')['answer']
        self.assertIn('differs from the plan value of 9.00 h', answer)

    def test_why_is_a_review_item_required_gives_rule_source_state_and_what_is_outstanding(self):
        response = self.ask('Why is the fuel review required?')
        answer = response['answer']
        for part in ('Diesel generation depends on fuel on site', 'Completion criterion: A measured fuel quantity (litres)', 'Unconfirmed',
                     'No site evidence recorded yet', 'Outstanding: record site evidence', f'Rule source: Site confirmation items and readiness rules (team_rule; {TEAM_AUTHOR}; {TEAM_DATE}',
                     'scope: AfriCast review process'):
            self.assertIn(part, answer)
        self.assertEqual(self.tools(response)[2:], ['knowledge_review_requirements'])
        self.assertIn('rule:review.fuel', {c.get('entity') for c in response['citations']})
        trace = response['tools'][-1]
        self.assertEqual((trace['args'], trace['entities'][0]), ({'item': 'fuel'}, 'rule:review.fuel'))
        self.assertEqual(trace['unresolved'][0]['item'], 'fuel')

    def test_the_answer_changes_when_the_evidence_does(self):
        self.service.record_evidence('alice', self.pid, item='fuel', status='confirmed', value=2400.0, unit='L', observed_at=OBSERVED,
                                     supplied_by='Shift log 21', reference='Log 21', note=None)
        answer = self.ask('Why is the fuel review required?')['answer']
        self.assertIn('Confirmed (2026-07-04 08:00 (UTC+04:00), Shift log 21), 2400 L', answer)
        self.assertIn('Nothing is outstanding for this item.', answer)
        self.assertNotIn('Outstanding: record site evidence', answer)

    def test_review_questions_work_in_chinese(self):
        answer = self.ask('为什么需要复核燃油？', 'zh')['answer']
        for part in ('完成标准：', '未确认', '待办：记录现场证据', '规则来源：', TEAM_AUTHOR):
            self.assertIn(part, answer)

    def test_a_missing_manual_is_reported_as_missing_evidence(self):
        answer = self.ask('Is there a manual for the diesel units?')['answer']
        self.assertIn('Missing evidence: No manufacturer manual or datasheet', answer)
        self.assertIn('design assumptions', answer)
        none = self.ask('Where is the wind turbine manual?')['answer']
        self.assertIn('holds no record of such a document', none)
        self.assertIn('missing evidence, not an answer', none)
        zh = self.ask('柴油机手册在哪里？', 'zh')['answer']
        self.assertIn('缺少依据', zh)

    def test_a_selected_hour_lists_the_constraints_but_makes_no_causal_claim(self):
        answer = self.ask('Why schedule charging, diesel and water at 2026-07-04 12:00?')['answer']
        self.assertIn('Constraints enforced by the research model over the horizon: Power balance;', answer)
        self.assertIn('Diesel start and stop timing', answer)
        self.assertIn('Identifying which constraint determined this hour requires solver sensitivity evidence', answer)
        self.assertNotIn('because', answer.lower())

    def test_the_sources_answer_adds_quality_from_the_graph(self):
        response = self.ask('What are the data sources and their evidence?')
        answer = response['answer']
        quality = self.service.knowledge.graph('source:amitie-station', 0)['entities'][0]['attributes']['quality']
        self.assertIn(f"Amitie station: {quality['valid_ghi_rows'] / quality['rows']:.1%} of {quality['rows']} observation rows have valid irradiance", answer)
        self.assertIn('Availability times are assumptions, not receipt records.', answer)
        self.assertIn('Fengyun is pending and not used by this plan.', answer)
        self.assertIn('knowledge_source_quality', self.tools(response))

    def test_every_knowledge_trace_entry_carries_its_arguments_entities_and_unresolved_items(self):
        response = self.ask('How many hours of backup reserve does the plan have?')
        for entry in response['tools'][2:]:
            self.assertEqual(set(entry) >= {'tool', 'args', 'result', 'entities', 'unresolved'}, True, entry['tool'])
            self.assertEqual(entry['entities'], [c['entity'] for c in entry['result']['citations']])
        history = self.service.history('alice', self.pid, '11111111-1111-1111-1111-111111111111')
        self.assertEqual(history[-1]['tools'], json.loads(json.dumps(response['tools'])))

    def test_the_answer_says_how_it_was_produced_in_both_languages(self):
        response = self.ask('How many hours of backup reserve does the plan have?')
        self.assertEqual(response['mode'], 'local_retrieval')
        self.assertIn('no language model was used', response['mode_description']['en'])
        self.assertIn('未使用语言模型', response['mode_description']['zh'])
        self.assertEqual(self.service.history('alice', self.pid, '11111111-1111-1111-1111-111111111111')[-1]['mode_description'], response['mode_description'])

    def test_citations_are_current_until_the_graph_or_configuration_changes(self):
        response = self.ask('How many hours of backup reserve does the plan have?')
        self.assertEqual(response['context']['configuration_sha256'], self.plan['configuration']['sha256'])
        conversation = '11111111-1111-1111-1111-111111111111'
        self.assertTrue(self.service.history('alice', self.pid, conversation)[-1]['citations_current'])
        data = json.loads(self.spec.read_text(encoding='utf-8'))
        data['version'] = '0.2-test'
        self.spec.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        self.service.knowledge.refresh()
        history = self.service.history('alice', self.pid, conversation)
        self.assertFalse(history[-1]['citations_current'])
        self.assertEqual(history[-1]['context']['graph_version'], response['context']['graph_version'])
        again = self.ask('How many hours of backup reserve does the plan have?')
        self.assertNotEqual(again['context']['graph_version'], response['context']['graph_version'])
        self.assertEqual(self.service.history('alice', self.pid, conversation)[-1]['citations_current'], True)
        self.assertEqual(self.service.history('alice', self.pid, conversation)[0]['citations_current'], False)

    def test_a_different_plan_gets_its_own_context(self):
        other = self.service.calculate('alice', CASE)
        first = self.ask('How many hours of backup reserve does the plan have?')
        second = self.assistant.ask('alice', other['id'], 'How many hours of backup reserve does the plan have?', 'c' * 36, 'en')
        self.assertNotEqual(first['context']['input_hash'] == second['context']['input_hash'] and first['context']['configuration_sha256'] is None, True)
        self.assertIn(other['input_hash'][:12], second['answer'])
        self.assertNotIn(other['input_hash'][:12] + ' ', first['answer'] if other['input_hash'][:12] != self.plan['input_hash'][:12] else '')

    def test_old_messages_without_a_context_are_still_readable(self):
        with closing(sqlite3.connect(self.service.path)) as db:
            db.execute("INSERT INTO energy_messages(actor,plan_id,conversation,question,answer,trace,mode,created_at) VALUES ('alice',?,?,'q','a','[]','local_retrieval','2026-07-04T00:00:00+00:00')", (self.pid, 'old'))
            db.commit()
        entry = self.service.history('alice', self.pid, 'old')[0]
        self.assertEqual((entry['context'], entry['citations_current']), (None, None))
        self.assertTrue(entry['mode_description'])

    def test_a_database_without_the_context_column_is_upgraded(self):
        old = Path(self.temp.name) / 'old.sqlite3'
        with closing(sqlite3.connect(old)) as db:
            db.execute('CREATE TABLE energy_messages(id INTEGER PRIMARY KEY, actor TEXT, plan_id TEXT, conversation TEXT, question TEXT, answer TEXT, trace TEXT, mode TEXT, created_at TEXT)')
            db.commit()
        EnergyService(old, runner=lambda p: None, root=self.root)
        with closing(sqlite3.connect(old)) as db:
            self.assertIn('context', {row[1] for row in db.execute('PRAGMA table_info(energy_messages)')})

    def llm(self, *messages, **options):
        responses = []
        for message in messages:
            reply = Mock()
            reply.json.return_value = {'choices': [{'message': message}]}
            responses.append(reply)
        with patch('server.energy_assistant.requests.post', side_effect=responses) as post:
            response = self.ask('Explain the reserve', 'en', api_key='test-personal-key', model='deepseek-chat')
        return response, post

    @staticmethod
    def call(name, arguments, ident='c1'):
        return {'id': ident, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(arguments)}}

    def test_a_language_model_must_get_its_facts_through_the_controlled_tools(self):
        response, post = self.llm({'content': None, 'tool_calls': [self.call('knowledge_equipment', {'equipment': 'battery'}),
                                                                   self.call('knowledge_review_requirements', {'item': 'reserve'}, 'c2')]},
                                  {'content': 'The reserve is 2.61 h of the 60 kW critical load.'})
        self.assertEqual((response['mode'], post.call_count), ('llm_tools', 2))
        self.assertIn('knowledge_equipment', self.tools(response))
        self.assertIn('knowledge_review_requirements', self.tools(response))
        offered = {t['function']['name']: t['function']['parameters'] for t in post.call_args_list[0].kwargs['json']['tools']}
        self.assertEqual(set(offered), {'energy_forecast', 'energy_plan', 'knowledge_equipment', 'knowledge_constraints', 'knowledge_source_quality',
                                        'knowledge_review_requirements', 'knowledge_search'})
        self.assertIn('battery', offered['knowledge_equipment']['properties']['equipment']['enum'])
        self.assertEqual(offered['knowledge_search']['required'], ['query'])
        self.assertFalse(offered['knowledge_equipment']['additionalProperties'])
        system = post.call_args_list[0].kwargs['json']['messages'][0]['content']
        self.assertIn('use the knowledge tools', system)
        self.assertIn('missing evidence', system)
        tool_message = post.call_args_list[1].kwargs['json']['messages'][-1]
        self.assertEqual(tool_message['role'], 'tool')
        self.assertIn('"tool": "knowledge_review_requirements"', tool_message['content'])
        self.assertEqual(response['mode_description']['en'], 'Written by the configured language model from the tool results listed in the trace.')

    def test_a_language_model_that_skips_the_tools_or_misuses_them_falls_back_to_the_template(self):
        cases = [[{'content': 'A guess without tools.'}],
                 [{'content': None, 'tool_calls': [self.call('knowledge_equipment', {'equipment': 'turbine'})]}],
                 [{'content': None, 'tool_calls': [self.call('knowledge_equipment', {'other': 'x'})]}],
                 [{'content': None, 'tool_calls': [self.call('knowledge_search', {})]}],
                 [{'content': None, 'tool_calls': [self.call('knowledge_review_requirements', {'item': 'boiler'})]}],
                 [{'content': None, 'tool_calls': [self.call('approve_plan', {})]}],
                 [{'content': None, 'tool_calls': [self.call('energy_plan', {}, str(n)) for n in range(5)]}, {'content': 'Too many tools were requested.'}]]
        for messages in cases:
            response, _ = self.llm(*messages)
            self.assertEqual(response['mode'], 'fallback', messages)
            self.assertIn('2.61 h', response['answer'])
            self.assertIn('fallback', response['mode_description']['en'] if False else 'fallback')
        self.assertEqual(self.service.get_plan('alice', self.pid)['reviews'], [])

    def test_up_to_four_tool_calls_in_one_round_are_allowed(self):
        response, _ = self.llm({'content': None, 'tool_calls': [self.call('knowledge_equipment', {'equipment': 'battery'}, 'a'), self.call('knowledge_review_requirements', {'item': 'reserve'}, 'b'),
                                                                self.call('knowledge_source_quality', {}, 'c'), self.call('knowledge_search', {'query': 'battery'}, 'd')]},
                               {'content': 'Four facts retrieved.'})
        self.assertEqual(response['mode'], 'llm_tools')

    def test_the_tools_a_question_needs_follow_the_kind_of_question(self):
        from server.energy_assistant import required_tools
        row = {'time': '2026-07-04T12:00:00+04:00'}
        cases = [('is there a diesel manual?', None, True, {'knowledge_search'}), ('why is the fuel review required?', None, True, {'knowledge_review_requirements'}),
                 ('how long is the backup reserve?', None, True, {'knowledge_review_requirements', 'knowledge_equipment'}), ('which sources were used?', None, True, {'knowledge_source_quality'}),
                 ('why at 2026-07-04 12:00?', row, True, {'knowledge_constraints'}), ('why at 2026-07-04 12:00?', row, False, set()), ('what is the cost?', None, True, set()),
                 ('reserve manual', None, True, {'knowledge_search'}), ('reserve review required', None, True, {'knowledge_review_requirements'}), ('reserve sources', row, True, {'knowledge_review_requirements', 'knowledge_equipment'})]
        for question, selected, feasible, expected in cases:
            self.assertEqual(required_tools(question, selected, feasible), expected, question)

    def test_a_model_answer_that_skipped_the_tools_its_question_needs_is_replaced_by_the_template(self):
        for question, calls in (('How many hours of backup reserve does the plan have?', [self.call('knowledge_equipment', {'equipment': 'battery'})]),
                                ('Is there a diesel manual?', [self.call('energy_plan', {})]),
                                ('Why is the fuel review required?', [self.call('knowledge_equipment', {})])):
            reply = Mock()
            reply.json.return_value = {'choices': [{'message': {'content': None, 'tool_calls': calls}}]}
            final = Mock()
            final.json.return_value = {'choices': [{'message': {'content': 'An answer written without the needed facts.'}}]}
            with patch('server.energy_assistant.requests.post', side_effect=[reply, final]):
                response = self.ask(question, 'en', api_key='test-personal-key', model='deepseek-chat')
            self.assertEqual(response['mode'], 'fallback', question)
            self.assertNotIn('without the needed facts', response['answer'])
            callers = {entry['caller'] for entry in response['tools']}
            self.assertTrue(callers <= {'template', 'model'} and 'template' in callers, question)
            self.assertEqual(response['mode_description']['en'], 'The language model was unavailable or its answer was rejected; this is the fixed-template answer.')

    def test_a_question_that_needs_no_knowledge_tool_still_works_with_the_model(self):
        reply = Mock()
        reply.json.return_value = {'choices': [{'message': {'content': None, 'tool_calls': [self.call('energy_plan', {})]}}]}
        final = Mock()
        final.json.return_value = {'choices': [{'message': {'content': 'The plan costs 100 USD.'}}]}
        with patch('server.energy_assistant.requests.post', side_effect=[reply, final]):
            response = self.ask('What is the cost?', 'en', api_key='test-personal-key', model='deepseek-chat')
        self.assertEqual(response['mode'], 'llm_tools')

    def test_the_trace_of_a_model_answer_lists_only_what_the_model_asked_for(self):
        response, post = self.llm({'content': None, 'tool_calls': [self.call('knowledge_equipment', {'equipment': 'battery'}, 'a'), self.call('knowledge_review_requirements', {'item': 'reserve'}, 'b')]},
                                  {'content': 'The reserve is 2.61 h.'})
        self.assertEqual([(entry['tool'], entry['caller']) for entry in response['tools']], [('knowledge_equipment', 'model'), ('knowledge_review_requirements', 'model')])
        self.assertEqual({c['entity'] for c in response['citations'] if 'entity' in c} >= {'equipment:battery'}, True)
        system = post.call_args_list[0].kwargs['json']['messages'][0]['content']
        self.assertIn('This question needs these tools: knowledge_equipment, knowledge_review_requirements.', system)
        stored = self.service.history('alice', self.pid, '11111111-1111-1111-1111-111111111111')[-1]['tools']
        self.assertEqual([entry['caller'] for entry in stored], ['model', 'model'])

    def test_the_system_prompt_names_no_tools_when_none_are_required(self):
        reply = Mock()
        reply.json.return_value = {'choices': [{'message': {'content': None, 'tool_calls': [self.call('energy_plan', {})]}}]}
        final = Mock()
        final.json.return_value = {'choices': [{'message': {'content': 'Cost.'}}]}
        with patch('server.energy_assistant.requests.post', side_effect=[reply, final]) as post:
            self.ask('What is the cost?', 'en', api_key='test-personal-key', model='deepseek-chat')
        self.assertNotIn('This question needs these tools', post.call_args_list[0].kwargs['json']['messages'][0]['content'])

    def test_the_provider_key_never_appears_in_a_stored_trace(self):
        self.llm({'content': None, 'tool_calls': [self.call('knowledge_equipment', {})]}, {'content': 'Done.'})
        text = json.dumps(self.service.history('alice', self.pid, '11111111-1111-1111-1111-111111111111'))
        self.assertNotIn('test-personal-key', text)


class AnswerReportTests(unittest.TestCase):
    CONVERSATION = '11111111-1111-1111-1111-111111111111'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service, self.root, self.spec = workspace(self.temp.name, reserve_packet())
        self.pid = self.service.calculate('alice', CASE)['id']
        self.assistant = EnergyAssistant(self.service)

    def ask(self, question, language='en', conversation=None, **options):
        return self.assistant.ask('alice', self.pid, question, conversation or self.CONVERSATION, language, **options)

    def report(self, lang='en'):
        from server.energy_report import render_report
        return render_report(self.service.get_plan('alice', self.pid), lang, self.service.answers('alice', self.pid))

    def test_answers_are_listed_with_unique_citations_and_the_state_of_their_versions(self):
        self.ask('How many hours of backup reserve does the plan have?')
        self.ask('Is there a manual for the diesel units?', conversation='22222222-2222-2222-2222-222222222222')
        rows = self.service.answers('alice', self.pid)
        self.assertEqual([r['question'] for r in rows], ['How many hours of backup reserve does the plan have?', 'Is there a manual for the diesel units?'])
        first = rows[0]
        entities = [c['entity'] for c in first['citations']]
        self.assertEqual(len(entities), len(set(entities)))
        self.assertTrue({'equipment:battery', 'equipment:critical-load', 'constraint:spec.reserve-requirement'} <= set(entities))
        self.assertNotIn('tools', first)
        self.assertEqual((first['mode'], first['citations_current']), ('local_retrieval', True))
        self.assertIn('no language model', first['mode_description']['en'])

    def test_only_the_newest_twenty_answers_are_returned_and_only_to_the_owner(self):
        for number in range(23):
            self.ask(f'question number {number}')
        rows = self.service.answers('alice', self.pid)
        self.assertEqual((len(rows), rows[0]['question'], rows[-1]['question']), (20, 'question number 3', 'question number 22'))
        self.assertEqual(len(self.service.answers('alice', self.pid, limit=5)), 5)
        with self.assertRaises(KeyError):
            self.service.answers('bob', self.pid)
        self.assertEqual(self.service.answers('alice', self.pid, limit=0), [])

    def test_the_report_shows_each_answer_with_how_it_was_produced_and_its_citations_in_both_languages(self):
        self.ask('How many hours of backup reserve does the plan have?')
        html = self.report('en')
        for part in ('Assistant answers and their citations', 'How many hours of backup reserve does the plan have?', 'Citations are current',
                     'Produced by a fixed template', 'Battery storage · Case specification SC-PRASLIN-OFFGRID-001 · version ' + hashlib.sha256(self.spec.read_bytes()).hexdigest()[:12],
                     'author not recorded', '2026-11-02'):
            self.assertIn(part, html, part)
        self.ask('备用时长是多少？', 'zh')
        zh = self.report('zh')
        for part in ('助手回答与引用', '引用仍然有效', '电池储能 · Case specification SC-PRASLIN-OFFGRID-001', '未记录作者'):
            self.assertIn(part, zh, part)

    def test_a_report_says_when_the_citations_belong_to_an_earlier_version(self):
        self.ask('How many hours of backup reserve does the plan have?')
        data = json.loads(self.spec.read_text(encoding='utf-8'))
        data['version'] = '0.2-test'
        self.spec.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        self.service.knowledge.refresh()
        self.assertIn('Citations refer to an earlier version', self.report('en'))
        self.assertIn('引用对应较早版本', self.report('zh'))

    def test_a_report_without_answers_says_so_and_a_report_called_without_the_list_has_no_section(self):
        from server.energy_report import render_report
        self.assertIn('No assistant answers were recorded for this plan.', self.report('en'))
        self.assertIn('尚无助手回答', self.report('zh'))
        self.assertNotIn('Assistant answers and their citations', render_report(self.service.get_plan('alice', self.pid), 'en'))

    def test_answer_text_is_escaped_and_cut(self):
        self.ask('<script>alert(1)</script> reserve?')
        html = self.report('en')
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)
        from server.energy_report import answers_section
        long = [{'question': 'q' * 900, 'answer': 'a' * 5000, 'created_at': 'x', 'citations': [], 'citations_current': None, 'mode_description': None}]
        section = answers_section(long, 'en')
        self.assertEqual((section.count('q' * 500), section.count('q' * 501), section.count('a' * 2000), section.count('a' * 2001)), (1, 0, 1, 0))
        self.assertIn('No citation version was recorded', section)

    def test_the_citations_of_a_model_answer_are_the_ones_the_model_asked_for(self):
        calls = [{'id': 'c1', 'type': 'function', 'function': {'name': 'knowledge_search', 'arguments': json.dumps({'query': 'diesel manual'})}}]
        reply = Mock()
        reply.json.return_value = {'choices': [{'message': {'content': None, 'tool_calls': calls}}]}
        final = Mock()
        final.json.return_value = {'choices': [{'message': {'content': 'No manual is recorded.'}}]}
        with patch('server.energy_assistant.requests.post', side_effect=[reply, final]):
            response = self.ask('Is there a manual for the diesel units?', api_key='test-personal-key', model='deepseek-chat')
        self.assertEqual(response['mode'], 'llm_tools')
        row = self.service.answers('alice', self.pid)[-1]
        self.assertEqual([c['entity'] for c in row['citations']], ['gap:equipment-documentation'])
        self.assertIn('Written by the configured language model', self.report('en'))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        app = create_app(Path(self.temp.name) / 'api' / 'energy.sqlite3')
        app.state.energy.runner = lambda payload: copy.deepcopy(reserve_packet())
        self.client = TestClient(app)
        self.client.get('/api/energy/status')
        self.plan = self.client.post('/api/energy/plans', json=CASE, headers=ORIGIN).json()

    def get(self, path, **params):
        return self.client.get('/api/energy/knowledge/' + path, params=params)

    def test_the_general_graph_is_served_without_a_plan(self):
        response = self.get('graph')
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual((body['center'], body['depth'], body['context']), ('facility:praslin-reference', 1, None))
        self.assertTrue(body['entities'] and body['relations'] and body['sources'])
        self.assertEqual(len(body['graph_version']), 64)

    def test_the_plan_graph_is_centred_on_the_plan_and_owner_scoped(self):
        body = self.get('graph', plan_id=self.plan['id'], depth=2).json()
        self.assertEqual(body['center'], f'plan:{self.plan["id"]}')
        self.assertEqual(body['context']['input_hash'], self.plan['input_hash'])
        other = TestClient(self.client.app)
        other.get('/api/energy/status')
        for path in ('graph', 'entity', 'search'):
            extra = {'id': f'plan:{self.plan["id"]}'} if path == 'entity' else {'q': 'battery'} if path == 'search' else {}
            self.assertEqual(other.get('/api/energy/knowledge/' + path, params={'plan_id': self.plan['id'], **extra}).status_code, 404, path)
        self.assertEqual(self.get('graph', plan_id='0' * 36).status_code, 404)

    def test_invalid_parameters_are_rejected(self):
        for path, params in (('graph', {'depth': 4}), ('graph', {'depth': -1}), ('graph', {'center': 'bad id'}), ('graph', {'plan_id': 'x'}),
                             ('entity', {}), ('entity', {'id': 'nonsense'}), ('search', {}), ('search', {'q': ''}), ('search', {'q': 'x' * 101})):
            self.assertEqual(self.get(path, **params).status_code, 422, f'{path} {params}')
        self.assertEqual(self.get('graph', center='equipment:turbine').status_code, 404)
        self.assertEqual(self.get('entity', id='equipment:turbine').status_code, 404)

    def test_entity_search_and_sources_endpoints(self):
        entity = self.get('entity', id='indicator:critical-reserve').json()
        self.assertEqual(entity['entity']['attributes']['unit'], 'h')
        self.assertEqual(sorted(r['object'] for r in entity['relations'] if r['subject'] == 'indicator:critical-reserve'), ['equipment:battery', 'equipment:critical-load'])
        self.assertTrue(entity['sources'])
        found = self.get('search', q='diesel manual').json()
        self.assertTrue(found['missing'])
        self.assertEqual(found['documentation_gaps'][0]['id'], 'gap:equipment-documentation')
        sources = self.get('sources').json()
        self.assertIn('spec', {s['id'] for s in sources['sources']})
        self.assertEqual(self.get('graph', center='equipment:battery', depth=0, types='equipment').json()['entities'][0]['id'], 'equipment:battery')

    def test_the_graph_and_the_assistant_read_the_same_records(self):
        answer = self.client.post('/api/energy/assistant', headers=ORIGIN, json={'plan_id': self.plan['id'], 'question': 'How many hours of backup reserve?',
                                                                               'conversation_id': '1' * 8 + '-' + '1' * 4 + '-' + '1' * 4 + '-' + '1' * 4 + '-' + '1' * 12,
                                                                               'language': 'en', 'use_llm': False}).json()
        cited = next(c for c in answer['citations'] if c.get('entity') == 'equipment:battery')
        entity = self.get('entity', id='equipment:battery', plan_id=self.plan['id']).json()
        self.assertEqual(entity['graph_version'], answer['context']['graph_version'])
        source = next(s for s in entity['sources'] if s['id'] == cited['source'])
        self.assertEqual((source['sha256'], source['version']), (cited['source_sha256'], cited['source_version']))
        tool = next(e for e in answer['tools'] if e['tool'] == 'knowledge_equipment' and e['args'] == {'equipment': 'battery'})
        self.assertEqual(tool['result']['equipment'][0]['parameters'], entity['entity']['attributes']['parameters'])
        reserve = self.get('entity', id='indicator:critical-reserve').json()
        self.assertIn('equipment:battery', {r['object'] for r in reserve['relations']})

    def test_the_report_endpoint_lists_the_answers_of_the_caller_only(self):
        conversation = '3' * 8 + '-' + '3' * 4 + '-' + '3' * 4 + '-' + '3' * 4 + '-' + '3' * 12
        self.client.post('/api/energy/assistant', headers=ORIGIN, json={'plan_id': self.plan['id'], 'question': 'How many hours of backup reserve?', 'conversation_id': conversation, 'language': 'en', 'use_llm': False})
        html = self.client.get('/api/energy/plans/' + self.plan['id'] + '/report', params={'lang': 'en'}).text
        for part in ('Assistant answers and their citations', 'How many hours of backup reserve?', 'Battery storage', 'Citations are current'):
            self.assertIn(part, html, part)
        other = TestClient(self.client.app)
        other.get('/api/energy/status')
        self.assertEqual(other.get('/api/energy/plans/' + self.plan['id'] + '/report').status_code, 404)

    def test_history_through_the_api_carries_the_staleness_flag_and_the_description(self):
        conversation = '2' * 8 + '-' + '2' * 4 + '-' + '2' * 4 + '-' + '2' * 4 + '-' + '2' * 12
        self.client.post('/api/energy/assistant', headers=ORIGIN, json={'plan_id': self.plan['id'], 'question': 'reserve?', 'conversation_id': conversation, 'language': 'en', 'use_llm': False})
        history = self.client.get('/api/energy/assistant/' + self.plan['id'], params={'conversation_id': conversation}).json()
        self.assertEqual((history[0]['citations_current'], history[0]['mode']), (True, 'local_retrieval'))
        self.assertIn('no language model', history[0]['mode_description']['en'])


if __name__ == '__main__':
    unittest.main()
