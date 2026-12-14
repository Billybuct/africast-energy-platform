"""Fengyun FY-4B AGRI L2 SSR sample: data contract, inventory of raw files and the positioning / valid-value / time-alignment gate.

The numerical sample has not arrived yet, so everything here works with explicit states instead of numbers:
`pending_samples` (no raw file), `configuration_pending` (files exist but the product variables are not configured),
`reader_unavailable` (no HDF5/NetCDF reader installed), `reported` (the gate report was computed) and `failed`.
No variable name of the product is assumed: they come from `docs/product_variables.json` inside the data root, written
from the product documentation. Raw files are never written; their SHA256 is recorded and a later change is reported.
A plan uses Fengyun only when a usage record says so, and only after the owner has verified the gate report.
"""
import hashlib
import json
import math
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

CONTRACT_VERSION = '1.0'
SUBDIRS = ('raw', 'auxiliary', 'docs', 'orders', 'processed')
REQUEST = {'product': 'FY-4B AGRI L2 SSR', 'resolution': '4 km nominal sub-satellite', 'start': '2026-07-04T06:00:00+00:00',
           'end': '2026-07-04T07:00:00+00:00', 'purpose': 'initial pixel and time validation sample', 'source': 'upgrade assignments document'}
TARGET = {'name': 'Amitie, Praslin', 'latitude': -4.321022, 'longitude': 55.693361}
CONFIG_KEYS = ('ssr_variable', 'latitude_variable', 'longitude_variable', 'quality_variable', 'fill_value', 'valid_min', 'valid_max', 'units')
REQUIRED_KEYS = ('ssr_variable', 'latitude_variable', 'longitude_variable')
NOMINAL_PIXEL_KM = 4.0
EARTH_RADIUS_KM = 6371.0088
MAX_FILES = 2000
STAMP = re.compile(r'(?<!\d)(\d{14})_(\d{14})(?!\d)')
RESOLUTION = re.compile(r'(?<!\d)(\d{3,5})M(?![A-Za-z0-9])')
STATES = ('pending_samples', 'configuration_pending', 'reader_unavailable', 'reported', 'failed')
REGISTRY_SCHEMA = 'africast.fengyun.registry.v1'
REGISTRY_PROCESSOR = 'fy4b-ssr-amitie-v1'
REGISTRY_LIMIT = 10 * 1024 * 1024


class ReaderUnavailable(Exception):
    """No reader for the product format is installed, or the file cannot be opened with it."""


def default_root(app_dir):
    return Path(os.environ.get('AFRICAST_FENGYUN_ROOT') or Path(app_dir) / 'data' / 'fengyun' / 'FY4B_AGRI_SSR')


