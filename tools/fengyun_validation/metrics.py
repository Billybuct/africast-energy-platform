"""Error statistics that do not flatter the candidate.

Three ideas matter here:

* comparisons are **paired**: for a given origin and lead the candidate and the baseline are scored
  against the same reference value, so a day that is easy for one method is easy for all of them;
* the interval of a paired difference comes from a **block bootstrap over whole days**, because the
  hours of one day are not independent samples and a naive interval would be far too narrow;
* fallback origins, where the candidate silently became the baseline, are excluded from the primary
  test and kept in as an exactly-zero difference in the sensitivity analysis. They are reported,
  never counted as wins.
"""
import numpy as np
import pandas as pd

CANDIDATE = 'fengyun_blend'
BASELINES = ('nwp_corrected', 'nwp_raw', 'smart_persistence')


def window_leads(window):
    """Expand a lead window such as [1, 6] into the leads it contains."""
    first, last = int(window[0]), int(window[1])
    if first < 1 or last > 48 or last < first:
        raise ValueError('a lead window must lie inside 1..48 and be ordered')
    return list(range(first, last + 1))


def apply_coverage(table, rule):
    """Keep only origins whose windows are populated enough to be compared fairly."""
    short = window_leads(rule['windows']['short_leads'])
    long_window = window_leads(rule['windows']['long_leads'])
    short_counts = table[table['lead'].isin(short)].groupby('origin_utc').size()
    long_counts = table[table['lead'].isin(long_window)].groupby('origin_utc').size()
    keep = set(short_counts[short_counts >= rule['windows']['minimum_lead_coverage_short']].index)
    keep &= set(long_counts[long_counts >= rule['windows']['minimum_lead_coverage_long']].index)
    kept = table[table['origin_utc'].isin(keep)].reset_index(drop=True)
    return kept, int(table['origin_utc'].nunique() - kept['origin_utc'].nunique())


def apply_reference_floor(table, minimum):
    """Drop pairs whose reference value is too small to be informative (night, for example)."""
    keep = table[table['truth'] >= float(minimum)]
    return keep.reset_index(drop=True), int(len(table) - len(keep))


def build_table(origins, metric):
    """One row per origin, lead and metric value, with a signed error for every method."""
    if metric not in ('radiation_w_m2', 'pv_power_kw'):
        raise ValueError('metric must be radiation_w_m2 or pv_power_kw')
    rows = []
    for record in origins:
        for lead in sorted(record['leads']):
            cell = record['leads'][lead]
            truth = cell['truth'][metric]
            if truth is None or not np.isfinite(truth):
                continue
            row = {'day': record['day'], 'origin_utc': record['origin_utc'], 'lead': int(lead),
                   'candidate_used': bool(record['candidate_used']),
                   'fallback_reason': record['fallback_reason'], 'truth': float(truth)}
            complete = True
            for method, values in cell['methods'].items():
                predicted = values[metric]
                if predicted is None or not np.isfinite(predicted):
                    row[method] = np.nan
                    complete = False
                else:
                    row[method] = float(predicted) - float(truth)
            row['complete'] = complete
            rows.append(row)
    table = pd.DataFrame(rows)
    if table.empty:
        table = pd.DataFrame(columns=['day', 'origin_utc', 'lead', 'candidate_used', 'fallback_reason', 'truth',
                                      'complete', *BASELINES, CANDIDATE])
    return table.sort_values(['day', 'origin_utc', 'lead']).reset_index(drop=True)


def per_lead_mae(table, methods, leads):
    """Mean absolute error per lead and method over every usable row."""
    methods = list(methods)
    leads = list(leads)
    records = []
    for lead in leads:
        subset = table[table['lead'] == lead]
        entry = {'lead': int(lead), 'pairs': int(subset[methods].notna().all(axis=1).sum())}
        for method in methods:
            values = subset[method].abs().dropna()
            entry[method] = float(values.mean()) if len(values) else float('nan')
        records.append(entry)
    return pd.DataFrame(records)


