"""Facts of the general knowledge layer, each tied to the source it was taken from.

Nothing here is invented: parameters and documented rules are read from the case specification, constraints
from the research code that audits a schedule, data quality from the research data files, review rules from this
application's own review modules. Where documentation is not available the graph says so with a
`documentation_gap` entity instead of a guess. A fact whose source file cannot be read is left out and the
source is recorded as missing.
"""
import hashlib
import json
from pathlib import Path

from .energy_readiness import SITE_ITEMS
from .energy_review import (ENERGY_TOLERANCE_KWH, ITEMS, POWER_TOLERANCE_KW, RESIDUAL_LIMIT, RESERVE_TOLERANCE_HOURS,
                            SOC_TOLERANCE, WATER_TOLERANCE_KWH)

TEAM_AUTHOR = 'Turgut Sofuyev'
TEAM_DATE = '2026-11-04'
SPEC_FOLDER = 'energy-model'
UPGRADE_TASKS_SHA256 = '640a6e64f308ae51abd8baa67c3ddcc7fa2ea545e9a99ae0da28a2c1acd39e0c'
STATION = {'latitude': -4.321022, 'longitude': 55.693361}

UNITS = {'dc_capacity_kwp': 'kWp', 'ac_limit_kw': 'kW', 'tilt_deg': 'deg', 'azimuth_deg_from_north': 'deg',
         'non_temperature_loss_fraction': 'fraction', 'nominal_energy_kwh': 'kWh', 'charge_limit_kw': 'kW',
         'discharge_limit_kw': 'kW', 'charge_efficiency': 'fraction', 'discharge_efficiency': 'fraction',
         'physical_soc_min': 'fraction', 'planning_soc_min': 'fraction', 'soc_max': 'fraction', 'initial_soc': 'fraction',
         'terminal_soc_min': 'fraction', 'wear_cost_usd_per_kwh_discharged': 'USD/kWh', 'units': 'count',
         'unit_rated_kw': 'kW', 'unit_min_output_fraction': 'fraction', 'minimum_up_minutes': 'min',
         'minimum_down_minutes': 'min', 'maximum_starts_per_unit_per_day': 'count/day', 'startup_fuel_l_per_event': 'L',
         'fuel_cost_usd_per_l': 'USD/L', 'critical_kw': 'kW', 'daily_energy_kwh': 'kWh', 'power_kw': 'kW',
         'required_hours_per_day': 'h', 'earliest_local_hour': 'hour', 'finish_by_local_hour': 'hour',
         'minimum_continuous_run_minutes': 'min', 'intercept_per_running_unit': 'L/h', 'slope_per_kwh': 'L/kWh'}

HARD_CONSTRAINTS_ZH = {
    'Power balance at each step': '每一时间步功率平衡',
    'All fixed load served': '全部固定负荷必须得到供电',
    'Required flexible work completed within its window': '可调负荷须在允许时段内完成规定工作量',
    'Device power and SOC bounds': '设备功率与荷电状态上下限',
    'No simultaneous charge and discharge': '不得同时充电和放电',
    'Unit minimum load and availability': '机组最小负荷与可用性',
    'Minimum up/down times and start limits': '最短开停机时间与启动次数限制',
    'Terminal SOC condition applied equally to comparisons': '期末荷电状态条件对各比较方案一视同仁',
}
HARD_CONSTRAINT_TARGETS = {
    'Power balance at each step': ['facility:praslin-reference'], 'All fixed load served': ['equipment:fixed-load'],
    'Required flexible work completed within its window': ['equipment:water-task'],
    'Device power and SOC bounds': ['equipment:battery', 'equipment:diesel-1', 'equipment:diesel-2', 'equipment:pv'],
    'No simultaneous charge and discharge': ['equipment:battery'],
    'Unit minimum load and availability': ['equipment:diesel-1', 'equipment:diesel-2'],
    'Minimum up/down times and start limits': ['equipment:diesel-1', 'equipment:diesel-2'],
    'Terminal SOC condition applied equally to comparisons': ['equipment:battery'],
}

