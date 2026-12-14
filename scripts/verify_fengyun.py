"""Real-data smoke test and limited, same-origin forecast comparison.

Run from this extracted development root using the documented Python 3.12 env.
Requires the separately configured/ingested Fengyun sample directory.
"""
import json
import os
from pathlib import Path
import sys
import tempfile

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launch import configure

configure(ROOT)
RESEARCH = ROOT / 'research' / 'energy-model'
sys.path.insert(0, str(RESEARCH))
from fastapi.testclient import TestClient
from server.main import create_app
from features import load_observations
from run_energy import pv_power


def calculate(client, method, case='amitie_fy_07_04_noon'):
    response = client.post('/api/energy/plans', headers={'Origin': 'http://testserver'},
                           json={'case_id': case, 'method': method, 'load_factor': 1., 'initial_soc': .6})
    if response.status_code != 200:
        raise RuntimeError(response.text)
    record = response.json()
    assert record['packet']['feasible']
    assert len(record['packet']['forecast']['hourly_pv_kw']) == 48
    assert record['packet']['plan']['max_constraint_residual'] < 1e-5
    return record


def run():
    output = ROOT / 'artifacts' / 'fengyun-results'
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        with TestClient(create_app(Path(temporary) / 'test.sqlite3')) as client:
            assert client.get('/api/energy/status').status_code == 200
            baseline = calculate(client, 'nwp_corrected')
            candidate = calculate(client, 'fengyun_blend')
            trace = candidate['packet']['source']['fengyun']
            assert trace['used'] and len(trace['used_samples']) == 3
            origin = pd.Timestamp(candidate['packet']['origin'])
            assert all(pd.Timestamp(sample['available_time_assumed']) <= origin for sample in trace['used_samples'])
            assert baseline['packet']['input']['case_id'] == candidate['packet']['input']['case_id']
            assert baseline['packet']['assumptions'] == candidate['packet']['assumptions']
            base_values = np.asarray(baseline['packet']['forecast']['hourly_pv_kw'])
            candidate_values = np.asarray(candidate['packet']['forecast']['hourly_pv_kw'])
            np.testing.assert_allclose(base_values[6:], candidate_values[6:], atol=1e-9)
            assert np.any(np.abs(base_values[:6]-candidate_values[:6]) > 1e-5)
            report_checks = {}
            for language in ('zh', 'en'):
                response = client.get(f"/api/energy/plans/{candidate['id']}/report?lang={language}")
                assert response.status_code == 200
                assert 'fy-clear-blend-v1' in response.text
                assert trace['used_samples'][0]['filename'] in response.text
                (output / f'candidate_report_{language}.html').write_text(response.text, encoding='utf-8')
                report_checks[language] = response.status_code
            historical = calculate(client, 'fengyun_blend', 'amitie_07_04')
            assert historical['packet']['source']['fengyun_used'] is False
            configured_root = os.environ.get('AFRICAST_FENGYUN_ROOT')
            os.environ['AFRICAST_FENGYUN_ROOT'] = str(Path(temporary) / 'absent')
            try:
                missing = calculate(client, 'fengyun_blend')
            finally:
                if configured_root is None:
                    os.environ.pop('AFRICAST_FENGYUN_ROOT', None)
                else:
                    os.environ['AFRICAST_FENGYUN_ROOT'] = configured_root
            assert missing['packet']['source']['fengyun_used'] is False
            np.testing.assert_allclose(missing['packet']['forecast']['hourly_pv_kw'], base_values, atol=1e-9)
            for name, record in [('baseline', baseline), ('candidate', candidate), ('historical_origin_fallback', historical), ('missing_registry_fallback', missing)]:
                (output / f'{name}.json').write_text(json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    quarter = load_observations('15min')
    ends = pd.date_range(origin+pd.Timedelta(minutes=15), periods=192, freq='15min')
    observed = quarter.reindex(ends)
    actual = pv_power(ends, observed.ghi.to_numpy(), observed.temperature.to_numpy(), observed.wind.to_numpy(), -4.321022, 55.693361)
    actual_hours = actual.reshape(48, 4).mean(axis=1)
    # Exclude hours containing any derived nighttime zero from this observed-only metric.
    measured = ~observed.night_zero_derived.fillna(True).to_numpy(dtype=bool).reshape(48, 4).any(axis=1)
    valid = np.isfinite(actual_hours) & measured
    metrics = {}
    for horizon in (6, 48):
        mask = valid & (np.arange(48) < horizon)
        metrics[f'first_{horizon}_hours'] = {'observed_only_hours': int(mask.sum())}
        for name, values in [('baseline', base_values), ('candidate', candidate_values)]:
            error = values[mask] - actual_hours[mask]
            metrics[f'first_{horizon}_hours'][name] = {'mae_kw': float(np.abs(error).mean()) if mask.any() else None,
                                                       'rmse_kw': float(np.sqrt((error**2).mean())) if mask.any() else None}
    table = pd.DataFrame({'interval_start': pd.date_range(origin, periods=48, freq='h'),
                          'baseline_pv_kw': base_values, 'candidate_pv_kw': candidate_values,
                          'observation_driven_reference_pv_kw': actual_hours, 'observed_only_valid': valid})
    table.to_csv(output / 'same_origin_forecast_comparison.csv', index=False)
    summary = {'scope': 'single_origin_smoke_test_not_multiday_validation',
               'origin': origin.isoformat(), 'used_samples': len(trace['used_samples']),
               'registry_sha256': trace['registry_sha256'], 'recipe_version': trace['recipe_version'],
               'forecast_metrics': metrics,
               'baseline': {'forecast_pv_kwh_48h': baseline['packet']['forecast']['pv_kwh_48h'], 'planned_cost_usd': baseline['packet']['plan']['cost_usd_48h'], 'solver_quality': baseline['packet']['quality'], 'solver_gap': baseline['packet']['plan']['mip_gap']},
               'candidate': {'forecast_pv_kwh_48h': candidate['packet']['forecast']['pv_kwh_48h'], 'planned_cost_usd': candidate['packet']['plan']['cost_usd_48h'], 'solver_quality': candidate['packet']['quality'], 'solver_gap': candidate['packet']['plan']['mip_gap']},
               'reports_http_status': report_checks,
               'historical_origin_fallback': historical['packet']['source']['fengyun']['fallback_reason'],
               'missing_registry_fallback': missing['packet']['source']['fengyun']['fallback_reason'],
               'limitations': ['One origin only; recipe constants have not been fitted or validated.',
                               'PV reference is modeled from station observations, not measured facility production.',
                               'Optimized costs use forecasts and are not realized operating savings.',
                               'Solver tolerance and tie-breaking can change costs between runs.',
                               'Historical satellite availability is assumed from creation+30min, not measured receipt.']}
    (output / 'verification_fengyun.json').write_text(json.dumps(summary, indent=2, allow_nan=False), encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    run()
