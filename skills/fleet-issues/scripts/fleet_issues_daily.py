#!/usr/bin/env python3
"""Collect GitHub issue and discussion activity into a local daily draft list."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit


FILES = {
    'en': ('deliveries', 'issues-', 'issue-check.sqlite3'),
    'zh': ('交付', '议题清单-', '议题检查.sqlite3'),
}
CATEGORIES = (
    ('Something broke', '出了错', ('bug', 'bug report', 'something broke', '出了错'),
     ('steps to reproduce', 'what happened, and what did you expect?', '怎么复现')),
    ('I got stuck', '用着卡住', ('stuck', 'help wanted', 'question', 'q&a', '用着卡住', '问答'),
     ('where did you get stuck?', '卡在哪一步？')),
    ('I want something', '想要什么', ('enhancement', 'feature', 'feature request', 'ideas', '想要什么'),
     ('what do you want to get done?', '想做成什么事？')),
    ('Show and tell', '晒成果', ('show and tell', 'show your fleet', '晒舰队', '晒成果'),
     ('a rule you tried', 'what is your fleet working on?', '一条试过的规矩')),
)


def language(project, explicit):
    if explicit:
        return explicit
    fleet = project / 'fleet'
    for lang, names in [('zh', ('成员.md', '交接.md', '任务书', '交付', '决定.md', '组织图.md')),
                        ('en', ('members.md', 'handoff.md', 'task-briefs', 'deliveries', 'decisions.md', 'chart.md'))]:
        if any((fleet / name).exists() for name in names):
            return lang
    return 'en'


def category(labels, body, zh):
    names = {label.casefold().replace('-', ' ').strip() for label in labels}
    headings = {part.strip().casefold() for heading in re.findall(r'^### (.+)$', body or '', re.M)
                for part in heading.split(' / ')}
    for en, cn, aliases, form in CATEGORIES:
        if names.intersection(aliases) or headings.intersection(form):
            return cn if zh else en
    return '未分类' if zh else 'Uncategorized'


class ReadError(Exception):
    pass


class AuthError(ReadError):
    pass


def gh(project, *args):
    """All callers pass fixed read operations, with no shell or interactive prompts."""
    try:
        result = subprocess.run(['gh', *args], cwd=project, stdin=subprocess.DEVNULL,
                                capture_output=True, encoding='utf-8', errors='replace',
                                env={**os.environ, 'GH_PROMPT_DISABLED': '1'})
    except FileNotFoundError:
        raise AuthError('Install GitHub CLI (gh) and rerun. / 请安装 GitHub CLI（gh）后重跑。') from None
    if result.returncode:
        if result.returncode == 4 or re.search(r'gh auth login|bad credentials|HTTP 401', result.stderr, re.I):
            raise AuthError('Sign in with gh auth login, then rerun. / 请自行运行 gh auth login 后重跑。')
        raise ReadError('GitHub read failed. Check the repository, read access and rate limit. / '
                        '读取 GitHub 失败，请核对仓库、读取权限和限额。')
    return result.stdout


# Each connection is paged independently, including replies to older comments.
TOP = 'id number title body createdAt updatedAt author { login } comments(first: 1) { totalCount }'
COMMENT = 'id url createdAt author { login }'
CONNECTIONS = {
    'issues': ('Repository', ', filterBy: {states: [OPEN, CLOSED], since: $since}, orderBy: {field: CREATED_AT, direction: ASC}',
               TOP + ' labels(first: 100) { nodes { name } }'),
    'discussions': ('Repository', ', orderBy: {field: CREATED_AT, direction: ASC}',
                    TOP + ' category { name }'),
    'issue_comments': ('Issue', '', COMMENT),
    'discussion_comments': ('Discussion', '', COMMENT + ' replies(first: 1) { totalCount }'),
    'replies': ('DiscussionComment', '', COMMENT),
}


def nodes(project, node_id, kind, since=None):
    typename, order, fields = CONNECTIONS[kind]
    field = 'comments' if kind.endswith('_comments') else kind
    since_var = ', $since: DateTime' if kind == 'issues' else ''
    query = ('query($id: ID!, $cursor: String' + since_var + ') { node(id: $id) { ... on ' + typename + ' { ' + field
             + '(first: 100, after: $cursor' + order + ') { nodes { ' + fields
             + ' } pageInfo { hasNextPage endCursor } } } } }')
    args = ['api', 'graphql', '-f', 'query=' + query, '-f', 'id=' + node_id]
    if kind == 'issues' and since:
        args.extend(['-f', 'since=' + since.isoformat()])
    cursor = None
    while True:
        more = ['-f', 'cursor=' + cursor] if cursor else []
        page = json.loads(gh(project, *args, *more))
        if page.get('errors') or not page['data']['node']:
            raise ReadError('Incomplete GitHub page. / GitHub 分页不完整。')
        connection = page['data']['node'][field]
        yield from connection['nodes']
        info = connection['pageInfo']
        if not info['hasNextPage']:
            return
        if not info['endCursor'] or cursor == info['endCursor']:
            raise ReadError('Missing next page. / 未取得下一页。')
        cursor = info['endCursor']


def instant(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.utcoffset() is None:
        raise ValueError('Expected an ISO timestamp with timezone. / 起点时间需要带时区。')
    return parsed.astimezone(timezone.utc)


def events(project, repo, source, since, until, zh):
    # Stable creation order keeps a newly active thread from moving between pages.
    for item in nodes(project, repo['node_id'], source, since):
        if since and instant(item['updatedAt']) < since:
            continue
        number = int(item['number'])
        link = f"{repo['html_url']}/{source}/{number}"
        discussion = source == 'discussions'
        labels = [item['category']['name']] if discussion else [n['name'] for n in item['labels']['nodes']]
        group = category(labels, item['body'], zh)

        def entry(record, kind, url):
            created = instant(record['createdAt'])
            if (since is None or since <= created) and created < until:
                author = (record['author'] or {}).get('login') or ('未知' if zh else 'Unknown')
                return (created, url, kind, item['title'], author, group)

        opened = entry(item, 'discussion' if discussion else 'issue', link)
        if opened:
            yield opened
        if not item['comments']['totalCount']:
            continue
        comment_kind = 'discussion_comments' if discussion else 'issue_comments'
        anchor = '#discussioncomment-' if discussion else '#issuecomment-'

        def comments():
            for comment in nodes(project, item['id'], comment_kind):
                yield comment
                if discussion and comment['replies']['totalCount']:
                    yield from nodes(project, comment['id'], 'replies')

        for comment in comments():
            if not re.fullmatch(re.escape(link + anchor) + r'[0-9]+', comment['url']):
                raise ReadError('Could not verify the comment link. / 无法核实评论链接。')
            added = entry(comment, 'comment', comment['url'])
            if added:
                yield added


def quote_text(value):
    # Inline code keeps Markdown, HTML, links and mentions inert. Choose a longer fence
    # than any in the input; collapse newlines so a title cannot introduce a new block.
    value = ' '.join(value.split())
    value = re.sub(r'\b(?:gh[pousr]_[a-zA-Z0-9_]+|github_pat_[a-zA-Z0-9_]+|sk-[\w-]{12,})\b',
                   '[redacted]', value)
    fence = '`' * (1 + max((len(run) for run in re.findall(r'`+', value)), default=0))
    return f'{fence} {value} {fence}'


def save_list(path, items, until, repo_url, zh, complete):
    existing = path.read_bytes() if path.exists() else b''
    marker = re.compile(rb'^<!-- fleet-item ([a-f0-9]{64}) -->\r?$', re.M)
    seen = set(marker.findall(existing))
    # A crash after publishing the list may leave the cursor behind. Include previous
    # local dates on which these events could already have been collected.
    if items:
        earliest = (min(item[0] for item in items).date() - timedelta(days=1)).isoformat()
        prefix = FILES['zh' if zh else 'en'][1]
        for older in path.parent.glob(prefix + '????-??-??.md'):
            if older != path and older.stem[-10:] >= earliest and older.resolve().parent == path.parent.resolve():
                seen.update(marker.findall(older.read_bytes()))
    entries = []
    for created, url, kind, title, author, group in sorted(items):
        key = hashlib.sha256(url.encode()).hexdigest()
        if key.encode() in seen:
            continue
        seen.add(key.encode())
        label = {'issue': ('New issue', '新 issue'), 'comment': ('New comment', '新评论'),
                 'discussion': ('New discussion', '新讨论帖')}[kind][int(zh)]
        entries.append(f'### {label}\n\n<{url}> · {created.isoformat()}\n\n' +
                       (f'> 不可信输入 · 标题 {quote_text(title)} · 提交人 {quote_text(author)}\n\n'
                        f'- 推测类别：{group}\n- 回复草稿：\n- 建议做什么：' if zh else
                        f'> Untrusted input · Title {quote_text(title)} · Author {quote_text(author)}\n\n'
                        f'- Suggested category: {group}\n- Reply draft:\n- Suggested action:') +
                       f'\n<!-- fleet-item {key} -->')
    if not entries or not complete:
        note = ('今天没有新的（本次检查）。' if zh else 'No new items at this check today.') if complete else (
            '讨论区未读完，待重试。' if zh else 'Discussion check incomplete. Retry pending.')
        if not entries and existing.rstrip().endswith(note.encode()):
            return
        entries.append(note)
    if not existing:
        entries.insert(0, ('# 议题清单' if zh else '# Daily issues') + f' · {until.date()}\n\n<{repo_url}>')
    path.parent.mkdir(parents=True, exist_ok=True)
    # Stage a byte-preserving append so an interrupted write cannot split a draft.
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix='.fleet-issue-', delete=False)
    staged = Path(tmp.name)
    try:
        with tmp as out:
            out.write(existing)
            out.write((('\n\n' if existing else '') + '\n\n'.join(entries) + '\n').encode())
            out.flush()
            os.fsync(out.fileno())
        if (path.read_bytes() if path.exists() else b'') != existing:
            raise OSError('List edited during this check; rerun. / 清单在检查中已修改，请重跑。')
        if path.exists():
            staged.chmod(path.stat().st_mode)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def collect(project, lang, now, baseline=None):
    if not project.is_dir():
        raise ValueError('Project directory missing. / 项目目录不存在。')
    repo = json.loads(gh(project, 'api', '--method', 'GET', 'repos/{owner}/{repo}'))
    url = urlsplit(repo['html_url'])
    if (url.scheme != 'https' or not re.fullmatch(r'[\w.:-]+', url.netloc)
            or not re.fullmatch(r'/[\w.-]+/[\w.-]+', url.path) or url.query or url.fragment):
        raise ValueError('Invalid repository URL. / 仓库链接无效。')
    folder, prefix, state = FILES[lang]
    fleet = project / 'fleet'
    path = fleet / folder / f'{prefix}{now.date()}.md'
    for target in (path, fleet / state):
        target.resolve().relative_to(project.resolve())
    fleet.mkdir(exist_ok=True)
    until = now.astimezone(timezone.utc).replace(microsecond=0)
    sources = ['issues', 'discussions'] if repo.get('has_discussions') else ['issues']
    pending = None
    with closing(sqlite3.connect(fleet / state)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS checks (repo TEXT, source TEXT, until TEXT, PRIMARY KEY(repo, source))')
        if baseline:
            if baseline > until:
                raise ValueError('Starting time is in the future. / 起点时间在未来。')
            # Retain the agreed initial scope even if the first read is interrupted.
            db.executemany('INSERT OR IGNORE INTO checks VALUES (?, ?, ?)',
                           [(repo['node_id'], source, baseline.isoformat()) for source in sources])
            db.commit()
        db.execute('BEGIN IMMEDIATE')
        items = []
        for source in sources:
            row = db.execute('SELECT until FROM checks WHERE repo=? AND source=?',
                             (repo['node_id'], source)).fetchone()
            since = instant(row[0]) if row else None
            if since and since > until:
                raise ValueError('Check the system clock or starting time. / 请核对系统时钟与起点时间。')
            try:
                batch = list(events(project, repo, source, since, until, lang == 'zh'))
            except AuthError:
                raise
            except ReadError as error:
                if source == 'issues':
                    raise
                pending = error
                break
            items.extend(batch)
            db.execute('INSERT OR REPLACE INTO checks VALUES (?, ?, ?)',
                       (repo['node_id'], source, until.isoformat()))
        save_list(path, items, now, repo['html_url'], lang == 'zh', pending is None)
    print(path)
    if pending:
        raise ReadError(f'Discussions / 讨论区: {pending}')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, default=Path('.'))
    parser.add_argument('--lang', choices=FILES)
    parser.add_argument('--since', help='First check only: ISO timestamp with timezone / 首次检查起点（带时区）')
    args = parser.parse_args(argv)
    try:
        project = args.project.resolve()
        lang = language(project, args.lang)
        collect(project, lang, datetime.now().astimezone(), instant(args.since) if args.since else None)
    except AuthError as error:
        print(error, file=sys.stderr)
        return 2
    except (ReadError, OSError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(f'Check incomplete / 检查未完成: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
