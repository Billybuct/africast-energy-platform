"""Registries of satellite samples, and the causality check that guards them.

The frozen research runtime already contains the blending recipe and a rule that only samples whose
*assumed* availability is not later than the forecast origin may be used. This module does not
repeat that rule for the calculation; it builds a per-origin view of the registry, refuses
inconsistent samples by itself, and then checks the trace of the recipe afterwards. Two independent
checks are better than one, and the second one can be pointed at a deliberately leaked registry in
the tests.
"""
from pathlib import Path

from . import paths

paths.research_path()

import fengyun_data  # noqa: E402  (frozen runtime, read only)

SAMPLE_FIELDS = ('filename', 'observation_start_utc', 'observation_end_utc', 'created_utc',
                 'available_time_assumed', 'ssi_w_m2', 'dqf', 'quality_status')
TIME_FIELDS = ('observation_start_utc', 'observation_end_utc', 'created_utc', 'available_time_assumed')


class RegistryError(ValueError):
    """A registry is malformed or internally inconsistent."""


class CausalityError(RegistryError):
    """A sample that was not yet observable at the origin would have been used."""


def aware(value):
    return fengyun_data.aware_time(value)


def _sample_times(sample):
    missing = [field for field in SAMPLE_FIELDS if field not in sample]
    if missing:
        raise RegistryError('sample is missing fields: ' + ', '.join(missing))
    try:
        return {field: aware(sample[field]) for field in TIME_FIELDS}
    except (TypeError, ValueError) as error:
        raise RegistryError(f'sample {sample.get("filename")!r} has an unusable timestamp: {error}') from error


def validate_registry(document, expect_synthetic=None):
    """Structural and internal-consistency checks; returns the document unchanged."""
    if not isinstance(document, dict) or 'samples' not in document:
        raise RegistryError('a registry must be an object with a "samples" list')
    if not isinstance(document['samples'], list):
        raise RegistryError('registry samples must be a list')
    synthetic = bool(document.get('synthetic'))
    if expect_synthetic is not None and synthetic != bool(expect_synthetic):
        raise RegistryError(f'registry is marked synthetic={synthetic}, but the run expects synthetic={bool(expect_synthetic)}')
    seen = {}
    for sample in document['samples']:
        times = _sample_times(sample)
        if not times['observation_start_utc'] < times['observation_end_utc']:
            raise RegistryError(f'sample {sample["filename"]!r} has an empty observation window')
        if not times['observation_end_utc'] <= times['created_utc']:
            raise RegistryError(f'sample {sample["filename"]!r} was created before its observation ended')
        if not times['created_utc'] <= times['available_time_assumed']:
            raise RegistryError(f'sample {sample["filename"]!r} becomes available before it was created')
        start = times['observation_start_utc'].isoformat()
        fingerprint = (sample.get('sha256'), sample.get('ssi_w_m2'))
        if start in seen and seen[start] != fingerprint:
            raise RegistryError(f'two different samples claim observation start {start}; explicit version selection is required')
        seen[start] = fingerprint
    return document


def load_registries(root, path):
    """Load one registry file or every ``*.json`` registry in a directory, hash-verified.

    The heavy lifting (file hashes, station, schema) is done by the frozen loader, so this tool cannot
    accidentally accept a registry the rest of the project would reject.
    """
    path = Path(path)
    if not path.exists():
        raise RegistryError(f'registry path does not exist: {path}')
    files = sorted(path.glob('*.json')) if path.is_dir() else [path]
    if not files:
        raise RegistryError(f'no registry files under {path}')
    loaded = []
    for file in files:
        document = fengyun_data.load_registry(root, file)
        loaded.append(validate_registry(document, expect_synthetic=False) | {'source_file': file.as_posix()})
    return loaded


