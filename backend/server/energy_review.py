"""Automatic review items derived from a saved plan: input review and numerical-plan review.

Everything here is recomputed from the immutable numerical snapshot and the facility
parameters of the case specification. Nothing is stored, so an item can never disagree
with the plan it describes. Plan rows are hourly: power values are averages over the hour
and the state of charge is the energy at the END of that hour.

States: passed (checked and within limits), failed (checked and outside limits),
unverified (cannot be established from the snapshot, for example an assumed input time)
and limitation (a known limitation an operator may accept with a rationale).
"""
import math
from datetime import datetime, timedelta

POWER_TOLERANCE_KW = 0.01
ENERGY_TOLERANCE_KWH = 0.05
SOC_TOLERANCE = 1e-6
WATER_TOLERANCE_KWH = 0.01
RESERVE_TOLERANCE_HOURS = 1e-6
RESIDUAL_LIMIT = 1e-4
HORIZON_HOURS = 48
HOURS_PER_DAY = 24
PARAMETER_SOURCES = {
    'pv_dc_kwp': ('pv', 'dc_capacity_kwp'),
    'pv_ac_kw': ('pv', 'ac_limit_kw'),
    'battery_kwh': ('battery', 'nominal_energy_kwh'),
    'fuel_usd_l': ('diesel', 'fuel_cost_usd_per_l'),
    'battery_wear_usd_kwh': ('battery', 'wear_cost_usd_per_kwh_discharged'),
    'critical_load_kw': ('fixed_load', 'critical_kw'),
    'terminal_soc': ('battery', 'terminal_soc_min'),
}