# Constraints as the research code audits them (constraint_model.audit_trace): id, zh, en, formula, equipment, parameter keys.
CODE_CONSTRAINTS = [
    ('power-balance', '功率平衡', 'Power balance', 'pv + diesel units + discharge - charge - curtailment - fixed load - water = 0 at every step',
     ['facility:praslin-reference'], []),
    ('battery-energy', '电池能量递推', 'Battery energy balance',
     'energy[t] = energy[t-1] + charge x charge efficiency x dt - discharge / discharge efficiency x dt',
     ['equipment:battery'], ['charge_efficiency', 'discharge_efficiency']),
    ('soc-window', '荷电状态区间', 'State-of-charge window', 'planning minimum SOC <= SOC <= maximum SOC at every step',
     ['equipment:battery'], ['planning_soc_min', 'soc_max']),
    ('battery-limits', '充放电功率上限', 'Charge and discharge limits',
     'charge <= charge limit; discharge <= discharge limit; curtailment <= PV',
     ['equipment:battery', 'equipment:pv'], ['charge_limit_kw', 'discharge_limit_kw']),
    ('no-simultaneous', '不同时充放电', 'No simultaneous charge and discharge', 'charge and discharge are never both above zero in one step',
     ['equipment:battery'], []),
    ('terminal-soc', '期末荷电状态', 'Terminal state of charge', 'SOC at the end of the horizon equals the terminal minimum SOC (tolerance 1e-6)',
     ['equipment:battery'], ['terminal_soc_min']),
    ('diesel-output', '柴油机出力区间', 'Diesel output range',
     'a unit that is off delivers 0; a unit that is on delivers between 60 kW and 200 kW; a unit that is unavailable is off',
     ['equipment:diesel-1', 'equipment:diesel-2'], ['unit_rated_kw', 'unit_min_output_fraction']),
    ('diesel-timing', '柴油机启停时间', 'Diesel start and stop timing',
     'minimum up time 4 steps (60 min), minimum down time 2 steps (30 min), at most 4 starts per unit per day',
     ['equipment:diesel-1', 'equipment:diesel-2'], ['minimum_up_minutes', 'minimum_down_minutes', 'maximum_starts_per_unit_per_day']),
    ('water-task', '水处理任务', 'Water-treatment task',
     'per complete day 16 consecutive 15-minute steps (4 h) between 09:00 and 17:00 local time, 80 kWh in total',
     ['equipment:water-task'], ['power_kw', 'required_hours_per_day', 'daily_energy_kwh', 'earliest_local_hour', 'finish_by_local_hour']),
]

# Which facts each automatic review rule looks at (the team's own mapping).
RULE_LINKS = {
    'input_availability': ['source:gfs-open-meteo', 'source:iodc-open-meteo'], 'validity_interval': ['facility:praslin-reference'],
    'fengyun_inputs': ['source:fengyun-fy4b-agri-ssr'], 'missing_data': ['source:gfs-open-meteo', 'source:iodc-open-meteo'], 'parameter_source': ['facility:praslin-reference'],
    'facility_applicability': ['facility:praslin-reference'], 'power_balance': ['constraint:code.power-balance'],
    'soc_limits': ['constraint:code.soc-window'], 'soc_evolution': ['constraint:code.battery-energy'],
    'water_completion': ['constraint:code.water-task'], 'terminal_energy': ['constraint:code.terminal-soc'],
    'reserve': ['indicator:critical-reserve', 'constraint:spec.reserve-requirement'], 'solver': ['facility:praslin-reference'],
    'equipment': ['equipment:battery', 'equipment:diesel-1', 'equipment:diesel-2'], 'fuel': ['equipment:diesel-1', 'equipment:diesel-2'],
    'critical_load': ['equipment:critical-load'], 'temporary_load': ['facility:praslin-reference'],
    'maintenance': ['equipment:diesel-1', 'equipment:diesel-2', 'equipment:battery'], 'water_requirement': ['equipment:water-task'],
}
TOLERANCES = {'power_balance': {'tolerance_kw': POWER_TOLERANCE_KW}, 'soc_limits': {'tolerance': SOC_TOLERANCE},
              'soc_evolution': {'tolerance_kwh': ENERGY_TOLERANCE_KWH}, 'water_completion': {'tolerance_kwh': WATER_TOLERANCE_KWH},
              'terminal_energy': {'tolerance': SOC_TOLERANCE}, 'reserve': {'tolerance_hours': RESERVE_TOLERANCE_HOURS},
              'solver': {'residual_limit': RESIDUAL_LIMIT}}


