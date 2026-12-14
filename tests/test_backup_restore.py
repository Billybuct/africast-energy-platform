"""Backup checksums and verified restore of the island-energy data directory."""
import copy
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from server.backup import backup_data, restore_data
from server.energy import EnergyService
from test_energy_review import good_packet

CASE = {'case_id': 'amitie_07_04'}
OBSERVED = '2026-07-04T08:00:00+04:00'


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = self.root / 'data'
        self.service = EnergyService(self.data / 'energy.sqlite3', runner=lambda payload: copy.deepcopy(good_packet()))
        plan = self.service.calculate('alice', CASE)
        self.plan_id = plan['id']
        self.service.select('alice', self.plan_id, 'Chosen for the evening peak')
        self.service.review('alice', self.plan_id, 'reviewed', 'Shift lead', 'Checked', {'equipment': True, 'fuel': True, 'water': True})
        self.service.record_evidence('alice', self.plan_id, item='fuel', status='confirmed', value=2400.0, unit='L', observed_at=OBSERVED,
                                     supplied_by='Shift log 21', reference='Log 21', note=None)
        self.service.accept('alice', self.plan_id, 'input_availability', 'Shift lead', 'Reference case')
        (self.data / 'settings.json').write_text('{"note": "kept"}', encoding='utf-8')
        self.backup = self.root / 'backup'

    def make_backup(self):
        return backup_data(self.data, self.backup)

    def test_the_manifest_records_a_checksum_for_every_file(self):
        manifest = self.make_backup()
        self.assertEqual(sorted(manifest['checksums']), sorted(manifest['files']))
        self.assertTrue(all(len(value) == 64 for value in manifest['checksums'].values()))
        self.assertEqual(json.loads((self.backup / 'backup-manifest.json').read_text(encoding='utf-8'))['checksums'], manifest['checksums'])

    def test_a_restored_directory_reopens_every_record_of_the_original(self):
        self.make_backup()
        before = self.service.get_plan('alice', self.plan_id)
        result = restore_data(self.backup, self.root / 'restored')
        self.assertTrue(result['checksums_verified'])
        restored = EnergyService(self.root / 'restored' / 'energy.sqlite3', runner=lambda payload: None).get_plan('alice', self.plan_id)
        for key in ('packet', 'input_hash', 'selection', 'reviews', 'review_evidence', 'review_acceptances', 'review_readiness', 'configuration'):
            self.assertEqual(restored[key], before[key], key)
        self.assertEqual(restored['selection']['rationale'], 'Chosen for the evening peak')
        self.assertEqual((self.root / 'restored' / 'settings.json').read_text(encoding='utf-8'), '{"note": "kept"}')
        with self.assertRaises(KeyError):
            EnergyService(self.root / 'restored' / 'energy.sqlite3', runner=lambda payload: None).get_plan('bob', self.plan_id)

    def test_a_backup_of_a_restored_directory_has_the_same_content(self):
        first = self.make_backup()
        restore_data(self.backup, self.root / 'restored')
        second = backup_data(self.root / 'restored', self.root / 'second')
        with closing(sqlite3.connect(self.root / 'second' / 'energy.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM energy_evidence').fetchone()[0], 1)
        self.assertEqual(second['checksums']['settings.json'], first['checksums']['settings.json'])

    def test_a_changed_backup_file_is_detected_and_nothing_is_restored(self):
        self.make_backup()
        target = self.backup / 'settings.json'
        target.write_text('{"note": "tampered"}', encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'checksum'):
            restore_data(self.backup, self.root / 'restored')
        self.assertFalse((self.root / 'restored').exists())
        self.assertFalse((self.root / 'restored.restoring').exists())

    def test_a_missing_backup_file_is_detected(self):
        self.make_backup()
        (self.backup / 'settings.json').unlink()
        with self.assertRaisesRegex(RuntimeError, 'missing'):
            restore_data(self.backup, self.root / 'restored')
        self.assertFalse((self.root / 'restored').exists())

    def test_a_corrupt_database_is_detected_even_without_checksums(self):
        manifest = self.make_backup()
        manifest.pop('checksums')
        (self.backup / 'backup-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        (self.backup / 'energy.sqlite3').write_bytes(b'not a database' * 100)
        with self.assertRaises(Exception):
            restore_data(self.backup, self.root / 'restored')
        self.assertFalse((self.root / 'restored').exists())
        self.assertFalse((self.root / 'restored.restoring').exists())

    def test_an_older_manifest_without_checksums_still_restores_and_says_so(self):
        manifest = self.make_backup()
        manifest.pop('checksums')
        (self.backup / 'backup-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        result = restore_data(self.backup, self.root / 'restored')
        self.assertFalse(result['checksums_verified'])
        self.assertTrue((self.root / 'restored' / 'energy.sqlite3').is_file())

    def test_existing_data_is_never_overwritten(self):
        self.make_backup()
        before = (self.data / 'energy.sqlite3').read_bytes()
        with self.assertRaises(ValueError):
            restore_data(self.backup, self.data)
        occupied = self.root / 'occupied'
        occupied.mkdir()
        (occupied / 'keep.txt').write_text('mine', encoding='utf-8')
        with self.assertRaises(ValueError):
            restore_data(self.backup, occupied)
        self.assertEqual((occupied / 'keep.txt').read_text(encoding='utf-8'), 'mine')
        file_target = self.root / 'a-file'
        file_target.write_text('x', encoding='utf-8')
        with self.assertRaises(ValueError):
            restore_data(self.backup, file_target)
        self.assertEqual((self.data / 'energy.sqlite3').read_bytes(), before)

    def test_an_empty_existing_directory_is_accepted(self):
        self.make_backup()
        (self.root / 'empty').mkdir()
        restore_data(self.backup, self.root / 'empty')
        self.assertTrue((self.root / 'empty' / 'energy.sqlite3').is_file())
        self.assertFalse((self.root / 'empty.restoring').exists())

    def test_the_destination_cannot_be_inside_or_around_the_backup(self):
        self.make_backup()
        for destination in (self.backup, self.backup / 'inner', self.root):
            with self.assertRaises(ValueError, msg=str(destination)):
                restore_data(self.backup, destination)

    def test_a_directory_that_is_not_a_backup_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, 'Not a valid backup'):
            restore_data(self.data, self.root / 'restored')
        (self.backup).mkdir()
        (self.backup / 'backup-manifest.json').write_text('{"files": "x"}', encoding='utf-8')
        with self.assertRaises(RuntimeError):
            restore_data(self.backup, self.root / 'restored')

    def test_manifest_entries_cannot_point_outside_the_backup(self):
        manifest = self.make_backup()
        for name in ('../energy.sqlite3', 'sub/energy.sqlite3', '', '..', '/etc/passwd'):
            manifest['files'] = [name]
            (self.backup / 'backup-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with self.assertRaises(RuntimeError, msg=name):
                restore_data(self.backup, self.root / 'restored')
        self.assertFalse((self.root / 'restored').exists())

    def test_a_traversing_entry_never_copies_a_file_from_outside_the_backup(self):
        nested = self.root / 'b' / 'backup'
        manifest = backup_data(self.data, nested)
        (self.root / 'b' / 'outside.txt').write_text('secret', encoding='utf-8')
        manifest.pop('checksums')
        manifest['files'] = ['../outside.txt']
        (nested / 'backup-manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'invalid file name'):
            restore_data(nested, self.root / 'restored')
        self.assertFalse((self.root / 'outside.txt').exists())
        self.assertFalse((self.root / 'restored').exists())

    def test_a_file_list_that_is_not_a_list_is_refused_cleanly(self):
        for files in (5, {'a': 1}, None, 'energy.sqlite3'):
            (self.backup).mkdir(exist_ok=True)
            (self.backup / 'backup-manifest.json').write_text(json.dumps({'files': files}), encoding='utf-8')
            with self.assertRaises(RuntimeError, msg=str(files)):
                restore_data(self.backup, self.root / 'restored')

    def test_a_leftover_staging_directory_stops_the_restore_instead_of_being_reused(self):
        self.make_backup()
        (self.root / 'restored.restoring').mkdir()
        with self.assertRaises(ValueError):
            restore_data(self.backup, self.root / 'restored')


if __name__ == '__main__':
    unittest.main()
