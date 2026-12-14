"""Whether the evaluation window overlaps the days the trained baseline was fitted or tested on.

`nwp_corrected` is a trained model and it is also a baseline the verdict is measured against. An
evaluation window that overlaps the days that model was fitted on, or the days it was selected on,
cannot produce an independent comparison — the model has already seen those days. The tool therefore
reads the manifest the research runtime wrote for the trained model, reports every overlap it finds,
and prints it at the top of the report instead of leaving the reader to guess.

Nothing here changes the frozen runtime: the manifest is read only.
"""
import hashlib
import json
from pathlib import Path

import pandas as pd

from . import paths

MANIFEST_PATH = paths.RESEARCH_ROOT / 'outputs' / 'training_manifest.json'

# What an overlap with a split means for the independence of the comparison.
KINDS = {
    'train': ('fitted', 'the trained baseline was fitted on these days'),
    'validation': ('selected', 'the trained baseline was selected on these days'),
    'july_test': ('held_out_test', 'these days were a held-out test set in the model protocol'),
    'august_test': ('held_out_test', 'these days were a held-out test set in the model protocol'),
}
INDEPENDENCE_KINDS = ('fitted', 'selected')


def display_path(path):
    """Repository-relative when possible, so a committed result carries no machine-specific path."""
    path = Path(path)
    try:
        return path.resolve().relative_to(paths.REPO_ROOT.resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def _kind(name):
    lower = str(name).lower()
    if lower in KINDS:
        return KINDS[lower]
    if lower.endswith('_test') or lower == 'test':
        return ('held_out_test', 'these days were a held-out test set in the model protocol')
    return ('other', 'listed in the model protocol')


def load(path=None):
    """Read the manifest; returns ``None`` when it is not there, never raises for a missing file."""
    path = Path(path) if path else MANIFEST_PATH
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def splits(manifest):
    """The splits of the manifest that carry an origin range, in a stable order."""
    if not manifest:
        return []
    record = []
    for name, split in (manifest.get('splits') or {}).items():
        if not isinstance(split, dict):
            continue
        first = split.get('origin_first')
        last = split.get('origin_last')
        if not first or not last:
            continue
        kind, meaning = _kind(name)
        record.append({'split': name, 'kind': kind, 'meaning': meaning,
                       'origin_first': str(first), 'origin_last': str(last)})
    return sorted(record, key=lambda item: item['origin_first'])


def _days(first, last):
    return pd.date_range(pd.Timestamp(first).date(), pd.Timestamp(last).date(), freq='D')


def overlap(start, end, manifest=None, path=None):
    """Compare an evaluation window with every split of the manifest."""
    path = Path(path) if path else MANIFEST_PATH
    manifest = manifest if manifest is not None else load(path)
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    result = {'window': {'start': start.isoformat(), 'end': end.isoformat()},
              'manifest_path': display_path(path), 'checked': False, 'overlaps': [],
              'overlapping_days': 0, 'affects_independence': False, 'warning': None, 'note': None}
    if manifest is None:
        result['note'] = ('the training manifest was not found, so an overlap with the trained model\'s '
                          'periods was not checked')
        return result
    result['checked'] = True
    result['manifest_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    covered = set()
    for split in splits(manifest):
        first, last = pd.Timestamp(split['origin_first']), pd.Timestamp(split['origin_last'])
        overlap_start, overlap_end = max(start, first), min(end, last)
        if overlap_start > overlap_end:
            continue
        days = _days(overlap_start, overlap_end)
        covered.update(str(day.date()) for day in days)
        result['overlaps'].append({**split, 'overlap_start': overlap_start.isoformat(),
                                   'overlap_end': overlap_end.isoformat(), 'overlap_days': len(days)})
    result['overlapping_days'] = len(covered)
    result['affects_independence'] = any(item['kind'] in INDEPENDENCE_KINDS for item in result['overlaps'])
    if result['affects_independence']:
        names = ', '.join(item['split'] for item in result['overlaps'] if item['kind'] in INDEPENDENCE_KINDS)
        result['warning'] = (
            f'the evaluation window overlaps the days the trained baseline was fitted or selected on '
            f'({names}); the comparison against nwp_corrected is not independent on those days')
    elif result['overlaps']:
        names = ', '.join(item['split'] for item in result['overlaps'])
        result['note'] = (f'the evaluation window overlaps held-out test days of the model protocol ({names}); '
                          f'they were not used to fit the model, but they are not fresh for this repository either')
    else:
        result['note'] = 'the evaluation window does not overlap any period recorded in the training manifest'
    return result
