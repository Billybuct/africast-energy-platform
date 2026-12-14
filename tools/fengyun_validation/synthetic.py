"""A synthetic generator whose truth is known, used to prove that the tool can say both yes and no.

The generator makes a plausible tropical clear-sky-index process, a weather forecast that carries a
bias and a random error, and satellite samples that observe the same index with a controllable
noise. Nothing here imitates the real Fengyun product; the point is that the correct answer for a
given generator setting is known in advance, so a test can check that the tool finds it.

A large ``sample_noise`` makes the samples useless and the blend harmful; a small one makes the
blend a real improvement over a biased forecast. ``missing_truth`` removes reference values, and a
short ``days`` gives the "too little evidence" case.
"""
import hashlib
import json

import numpy as np
import pandas as pd
import pvlib

from . import paths

paths.research_path()

import fengyun_data  # noqa: E402  (frozen constants, read only)
from . import registry  # noqa: E402

LATITUDE, LONGITUDE = fengyun_data.LATITUDE, fengyun_data.LONGITUDE

DEFAULTS = {
    'start': '2027-01-01T00:00:00Z',
    'days': 40,
    'training_days': 10,
    'seed': 7,
    'kt_mean': 0.62,
    'kt_sd': 0.12,
    'kt_phi': 0.93,
    'nwp_bias': 0.10,
    'nwp_noise': 0.35,
    'sample_noise': 0.02,
    'sample_bias': 0.0,
    'observation_noise': 0.01,
    'missing_truth_fraction': 0.0,
    'sample_interval_minutes': 15,
}

# The three settings of the skill knob that the tests and the example runs use. They are written
# down here so that a reader can see exactly what "helpful" means: samples that observe the index
# almost exactly, samples that are useless noise, and samples with a systematic offset.
SCENARIOS = {
    'helpful': {'sample_noise': 0.02, 'sample_bias': 0.0},
    'noisy_samples': {'sample_noise': 1.20, 'sample_bias': 0.0},
    'biased_samples': {'sample_noise': 0.05, 'sample_bias': 0.45},
    'too_few_days': {'days': 3, 'sample_noise': 0.02},
}


def parameters(**overrides):
    unknown = set(overrides) - set(DEFAULTS)
    if unknown:
        raise ValueError('unknown generator parameters: ' + ', '.join(sorted(unknown)))
    resolved = dict(DEFAULTS, **overrides)
    if resolved['days'] < 1 or resolved['training_days'] < 1:
        raise ValueError('days and training_days must be at least one')
    if not 0.0 <= resolved['kt_phi'] < 1.0:
        raise ValueError('kt_phi must lie in [0, 1)')
    if resolved['sample_noise'] < 0.0:
        raise ValueError('sample_noise must not be negative')
    if not -1.0 <= resolved['sample_bias'] <= 1.0:
        raise ValueError('sample_bias must lie in [-1, 1]')
    return resolved


def _solar(times):
    position = pvlib.solarposition.get_solarposition(pd.DatetimeIndex(times) - pd.Timedelta(minutes=30), LATITUDE, LONGITUDE)
    return position.apparent_zenith.to_numpy(), pvlib.clearsky.haurwitz(position.apparent_zenith).ghi.to_numpy()


def _ar1(rng, size, mean, sd, phi):
    values = np.empty(size)
    values[0] = mean
    innovation = sd * np.sqrt(1.0 - phi * phi)
    for index in range(1, size):
        values[index] = mean + phi * (values[index - 1] - mean) + innovation * rng.standard_normal()
    return values


