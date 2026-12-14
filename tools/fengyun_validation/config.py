"""Loading and checking the pre-registered decision rule.

The rule file is written once, hashed, and then used unchanged by every run. The loader refuses
anything it does not understand, so that a typo cannot silently change the test that decides the
verdict.
"""
import hashlib
import json
from pathlib import Path

SCHEMA = 'africast.fengyun-validation.decision-rule.v1'

_DEFAULTS = {
    'primary': {'metric': 'pv_power_kw', 'window_lead_hours': [1, 6], 'baseline': 'nwp_corrected',
                'test': 'paired_block_bootstrap_mean_absolute_error_difference',
                'confidence_level': 0.95, 'require_interval_below_zero': True},
    'secondary': {'metric': 'pv_power_kw', 'window_lead_hours': [1, 48], 'baseline': 'nwp_corrected',
                  'must_not_worsen': True, 'tolerance_kw': 0.0},
    'bootstrap': {'block': 'day', 'resamples': 2000, 'seed': 20261104, 'interval': 'percentile'},
}

METRICS = ('pv_power_kw', 'radiation_w_m2')
BASELINES = ('nwp_corrected', 'nwp_raw', 'smart_persistence')


class ConfigError(ValueError):
    """Raised when the rule file is missing a field, has a wrong type or an unsupported value."""


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _window(value, name):
    if not isinstance(value, (list, tuple)) or len(value) != 2 or not all(isinstance(v, int) for v in value):
        raise ConfigError(f'{name} must be a two-element integer list')
    first, last = int(value[0]), int(value[1])
    if not 1 <= first <= last <= 48:
        raise ConfigError(f'{name} must lie inside 1..48 and be ordered')
    return [first, last]


def _number(payload, name, low, high, integer=False):
    value = payload.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f'{name} must be a number')
    if integer and not isinstance(value, int):
        raise ConfigError(f'{name} must be a whole number')
    if not low <= value <= high:
        raise ConfigError(f'{name} must lie in [{low}, {high}]')
    return int(value) if integer else float(value)


def _section(payload, name):
    section = payload.get(name)
    if not isinstance(section, dict):
        raise ConfigError(f'{name} section is required')
    return section