def parse_name(name):
    """Observation start and end from the original file name. Inferred only: the file attributes decide once they are read."""
    match = STAMP.search(name)
    if not match:
        return {'parse': 'unrecognized', 'start': None, 'end': None, 'resolution_m': None}
    try:
        start, end = (datetime.strptime(value, '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc) for value in match.groups())
    except ValueError:
        return {'parse': 'unrecognized', 'start': None, 'end': None, 'resolution_m': None}
    resolution = RESOLUTION.search(name)
    return {'parse': 'inferred_from_filename', 'time_zone_assumption': 'UTC, to be confirmed from the product documentation',
            'start': start.isoformat(), 'end': end.isoformat(), 'resolution_m': int(resolution.group(1)) if resolution else None}


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def canonical_digest(content):
    """The SHA256 the ingest of the research package writes for the content of a registry."""
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest()


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres; works on numpy arrays as well as numbers."""
    import numpy as np
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def nearest_pixel(latitudes, longitudes, target=TARGET):
    """Index of the grid cell nearest the target and its distance in km; non-finite cells are ignored. None if nothing is usable."""
    import numpy as np
    lat, lon = np.asarray(latitudes, dtype=float), np.asarray(longitudes, dtype=float)
    if lat.shape != lon.shape or lat.size == 0:
        raise ValueError('Latitude and longitude grids must have the same non-empty shape')
    distance = haversine_km(lat, lon, target['latitude'], target['longitude'])
    distance = np.where(np.isfinite(lat) & np.isfinite(lon), distance, np.inf)
    flat = int(np.argmin(distance))
    if not np.isfinite(distance.flat[flat]):
        return None
    index = tuple(int(i) for i in np.unravel_index(flat, lat.shape))
    return {'index': list(index), 'distance_km': float(distance.flat[flat]), 'latitude': float(lat[index]), 'longitude': float(lon[index])}


def provisional_footprint(latitude, longitude, size_km=NOMINAL_PIXEL_KM):
    """A square of the nominal pixel size around the pixel centre. Provisional: real pixel corners come from the product geometry."""
    half = size_km / 2.0
    dlat = half / 111.195
    dlon = half / (111.195 * max(math.cos(math.radians(latitude)), 1e-6))
    return {'provisional': True, 'basis': f'{size_km:g} km nominal square around the pixel centre',
            'corners': [[latitude - dlat, longitude - dlon], [latitude - dlat, longitude + dlon], [latitude + dlat, longitude + dlon], [latitude + dlat, longitude - dlon]]}


def valid_stats(values, fill_value=None, valid_min=None, valid_max=None, quality=None):
    """Counts of valid, fill, out-of-range, non-finite and quality-flagged cells in a value array."""
    import numpy as np
    data = np.asarray(values, dtype=float)
    finite = np.isfinite(data)
    fill = finite & (data == fill_value) if fill_value is not None else np.zeros(data.shape, dtype=bool)
    below = finite & ~fill & (data < valid_min) if valid_min is not None else np.zeros(data.shape, dtype=bool)
    above = finite & ~fill & (data > valid_max) if valid_max is not None else np.zeros(data.shape, dtype=bool)
    flagged = np.zeros(data.shape, dtype=bool)
    if quality is not None:
        flags = np.asarray(quality, dtype=float)
        if flags.shape == data.shape:
            flagged = finite & ~fill & ~below & ~above & (flags != 0)
    valid = finite & ~fill & ~below & ~above & ~flagged
    total = int(data.size)
    return {'cells': total, 'valid': int(valid.sum()), 'fill': int(fill.sum()), 'out_of_range': int((below | above).sum()),
            'non_finite': int((~finite).sum()), 'quality_flagged': int(flagged.sum()), 'valid_fraction': float(valid.sum()) / total if total else None}


def check_alignment(intervals, window_start, window_end, latency_minutes=None):
    """Per file: does its observation interval lie inside the requested window, and when would it have been available.

    `latency_minutes` is an assumption and is reported as one; None means no availability rule is defined yet.
    """
    window = (datetime.fromisoformat(window_start), datetime.fromisoformat(window_end))
    rows, covered = [], []
    for item in intervals:
        start, end = (datetime.fromisoformat(item[key]) if item.get(key) else None for key in ('start', 'end'))
        if start is None or end is None or end <= start:
            rows.append({'name': item.get('name'), 'state': 'unreadable_interval', 'inside_window': None, 'available_at': None})
            continue
        inside = start >= window[0] and end <= window[1]
        overlap = start < window[1] and end > window[0]
        covered.append((max(start, window[0]), min(end, window[1])) if overlap else None)
        available = (end + timedelta(minutes=latency_minutes)).isoformat() if latency_minutes is not None else None
        rows.append({'name': item.get('name'), 'state': 'inside_window' if inside else 'partly_outside_window' if overlap else 'outside_window',
                     'start': start.isoformat(), 'end': end.isoformat(), 'inside_window': inside, 'available_at': available,
                     'availability_basis': f'assumed: interval end + {latency_minutes:g} min' if latency_minutes is not None else 'not defined: no availability rule is configured'})
    gaps, cursor = [], window[0]
    for start, end in sorted(item for item in covered if item):
        if start > cursor:
            gaps.append({'start': cursor.isoformat(), 'end': start.isoformat()})
        cursor = max(cursor, end)
    if cursor < window[1]:
        gaps.append({'start': cursor.isoformat(), 'end': window[1].isoformat()})
    return {'files': rows, 'uncovered': gaps, 'window': {'start': window[0].isoformat(), 'end': window[1].isoformat()}}


def scan(root, known=None):
    """Folders and raw files of the data root with name, size, SHA256 and the times the name suggests. Writes nothing."""
    root = Path(root)
    folders = {name: {'exists': (root / name).is_dir(), 'files': sum(1 for p in (root / name).rglob('*') if p.is_file()) if (root / name).is_dir() else 0} for name in SUBDIRS}
    files = []
    raw = root / 'raw'
    if raw.is_dir():
        for path in sorted(p for p in raw.rglob('*') if p.is_file())[:MAX_FILES]:
            stat = path.stat()
            relative = path.relative_to(root).as_posix()
            cached = (known or {}).get(relative)
            digest = cached['sha256'] if cached and cached['bytes'] == stat.st_size and cached['mtime_ns'] == stat.st_mtime_ns else sha256_file(path)
            files.append({'path': relative, 'name': path.name, 'bytes': stat.st_size, 'mtime_ns': stat.st_mtime_ns, 'sha256': digest, **parse_name(path.name)})
    return {'root_exists': root.is_dir(), 'folders': folders, 'raw_files': files}


class FengyunStore:
    """Inventory, owner verification and plan usage records. Raw files are only read; this keeps the evidence about them."""

    def __init__(self, path, root):
        self.path, self.root = Path(path), Path(root)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript('CREATE TABLE IF NOT EXISTS fengyun_files(path TEXT PRIMARY KEY, name TEXT NOT NULL, bytes INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, '
                             'sha256 TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL); '
                             'CREATE TABLE IF NOT EXISTS fengyun_verification(id INTEGER PRIMARY KEY, actor TEXT NOT NULL, decision TEXT NOT NULL, '
                             'report_sha256 TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL); '
                             'CREATE TABLE IF NOT EXISTS fengyun_usage(id INTEGER PRIMARY KEY, actor TEXT NOT NULL, plan_id TEXT NOT NULL, file_sha256 TEXT NOT NULL, '
                             'role TEXT NOT NULL, recorded_at TEXT NOT NULL);')
            db.commit()

    def inventory(self):
        """Scan the root, record new files and report any recorded file whose size or hash changed (raw inputs are immutable)."""
        with closing(sqlite3.connect(self.path)) as db:
            known = {row[0]: {'bytes': row[1], 'mtime_ns': row[2], 'sha256': row[3]} for row in db.execute("SELECT path, bytes, mtime_ns, sha256 FROM fengyun_files WHERE path LIKE 'raw/%'")}
            found = scan(self.root, known)
            now = datetime.now(timezone.utc).isoformat()
            changed, missing = [], sorted(set(known) - {f['path'] for f in found['raw_files']})
            for item in found['raw_files']:
                old = known.get(item['path'])
                if old is None:
                    db.execute('INSERT INTO fengyun_files VALUES (?,?,?,?,?,?,?)', (item['path'], item['name'], item['bytes'], item['mtime_ns'], item['sha256'], now, now))
                elif old['sha256'] != item['sha256'] or old['bytes'] != item['bytes']:
                    changed.append({'path': item['path'], 'recorded_sha256': old['sha256'], 'current_sha256': item['sha256']})
                else:
                    db.execute('UPDATE fengyun_files SET last_seen=?, mtime_ns=? WHERE path=?', (now, item['mtime_ns'], item['path']))
            db.commit()
        return {**found, 'changed': changed, 'missing': missing}

    def _digest(self, relative):
        """SHA256 of a file below the data root, reusing the recorded value while size and time are unchanged; None if it is not a file inside the root."""
        root = self.root.resolve()
        path = (root / relative).resolve()
        if not path.is_file() or not path.is_relative_to(root):
            return None
        stat = path.stat()
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute('SELECT bytes, mtime_ns, sha256 FROM fengyun_files WHERE path=?', (relative,)).fetchone()
            if row and row[0] == stat.st_size and row[1] == stat.st_mtime_ns:
                return row[2]
            digest = sha256_file(path)
            now = datetime.now(timezone.utc).isoformat()
            db.execute('INSERT OR REPLACE INTO fengyun_files VALUES (?,?,?,?,?,?,?)', (relative, path.name, stat.st_size, stat.st_mtime_ns, digest, now, now))
            db.commit()
        return digest

    def registry(self, inventory=None):
        """The forecast registry written by the ingest of the research package.

        Returns (summary, None) when it is present and every check passes, (None, reason) when it is present but cannot be trusted and
        (None, None) when there is none. The checks are the envelope schema and content hash, the processor, the variable, the units,
        the station, and that the SHA256 of every referenced file equals the one recorded at ingest.
        """
        path = self.root / 'processed' / 'forecast_registry.json'
        if not path.is_file():
            return None, None
        try:
            if path.stat().st_size > REGISTRY_LIMIT:
                return None, 'The registry exceeds the size limit'
            envelope = json.loads(path.read_text(encoding='utf-8'))
            content = envelope['content']
            if envelope['schema'] != REGISTRY_SCHEMA or envelope['sha256'] != canonical_digest(content):
                return None, 'The registry schema or content hash does not match'
            if content['processor_version'] != REGISTRY_PROCESSOR or content['units'] != 'W/m2' or content['variable'] != 'SSI':
                return None, 'The registry has an unsupported processor, variable or unit'
            station = content['station']
            if station['latitude'] != TARGET['latitude'] or station['longitude'] != TARGET['longitude']:
                return None, 'The registry station does not match the target point'
            known = {f['path']: f['sha256'] for f in (inventory or self.inventory())['raw_files']}
            for source in [content['lut'], *content['samples']]:
                relative = source['relative_path']
                digest = known.get(relative) or self._digest(relative)
                if digest != source['sha256']:
                    return None, 'A file referenced by the registry is missing or differs from the one recorded at ingest: ' + str(relative)
            if not content['samples'] or not all(isinstance(sample, dict) for sample in content['samples']):
                return None, 'The registry lists no samples'
            pixel = content['pixel']
            float(pixel['station_distance_km'])
            int(pixel['row_zero_based'])
            int(pixel['column_zero_based'])
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            return None, 'The registry cannot be read (' + type(error).__name__ + ')'
        return {'registry_sha256': envelope['sha256'], 'processor_version': content['processor_version'], 'pixel': content['pixel'], 'lut': content['lut'],
                'availability_basis': content.get('availability_basis'), 'availability_delay_minutes': content.get('availability_delay_minutes'),
                'samples': content['samples']}, None

    def registry_summary(self):
        """The verified registry for other modules (the knowledge graph), or None when there is none or it cannot be trusted."""
        return self.registry()[0]

    def registry_stamp(self):
        """Size and modification time of the registry file, so that a change is noticed without reading it."""
        try:
            stat = (self.root / 'processed' / 'forecast_registry.json').stat()
            return (stat.st_size, stat.st_mtime_ns)
        except OSError:
            return None

    def _registry_report(self, base, registry):
        pixel = registry['pixel']
        samples = registry['samples']
        distance = float(pixel['station_distance_km'])
        results = [{'name': sample.get('filename'), 'pixel': {'index': [int(pixel['row_zero_based']), int(pixel['column_zero_based'])], 'distance_km': distance,
                                                              'latitude': pixel['latitude'], 'longitude': pixel['longitude']},
                    'footprint': provisional_footprint(pixel['latitude'], pixel['longitude']), 'distance_km': distance,
                    'within_nominal_pixel': distance <= NOMINAL_PIXEL_KM / 2 * math.sqrt(2), 'field_valid': None,
                    'target_pixel_valid': sample.get('quality_status') == 'good' and sample.get('ssi_w_m2') is not None, 'ssi_w_m2': sample.get('ssi_w_m2'),
                    'dqf': sample.get('dqf'), 'quality_status': sample.get('quality_status'), 'units': 'W/m2'} for sample in samples]
        intervals = [{'name': sample.get('filename'), 'start': sample.get('observation_start_utc'), 'end': sample.get('observation_end_utc')} for sample in samples]
        alignment = check_alignment(intervals, REQUEST['start'], REQUEST['end'], registry.get('availability_delay_minutes'))
        for row, sample in zip(alignment['files'], samples):
            row['available_at'] = sample.get('available_time_assumed')
            row['availability_basis'] = 'assumed: ' + str(registry.get('availability_basis')) + '; no receipt log'
        fingerprint = hashlib.sha256(json.dumps({'registry': registry['registry_sha256'], 'files': base['files']}, sort_keys=True, default=str).encode()).hexdigest()
        return {**base, 'state': 'reported', 'source': 'registry',
                'reason': 'Computed from the verified forecast registry of the research package (pixel from the official nominal LUT); it has no pass mark until the owner verifies it.',
                'results': results, 'failures': [], 'time_alignment': alignment, 'provisional_geometry': True,
                'registry': {'registry_sha256': registry['registry_sha256'], 'processor_version': registry['processor_version'], 'samples': len(samples),
                             'lut_sha256': registry['lut']['sha256'], 'availability_basis': registry.get('availability_basis')},
                'fingerprint': fingerprint}

    def config(self):
        """The product variable configuration from docs/product_variables.json, or why it is not usable."""
        path = self.root / 'docs' / 'product_variables.json'
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None, 'docs/product_variables.json is missing or unreadable; it is written from the product documentation'
        if not isinstance(data, dict) or any(not isinstance(data.get(key), str) or not data[key] for key in REQUIRED_KEYS):
            return None, 'docs/product_variables.json must name ' + ', '.join(REQUIRED_KEYS)
        return {key: data.get(key) for key in CONFIG_KEYS + ('latency_minutes',)}, None

    def report(self, reader=None):
        """The gate report: state, per-file position, valid values and time alignment. `reader(path, config)` returns the arrays."""
        inventory = self.inventory()
        config, why = self.config()
        base = {'contract_version': CONTRACT_VERSION, 'request': REQUEST, 'target': TARGET, 'folders': inventory['folders'], 'root_exists': inventory['root_exists'],
                'files': [{key: f[key] for key in ('path', 'name', 'bytes', 'sha256', 'parse', 'start', 'end', 'resolution_m')} for f in inventory['raw_files']],
                'immutability': {'changed': inventory['changed'], 'missing': inventory['missing']}}
        if inventory['changed']:
            return {**base, 'state': 'failed', 'reason': 'A recorded raw file changed; raw inputs must stay immutable.', 'results': []}
        if not inventory['raw_files']:
            return {**base, 'state': 'pending_samples', 'reason': 'No raw file is present under the data root; the sample is pending.', 'results': []}
        registry, registry_why = self.registry(inventory)
        if registry_why:
            return {**base, 'state': 'failed', 'reason': registry_why, 'results': []}
        if registry:
            return self._registry_report(base, registry)
        if config is None:
            return {**base, 'state': 'configuration_pending', 'reason': why, 'results': []}
        if reader is None:
            return {**base, 'state': 'reader_unavailable', 'reason': 'No reader for the product format is installed (HDF5 or NetCDF support is not part of the delivered requirements).', 'results': []}
        results, failures = [], []
        intervals = [{'name': f['name'], 'start': f['start'], 'end': f['end']} for f in inventory['raw_files']]
        for item in inventory['raw_files']:
            try:
                arrays = reader(self.root / item['path'], config)
                pixel = nearest_pixel(arrays['latitude'], arrays['longitude'])
                if pixel is None:
                    raise ValueError('No finite grid cell')
                index = tuple(pixel['index'])
                quality = arrays.get('quality')
                stats = valid_stats(arrays['ssr'], config['fill_value'], config['valid_min'], config['valid_max'], quality)
                target = valid_stats([arrays['ssr'][index]], config['fill_value'], config['valid_min'], config['valid_max'], [quality[index]] if quality is not None else None)
                results.append({'name': item['name'], 'pixel': pixel, 'footprint': provisional_footprint(pixel['latitude'], pixel['longitude']),
                                'distance_km': pixel['distance_km'], 'within_nominal_pixel': pixel['distance_km'] <= NOMINAL_PIXEL_KM / 2 * math.sqrt(2),
                                'field_valid': stats, 'target_pixel_valid': target['valid'] == 1, 'units': config.get('units')})
            except ReaderUnavailable as error:
                return {**base, 'state': 'reader_unavailable', 'reason': str(error), 'results': []}
            except (KeyError, ValueError, IndexError, TypeError) as error:
                failures.append({'name': item['name'], 'error': str(error)})
        alignment = check_alignment(intervals, REQUEST['start'], REQUEST['end'], config.get('latency_minutes'))
        state = 'failed' if failures else 'reported'
        return {**base, 'state': state, 'reason': 'The report was computed; it has no pass mark until the owner verifies it.' if not failures else 'Some files could not be evaluated.',
                'results': results, 'failures': failures, 'time_alignment': alignment, 'provisional_geometry': True,
                **({} if failures else {'fingerprint': hashlib.sha256(json.dumps({'files': base['files'], 'results': results}, sort_keys=True, default=str).encode()).hexdigest()})}

    def verification(self):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute('SELECT decision, report_sha256, note, created_at, actor FROM fengyun_verification ORDER BY id DESC LIMIT 1').fetchone()
        return dict(zip(('decision', 'report_sha256', 'note', 'created_at', 'recorded_by'), row)) if row else None

    def verify(self, actor, decision, report_sha256, note, reader=None):
        """Record the owner's decision on the current report. It binds to the report fingerprint, so a changed report is unverified again."""
        report = self.report(reader)
        if report['state'] != 'reported' or report.get('fingerprint') != report_sha256:
            raise ValueError('The decision must refer to the current gate report')
        if decision not in ('verified', 'rejected') or not str(note).strip() or len(str(note)) > 1000:
            raise ValueError('Decision verified or rejected and a note are required')
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('INSERT INTO fengyun_verification(actor,decision,report_sha256,note,created_at) VALUES (?,?,?,?,?)',
                       (actor, decision, report_sha256, str(note).strip(), datetime.now(timezone.utc).isoformat()))
            db.commit()
        return self.verification()

    def status(self, reader=None):
        """Gate report plus whether the latest owner decision still applies to it."""
        report = self.report(reader)
        decision = self.verification()
        current = bool(decision and report.get('fingerprint') and decision['report_sha256'] == report['fingerprint'])
        usable = current and decision['decision'] == 'verified'
        return {**report, 'verification': decision, 'verification_current': current, 'integration': 'verified' if usable else 'pending',
                'integration_note': 'Fengyun may be used by a plan only after the gate report is verified.' if not usable else 'The gate report is verified.'}

    def usage(self, actor, plan_id):
        with closing(sqlite3.connect(self.path)) as db:
            return [dict(zip(('file_sha256', 'role', 'recorded_at'), row)) for row in db.execute(
                'SELECT file_sha256, role, recorded_at FROM fengyun_usage WHERE actor=? AND plan_id=? ORDER BY id', (actor, plan_id))]

    def quick_state(self):
        """Cheap state without hashing, for plan records: pending until raw files exist and the owner has verified the report."""
        raw = self.root / 'raw'
        has_files = raw.is_dir() and any(p.is_file() for p in raw.rglob('*'))
        decision = self.verification()
        return 'verified' if decision and decision['decision'] == 'verified' else ('samples_unverified' if has_files else 'pending_samples')


def source_usage(packet, integration_state):
    """Which sources a saved plan actually used, from its own snapshot; Fengyun is used only when the snapshot says so."""
    source = (packet or {}).get('source') or {}
    rows = []
    for key, zh, en, field in (('gfs-open-meteo', 'GFS 预报', 'GFS forecast', 'weather'), ('iodc-open-meteo', 'EUMETSAT IODC 卫星', 'EUMETSAT IODC satellite', 'satellite')):
        rows.append({'source': key, 'name': {'zh': zh, 'en': en}, 'used': bool(source.get(field)), 'recorded_as': source.get(field), 'basis': f'snapshot source.{field}'})
    used = source.get('fengyun_used') is True
    trace = source.get('fengyun') if isinstance(source.get('fengyun'), dict) else None
    row = {'source': 'fengyun-fy4b-agri-ssr', 'name': {'zh': '风云四号B AGRI SSR', 'en': 'FY-4B AGRI L2 SSR (Fengyun)'}, 'used': used, 'recorded_as': None,
           'basis': 'snapshot source.fengyun_used', 'integration': integration_state,
           'state': 'used' if used else 'fallback' if trace else 'pending' if integration_state != 'verified' else 'available_not_used'}
    if trace:
        row['details'] = {'recipe_version': trace.get('recipe_version'), 'experimental': trace.get('experimental'), 'registry_sha256': trace.get('registry_sha256'),
                          'availability_basis': trace.get('availability_basis'), 'fallback_reason': trace.get('fallback_reason'),
                          'used_samples': [{key: sample.get(key) for key in ('filename', 'sha256', 'observation_start_utc', 'observation_end_utc', 'available_time_assumed', 'ssi_w_m2', 'dqf')}
                                           for sample in (trace.get('used_samples') or []) if isinstance(sample, dict)]}
    rows.append(row)
    return rows
