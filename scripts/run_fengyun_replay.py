"""Bounded 12h matched closed-loop replay using the existing V3 simulator.

The attempted 24h window has four missing observation-driven reference bins.
"""
import hashlib
import json
from pathlib import Path
import sys

import joblib

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / 'research' / 'energy-model'
sys.path.insert(0, str(RESEARCH))
import run_energy
from features import load_observations, load_external


def main():
    output = ROOT / 'artifacts' / 'fengyun-results' / 'replay'
    output.mkdir(parents=True, exist_ok=True)
    run_energy.OUT = output
    freeze = json.loads((RESEARCH/'input_freeze.json').read_text())
    model_file = RESEARCH/'outputs/models.joblib'
    assert hashlib.sha256(model_file.read_bytes()).hexdigest() == freeze['model_sha256']
    models = joblib.load(model_file)
    observations = load_observations()
    quarter = load_observations('15min')
    nwp, satellite = load_external()
    case = json.loads((RESEARCH/'fengyun_cases.json').read_text())[0]
    case = {**case, 'hours': 12}
    (output/'reference_coverage_issue.json').write_text(json.dumps({
        'attempted_hours': 24, 'evaluated_hours': 12,
        'reason': 'Missing observation-driven reference PV; no interpolation applied',
        'missing_interval_ends_local': ['2026-07-05T06:45:00+04:00','2026-07-05T07:00:00+04:00',
                                        '2026-07-05T07:15:00+04:00','2026-07-05T07:30:00+04:00'],
    }, indent=2), encoding='utf-8')
    results = []
    for method in ('nwp_corrected', 'fengyun_blend'):
        print('Starting 12-hour replay', method, flush=True)
        result = run_energy.simulate(case, observations, quarter, nwp, satellite, models, method)
        results.append(result)
        print(json.dumps(result), flush=True)
        (output/'matched_replay.json').write_text(json.dumps({
            'scope': 'one_experimental_12h_window_not_multiday_validation',
            'case': case, 'model_sha256': freeze['model_sha256'], 'results': results,
            'limitations': ['Observation-driven simulated PV and synthetic facility, not measured site operation.',
                            'Baseline/candidate use the same frozen solver, initial state, weather, facility and execution model.',
                            'Solver gaps and tie-breaking can affect differences. No general savings claim.',
                            'Only five satellite files; later origins fall back as coverage becomes stale.'],
        }, indent=2, allow_nan=False), encoding='utf-8')
    assert len(results) == 2


if __name__ == '__main__':
    main()
