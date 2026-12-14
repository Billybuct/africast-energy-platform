"""One validation run: origins, per-origin forecasts, statistics and the verdict.

The pipeline is deliberately dull. For every origin it asks the frozen runtime what was visible, it
slices the registry itself, it runs the four methods, it looks up the observed reference, and it
writes one record. All statistics are computed afterwards from those records, so the same records
produce the same numbers and a rerun is byte-identical.
"""
import numpy as np
import pandas as pd

from . import forecasts, metrics, paths, protocol, registry, sources, verdict

METHODS = forecasts.METHODS
BASELINES = forecasts.BASELINES
CANDIDATE = forecasts.CANDIDATE
METRICS = ('pv_power_kw', 'radiation_w_m2')


def select_origins(case, rule, stride_hours=None, day_limit=None):
    """Daytime origins on a fixed stride inside the evaluation window."""
    stride = int(stride_hours or rule['origins']['stride_hours'])
    clear_minimum = rule['origins']['daytime_clear_sky_minimum_w_m2']
    moments = pd.date_range(case.eval_start, case.eval_end, freq=f'{stride}h')
    selected = []
    days = {}
    for moment in moments:
        if moment not in case.obs.index:
            continue
        clear = float(case.obs.at[moment, 'clear'])
        if not np.isfinite(clear) or clear < clear_minimum:
            continue
        if rule['origins']['require_truth_at_origin'] and not np.isfinite(float(case.obs.at[moment, 'ghi'])):
            continue
        if day_limit is not None:
            key = moment.date().isoformat()
            if key not in days:
                if len(days) >= int(day_limit):
                    continue
                days[key] = True
        selected.append(moment)
    return selected


def _classify(error):
    message = str(error)
    if not message:
        return 'unusable origin'
    return message.split(' (')[0][:160]


def one_origin(case, origin):
    """Forecast, reference and provenance for one origin."""
    if case.registry is not None:
        subset, audit = registry.slice_for_origin(case.registry, origin)
    else:
        subset, audit = None, {'samples_total': 0, 'eligible': 0, 'reason': 'no registry supplied'}
    baseline = forecasts.baseline_radiation(case.obs, case.nwp, case.sat, origin, case.corrector)
    radiation = dict(baseline['radiation'])
    candidate, trace = forecasts.candidate_radiation(radiation['nwp_corrected'], baseline['clear'], origin, subset)
    registry.check_trace(trace, origin)
    radiation[CANDIDATE] = candidate
    temperature = baseline['matrix'][:, 18]
    wind = baseline['matrix'][:, 19]
    forecast_power = {}
    for method, values in radiation.items():
        _, hourly = forecasts.hourly_power(values, origin, temperature, wind)
        forecast_power[method] = hourly
    truth_ghi, truth_temperature, truth_wind = sources.truth_series(case.obs, origin)
    _, truth_power = forecasts.hourly_power(truth_ghi, origin, truth_temperature, truth_wind)
    leads = {}
    for lead in range(1, 49):
        index = lead - 1
        leads[lead] = {
            'truth': {'radiation_w_m2': float(truth_ghi[index]) if np.isfinite(truth_ghi[index]) else None,
                      'pv_power_kw': float(truth_power[index]) if np.isfinite(truth_power[index]) else None},
            'methods': {method: {'radiation_w_m2': float(radiation[method][index]),
                                 'pv_power_kw': float(forecast_power[method][index])
                                 if np.isfinite(forecast_power[method][index]) else None}
                        for method in radiation},
        }
    weights = [entry['weight'] for entry in trace['hourly']]
    return {'origin_utc': origin.isoformat(), 'day': origin.date().isoformat(),
            'candidate_used': bool(trace['used']),
            'fallback_reason': None if trace['used'] else (trace.get('fallback_reason') or 'unknown'),
            'recipe_version': trace.get('recipe_version'), 'registry_audit': audit,
            'used_samples': len(trace.get('used_samples') or []),
            'weights': weights, 'nwp_init_time': pd.Timestamp(baseline['nwp_init_time']).isoformat(),
            'filled_hours': baseline['filled_hours'], 'leads': leads}


def _paired_block(table, rule, leads, baseline, include_fallbacks):
    return metrics.block_bootstrap_difference(
        table, CANDIDATE, baseline, leads, resamples=rule['bootstrap']['resamples'],
        seed=rule['bootstrap']['seed'], confidence_level=rule['primary']['confidence_level'],
        include_fallbacks=include_fallbacks)


