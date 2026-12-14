"""Forecasts for the candidate and the three baselines, and the reference values.

Everything numerical is done by the frozen research runtime: the feature builder decides which
weather run and which satellite file is visible at an origin, the trained model makes the locally
corrected baseline, the recipe makes the candidate, and one shared PV model converts radiation into
power for every method and for the reference. The only code added here is the plumbing that runs
those pieces once per origin instead of once per method, and one simplified corrector that is used
for synthetic series only.

``tests/test_pipeline.py`` asserts that the plumbing gives exactly the numbers of
``run_energy.forecast_pv``.
"""
import numpy as np
import pandas as pd

from . import paths

paths.research_path()

import energy_adapter  # noqa: E402  (frozen runtime, read only)
import fengyun_data  # noqa: E402
import fengyun_forecast  # noqa: E402
import features  # noqa: E402
from data_model import pv_power, sun  # noqa: E402  (frozen shared PV model, read only)

LATITUDE, LONGITUDE = fengyun_data.LATITUDE, fengyun_data.LONGITUDE
BASELINES = ('nwp_corrected', 'nwp_raw', 'smart_persistence')
CANDIDATE = 'fengyun_blend'
METHODS = BASELINES + (CANDIDATE,)


class TrainedCorrector:
    """The baseline the project already uses: the trained locally corrected model."""

    name = 'trained_local_correction'

    def __init__(self, models):
        self.model = models['nwp_corrected']

    def predict(self, meta):
        return np.clip(self.model.predict(meta[['nwp_raw']]), 0, 1500)


class LinearCorrector:
    """``kt_corrected = a + b * kt_nwp``, fitted on a pre-period.

    Used for synthetic series only: the trained model of the research runtime learned real
    irradiance climatology and cannot be applied to a generated series without producing nonsense.
    The fit is done on hours strictly before the evaluation range, so it is causal as well.
    """

    name = 'linear_recalibration_fitted_on_pre_period'

    def __init__(self, a=0.0, b=1.0):
        self.a, self.b = float(a), float(b)
        self.fit = {'a': self.a, 'b': self.b, 'samples': 0}

    @classmethod
    def fit_from(cls, kt_nwp, kt_observed):
        kt_nwp = np.asarray(kt_nwp, dtype=float)
        kt_observed = np.asarray(kt_observed, dtype=float)
        keep = np.isfinite(kt_nwp) & np.isfinite(kt_observed)
        if keep.sum() < 24:
            raise ValueError('not enough overlapping hours to fit the local correction')
        design = np.column_stack([np.ones(keep.sum()), kt_nwp[keep]])
        coefficients, *_ = np.linalg.lstsq(design, kt_observed[keep], rcond=None)
        corrector = cls(a=coefficients[0], b=coefficients[1])
        corrector.fit['samples'] = int(keep.sum())
        return corrector

    def predict(self, meta):
        clear = meta['clear'].to_numpy(dtype=float)
        kt = np.divide(meta['nwp_raw'].to_numpy(dtype=float), clear, out=np.zeros(len(meta)), where=clear > 50)
        corrected = np.where(clear > 50, np.clip(self.a + self.b * kt, 0.0, 1.5) * clear, 0.0)
        return np.clip(corrected, 0, 1500)


def hourly_power(ghi48, origin, temperature48, wind48):
    """Radiation to AC power through the shared model, averaged to hourly values.

    Returns ``(quarter_hour_kw, hourly_mean_kw)``. The reference values of the evaluation go through
    the same function, so that the comparison is not polluted by a different time step.
    """
    ghi48 = np.asarray(ghi48, dtype=float)
    if ghi48.shape != (48,):
        raise ValueError('expected 48 hourly radiation values')
    hours_missing = ~np.isfinite(ghi48)
    origin = fengyun_data.aware_time(origin)
    ends = pd.date_range(origin + pd.Timedelta(minutes=15), periods=192, freq='15min')
    _, _, clear = sun(ends, LATITUDE, LONGITUDE)
    radiation = energy_adapter.distribute_hourly(np.where(hours_missing, 0.0, ghi48), clear)
    temperature = np.repeat(np.asarray(temperature48, dtype=float), 4)
    wind = np.repeat(np.asarray(wind48, dtype=float), 4)
    quarter = pv_power(ends, radiation, temperature, wind, LATITUDE, LONGITUDE)
    hourly = np.asarray(quarter, dtype=float).reshape(48, 4)
    counts = np.isfinite(hourly).sum(axis=1)
    totals = np.nansum(hourly, axis=1)
    mean = np.divide(totals, counts, out=np.full(48, np.nan), where=counts > 0)
    mean[hours_missing] = np.nan
    return np.asarray(quarter, dtype=float), mean


def baseline_radiation(obs, nwp, sat, origin, corrector, leads=None):
    """The three baselines and the clear-sky series for one origin, from one feature build."""
    leads = leads or list(range(1, 49))
    matrix, meta = features.build_pairs(obs, nwp, sat, [origin], leads)
    if len(meta) != len(leads):
        raise ValueError(f'only {len(meta)} of {len(leads)} forecast hours are available at {origin}')
    clear = meta['clear'].to_numpy(dtype=float)
    if not np.isfinite(clear).all():
        raise ValueError(f'clear-sky radiation is missing at {origin}')
    corrected_raw = np.clip(np.asarray(corrector.predict(meta), dtype=float), 0, 1500)
    raw = meta['nwp_raw'].to_numpy(dtype=float)
    smart = meta['smart_persistence'].to_numpy(dtype=float)
    filled = {name: int((~np.isfinite(values)).sum()) for name, values in
              (('nwp_corrected', corrected_raw), ('nwp_raw', raw), ('smart_persistence', smart))}
    values = {
        'nwp_corrected': energy_adapter.fill_missing(corrected_raw, clear),
        'nwp_raw': energy_adapter.fill_missing(raw, clear),
        'smart_persistence': energy_adapter.fill_missing(smart, clear),
    }
    return {'matrix': matrix, 'meta': meta, 'clear': clear, 'radiation': values, 'filled_hours': filled,
            'corrector': getattr(corrector, 'name', type(corrector).__name__),
            'nwp_init_time': meta['init_time'].iloc[0], 'nwp_available_assumed': meta['available_time_assumed'].iloc[0]}


def candidate_radiation(baseline_ghi, clear48, origin, registry):
    """Run the frozen recipe on our own per-origin registry view (no re-implementation)."""
    values, trace = fengyun_forecast.blend_irradiance(baseline_ghi, clear48, origin, registry)
    return values, trace