# id: (layer, title zh/en, why zh/en, criterion zh/en, source fields)
ITEMS = {
    'input_availability': (
        'input', ('输入可得时间', 'Input availability'),
        ('预报输入必须在计划起点之前已经可得。', 'Forecast inputs must have been available before the plan starts.'),
        ('有实际接收记录证明输入时间。', 'A receipt record proves when the input became available.'),
        ['source.run_init_time', 'source.run_available_assumed', 'source.delay_basis']),
    'validity_interval': (
        'input', ('计划有效区间', 'Plan validity interval'),
        ('计划行必须与预报时段逐小时对应。', 'Plan rows must match the forecast hours one for one.'),
        ('48个连续整点行，起点等于计划起点。', '48 consecutive hourly rows starting at the plan origin.'),
        ['origin', 'forecast.hourly_start', 'plan.hourly[].time']),
    'missing_data': (
        'input', ('缺失数据与回退', 'Missing data and fallback'),
        ('缺失的预报小时会用晴空回退值代替，需要说明。', 'Missing forecast hours are replaced by a clear-sky fallback and must be stated.'),
        ('没有回退小时。', 'No fallback hours.'),
        ['forecast.missing_fallback_hours']),
    'parameter_source': (
        'input', ('设施参数与案例规格一致', 'Facility parameters match the case specification'),
        ('计划使用的设施参数必须与案例规格文件一致。', 'The facility parameters used by the plan must equal the case specification.'),
        ('每个参数与规格文件相同。', 'Every parameter equals the specification value.'),
        ['assumptions', 'case_spec.json']),
    'facility_applicability': (
        'input', ('设施参数适用性', 'Facility parameter applicability'),
        ('参考设施的参数不是实测值，不能当作真实设施。', 'Reference facility parameters are not measured values and do not describe a real facility.'),
        ('已配置并核实经授权的真实设施。', 'An authorized real facility has been configured and verified.'),
        ['scope', 'assumptions.facility']),
    'fengyun_inputs': (
        'input', ('风云实验输入', 'Fengyun experimental input'),
        ('选择风云短时融合方法时，所用样本、可得时间假设和回退原因必须可追溯。', 'When the Fengyun short-term blend is chosen, the samples used, the availability assumption and any fallback must be traceable.'),
        ('有实际接收记录证明样本可得时间，且方法效果经多日验证。', 'Receipt records prove when each sample was available and the skill of the method is validated over several days.'),
        ['source.fengyun']),
    'power_balance': (
        'numerical', ('功率平衡', 'Power balance'),
        ('每小时的发电、放电、充电、负荷与水处理必须平衡。', 'Generation, discharge, charging, load and water treatment must balance every hour.'),
        ('无负荷缺口；多余功率不超过当小时光伏（视为弃光）。', 'No unserved load; any surplus does not exceed that hour\'s PV (curtailed).'),
        ['plan.hourly[]']),
    'soc_limits': (
        'numerical', ('电池荷电状态限值', 'Battery state-of-charge limits'),
        ('电池荷电状态必须保持在规划下限与上限之间。', 'Battery charge must stay between the planning minimum and the maximum.'),
        ('每小时荷电状态在限值之内。', 'Every hour is within the limits.'),
        ['plan.hourly[].soc', 'case_spec.json']),
    'soc_evolution': (
        'numerical', ('荷电状态演变', 'State-of-charge evolution'),
        ('每小时能量变化必须等于充放电经效率折算后的结果。', 'Each hour\'s energy change must equal charging and discharging after efficiency.'),
        ('能量误差不超过0.05 kWh。', 'Energy error not above 0.05 kWh.'),
        ['plan.hourly[]', 'input.initial_soc', 'case_spec.json']),
    'water_completion': (
        'numerical', ('水处理任务完成', 'Water-task completion'),
        ('每个完整日必须完成规定的水处理电量。', 'Every complete day must deliver the required water-treatment energy.'),
        ('每个完整日的水处理电量等于规格值。', 'Each complete day equals the specified energy.'),
        ['plan.hourly[].water_kw', 'case_spec.json']),
    'terminal_energy': (
        'numerical', ('期末电量', 'Terminal energy'),
        ('计划结束时电池必须回到规定的期末荷电状态。', 'The battery must end the plan at the required terminal charge.'),
        ('期末荷电状态等于规格值。', 'End charge equals the specified value.'),
        ['plan.hourly[-1].soc', 'case_spec.json']),
    'reserve': (
        'numerical', ('关键负荷备用时长', 'Critical-load reserve'),
        ('最低荷电状态下电池能支撑关键负荷的时间必须可追溯。', 'The time the battery can carry the critical load at minimum charge must be traceable.'),
        ('重新计算的备用时长与计划记录一致。', 'The recomputed reserve equals the value recorded in the plan.'),
        ['plan.hourly[].soc', 'plan.critical_reserve_hours_at_min_soc', 'case_spec.json']),
    'solver': (
        'numerical', ('求解器质量', 'Solver quality'),
        ('求解必须收敛，约束残差必须足够小。', 'The solve must converge and the constraint residual must be small.'),
        ('状态为已收敛且残差不超过0.0001。', 'Converged and residual not above 0.0001.'),
        ['quality', 'plan.mip_gap', 'plan.max_constraint_residual']),
}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _dig(data, *path):
    for key in path:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def _rows(packet):
    hourly = _dig(packet, 'plan', 'hourly')
    return [row if isinstance(row, dict) else {} for row in hourly] if isinstance(hourly, list) else []


def _instant(value):
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _battery(spec):
    """Battery parameters of the specification, or None when any needed value is missing."""
    keys = ('nominal_energy_kwh', 'charge_efficiency', 'discharge_efficiency', 'physical_soc_min',
            'planning_soc_min', 'soc_max', 'terminal_soc_min')
    battery = _dig(spec, 'simulation_parameters', 'battery')
    values = {key: _number(battery.get(key)) for key in keys} if isinstance(battery, dict) else {}
    return values if values and all(value is not None for value in values.values()) else None


