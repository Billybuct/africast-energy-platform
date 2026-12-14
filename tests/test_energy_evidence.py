import csv
import json
import tempfile
import unittest
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from server.energy_api import register_energy


class EnergyEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'research'
        (self.root / 'outputs').mkdir(parents=True)
        self.app = FastAPI()
        register_energy(self.app, Path(self.temp.name), Path(self.temp.name),
                        lambda request, response=None: request.headers.get('x-owner'),
                        lambda request: None, None)
        self.app.state.energy.root = self.root
        self.client = TestClient(self.app)

    def write_csv(self, name, rows):
        with (self.root / 'outputs' / name).open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    def evidence(self):
        return self.client.get('/api/energy/evidence').json()

    def test_missing_evidence_is_explicit(self):
        response = self.client.get('/api/energy/evidence')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['available'])
        self.assertEqual(response.json()['rows'], [])
        self.assertIn('reason', response.json())

    def test_actual_metrics_summarized_against_matched_rule_cases(self):
        rows = []
        for case, method, cost, reserve in [('amitie_07_04', 'rule', 100, 3), ('amitie_07_04', 'hgb', 80, 2), ('amitie_07_19', 'hgb', 90, 4)]:
            rows.append(dict(case=case, method=method, cost_usd=cost, fuel_l=10, starts=2,
                             minimum_critical_reserve_hours=reserve, limited_solves=1, solver_count=24))
        self.write_csv('energy_metrics.csv', rows)
        (self.root / 'operating_windows.json').write_text(json.dumps([{'name': 'amitie_07_04'}]))
        (self.root / 'verification.json').write_text('{"passed":true}')
        (self.root / 'input_freeze.json').write_text('{"hash":"abc"}')
        (self.root / 'outputs' / 'training_manifest.json').write_text('{"model":"hgb"}')
        body = self.evidence()
        self.assertTrue(body['available'])
        self.assertEqual(len(body['rows']), 3)
        summary = next(row for row in body['summaries'] if row['method'] == 'hgb')
        self.assertEqual(summary['cost_usd'], 170)
        self.assertEqual(summary['minimum_critical_reserve_hours'], 2)
        self.assertEqual(summary['improvement_pct'], 20)
        self.assertEqual(body['verification'], {'passed': True})
        self.assertEqual(body['input_freeze'], {'hash': 'abc'})
        self.assertEqual(body['model_manifest'], {'model': 'hgb'})

    def test_replay_preserves_samples_and_rejects_path_traversal(self):
        (self.root / 'operating_windows.json').write_text('[{"name":"amitie_07_04"}]')
        self.write_csv('energy_trace_amitie_07_04_rule.csv', [dict(time='2026-07-04T00:00:00+04:00', pv_kw=1, fixed_load_kw=2, water_kw=3, gen0_kw=4, gen1_kw=5, charge_kw=6, discharge_kw=7, soc=.6)])
        response = self.client.get('/api/energy/replay', params={'case_id': 'amitie_07_04', 'method': 'rule'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['hourly'][0]['diesel_kw'], 9)
        self.assertEqual(response.json()['interval_minutes'], 15)
        for case, method in [('../private', 'rule'), ('amitie_07_04', '../private')]:
            self.assertEqual(self.client.get('/api/energy/replay', params={'case_id': case, 'method': method}).status_code, 400)
        self.assertFalse(self.client.get('/api/energy/replay', params={'case_id': 'amitie_07_04', 'method': 'hgb'}).json()['available'])

    def test_invalid_optional_artifacts_are_reported_without_breaking_response(self):
        (self.root / 'verification.json').write_text('{"residual":NaN}')
        sibling = self.root.parent / 'energy_v2_20261102' / 'outputs'
        sibling.mkdir(parents=True)
        (sibling / 'forecast_metrics.csv').write_text('method,mae\nhgb,1,unexpected\n')
        response = self.client.get('/api/energy/evidence')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()['verification'])
        self.assertEqual(response.json()['forecast_metrics'], [])

    def test_report_owner_isolation_and_html_escaping(self):
        service = self.app.state.energy
        (self.root / 'operating_windows.json').write_text('[{"name":"amitie_07_04"}]')
        service.runner = lambda payload: {'input': payload, 'quality': '<script>quality</script>', 'source': {'weather': '<img src=x onerror=alert(1)>'}, 'plan': {'cost_usd_48h': 123, 'hourly': [{'time': 'today', 'soc': .6}]}}
        plan = service.calculate('alice', {'case_id': 'amitie_07_04'})
        service.review('alice', plan['id'], 'reviewed', '<script>reviewer</script>', '<img src=x>')
        path = '/api/energy/plans/' + plan['id'] + '/report'
        self.assertEqual(self.client.get(path, headers={'x-owner': 'bob'}).status_code, 404)
        self.assertEqual(self.client.get(path).status_code, 401)
        report = self.client.get(path + '?lang=en', headers={'x-owner': 'alice'})
        self.assertEqual(report.status_code, 200)
        self.assertIn('text/html', report.headers['content-type'])
        self.assertIn(plan['input_hash'], report.text)
        self.assertIn('123', report.text)
        self.assertIn('&lt;script&gt;reviewer&lt;/script&gt;', report.text)
        self.assertNotIn('<img src=x', report.text)
        self.assertIn('window.print()', report.text)
        self.assertEqual(self.client.get(path + '?lang=bad', headers={'x-owner': 'alice'}).status_code, 422)

    def test_report_has_handover_labels_kpis_and_actual_svg_series(self):
        from server.energy_report import render_report
        report = render_report({'id': 'p', 'input_hash': 'frozen', 'packet': {
            'scope': 'historical_reference', 'input': {'case_id': 'amitie_07_04', 'initial_soc': .6},
            'forecast': {'pv_kwh_48h': 1222.256},
            'plan': {'cost_usd_48h': 123.456, 'min_soc': .35, 'critical_reserve_hours_at_min_soc': 2.6,
                     'hourly': [{'time': '00:00', 'pv_kw': 10, 'diesel_kw': 20, 'fixed_load_kw': 30, 'soc': .6}, {'time': '01:00', 'pv_kw': 20, 'diesel_kw': 10, 'fixed_load_kw': 30, 'soc': .55}]}}}, 'zh')
        main = report.split('<details>')[0]
        self.assertIn('48 小时', main)
        self.assertIn('历史参考', main)
        self.assertIn('预计总成本', main)
        self.assertIn('光伏预测电量', main)
        self.assertIn('电池荷电状态', main)
        self.assertIn('60.0%', main)
        self.assertIn('123.46', main)
        self.assertNotIn('cost_usd_48h', main)
        self.assertNotIn('fixed_load_kw', main)
        self.assertEqual(main.count('class="kpi"'), 4)
        self.assertEqual(main.count('<svg '), 2)
        self.assertIn('<polyline ', main)

    def test_forecast_intervals_expose_original_day_block_confidence_limits(self):
        sibling = self.root.parent / 'energy_v2_20261102' / 'outputs'
        sibling.mkdir(parents=True)
        (sibling / 'day_bootstrap.csv').write_text('split,lead_hours,baseline,method,ci95_low,ci95_high,bootstrap\njuly_test,1,smart_persistence,hgb,-51.64,7.53,paired target-day blocks\n')
        rows = self.evidence()['forecast_intervals']
        self.assertEqual(rows[0]['ci95_low'], -51.64)
        self.assertEqual(rows[0]['bootstrap'], 'paired target-day blocks')


if __name__ == '__main__':
    unittest.main()
