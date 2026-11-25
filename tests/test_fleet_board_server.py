import base64
from contextlib import contextmanager
import hashlib
import http.client
from http.cookies import SimpleCookie
import importlib.util
import json
import os
from pathlib import Path
from queue import Queue
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from test_fleet_board import LANGUAGES, PageText, ROOT, TODAY, board, make_project, write, write_task
from test_fleet_events import (
    CRITERION, approval_payload, dispatch_payload, events, execution_payload, snapshot, write_recorded_approval,
)


SCRIPT = ROOT / 'skills/fleet-chart/scripts/fleet_board_server.py'
spec = importlib.util.spec_from_file_location('fleet_board_server', SCRIPT)
server_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server_module)

TASK = 'report'
STAMP = TODAY.isoformat() + 'T10:00:00+00:00'


class ProjectCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name) / 'project'
        self.project.mkdir()

    def add(self, kind, parent, actor, payload, task=TASK, **kwargs):
        head = events.read_task(self.project, task)['head']
        result = events.append_event(self.project, task, kind, parent, head, actor,
                                     payload, occurred_at=STAMP, **kwargs)
        self.assertEqual(result['status'], 'created', result)
        return result['receipt']

    def freeze(self, case, task=TASK):
        head = events.read_task(self.project, task)['head']
        return self.add('context_frozen', None if head == 'root' else head,
                        'Coordinator', snapshot(case), task=task)['event_id']

    def request_review(self, case, category='direction', role='human', task=TASK):
        return self.add('approval_requested', self.freeze(case, task), 'Coordinator',
                        approval_payload(case, category, role), task=task)['event_id']

    def archived_request(self, case, category='internal_review_only', **metadata):
        payload = dict(case_id=case, request_id=case, action_class=category,
                       options=['approve', 'reject', 'return'], authorized_role='human',
                       recommendation='approve', reason='Ready for review', subject_ref='report.md',
                       policy_ref='policy.md', due_at=None, default_action=None)
        return write_recorded_approval(self.project, TASK, 'approval_requested', self.freeze(case),
                                       'Coordinator', payload, **metadata)['event_id']

    def dispatch(self):
        words = LANGUAGES['zh']
        relative = write_task(self.project, words, words['facts'][5], 'Draft the report.',
                              filename='report.md', title='Draft report')
        payload = dict(dispatch_payload(), brief_ref='fleet/' + relative, item_ids=['report'])
        return self.add('task_dispatched', self.freeze('assign'), 'Coordinator', payload)['event_id']

    def submit(self, parent, revision='1', root_id='project', roots=None, *, filename=None, data=None):
        root = self.project if root_id == 'project' else roots[root_id]
        name = 'originals/' + (filename or 'report-' + revision + '.txt')
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(('Report revision ' + revision).encode() if data is None else data)
        write(self.project, 'receipt.txt', 'Delivery receipt ' + revision)
        return self.add('delivery_submitted', parent, 'Writer', {
            'revision': revision, 'artifact_refs': [dict(item_id='report', path=name, root_id=root_id)],
            'receipt_ref': 'receipt.txt', 'notes_ref': 'notes.md'}, roots=roots)

    def accept(self, delivery, outcome):
        delivery_id = delivery['event_id']
        revision = delivery['payload']['revision']
        received = self.add('delivery_received', delivery_id, 'Receiver', {'receiver_role': 'Receiver'})
        review = self.add('review_recorded', delivery_id, 'Reviewer', {
            'reviewer': 'Reviewer', 'provider': 'Provider B', 'verdict': outcome,
            'checks': ['Compared source table ' + revision], 'review_ref': 'review.md'})
        case = 'decision-' + revision
        self.freeze(case)
        decision = dict(case_id=case, review_id=review['event_id'], decision=outcome,
                        reason='Checked revision ' + revision, next_role='Archive', action='archive',
                        revision=revision)
        if outcome == 'returned':
            decision.update(action='revise', next_role='Writer', unmet_criteria=[CRITERION])
        return self.add('acceptance_decided', received['event_id'], 'Editor', decision)


