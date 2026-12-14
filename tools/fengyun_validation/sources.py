"""The two kinds of input the tool can be pointed at: the real project data, or a synthetic series.

Both present the same small interface to the pipeline: hourly observations, the weather archive, the
satellite series, a corrector, an optional merged registry, an evaluation window and the hashes of
everything that went into the run. That is what makes it possible to run one pipeline and one
decision rule over real data and over a series whose truth is known.
"""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from . import forecasts, paths, registry, synthetic

paths.research_path()

import features  # noqa: E402  (frozen runtime, read only)
import fengyun_data  # noqa: E402


class RealCase:
    """Real observations, the real GFS archive and the frozen trained model."""

    synthetic = False
    mode = 'real'

    def __init__(self, start, end, registry_path=None, data_root=None, model_path=None):
        self.name = 'real observation and GFS archive'
        self.eval_start = fengyun_data.aware_time(start)
        self.eval_end = fengyun_data.aware_time(end)
        if self.eval_end <= self.eval_start:
            raise ValueError('the end of the window must be after its start')
        self.obs = features.load_observations()
        self.nwp, self.sat = features.load_external()
        model_path = Path(model_path) if model_path else paths.MODEL_PATH
        if not model_path.exists():
            raise FileNotFoundError(f'the frozen trained models are missing: {model_path}')
        self.models = joblib.load(model_path)
        self.corrector = forecasts.TrainedCorrector(self.models)
        self.model_path = model_path
        self.registry_path = Path(registry_path) if registry_path else None
        self.data_root = Path(data_root) if data_root else None
        self.registry = None
        self.registry_documents = []
        if self.registry_path is not None:
            root = self._root()
            self.registry_documents = registry.load_registries(root, self.registry_path)
            self.registry = registry.merge(self.registry_documents, synthetic=False)
        self.notes = [
            'Weather-run availability is an assumption (initialisation plus six hours), not a delivery log.',
            'Satellite availability is an assumption (product creation plus thirty minutes), not a receipt log.',
        ]

    def _root(self):
        if self.data_root is not None:
            return self.data_root
        root = Path(fengyun_data.data_root())
        if not root.exists():
            raise FileNotFoundError(
                'the Fengyun data root is not configured or does not exist; set AFRICAST_FENGYUN_ROOT or pass --data-root. '
                f'Tried {root}')
        return root

    def input_hashes(self):
        hashes = {}
        for path in sorted((paths.RESEARCH_ROOT / 'raw').glob('obs_amitie_*.body')):
            hashes[f'observations/{path.name}'] = paths.sha256_file(path)
        for path in sorted((paths.RESEARCH_ROOT / 'raw').glob('gfs_amitie_*.body')):
            hashes[f'gfs/{path.name}'] = paths.sha256_file(path)
        for path in sorted((paths.RESEARCH_ROOT / 'raw').glob('sat_iodc_amitie_*.body')):
            hashes[f'satellite/{path.name}'] = paths.sha256_file(path)
        hashes['models/trained_models.joblib'] = paths.sha256_file(self.model_path)
        if self.registry_path is not None:
            files = sorted(self.registry_path.glob('*.json')) if self.registry_path.is_dir() else [self.registry_path]
            for path in files:
                hashes[f'registry/{path.name}'] = paths.sha256_file(path)
        hashes.update(paths.frozen_input_hashes())
        return hashes


class SyntheticCase:
    """A generated series with a known truth and a controllable skill of the blend."""

    synthetic = True
    mode = 'synthetic'

    def __init__(self, **parameters):
        self.name = 'synthetic clear-sky-index series (known truth)'
        self.dataset = synthetic.generate(**parameters)
        self.parameters = self.dataset.parameters
        self.obs = self.dataset.obs
        self.nwp = self.dataset.nwp
        self.sat = self.dataset.sat
        self.registry = self.dataset.mergeable
        self.registry_documents = [self.dataset.registry_document]
        self.eval_start = self.dataset.eval_start
        self.eval_end = self.dataset.eval_end
        kt_nwp, kt_observed = self.dataset.training_pairs()
        self.corrector = forecasts.LinearCorrector.fit_from(kt_nwp, kt_observed)
        self.notes = [
            'Every number in a synthetic run comes from a generator, not from the sky over Praslin.',
            'The locally corrected baseline is a linear recalibration fitted on the synthetic pre-period, because the '
            'trained model of the research runtime learned real climatology and cannot be applied to a generated series.',
            f'Generator settings: {self.parameters}.',
        ]

    def input_hashes(self):
        hashes = self.dataset.input_hashes()
        hashes['corrector/linear_recalibration'] = f"a={self.corrector.a:.12f};b={self.corrector.b:.12f}"
        hashes.update(paths.frozen_input_hashes())
        return hashes


def truth_series(obs, origin, leads=48):
    """Observed radiation, temperature and wind for the hours after an origin."""
    origin = fengyun_data.aware_time(origin)
    moments = [origin + pd.Timedelta(hours=int(lead)) for lead in range(1, leads + 1)]
    ghi = np.full(leads, np.nan)
    temperature = np.full(leads, np.nan)
    wind = np.full(leads, np.nan)
    for index, moment in enumerate(moments):
        if moment not in obs.index:
            continue
        ghi[index] = float(obs.at[moment, 'ghi'])
        temperature[index] = float(obs.at[moment, 'temperature'])
        wind[index] = float(obs.at[moment, 'wind'])
    return ghi, temperature, wind