class Builder:
    """Collects sources, entities and relations and refuses a fact without a known source or a dangling relation."""

    def __init__(self):
        self.sources, self.entities, self.relations = {}, {}, []

    def source(self, source_id, kind, title, location=None, version=None, sha256=None, author=None, date=None, scope=None, note=None, available=True):
        self.sources[source_id] = {'id': source_id, 'kind': kind, 'title': title, 'location': location, 'version': version, 'sha256': sha256,
                                   'author': author, 'date': date, 'scope': scope, 'note': note, 'available': available}

    def entity(self, entity_id, kind, zh, en, source, attributes=None, valid_from=None, valid_to=None):
        if source not in self.sources:
            raise ValueError(f'Unknown source {source} for {entity_id}')
        self.entities[entity_id] = {'id': entity_id, 'type': kind, 'name': {'zh': zh, 'en': en}, 'attributes': attributes or {},
                                    'source': source, 'scope': 'general', 'valid_from': valid_from, 'valid_to': valid_to}

    def relation(self, subject, predicate, obj, source, kind, attributes=None, valid_from=None, valid_to=None):
        if source not in self.sources:
            raise ValueError(f'Unknown source {source} for {subject} {predicate} {obj}')
        self.relations.append({'subject': subject, 'predicate': predicate, 'object': obj, 'source': source, 'kind': kind, 'scope': 'general',
                               'attributes': attributes or {}, 'valid_from': valid_from, 'valid_to': valid_to})

    def validate(self):
        for relation in self.relations:
            for end in (relation['subject'], relation['object']):
                if end not in self.entities:
                    raise ValueError(f'Relation {relation["subject"]} {relation["predicate"]} {relation["object"]} points to unknown {end}')
        return self


def _digest(path):
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _window_end(start, hours):
    """The end of an observation window from its start and length; None when either is missing or unreadable."""
    from datetime import datetime, timedelta
    try:
        return (datetime.fromisoformat(start) + timedelta(hours=float(hours))).isoformat()
    except (TypeError, ValueError):
        return None


def _parameter(key, value, path):
    return {'key': key, 'value': value, 'unit': UNITS.get(key), 'path': f'{path}.{key}'}


def _parameters(section, path):
    out = []
    for key, value in (section or {}).items():
        if isinstance(value, dict):
            out += _parameters(value, f'{path}.{key}')
        elif key in UNITS:
            out.append(_parameter(key, value, path))
    return out


def _rule_sources(b, app_dir):
    for source_id, name, title in (('review-rules', 'energy_review.py', 'Automatic review items and thresholds'),
                                   ('readiness-rules', 'energy_readiness.py', 'Site confirmation items and readiness rules')):
        path = app_dir / 'server' / name
        b.source(source_id, 'team_rule', title, f'backend/server/{name}', sha256=_digest(path), author=TEAM_AUTHOR, date=TEAM_DATE,
                 scope='AfriCast review process for the historical reference facility; team-defined, not a standard', available=path.is_file())
    path = Path(__file__)
    b.source('knowledge-mapping', 'team_rule', 'Mapping of rules and constraints to equipment and data sources', 'backend/server/knowledge_facts.py',
             sha256=_digest(path), author=TEAM_AUTHOR, date=TEAM_DATE, scope='Team interpretation that links documented rules to the equipment they concern')


