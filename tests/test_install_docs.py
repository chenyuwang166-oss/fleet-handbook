from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLONE = 'git clone https://github.com/chenyuwang166-oss/fleet-handbook.git "$HOME/fleet-handbook"'
INSTALL = 'python "$HOME/fleet-handbook/install.py" --lang {lang} --host all --project .'


class InstallDocsTests(unittest.TestCase):
    def test_separate_commands(self):
        for name, lang in (('README.md', 'en'), ('README.zh-CN.md', 'zh')):
            install = INSTALL.format(lang=lang)
            for path in (ROOT / name, ROOT / 'install' / name):
                with self.subTest(path=path.relative_to(ROOT)):
                    text = path.read_text(encoding='utf-8')
                    self.assertIn(f'```bash\n{CLONE}\n{install}\n```', text)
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

    def test_no_tilde_path(self):
        for name in ('README.md', 'README.zh-CN.md', 'install/README.md',
                     'install/README.zh-CN.md', 'AGENTS.md'):
            with self.subTest(name=name):
                self.assertNotIn('~' + '/fleet-handbook', (ROOT / name).read_text(encoding='utf-8'))

    def test_agents_clone(self):
        text = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
        for lead in ('If the handbook has not been cloned, run', '还没克隆手册，就运行'):
            with self.subTest(lead=lead):
                self.assertIn(f'{lead} `{CLONE}`', text)

    def test_another_project(self):
        for name, lang, lead in (
            ('README.md', 'en', 'To install them in another project later, open that project and run'),
            ('README.zh-CN.md', 'zh', '以后给别的项目装，在那个项目里运行'),
        ):
            with self.subTest(name=name):
                self.assertIn(f'{lead} `{INSTALL.format(lang=lang)}`', (ROOT / name).read_text(encoding='utf-8'))

    def test_powershell(self):
        for name, wording in (
            ('README.md', 'run this in Git Bash or PowerShell, or in a terminal on macOS or Linux.'),
            ('README.zh-CN.md', '用 Git Bash、PowerShell、macOS 或 Linux 终端运行下面的命令'),
            ('install/README.md', 'in Git Bash or PowerShell, or in a terminal on macOS or Linux:'),
            ('install/README.zh-CN.md', '用 Git Bash、PowerShell、macOS 或 Linux 终端运行：'),
        ):
            with self.subTest(name=name):
                self.assertIn(wording, (ROOT / name).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