class BoardProjectionTests(ProjectCase):
    def test_quoted_request_markers_merge_with_the_event_card(self):
        self.request_review('choose-direction')
        for quote_char in ('"', "'", '`', ''):
            with self.subTest(quote=quote_char):
                write(self.project, 'AGENTS.md', '## Decisions needed\n'
                      '- Original reminder (request_id: {0}choose-direction{0})\n'
                      '- Separate reminder (request_id: {0}other-direction{0})\n'.format(quote_char))
                waiting = PageText(board.render(self.project, 'en', TODAY)).section('waiting').text
                self.assertIn('choose-direction', waiting)
                self.assertNotIn('Original reminder', waiting)
                self.assertIn('Separate reminder', waiting)

    def test_zero_event_pages_match_original_utf8_bytes(self):
        # Recorded from the original renderer with this bilingual fixture and fixed date.
        expected = {'zh': '2477fc25d801b7dcf38fdd2e0dd7917d3aaaf36d45576944635820770240f1d3',
                    'en': '1d006cb0979494b43b03c03306d793ac13e665f5c01bf28e4b020f2b9fafba7a'}
        for lang, checksum in expected.items():
            with self.subTest(lang=lang):
                project = self.project / lang
                make_project(project, lang)
                page = board.render(project, lang, TODAY)
                self.assertEqual(hashlib.sha256(page.encode('utf-8')).hexdigest(), checksum)

    def test_lifecycle_merges_with_brief_and_preserves_both_deliveries(self):
        dispatch = self.dispatch()
        run = dict(run_id='draft', provider='Provider A', model='General model',
                   effort='high', log_ref='run.log')
        started = self.add('run_started', dispatch, 'Writer', run)
        self.add('run_finished', started['event_id'], 'Writer', dict(run, exit_status=0, outcome='Ready'))
        first = self.submit(dispatch)
        page = PageText(board.render(self.project, 'zh', TODAY))
        self.assertEqual([node.attrs['id'] for node in page.root.nodes() if node.tag == 'section'],
                         ['waiting', 'active', 'done', 'people'])
        self.assertIn('已交，待签收', page.section('active').text)
        self.assertEqual(len(page.rows), 1)
        returned = self.accept(first, 'returned')
        self.assertIn('退回', PageText(board.render(self.project, 'zh', TODAY)).section('active').text)
        second = self.submit(returned['event_id'], '2')
        passed = self.accept(second, 'passed')
        claim = self.add('handoff_claimed', passed['event_id'], 'Archive',
                         dict(handoff_id=events.handoff_id(passed), receiver_role='Archive'))
        self.add('followup_completed', claim['event_id'], 'Archive', {'result_ref': 'record.md'})
        page = PageText(board.render(self.project, 'zh', TODAY))
        self.assertEqual(len(page.rows), 1)
        self.assertIn('做成了', page.section('done').text)
        self.assertTrue(any('data-task' in row.attrs for row in page.section('done').nodes()))
        for lang in ('en', 'zh'):
            with self.subTest(lang=lang):
                details = PageText(board.render_view(self.project, 'task', lang, task_id=TASK)).text
                for value in ('Prepare the report', 'Writer', 'Reviewer', 'Editor', CRITERION, 'Archive',
                              'Checked revision 1', 'Checked revision 2',
                              first['payload']['artifact_refs'][0]['sha256'],
                              second['payload']['artifact_refs'][0]['sha256']):
                    self.assertIn(value, details)
        later = PageText(board.render(self.project, 'zh', '2026-11-24'))
        self.assertFalse(any('data-task' in n.attrs for n in later.section('done').nodes()))

    def test_next_role_shows_each_blocking_request_and_outcome(self):
        self.accept(self.submit(self.dispatch()), 'passed')
        request = self.request_review('direction')
        page = PageText(board.render(self.project, 'zh', TODAY))
        self.assertIn('等批复 · direction', page.section('done').text)
        write_recorded_approval(self.project, TASK, 'approval_decided', request, 'human',
                               dict(case_id='direction', choice='approve', reason='Checked'),
                               actor_source='execution_session', identity_status='unverified')
        self.assertNotIn('下一岗暂不能签领', PageText(board.render(self.project, 'zh', TODAY)).text)

        for choice in ('reject', 'return', 'hold', 'escalate'):
            case = 'request-' + choice
            payload = approval_payload(case, 'direction')
            if choice in ('hold', 'escalate'):
                payload.update(default_action=choice, due_at='2000-01-01T00:00:00Z')
            parent = self.add('approval_requested', self.freeze(case), 'Coordinator', payload)['event_id']
            if choice in ('hold', 'escalate'):
                self.add('default_applied', parent, 'Coordinator', dict(action=choice))
            else:
                write_recorded_approval(self.project, TASK, 'approval_decided', parent, 'human',
                                       dict(case_id=case, choice=choice, reason='Checked'),
                                       actor_source='execution_session', identity_status='unverified')
        self.request_review('choose-direction')
        for lang, reasons in (
                ('zh', ('请示已被拒绝', '请示已被退回', '超期默认暂缓', '超期默认上报', '等批复')),
                ('en', ('Request rejected', 'Request returned', 'Default hold after expiry',
                        'Default escalation after expiry', 'Awaiting approval'))):
            with self.subTest(lang=lang):
                # An open handoff remains visible after acceptance leaves the seven-day window.
                old = PageText(board.render(self.project, lang, '2026-11-25'))
                task = PageText(board.render_view(self.project, 'task', lang, task_id=TASK))
                ids = ('request-reject', 'request-return', 'request-hold', 'request-escalate', 'choose-direction')
                for visible in (old.section('active').text, task.text):
                    self.assertIn('Archive', visible)
                    for reason, request_id in zip(reasons, ids):
                        self.assertIn(reason + ' · ' + request_id, visible)

    def test_offline_inbox_and_status_line_are_read_only(self):
        self.request_review('choose-direction')
        self.request_review('send-report', 'external_send')
        before = {p: p.read_bytes() for p in self.project.rglob('*') if p.is_file()}
        page = PageText(board.render(self.project, 'zh', TODAY))
        waiting = page.section('waiting')
        for value in ('choose-direction', 'send-report', '会话'):
            self.assertIn(value, waiting.text)
        self.assertNotIn('起本机服务后才能在这里批', waiting.text)
        self.assertFalse(any(n.tag == 'button' for n in page.root.nodes()))
        self.assertIn('2', board.status_line(self.project, 'zh', TODAY))
        self.assertEqual(before, {p: p.read_bytes() for p in self.project.rglob('*') if p.is_file()})


class BoardServerTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.reference = self.project.parent / 'reference'
        self.reference.mkdir()
        self.start_server()
        self.addCleanup(self.close_server)

    def start_server(self):
        self.server = server_module.create_server(self.project, port=0, lang='zh',
                                                 roots={'reference': self.reference})
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02})
        self.thread.start()
        self.host, self.port = self.server.server_address
        self.origin = 'http://{}:{}'.format(self.host, self.port)
        self.cookie = ''
        self.csrf = ''

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(self.server.socket.fileno(), -1)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.25)
            self.assertNotEqual(probe.connect_ex((self.host, self.port)), 0)

    def http(self, method, path, data=None, headers=None, form=False):
        request_headers = {}
        if self.cookie:
            request_headers['Cookie'] = self.cookie
        body = None
        if data is not None:
            if form:
                request_headers['Content-Type'] = 'application/x-www-form-urlencoded'
                body = urlencode(data).encode('ascii')
            else:
                request_headers['Content-Type'] = 'application/json'
                body = json.dumps(data).encode('utf-8')
        request_headers.update(headers or {})
        connection = http.client.HTTPConnection(self.host, self.port, timeout=5)
        try:
            connection.request(method, path, body, request_headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def login_form(self):
        status, _, body = self.http('GET', '/')
        self.assertEqual(status, 200)
        self.assertNotIn(self.server.passcode.encode(), body)
        form = PageText(body.decode()).root
        return next(n.attrs['value'] for n in form.nodes() if n.attrs.get('name') == 'csrf_token')

    def login(self):
        data = {'passcode': self.server.passcode, 'csrf_token': self.login_form()}
        status, headers, body = self.http('POST', '/session', data, {'Origin': self.origin})
        self.assertEqual(status, 200, body)
        self.assertNotIn(data['passcode'].encode(), body)
        cookie = headers['Set-Cookie']
        self.assertIn('httponly', cookie.lower())
        self.assertIn('samesite=strict', cookie.lower())
        self.cookie = cookie.split(';')[0]
        self.csrf = json.loads(body)['csrf_token']
        self.assertTrue(self.csrf)
        return data

    def decision_path(self, request):
        return '/requests/' + request + '/decision'

    def decision(self, request, choice='approve', base_rev=None):
        head = events.read_task(self.project, TASK)['head'] if base_rev is None else base_rev
        data = dict(choice=choice, reason='Checked the brief', csrf_token=self.csrf, base_rev=head)
        return self.http('POST', self.decision_path(request), data, {'Origin': self.origin})

    def records(self):
        state = events.read_task(self.project, TASK)
        self.assertIsNone(state['error'])
        return state['events']

    def test_listener_and_once_only_login(self):
        self.assertEqual(self.server.socket.family, socket.AF_INET)
        self.assertEqual(self.server.socket.getsockname()[0], '127.0.0.1')
        for path in ('/tasks/report', '/inbox', '/watch', '/artifacts/report'):
            self.assertEqual(self.http('GET', path)[0], 401)
        token = self.login_form()
        for credential in ({}, {'passcode': 'incorrect'}):
            data = dict(credential, csrf_token=token)
            self.assertIn(self.http('POST', '/session', data, {'Origin': self.origin})[0], (400, 401, 403))
        ok = dict(passcode=self.server.passcode, csrf_token=token)
        self.assertIn(self.http('POST', '/session', ok, {'Origin': 'http://example.invalid'})[0], (400, 403))
        self.assertIn(self.http('POST', '/session', {'passcode': self.server.passcode},
                                {'Origin': self.origin})[0], (400, 403))
        creds = self.login()
        self.assertEqual(self.http('GET', '/watch')[0], 200)
        self.assertIn(self.http('POST', '/session', creds, {'Origin': self.origin})[0], (400, 401, 403))

    def test_printed_fragment_link_exchanges_and_opens_read_only_inbox(self):
        request = self.request_review('choose-direction')
        process = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', str(SCRIPT),
                                    '--project', str(self.project)],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        ready = Queue()
        reader = threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            link = urlsplit(ready.get(timeout=10).decode().strip())
            self.assertEqual((link.scheme, link.hostname, link.path, link.query),
                             ('http', '127.0.0.1', '/', ''))
            self.assertGreater(link.port, 0)
            code, = parse_qs(link.fragment)['login']
            with patch.object(self, 'port', link.port), patch.object(self, 'origin', 'http://' + link.netloc):
                self.check_link_exchange(link, code, request)
        finally:
            process.terminate()
            process.wait(timeout=10)
            reader.join(5)
            output, errors = process.communicate(timeout=5)
        self.assertNotIn(code.encode(), output + errors)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.25)
            self.assertNotEqual(probe.connect_ex((link.hostname, link.port)), 0)

    def check_link_exchange(self, link, code, request):
        status, headers, body = self.http('GET', link.path)
        self.assertEqual(status, 200)
        self.assertNotIn(code.encode(), body)
        script = re.search(rb'<script>(.*?)</script>', body, re.S)[1]
        script_hash = base64.b64encode(hashlib.sha256(script).digest()).decode()
        self.assertIn("script-src 'sha256-{}'".format(script_hash), headers['Content-Security-Policy'])
        self.assertIn("connect-src 'self'", headers['Content-Security-Policy'])
        for operation in (b'location.hash', b"fetch('/session'", b'history.replaceState'):
            self.assertIn(operation, script)
        form = PageText(body.decode()).root
        challenge = next(n.attrs['value'] for n in form.nodes() if n.attrs.get('name') == 'csrf_token')
        fields = dict(passcode=code, csrf_token=challenge)
        status, headers, reply = self.http('POST', '/session', fields, {'Origin': self.origin})
        self.assertEqual(status, 200)
        self.assertNotIn(code.encode(), reply)
        self.cookie = headers['Set-Cookie'].split(';')[0]
        self.csrf = json.loads(reply)['csrf_token']
        _, _, board_page = self.http('GET', link.path)
        self.assertIn(script, board_page)
        self.assertNotIn(b'http-equiv="Content-Security-Policy"', board_page)
        self.assertEqual(self.http('POST', '/session', fields, {'Origin': self.origin})[0], 403)
        status, _, inbox = self.http('GET', '/inbox')
        self.assertEqual(status, 200)
        self.assertIn(b'choose-direction', inbox)
        self.assertEqual(self.decision(request)[0], 403)
        self.assertEqual(self.records()[-1]['event_id'], request)

    def test_unused_link_expires_after_half_an_hour(self):
        fields = dict(passcode=self.server.passcode, csrf_token=self.login_form())
        now = time.monotonic()
        self.assertLessEqual(self.server.passcode_expires, now + 1800)
        self.assertGreater(self.server.passcode_expires, now + 1790)
        with patch.object(server_module, 'time') as clock:
            clock.monotonic.return_value = self.server.passcode_expires
            self.assertEqual(self.http('POST', '/session', fields, {'Origin': self.origin})[0], 403)
            self.assertNotIn(b'name="passcode"', self.http('GET', '/')[2])
        self.assertIsNone(self.server.session_key)

    def test_restart_invalidates_previous_link_and_session(self):
        old_fields = self.login()
        old_session = self.cookie.split('=', 1)[1]
        self.close_server()
        self.start_server()
        self.cookie = self.server.cookie_name + '=' + old_session
        self.assertEqual(self.http('GET', '/inbox')[0], 401)
        self.cookie = ''
        old_fields['csrf_token'] = self.login_form()
        self.assertNotEqual(old_fields['passcode'], self.server.passcode)
        self.assertEqual(self.http('POST', '/session', old_fields, {'Origin': self.origin})[0], 403)
        self.login()
        self.assertEqual(self.http('GET', '/inbox')[0], 200)

    def test_host_origin_and_csrf_checks_precede_decision(self):
        request = self.request_review('choose-direction')
        self.login()
        url = self.decision_path(request)
        data = dict(choice='approve', reason='Checked the brief', csrf_token=self.csrf, base_rev=request)
        self.assertIn(self.http('GET', '/', headers={'Host': 'example.invalid'})[0], (400, 403, 421))
        for header in ({}, {'Origin': 'http://example.invalid'},
                       {'Origin': 'null'}, {'Origin': self.origin, 'Host': 'example.invalid'}):
            with self.subTest(header=header):
                self.assertIn(self.http('POST', url, data, header)[0], (400, 403, 421))
        for fields in ({'choice': 'approve', 'reason': 'Checked', 'base_rev': request},
                       dict(data, csrf_token='incorrect')):
            self.assertIn(self.http('POST', url, fields, {'Origin': self.origin})[0], (400, 403))
        self.cookie = ''
        self.assertIn(self.http('POST', url, data, {'Origin': self.origin})[0], (401, 403))
        self.assertEqual(self.records()[-1]['event_id'], request)

    def test_current_and_stale_decision_forms_are_both_denied(self):
        request = self.request_review('choose-direction')
        latest = self.request_review('choose-scope')
        self.login()
        for base in (request, latest):
            with self.subTest(base=base):
                self.assertEqual(self.decision(request, base_rev=base)[0], 403)
                self.assertEqual(self.records()[-1]['event_id'], latest)

    def test_business_and_event_ids_cannot_write_across_tasks(self):
        self.login()
        name = '选择方向'
        first = self.request_review(name)
        second = self.request_review(name, task='summary')
        for route, head in ((first, first), (second, second), (quote(name, safe=''), second)):
            with self.subTest(route=route):
                self.assertEqual(self.decision(route, base_rev=head)[0], 403)
        for task, head in ((TASK, first), ('summary', second)):
            self.assertEqual(events.read_task(self.project, task)['head'], head)
            self.assertIn(name, PageText(self.http('GET', '/tasks/' + task)[2].decode()).text)

    def test_browser_forms_and_session_expiry(self):
        request = self.request_review('choose-direction')
        self.assertEqual(self.http('GET', '/')[1]['Referrer-Policy'], 'same-origin')
        status, headers, _ = self.http('POST', '/session',
                                       {'passcode': self.server.passcode, 'csrf_token': self.login_form()},
                                       {'Origin': self.origin}, form=True)
        self.assertEqual((status, headers['Location']), (303, '/'))
        cookie = SimpleCookie(headers['Set-Cookie'])
        lifetime = int(next(iter(cookie.values()))['max-age'])
        self.assertEqual(lifetime, 30 * 60)
        self.cookie = headers['Set-Cookie'].split(';')[0]
        status, headers, page = self.http('GET', headers['Location'])
        self.assertEqual(status, 200)
        self.assertEqual(headers['Referrer-Policy'], 'same-origin')
        self.assertNotIn(self.decision_path(request).encode(), page)
        fields = dict(choice='approve', reason='Checked the brief', csrf_token=self.server.csrf, base_rev=request)
        status, _, _ = self.http('POST', self.decision_path(request), fields, {'Origin': self.origin}, form=True)
        self.assertEqual(status, 403)
        now = time.monotonic()
        with patch.object(server_module, 'time') as clock:
            clock.monotonic.return_value = now + lifetime + 1
            self.assertEqual(self.http('GET', '/inbox')[0], 401)
            self.assertEqual(self.http('POST', self.decision_path(request), fields,
                                       {'Origin': self.origin}, form=True)[0], 401)

    def test_other_writes_are_unavailable(self):
        request = self.request_review('choose-direction')
        self.login()
        data = {'csrf_token': self.csrf}
        for suffix in ('dispatch', 'submit', 'receive', 'review', 'accept', 'execution-receipt'):
            for url in ('/' + suffix, '/tasks/report/' + suffix):
                with self.subTest(url=url):
                    self.assertIn(self.http('POST', url, data, {'Origin': self.origin})[0], (404, 405))
        for method in ('PUT', 'DELETE', 'PATCH'):
            with self.subTest(method=method):
                self.assertIn(self.http(method, self.decision_path(request), data,
                                        {'Origin': self.origin})[0], (404, 405))
        self.assertEqual(self.records()[-1]['event_id'], request)

    def test_legacy_internal_request_stays_in_history_without_blocking_or_offering_a_vote(self):
        passed = self.accept(self.submit(self.dispatch()), 'passed')
        request = self.archived_request('internal-review', actor_source='cli', identity_status='unverified')
        write(self.project, 'AGENTS.md', '## Decisions needed\n'
              '- Old layout reminder (request_id: "internal-review")\n'
              '- Choose the publishing direction\n')
        self.login()
        self.assertNotIn('internal-review', PageText(self.http('GET', '/inbox')[2].decode()).text)
        pending = PageText(self.http('GET', '/')[2].decode()).section('waiting')
        self.assertNotIn('internal-review', pending.text)
        self.assertNotIn('Old layout reminder', pending.text)
        self.assertIn('Choose the publishing direction', pending.text)
        self.assertIn('1 等你', board.status_line(self.project, 'zh', TODAY))
        detail = PageText(self.http('GET', '/tasks/report')[2].decode())
        archive = next(n for n in detail.root.nodes() if n.tag == 'details' and 'internal-review' in n.text)
        self.assertNotIn('open', archive.attrs)
        for recorded in ('拒绝', '退回', '推荐 批准', 'Check the table'):
            self.assertIn(recorded, archive.text)
        self.assertNotIn('请到执行的会话里确认', archive.text)
        self.assertNotIn('下一岗暂不能签领', detail.text)
        before = self.records()
        for choice in ('approve', 'approve', 'reject', 'return'):
            self.assertEqual(self.decision(request, choice)[0], 403)
        self.assertEqual(self.records(), before)
        self.add('handoff_claimed', passed['event_id'], 'Archive',
                 dict(handoff_id=events.handoff_id(passed), receiver_role='Archive'))

    def test_historical_decision_identity_uses_recorded_fields_and_tolerates_missing_ones(self):
        request = self.archived_request('internal-review', actor_source='cli', identity_status='unverified')
        answer = write_recorded_approval(self.project, TASK, 'approval_decided', request, 'human',
                                        dict(case_id='internal-review', choice='approve', reason='Checked the brief'),
                                        actor_source='local_page', identity_status='unverified')
        slot = self.project / 'fleet/events/tasks' / answer['stream_id'] / (answer['base_rev'] + '.json')
        self.login()
        for source, identity in (('local_page', 'unverified'), ('review_session', 'unverified'),
                                 ('local_page', 'verified'), ('<reviewer>', '<identity>'),
                                 (None, 'unverified'), ('local_page', None), (None, None)):
            record = dict(answer)
            for field, value in (('actor_source', source), ('identity_status', identity)):
                if value is None:
                    del record[field]
                else:
                    record[field] = value
            del record['record_hash']
            record['record_hash'] = events.digest(record)
            slot.write_bytes(events.canonical_bytes(record))
            for lang, local, unknown in (('zh', '本机页面，未核身份', '来源不明'),
                                         ('en', 'Local page, identity unverified', 'Unknown source')):
                with self.subTest(source=source, identity=identity, lang=lang), patch.object(self.server, 'lang', lang):
                    status, _, body = self.http('GET', '/tasks/report')
                    self.assertEqual(status, 200)
                    visible = PageText(body.decode()).text
                    self.assertIn('Checked the brief', visible)
                    if source is None or identity is None:
                        self.assertIn(unknown, visible)
                        self.assertNotIn(local, visible)
                    elif (source, identity) == ('local_page', 'unverified'):
                        self.assertIn(local, visible)
                    else:
                        self.assertIn(source, visible)
                        self.assertIn(identity, visible)
                        self.assertNotIn(local, visible)
                    self.assertNotIn(b'<reviewer>', body)
            self.assertEqual(self.decision(request, 'approve', base_rev=request)[0], 403)
            self.assertEqual(self.records()[-1], record)

    def test_all_human_request_categories_and_external_aliases_are_read_only(self):
        self.login()
        for category in ('direction', 'external_commitment', 'spend', 'delete', 'external_send', 'push', 'send_email'):
            with self.subTest(category=category):
                case = 'request-' + category
                request = self.request_review(case, category)
                _, _, inbox = self.http('GET', '/inbox')
                self.assertIn(case, PageText(inbox.decode()).text)
                self.assertNotIn(self.decision_path(request).encode(), inbox)
                self.assertIn('会话', PageText(inbox.decode()).text)
                for choice in ('approve', 'reject', 'return'):
                    self.assertEqual(self.decision(request, choice)[0], 403)
                self.assertEqual(self.records()[-1]['event_id'], request)
                if category != 'direction':
                    self.add('execution_receipted', request, 'Coordinator',
                             dict(execution_ref='receipt.md', outcome='Filed by executor'),
                             actor_source='execution_session')
                    for route in ('/tasks/report', '/inbox'):
                        status, _, page = self.http('GET', route)
                        self.assertEqual(status, 200)
                        self.assertIn('Filed by executor', PageText(page.decode()).text)

    def test_incomplete_execution_confirmation_stays_in_inbox_and_names_missing_fields(self):
        self.accept(self.submit(self.dispatch()), 'passed')
        self.login()
        labels = {'choice': '所选选项', 'human_quote': '人的原话', 'session_ref': '会话标识', 'confirmed_at': '确认时间'}
        for key in [None, *labels]:
            with self.subTest(missing=key):
                case = 'external-' + (key or 'all')
                request = self.request_review(case, 'external_commitment')
                partial = execution_payload()
                quote_text = 'Please <proceed> with ' + case + '.'
                partial['confirmation']['human_quote'] = quote_text
                if key:
                    del partial['confirmation'][key]
                    missing = labels[key]
                else:
                    del partial['confirmation']
                    missing = '、'.join(labels.values())
                self.add('execution_receipted', request, 'Coordinator', partial, actor_source='execution_session')
                for route in ('/inbox', '/tasks/report'):
                    status, _, body = self.http('GET', route)
                    self.assertEqual(status, 200)
                    page = PageText(body.decode())
                    card = next(n for n in page.root.nodes() if n.tag == 'article' and case in n.text)
                    self.assertIn('确认缺少' + missing, card.text)
                    self.assertIn('执行会话登记，未核身份', page.text)
                    if route == '/tasks/report':
                        self.assertIn('下一岗暂不能签领 · Archive · 确认缺少' + missing + ' · ' + case, page.text)
                self.assertIn('1 等你', board.status_line(self.project, 'zh', TODAY))
                full = execution_payload()
                full['confirmation']['human_quote'] = quote_text
                self.add('execution_receipted', request, 'Coordinator', full, actor_source='execution_session')
                self.assertIn('0 等你', board.status_line(self.project, 'zh', TODAY))
                self.assertNotIn('下一岗暂不能签领', PageText(board.render(self.project, 'zh', TODAY)).text)
                for route in ('/inbox', '/tasks/report'):
                    status, _, body = self.http('GET', route)
                    self.assertEqual(status, 200)
                    self.assertNotIn(b'<proceed>', body)
                    page = PageText(body.decode())
                    receipt = next(n for n in page.root.nodes() if n.tag == 'li'
                                   and '所选选项 批准' in n.text and quote_text in n.text
                                   and '确认缺少' not in n.text)
                    for value in ('所选选项 批准', full['confirmation']['session_ref'], full['confirmation']['confirmed_at'],
                                  '执行会话登记，未核身份'):
                        self.assertIn(value, receipt.text)
                    if route == '/inbox':
                        self.assertFalse(any(n.tag == 'article' for n in page.root.nodes()))
                self.assertEqual(self.decision(request)[0], 403)

    def test_complete_negative_confirmation_closes_inbox_but_blocks_handoff(self):
        self.accept(self.submit(self.dispatch()), 'passed')
        self.login()
        for choice, zh, en in (('reject', '拒绝', 'Reject'), ('return', '退回', 'Return')):
            case = 'proposal-' + choice
            request = self.request_review(case)
            payload = execution_payload(choice)
            self.add('execution_receipted', request, 'Coordinator', payload, actor_source='execution_session')
            for lang, reason, identity in (('zh', zh, '执行会话登记，未核身份'),
                                           ('en', en, 'Recorded in the execution session, identity unverified')):
                with self.subTest(choice=choice, lang=lang), patch.object(self.server, 'lang', lang):
                    for route in ('/inbox', '/tasks/report'):
                        status, _, body = self.http('GET', route)
                        self.assertEqual(status, 200)
                        page = PageText(body.decode())
                        outcome = approval_payload(case, 'direction')['options'][1 if choice == 'reject' else 2]['consequence']
                        notice = ('“{}”不放行' if lang == 'zh' else '“{}” blocks handoff').format(reason) + ' · ' + outcome
                        self.assertIn(notice, page.text)
                        self.assertIn(identity, page.text)
                        if route == '/inbox':
                            self.assertFalse(any(n.tag == 'article' for n in page.root.nodes()))
                        else:
                            self.assertIn(notice + ' · ' + case, page.text)
            self.assertIn('0 等你', board.status_line(self.project, 'zh', TODAY))

    def test_replacement_with_custom_choices_keeps_the_first_confirmation_in_history(self):
        self.accept(self.submit(self.dispatch()), 'passed')
        self.login()
        choices = [
            dict(choice='扩大目标', consequence='制作样稿', proceeds=True),
            dict(choice='维持原目标', consequence='等待新安排', proceeds=False),
        ]
        first = None
        for case, choice in (('initial-scope', '维持原目标'), ('revised-scope', '扩大目标')):
            frozen = self.freeze(case)
            payload = dict(approval_payload(case, 'direction'), options=choices, recommendation='扩大目标')
            request = self.add('approval_requested', first or frozen, 'Coordinator', payload)['event_id']
            self.add('execution_receipted', request, 'Coordinator', execution_payload(choice),
                     actor_source='execution_session')
            status, _, body = self.http('GET', '/tasks/report')
            self.assertEqual(status, 200)
            detail = PageText(body.decode()).text
            self.assertIn('“维持原目标”不放行 · 等待新安排', detail)
            if first is None:
                self.assertIn('下一岗暂不能签领', detail)
                first = request
            else:
                self.assertIn('替代请示 initial-scope', detail)
                self.assertIn('所选选项 扩大目标', detail)
                self.assertNotIn('下一岗暂不能签领', detail)

    def test_legacy_external_request_displays_only_known_facts(self):
        first = self.archived_request('send-report', 'external_send', actor_source='cli')
        case = 'send-summary'
        self.freeze(case)
        old = dict(approval_payload(case, 'external_send'), options=['approve', 'reject'], subject_ref='report.md')
        del old['question']
        write_recorded_approval(self.project, TASK, 'approval_requested', first, 'Coordinator', old, actor_source='cli')
        self.login()
        for route in ('/inbox', '/tasks/report'):
            with self.subTest(route=route):
                status, _, body = self.http('GET', route)
                self.assertEqual(status, 200)
                page = PageText(body.decode())
                for fact in ('send-report', '来源不明', '未记录请示问句', '未记录后果', '未声明能否签领', 'Ready for review'):
                    self.assertIn(fact, page.text)
                self.assertIn(case, page.text)
                self.assertNotIn('替代请示', page.text)
                self.assertNotIn('本机页面，未核身份', page.text)

    def test_question_and_consequences_precede_acceptance_reference(self):
        self.accept(self.submit(self.dispatch()), 'passed')
        case = 'choose-direction'
        question = 'Should we focus on <readers> next?'
        choices = [{'choice': 'approve', 'consequence': 'Start interviews with <readers>.', 'proceeds': True},
                   {'choice': 'reject', 'consequence': 'Keep the current audience.', 'proceeds': False},
                   {'choice': 'return', 'consequence': 'Compare the two directions.', 'proceeds': False}]
        reason = 'Readers have asked for longer reports.'
        payload = dict(approval_payload(case, 'direction'), question=question, options=choices, reason=reason)
        self.add('approval_requested', self.freeze(case), 'Coordinator', payload)
        self.login()
        for route in ('/inbox', '/tasks/report'):
            for lang, reference in (('zh', '参考'), ('en', 'reference')):
                with self.subTest(route=route, lang=lang), patch.object(self.server, 'lang', lang):
                    status, _, body = self.http('GET', route)
                    self.assertEqual(status, 200)
                    self.assertNotIn(b'<readers>', body)
                    page = PageText(body.decode())
                    card = next(n for n in page.root.nodes()
                                if n.tag == 'article' and question in n.text and 'Checked revision 1' in n.text)
                    self.assertTrue(any(n.tag in ('h1', 'h2', 'h3', 'h4') and question == n.text
                                        for n in card.nodes()))
                    self.assertTrue(card.text.startswith(question))
                    section = next(n for n in page.root.nodes() if n.tag == 'section')
                    self.assertTrue(section.text.startswith(question))
                    self.assertEqual(page.text.count(question), 1)
                    self.assertIn(reason, card.text)
                    point = card.text.index(question)
                    labels = ('批准', '拒绝', '退回') if lang == 'zh' else ('Approve', 'Reject', 'Return')
                    for option, label in zip(choices, labels):
                        name = card.text.index(label, point)
                        later = card.text.index(option['consequence'])
                        effects = (('下一岗不能接着办', '下一岗可接着办') if lang == 'zh'
                                   else ('Next role cannot proceed', 'Next role can proceed'))
                        self.assertIn(option['consequence'] + ' · ' + effects[option['proceeds']], card.text)
                        self.assertGreater(later, name)
                        point = later
                    self.assertGreater(card.text.index(reference), point)
                    self.assertGreater(card.text.index('Checked revision 1'), point)
                    self.assertFalse(any(n.tag == 'button' for n in card.nodes()))

    def test_request_uses_its_own_acceptance_reference_across_revisions(self):
        dispatch = self.dispatch()
        first = self.accept(self.submit(dispatch), 'returned')
        self.accept(self.submit(first['event_id'], '2'), 'passed')
        cases = (('direction-first', first['event_id'], '1'), ('direction-latest', dispatch, '2'))
        for case, parent, _ in cases:
            frozen = self.add('context_frozen', parent, 'Coordinator', snapshot(case))
            self.add('approval_requested', frozen['event_id'], 'Coordinator', approval_payload(case, 'direction'))
        self.login()
        for route in ('/inbox', '/tasks/report'):
            status, _, body = self.http('GET', route)
            self.assertEqual(status, 200)
            page = PageText(body.decode())
            for case, _, revision in cases:
                with self.subTest(route=route, case=case):
                    card = next(n for n in page.root.nodes() if n.tag == 'article' and case in n.text)
                    self.assertIn('验收理由（参考） Checked revision ' + revision, card.text)
                    self.assertEqual(card.text.count('Checked revision'), 1)

    def test_watch_card_selects_one_unchanged_record(self):
        record = dict(check_id='morning', check_time='2026-11-17T09:00:00+08:00',
                      check_status='ok', running='yes', queued='no', wake='not-needed',
                      last_activity=None, idle_hours=None, message='Morning check')
        failed = dict(record, check_id='evening', check_time='2026-11-17T18:00:00+08:00',
                      check_status='failed', message='Record reader unavailable')
        write(self.project, 'fleet/watch.jsonl', json.dumps(dict(failed, message='Wrong record')))
        self.login()
        variants = (
            ('checks.jsonl', 'Proposed next wake: 2026-11-18T11:45:00+08:00', r'11:45:00\+08:00'),
            ('checks.log', 'Next wake: 2026-11-18 11:45 UTC\n- Next wake status: not confirmed',
             r'11:45(?::00)?\s*(?:Z|UTC|\+00:00)'),
            ('checks.log', 'Next wake: 2026-11-18 11:45 Asia/Shanghai\n- Next wake status: not confirmed',
             r'11:45(?::00)?\s+Asia/Shanghai'),
        )
        for name, schedule, clock in variants:
            with self.subTest(schedule=schedule):
                relative = 'fleet/logs/' + name
                write(self.project, 'AGENTS.md', '# Project card\n- RecordPath: `{}`\n'
                      '- Watcher role: Monitor\n- {}\n'.format(relative, schedule))
                failure = dict(failed, message=failed['message'] + ' (' + name + ')')
                source = '\r\n'.join(json.dumps(r) for r in (record, failure)) + '\r\n{"check_id":'
                write(self.project, relative, source)
                status, _, body = self.http('GET', '/watch')
                self.assertEqual(status, 200)
                visible = PageText(body.decode()).text
                for value in ('Monitor', '2026-11-18', '拟定', record['check_time'], failure['message']):
                    self.assertIn(value, visible)
                self.assertRegex(visible, clock)
                self.assertNotIn('Wrong record', visible)
                self.assertEqual((self.project / relative).read_bytes(), source.encode())
        self.assertFalse((self.project / 'fleet/events/watch').exists())

    def test_zero_event_online_board_links_to_watch_and_inbox(self):
        write(self.project, 'AGENTS.md', '# Project card\n- RecordPath: fleet/checks.jsonl\n'
              '- Watcher role: Reader\n')
        write(self.project, 'fleet/checks.jsonl', json.dumps(dict(
            check_id='morning', check_status='ok', check_time='2026-11-17T09:00:00+08:00')) + '\n')
        self.login()
        status, _, body = self.http('GET', '/')
        self.assertEqual(status, 200)
        links = {n.attrs.get('href') for n in PageText(body.decode()).root.nodes() if n.tag == 'a'}
        for path in ('/watch', '/inbox'):
            self.assertIn(path, links)
            status, _, body = self.http('GET', path)
            self.assertEqual(status, 200)
            if path == '/watch':
                self.assertIn('Reader', PageText(body.decode()).text)
        self.assertFalse((self.project / 'fleet/events').exists())

    def test_only_registered_original_with_matching_bytes_is_served(self):
        delivery = self.submit(self.dispatch())
        url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
        self.login()
        status, _, task = self.http('GET', '/tasks/report')
        self.assertEqual(status, 200)
        self.assertIn(url.encode(), task)
        path = self.project / 'originals/report-1.txt'
        self.assertEqual(self.http('GET', url)[::2], (200, path.read_bytes()))
        path.write_bytes(b'Changed content')
        status, _, body = self.http('GET', url)
        self.assertGreaterEqual(status, 400)
        self.assertNotIn(b'Changed content', body)
        for name in ('report-1.txt', '..%2Freceipt.txt'):
            self.assertGreaterEqual(self.http('GET', '/artifacts/' + name)[0], 400)

    def test_verified_text_originals_are_shown_in_full_as_escaped_text(self):
        dispatch = self.dispatch()
        versions = [('1', 'draft.txt', 'First draft\n  Indented line.\n'),
                    ('2', 'revised.md', '\n# 第二版\n\n</pre><script>example()</script> & appendix\n'),
                    ('3', 'transcript', 'Plain text without a filename extension.\n')]
        self.login()
        for revision, filename, original in versions:
            data = original.encode('utf-8')
            delivery = self.submit(dispatch, revision, filename=filename, data=data)
            url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
            status, headers, body = self.http('GET', url)
            self.assertEqual((status, body), (200, data))
            self.assertEqual(headers['Content-Type'].lower(), 'text/plain; charset=utf-8')
            self.assertEqual(headers['Content-Disposition'].split(';')[0].lower(), 'inline')
            self.assertEqual(headers['X-Content-Type-Options'].lower(), 'nosniff')

        def literal_text(node):
            return ''.join(value if isinstance(value, str) else literal_text(value) for value in node.children)

        status, _, body = self.http('GET', '/tasks/report')
        self.assertEqual(status, 200)
        self.assertIn(b'&lt;script&gt;', body)
        self.assertNotIn(b'<script>example()</script>', body)
        nodes = list(PageText(body.decode()).root.nodes())
        previews = [literal_text(node) for fold in nodes if fold.tag == 'details'
                    for node in fold.nodes() if node.tag == 'pre']
        for _, _, original in versions:
            self.assertIn(original, previews)
        offline = board.render(self.project, 'en', TODAY)
        self.assertNotIn('Plain text without a filename extension.', offline)

    def test_preview_limit_counts_bytes_and_nontext_remains_a_download(self):
        dispatch = self.dispatch()
        self.login()
        limit = 200 * 1024
        unit = '字'.encode('utf-8')
        exact = unit * (limit // len(unit)) + b'x' * (limit % len(unit))
        cases = [('exact.txt', exact, 'inline'), ('large.txt', exact + b'!', 'attachment'),
                 ('invalid.md', b'bad-utf8\xff', 'attachment'),
                 ('control.txt', b'embedded\x00null', 'attachment'),
                 ('illustration.png', b'readable bytes in an image file', 'attachment')]
        links = set()
        for revision, (filename, data, disposition) in enumerate(cases, 1):
            delivery = self.submit(dispatch, str(revision), filename=filename, data=data)
            url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
            links.add(url)
            with self.subTest(filename=filename):
                status, headers, body = self.http('GET', url)
                self.assertEqual(status, 200)
                self.assertTrue(body == data)
                self.assertEqual(headers['Content-Disposition'].split(';')[0].lower(), disposition)
                content_type = 'text/plain; charset=utf-8' if disposition == 'inline' else 'application/octet-stream'
                self.assertEqual(headers['Content-Type'].lower(), content_type)
                self.assertEqual(headers['X-Content-Type-Options'].lower(), 'nosniff')
        status, _, body = self.http('GET', '/tasks/report')
        self.assertEqual(status, 200)
        nodes = list(PageText(body.decode()).root.nodes())
        self.assertEqual(sum(node.tag == 'pre' for node in nodes), 1)
        self.assertTrue(exact in body)
        for _, data, _ in cases[1:]:
            self.assertFalse(data in body)
        self.assertTrue(links.issubset({node.attrs.get('href') for node in nodes if node.tag == 'a'}))

    def test_text_preview_cannot_reopen_unverified_bytes(self):
        delivery = self.submit(self.dispatch())
        url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
        path = self.project / 'originals/report-1.txt'
        original = path.read_bytes()
        replacement = b'Content replaced after verification'
        normal_open = Path.open

        @contextmanager
        def replace_after_read(candidate, *args, **kwargs):
            with normal_open(candidate, *args, **kwargs) as stream:
                yield stream
            if candidate == path:
                with normal_open(path, 'wb') as updated:
                    updated.write(replacement)

        self.login()
        for route in ('/tasks/report', url):
            with self.subTest(route=route):
                path.write_bytes(original)
                with patch.object(Path, 'open', replace_after_read):
                    status, _, body = self.http('GET', route)
                self.assertEqual(status, 200)
                self.assertIn(original, body)
                self.assertNotIn(replacement, body)
                self.assertEqual(path.read_bytes(), replacement)

    def test_moved_changed_and_deleted_original_are_isolated_to_the_item(self):
        delivery = self.submit(self.dispatch())
        self.request_review('index-direction', task='index')
        url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
        path = self.project / 'originals/report-1.txt'
        moved = path.with_name('relocated.txt')
        self.login()

        def check(zh, en, expected_status):
            status, _, html = self.http('GET', '/')
            self.assertEqual(status, 200)
            self.assertIn(zh, PageText(html.decode()).section('active').text)
            self.assertIn('index', PageText(html.decode()).section('active').text)
            self.assertNotIn(url.encode(), html)
            status, _, page = self.http('GET', '/tasks/report')
            self.assertEqual(status, 200)
            self.assertNotIn(b'Altered original', page)
            self.assertNotIn(b'Report revision 1', page)
            self.assertFalse(any(n.tag == 'pre' for n in PageText(page.decode()).root.nodes()))
            details = board.render_view(self.project, 'task', 'en', task_id=TASK)
            self.assertIn(en, PageText(details).text)
            status, _, body = self.http('GET', url)
            self.assertEqual(status, expected_status)
            self.assertNotIn(b'Altered original', body)
            if expected_status == 404:
                self.assertIn('原件缺失', body.decode())
                with patch.object(self.server, 'lang', 'en'):
                    self.assertIn(b'Original missing', self.http('GET', url)[2])

        path.rename(moved)
        check('原件缺失', 'Original missing', 404)
        moved.rename(path)
        normal_open = Path.open

        def deny_original(candidate, *args, **kwargs):
            if candidate == path:
                raise PermissionError('Unavailable')
            return normal_open(candidate, *args, **kwargs)

        with patch.object(Path, 'open', deny_original):
            check('原件缺失', 'Original missing', 404)
        path.write_bytes(b'Altered original')
        check('指纹已变', 'Fingerprint changed', 409)
        path.write_bytes(b'')
        check('指纹已变', 'Fingerprint changed', 409)
        path.unlink()
        check('原件缺失', 'Original missing', 404)

    def test_extra_original_root_must_be_registered_with_this_server(self):
        dispatch = self.dispatch()
        roots = {'reference': self.reference, 'other': self.project.parent / 'other'}
        allowed = self.submit(dispatch, root_id='reference', roots=roots)
        unavailable = self.submit(dispatch, revision='2', root_id='other', roots=roots)
        self.login()
        for delivery, expected in ((allowed, 200), (unavailable, 404)):
            url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
            self.assertEqual(self.http('GET', url)[0], expected)

    def test_unavailable_original_root_isolated_on_board_show_and_task_page(self):
        dispatch = self.dispatch()
        local = self.submit(dispatch)
        roots = {'archive': self.reference}
        other = self.submit(dispatch, '2', root_id='archive', roots=roots)
        self.request_review('index-direction', task='index')
        local_url = '/artifacts/' + board.artifact_id(local['event_id'], 'report')
        other_url = '/artifacts/' + board.artifact_id(other['event_id'], 'report')
        self.login()

        class RemovedRoot(dict):
            # A registry entry can disappear between the membership check and lookup.
            def __contains__(self, key):
                return key == 'archive' or super().__contains__(key)

        for label, registered in [('absent', {}), ('invalid path', {'archive': object()}),
                                  ('removed', RemovedRoot(reference=self.reference))]:
            with self.subTest(registry=label):
                offline = PageText(board.render(self.project, 'zh', TODAY, roots=registered)).section('active').text
                if label == 'absent':
                    self.assertIn('原件根没登记', offline)
                    self.assertNotIn('原件缺失', offline)
                    english = PageText(board.render(self.project, 'en', TODAY, roots=registered)).text
                    self.assertIn('Original root not registered', english)
                    self.assertNotIn('Original missing', english)
                else:
                    self.assertIn('原件缺失', offline)
                self.assertIn('指纹吻合', offline)
                self.assertIn('index', offline)
                shown = events.show_task(self.project, TASK, registered)
                self.assertEqual([item['status'] for item in shown['artifacts']], ['verified', 'unavailable'])
                with patch.object(self.server, 'roots', registered):
                    status, _, task = self.http('GET', '/tasks/report')
                    self.assertEqual(status, 200)
                    self.assertIn('原件缺失', task.decode())
                    self.assertIn(local_url.encode(), task)
                    self.assertNotIn(other_url.encode(), task)
                    self.assertNotIn(b'Report revision 2', task)
                    self.assertEqual(self.http('GET', other_url)[0], 404)
                    self.assertEqual(self.http('GET', '/tasks/index')[0], 200)

    def test_damaged_stream_keeps_trusted_original_but_blocks_decisions(self):
        delivery = self.submit(self.dispatch())
        request = self.request_review('choose-direction')
        folder = self.project / 'fleet/events/tasks' / events.task_key(TASK)
        tail = folder / (request + '.json')
        tail.write_bytes(b'{')
        before = events.read_task(self.project, TASK)
        self.assertTrue(before['error'])
        self.assertEqual(before['head'], request)
        self.login()
        url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
        self.assertEqual(self.http('GET', url)[::2], (200, b'Report revision 1'))
        self.assertNotIn(self.decision_path(request).encode(), self.http('GET', '/inbox')[2])
        self.assertEqual(self.decision(request, base_rev=request)[0], 403)
        self.assertEqual(events.read_task(self.project, TASK), before)
        self.assertEqual(tail.read_bytes(), b'{')

    def test_registered_original_cannot_follow_link_out_of_root(self):
        delivery = self.submit(self.dispatch())
        local = self.project / 'originals'
        outside = self.project.parent / 'archive'
        local.rename(outside)
        try:
            local.symlink_to(outside, target_is_directory=True)
        except OSError:
            if os.name != 'nt':
                raise
            # A Windows junction exercises directory redirection without symlink privileges.
            subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(local), str(outside)],
                           check=True, capture_output=True)
        self.addCleanup(os.rmdir if os.name == 'nt' else os.unlink, local)
        self.login()
        url = '/artifacts/' + board.artifact_id(delivery['event_id'], 'report')
        status, _, body = self.http('GET', url)
        self.assertGreaterEqual(status, 400)
        self.assertNotIn(b'Report revision 1', body)


if __name__ == '__main__':
    unittest.main()