def build_general(root, app_dir, fengyun=None):
    """The general layer as a `Builder`; `root` is the research runtime folder, `app_dir` the application folder."""
    root, app_dir = Path(root), Path(app_dir)
    spec_path = root.parent / SPEC_FOLDER / 'case_spec.json'
    spec = _json(spec_path)
    code_path, runtime_path = root / 'constraint_model.py', root / 'runtime.py'
    b = Builder()
    b.source('spec', 'specification', 'Case specification SC-PRASLIN-OFFGRID-001', f'{SPEC_FOLDER}/case_spec.json',
             version=(spec or {}).get('version'), sha256=_digest(spec_path), date=(spec or {}).get('date'),
             scope='Research reference case; design assumptions, not measured parameters', note='The file does not record an author',
             available=spec is not None)
    b.source('constraint-code', 'research_code', 'Schedule audit of the research model (constraint_model.audit_trace)',
             'research/energy-model/constraint_model.py', sha256=_digest(code_path), scope='Constraints the research model enforces and audits',
             note='The file does not record an author', available=code_path.is_file())
    b.source('runtime-code', 'research_code', 'Calculation runtime (reserve formula, forecast sources and availability assumption)',
             'research/energy-model/runtime.py', sha256=_digest(runtime_path), scope='What a calculation reads and records',
             note='The file does not record an author', available=runtime_path.is_file())
    for source_id, name, title in (('input-freeze', 'input_freeze.json', 'Frozen inputs, cases and model hash'),
                                   ('observation-quality', 'observation_quality.json', 'Quality of the observation files'),
                                   ('coverage', 'coverage.json', 'Missing irradiance bins per planning window')):
        b.source(source_id, 'research_data', title, f'research/energy-model/{name}', sha256=_digest(root / name), scope='Research data record',
                 available=(root / name).is_file())
    b.source('upgrade-tasks', 'project_document', 'AfriCast upgrade assignments and acceptance criteria',
             'TEAM_UPGRADE_TASKS_EN.md (supplied by the project owner, not part of this package)', sha256=UPGRADE_TASKS_SHA256, date='2026-11-03',
             scope='Requirements for the second upgrade, including the Fengyun sample request')
    _rule_sources(b, app_dir)
    b.entity('facility:praslin-reference', 'facility', (spec or {}).get('name_zh') or '普拉兰参考设施', (spec or {}).get('name_en') or 'Praslin-area reference facility',
             'spec', {'case_id': (spec or {}).get('case_id'), 'country': (spec or {}).get('country'), 'timezone': (spec or {}).get('timezone'),
                      'case_type': (spec or {}).get('case_type'), 'live_control_enabled': (spec or {}).get('live_control_enabled'),
                      'grid_connection': ((spec or {}).get('simulation_parameters') or {}).get('grid_connection'),
                      'parameter_provenance': ((spec or {}).get('simulation_parameters') or {}).get('provenance'),
                      'note': 'Research reference case, not a customer deployment; parameters are design assumptions'}, valid_from=(spec or {}).get('date'))
    if spec is not None:
        _equipment(b, spec)
        _spec_rules(b, spec)
        _gaps(b, spec)
    _code_constraints(b)
    _sources_and_data(b, root, spec, fengyun)
    _indicators(b)
    _review_rules(b)
    return b.validate()