def validate(payload):
    """Check the rule and return it with every field resolved (defaults applied)."""
    if not isinstance(payload, dict):
        raise ConfigError('the decision rule must be a JSON object')
    if payload.get('schema') != SCHEMA:
        raise ConfigError(f'schema must be {SCHEMA}')
    unknown = set(payload) - {'schema', 'registered_on', 'status', 'statement_en', 'amendment_history',
                               'primary', 'secondary', 'bootstrap',
                               'minimum_independent_days', 'minimum_pairs_short_window', 'minimum_pairs_long_window',
                               'minimum_origins_with_candidate', 'origins', 'windows', 'fallback_handling', 'verdicts',
                               'notes_en'}
    if unknown:
        raise ConfigError('unknown fields in the decision rule: ' + ', '.join(sorted(unknown)))

    primary = dict(_DEFAULTS['primary'], **_section(payload, 'primary'))
    secondary = dict(_DEFAULTS['secondary'], **_section(payload, 'secondary'))
    bootstrap = dict(_DEFAULTS['bootstrap'], **_section(payload, 'bootstrap'))

    for section, name in ((primary, 'primary'), (secondary, 'secondary')):
        if section['metric'] not in METRICS:
            raise ConfigError(f'{name}.metric must be one of {METRICS}')
        if section['baseline'] not in BASELINES:
            raise ConfigError(f'{name}.baseline must be one of {BASELINES}')
        section['window_lead_hours'] = _window(section['window_lead_hours'], f'{name}.window_lead_hours')
    if primary['test'] != _DEFAULTS['primary']['test']:
        raise ConfigError('primary.test is the only supported test')
    primary['confidence_level'] = _number(primary, 'confidence_level', 0.5, 0.999)
    if not isinstance(primary['require_interval_below_zero'], bool):
        raise ConfigError('primary.require_interval_below_zero must be true or false')
    if not isinstance(secondary['must_not_worsen'], bool):
        raise ConfigError('secondary.must_not_worsen must be true or false')
    secondary['tolerance_kw'] = _number(secondary, 'tolerance_kw', 0.0, 1000.0)

    if bootstrap['block'] != 'day':
        raise ConfigError('bootstrap.block must be "day": hours of one day are not independent')
    if bootstrap['interval'] != 'percentile':
        raise ConfigError('bootstrap.interval must be "percentile"')
    bootstrap['resamples'] = _number(bootstrap, 'resamples', 200, 200000, integer=True)
    bootstrap['seed'] = _number(bootstrap, 'seed', 0, 2 ** 31 - 1, integer=True)

    origins = dict({'stride_hours': 3, 'daytime_clear_sky_minimum_w_m2': 50.0, 'require_truth_at_origin': True},
                   **_section(payload, 'origins'))
    origins['stride_hours'] = _number(origins, 'stride_hours', 1, 24, integer=True)
    origins['daytime_clear_sky_minimum_w_m2'] = _number(origins, 'daytime_clear_sky_minimum_w_m2', 0.0, 500.0)
    if not isinstance(origins['require_truth_at_origin'], bool):
        raise ConfigError('origins.require_truth_at_origin must be true or false')

    windows = dict({'short_leads': [1, 6], 'long_leads': [1, 48], 'minimum_lead_coverage_short': 6,
                    'minimum_lead_coverage_long': 36,
                    'minimum_reference': {'pv_power_kw': 0.5, 'radiation_w_m2': 10.0}}, **_section(payload, 'windows'))
    windows['short_leads'] = _window(windows['short_leads'], 'windows.short_leads')
    windows['long_leads'] = _window(windows['long_leads'], 'windows.long_leads')
    windows['minimum_lead_coverage_short'] = _number(windows, 'minimum_lead_coverage_short', 1, 48, integer=True)
    windows['minimum_lead_coverage_long'] = _number(windows, 'minimum_lead_coverage_long', 1, 48, integer=True)
    if windows['minimum_lead_coverage_short'] > windows['short_leads'][1] - windows['short_leads'][0] + 1:
        raise ConfigError('windows.minimum_lead_coverage_short exceeds the short window')
    floors = windows['minimum_reference']
    if not isinstance(floors, dict) or set(floors) != set(METRICS):
        raise ConfigError('windows.minimum_reference must give a floor for every metric')
    windows['minimum_reference'] = {metric: _number(floors, metric, 0.0, 1e6) for metric in METRICS}

    fallback = dict({'primary': 'exclude_origins_where_the_candidate_fell_back',
                     'sensitivity': 'include_origins_where_the_candidate_fell_back_as_zero_difference'},
                    **_section(payload, 'fallback_handling'))
    for key, expected in (('primary', 'exclude_origins_where_the_candidate_fell_back'),
                          ('sensitivity', 'include_origins_where_the_candidate_fell_back_as_zero_difference')):
        if fallback[key] != expected:
            raise ConfigError(f'fallback_handling.{key} must be "{expected}"')

    history = payload.get('amendment_history') or []
    if not isinstance(history, list) or not all(isinstance(entry, dict) and entry.get('date') and entry.get('change')
                                                for entry in history):
        raise ConfigError('amendment_history must be a list of {date, change} entries')
    resolved = {
        'schema': SCHEMA,
        'registered_on': payload.get('registered_on'),
        'status': payload.get('status'),
        'statement_en': payload.get('statement_en'),
        'amendment_history': history,
        'notes_en': payload.get('notes_en') or [],
        'verdicts': payload.get('verdicts') or {},
        'primary': primary,
        'secondary': secondary,
        'bootstrap': bootstrap,
        'origins': origins,
        'windows': windows,
        'fallback_handling': fallback,
        'minimum_independent_days': _number(payload, 'minimum_independent_days', 1, 3650, integer=True),
        'minimum_pairs_short_window': _number(payload, 'minimum_pairs_short_window', 1, 10_000_000, integer=True),
        'minimum_pairs_long_window': _number(payload, 'minimum_pairs_long_window', 1, 10_000_000, integer=True),
        'minimum_origins_with_candidate': _number(payload, 'minimum_origins_with_candidate', 1, 10_000_000, integer=True),
    }
    if not resolved['registered_on']:
        raise ConfigError('registered_on (the date the rule was written) is required')
    return resolved


def load(path):
    """Load, validate and hash the rule. The returned dict carries its own SHA256."""
    path = Path(path)
    if not path.exists():
        raise ConfigError(f'decision rule not found: {path}')
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as error:
        raise ConfigError(f'decision rule is not valid JSON: {error}') from error
    resolved = validate(payload)
    resolved['rule_sha256'] = file_digest(path)
    resolved['rule_content_sha256'] = hashlib.sha256(canonical(resolved['primary']) + canonical(resolved['secondary'])
                                                     + canonical(resolved['bootstrap'])).hexdigest()
    resolved['rule_path'] = str(path)
    return resolved
