"""Facts derived from a saved plan: critical events, review state and outstanding actions.

Everything here is recomputed from the immutable numerical snapshot and the stored
review and selection records. Nothing is stored, so a plan can never disagree with
its own events. Plan rows are hourly; diesel power is aggregated over both units, so
only generation windows are described, never individual generator starts.
"""
import math
from datetime import datetime, timedelta

CHECK_LABELS = {
    'equipment': ('设备可用性与维护', 'Equipment availability and maintenance'),
    'fuel': ('燃油与关键负荷', 'Fuel and critical load'),
    'water': ('水处理与临时任务', 'Water treatment and temporary tasks'),
}
DIESEL_KW = 1.0
WATER_KW = 1.0
STEP_HOURS = 1.0
# A plan row is stamped with the START of its hour: power values are averages over that hour and
# the state of charge is the energy at the END of that hour, because the solver's energy balance
# is energy[t] = energy[t-1] + charge - discharge.


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _rows(packet):
    plan = packet.get('plan') if isinstance(packet, dict) else None
    hourly = plan.get('hourly') if isinstance(plan, dict) else None
    return [row if isinstance(row, dict) else {} for row in hourly] if isinstance(hourly, list) else []


def _is_infeasible(packet):
    return packet.get('feasible') is False or not isinstance(packet.get('plan'), dict)


def _fallback_hours(packet):
    forecast = packet.get('forecast')
    hours = _number(forecast.get('missing_fallback_hours')) if isinstance(forecast, dict) else None
    return int(hours) if hours else 0


def _spans(rows, key, threshold):
    """Inclusive index ranges of consecutive rows whose value is above the threshold."""
    spans, start = [], None
    for index, row in enumerate(rows):
        value = _number(row.get(key))
        if value is not None and value > threshold:
            if start is None:
                start = index
        elif start is not None:
            spans.append((start, index - 1))
            start = None
    if start is not None:
        spans.append((start, len(rows) - 1))
    return spans


def _window(kind, rows, key, span):
    first, last = span
    values = [_number(rows[index].get(key)) or 0.0 for index in range(first, last + 1)]
    return {'type': kind, 'start_index': first, 'end_index': last,
            'start_time': rows[first].get('time'), 'end_time': rows[last].get('time'),
            'hours': (last - first + 1) * STEP_HOURS, 'peak_kw': max(values),
            'energy_kwh': sum(values) * STEP_HOURS}


def plan_events(packet):
    """Warnings first (infeasible, solver limit, forecast fallback), then plan facts."""
    if not isinstance(packet, dict):
        return []
    events = []
    infeasible = _is_infeasible(packet)
    plan = packet.get('plan') if not infeasible else None
    if infeasible:
        events.append({'type': 'infeasible'})
    elif packet.get('quality') == 'limited':
        events.append({'type': 'solver_limited', 'mip_gap': _number(plan.get('mip_gap'))})
    fallback = _fallback_hours(packet)
    if fallback:
        events.append({'type': 'forecast_fallback', 'hours': fallback})
    if infeasible:
        return events
    rows = _rows(packet)
    levels = [(value, index) for index, row in enumerate(rows) if (value := _number(row.get('soc'))) is not None]
    if levels:
        value, index = min(levels)
        events.append({'type': 'minimum_soc', 'index': index, 'time': rows[index].get('time'), 'soc': value,
                       'reserve_hours': _number(plan.get('critical_reserve_hours_at_min_soc'))})
    events += [_window('diesel_window', rows, 'diesel_kw', span) for span in _spans(rows, 'diesel_kw', DIESEL_KW)]
    events += [_window('water_window', rows, 'water_kw', span) for span in _spans(rows, 'water_kw', WATER_KW)]
    return events


def review_state(reviews):
    """pending (no review), needs_data (latest asks for data) or reviewed (latest is complete)."""
    status = reviews[-1].get('status') if reviews else None
    return status if status in ('reviewed', 'needs_data') else 'pending'


def outstanding_actions(packet, reviews, selection):
    """What a shift handover still has to resolve, in the order a person would do it."""
    if not isinstance(packet, dict):
        return []
    actions = []
    infeasible = _is_infeasible(packet)
    if infeasible:
        actions.append({'code': 'resolve_infeasible'})
    elif selection is None:
        actions.append({'code': 'adopt_plan'})
    state = review_state(reviews)
    if state == 'pending':
        actions.append({'code': 'complete_review'})
    elif state == 'needs_data':
        actions.append({'code': 'provide_additional_data'})
    checks = reviews[-1].get('checks') if reviews else None
    if state == 'reviewed' and isinstance(checks, dict):
        actions += [{'code': 'confirm_check', 'check': key} for key in CHECK_LABELS if checks.get(key) is False]
    if not infeasible and packet.get('quality') == 'limited':
        actions.append({'code': 'review_solver_gap', 'gap': _number(packet['plan'].get('mip_gap'))})
    fallback = _fallback_hours(packet)
    if fallback:
        actions.append({'code': 'check_forecast_fallback', 'hours': fallback})
    return actions