def _equipment(b, spec):
    parameters = spec.get('simulation_parameters') or {}
    date = spec.get('date')
    battery, diesel, fixed, flexible, pv = (parameters.get(key) or {} for key in ('battery', 'diesel', 'fixed_load', 'flexible_load', 'pv'))
    items = [('equipment:pv', 'equipment', '光伏', 'PV array', _parameters(pv, 'simulation_parameters.pv')),
             ('equipment:battery', 'equipment', '电池储能', 'Battery storage', _parameters(battery, 'simulation_parameters.battery')),
             ('equipment:fixed-load', 'load', '固定负荷', 'Fixed load', _parameters({k: v for k, v in fixed.items() if k == 'daily_energy_kwh'}, 'simulation_parameters.fixed_load')),
             ('equipment:critical-load', 'load', '关键负荷', 'Critical load', _parameters({k: v for k, v in fixed.items() if k == 'critical_kw'}, 'simulation_parameters.fixed_load')),
             ('equipment:water-task', 'load', '可调水处理负荷', 'Shiftable water-treatment load', _parameters(flexible, 'simulation_parameters.flexible_load'))]
    for unit in (1, 2):
        items.append((f'equipment:diesel-{unit}', 'equipment', f'柴油机 {unit}', f'Diesel unit {unit}', _parameters(diesel, 'simulation_parameters.diesel')))
    for entity_id, kind, zh, en, params in items:
        extra = {}
        if entity_id == 'equipment:fixed-load':
            extra['profile'] = fixed.get('blocks')
        if entity_id.startswith('equipment:diesel-'):
            initial = diesel.get('initial_unit_on') or []
            extra['initially_on'] = initial[int(entity_id[-1]) - 1] if len(initial) >= int(entity_id[-1]) else None
        if entity_id == 'equipment:water-task':
            extra['storage_assumption'] = flexible.get('water_storage_assumption')
        b.entity(entity_id, kind, zh, en, 'spec', {'parameters': params, **extra}, valid_from=date)
        b.relation(entity_id, 'part_of', 'facility:praslin-reference', 'spec', 'parameter', valid_from=date)
    b.entity('constraint:spec.reserve-requirement', 'constraint', '备用要求', 'Reserve requirement', 'spec',
             {'critical_only_duration_hours': (parameters.get('reserve_requirement') or {}).get('critical_only_duration_hours'),
              'energy_origin': (parameters.get('reserve_requirement') or {}).get('energy_origin'),
              'note': (parameters.get('reserve_requirement') or {}).get('note')}, valid_from=date)
    b.relation('constraint:spec.reserve-requirement', 'applies_to', 'equipment:battery', 'spec', 'general_rule', valid_from=date)
    b.relation('constraint:spec.reserve-requirement', 'applies_to', 'equipment:critical-load', 'spec', 'general_rule', valid_from=date)


def _spec_rules(b, spec):
    date = spec.get('date')
    for index, text in enumerate((spec.get('planning_contract') or {}).get('hard_constraints') or [], start=1):
        entity_id = f'constraint:spec.hard-{index}'
        b.entity(entity_id, 'constraint', HARD_CONSTRAINTS_ZH.get(text, text), text, 'spec',
                 {'text': text, 'origin': 'planning_contract.hard_constraints', 'translation': 'zh wording by the project team'}, valid_from=date)
        for target in HARD_CONSTRAINT_TARGETS.get(text, []):
            if target in b.entities:
                b.relation(entity_id, 'applies_to', target, 'knowledge-mapping', 'general_rule', {'interpretation': True}, valid_from=date)


def _code_constraints(b):
    for key, zh, en, formula, targets, parameter_keys in CODE_CONSTRAINTS:
        entity_id = f'constraint:code.{key}'
        b.entity(entity_id, 'constraint', zh, en, 'constraint-code', {'formula': formula, 'parameters': parameter_keys, 'origin': 'constraint_model.audit_trace'})
        for target in targets:
            if target in b.entities:
                b.relation(entity_id, 'applies_to', target, 'constraint-code', 'general_rule', {'uses_parameters': parameter_keys})


