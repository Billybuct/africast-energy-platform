"""Local, versioned FY-4B SSR ingestion. Original inputs are read only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

import h5py
import numpy as np
import pandas as pd

SCHEMA = 'africast.fengyun.registry.v1'
PROCESSOR = 'fy4b-ssr-amitie-v1'
LATITUDE, LONGITUDE = -4.321022, 55.693361
LUT_NAME = 'FY4B-_DISK_1050E_GEO_NOM_LUT_20240227000000_4000M_V0001.raw'
LUT_SHA256 = '59372f53a55bb7925008ed922c4b40f8ac72146e253e922af599560fdec51182'
AVAILABILITY_DELAY_MINUTES = 30


def data_root():
    default = Path(__file__).resolve().parents[3] / 'AfriCast_Data' / 'fengyun' / 'FY4B_AGRI_SSR'
    return Path(os.environ.get('AFRICAST_FENGYUN_ROOT', default)).resolve()


def digest_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def content_digest(content):
    encoded = json.dumps(content, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def decoded(value):
    return value.decode('utf-8') if isinstance(value, bytes) else str(value)


def aware_time(value):
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None or pd.isna(stamp):
        raise ValueError('A timezone-aware timestamp is required')
    return stamp.tz_convert('UTC')


def nearest_pixel(lut_path):
    if lut_path.stat().st_size != 2748 * 2748 * 2 * 8:
        raise ValueError('Unexpected official LUT size')
    if digest_file(lut_path) != LUT_SHA256:
        raise ValueError('LUT SHA256 does not match the verified official version')
    grid = np.memmap(lut_path, dtype='<f8', mode='r', shape=(2748, 2748, 2))
    lat, lon = grid[:, :, 0], grid[:, :, 1]
    valid = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) <= 90) & (np.abs(lon) <= 180)
    distance = np.full(lat.shape, np.inf)
    a = np.sin(np.radians(lat[valid] - LATITUDE) / 2) ** 2
    a += np.cos(np.radians(LATITUDE)) * np.cos(np.radians(lat[valid])) * np.sin(np.radians(lon[valid] - LONGITUDE) / 2) ** 2
    distance[valid] = 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
    row, col = (int(value) for value in np.unravel_index(np.argmin(distance), distance.shape))
    if distance[row, col] > 10:
        raise ValueError('No nominal pixel close to the configured station')
    return {'row_zero_based': row, 'column_zero_based': col, 'latitude': float(lat[row, col]),
            'longitude': float(lon[row, col]), 'station_distance_km': float(distance[row, col])}


def read_sample(path, root, pixel):
    with h5py.File(path, 'r') as data:
        if decoded(data.attrs['platform_ID']) != 'FY4B' or decoded(data.attrs['dataset_name']) != 'SSR':
            raise ValueError('Expected FY4B SSR')
        if decoded(data.attrs['processing_level']) != 'L2' or float(data['nominal_satellite_subpoint_lon'][0]) != 105:
            raise ValueError('Satellite level/longitude does not match the LUT')
        extent = data['geospatial_lat_lon_extent'].attrs
        if int(np.asarray(extent['begin_line_number']).item()) != 0 or int(np.asarray(extent['begin_pixel_number']).item()) != 0:
            raise ValueError('Only the full nominal grid is supported')
        start = aware_time(decoded(data.attrs['time_coverage_start']))
        end = aware_time(decoded(data.attrs['time_coverage_end']))
        created = aware_time(decoded(data.attrs['date_created']))
        if not start < end <= created or (end-start).total_seconds() > 20*60:
            raise ValueError('Invalid scan/creation timestamps')
        ssi = data['SSI']
        if ssi.shape != (2748, 2748) or data['DQF'].shape != ssi.shape or decoded(ssi.attrs['units']) != 'W/m2':
            raise ValueError('Unsupported grid or units')
        if '3:good_pixel' not in decoded(data['DQF'].attrs['flag_meanings']):
            raise ValueError('Unknown quality flag convention')
        row, col = pixel['row_zero_based'], pixel['column_zero_based']
        raw = float(ssi[row, col])
        lower, upper = np.asarray(ssi.attrs['valid_range'], dtype=float)
        value = raw * float(np.asarray(ssi.attrs['scale_factor']).item()) + float(np.asarray(ssi.attrs['add_offset']).item())
        quality = int(data['DQF'][row, col])
        valid = bool(np.isfinite(value) and lower <= raw <= upper and 0 <= value <= 1500)
        status = 'invalid'
        if valid and quality in (2, 3):
            status = 'good' if quality == 3 else 'conditional'
    return {'filename': path.name, 'relative_path': path.relative_to(root).as_posix(), 'sha256': digest_file(path),
            'observation_start_utc': start.isoformat(), 'observation_end_utc': end.isoformat(),
            'created_utc': created.isoformat(), 'available_time_assumed': (created + pd.Timedelta(minutes=AVAILABILITY_DELAY_MINUTES)).isoformat(),
            'historical_received_utc': None, 'ssi_w_m2': value if valid else None,
            'dqf': quality, 'quality_status': status}


def ingest(root, output=None):
    root = Path(root).resolve()
    lut_path = root / 'auxiliary' / LUT_NAME
    pixel = nearest_pixel(lut_path)
    paths = sorted((root / 'raw').rglob('*.NC'))
    if not paths:
        raise ValueError('No raw NC samples')
    samples = [read_sample(path, root, pixel) for path in paths]
    starts = [sample['observation_start_utc'] for sample in samples]
    if len(set(starts)) != len(starts):
        raise ValueError('Duplicate observation start times require explicit version selection')
    content = {'processor_version': PROCESSOR, 'station': {'name': 'Amitie, Praslin', 'latitude': LATITUDE, 'longitude': LONGITUDE},
               'pixel': pixel, 'variable': 'SSI', 'units': 'W/m2',
               'lut': {'relative_path': 'auxiliary/' + LUT_NAME, 'sha256': digest_file(lut_path)},
               'availability_basis': 'product_creation_plus_30_minutes_assumed_not_receipt_log',
               'availability_delay_minutes': AVAILABILITY_DELAY_MINUTES, 'samples': samples}
    envelope = {'schema': SCHEMA, 'sha256': content_digest(content), 'content': content}
    output = Path(output) if output else root / 'processed' / 'forecast_registry.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent, suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(envelope, stream, indent=2, ensure_ascii=False, allow_nan=False)
        os.replace(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return content


def load_registry(root, registry_path=None):
    root = Path(root).resolve()
    registry_path = Path(registry_path) if registry_path else root / 'processed' / 'forecast_registry.json'
    if registry_path.stat().st_size > 10*1024*1024:
        raise ValueError('Registry exceeds the size limit')
    envelope = json.loads(registry_path.read_text(encoding='utf-8'))
    content = envelope['content']
    if envelope['schema'] != SCHEMA or envelope['sha256'] != content_digest(content):
        raise ValueError('Registry schema/hash mismatch')
    if content['processor_version'] != PROCESSOR or content['units'] != 'W/m2' or content['variable'] != 'SSI':
        raise ValueError('Unsupported registry version or variable')
    if content['station']['latitude'] != LATITUDE or content['station']['longitude'] != LONGITUDE:
        raise ValueError('Registry station mismatch')
    for source in [content['lut'], *content['samples']]:
        path = (root / source['relative_path']).resolve()
        if not path.is_relative_to(root) or digest_file(path) != source['sha256']:
            raise ValueError('Source path/hash mismatch; re-ingest verified originals')
    return {**content, 'registry_sha256': envelope['sha256']}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-root', type=Path, default=data_root())
    args = parser.parse_args()
    result = ingest(args.data_root)
    print(json.dumps({'samples': len(result['samples']), 'pixel': result['pixel']}, indent=2))