def _item(item_id, state, values=None, **extra):
    layer, title, why, criterion, source = ITEMS[item_id]
    return {'id': item_id, 'layer': layer, 'mode': 'automatic', 'responsible': 'system', 'state': state,
            'title': {'zh': title[0], 'en': title[1]}, 'why': {'zh': why[0], 'en': why[1]},
            'criterion': {'zh': criterion[0], 'en': criterion[1]}, 'source': source,
            'values': values or {}, **extra}


def _unverified(item_id, reason):
    return _item(item_id, 'unverified', {'reason': reason})


def _input_availability(packet):
    source = packet.get('source') if isinstance(packet.get('source'), dict) else {}
    values = {key: source.get(key) for key in ('run_init_time', 'run_available_assumed', 'delay_basis')}
    # An assumed availability time is a statement about the data, not a record of its receipt.
    return _item('input_availability', 'unverified', {**values, 'reason': 'assumed_not_recorded'})


def _validity_interval(packet, rows):
    origin = _instant(packet.get('origin'))
    times = [_instant(row.get('time')) for row in rows]
    if origin is None or not rows or any(time is None for time in times):
        return _unverified('validity_interval', 'missing_data')
    expected = [origin + timedelta(hours=index) for index in range(HORIZON_HOURS)]
    matches = len(times) == HORIZON_HOURS and all(time == want for time, want in zip(times, expected))
    forecast = _dig(packet, 'forecast', 'hourly_start')
    if matches and isinstance(forecast, list):
        matches = [_instant(value) for value in forecast] == times
    values = {'start': rows[0].get('time'), 'end': rows[-1].get('time'), 'rows': len(rows)}
    return _item('validity_interval', 'passed' if matches else 'failed', values)


def _missing_data(packet):
    hours = _number(_dig(packet, 'forecast', 'missing_fallback_hours'))
    if hours is None:
        return _unverified('missing_data', 'missing_data')
    return _item('missing_data', 'limitation' if hours else 'passed', {'hours': int(hours)})


def _parameter_source(packet, spec):
    assumptions = packet.get('assumptions')
    parameters = _dig(spec, 'simulation_parameters')
    if not isinstance(assumptions, dict) or not isinstance(parameters, dict):
        return _unverified('parameter_source', 'missing_data')
    expected = {name: _number(_dig(parameters, *path)) for name, path in PARAMETER_SOURCES.items()}
    diesel = parameters.get('diesel') if isinstance(parameters.get('diesel'), dict) else {}
    units, rated = _number(diesel.get('units')), _number(diesel.get('unit_rated_kw'))
    expected['diesel_units_kw'] = [rated] * int(units) if units and rated is not None else None
    if any(value is None for value in expected.values()):
        return _unverified('parameter_source', 'missing_data')
    used = {name: assumptions.get(name) for name in expected}
    different = sorted(name for name in expected if used[name] != expected[name])
    return _item('parameter_source', 'failed' if different else 'passed',
                 {'differences': [{'name': name, 'plan': used[name], 'specification': expected[name]} for name in different],
                  'checked': len(expected)})


def _fengyun_inputs(packet):
    """Present only for a plan that carries a Fengyun trace (the experimental method was chosen): used with assumed availability, or a fallback."""
    trace = (packet.get('source') or {}).get('fengyun') if isinstance(packet.get('source'), dict) else None
    if not isinstance(trace, dict):
        return None
    used = trace.get('used') is True and packet['source'].get('fengyun_used') is True
    samples = [s for s in (trace.get('used_samples') or []) if isinstance(s, dict)]
    values = {'recipe_version': trace.get('recipe_version'), 'registry_sha256': trace.get('registry_sha256'), 'availability_basis': trace.get('availability_basis'),
              'used_samples': [s.get('filename') for s in samples], 'latest_age_hours': trace.get('latest_age_hours'), 'clear_sky_index': trace.get('clear_sky_index')}
    if used:
        return _item('fengyun_inputs', 'unverified', {**values, 'reason': 'experimental_assumed_availability'})
    return _item('fengyun_inputs', 'limitation', {**values, 'reason': 'fallback', 'fallback_reason': trace.get('fallback_reason')})


