"""Read-only adapters for frozen historical energy research artifacts."""
import csv
import json
import math
import re
from pathlib import Path
from .energy import ALLOWED_METHODS

REPLAY_METHODS = ALLOWED_METHODS | {'rule'}
CASE_PATTERN = re.compile(r'amitie_\d{2}_\d{2}\Z')

# Values that exist in the frozen forecast evaluation (energy_v2 outputs).
LEADS = (1, 3, 6, 24, 48)
SPLITS = ('validation', 'july_test', 'august_test')
BASELINES = ('smart_persistence', 'nwp_raw')
READINGS = {
    'above': ('95%区间整体高于0：该窗口内的改善有样本支持。',
              'The 95% interval is above zero: the improvement is supported in this window.'),
    'crosses': ('95%区间包含0：该窗口内尚不能确认改善。',
                'The 95% interval includes zero: an improvement is not established in this window.'),
    'below': ('95%区间整体低于0：该窗口内该方法不如基线。',
              'The 95% interval is below zero: the method is worse than the baseline in this window.'),
}


def parse_filters(lead_hours=None, split=None, method=None, baseline=None):
    """Validate evidence filters against the values present in the frozen evaluation."""
    if lead_hours is not None and (isinstance(lead_hours, bool) or lead_hours not in LEADS):
        raise ValueError('Unknown lead time')
    if split is not None and split not in SPLITS:
        raise ValueError('Unknown sample window')
    if method is not None and method not in ALLOWED_METHODS:
        raise ValueError('Unknown method')
    if baseline is not None and baseline not in BASELINES:
        raise ValueError('Unknown baseline')
    return {'lead_hours': lead_hours, 'split': split, 'method': method, 'baseline': baseline}


def apply_filters(rows, filters, keys):
    """Keep rows matching every filter that is set and that applies to these rows (`keys`)."""
    def keep(row):
        for key in keys:
            wanted = filters[key]
            if wanted is None:
                continue
            value = row.get(key)
            if key == 'lead_hours':
                if not isinstance(value, (int, float)) or isinstance(value, bool) or int(value) != wanted:
                    return False
            elif value != wanted:
                return False
        return True
    return [row for row in rows if keep(row)]


def with_reading(row):
    """Add where the 95% interval sits relative to zero; rows without numeric limits are unchanged."""
    low, high = row.get('ci95_low'), row.get('ci95_high')
    if not all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in (low, high)):
        return row
    position = 'above' if low > 0 else 'below' if high < 0 else 'crosses'
    zh, en = READINGS[position]
    return {**row, 'interval_position': position, 'crosses_zero': position == 'crosses', 'reading': {'zh': zh, 'en': en}}


def artifact_path(root, relative):
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Artifact outside research directory')
    return path


def read_json(root, relative, issues):
    try:
        return json.loads(artifact_path(root, relative).read_text(encoding='utf-8-sig'), parse_constant=numeric, parse_float=numeric)
    except (OSError, ValueError):
        issues.append({'artifact': relative, 'reason': 'missing_or_invalid'})
        return None


