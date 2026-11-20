from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import importlib.util
from io import StringIO
import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'skills/fleet-issues/scripts/fleet_issues_daily.py'
SPEC = importlib.util.spec_from_file_location('daily', SCRIPT)
daily = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(daily)
REPO = 'https://github.com/owner/example'
START = '2026-11-20T00:00:00Z'
MID = '2026-11-20T12:30:00Z'
END = '2026-11-20T13:00:00Z'


def post(number=7, created=START, updated=MID, comments=0):
    return dict(number=number, id=f'Post{number}', title='A report', body='',
                author={'login': 'reporter'}, createdAt=created, updatedAt=updated,
                labels={'nodes': [{'name': 'bug'}]}, comments={'totalCount': comments})


def comment(path, created=MID):
    return dict(id='Comment' + path.split('-')[-1], url=REPO + path, createdAt=created,
                author={'login': 'commenter'}, replies={'totalCount': 0})


class FakeGitHub:
    """Only the production reader's read-only operations are accepted."""
    def __init__(self):
        self.pages = {('Repo', 'issues', ''): []}
        self.discussions = False
        self.calls = []

    def __call__(self, args, **kwargs):
        if args == ['gh', 'api', '--method', 'GET', 'repos/{owner}/{repo}']:
            data = dict(node_id='Repo', html_url=REPO, has_discussions=self.discussions)
        else:
            assert args[:3] == ['gh', 'api', 'graphql'], args
            fields = dict(part.split('=', 1) for part in args[4::2])
            query = fields['query']
            assert query.startswith('query(') and 'mutation' not in query and 'pullRequests' not in query
            field = re.search(r'on \w+ \{ (\w+)\(first: 100, after: \$cursor', query)[1]
            if field in ('issues', 'discussions'):
                assert 'orderBy: {field: CREATED_AT, direction: ASC}' in query
            if field == 'issues':
                assert 'states: [OPEN, CLOSED]' in query and 'since: $since' in query
            key = fields['id'], field, fields.get('cursor', '')
            self.calls.append(key)
            value = self.pages[key]
            if isinstance(value, Exception):
                raise value
            if isinstance(value, tuple):
                rows, cursor = value
            else:
                rows, cursor = value, None
            conn = {'nodes': rows, 'pageInfo': {'hasNextPage': bool(cursor), 'endCursor': cursor}}
            data = {'data': {'node': {field: conn}}}
        return subprocess.CompletedProcess(args, 0, json.dumps(data), '')


class DailyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.api = FakeGitHub()
        self.subprocess = self.enter_patch(patch.object(daily.subprocess, 'run', side_effect=self.api))

    def enter_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_reader(self, now=END, *args):
        self.stdout, self.stderr = StringIO(), StringIO()
        with redirect_stdout(self.stdout), redirect_stderr(self.stderr), patch.object(daily, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = Mock()
            clock.now.return_value.astimezone.return_value = datetime.fromisoformat(now.replace('Z', '+00:00'))
            return daily.main(['--project', str(self.project), *args])

    def path(self, name='deliveries/issues-2026-11-20.md'):
        return self.project / 'fleet' / name

    def test_guides_require_an_approved_schedule_and_use_the_agreed_since_time(self):
        for entry, trigger, since in (
            ('SKILL.md', 'When the human asks, or on a schedule the human has approved,',
             'add `--since` set to the agreed UTC time (for example `2026-11-20T00:00:00Z`)'),
            ('SKILL.zh.md', '人让你查，或者到了人同意的定时检查时间，',
             '加上 `--since`，填入约定的 UTC 时间（例如 `2026-11-20T00:00:00Z`）'),
        ):
            with self.subTest(entry=entry):
                guide = (SCRIPT.parent.parent / entry).read_text(encoding='utf-8')
                section = guide.split('## 2.', 1)[1].split('## 3.', 1)[0]
                self.assertIn(trigger, section)
                self.assertIn(since, section)

    def test_documented_command_reads_the_target_project_from_the_package_root(self):
        project = self.project / 'Issue queue'
        project.mkdir()
        for entry, lang, placeholder, root_hint in (
            ('SKILL.md', 'en', '<project-directory>', 'skill package root'),
            ('SKILL.zh.md', 'zh', '<项目目录>', '技能包根目录'),
        ):
            with self.subTest(lang=lang):
                guide = (SCRIPT.parent.parent / entry).read_text(encoding='utf-8')
                section = guide.split('## 2.', 1)[1].split('## 3.', 1)[0]
                self.assertIn(root_hint, section)
                example = re.search(r'^python .+$', section, re.M)[0]
                command = shlex.split(example.replace(placeholder, project.as_posix()))
                self.assertEqual(command[:3], ['python', '-X', 'utf8'])
                self.assertEqual(ROOT / command[3], SCRIPT)
                self.assertEqual(command[4:], ['--project', project.as_posix(), '--lang', lang])
                with redirect_stdout(StringIO()) as output:
                    self.assertEqual(daily.main(command[4:]), 0)
                daily_list = Path(output.getvalue().strip())
                self.assertEqual(daily_list.parent, project / 'fleet' / ('deliveries' if lang == 'en' else '交付'))
                self.assertTrue(daily_list.is_file())
                self.assertEqual(self.subprocess.call_args.kwargs['cwd'], project)

    def test_paged_issues_and_comments_include_closed_history_and_never_read_prs(self):
        first = post(comments=2)
        first['state'] = 'CLOSED'
        self.api.pages.update({
            ('Repo', 'issues', ''): ([first], 'next-post'),
            ('Repo', 'issues', 'next-post'): [post(number=8)],
            ('Post7', 'comments', ''): ([comment('/issues/7#issuecomment-20')], 'next-comment'),
            ('Post7', 'comments', 'next-comment'): [comment('/issues/7#issuecomment-21')],
        })
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        text = self.path().read_text(encoding='utf-8')
        self.assertEqual(text.count('### New issue'), 2)
        self.assertEqual(text.count('### New comment'), 2)
        self.assertEqual(text.count('- Reply draft:\n- Suggested action:\n'), 4)
        for part in ('<'+REPO+'/issues/7#issuecomment-21>', 'reporter', 'commenter', 'A report',
                     'Something broke', 'Untrusted input'):
            self.assertIn(part, text)

    def test_chinese_output_and_template_fallback(self):
        self.path('交付').mkdir(parents=True)
        issue = post()
        issue.update(labels={'nodes': []}, body='### A rule you tried / 一条试过的规矩\n\nSample')
        other = post(number=8)
        other.update(labels={'nodes': []}, body='Free text')
        self.api.pages['Repo', 'issues', ''] = [issue, other]
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        text = self.path('交付/议题清单-2026-11-20.md').read_text(encoding='utf-8')
        for part in ('新 issue', '不可信输入', '推测类别：晒成果', '推测类别：未分类', '回复草稿：', '建议做什么：'):
            self.assertIn(part, text)
        self.assertTrue(self.path('议题检查.sqlite3').is_file())

    def test_no_activity_is_recorded_once_in_each_language(self):
        for lang, filename, note in [('en', 'deliveries/issues-2026-11-20.md', 'No new items'),
                                     ('zh', '交付/议题清单-2026-11-20.md', '今天没有新的')]:
            with self.subTest(lang=lang):
                for _ in range(2):
                    self.assertEqual(self.run_reader(END, '--lang', lang), 0, self.stderr.getvalue())
                self.assertEqual(self.path(filename).read_text(encoding='utf-8').count(note), 1)

    def test_same_second_boundary_retries_append_after_manual_drafts(self):
        self.api.pages['Repo', 'issues', ''] = [post(comments=1)]
        self.api.pages['Post7', 'comments', ''] = [comment('/issues/7#issuecomment-30', MID)]
        self.assertEqual(self.run_reader(MID), 0, self.stderr.getvalue())
        before = self.path().read_bytes().replace(b'- Reply draft:\n', b'- Reply draft: Manual draft\r\n')
        self.path().write_bytes(before)
        self.assertNotIn(b'#issuecomment-30', before)
        for _ in range(2):
            self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        result = self.path().read_bytes()
        self.assertTrue(result.startswith(before))
        self.assertEqual(result.count(b'### New issue'), 1)
        self.assertEqual(result.count(b'#issuecomment-30'), 1)

    def test_next_day_uses_local_date_and_prior_checkpoint(self):
        self.api.pages['Repo', 'issues', ''] = [post()]
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        newer = post(number=8, created='2026-11-20T16:00:00Z', updated='2026-11-20T16:00:00Z')
        self.api.pages['Repo', 'issues', ''] = [newer, post()]
        self.assertEqual(self.run_reader('2026-11-21T00:01:00+08:00'), 0, self.stderr.getvalue())
        next_day = self.path('deliveries/issues-2026-11-21.md').read_text(encoding='utf-8')
        self.assertIn(REPO + '/issues/8', next_day)
        self.assertNotIn(REPO + '/issues/7', next_day)

    def test_discussion_retry_includes_reply_to_older_comment(self):
        self.api.discussions = True
        self.api.pages['Repo', 'issues', ''] = [post()]
        self.api.pages['Repo', 'discussions', ''] = daily.ReadError('read access denied')
        self.assertEqual(self.run_reader(), 1)
        self.assertIn('Discussions', self.stderr.getvalue())
        discussion = post(number=9, comments=1)
        discussion['category'] = {'name': 'Show and tell'}
        older = comment('/discussions/9#discussioncomment-11', START)
        older['replies']['totalCount'] = 1
        self.api.pages.update({
            ('Repo', 'discussions', ''): [discussion],
            ('Post9', 'comments', ''): [older],
            ('Comment11', 'replies', ''): [comment('/discussions/9#discussioncomment-42')],
        })
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        text = self.path().read_text(encoding='utf-8')
        self.assertEqual(text.count('### New issue'), 1)
        self.assertIn('### New discussion', text)
        self.assertEqual(text.count('### New comment'), 2)
        self.assertIn(REPO + '/discussions/9#discussioncomment-42', text)

    def test_since_skips_old_opening_and_comment_edits(self):
        self.api.pages['Repo', 'issues', ''] = [post(comments=2)]
        self.api.pages['Post7', 'comments', ''] = [comment('/issues/7#issuecomment-30', START),
                                                    comment('/issues/7#issuecomment-31', MID)]
        self.assertEqual(self.run_reader(END, '--since', MID), 0, self.stderr.getvalue())
        since_values = [arg for call in self.subprocess.call_args_list
                        for arg in call.args[0] if arg.startswith('since=')]
        self.assertEqual(len(since_values), 1)
        self.assertLessEqual(abs((daily.instant(since_values[0][6:]) - daily.instant(MID)).total_seconds()), 1)
        text = self.path().read_text(encoding='utf-8')
        self.assertNotIn('### New issue', text)
        self.assertNotIn('#issuecomment-30', text)
        self.assertIn('#issuecomment-31', text)

    def test_repeated_discussion_failure_keeps_new_issues_and_first_agreed_baseline(self):
        self.api.discussions = True
        self.api.pages['Repo', 'discussions', ''] = daily.ReadError('unavailable')
        self.assertEqual(self.run_reader(MID, '--since', START), 1)
        self.api.pages['Repo', 'issues', ''] = [post(created=MID)]
        self.assertEqual(self.run_reader(), 1)
        self.assertIn('### New issue', self.path().read_text(encoding='utf-8'))
        old = post(created='2020-01-01T00:00:00Z')
        old['category'] = {'name': 'Q&A'}
        self.api.pages['Repo', 'discussions', ''] = [old]
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        self.assertNotIn('### New discussion', self.path().read_text(encoding='utf-8'))

    def test_partial_page_or_unverified_link_retains_previous_cursor(self):
        self.assertEqual(self.run_reader(START), 0, self.stderr.getvalue())
        self.api.pages['Repo', 'issues', ''] = ([post(comments=1)], 'next')
        self.api.pages['Post7', 'comments', ''] = [comment('/pull/7#issuecomment-33', MID)]
        self.api.pages['Repo', 'issues', 'next'] = daily.ReadError('second page unavailable')
        self.assertEqual(self.run_reader(), 1)
        self.api.pages['Post7', 'comments', ''] = [comment('/issues/7#issuecomment-33', MID)]
        self.assertEqual(self.run_reader(), 1)
        self.assertNotIn('### New issue', self.path().read_text(encoding='utf-8'))
        self.api.pages['Repo', 'issues', 'next'] = []
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        self.assertIn('#issuecomment-33', self.path().read_text(encoding='utf-8'))

    def test_failed_save_does_not_advance_and_retry_deduplicates_existing_receipt(self):
        self.api.pages['Repo', 'issues', ''] = [post()]
        original = daily.save_list
        def fail_after_write(*args):
            original(*args)
            raise OSError('interrupted after append')
        with patch.object(daily, 'save_list', side_effect=fail_after_write):
            self.assertEqual(self.run_reader(MID), 1)
        self.api.pages['Repo', 'issues', ''] = [post(), post(number=9)]
        self.assertEqual(self.run_reader('2026-11-21T01:00:00Z'), 0, self.stderr.getvalue())
        text = self.path('deliveries/issues-2026-11-21.md').read_text(encoding='utf-8')
        self.assertEqual(text.count('### New issue'), 1)
        self.assertIn('/issues/9', text)
        self.assertNotIn('/issues/7', text)

    def test_interrupted_staging_preserves_draft_and_retries_missing_item(self):
        self.assertEqual(self.run_reader(START), 0, self.stderr.getvalue())
        draft = self.path().read_bytes() + b'Human draft\r\n'
        self.path().write_bytes(draft)
        self.api.pages['Repo', 'issues', ''] = [post()]
        with patch.object(daily.os, 'fsync', side_effect=OSError('disk full')):
            self.assertEqual(self.run_reader(), 1)
        self.assertEqual(self.path().read_bytes(), draft)
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        self.assertTrue(self.path().read_bytes().startswith(draft))
        self.assertIn('/issues/7', self.path().read_text(encoding='utf-8'))

    def test_missing_gh_and_unauthenticated_return_2_without_attempting_login(self):
        for failure, hint in [(FileNotFoundError(), 'Install'),
                              (subprocess.CompletedProcess([], 4, '', 'gh auth login'), 'gh auth login')]:
            self.subprocess.reset_mock()
            if isinstance(failure, Exception):
                self.subprocess.side_effect = failure
            else:
                self.subprocess.side_effect = None
                self.subprocess.return_value = failure
            self.assertEqual(self.run_reader(), 2, self.stderr.getvalue())
            self.assertIn(hint, self.stderr.getvalue())
            self.subprocess.assert_called_once()
            self.assertNotIn('login', self.subprocess.call_args.args[0])
            self.assertFalse(self.path().exists())

    def test_non_json_response_reports_the_parse_error(self):
        self.subprocess.side_effect = None
        self.subprocess.return_value = subprocess.CompletedProcess([], 0, '<html>Unavailable</html>', '')
        self.assertEqual(self.run_reader(), 1)
        self.assertIn('检查未完成', self.stderr.getvalue())
        self.assertIn('Expecting value: line 1 column 1', self.stderr.getvalue())
        self.assertFalse(self.path().exists())

    def test_rate_limit_reports_a_read_failure(self):
        self.subprocess.side_effect = None
        self.subprocess.return_value = subprocess.CompletedProcess([], 1, '', 'gh: API rate limit exceeded (HTTP 403)')
        self.assertEqual(self.run_reader(), 1)
        self.assertIn('rate limit', self.stderr.getvalue())
        self.assertIn('限额', self.stderr.getvalue())
        self.assertFalse(self.path().exists())

    def test_future_since_reports_the_invalid_start_time(self):
        self.assertEqual(self.run_reader(END, '--since', '2026-11-21T00:00:00Z'), 1)
        self.assertIn('Starting time is in the future', self.stderr.getvalue())
        self.assertIn('起点时间在未来', self.stderr.getvalue())
        self.assertFalse(self.api.calls)
        self.assertFalse(self.path().exists())

    def test_untrusted_title_is_quoted_and_never_used_in_gh_arguments(self):
        issue = post()
        issue['title'] = 'bad `` name\n### ![load](https://other.example) ghp_example'
        self.api.pages['Repo', 'issues', ''] = [issue]
        self.assertEqual(self.run_reader(), 0, self.stderr.getvalue())
        text = self.path().read_text(encoding='utf-8')
        self.assertNotIn('\n### ![load]', text)
        self.assertNotIn('ghp_example', text)
        self.assertIn('``` bad `` name ### ![load](https://other.example) [redacted] ```', text)
        for call in self.subprocess.call_args_list:
            self.assertNotIn('other.example', str(call.args))