def _gaps(b, spec):
    status = spec.get('data_status') or {}
    date = spec.get('date')
    gaps = [('gap:facility-measured-data', '设施实测数据', 'Measured facility data', status.get('facility_pv_load_soc_diesel'), 'facility:praslin-reference'),
            ('gap:fengyun-samples', '风云数值样本', 'Fengyun numerical samples', status.get('Fengyun_SSR'), 'facility:praslin-reference'),
            ('gap:mazu-access', 'MAZU 数据', 'MAZU data', status.get('MAZU'), 'facility:praslin-reference'),
            ('gap:business-inputs', '商务输入', 'Business inputs', status.get('business_inputs'), 'facility:praslin-reference')]
    for entity_id, zh, en, text, target in gaps:
        if text:
            b.entity(entity_id, 'documentation_gap', zh, en, 'spec', {'status': text, 'needed_for': 'a real pilot or an evidence-based comparison'}, valid_from=date)
            b.relation(entity_id, 'needed_for', target, 'spec', 'status', valid_from=date)
    provenance = (spec.get('simulation_parameters') or {}).get('provenance')
    b.entity('gap:equipment-documentation', 'documentation_gap', '设备资料', 'Equipment documentation', 'spec',
             {'status': 'No manufacturer manual or datasheet for the battery or the diesel units is part of this package; their parameters are '
                        f'design assumptions ({provenance}).', 'needed_for': 'confirming equipment parameters against the real equipment'}, valid_from=date)
    for target in ('equipment:battery', 'equipment:diesel-1', 'equipment:diesel-2'):
        b.relation('gap:equipment-documentation', 'needed_for', target, 'spec', 'status', valid_from=date)


def _station_quality(root):
    rows = _json(root / 'observation_quality.json')
    if not isinstance(rows, list):
        return {}
    quality = {}
    for row in rows:
        name = str(row.get('file', ''))
        station = 'amitie' if name.startswith('obs_amitie') else 'anse' if name.startswith('obs_anse') else None
        if station is None:
            continue
        total = quality.setdefault(station, {'files': 0, 'rows': 0, 'valid_ghi_rows': 0, 'first': None, 'last': None})
        total['files'] += 1
        total['rows'] += int(row.get('rows') or 0)
        total['valid_ghi_rows'] += int(row.get('valid_ghi_rows') or 0)
        total['first'] = min(filter(None, [total['first'], row.get('first')]), default=None)
        total['last'] = max(filter(None, [total['last'], row.get('last')]), default=None)
    for total in quality.values():
        total['valid_ghi_fraction'] = round(total['valid_ghi_rows'] / total['rows'], 4) if total['rows'] else None
    return quality