class SyntheticDataset:
    """Frames in exactly the shape the frozen feature builder expects, plus the registry."""

    def __init__(self, resolved):
        self.parameters = resolved
        rng = np.random.default_rng(int(resolved['seed']))
        total_days = resolved['training_days'] + resolved['days'] + 4
        start = pd.Timestamp(resolved['start']).tz_convert('UTC')
        timeline = pd.date_range(start, periods=total_days * 24, freq='h')
        zenith, clear = _solar(timeline)
        clear = np.where(zenith >= 90, 0.0, clear)

        kt = np.clip(_ar1(rng, len(timeline), resolved['kt_mean'], resolved['kt_sd'], resolved['kt_phi']), 0.02, 1.0)
        observed_kt = np.clip(kt * (1.0 + resolved['observation_noise'] * rng.standard_normal(len(timeline))), 0.0, 1.2)
        ghi = np.clip(clear * observed_kt, 0.0, 1500.0)
        ghi = np.where(clear < 1.0, 0.0, ghi)
        temperature = 26.5 + 2.0 * np.sin(2 * np.pi * (timeline.hour.to_numpy() - 8) / 24.0) + 0.4 * rng.standard_normal(len(timeline))
        wind = np.clip(4.5 + 1.2 * rng.standard_normal(len(timeline)), 0.2, 20.0)

        observations = pd.DataFrame({'ghi': ghi, 'temperature': temperature, 'wind': wind, 'zenith': zenith,
                                     'clear': clear, 'night_zero_derived': (clear == 0) & (zenith >= 90)},
                                    index=timeline.rename('timestamp'))
        if resolved['missing_truth_fraction'] > 0:
            holes = rng.random(len(timeline)) < resolved['missing_truth_fraction']
            observations.loc[holes, 'ghi'] = np.nan

        runs = []
        init_times = timeline[::12]
        for init in init_times:
            valid = pd.date_range(init + pd.Timedelta(hours=1), periods=84, freq='h')
            valid = valid[valid <= timeline[-1]]
            if len(valid) == 0:
                continue
            error = _ar1(rng, len(valid), resolved['nwp_bias'], resolved['nwp_noise'], 0.9)
            positions = timeline.get_indexer(valid)
            kt_nwp = np.clip(kt[positions] + error, 0.03, 1.0)
            nwp_clear = clear[positions]
            radiation = np.clip(nwp_clear * kt_nwp, 0.0, 1500.0)
            runs.append(pd.DataFrame({
                'valid_time': valid, 'init_time': init,
                'available_time_assumed': init + pd.Timedelta(hours=6),
                'retrieved_at': init + pd.Timedelta(hours=6),
                'availability_basis': 'synthetic_assumed_delay_not_historical_log',
                'lead_hours': (valid - init).total_seconds() / 3600.0, 'interval_minutes': 60,
                'shortwave_radiation': radiation, 'diffuse_radiation': 0.45 * radiation,
                'cloud_cover': np.clip(100.0 * (1.0 - kt_nwp), 0.0, 100.0),
                'temperature_2m': temperature[positions], 'wind_speed_10m': wind[positions]}))
        self.nwp = pd.concat(runs, ignore_index=True)
        self.sat = pd.Series(np.nan, index=timeline, dtype=float)
        self.obs = observations
        self.timeline = timeline
        self.clear = clear
        self.truth_kt = kt
        self.midpoint_clear = clear

        self.registry_document = self._samples(resolved, rng, timeline, clear, kt)
        self.mergeable = registry.merge([self.registry_document], synthetic=True)
        self.eval_start = timeline[resolved['training_days'] * 24]
        self.eval_end = timeline[(resolved['training_days'] + resolved['days']) * 24 - 1]
        self.training_end = self.eval_start - pd.Timedelta(hours=1)

    def _samples(self, resolved, rng, timeline, clear, kt):
        step = int(resolved['sample_interval_minutes'])
        starts = []
        for moment in timeline:
            for offset in range(0, 60, step):
                start = moment + pd.Timedelta(minutes=offset)
                if start <= timeline[-1]:
                    starts.append(start)
        midpoints = pd.DatetimeIndex([start + pd.Timedelta(minutes=6, seconds=30) for start in starts])
        position = pvlib.solarposition.get_solarposition(midpoints, LATITUDE, LONGITUDE)
        midday = pvlib.clearsky.haurwitz(position.apparent_zenith).ghi.to_numpy()
        positions = timeline.get_indexer(pd.DatetimeIndex(starts).floor('h'))
        samples = []
        for start, clear_mid, index in zip(starts, midday, positions):
            if not np.isfinite(clear_mid) or clear_mid < 50 or index < 0:
                continue
            measured = float(np.clip(kt[index] + resolved['sample_bias']
                                     + resolved['sample_noise'] * rng.standard_normal(), 0.0, 1.2))
            end = start + pd.Timedelta(minutes=13)
            created = end + pd.Timedelta(minutes=10)
            payload = {'start': start.isoformat(), 'end': end.isoformat(), 'ssi': round(measured * float(clear_mid), 6)}
            samples.append({
                'filename': f"synthetic_fy4b_{start.strftime('%Y%m%d%H%M')}.NC",
                'relative_path': f"synthetic/{start.strftime('%Y%m%d%H%M')}.NC",
                'sha256': hashlib.sha256(json.dumps(payload, sort_keys=True).encode('utf-8')).hexdigest(),
                'observation_start_utc': start.isoformat(), 'observation_end_utc': end.isoformat(),
                'created_utc': created.isoformat(),
                'available_time_assumed': (created + pd.Timedelta(minutes=30)).isoformat(),
                'historical_received_utc': None, 'ssi_w_m2': payload['ssi'], 'dqf': 3,
                'quality_status': 'good'})
        return {'schema': 'synthetic.validation.registry.v1', 'synthetic': True,
                'processor_version': 'synthetic-generator-v1',
                'station': {'name': 'synthetic reference station', 'latitude': LATITUDE, 'longitude': LONGITUDE},
                'pixel': {'row_zero_based': 0, 'column_zero_based': 0, 'latitude': LATITUDE, 'longitude': LONGITUDE,
                          'station_distance_km': 0.0},
                'lut': {'relative_path': 'synthetic/lut.raw', 'sha256': '0' * 64},
                'availability_basis': 'product_creation_plus_30_minutes_assumed_not_receipt_log',
                'availability_delay_minutes': 30, 'samples': samples}

    def training_pairs(self):
        """Causal (kt_nwp, kt_observed) pairs from the pre-period, for the synthetic corrector."""
        window = self.timeline[self.timeline <= self.training_end]
        availability = self.nwp.groupby('init_time').available_time_assumed.first()
        frames = {init: group.set_index('valid_time') for init, group in self.nwp.groupby('init_time')}
        kt_nwp, kt_observed = [], []
        for moment in window:
            eligible = availability.loc[availability <= moment]
            if eligible.empty or moment not in self.obs.index:
                continue
            run = frames[eligible.index.max()]
            if moment not in run.index:
                continue
            clear = float(self.obs.at[moment, 'clear'])
            if clear <= 50:
                continue
            observed = self.obs.at[moment, 'ghi']
            if not np.isfinite(observed):
                continue
            kt_nwp.append(float(run.at[moment, 'shortwave_radiation']) / clear)
            kt_observed.append(float(observed) / clear)
        return np.asarray(kt_nwp), np.asarray(kt_observed)

    def input_hashes(self):
        return {'synthetic/generator_parameters': hashlib.sha256(
            json.dumps(self.parameters, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest(),
            'synthetic/truth_index_series': hashlib.sha256(np.ascontiguousarray(self.truth_kt).tobytes()).hexdigest(),
            'synthetic/registry': self.mergeable['registry_sha256'],
            'synthetic/observations': hashlib.sha256(self.obs['ghi'].to_numpy(dtype=float).tobytes()).hexdigest()}


def generate(**overrides):
    return SyntheticDataset(parameters(**overrides))