def statistics(records, rule):
    """Every table and interval the report needs, from the finished records."""
    short = metrics.window_leads(rule['windows']['short_leads'])
    long_window = metrics.window_leads(rule['windows']['long_leads'])
    tables, per_lead, paired, window_mae, daily = {}, {}, {}, {}, {}
    dropped, excluded = {}, {}
    for metric in METRICS:
        full = metrics.build_table(records, metric)
        covered, dropped[metric] = metrics.apply_coverage(full, rule)
        table, excluded[metric] = metrics.apply_reference_floor(covered, rule['windows']['minimum_reference'][metric])
        tables[metric] = table
        per_lead[metric] = metrics.per_lead_mae(table, METHODS, range(1, 49))
        window_mae[metric] = {}
        for name, leads in (('short', short), ('long', long_window)):
            window_mae[metric][name] = {
                method: metrics.window_mae(table, method, leads) for method in METHODS}
        paired[metric] = {}
        for baseline in BASELINES:
            paired[metric][baseline] = {
                'short_primary': _paired_block(table, rule, short, baseline, include_fallbacks=False),
                'short_including_fallbacks': _paired_block(table, rule, short, baseline, include_fallbacks=True),
                'long_primary': _paired_block(table, rule, long_window, baseline, include_fallbacks=False),
                'long_including_fallbacks': _paired_block(table, rule, long_window, baseline, include_fallbacks=True),
            }
        daily[metric] = metrics.daily_differences(table, CANDIDATE, rule['primary']['baseline'], short,
                                                  include_fallbacks=False)
    return {'tables': tables, 'per_lead': per_lead, 'paired': paired, 'window_mae': window_mae, 'daily': daily,
            'dropped_origins_for_coverage': dropped, 'excluded_below_reference': excluded}


def _fallback_counts(records):
    counts = {}
    for record in records:
        if record['candidate_used']:
            continue
        reason = record['fallback_reason'] or 'unknown'
        counts[reason] = counts.get(reason, 0) + 1
    return counts


def run(case, rule, stride_hours=None, day_limit=None, progress=None):
    """Run the whole validation and return ``{"result": ..., "tables": ...}``."""
    origins = select_origins(case, rule, stride_hours=stride_hours, day_limit=day_limit)
    records, skipped = [], {}
    for index, origin in enumerate(origins):
        try:
            records.append(one_origin(case, origin))
        except registry.CausalityError:
            raise
        except (ValueError, KeyError, TypeError, IndexError) as error:
            reason = _classify(error)
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        if progress is not None and (index + 1) % 25 == 0:
            progress(f'{index + 1}/{len(origins)} origins')
    if not records:
        raise RuntimeError('no origin could be evaluated; the data window and the weather archive do not overlap')

    stats = statistics(records, rule)
    short = metrics.window_leads(rule['windows']['short_leads'])
    long_window = metrics.window_leads(rule['windows']['long_leads'])
    table = stats['tables'][rule['primary']['metric']]
    origins_with_candidate = sum(1 for record in records if record['candidate_used'])
    evidence = {
        'independent_days': metrics.independent_days(table, short, candidate_used_only=True),
        'origins_with_candidate': origins_with_candidate,
        'primary': stats['paired'][rule['primary']['metric']][rule['primary']['baseline']]['short_primary'],
        'secondary': stats['paired'][rule['secondary']['metric']][rule['secondary']['baseline']]['long_primary'],
    }
    decision = verdict.evaluate(rule, evidence)
    training = protocol.overlap(case.eval_start, case.eval_end)
    weights = [record['weights'][0] for record in records if record['candidate_used']]
    visible = sum(int(record['registry_audit'].get('eligible') or 0) for record in records)
    used = sum(int(record['used_samples']) for record in records)
    notes = list(case.notes)
    if skipped:
        share = sum(skipped.values()) / max(len(origins), 1)
        notes.append(f'{sum(skipped.values())} of {len(origins)} selected origins could not be evaluated '
                     f'({share:.0%}); the reasons are listed under data.skipped_origins.')
    if training['warning']:
        notes.append('MODEL PROTOCOL: ' + training['warning'])
    elif training.get('note'):
        notes.append('MODEL PROTOCOL: ' + training['note'])
    if origins_with_candidate == 0:
        notes.append('The candidate never used a satellite sample in this run, so nothing here says anything about the '
                     'blend; only the baselines were exercised.')
    if records and origins_with_candidate and len(records) - origins_with_candidate > 0.5 * len(records):
        notes.append('More than half of the origins fell back to the baseline; the comparison rests on the remainder.')

    result = {
        'schema': 'africast.fengyun-validation.result.v1',
        'tool': {'name': 'fengyun_validation', 'code_digest': paths.tool_digest(),
                 'recipe_version': records[0]['recipe_version']},
        'run': {
            'mode': case.mode, 'case': case.name, 'synthetic': bool(case.synthetic),
            'evaluation_window': {'start': case.eval_start.isoformat(), 'end': case.eval_end.isoformat()},
            'origin_stride_hours': int(stride_hours or rule['origins']['stride_hours']),
            'origins_selected': len(origins), 'origins_evaluated': len(records),
        },
        'inputs': case.input_hashes(),
        'decision_rule': {key: rule[key] for key in
                          ('rule_sha256', 'rule_content_sha256', 'registered_on', 'status', 'statement_en',
                           'amendment_history',
                           'minimum_independent_days', 'minimum_origins_with_candidate',
                           'minimum_pairs_short_window', 'minimum_pairs_long_window', 'bootstrap',
                           'primary', 'secondary', 'windows', 'origins', 'fallback_handling', 'verdicts', 'notes_en')},
        'data': {
            'origins_evaluated': len(records),
            'origins_with_candidate': origins_with_candidate,
            'origins_with_fallback': len(records) - origins_with_candidate,
            'fallback_reasons': _fallback_counts(records),
            'skipped_origins': skipped,
            'independent_days_short_window': metrics.independent_days(table, short),
            'independent_days_long_window': metrics.independent_days(table, long_window),
            'independent_days_with_candidate': evidence['independent_days'],
            'origins_dropped_for_coverage': stats['dropped_origins_for_coverage'],
            'pairs_excluded_below_reference': stats['excluded_below_reference'],
            'minimum_reference': rule['windows']['minimum_reference'],
            'samples_visible_per_origin_mean': (visible / origins_with_candidate) if origins_with_candidate else 0.0,
            'samples_used_per_origin_mean': (used / origins_with_candidate) if origins_with_candidate else 0.0,
            'mean_weight_lead_1': float(np.mean(weights)) if weights else 0.0,
            'filled_hours': {key: int(sum(record['filled_hours'][key] for record in records))
                             for key in BASELINES},
        },
        'metrics': {
            metric: {
                'units': 'kW' if metric == 'pv_power_kw' else 'W/m2',
                'per_lead': stats['per_lead'][metric].to_dict(orient='records'),
                'windows': stats['window_mae'][metric],
                'paired': stats['paired'][metric],
            } for metric in METRICS
        },
        'protocol_overlap': training,
        'verdict': decision,
        'headline': verdict.headline(decision['verdict']),
        'evidence': evidence,
        'notes': notes,
    }
    tables = {'result': result, **stats,
              'per_origin': per_origin_frame(records, rule)}
    return tables


