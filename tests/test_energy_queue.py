"""Overlapping calculations wait for each other instead of failing immediately."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import server.energy as energy
from server.energy import EnergyService
from test_energy import packet


def finished(stdout):
    return SimpleNamespace(returncode=0, stdout=json.dumps(stdout), stderr='')


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name) / 'research'
        root.mkdir()
        (root / 'runtime.py').write_text('')
        (root / 'operating_windows.json').write_text('[{"name":"amitie_07_04"}]')
        python = Path(self.temp.name) / 'python.exe'
        python.write_text('')
        self.service = EnergyService(Path(self.temp.name) / 'energy.sqlite3', root=root)
        self.service.python = python

    def test_a_second_calculation_waits_and_then_succeeds(self):
        release = threading.Event()
        started = threading.Event()
        calls = []

        def slow(*args, **kwargs):
            calls.append(time.monotonic())
            if len(calls) == 1:
                started.set()
                release.wait(5)
            return finished(packet())

        outcome = {}

        def request(name):
            try:
                outcome[name] = self.service.calculate('alice', {'case_id': 'amitie_07_04'})['id']
            except Exception as error:  # the test reports what happened instead of hiding it
                outcome[name] = error

        with patch('server.energy.subprocess.run', side_effect=slow):
            first = threading.Thread(target=request, args=('first',))
            second = threading.Thread(target=request, args=('second',))
            first.start()
            self.assertTrue(started.wait(5))
            second.start()
            time.sleep(0.3)
            self.assertNotIn('second', outcome, 'the second request must be waiting, not failed')
            release.set()
            first.join(5)
            second.join(5)
        self.assertEqual(len(calls), 2)
        self.assertIsInstance(outcome['first'], str)
        self.assertIsInstance(outcome['second'], str, outcome.get('second'))
        self.assertNotEqual(outcome['first'], outcome['second'])

    def test_waiting_has_a_limit_and_then_reports_busy(self):
        release = threading.Event()
        started = threading.Event()

        def stuck(*args, **kwargs):
            started.set()
            release.wait(5)
            return finished(packet())

        holder = {}
        with patch('server.energy.subprocess.run', side_effect=stuck), patch.object(energy, 'QUEUE_WAIT_SECONDS', 0.3):
            first = threading.Thread(target=lambda: holder.setdefault('first', self.service.calculate('alice', {'case_id': 'amitie_07_04'})))
            first.start()
            self.assertTrue(started.wait(5))
            began = time.monotonic()
            with self.assertRaises(RuntimeError) as context:
                self.service.calculate('alice', {'case_id': 'amitie_07_04'})
            waited = time.monotonic() - began
            release.set()
            first.join(5)
        self.assertIn('busy', str(context.exception).lower())
        self.assertGreaterEqual(waited, 0.25)
        self.assertLess(waited, 2.0)

    def test_the_lock_is_released_after_a_failed_calculation(self):
        with patch('server.energy.subprocess.run', return_value=SimpleNamespace(returncode=2, stdout='', stderr='')):
            with self.assertRaises(RuntimeError):
                self.service.calculate('alice', {'case_id': 'amitie_07_04'})
        with patch('server.energy.subprocess.run', return_value=finished(packet())):
            self.assertTrue(self.service.calculate('alice', {'case_id': 'amitie_07_04'})['id'])


if __name__ == '__main__':
    unittest.main()
