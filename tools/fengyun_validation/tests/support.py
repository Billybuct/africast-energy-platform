"""Shared helpers for the validation tool's tests."""
import copy
import json
import sys
import tempfile
from pathlib import Path

import pandas as pd

TOOLS = Path(__file__).resolve().parents[2]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from fengyun_validation import (config, metrics, paths, png, pipeline, protocol, registry, report, sources,  # noqa: E402
                                synthetic)

# Generated rule files go to the temporary folder; nothing the tests write lands in the repository.
FIXTURES = Path(tempfile.gettempdir()) / 'fengyun_validation_fixtures'

ORIGIN = pd.Timestamp('2026-07-04T08:00Z')


def shipped_rule():
    return config.load(paths.CONFIG_PATH)


def test_rule(**overrides):
    """The shipped rule with lower evidence floors, so that short test runs can reach a verdict."""
    payload = json.loads(paths.CONFIG_PATH.read_text(encoding='utf-8'))
    payload.update({'minimum_independent_days': 4, 'minimum_origins_with_candidate': 6,
                    'minimum_pairs_short_window': 30, 'minimum_pairs_long_window': 40,
                    'registered_on': '2026-11-04', 'status': 'test_fixture_only'})
    payload['bootstrap'] = dict(payload['bootstrap'], resamples=300)
    payload.update(overrides)
    path = FIXTURES / 'decision_rule_test.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    rule = config.load(path)
    return rule


def sample(start, *, minutes=13, available_minutes=53, value=600.0, dqf=3, quality='good', name=None):
    start = pd.Timestamp(start)
    return {'filename': name or f'{start.strftime("%Y%m%d%H%M")}.NC',
            'relative_path': f'raw/{start.strftime("%Y%m%d%H%M")}.NC',
            'sha256': f'{int(start.value) % 10 ** 12:012d}'.rjust(64, '0'),
            'observation_start_utc': start.isoformat(),
            'observation_end_utc': (start + pd.Timedelta(minutes=minutes)).isoformat(),
            'created_utc': (start + pd.Timedelta(minutes=minutes + 10)).isoformat(),
            'available_time_assumed': (start + pd.Timedelta(minutes=available_minutes)).isoformat(),
            'historical_received_utc': None, 'ssi_w_m2': value, 'dqf': dqf, 'quality_status': quality}


def document(samples, synthetic=False):
    return {'samples': samples, 'synthetic': synthetic,
            'pixel': {'row_zero_based': 1485, 'column_zero_based': 245, 'latitude': -4.32, 'longitude': 55.69,
                      'station_distance_km': 0.4},
            'lut': {'relative_path': 'auxiliary/lut.raw', 'sha256': 'a' * 64},
            'processor_version': 'fy4b-ssr-amitie-v1',
            'availability_basis': 'product_creation_plus_30_minutes_assumed_not_receipt_log'}


def three_samples(origin=ORIGIN, values=(600.0, 610.0, 590.0)):
    """Three samples observed 30, 50 and 70 minutes before the origin, all available at it."""
    origin = pd.Timestamp(origin)
    starts = [origin - pd.Timedelta(minutes=minutes) for minutes in (30, 50, 70)]
    return [sample(start, available_minutes=30, value=value) for start, value in zip(starts, values)]


def merged_registry(origin=ORIGIN, synthetic=False):
    document_ = document(three_samples(origin), synthetic=synthetic)
    return registry.merge([document_], synthetic=synthetic)


def origin_record(origin, day=None, candidate_used=True, fallback=None, leads=None):
    """A record in the shape the pipeline produces, for testing the statistics."""
    return {'origin_utc': pd.Timestamp(origin).isoformat(),
            'day': day or pd.Timestamp(origin).date().isoformat(),
            'candidate_used': candidate_used, 'fallback_reason': fallback,
            'recipe_version': 'fy-clear-blend-v1', 'registry_audit': {'eligible': 3},
            'weights': [0.4] * 48, 'nwp_init_time': (pd.Timestamp(origin) - pd.Timedelta(hours=12)).isoformat(),
            'filled_hours': {'nwp_corrected': 0, 'nwp_raw': 0, 'smart_persistence': 0},
            'leads': leads or {}}


def lead_cell(truth_pv, truth_rad, values):
    return {'truth': {'pv_power_kw': truth_pv, 'radiation_w_m2': truth_rad},
            'methods': {method: {'pv_power_kw': pv, 'radiation_w_m2': rad}
                        for method, (pv, rad) in values.items()}}


def two_origin_records(candidate_pv_error=1.0, baseline_pv_error=2.0, days=2):
    """Two origins per day, six leads, a fixed error for each method."""
    records = []
    for day in range(days):
        for hour in (6, 9):
            leads = {}
            for lead in range(1, 49):
                truth = 100.0
                values = {'nwp_corrected': (truth + baseline_pv_error, truth + baseline_pv_error),
                          'nwp_raw': (truth + baseline_pv_error, truth + baseline_pv_error),
                          'smart_persistence': (truth + baseline_pv_error, truth + baseline_pv_error),
                          'fengyun_blend': (truth + candidate_pv_error, truth + candidate_pv_error)}
                leads[lead] = lead_cell(truth, 500.0, values)
            origin = pd.Timestamp(f'2027-01-{day + 1:02d}T{hour:02d}:00Z')
            records.append(origin_record(origin, day=f'2027-01-{day + 1:02d}', leads=leads))
    return records


def clone(payload):
    return copy.deepcopy(payload)
