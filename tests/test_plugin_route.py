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

    def test_bilingual_results(self):
        def results(filename):
            text = (ROOT / filename).read_text(encoding='utf-8')
            table = next(block for block in text.split('\n\n') if block.startswith('|'))
            return [row.rstrip('|').rsplit('|', 1)[-1].strip() for row in table.splitlines()[2:]]

        english = results('TESTING.md')
        chinese = results('TESTING.zh-CN.md')
        self.assertEqual(len(english), len(chinese))
        for row, (en, zh) in enumerate(zip(english, chinese), 1):
            with self.subTest(row=row):
                self.assertEqual(en == 'Ran end to end', zh == '实测跑通')
        self.assertIn(('Installed (no task run)', '装上了，没跑任务'), list(zip(english, chinese)))


if __name__ == '__main__':
    unittest.main()
