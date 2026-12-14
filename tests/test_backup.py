import tempfile
import unittest
from pathlib import Path
import sqlite3
from contextlib import closing
from server.backup import backup_data


class BackupTests(unittest.TestCase):
    def test_backup_contains_committed_data_and_leaves_original_usable(self):
        with tempfile.TemporaryDirectory() as temp:
            source, destination = Path(temp)/'data', Path(temp)/'backup'
            source.mkdir()
            with closing(sqlite3.connect(source/'energy.sqlite3')) as db:
                db.execute('CREATE TABLE sample(id INTEGER)')
                db.execute('INSERT INTO sample VALUES(7)')
                db.commit()
                report = backup_data(source, destination)
                self.assertEqual(db.execute('SELECT id FROM sample').fetchone()[0], 7)
            with closing(sqlite3.connect(destination/'energy.sqlite3')) as copied:
                self.assertEqual(copied.execute('SELECT id FROM sample').fetchone()[0], 7)
            self.assertIn('energy.sqlite3', report['files'])
