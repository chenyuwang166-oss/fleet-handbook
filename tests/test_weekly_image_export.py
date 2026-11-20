"""Check the PNG download exposed by the weekly card's normal CLI."""
from pathlib import Path
import subprocess
import sys
import unittest

from temp_support import temporary_directory
from test_fleet_weekly import Page, SCRIPT, project_records


class WeeklyImageExportTests(unittest.TestCase):
    def test_guides_show_the_download_filename_in_field_order(self):
        for entry, pattern in (
            ('SKILL.md', 'fleet-weekly-<project-folder>-<language>-<week-ending-date>.png'),
            ('SKILL.zh.md', 'fleet-weekly-<项目文件夹名>-<语言>-<周报截止日期>.png'),
        ):
            with self.subTest(entry=entry):
                guide = (SCRIPT.parents[1] / entry).read_text(encoding='utf-8')
                self.assertIn(f'`{pattern}`', guide)

    def test_download_name_and_mobile_hint_for_both_languages(self):
        for lang, hint in [('en', 'On a phone, press and hold the image to save it.'), ('zh', '长按')]:
            with self.subTest(lang=lang), temporary_directory() as directory:
                project = Path(directory) / '星舰 & Fleet'
                words = project_records(project, lang)
                run = subprocess.run(
                    [sys.executable, '-I', '-B', str(SCRIPT), '--project', '.',
                     '--today', '2026-11-25'], cwd=project, capture_output=True,
                    encoding='utf-8', timeout=10)
                self.assertEqual(run.returncode, 0, run.stderr)
                page = Page((project / 'fleet' / words['output']).read_text(encoding='utf-8'))
                button, = [attrs for tag, attrs in page.tags if tag == 'button']
                self.assertEqual(button['data-filename'],
                                 f'fleet-weekly-星舰 & Fleet-{lang}-2026-11-25.png')
                self.assertEqual(page.text_in('save-image'), words['save'])
                self.assertTrue(any(hint in line for line in page.texts))
                self.assertIn(project.name, page.text_in('share-card'))
