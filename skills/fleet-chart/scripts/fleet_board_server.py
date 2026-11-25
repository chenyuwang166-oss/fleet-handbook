#!/usr/bin/env python3
"""Serve one fleet board and its internal review inbox on IPv4 loopback."""
import argparse
import base64
import hashlib
from html import escape
import importlib.util
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time
from urllib.parse import parse_qsl, quote, unquote

SESSION_SECONDS = 30 * 60
MAX_FORM_BYTES = 64 * 1024

LOGIN_SCRIPT = """
async function loginFromFragment() {
    const fragment = new URLSearchParams(location.hash.slice(1));
    if (!fragment.has('login')) return;
    const form = document.querySelector('form[action="/session"]');
    let accepted = false;
    try {
        const response = await fetch('/session', {
            method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({passcode: fragment.get('login'),
                                  csrf_token: form ? form.elements.csrf_token.value : ''})
        });
        accepted = response.ok;
    } catch {
        // The terminal link can outlive the process that issued it.
    } finally {
        history.replaceState(null, '', location.pathname);
    }
    if (accepted) {
        location.reload();
    } else {
        const message = document.createElement('p');
        message.setAttribute('role', 'alert');
        message.textContent = document.documentElement.lang === 'zh-CN'
            ? '登录链接无效、已使用或已过期。要取新链接，请重启本机服务。'
            : 'This login link is invalid, used or expired. Restart the local service for a new link.';
        document.querySelector('main').prepend(message);
    }
}
window.addEventListener('hashchange', loginFromFragment);
loginFromFragment();
"""
LOGIN_SCRIPT_HASH = base64.b64encode(hashlib.sha256(LOGIN_SCRIPT.encode('utf-8')).digest()).decode('ascii')


def load_board():
    # Installed scripts also run with python -I and read-only skill directories.
    spec = importlib.util.spec_from_file_location('fleet_board', Path(__file__).with_name('fleet_board.py'))
    module = importlib.util.module_from_spec(spec)
    bytecode = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = bytecode
    return module


board = load_board()
events = board.events_api


class RequestError(Exception):
    def __init__(self, status, details=None):
        self.status = status
        self.details = details


def matches(value, expected):
    return (isinstance(value, str) and value.isascii() and bool(expected)
            and secrets.compare_digest(value, expected))


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate field')
        result[key] = value
    return result


