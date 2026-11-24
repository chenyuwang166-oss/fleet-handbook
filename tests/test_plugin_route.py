import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class PluginRouteTests(unittest.TestCase):
    def setUp(self):
        manifests = ROOT / '.claude-plugin'
        self.plugin = json.loads((manifests / 'plugin.json').read_text(encoding='utf-8'))
        self.marketplace = json.loads((manifests / 'marketplace.json').read_text(encoding='utf-8'))

    def test_author_matches_owner(self):
        self.assertEqual(self.plugin['author']['name'], self.marketplace['owner']['name'])

    def test_descriptions_match(self):
        self.assertEqual(self.marketplace['description'], self.plugin['description'])


if __name__ == '__main__':
    unittest.main()