def _sources_and_data(b, root, spec, fengyun=None):
    status = (spec or {}).get('data_status') or {}
    quality = _station_quality(root)
    b.entity('source:amitie-station', 'data_source', 'Amitié 站观测', 'Amitié station observations', 'observation-quality',
             {'role': 'ground observations of irradiance for the Praslin area', **STATION, 'quality': quality.get('amitie'),
              'status': status.get('Amitie_2026_Sep'), 'status_source': 'spec'})
    b.entity('source:anse-boileau-station', 'data_source', 'Anse Boileau 站观测', 'Anse Boileau station observations', 'observation-quality',
             {'role': 'method-development observations from Mahe', 'quality': quality.get('anse'), 'status': status.get('Anse_Boileau_2025_Jan_Jul'),
              'status_source': 'spec'})
    b.entity('source:gfs-open-meteo', 'data_source', 'GFS 预报（Open-Meteo）', 'GFS forecast via Open-Meteo', 'runtime-code',
             {'role': 'weather forecast', 'availability_assumption': 'GFS init+6h; assumed, not receipt logs'})
    b.entity('source:iodc-open-meteo', 'data_source', 'EUMETSAT IODC 卫星（Open-Meteo）', 'EUMETSAT IODC satellite via Open-Meteo', 'runtime-code',
             {'role': 'satellite irradiance', 'availability_assumption': 'satellite interval end+2h; assumed, not receipt logs'})
    b.entity('source:fengyun-fy4b-agri-ssr', 'data_source', '风云四号B AGRI SSR', 'FY-4B AGRI L2 SSR (Fengyun)', 'upgrade-tasks',
             {'role': 'candidate satellite irradiance source', 'status': 'pending: no sample has been verified or used by any plan',
              'requested_sample': 'FY-4B AGRI L2 SSR, 4 km nominal, 4 July 2026 06:00-07:00 UTC', 'status_spec': status.get('Fengyun_SSR')})
    _fengyun_registry(b, fengyun)
    for entity in ('source:amitie-station', 'source:anse-boileau-station'):
        b.relation(entity, 'observes', 'facility:praslin-reference', 'spec', 'status', {'note': 'regional station, not the facility sensors'})
    freeze = _json(root / 'input_freeze.json') or {}
    if freeze.get('model_sha256'):
        b.entity('model:forecast-models', 'model_version', '冻结的预测模型', 'Frozen forecast models', 'input-freeze',
                 {'sha256': freeze['model_sha256'], 'models_retrained': freeze.get('models_retrained'), 'protocol_sha256': freeze.get('protocol_sha256'),
                  'observation_sha256': freeze.get('observation_sha256')})
    cases = _json(root / 'fengyun_cases.json') or []
    if cases:
        b.source('fengyun-cases', 'research_data', 'Experimental Fengyun case windows', 'research/energy-model/fengyun_cases.json', sha256=_digest(root / 'fengyun_cases.json'),
                 scope='Outside the original six-case evaluation', available=(root / 'fengyun_cases.json').is_file())
    for case in cases:
        if isinstance(case, dict) and case.get('name'):
            end = _window_end(case.get('start'), case.get('hours'))
            b.entity(f'interval:{case["name"]}', 'observation_interval', f'实验观测窗口 {case["name"]}', f'Experimental window {case["name"]}', 'fengyun-cases',
                     {'start': case.get('start'), 'hours': case.get('hours'), 'selection': case.get('selection'), 'experimental': case.get('experimental')}, valid_from=case.get('start'), valid_to=end)
            b.relation(f'interval:{case["name"]}', 'observed_by', 'source:amitie-station', 'fengyun-cases', 'observation', valid_from=case.get('start'), valid_to=end)
    coverage = {}
    for row in (_json(root / 'coverage.json') or []):
        if isinstance(row, dict):
            coverage.setdefault(row.get('start'), {})[row.get('hours')] = row.get('missing_ghi_bins')
    for case in freeze.get('cases') or []:
        if isinstance(case, dict) and case.get('name'):
            entity_id = f'interval:{case["name"]}'
            end = _window_end(case.get('start'), case.get('hours'))
            b.entity(entity_id, 'observation_interval', f'观测窗口 {case["name"]}', f'Observation window {case["name"]}', 'input-freeze',
                     {'start': case.get('start'), 'hours': case.get('hours'), 'selection': case.get('selection'),
                      'missing_ghi_bins_by_window_hours': coverage.get(case.get('start')), 'also_from': ['coverage']}, valid_from=case.get('start'), valid_to=end)
            b.relation(entity_id, 'observed_by', 'source:amitie-station', 'input-freeze', 'observation', valid_from=case.get('start'), valid_to=end)