def numeric(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('Nonfinite research value')
    return result


def read_csv(root, relative):
    with artifact_path(root, relative).open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key, value in row.items():
            if key is None or not isinstance(value, str):
                raise ValueError('Incomplete research row')
            try:
                row[key] = numeric(value)
            except ValueError:
                if value.lower() in {'nan', 'inf', '-inf', 'infinity', '-infinity'}:
                    raise
    return rows


def summarize(rows):
    summaries = []
    baseline = {row['case']: row['cost_usd'] for row in rows if row['method'] == 'rule'}
    for method in sorted({row['method'] for row in rows}):
        group = [row for row in rows if row['method'] == method]
        summary = {'method': method, 'case_count': len(group)}
        for field in ('cost_usd', 'fuel_l', 'starts', 'limited_solves', 'solver_count'):
            summary[field] = sum(numeric(row[field]) for row in group)
        summary['minimum_critical_reserve_hours'] = min(numeric(row['minimum_critical_reserve_hours']) for row in group)
        matched = [row for row in group if row['case'] in baseline]
        baseline_cost = sum(baseline[row['case']] for row in matched)
        summary['improvement_pct'] = (baseline_cost - sum(row['cost_usd'] for row in matched)) / baseline_cost * 100 if baseline_cost else None
        summary['comparison_case_count'] = len(matched)
        summaries.append(summary)
    return summaries


def evidence(root, lead_hours=None, split=None, method=None, baseline=None):
    filters = parse_filters(lead_hours, split, method, baseline)
    issues = []
    body = {'available': False, 'scope': 'historical_reference', 'rows': [], 'summaries': [],
            'cases': [], 'verification': None, 'model_manifest': None, 'input_freeze': None,
            'forecast_metrics': [], 'forecast_intervals': [], 'filters': filters, 'issues': issues}
    for key, relative in [('verification', 'verification.json'), ('model_manifest', 'outputs/training_manifest.json'), ('input_freeze', 'input_freeze.json')]:
        body[key] = read_json(root, relative, issues)
    cases = read_json(root, 'operating_windows.json', issues)
    body['cases'] = cases if isinstance(cases, list) else []
    try:
        rows = read_csv(root, 'outputs/energy_metrics.csv')
        if not rows:
            raise ValueError('Empty research metrics')
        body['summaries'] = summarize(rows)
        body['rows'] = rows
        body['available'] = True
    except (OSError, ValueError, KeyError, TypeError):
        body['reason'] = 'Historical energy metrics are missing or invalid'
        issues.append({'artifact': 'outputs/energy_metrics.csv', 'reason': 'missing_or_invalid'})
    try:
        metrics = read_csv(Path(root).parent / 'energy_v2_20261102', 'outputs/forecast_metrics.csv')
        body['forecast_metrics'] = apply_filters(metrics, filters, ('lead_hours', 'split', 'method'))
    except (OSError, ValueError):
        issues.append({'artifact': 'energy_v2_20261102/outputs/forecast_metrics.csv', 'reason': 'missing_or_invalid'})
    try:
        intervals = read_csv(Path(root).parent / 'energy_v2_20261102', 'outputs/day_bootstrap.csv')
        body['forecast_intervals'] = [with_reading(row) for row in apply_filters(intervals, filters, ('lead_hours', 'split', 'method', 'baseline'))]
    except (OSError, ValueError):
        issues.append({'artifact': 'energy_v2_20261102/outputs/day_bootstrap.csv', 'reason': 'missing_or_invalid'})
    return body


def replay(root, case_id, method):
    if not CASE_PATTERN.fullmatch(case_id) or method not in REPLAY_METHODS:
        raise ValueError('Invalid replay case or method')
    cases = read_json(root, 'operating_windows.json', [])
    body = {'available': False, 'case_id': case_id, 'method': method, 'hourly': [], 'interval_minutes': 15, 'scope': 'historical_reference'}
    if cases is None:
        return body | {'reason': 'Operating windows are missing or invalid'}
    if not isinstance(cases, list) or case_id not in {case.get('name') for case in cases if isinstance(case, dict)}:
        raise ValueError('Unknown replay case')
    try:
        rows = read_csv(root, f'outputs/energy_trace_{case_id}_{method}.csv')
        normalized = []
        for row in rows:
            sample = {'time': row['time']}
            for field in ('pv_kw', 'fixed_load_kw', 'water_kw', 'charge_kw', 'discharge_kw', 'soc'):
                sample[field] = numeric(row[field])
            sample['diesel_kw'] = numeric(row['gen0_kw']) + numeric(row['gen1_kw'])
            normalized.append(sample)
        if not normalized:
            raise ValueError('Empty replay')
        body.update(available=True, hourly=normalized)
    except (OSError, ValueError, KeyError, TypeError):
        body['reason'] = 'Historical replay trace is missing or invalid'
    return body