def per_origin_frame(records, rule=None):
    """One row per origin: what happened and how each method scored in both windows.

    The same reference floors as in the statistics are applied, so the two views cannot disagree.
    """
    floors = (rule or {'windows': {'minimum_reference': {'pv_power_kw': 0.0, 'radiation_w_m2': 0.0}}})[
        'windows']['minimum_reference']
    rows = []
    for record in records:
        row = {'origin_utc': record['origin_utc'], 'day': record['day'],
               'candidate_used': record['candidate_used'], 'fallback_reason': record['fallback_reason'],
               'eligible_samples': record['registry_audit'].get('eligible', 0),
               'weight_lead_1': record['weights'][0], 'nwp_init_time': record['nwp_init_time'],
               'leads_with_reference': sum(1 for cell in record['leads'].values()
                                           if cell['truth']['radiation_w_m2'] is not None),
               'leads_above_reference_floor': sum(1 for cell in record['leads'].values()
                                                  if cell['truth']['radiation_w_m2'] is not None
                                                  and cell['truth']['radiation_w_m2'] >= floors['radiation_w_m2'])}
        for method in METHODS:
            short_pv, long_pv = [], []
            short_rad, long_rad = [], []
            for lead, cell in record['leads'].items():
                truth_pv = cell['truth']['pv_power_kw']
                truth_rad = cell['truth']['radiation_w_m2']
                predicted_pv = cell['methods'][method]['pv_power_kw']
                predicted_rad = cell['methods'][method]['radiation_w_m2']
                if truth_pv is not None and predicted_pv is not None and truth_pv >= floors['pv_power_kw']:
                    error = abs(predicted_pv - truth_pv)
                    long_pv.append(error)
                    if lead <= 6:
                        short_pv.append(error)
                if truth_rad is not None and predicted_rad is not None and truth_rad >= floors['radiation_w_m2']:
                    error = abs(predicted_rad - truth_rad)
                    long_rad.append(error)
                    if lead <= 6:
                        short_rad.append(error)
            row[f'{method}_mae_pv_1_6'] = float(np.mean(short_pv)) if short_pv else None
            row[f'{method}_mae_pv_1_48'] = float(np.mean(long_pv)) if long_pv else None
            row[f'{method}_mae_ghi_1_6'] = float(np.mean(short_rad)) if short_rad else None
            row[f'{method}_mae_ghi_1_48'] = float(np.mean(long_rad)) if long_rad else None
        rows.append(row)
    return pd.DataFrame(rows)
