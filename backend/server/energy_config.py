"""Facility configuration identity of a plan and the same-condition comparison of two plans.

A plan records which configuration it was calculated with: the identity and version of the case
specification, the hash of the exact file and the parameters in it. The record is written once, when the
plan is created, and never edited. A comparison of two plans is only meaningful when everything except the
forecast method is the same, and this module says which conditions differ.
"""
import math

HORIZON_HOURS = 48
COST_KEYS = ('fuel_usd_l', 'battery_wear_usd_kwh')
METRICS = ('cost_usd_48h', 'min_soc', 'end_soc', 'critical_reserve_hours_at_min_soc', 'water_kwh', 'mip_gap')


def configuration_record(spec, reference):
    """Identity and parameters of the configuration used by a calculation, or None when they cannot be established."""
    parameters = spec.get('simulation_parameters') if isinstance(spec, dict) else None
    if not isinstance(parameters, dict) or not isinstance(reference, dict) or not reference.get('sha256'):
        return None
    return {'config_id': reference.get('case_id'), 'version': reference.get('version'), 'sha256': reference['sha256'],
            'source_file': reference.get('file'), 'case_type': spec.get('case_type'),
            'live_control_enabled': spec.get('live_control_enabled'), 'parameters': parameters}


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _times(plan):
    rows = (plan.get('packet') or {}).get('plan', {}).get('hourly') if isinstance((plan.get('packet') or {}).get('plan'), dict) else None
    return [row.get('time') if isinstance(row, dict) else None for row in rows] if isinstance(rows, list) else []


def _check(name, a, b, same):
    return {'name': name, 'same': bool(same), 'a': a, 'b': b}


def _configuration_check(plan_a, plan_b):
    a, b = plan_a.get('configuration') or {}, plan_b.get('configuration') or {}
    if a.get('recorded') and b.get('recorded'):
        return _check('configuration', {'version': a.get('version'), 'sha256': a.get('sha256')},
                      {'version': b.get('version'), 'sha256': b.get('sha256')}, a.get('sha256') == b.get('sha256'))
    if not a.get('recorded') and not b.get('recorded'):
        # Plans from before configurations were recorded can only be compared through the parameters they used.
        same = bool((plan_a.get('packet') or {}).get('assumptions')) and (plan_a.get('packet') or {}).get('assumptions') == (plan_b.get('packet') or {}).get('assumptions')
        return _check('configuration', 'unrecorded', 'unrecorded', same)
    return _check('configuration', 'recorded' if a.get('recorded') else 'unrecorded', 'recorded' if b.get('recorded') else 'unrecorded', False)


def compare_plans(plan_a, plan_b):
    """Which conditions two plans share. `same_condition` is true only when every check is, except the method."""
    packet_a, packet_b = plan_a.get('packet') or {}, plan_b.get('packet') or {}
    input_a, input_b = packet_a.get('input') or {}, packet_b.get('input') or {}
    assumptions_a, assumptions_b = packet_a.get('assumptions') or {}, packet_b.get('assumptions') or {}
    times_a, times_b = _times(plan_a), _times(plan_b)
    complete = len(times_a) == HORIZON_HOURS and all(isinstance(t, str) for t in times_a)
    costs_a = {key: _number(assumptions_a.get(key)) for key in COST_KEYS}
    costs_b = {key: _number(assumptions_b.get(key)) for key in COST_KEYS}
    window_a = {'case_id': input_a.get('case_id'), 'origin': packet_a.get('origin')}
    window_b = {'case_id': input_b.get('case_id'), 'origin': packet_b.get('origin')}
    checks = [
        _check('window', window_a, window_b, all(window_a.values()) and window_a == window_b),
        _check('load_factor', _number(input_a.get('load_factor')), _number(input_b.get('load_factor')),
               _number(input_a.get('load_factor')) is not None and input_a.get('load_factor') == input_b.get('load_factor')),
        _check('initial_soc', _number(input_a.get('initial_soc')), _number(input_b.get('initial_soc')),
               _number(input_a.get('initial_soc')) is not None and input_a.get('initial_soc') == input_b.get('initial_soc')),
        _check('terminal_soc', _number(assumptions_a.get('terminal_soc')), _number(assumptions_b.get('terminal_soc')),
               _number(assumptions_a.get('terminal_soc')) is not None and assumptions_a.get('terminal_soc') == assumptions_b.get('terminal_soc')),
        _configuration_check(plan_a, plan_b),
        _check('cost_assumptions', costs_a, costs_b, None not in costs_a.values() and costs_a == costs_b),
        _check('assumptions', assumptions_a or None, assumptions_b or None, bool(assumptions_a) and assumptions_a == assumptions_b),
        _check('timeline', len(times_a), len(times_b), complete and times_a == times_b),
    ]
    metrics = {}
    for key in METRICS:
        a = _number((packet_a.get('plan') or {}).get(key)) if isinstance(packet_a.get('plan'), dict) else None
        b = _number((packet_b.get('plan') or {}).get(key)) if isinstance(packet_b.get('plan'), dict) else None
        metrics[key] = {'a': a, 'b': b, 'difference': b - a if a is not None and b is not None else None}
    return {'plan_a': plan_a.get('id'), 'plan_b': plan_b.get('id'), 'same_condition': all(check['same'] for check in checks),
            'differing': [check['name'] for check in checks if not check['same']], 'checks': checks,
            'methods': {'a': input_a.get('method'), 'b': input_b.get('method')},
            'quality': {'a': packet_a.get('quality'), 'b': packet_b.get('quality')}, 'metrics': metrics}