def _facility_applicability(packet):
    values = {'scope': packet.get('scope'), 'facility': _dig(packet, 'assumptions', 'facility')}
    return _item('facility_applicability', 'unverified', {**values, 'reason': 'reference_facility'})


def _power_balance(rows):
    """Surplus per hour = supply - demand. A deficit is unserved load; a surplus within PV is curtailment."""
    if not rows:
        return _unverified('power_balance', 'missing_data')
    surplus = []
    for row in rows:
        parts = [_number(row.get(key)) for key in ('pv_kw', 'diesel_kw', 'discharge_kw', 'charge_kw', 'fixed_load_kw', 'water_kw')]
        if any(part is None for part in parts):
            return _unverified('power_balance', 'missing_data')
        pv, diesel, discharge, charge, load, water = parts
        surplus.append((pv + diesel + discharge - charge - load - water, pv))
    for index, (value, pv) in enumerate(surplus):
        if value < -POWER_TOLERANCE_KW or value > pv + POWER_TOLERANCE_KW:
            kind = 'deficit' if value < 0 else 'excess'
            return _item('power_balance', 'failed', {'kind': kind, 'index': index, 'time': rows[index].get('time'),
                                                     'residual_kw': value, 'pv_kw': pv})
    curtailed = [value for value, _ in surplus if value > POWER_TOLERANCE_KW]
    return _item('power_balance', 'passed', {'curtailed_hours': len(curtailed), 'curtailed_kwh': sum(curtailed),
                                             'peak_curtailed_kw': max(curtailed, default=0.0)})


def _soc_limits(rows, battery):
    if battery is None or not rows:
        return _unverified('soc_limits', 'missing_data')
    low, high = battery['planning_soc_min'], battery['soc_max']
    for index, row in enumerate(rows):
        soc = _number(row.get('soc'))
        if soc is None:
            return _unverified('soc_limits', 'missing_data')
        if soc < low - SOC_TOLERANCE or soc > high + SOC_TOLERANCE:
            return _item('soc_limits', 'failed', {'index': index, 'time': row.get('time'), 'soc': soc, 'minimum': low, 'maximum': high})
    return _item('soc_limits', 'passed', {'minimum': low, 'maximum': high, 'lowest': min(_number(r['soc']) for r in rows),
                                          'highest': max(_number(r['soc']) for r in rows)})


def _soc_evolution(packet, rows, battery):
    initial = _number(_dig(packet, 'input', 'initial_soc'))
    if battery is None or initial is None or not rows:
        return _unverified('soc_evolution', 'missing_data')
    energy, worst, worst_index = initial * battery['nominal_energy_kwh'], 0.0, None
    for index, row in enumerate(rows):
        soc, charge, discharge = (_number(row.get(key)) for key in ('soc', 'charge_kw', 'discharge_kw'))
        if None in (soc, charge, discharge):
            return _unverified('soc_evolution', 'missing_data')
        after = soc * battery['nominal_energy_kwh']
        error = abs(after - (energy + charge * battery['charge_efficiency'] - discharge / battery['discharge_efficiency']))
        if error > worst:
            worst, worst_index = error, index
        energy = after
    values = {'max_error_kwh': worst, 'tolerance_kwh': ENERGY_TOLERANCE_KWH}
    if worst > ENERGY_TOLERANCE_KWH:
        values.update(index=worst_index, time=rows[worst_index].get('time'))
        return _item('soc_evolution', 'failed', values)
    return _item('soc_evolution', 'passed', values)