def _clock(value):
    return str(value)[:16].replace('T', ' ') if isinstance(value, str) and value else '—'


def _after(value):
    """End boundary of an hourly row: its start plus one step."""
    try:
        return (datetime.fromisoformat(value) + timedelta(hours=STEP_HOURS)).strftime('%Y-%m-%d %H:%M')
    except (TypeError, ValueError):
        return _clock(value)


def _percent(value, digits=1):
    return f'{value * 100:.{digits}f}%' if value is not None else '—'


def describe_event(event, lang):
    """One sentence for an event, with the values taken from the event itself."""
    zh = lang == 'zh'
    kind = event.get('type')
    if kind == 'infeasible':
        return '本次没有生成可行方案。' if zh else 'No feasible plan was produced.'
    if kind == 'solver_limited':
        gap = _percent(event.get('mip_gap'), 2)
        return (f'求解在{gap}的间隙处停止（目标2%），复核时需考虑该限制。' if zh else
                f'The solver stopped at a {gap} optimality gap (target 2%); review the plan with this limit in mind.')
    if kind == 'forecast_fallback':
        hours = event.get('hours')
        return (f'{hours}个预测小时使用了晴空回退值。' if zh else
                f'{hours} forecast hour(s) used a clear-sky fallback value.')
    if kind == 'minimum_soc':
        reserve = event.get('reserve_hours')
        boundary, hour = _after(event.get('time')), _clock(event.get('time'))[-5:]
        if zh:
            tail = f'，约合假设关键负荷{reserve:.2f}小时' if reserve is not None else ''
            return f'电池最低荷电状态为{_percent(event.get("soc"))}，出现在{boundary}（{hour}时段结束时）{tail}。'
        tail = f' (about {reserve:.2f} h of the assumed critical load)' if reserve is not None else ''
        return f'Lowest battery charge: {_percent(event.get("soc"))} at {boundary} (end of the hour starting {hour}){tail}.'
    if kind in ('diesel_window', 'water_window'):
        start, end = _clock(event.get('start_time')), _after(event.get('end_time'))
        hours, energy = f'{event.get("hours", 0):g}', f'{event.get("energy_kwh", 0):.0f}'
        if kind == 'diesel_window':
            peak = f'{event.get("peak_kw", 0):.0f}'
            return (f'柴油机发电 {start} 至 {end}（{hours} 小时，峰值 {peak} kW，{energy} kWh）。' if zh else
                    f'Diesel generation {start} to {end} ({hours} h, peak {peak} kW, {energy} kWh).')
        return (f'水处理 {start} 至 {end}（{hours} 小时，{energy} kWh）。' if zh else
                f'Water treatment {start} to {end} ({hours} h, {energy} kWh).')
    return ''


def with_text(items, describe):
    """Attach the wording in both languages so every consumer shows the same sentences."""
    return [{**item, 'text': {'zh': describe(item, 'zh'), 'en': describe(item, 'en')}} for item in items]


def describe_action(action, lang):
    zh = lang == 'zh'
    code = action.get('code')
    if code == 'adopt_plan':
        return '采纳一个方案并记录理由。' if zh else 'Adopt a plan and record the rationale.'
    if code == 'complete_review':
        return '完成运行人员复核。' if zh else 'Complete the operator review.'
    if code == 'provide_additional_data':
        return '补充最近一次复核所要求的资料。' if zh else 'Provide the additional data requested in the latest review.'
    if code == 'confirm_check':
        label = CHECK_LABELS.get(action.get('check'), ('', ''))[0 if zh else 1]
        return f'确认：{label}。' if zh else f'Confirm: {label}.'
    if code == 'review_solver_gap':
        gap = _percent(action.get('gap'), 2)
        return f'结合{gap}的求解间隙复核方案。' if zh else f'Review the plan with the {gap} solver gap in mind.'
    if code == 'check_forecast_fallback':
        hours = action.get('hours')
        return f'核对预测回退小时（{hours}）。' if zh else f'Check the forecast fallback hours ({hours}).'
    if code == 'resolve_infeasible':
        return '排除不可行条件并重新计算。' if zh else 'Resolve the infeasible conditions and recalculate.'
    return ''