def window_mae(table, method, leads, include_fallbacks=True):
    subset = table[table['lead'].isin(leads)]
    if not include_fallbacks:
        subset = subset[subset['candidate_used']]
    values = subset[method].abs().dropna()
    return float(values.mean()) if len(values) else float('nan')


def independent_days(table, leads, candidate_used_only=False):
    subset = table[table['lead'].isin(leads)]
    if candidate_used_only:
        subset = subset[subset['candidate_used']]
    return int(subset['day'].nunique())


def block_bootstrap_difference(table, candidate, baseline, leads, resamples, seed, confidence_level,
                               include_fallbacks=False):
    """Paired difference of mean absolute error, with a percentile interval from resampled days.

    Returns a dict with the point estimates, the interval, the number of pairs and the number of
    independent days. ``difference`` = MAE(candidate) - MAE(baseline); negative means the candidate
    is better.
    """
    subset = table[table['lead'].isin(leads) & table[candidate].notna() & table[baseline].notna()]
    if not include_fallbacks:
        subset = subset[subset['candidate_used']]
    if subset.empty:
        return {'pairs': 0, 'days': 0, 'mae_candidate': float('nan'), 'mae_baseline': float('nan'),
                'difference': float('nan'), 'interval': [float('nan'), float('nan')], 'skill_score': float('nan'),
                'resamples': int(resamples), 'seed': int(seed), 'include_fallbacks': bool(include_fallbacks)}
    candidate_abs = subset[candidate].abs().to_numpy(dtype=float)
    baseline_abs = subset[baseline].abs().to_numpy(dtype=float)
    days = subset['day'].to_numpy()
    codes, uniques = pd.factorize(days, sort=True)
    count = len(uniques)
    candidate_sum = np.bincount(codes, weights=candidate_abs, minlength=count)
    baseline_sum = np.bincount(codes, weights=baseline_abs, minlength=count)
    weights = np.bincount(codes, minlength=count).astype(float)
    mae_candidate = float(candidate_sum.sum() / weights.sum())
    mae_baseline = float(baseline_sum.sum() / weights.sum())
    rng = np.random.default_rng(int(seed))
    draws = rng.integers(0, count, size=(int(resamples), count))
    totals = weights[draws].sum(axis=1)
    statistics = candidate_sum[draws].sum(axis=1) / totals - baseline_sum[draws].sum(axis=1) / totals
    alpha = (1.0 - float(confidence_level)) / 2.0
    low, high = np.percentile(statistics, [alpha * 100.0, (1.0 - alpha) * 100.0])
    difference = mae_candidate - mae_baseline
    return {'pairs': int(len(subset)), 'days': int(count), 'mae_candidate': mae_candidate,
            'mae_baseline': mae_baseline, 'difference': difference,
            'interval': [float(low), float(high)],
            'skill_score': float(1.0 - mae_candidate / mae_baseline) if mae_baseline > 0 else float('nan'),
            'mean_difference': float(np.mean(candidate_abs - baseline_abs)),
            'resamples': int(resamples), 'seed': int(seed), 'include_fallbacks': bool(include_fallbacks),
            'confidence_level': float(confidence_level)}


def daily_differences(table, candidate, baseline, leads, include_fallbacks=False):
    """Per-day paired difference, for the plot and for eyeballing the spread."""
    subset = table[table['lead'].isin(leads) & table[candidate].notna() & table[baseline].notna()]
    if not include_fallbacks:
        subset = subset[subset['candidate_used']]
    if subset.empty:
        return pd.DataFrame(columns=['day', 'difference'])
    grouped = subset.groupby('day', sort=True)
    records = []
    for day, group in grouped:
        records.append({'day': day,
                        'difference': float(group[candidate].abs().mean() - group[baseline].abs().mean()),
                        'pairs': int(len(group))})
    return pd.DataFrame(records)
