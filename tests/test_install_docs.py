from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class InstallDocsTests(unittest.TestCase):
    def test_separate_commands(self):
        clone = 'git clone https://github.com/chenyuwang166-oss/fleet-handbook.git ~/fleet-handbook'
        for name, lang in (('README.md', 'en'), ('README.zh-CN.md', 'zh')):
            install = f'python ~/fleet-handbook/install.py --lang {lang} --host all --project .'
            for path in (ROOT / name, ROOT / 'install' / name):
                with self.subTest(path=path.relative_to(ROOT)):
                    text = path.read_text(encoding='utf-8')
                    self.assertIn(f'```bash\n{clone}\n{install}\n```', text)
                    self.assertNotIn('&& python', text)
                    for line in text.splitlines():
                        if 'git clone' in line:
                            self.assertNotIn('install.py', line)

    def test_python3_note(self):
        for name, note in (
            ('README.md', 'If your system has only `python3`, use it in place of `python`.'),
            ('README.zh-CN.md', '系统里只有 `python3` 的，把 `python` 换成 `python3`。'),
        ):
            with self.subTest(name=name):
                self.assertIn(note, (ROOT / name).read_text(encoding='utf-8'))
                self.assertIn(note, (ROOT / 'install' / name).read_text(encoding='utf-8'))

    def test_no_after_and(self):
        for name, wording in (('README.md', 'after `&&`'), ('README.zh-CN.md', '`&&` 后')):
            with self.subTest(name=name):
                self.assertNotIn(wording, (ROOT / 'install' / name).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
