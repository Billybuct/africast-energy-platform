"""Locations of the repository and of the frozen research runtime.

The research runtime under ``research/energy-model`` is owned by the project lead and is
used read-only. This module only puts it on the import path and records where things are, so
that every other module of the validation tool refers to one place.
"""
import hashlib
import sys
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parent
REPO_ROOT = TOOL_ROOT.parents[1]
PRODUCT_ROOT = REPO_ROOT / 'backend'
RESEARCH_ROOT = REPO_ROOT / 'research' / 'energy-model'
MODEL_PATH = RESEARCH_ROOT / 'outputs' / 'models.joblib'
CONFIG_PATH = TOOL_ROOT / 'config' / 'decision_rule.json'

# Frozen files whose content decides the numbers this tool reports. Their hashes are printed in
# every result so that a reader can tell whether the calculation changed underneath a verdict.
FROZEN_INPUTS = {
    'research/features.py': RESEARCH_ROOT / 'features.py',
    'research/fengyun_forecast.py': RESEARCH_ROOT / 'fengyun_forecast.py',
    'research/fengyun_data.py': RESEARCH_ROOT / 'fengyun_data.py',
    'research/run_energy.py': RESEARCH_ROOT / 'run_energy.py',
    'research/energy_adapter.py': RESEARCH_ROOT / 'energy_adapter.py',
    'research/data_contract.py': RESEARCH_ROOT / 'data_contract.py',
    'research/forecast_archive_manifest.json': RESEARCH_ROOT / 'forecast_archive_manifest.json',
    'research/outputs/training_manifest.json': RESEARCH_ROOT / 'outputs' / 'training_manifest.json',
    'research/data_model.py': RESEARCH_ROOT / 'data_model.py',
}


def research_path():
    """Put the frozen research runtime on ``sys.path`` and return its directory."""
    for path in (RESEARCH_ROOT,):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    return RESEARCH_ROOT


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def tool_digest():
    """SHA256 over the source files of this tool, so a verdict can name the exact code."""
    digest = hashlib.sha256()
    for path in sorted(TOOL_ROOT.rglob('*.py')):
        if 'tests' in path.relative_to(TOOL_ROOT).parts:
            continue
        digest.update(path.relative_to(TOOL_ROOT).as_posix().encode('utf-8'))
        digest.update(b'\0')
        digest.update(sha256_file(path).encode('ascii'))
        digest.update(b'\n')
    return digest.hexdigest()


def frozen_input_hashes():
    return {name: sha256_file(path) for name, path in FROZEN_INPUTS.items() if path.exists()}