def _fengyun_registry(b, summary):
    """Samples of the verified Fengyun registry and the pixel they share; nothing is added when there is no trusted registry."""
    if not summary:
        return
    b.source('fengyun-registry', 'research_data', 'Fengyun forecast registry (ingest of the research package)', 'processed/forecast_registry.json (external data root)',
             version=summary.get('processor_version'), sha256=summary.get('registry_sha256'), scope='Samples of FY-4B AGRI L2 SSR at the nominal pixel nearest the Amitie station; availability is assumed, not a receipt log')
    fengyun = b.entities['source:fengyun-fy4b-agri-ssr']['attributes']
    fengyun['registry'] = {'registry_sha256': summary.get('registry_sha256'), 'samples': len(summary['samples']), 'processor_version': summary.get('processor_version')}
    fengyun['status'] = 'samples ingested and checked against their recorded hashes; positioning and integration are pending verification by the project owner'
    pixel = summary['pixel']
    b.entity('pixel:fy4b-amitie', 'satellite_pixel', '风云最近标称像元', 'Fengyun nearest nominal pixel', 'fengyun-registry',
             {'row_zero_based': pixel.get('row_zero_based'), 'column_zero_based': pixel.get('column_zero_based'), 'latitude': pixel.get('latitude'), 'longitude': pixel.get('longitude'),
              'station_distance_km': pixel.get('station_distance_km'), 'lut_sha256': (summary.get('lut') or {}).get('sha256'),
              'note': 'Nominal navigation grid; the exact acquisition time of this pixel is not available'})
    b.relation('pixel:fy4b-amitie', 'nearest_to', 'source:amitie-station', 'fengyun-registry', 'status', {'distance_km': pixel.get('station_distance_km')})
    b.relation('source:fengyun-fy4b-agri-ssr', 'covers', 'pixel:fy4b-amitie', 'fengyun-registry', 'status')
    for sample in summary['samples'][:50]:
        digest = str(sample.get('sha256') or '')[:12]
        if not digest:
            continue
        entity_id = f'satellite_sample:{digest}'
        b.entity(entity_id, 'satellite_sample', '风云样本', 'Fengyun sample', 'fengyun-registry',
                 {key: sample.get(key) for key in ('filename', 'sha256', 'observation_start_utc', 'observation_end_utc', 'created_utc', 'available_time_assumed', 'ssi_w_m2', 'dqf', 'quality_status')},
                 valid_from=sample.get('observation_start_utc'), valid_to=sample.get('observation_end_utc'))
        b.relation(entity_id, 'observed_at', 'pixel:fy4b-amitie', 'fengyun-registry', 'observation', valid_from=sample.get('observation_start_utc'), valid_to=sample.get('observation_end_utc'))


def _indicators(b):
    b.entity('indicator:critical-reserve', 'indicator', '关键负荷备用时长', 'Critical-load reserve', 'runtime-code',
             {'formula': '(minimum SOC - physical SOC floor) x battery capacity x discharge efficiency / critical load',
              'unit': 'h', 'inputs': ['battery.physical_soc_min', 'battery.nominal_energy_kwh', 'battery.discharge_efficiency', 'fixed_load.critical_kw'],
              'origin': 'runtime.py, field critical_reserve_hours_at_min_soc',
              'note': 'Energy adequacy only; not a proof of island-grid stability'})
    for target in ('equipment:battery', 'equipment:critical-load'):
        if target in b.entities:
            b.relation('indicator:critical-reserve', 'depends_on', target, 'runtime-code', 'general_rule')
    b.entity('indicator:objective-cost', 'indicator', '48 小时成本', '48-hour cost', 'spec',
             {'definition': 'fuel plus battery-discharge wear cost (objective order in the specification)', 'unit': 'USD'})
    for target in ('equipment:diesel-1', 'equipment:battery'):
        if target in b.entities:
            b.relation('indicator:objective-cost', 'depends_on', target, 'spec', 'general_rule')


def _review_rules(b):
    members = {key: value for key, value in ITEMS.items()}
    members.update({key: ('site', *value) for key, value in SITE_ITEMS.items()})
    for key, value in members.items():
        layer, title, why, criterion = value[:4]
        source = 'readiness-rules' if layer == 'site' else 'review-rules'
        b.entity(f'rule:review.{key}', 'review_rule', title[0], title[1], source,
                 {'item': key, 'layer': layer, 'why': {'zh': why[0], 'en': why[1]}, 'criterion': {'zh': criterion[0], 'en': criterion[1]},
                  'thresholds': TOLERANCES.get(key, {}), 'mode': 'operator' if layer == 'site' else 'automatic'})
        for target in RULE_LINKS.get(key, []):
            if target in b.entities:
                b.relation(f'rule:review.{key}', 'checks', target, 'knowledge-mapping', 'general_rule', {'interpretation': True})
