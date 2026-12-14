"""Online SQLite and JSON backup for the island-energy workspace."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
from datetime import datetime, timezone


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def backup_data(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination == source or source in destination.parents:
        raise ValueError('Backup destination must be outside the data directory')
    destination.mkdir(parents=True, exist_ok=False)
    files = []
    for original in source.glob('*.sqlite3'):
        target = destination / original.name
        with closing(sqlite3.connect(original)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('Backup integrity check failed: ' + original.name)
        files.append(original.name)
    for original in source.glob('*.json'):
        shutil.copy2(original, destination / original.name)
        files.append(original.name)
    manifest = {'created_at': datetime.now(timezone.utc).isoformat(), 'files': files,
                'checksums': {name: _sha256(destination / name) for name in files},
                'satellite_policy': 'Research data and weights stay at original paths; back them up separately',
                'database_consistency': 'Each SQLite file uses online backup; pause writes for a cross-database recovery point'}
    (destination / 'backup-manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return manifest


def restore_data(backup, destination):
    """Restore a backup into a new or empty data directory after verifying it; never overwrites existing data.

    Every file is copied to a staging directory next to the destination, checked (checksum when the manifest has
    one, SQLite integrity check for databases) and only then moved into place, so a failure leaves nothing behind.
    """
    backup, destination = Path(backup).resolve(), Path(destination).resolve()
    try:
        manifest = json.loads((backup / 'backup-manifest.json').read_text(encoding='utf-8'))
        names = manifest['files']
        checksums = manifest.get('checksums')
    except (OSError, ValueError, KeyError, TypeError):
        raise RuntimeError('Not a valid backup: backup-manifest.json is missing or unreadable') from None
    if not isinstance(names, list) or not all(isinstance(name, str) and name == Path(name).name and name not in ('', '.', '..') for name in names):
        raise RuntimeError('Backup manifest lists an invalid file name')
    if destination == backup or backup in destination.parents or destination in backup.parents:
        raise ValueError('Restore destination must be separate from the backup')
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError('Restore destination must not exist or must be an empty directory')
    staging = destination.with_name(destination.name + '.restoring')
    if staging.exists():
        raise ValueError('A previous restore left ' + staging.name + ' behind; remove it first')
    staging.mkdir(parents=True)
    try:
        for name in names:
            source = backup / name
            if not source.is_file():
                raise RuntimeError('Backup file missing: ' + name)
            if checksums is not None and _sha256(source) != checksums.get(name):
                raise RuntimeError('Backup file does not match its checksum: ' + name)
            shutil.copy2(source, staging / name)
            if name.endswith('.sqlite3'):
                with closing(sqlite3.connect(staging / name)) as db:
                    if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                        raise RuntimeError('Restored database failed its integrity check: ' + name)
        if destination.exists():
            destination.rmdir()
        staging.rename(destination)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {'restored': names, 'checksums_verified': checksums is not None, 'destination': str(destination)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Back up the data directory, or restore a backup into a new one')
    parser.add_argument('--source', default=str(Path(__file__).resolve().parent.parent / 'data'))
    parser.add_argument('--destination', required=True)
    parser.add_argument('--restore', metavar='BACKUP_DIR', help='restore this backup into --destination instead of making one')
    args = parser.parse_args()
    if args.restore:
        print(json.dumps(restore_data(args.restore, args.destination), ensure_ascii=False))
    else:
        print(json.dumps(backup_data(args.source, args.destination), ensure_ascii=False))
