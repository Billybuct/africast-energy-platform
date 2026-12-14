"""Site confirmation items, accepted limitations and review readiness.

The automatic items (input and numerical review) come from energy_review. This module adds the
third layer, site confirmation, which exists only as operator evidence: a recorded observation
with its time and the person or document that supplied it. A ticked box alone never confirms
anything. Everything is derived on every read from the stored records; readiness is never stored.

Item states beyond the automatic ones: unconfirmed (no evidence recorded), confirmed (evidence
recorded) and issue (the operator reported a problem). A site item whose observation differs
from the value the plan assumed is a limitation, which an operator may accept with a rationale.
"""
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone

SITE_ITEMS = {
    'equipment': (('设备可用性', 'Equipment availability'),
                  ('计划假设两台柴油机和电池均可用，需要现场确认。', 'The plan assumes both diesel units and the battery are available; this needs site confirmation.'),
                  ('记录设备状态的观测及其来源。', 'An observation of the equipment state and its source is recorded.')),
    'fuel': (('燃油储量', 'Fuel stock'),
             ('柴油发电依赖现场燃油，计划不包含实测储量。', 'Diesel generation depends on fuel on site; the plan holds no measured stock.'),
             ('记录实测燃油量（升）、观测时间和来源。', 'A measured fuel quantity (litres), its time and its source are recorded.')),
    'critical_load': (('关键负荷', 'Critical load'),
                      ('备用时长按假设的关键负荷计算，需与现场实际核对。', 'The reserve is computed for an assumed critical load; it needs comparing with the site.'),
                      ('记录实测关键负荷（千瓦）、观测时间和来源，并与计划假设比较。', 'A measured critical load (kW), its time and its source are recorded and compared with the plan assumption.')),
    'temporary_load': (('临时负荷', 'Temporary load'),
                       ('计划不包含固定负荷之外的临时负荷，需要确认是否存在。', 'The plan holds no temporary load beyond the fixed profile; its presence needs confirming.'),
                       ('记录临时负荷（千瓦，无则0）、观测时间和来源。', 'A temporary load (kW, 0 if none), its time and its source are recorded.')),
    'maintenance': (('检修安排', 'Maintenance'),
                    ('计划期内的检修会使设备不可用。', 'Maintenance during the plan period makes equipment unavailable.'),
                    ('记录检修安排的观测及其来源。', 'An observation of the maintenance schedule and its source is recorded.')),
    'water_requirement': (('供水需求', 'Water requirement'),
                          ('计划按固定的每日水处理批次安排，需要确认现场需求。', 'The plan schedules a fixed daily water batch; the site requirement needs confirming.'),
                          ('记录供水需求的观测及其来源。', 'An observation of the water requirement and its source is recorded.')),
}
NUMERIC_UNITS = {'fuel': ('L',), 'critical_load': ('kW',), 'temporary_load': ('kW',)}
EVIDENCE_STATUSES = ('confirmed', 'issue')
ACCEPTABLE_STATES = ('unverified', 'limitation')
BLOCKING_STATES = ('failed', 'issue')
OPEN_STATES = ('unverified', 'limitation', 'unconfirmed')
MAX_VALUE = 1e9
MAX_PERSON = 100
MAX_REFERENCE = 500
MAX_NOTE = 1000
FUTURE_TOLERANCE = timedelta(minutes=5)
PLAN_VALUE_TOLERANCE = 1e-6
SITE_ORDER = tuple(SITE_ITEMS)


def _text(value, limit, name, required=False):
    if value is None:
        value = ''
    if not isinstance(value, str):
        raise ValueError(f'{name} must be text')
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise ValueError(f'{name} is required' if required and not value else f'{name} is too long')
    return value or None