def _water_completion(rows, spec):
    required = _number(_dig(spec, 'simulation_parameters', 'flexible_load', 'daily_energy_kwh'))
    if required is None or not rows:
        return _unverified('water_completion', 'missing_data')
    days = {}
    for row in rows:
        water, time = _number(row.get('water_kw')), row.get('time')
        if water is None or not isinstance(time, str):
            return _unverified('water_completion', 'missing_data')
        days.setdefault(time[:10], []).append(water)
    complete = {day: sum(values) for day, values in days.items() if len(values) == HOURS_PER_DAY}
    for day, energy in complete.items():
        if abs(energy - required) > WATER_TOLERANCE_KWH:
            return _item('water_completion', 'failed', {'day': day, 'energy_kwh': energy, 'required_kwh': required})
    return _item('water_completion', 'passed', {'days': len(complete), 'required_kwh': required,
                                                'energy_kwh': sum(complete.values())})


def _terminal_energy(rows, battery):
    final = _number(rows[-1].get('soc')) if rows else None
    if battery is None or final is None:
        return _unverified('terminal_energy', 'missing_data')
    required = battery['terminal_soc_min']
    values = {'end_soc': final, 'required_soc': required}
    return _item('terminal_energy', 'passed' if abs(final - required) <= SOC_TOLERANCE else 'failed', values)


def _reserve(packet, rows, battery, spec):
    critical = _number(_dig(spec, 'simulation_parameters', 'fixed_load', 'critical_kw'))
    recorded = _number(_dig(packet, 'plan', 'critical_reserve_hours_at_min_soc'))
    levels = [value for row in rows if (value := _number(row.get('soc'))) is not None]
    if battery is None or not critical or recorded is None or not levels:
        return _unverified('reserve', 'missing_data')
    lowest = min(levels)
    hours = (lowest - battery['physical_soc_min']) * battery['nominal_energy_kwh'] * battery['discharge_efficiency'] / critical
    values = {'minimum_soc': lowest, 'physical_floor': battery['physical_soc_min'], 'capacity_kwh': battery['nominal_energy_kwh'],
              'discharge_efficiency': battery['discharge_efficiency'], 'critical_load_kw': critical,
              'recomputed_hours': hours, 'recorded_hours': recorded}
    return _item('reserve', 'passed' if abs(hours - recorded) <= RESERVE_TOLERANCE_HOURS else 'failed', values)


def _solver(packet):
    plan = packet.get('plan') if isinstance(packet.get('plan'), dict) else None
    if packet.get('feasible') is False or plan is None:
        return _item('solver', 'failed', {'quality': packet.get('quality'), 'reason': 'infeasible'})
    gap, residual = _number(plan.get('mip_gap')), _number(plan.get('max_constraint_residual'))
    values = {'quality': packet.get('quality'), 'mip_gap': gap, 'residual': residual, 'residual_limit': RESIDUAL_LIMIT}
    if residual is None or packet.get('quality') not in ('converged', 'limited'):
        return _item('solver', 'unverified', {**values, 'reason': 'missing_data'})
    if residual > RESIDUAL_LIMIT:
        return _item('solver', 'failed', {**values, 'reason': 'residual'})
    return _item('solver', 'limitation' if packet['quality'] == 'limited' else 'passed', values)


def automatic_items(packet, spec):
    """Input and numerical review items. An infeasible plan has no numbers to check beyond its failed solve."""
    if not isinstance(packet, dict):
        return []
    rows = _rows(packet)
    items = [_input_availability(packet), _validity_interval(packet, rows), _missing_data(packet),
             _parameter_source(packet, spec), _facility_applicability(packet)]
    fengyun = _fengyun_inputs(packet)
    if fengyun is not None:
        items.append(fengyun)
    if packet.get('feasible') is False or not isinstance(packet.get('plan'), dict):
        return [item for item in items if item['id'] != 'validity_interval'] + [_solver(packet)]
    battery = _battery(spec)
    return items + [_power_balance(rows), _soc_limits(rows, battery), _soc_evolution(packet, rows, battery),
                    _water_completion(rows, spec), _terminal_energy(rows, battery),
                    _reserve(packet, rows, battery, spec), _solver(packet)]

