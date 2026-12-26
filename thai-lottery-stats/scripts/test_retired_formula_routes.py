"""Retired formula routes stay out of the API; the surviving routes stay in.

Synthetic only: reads the FastAPI app's OpenAPI schema without touching data,
cache files, or the production database.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main  # noqa: E402


class RetiredFormulaRoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = main.app.openapi()
        cls.paths = cls.schema.get('paths', {})

    def test_retired_formula_prefixes_are_absent(self):
        for prefix in ('/api/fano/', '/api/rll/', '/api/astra/'):
            matches = [path for path in self.paths if path.startswith(prefix)]
            self.assertEqual(matches, [], f'retired route prefix still registered: {prefix}')

    def test_retired_specific_routes_are_absent(self):
        for path in ('/api/predict/astra', '/api/predict/astra-sigma',
                     '/api/first-prize/experiment'):
            self.assertNotIn(path, self.paths)

    def test_surviving_routes_are_registered(self):
        expected = {
            '/api/llm-god/v10': {'get'},
            '/api/llm-god/live': {'get'},
            '/api/refresh': {'post'},
            '/api/first-prize': {'get'},
            '/api/first-prize/register': {'post'},
        }
        for path, methods in expected.items():
            self.assertIn(path, self.paths)
            declared = {method.lower() for method in self.schema['paths'][path]}
            self.assertTrue(methods.issubset(declared), f'{path} missing {methods}')


if __name__ == '__main__':
    unittest.main(verbosity=2)