def clean_evidence(item, status, value, unit, observed_at, supplied_by, reference, note, now=None):
    """Validate one site evidence record. Raises ValueError with a reason when it does not establish anything."""
    if item not in SITE_ITEMS:
        raise ValueError('Unknown site item')
    if status not in EVIDENCE_STATUSES:
        raise ValueError('Evidence status must be confirmed or issue')
    supplied_by = _text(supplied_by, MAX_PERSON, 'Person or document', required=True)
    reference, note = _text(reference, MAX_REFERENCE, 'Reference'), _text(note, MAX_NOTE, 'Note')
    try:
        moment = datetime.fromisoformat(observed_at) if isinstance(observed_at, str) else None
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise ValueError('Observation time must be an ISO time with a UTC offset')
    if moment > (now or datetime.now(timezone.utc)) + FUTURE_TOLERANCE:
        raise ValueError('Observation time is in the future')
    units = NUMERIC_UNITS.get(item)
    if units is None:
        if value is not None or unit is not None:
            raise ValueError('This item takes no numeric observation')
    else:
        if (value is None) != (unit is None):
            raise ValueError('Value and unit go together')
        if value is None and status == 'confirmed':
            raise ValueError('A confirmed observation needs a value and a unit')
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= MAX_VALUE:
                raise ValueError('Value must be a finite number from 0')
            if unit not in units:
                raise ValueError('Unit must be ' + ' or '.join(units))
            value = float(value)
    if status == 'confirmed' and not (reference or note):
        raise ValueError('A confirmation needs a reference or a note')
    if status == 'issue' and not note:
        raise ValueError('An issue needs a note describing it')
    return {'item': item, 'status': status, 'value': value, 'unit': unit, 'observed_at': moment.isoformat(),
            'supplied_by': supplied_by, 'reference': reference, 'note': note}


def _plan_critical_load(packet):
    value = (packet.get('assumptions') or {}).get('critical_load_kw') if isinstance(packet.get('assumptions'), dict) else None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def _site_item(name, record, packet):
    title, why, criterion = SITE_ITEMS[name]
    item = {'id': name, 'layer': 'site', 'mode': 'operator', 'responsible': 'site_operator',
            'title': {'zh': title[0], 'en': title[1]}, 'why': {'zh': why[0], 'en': why[1]},
            'criterion': {'zh': criterion[0], 'en': criterion[1]}, 'source': ['site evidence records']}
    if record is None:
        return {**item, 'state': 'unconfirmed', 'values': {}}
    values = {key: record.get(key) for key in ('evidence_id', 'status', 'value', 'unit', 'observed_at', 'supplied_by', 'reference', 'note')}
    state = record['status']
    plan_value = _plan_critical_load(packet) if name == 'critical_load' else None
    if state == 'confirmed' and plan_value is not None and values['value'] is not None and abs(values['value'] - plan_value) > PLAN_VALUE_TOLERANCE:
        state = 'limitation'
        values.update(reason='differs_from_plan', plan_value=plan_value)
    return {**item, 'state': state, 'values': values}


def site_items(packet, evidence):
    """The six site items from the latest evidence record of each; none for a plan that has no feasible solution."""
    if not isinstance(packet, dict) or packet.get('feasible') is False or not isinstance(packet.get('plan'), dict):
        return []
    latest = {}
    for record in evidence:
        latest[record['item']] = record
    return [_site_item(name, latest.get(name), packet) for name in SITE_ORDER]


def basis(item):
    """Fingerprint of what an acceptance was given for, so a changed item cannot reuse it."""
    canonical = json.dumps({'id': item['id'], 'state': item['state'], 'values': item['values']}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def apply_acceptances(items, acceptances):
    """Attach the latest acceptance to each item; it counts only while the item still has the state it was given for."""
    latest = {}
    for record in acceptances:
        latest[record['item']] = record
    result = []
    for item in items:
        record = latest.get(item['id'])
        acceptable = item['state'] in ACCEPTABLE_STATES
        current = basis(item)
        accepted = bool(record) and acceptable and record['basis'] == current
        shown = {key: record[key] for key in ('acceptance_id', 'accepted_by', 'rationale', 'created_at')} if record else None
        result.append({**item, 'acceptable': acceptable, 'acceptance': shown, 'accepted': accepted,
                       'acceptance_stale': bool(record) and not accepted and acceptable})
    return result


def readiness(items):
    """ready, incomplete (open or unconfirmed items) or blocked (a failed check or a reported issue)."""
    blocking = [item['id'] for item in items if item['state'] in BLOCKING_STATES]
    open_items = [item['id'] for item in items if item['state'] in OPEN_STATES and not item['accepted']]
    accepted = [item['id'] for item in items if item['accepted']]
    state = 'blocked' if blocking else 'incomplete' if open_items else 'ready'
    return {'state': state, 'blocking': blocking, 'open': open_items, 'accepted': accepted}


STATES = ('passed', 'failed', 'unverified', 'limitation', 'confirmed', 'unconfirmed', 'issue')


def summarize(items):
    """Count of items per state."""
    return {state: sum(1 for item in items if item['state'] == state) for state in STATES}