def merge(registries, synthetic=False):
    """Merge registries into one view sorted by observation start, keeping per-file provenance."""
    if not registries:
        raise RegistryError('at least one registry is required')
    pixel = None
    lut = None
    samples = {}
    sources = []
    for index, document in enumerate(registries):
        validate_registry(document, expect_synthetic=synthetic)
        document_pixel = document.get('pixel')
        if document_pixel is not None:
            if pixel is not None and document_pixel != pixel:
                raise RegistryError('registries disagree about the pixel; a merged view needs one grid cell')
            pixel = document_pixel
        document_lut = document.get('lut')
        if document_lut is not None:
            if lut is not None and document_lut.get('sha256') != lut.get('sha256'):
                raise RegistryError('registries disagree about the lookup table')
            lut = document_lut
        sources.append({'index': index, 'sha256': document.get('registry_sha256') or document.get('sha256'),
                        'file': document.get('source_file'), 'samples': len(document['samples']),
                        'processor_version': document.get('processor_version')})
        for sample in document['samples']:
            times = _sample_times(sample)
            key = times['observation_start_utc'].isoformat()
            if key in samples:
                if samples[key].get('sha256') != sample.get('sha256'):
                    raise RegistryError(f'two different samples claim observation start {key}')
                continue
            samples[key] = sample
    ordered = [samples[key] for key in sorted(samples)]
    merged = {'samples': ordered, 'pixel': pixel, 'lut': lut, 'synthetic': bool(synthetic),
              'source_registries': sources,
              'availability_basis': 'product_creation_plus_30_minutes_assumed_not_receipt_log'}
    merged['registry_sha256'] = fengyun_data.content_digest(_digest_content(merged))
    return merged


def _digest_content(registry):
    return {'pixel': registry.get('pixel'), 'lut': registry.get('lut'),
            'samples': [{field: sample.get(field) for field in SAMPLE_FIELDS + ('sha256',)} for sample in registry['samples']]}


def slice_for_origin(registry, origin):
    """The only samples an operator at ``origin`` could have had, with an audit record.

    A sample is visible when its assumed availability is not later than the origin. A sample whose
    observation window ends *after* the origin but whose availability is *before* it is internally
    impossible (a product that exists before it was observed); such a registry is rejected instead of
    being quietly filtered, because it is exactly the shape a leak would take.
    """
    origin = aware(origin)
    if not isinstance(registry, dict) or 'samples' not in registry or not isinstance(registry['samples'], list):
        raise RegistryError('a registry must be an object with a "samples" list')
    eligible = []
    audit = {'origin_utc': origin.isoformat(), 'samples_total': len(registry['samples']),
             'eligible': 0, 'not_yet_available': 0, 'rejected': 0}
    for sample in registry['samples']:
        times = _sample_times(sample)
        # A sample that was created (or claims to be available) before the origin but whose
        # observation window ends after it cannot exist. That is exactly the shape of a leak, so it
        # is refused instead of being quietly filtered away.
        known_before_origin = (times['available_time_assumed'] <= origin) or (times['created_utc'] <= origin)
        if known_before_origin and times['observation_end_utc'] > origin:
            raise CausalityError(
                f'sample {sample.get("filename")!r} claims to be available at '
                f'{times["available_time_assumed"].isoformat()} but its observation runs until '
                f'{times["observation_end_utc"].isoformat()}, after the origin {origin.isoformat()}')
        if times['available_time_assumed'] > origin:
            audit['not_yet_available'] += 1
            continue
        eligible.append(sample)
    validate_registry({'samples': eligible, 'synthetic': registry.get('synthetic', False)},
                      expect_synthetic=registry.get('synthetic'))
    subset = {'samples': eligible, 'pixel': registry.get('pixel'), 'lut': registry.get('lut'),
              'synthetic': registry.get('synthetic', False),
              'processor_version': registry.get('processor_version'),
              'availability_basis': registry.get('availability_basis')}
    subset['registry_sha256'] = fengyun_data.content_digest(_digest_content(subset))
    audit['eligible'] = len(eligible)
    audit['subset_sha256'] = subset['registry_sha256']
    if eligible:
        audit['latest_eligible_observation_end_utc'] = max(aware(s['observation_end_utc']) for s in eligible).isoformat()
    return subset, audit


def check_trace(trace, origin, require_causal=True):
    """Independent check of what the recipe says it used."""
    origin = aware(origin)
    used = trace.get('used_samples') or []
    for sample in used:
        times = _sample_times(sample)
        if require_causal and times['available_time_assumed'] > origin:
            raise CausalityError(f'the recipe used {sample.get("filename")!r}, available only at '
                                 f'{times["available_time_assumed"].isoformat()}, after the origin {origin.isoformat()}')
        if require_causal and times['observation_end_utc'] > origin:
            raise CausalityError(f'the recipe used {sample.get("filename")!r} although its observation window ends after '
                                 f'the origin {origin.isoformat()}')
    return len(used)


def coverage_minutes(samples):
    """Span in minutes between the first and last observation start (used by the coverage tests)."""
    starts = sorted(aware(sample['observation_start_utc']) for sample in samples)
    if len(starts) < 2:
        return 0.0
    return (starts[-1] - starts[0]).total_seconds() / 60.0
