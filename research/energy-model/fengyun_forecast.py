"""Uncalibrated experimental, causal clear-sky-persistence blend."""
import math

import numpy as np
import pandas as pd
import pvlib

from fengyun_data import LATITUDE, LONGITUDE, aware_time

RECIPE = 'fy-clear-blend-v1'


def clear_sky(times):
    position = pvlib.solarposition.get_solarposition(pd.DatetimeIndex(times), LATITUDE, LONGITUDE)
    return pvlib.clearsky.haurwitz(position.apparent_zenith).ghi.to_numpy()


def blend_irradiance(baseline, target_clear, origin, registry):
    baseline = np.asarray(baseline, dtype=float)
    target_clear = np.asarray(target_clear, dtype=float)
    if baseline.shape != (48,) or target_clear.shape != (48,) or not np.isfinite(baseline).all() or not np.isfinite(target_clear).all():
        raise ValueError('Expected 48 finite hourly values')
    origin = aware_time(origin)
    trace = {'recipe_version': RECIPE, 'experimental': True, 'used': False, 'fallback_reason': None,
             'origin_utc': origin.isoformat(), 'used_samples': [], 'hourly': [],
             'availability_basis': 'product_creation_plus_30_minutes_assumed_not_receipt_log',
             'parameters': {'minimum_samples': 3, 'minimum_span_minutes': 25, 'maximum_age_minutes': 120,
                            'maximum_lead_hours': 6, 'initial_weight': .5, 'lead_decay_hours': 2, 'age_decay_hours': 1}}
    weights = np.zeros(48)
    result = baseline.copy()
    eligible = []
    if registry is None:
        trace['fallback_reason'] = 'missing_registry'
    elif clear_sky([origin])[0] < 50:
        trace['fallback_reason'] = 'night_origin'
    else:
        trace['registry_sha256'] = registry['registry_sha256']
        trace['pixel'] = registry['pixel']
        trace['processor_version'] = registry.get('processor_version')
        trace['lut'] = registry.get('lut')
        distinct = set()
        for sample in registry['samples']:
            try:
                start = aware_time(sample['observation_start_utc'])
                end = aware_time(sample['observation_end_utc'])
                created = aware_time(sample['created_utc'])
                available = aware_time(sample['available_time_assumed'])
                value = float(sample['ssi_w_m2'])
                age = (origin-end).total_seconds()/3600
                valid = (start < end <= created <= available <= origin and 0 <= age <= 2
                         and sample['dqf'] == 3 and sample['quality_status'] == 'good'
                         and math.isfinite(value) and 0 <= value <= 1500 and start not in distinct)
                if not valid:
                    continue
                clear = float(clear_sky([start + (end-start)/2])[0])
                if clear < 50:
                    continue
                distinct.add(start)
                eligible.append((end, value/clear, sample))
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        eligible.sort(key=lambda record: record[0])
        selected = eligible[-3:]
        if len(selected) < 3 or (selected[-1][0]-selected[0][0]).total_seconds() < 25*60:
            trace['fallback_reason'] = 'insufficient_eligible_samples'
        else:
            index = float(np.clip(np.median([record[1] for record in selected]), 0, 1.5))
            age = (origin-selected[-1][0]).total_seconds()/3600
            leads = np.arange(1, 49)
            weights[:6] = .5*np.exp(-leads[:6]/2)*np.exp(-age)
            result = np.clip((1-weights)*baseline + weights*np.clip(index*target_clear, 0, 1500), 0, 1500)
            trace.update(used=True, clear_sky_index=index, latest_age_hours=age,
                         used_samples=[record[2] for record in selected])
    for i in range(48):
        trace['hourly'].append({'lead_hours': i+1, 'weight': float(weights[i]),
                                'interval_start_utc': (origin+pd.Timedelta(hours=i)).isoformat(),
                                'interval_end_utc': (origin+pd.Timedelta(hours=i+1)).isoformat(),
                                'baseline_ghi_w_m2': float(baseline[i]), 'candidate_ghi_w_m2': float(result[i]),
                                'fallback_reason': trace['fallback_reason'] if not trace['used'] else ('outside_blend_horizon' if i >= 6 else None)})
    return result, trace