class BoardServer(ThreadingHTTPServer):
    # A browser can open spare connections. Bound their lifetime on shutdown.
    daemon_threads = False
    allow_reuse_address = False

    def __init__(self, project, port, lang, roots):
        self.project = Path(project).resolve(strict=True)
        if not self.project.is_dir():
            raise ValueError('project must be a directory')
        self.roots = {key: Path(path).resolve(strict=True) for key, path in (roots or {}).items()}
        self.lang = board.project_language(self.project, lang)
        self.passcode = secrets.token_urlsafe(32)
        self.login_csrf = secrets.token_urlsafe(32)
        self.passcode_expires = time.monotonic() + SESSION_SECONDS
        self.session_key = self.csrf = None
        self.expires = 0
        self.lock = threading.Lock()
        super().__init__(('127.0.0.1', port), BoardHandler)
        explicit_host = '127.0.0.1:{}'.format(self.server_port)
        self.host = '127.0.0.1' if self.server_port == 80 else explicit_host
        self.origin = 'http://' + self.host
        self.allowed_hosts = {self.host, explicit_host}
        self.allowed_origins = {'http://' + host for host in self.allowed_hosts}
        self.cookie_name = 'fleet_board_{}'.format(self.server_port)

    def get_request(self):
        sock, client = super().get_request()
        sock.settimeout(5)
        return sock, client

    def start_session(self, passcode, csrf):
        with self.lock:
            if time.monotonic() >= self.passcode_expires:
                self.passcode = self.login_csrf = None
            if not matches(csrf, self.login_csrf) or not matches(passcode, self.passcode):
                raise RequestError(403)
            self.passcode = self.login_csrf = None
            self.session_key = secrets.token_urlsafe(32)
            self.csrf = secrets.token_urlsafe(32)
            self.expires = time.monotonic() + SESSION_SECONDS
            return self.session_key, self.csrf

    def session_csrf(self, cookie):
        with self.lock:
            if time.monotonic() >= self.expires:
                self.session_key = self.csrf = None
            if matches(cookie, self.session_key):
                return self.csrf
            return None

    def find_request(self, request_id):
        by_business_id = []
        for state in events.list_tasks(self.project):
            for event in state['events']:
                if event['type'] != 'approval_requested':
                    continue
                if event['event_id'] == request_id:
                    return state, event
                if event['payload']['request_id'] == request_id:
                    by_business_id.append((state, event))
        if len(by_business_id) != 1:
            raise RequestError(409 if by_business_id else 404)
        return by_business_id[0]

    def decide(self, request_id, fields):
        state, event = self.find_request(request_id)
        if state['error']:
            raise RequestError(409)
        request = event['payload']
        if request['authorized_role'] != 'human' or request['action_class'] != 'internal_review_only':
            raise RequestError(403)
        if fields.get('choice') not in request['options'] or not fields.get('reason', '').strip():
            raise RequestError(400)
        answer = dict(choice=fields['choice'], reason=fields['reason'], case_id=request['case_id'])
        try:
            result = events.append_event(
                self.project, state['task_id'], 'approval_decided', event['event_id'],
                fields['base_rev'], 'human', answer, actor_source='local_page', identity_status='unverified')
        except ValueError:
            # Includes a closed request with a different answer.
            raise RequestError(409, dict(current_rev=state['head'])) from None
        if result['status'] == 'conflict':
            raise RequestError(409, result)
        return result

    def original(self, artifact_id):
        missing = dict(message=board.ORIGINAL_MISSING[0 if self.lang == 'zh' else 1])
        for state in events.list_tasks(self.project):
            # read_task retains the verified prefix when a later slot is damaged.
            for delivery, ref in board.delivery_originals(state['events']):
                if board.artifact_id(delivery['event_id'], ref['item_id']) != artifact_id:
                    continue
                try:
                    root_id = ref.get('root_id', 'project')
                    root = self.project if root_id == 'project' else self.roots[root_id]
                    if root.resolve(strict=True) != root:
                        raise ValueError('registered root was redirected')
                    path = events._rooted_path(self.project, ref, self.roots)
                    path.relative_to(root)
                    with path.open('rb') as stream:
                        # Check the opened object against the registered path again before reading.
                        current = events._rooted_path(self.project, ref, self.roots)
                        if current != path or not os.path.samestat(os.fstat(stream.fileno()), current.stat()):
                            raise ValueError('original was replaced')
                        data = stream.read()
                except (KeyError, OSError, RuntimeError, ValueError):
                    raise RequestError(404, missing) from None
                # Return exactly the bytes verified, even if the original changes after this read.
                if not data or hashlib.sha256(data).hexdigest() != ref['sha256']:
                    raise RequestError(409)
                return data, path.name
        raise RequestError(404, missing)


