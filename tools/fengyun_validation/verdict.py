"""The pre-registered decision rule, applied to a set of statistics.

The rule is loaded from the config file and is not adjustable at the command line. This module turns
statistics into exactly one of three words: ``supported``, ``not_supported`` or
``insufficient_evidence``. It cannot return ``supported`` when any evidence requirement fails: that
order is enforced by the code below, not by a convention.
"""
INSUFFICIENT = 'insufficient_evidence'
NOT_SUPPORTED = 'not_supported'
SUPPORTED = 'supported'


def _check(name, passed, detail):
    return {'name': name, 'passed': bool(passed), 'detail': detail}


def evidence_checks(rule, evidence):
    primary = evidence['primary']
    secondary = evidence['secondary']
    days = int(evidence['independent_days'])
    checks = [
        _check('independent_days', days >= rule['minimum_independent_days'],
               f"{days} independent day(s) with a usable reference value; the rule requires "
               f"{rule['minimum_independent_days']}"),
        _check('origin_count', int(evidence['origins_with_candidate']) >= rule['minimum_origins_with_candidate'],
               f"{evidence['origins_with_candidate']} origin(s) where the candidate actually used samples; the rule "
               f"requires {rule['minimum_origins_with_candidate']}"),
        _check('primary_pairs', int(primary['pairs']) >= rule['minimum_pairs_short_window'],
               f"{primary['pairs']} paired observation(s) in leads "
               f"{rule['primary']['window_lead_hours'][0]}-{rule['primary']['window_lead_hours'][1]}; the rule requires "
               f"{rule['minimum_pairs_short_window']}"),
        _check('secondary_pairs', int(secondary['pairs']) >= rule['minimum_pairs_long_window'],
               f"{secondary['pairs']} paired observation(s) in leads "
               f"{rule['secondary']['window_lead_hours'][0]}-{rule['secondary']['window_lead_hours'][1]}; the rule requires "
               f"{rule['minimum_pairs_long_window']}"),
    ]
    return checks


def evaluate(rule, evidence):
    """Apply the rule; returns the verdict, every check and the reasons in plain English."""
    checks = evidence_checks(rule, evidence)
    failed = [check for check in checks if not check['passed']]
    if failed:
        return {'verdict': INSUFFICIENT, 'checks': checks,
                'reasons': [f"evidence requirement '{check['name']}' not met: {check['detail']}" for check in failed]}

    primary = evidence['primary']
    secondary = evidence['secondary']
    low, high = primary['interval']
    primary_passed = bool(high < 0.0) if rule['primary']['require_interval_below_zero'] else bool(primary['difference'] < 0)
    checks.append(_check('primary_interval_below_zero', primary_passed,
                         f"paired MAE difference in leads {rule['primary']['window_lead_hours'][0]}-"
                         f"{rule['primary']['window_lead_hours'][1]} against {rule['primary']['baseline']} is "
                         f"{primary['difference']:.4g} {rule['primary']['metric']}, "
                         f"{int(rule['primary']['confidence_level'] * 100)} % interval [{low:.4g}, {high:.4g}]; "
                         f"the interval must lie entirely below zero"))
    tolerance = rule['secondary']['tolerance_kw']
    secondary_passed = bool(secondary['difference'] <= tolerance) if rule['secondary']['must_not_worsen'] else True
    checks.append(_check('secondary_window_not_worse', secondary_passed,
                         f"paired MAE difference in leads {rule['secondary']['window_lead_hours'][0]}-"
                         f"{rule['secondary']['window_lead_hours'][1]} is {secondary['difference']:.4g} "
                         f"{rule['secondary']['metric']} (allowed at most {tolerance:.4g}); interval "
                         f"[{secondary['interval'][0]:.4g}, {secondary['interval'][1]:.4g}]"))
    reasons = []
    if not primary_passed:
        reasons.append('the paired short-window interval is not entirely below zero, so the candidate has not shown '
                       'an improvement over the locally corrected baseline')
    if not secondary_passed:
        reasons.append('the 48-hour window gets worse with the candidate, which the rule does not allow')
    verdict = SUPPORTED if (primary_passed and secondary_passed) else NOT_SUPPORTED
    if verdict == NOT_SUPPORTED:
        reasons.append('enough evidence was available, therefore the answer is a negative one rather than an open one')
    return {'verdict': verdict, 'checks': checks, 'reasons': reasons}


def headline(verdict):
    return {'supported': 'the short-term blend is supported by this data',
            'not_supported': 'the short-term blend is not supported by this data',
            'insufficient_evidence': 'there is not enough evidence for either answer'}[verdict]
