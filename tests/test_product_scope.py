import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from server.main import create_app


class ProductScopeTests(unittest.TestCase):
    def test_home_is_energy_and_legacy_routes_are_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            app = create_app(Path(directory) / 'energy.sqlite3')
            with TestClient(app) as client:
                home = client.get('/')
                self.assertEqual(home.status_code, 200)
                self.assertIn('scenarioForm', home.text)
                self.assertNotIn('Original workspace', home.text)
                for path in ['/api/tasks', '/api/fields', '/api/map',
                             '/api/knowledge', '/api/operations', '/api/history',
                             '/static/index.html', '/static/workspace.js']:
                    self.assertEqual(client.get(path).status_code, 404, path)
                config = client.get('/api/config').json()
                self.assertEqual(config['country'], 'Seychelles')
                self.assertEqual(config['timezone'], 'Indian/Mahe')
                self.assertEqual(client.get('/energy').status_code, 200)
            self.assertFalse((Path(directory) / 'operations.sqlite3').exists())
            self.assertFalse((Path(directory) / 'fieldwork.sqlite3').exists())


if __name__ == '__main__':
    unittest.main()