class BoardHandler(BaseHTTPRequestHandler):
    server_version = 'FleetBoard'
    sys_version = ''
    unread_body = None

    def log_message(self, fmt, *args):
        # Neither malformed request targets nor credentials belong in a terminal log.
        pass

    def one_header(self, name):
        values = self.headers.get_all(name, [])
        return values[0] if len(values) == 1 else None

    def parse_request(self):
        self.unread_body = None
        if not super().parse_request():
            return False
        length = self.one_header('Content-Length') or ''
        if not self.headers.get_all('Transfer-Encoding') and re.fullmatch(r'[0-9]{1,8}', length):
            self.unread_body = int(length)
        if self.one_header('Host') not in self.server.allowed_hosts:
            self.fail(403)
            return False
        return True

    def reply(self, code, data=b'', content_type='text/html; charset=utf-8', headers=(), *, login_script=False):
        if isinstance(data, str):
            data = data.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        # Preserve Origin on native same-origin form posts; external requests omit the referrer.
        self.send_header('Referrer-Policy', 'same-origin')
        self.send_header('X-Content-Type-Options', 'nosniff')
        policy = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        if login_script:
            policy += "; connect-src 'self'; script-src 'sha256-{}'".format(LOGIN_SCRIPT_HASH)
        self.send_header('Content-Security-Policy', policy)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != 'HEAD' and data:
            self.wfile.write(data)

    def json_reply(self, code, data, headers=()):
        self.reply(code, json.dumps(data, ensure_ascii=False), 'application/json; charset=utf-8', headers)

    def fail(self, code, details=None):
        self.json_reply(code, dict(error=HTTPStatus(code).phrase, **(details or {})))
        # Closing over an unread request body can reset the connection before the client
        # receives the error on Windows. Drain only a bounded, explicitly framed body.
        if self.unread_body and self.unread_body <= MAX_FORM_BYTES:
            try:
                self.rfile.read(self.unread_body)
            except OSError:
                pass

    def send_error(self, code, message=None, explain=None):
        # The standard error page interpolates parts of malformed request lines.
        self.fail(405 if code == 501 else code)

    def page(self, title, body):
        lang = 'zh-CN' if self.server.lang == 'zh' else 'en'
        return ('<!doctype html><html lang="{}"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>{}</title><style>{}</style></head><body><main><h1>{}</h1>'
                '<section>{}</section></main></body></html>').format(
                    lang, escape(title), board.CSS, escape(title), body)

    def login_page(self):
        zh = self.server.lang == 'zh'
        challenge = self.server.login_csrf
        if challenge is None or time.monotonic() >= self.server.passcode_expires:
            body = escape('要取新登录链接，请重启本机服务。' if zh else
                          'Restart the local service for a new login link.')
        else:
            body = ('<p>{}</p><form method="post" action="/session"><input type="hidden" name="csrf_token" value="{}">'
                    '<label>{} <input type="password" name="passcode" required autocomplete="off"></label> '
                    '<button type="submit">{}</button></form>').format(
                        '打开终端里的一次性登录链接，或在这里输入链接中 #login= 后的口令。' if zh else
                        'Open the one-time link from the terminal, or enter the code after #login= here.',
                        escape(challenge), '一次性口令' if zh else 'One-time passcode',
                        '打开看板' if zh else 'Open board')
        return self.page(board.LABELS[self.server.lang]['title'], body)

    def current_csrf(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.one_header('Cookie') or '')
        except CookieError:
            return None
        key = cookie.get(self.server.cookie_name)
        return self.server.session_csrf(key.value if key else '')

    def do_GET(self):
        try:
            csrf = self.current_csrf()
            if csrf is None and self.path != '/':
                raise RequestError(401)
            server = self.server
            options = dict(csrf_token=csrf, roots=server.roots)
            if self.path == '/':
                page = self.login_page() if csrf is None else board.render(server.project, server.lang, **options)
                # Fragments also arrive in a browser that still has a valid session.
                page = page.replace('</body>', '<script>' + LOGIN_SCRIPT + '</script></body>')
                self.reply(200, page, login_script=True)
            elif self.path in ('/inbox', '/watch'):
                self.reply(200, board.render_view(server.project, self.path[1:], server.lang, **options))
            elif re.fullmatch(r'/tasks/[^/?#]+', self.path):
                task_id = unquote(self.path[len('/tasks/'):], errors='strict')
                self.reply(200, board.render_view(server.project, 'task', server.lang, task_id=task_id, **options))
            elif re.fullmatch(r'/artifacts/[0-9a-f]{64}', self.path):
                data, name = server.original(self.path.split('/')[-1])
                disposition = "attachment; filename*=UTF-8''" + quote(name, safe='')
                self.reply(200, data, 'application/octet-stream', [('Content-Disposition', disposition)])
            else:
                self.fail(404)
        except RequestError as exc:
            self.fail(exc.status, exc.details)
        except KeyError:
            self.fail(404)
        except (UnicodeError, ValueError, OSError, RuntimeError):
            self.fail(409)

    def fields(self):
        size = self.unread_body
        if size is None:
            raise RequestError(400)
        if size > MAX_FORM_BYTES:
            raise RequestError(413)
        content_type = (self.one_header('Content-Type') or '').split(';')[0].strip().lower()
        self.unread_body = 0
        data = self.rfile.read(size)
        if len(data) != size:
            raise RequestError(400)
        text = data.decode('utf-8')
        if content_type == 'application/json':
            fields = json.loads(text, object_pairs_hook=unique_fields)
        elif content_type == 'application/x-www-form-urlencoded':
            fields = unique_fields(parse_qsl(text, keep_blank_values=True, strict_parsing=True,
                                             errors='strict', max_num_fields=8))
        else:
            raise RequestError(415)
        if not isinstance(fields, dict) or not all(isinstance(v, str) for v in fields.values()):
            raise RequestError(400)
        return fields, content_type == 'application/json'

    def do_POST(self):
        try:
            decision = re.fullmatch(r'/requests/([^/?#]+)/decision', self.path)
            if self.path != '/session' and not decision:
                raise RequestError(405)
            if self.one_header('Origin') not in self.server.allowed_origins:
                raise RequestError(403)
            if decision and self.current_csrf() is None:
                raise RequestError(401)
            fields, want_json = self.fields()
            csrf = fields.pop('csrf_token', None)
            if self.headers.get_all('X-CSRF-Token'):
                header = self.one_header('X-CSRF-Token')
                if not header or (csrf is not None and not matches(header, csrf)):
                    raise RequestError(403)
                csrf = header
            if self.path == '/session':
                if fields.keys() - {'passcode'}:
                    raise RequestError(400)
                key, next_csrf = self.server.start_session(fields.get('passcode'), csrf)
                headers = [('Set-Cookie', '{}={}; Path=/; HttpOnly; SameSite=Strict; Max-Age={}'.format(
                    self.server.cookie_name, key, SESSION_SECONDS))]
                if want_json:
                    self.json_reply(200, dict(csrf_token=next_csrf), headers)
                else:
                    self.reply(303, headers=headers + [('Location', '/')])
                return
            session_csrf = self.current_csrf()
            if session_csrf is None:
                raise RequestError(401)
            if not matches(csrf, session_csrf):
                raise RequestError(403)
            if fields.keys() - {'choice', 'reason', 'base_rev'}:
                raise RequestError(400)
            if not events.HASH_RE.fullmatch(fields.get('base_rev', '')):
                raise RequestError(400)
            result = self.server.decide(unquote(decision.group(1), errors='strict'), fields)
            code = 201 if result['status'] == 'created' else 200
            if want_json:
                self.json_reply(code, result)
            else:
                receipt = result['receipt']
                zh = self.server.lang == 'zh'
                body = ('<p>{}</p><p>{}</p><p><a href="/tasks/{}">{}</a></p>').format(
                    '本机页面，未核身份' if zh else 'Local page, identity unverified',
                    escape(receipt['event_id']), quote(receipt['task_id'], safe=''),
                    '查看任务单' if zh else 'View task')
                self.reply(code, self.page('批复回执' if zh else 'Decision receipt', body))
        except RequestError as exc:
            self.fail(exc.status, exc.details)
        except (UnicodeError, ValueError, RecursionError):
            self.fail(400)
        except (OSError, RuntimeError):
            self.fail(409)

    def method_not_allowed(self):
        self.fail(405)

    do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = do_TRACE = do_CONNECT = method_not_allowed


def create_server(project, port=0, lang=None, roots=None):
    return BoardServer(project, port, lang, roots)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path('.'))
    parser.add_argument('--lang', choices=('zh', 'en'))
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--read-root', action='append', default=[], metavar='ID=PATH')
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    try:
        with create_server(args.project, args.port, args.lang, events.read_roots(args.read_root)) as server:
            print('http://127.0.0.1:{}/#login={}'.format(server.server_port, server.passcode), flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
