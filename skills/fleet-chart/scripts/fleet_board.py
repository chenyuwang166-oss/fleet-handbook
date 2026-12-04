#!/usr/bin/env python3
"""Build an offline fleet board from existing project records (Python 3.9+)."""
import argparse
from datetime import date, datetime, timedelta
from html import escape
import importlib.util
import json
import mimetypes
from pathlib import Path
import re
import sys
from urllib.parse import quote, unquote

# File names and section headings follow fleet-setup/templates/{zh,en}.
MAPS = {
    'zh': ('成员.md', '任务书', '交付', '决定.md', '等我定', '看板.html'),
    'en': ('members.md', 'task-briefs', 'deliveries', 'decisions.md', 'Decisions needed', 'board.html'),
}
LABELS = {
    'zh': dict(title='舰队看板', waiting='等你', active='在干的活', done='做成了', people='成员名册',
               none='现在没有要你做的', no_work='当前没有在干的活', empty='还没有记录，开始用以后会出现在这里', no_done='最近 7 天还没有审核通过的单', unknown='看不出', no='否',
               dispatched='派出', running='在跑', received='收到', pending='待审', passed='审过', returned='退回', missing='缺成品',
               human='人', human_role='定目标和边界', busy='忙', idle='闲', elapsed='用了', age='已等', days='天', day='天', today='今天',
               ended='跑完', receipt='收到', review='审过', yes='是', waiting_for='在等', assigned='派驻', notes='另有 {} 条说明写明当前不用你做',
               weekly='这周审过 {} 单', first='一次就过 {}%', file_time='按文件时间', chart='完整组织图',
               relative='[路径已隐藏]', details='依据', note='按 fleet/ 里的文件生成。再运行一次看板命令即可刷新。',
               reports_to='汇报给：{}', assigned_to='派驻：{}',
               flagged='调用超时或失败', unidentified='岗位看不出'),
    'en': dict(title='Fleet board', waiting='Needs you', active='Work in progress', done='Done', people='Roster',
               none='Nothing needs you right now.', no_work='No work in progress.', empty='No records yet. They will show up here once you start.', no_done='Nothing passed review in the last 7 days.', unknown='Unknown', no='No',
               dispatched='Dispatched', running='Running', received='Received', pending='Awaiting review', passed='Review passed', returned='Returned', missing='Missing deliverable',
               human='Human', human_role='Sets goals and boundaries', busy='Busy', idle='Idle', elapsed='Elapsed', age='Waiting', days='days', day='day', today='Today',
               ended='Run ended', receipt='Received', review='Review passed', yes='Yes', waiting_for='Waiting', assigned='Assigned', notes='{} more notes say nothing is needed from you now',
               weekly='{} passed review this week', first='First-pass rate {}%', file_time='By file time', chart='Full organization chart',
               relative='[path hidden]', details='Evidence', note='Built from the files in fleet/. Run the board command again to refresh.',
               reports_to='Reports to: {}', assigned_to='Assigned: {}',
               flagged='Call timed out or failed', unidentified='Role unknown'),
}
STATES = ('dispatched', 'running', 'received', 'pending', 'passed', 'returned', 'missing', 'unknown')
EN_MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
NOTES_SUFFIXES = ('-notes.md', '-说明.md')
def sibling_module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    bytecode = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = bytecode
    return module


events_api = sibling_module('fleet_events')
_chart = None


def roster_rows(text, language):
    global _chart
    if _chart is None:
        _chart = sibling_module('fleet_chart')
    return _chart.read_roster(text, lang=language)


def project_language(project, language=None):
    if language is not None:
        if language not in MAPS:
            raise ValueError('lang must be zh or en')
        return language
    fleet = Path(project) / 'fleet'
    for lang, chart in (('zh', '组织图.md'), ('en', 'chart.md')):
        names = MAPS[lang]
        if any((fleet / name).exists() for name in (names[0], names[1], names[2], names[3], chart)):
            return lang
    return 'zh'


def read(path, boundary):
    """Read only within the intended project, including when files are symlinks."""
    try:
        path.resolve().relative_to(boundary.resolve())
        return path.read_text(encoding='utf-8-sig')
    except (OSError, UnicodeError, ValueError, RuntimeError):
        return ''


def section(text, headings):
    """Extract a Markdown section, respecting headings and fenced examples."""
    out, active, level, fenced = [], False, 0, False
    for line in text.splitlines():
        if re.match(r'^\s*(```|~~~)', line):
            fenced = not fenced
            continue
        if fenced:
            continue
        match = re.match(r'^(#{1,6})\s+(.+?)\s*#*$', line)
        if match:
            if active and len(match[1]) <= level:
                break
            if match[2].strip().casefold() in {h.casefold() for h in headings}:
                active, level = True, len(match[1])
                continue
        if active:
            out.append(line)
    return '\n'.join(out).strip()


def as_today(value=None):
    if value is None:
        return date.today()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError('Use YYYY-MM-DD')
    return date.fromisoformat(value)


def written_date(text):
    patterns = (
        r'(?im)^\s*[-*]?\s*(?:日期|审核日期|报告日期|交付日期|Date|Review date|Reviewed(?: at)?|Delivered(?: at)?|Timestamp)\s*[:：]\s*(\d{4}-\d{2}-\d{2})',
        r'(?m)^#{1,6}[^\n]*(\d{4}-\d{2}-\d{2})',
        r'(?im)^\s*(?:On\s+)?(\d{4}-\d{2}-\d{2})(?:[ T]|$)',
        r'(?:审核于|交付于|Reviewed on|Delivered on)\s*(\d{4}-\d{2}-\d{2})',
        r'^(\d{4}-\d{2}-\d{2})$',
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.I):
            try:
                return date.fromisoformat(match[1])
            except ValueError:
                continue
    return None


def waiting_entries(card, today):
    body = section(card, ('等我定', 'Decisions needed'))
    items = []
    for line in body.splitlines():
        match = re.match(r'^\s*(?:[-*+] |\d+[.)] )(.+)', line)
        if match:
            items.append(match[1].strip())
        elif line.strip() and items:
            items[-1] += ' ' + line.strip()
    if not items and body:
        items = [body]
    result = []
    for index, text in enumerate(items):
        if '〔待定' in text:
            continue
        match = re.match(r'^[\[（(]?(\d{4}-\d{2}-\d{2})[\]）)]?\s*[:：|—-]?\s*', text)
        dated = written_date(match[1]) if match else None
        days = (today - dated).days if dated and dated <= today else None
        body_text = text[match.end():] if match else text
        owner = re.search(r'(?:谁在等|谁提的|提出人|提议人|等待方|Waiting(?: for)?|Requested by|Proposed by|Raised by)\s*[:：]\s*([^；;，,。|]+)', body_text, re.I)
        who = owner[1].strip() if owner else ''
        if owner:
            body_text = (body_text[:owner.start()] + body_text[owner.end():]).strip(' ;；,，')
        result.append(dict(text=body_text, raw=text, who=who, date=dated, days=days, has_date=bool(match), order=index))
    return sorted(result, key=lambda item: (item['date'] is None, item['date']))


def no_action_needed(text):
    """Recognize explicit statements, not an absence inferred from context."""
    if re.fullmatch(r'(?:无|暂无|没有|None|None yet)[.。!！ ]*', text.strip(), re.I):
        return True
    patterns = (
        r'当前没有|暂无|没有待|无待|不再需要|已不需要|不再视为|不再将[^；;。!?？！\n]*视为',
        r'\b(?:nothing|none)\s+pending\b|\bno\s+pending\b|\bnothing\s+to\s+decide\b',
        r'\bno\s+longer\s+(?:needed|required|(?:(?:a|an|the)\s+)?prerequisite)\b',
        r'\bcurrently\s+no\b',
        r'\bno\s+[^.;!?\n]{1,80}?\s+(?:is|are)\s+currently\s+in\s+effect\b',
    )
    # Keep questions and conditional statements; a later explicit clause can
    # still state that no action is currently pending.
    clauses = re.findall(r'[^；;。.!?？！]+[。.!?？！]?', text)
    statements = [clause for clause in clauses if not re.search(
        r'[?？]|是否|是不是|如果|假如|若|并非|并不是|不是|不能说|不能认为|不能认定|'
        r"\b(?:if|whether|perhaps|maybe|not true|not the case|not accurate|incorrect|false|cannot say|can't say|cannot claim|cannot assume)\b|"
        r'\bnot\s+(?:nothing|none|no pending)\b', clause, re.I)]
    if any(re.search(r'请(?:人)?(?:确认|决定|批准|选择)|\bplease\s+(?:confirm|decide|approve|choose)\b', clause, re.I) for clause in clauses):
        return False
    return any(re.search(pattern, clause, re.I) for clause in statements for pattern in patterns)


def waiting_partition(card, today):
    waiting, notes = [], []
    for item in waiting_entries(card, today):
        (notes if no_action_needed(item['text']) else waiting).append(item)
    return waiting, notes


def waiting_records(card, today):
    return waiting_partition(card, today)[0]


def outcome(conclusion):
    if re.search(r'未通过|不通过|退回|退作者|fail|reject|return|changes required|(?:not|no) (?:yet )?(?:pass(?:ed)?|approved|accepted|successful)|needs? changes|requires? changes', conclusion, re.I):
        return 'returned'
    return 'passed'


def role_for(text, roster):
    current = section(text, ('现状', 'Current state'))
    for row in roster:
        if re.search(r'(?im)^\s*[-*]?\s*(?:派给|执行岗位|负责岗位|Assigned to|Assignee)\s*[:：]\s*' + re.escape(row['Role']) + r'(?![A-Za-z])', text):
            return row['Role'], row['Assigned']
    for row in roster:
        role = re.escape(row['Role'])
        if re.search(r'(?:已派发给|已派出给|派给|dispatched to)\s*' + role + r'(?![A-Za-z])', current, re.I) or re.search(role + r'\s*(?:正在运行|正在执行|is running|is working)', current, re.I):
            return row['Role'], row['Assigned']
    for row in roster:
        if row['Role'].casefold() in ('作者', 'writer', 'author') and re.search(r'作者交回|作者修订|由原作者|original (?:writer|author)|(?:writer|author) returns|(?:writer|author) revises', text, re.I):
            return row['Role'], row['Assigned']
    return '', ''


def elapsed_record(text):
    stamps = {'start': [], 'end': []}
    for line in text.splitlines():
        kind = None
        if re.search(r'开始时间|启动时间|派出时间|派发时间|Started(?: at)?|Start time|Dispatched at', line, re.I):
            kind = 'start'
        elif re.search(r'结束时间|完成时间|收到时间|Finished(?: at)?|Ended(?: at)?|End time|Completed at|Received at', line, re.I):
            kind = 'end'
        if not kind:
            continue
        match = re.search(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?', line)
        if match:
            try:
                moment = datetime.fromisoformat(match[0].replace('Z', '+00:00'))
                stamps[kind].append(moment)
            except ValueError:
                pass
    if not all(stamps.values()):
        return None
    try:
        seconds = (max(stamps['end']) - min(stamps['start'])).total_seconds()
        return int(seconds) if seconds >= 0 else None
    except TypeError:
        return None


def references(text, files, *, product_stems=False):
    """Match fleet-relative names without opening paths supplied by Markdown."""
    normalized = unquote(text).replace('\\', '/')
    found = set()
    # A reference to a run log does not declare a product with that stem.
    ending = r'(?i:\.(?!log\b)[\w-]+)' if product_stems else ''
    # Longest first prevents report.md from also matching old-report.md.
    for relative in sorted(files, key=len, reverse=True):
        name = relative.rsplit('/', 1)[-1]
        for candidate in ('fleet/' + relative, relative, name):
            if re.search(r'(?<![\w/.-])' + re.escape(candidate) + ending + r'(?![\w.-])', normalized):
                found.add(relative)
                break
    return found


def review_result(text):
    # Only an explicit conclusion in an actual report, never a checklist or goal.
    for line in text.splitlines():
        stripped = re.sub(r'^[-*]\s+', '', line.strip())
        if re.match(r'^[*_`]*(结论|审核结论|质量是否通过|Conclusion|Verdict|Review result|Result)[*_`]*\s*[:：]', stripped, re.I):
            value = re.split('[:：]', stripped, maxsplit=1)[1].strip()
            if re.search(r'尚未(?:审核|审过)|未审核|待审|暂无|not (?:yet )?reviewed|pending|no review|〔待定', value, re.I):
                continue
            if re.search(r'通过|未通过|退回|退作者|不通过|pass|fail|reject|returned|changes required|requires? changes|needs? changes|approved|审过', value, re.I):
                return stripped
    return ''


def plain_evidence(text):
    """Remove paired inline Markdown delimiters, keeping code contents literal."""
    def unwrap(match):
        if match['code'] is not None:
            return match['code']
        return plain_evidence(match['strong'] or match['italic'] or match['underscores'])

    # Between digits, a single star is multiplication. At the end of italics
    # it may sit immediately before a new bold span, as in *one***two**.
    single_star = r'(?:(?<!\d)\*|\*(?!\d))'
    return re.sub(
        r'(?<!`)(`+)(?!`)(?P<code>.+?)(?<!`)\1(?!`)'
        r'|(?P<bold_marks>\*{2,3})(?![\s*])(?P<strong>.+?)(?<!\s)(?P=bold_marks)'
        rf'|{single_star}(?![\s*])(?P<italic>.+?)(?<![\s*]){single_star}(?=\*\*|[^*]|$)'
        r'|(?<!\w)(?P<under_marks>_{1,3})(?!\s)(?P<underscores>.+?)(?<!\s)(?P=under_marks)(?!\w)',
        unwrap, text)


def recorded_state(text):
    # A brief's requirements/handback describe future work, not observed progress.
    current = section(text, ('现状', 'Current state'))
    facts = []
    for line in current.splitlines():
        value = line.strip().lstrip('-* ').strip()
        value = re.sub(r'`[^`]*`|(?:\S+/)\S+\.md', '', value)
        if not value or '〔待定' in value or re.match(r'^(推断的|猜的|Inferred|Guessed)', value, re.I):
            continue
        if re.search(r'完成后|收到后|审核后|将会|计划|\b(?:if|when|will|should|must)\b', value, re.I):
            continue
        facts.append(value)
    for state, positive, negative in (
        ('pending', r'等待审核|待审核|待审|尚未审核|awaiting review|pending review|not yet reviewed', r'未等待审核|未待审|无需审核|不需审核|no review needed|not (?:awaiting|pending) review'),
        ('received', r'已收到(?:交付|回复)|delivery received|received (?:the )?delivery', r'未收到|尚无|not received|no delivery'),
        ('running', r'正在运行|正在执行|在跑|\brunning\b|in progress', r'未运行|尚未(?:运行|执行|启动)|不在跑|未启动|已结束|not running|no .*running|stopped|has ended|(?:正在运行|正在执行|在跑)\s*[:：]\s*(?:无|没有)|running\s*:\s*(?:none|no|false)\b'),
        ('dispatched', r'已派发|已派出|\bdispatched\b', r'尚未(?:派发|派出)|未派|not dispatched|not yet dispatched'),
    ):
        for value in reversed(facts):
            if re.search(positive, value, re.I) and not re.search(negative, value, re.I):
                return state, value
    return 'unknown', ''


def output_instructions(text):
    # Current state and preserved inputs are not output declarations.
    output = '\n'.join(section(text, (heading,)) for heading in (
        '要做的', 'Work required', '边界', 'Boundaries', '交回', 'Handback'))
    lines = []
    for line in re.split(r'[\n；;。]|(?<=[.!?])\s+(?=[A-Z])', output):
        if re.search(r'保留|原稿|旧稿|旧交付|原交付|不要覆盖|不覆盖|preserve|old |original |input|do not overwrite', line, re.I):
            continue
        if re.match(r'^\s*[-*]?\s*(?:可读|Read(?:able)?\s*:)', line, re.I):
            continue
        if re.search(r'交付|成品|保存(?:到|为)|写(?:入|到|进)|deliver|save|write|output', line, re.I):
            lines.append(line)
    return '\n'.join(lines)


def unfinished_note(first_line):
    # Match the status even when formatted inline. Keep the original for display.
    status = re.sub(r'</?[A-Za-z][^<>]*>', '', first_line).lstrip()
    return bool(re.match(r'(?:(?:完成状态|状态|Status)\s*[:：]\s*)?'
                         r'(?:(?:Incomplete|Blocked|Not (?:yet )?(?:completed?|finished|done))\b|'
                         r'(?:尚未|未|没(?:有)?)完成|卡在|卡住)', status, re.I))


def task_records(project, language, with_roster=True, *, review_reports=None):
    """Build task records and optionally collect report text, including unlinked reviews."""
    fleet = project / 'fleet'
    briefs, deliveries, logs, notes = {}, {}, {}, {}
    other_products = set()
    for names in MAPS.values():
        for path in sorted((fleet / names[1]).rglob('*.md')):
            briefs[path.relative_to(fleet).as_posix()] = read(path, fleet)
        for path in sorted((fleet / names[2]).rglob('*')):
            relative = path.relative_to(fleet).as_posix()
            if relative.casefold().endswith(NOTES_SUFFIXES):
                notes[relative] = read(path, fleet).partition('\n')[0].strip()
            elif path.suffix.lower() == '.log':
                logs[relative] = read(path, fleet)
            elif path.suffix.lower() == '.md':
                deliveries[relative] = read(path, fleet)
            else:
                # Non-Markdown products need only a nonempty, project-local file.
                try:
                    path.resolve().relative_to(fleet.resolve())
                    if path.is_file() and path.stat().st_size:
                        other_products.add(relative)
                except (OSError, ValueError, RuntimeError):
                    continue
    note_stems = {path: path.rsplit('-', 1)[0] for path in notes}
    report_conclusions = {}
    for path, content in deliveries.items():
        stem = Path(path).stem
        if re.search(r'清单|checklist', stem, re.I):
            continue
        if re.search(r'(?:审核|review)$', stem, re.I) or re.search(r'^# +.*(?:审核|\breview\b)', content, re.I | re.M):
            if review_reports is not None:
                review_reports[path] = content
            conclusion = review_result(content)
            if conclusion:
                report_conclusions[path] = conclusion
    # A review is evidence about a product, including for legacy same-name briefs.
    products = {p for p in deliveries.keys() | other_products
                if p not in report_conclusions and not re.search(r'审核|(?<![a-z])review|checklist', Path(p).stem, re.I)}
    results = []
    labels = LABELS[language]
    roster = []
    if with_roster:
        for names in MAPS.values():
            source = read(fleet / names[0], fleet)
            if source:
                try:
                    roster = roster_rows(source, language)
                except ValueError:
                    continue
                break
    for relative, text in sorted(briefs.items()):
        if not text.strip():
            continue
        stem = Path(relative).stem
        names = next(names for names in MAPS.values() if Path(relative).parts[0] == names[1])
        delivery_dir = Path(names[2]).joinpath(*Path(relative).parts[1:-1])
        output = output_instructions(text)
        targets = references(output, products)
        default_stems = {(delivery_dir / (stem + suffix)).as_posix() for suffix in ('', '-交付', '-delivery')}
        named_stems = references(output, default_stems | set(note_stems.values()), product_stems=True)
        named_notes = references(output, notes)
        if not (targets or named_stems or named_notes):
            # Older briefs can identify a Markdown delivery by the brief's filename.
            targets = {p for p in products if p in deliveries and Path(p).with_suffix('').as_posix() in default_stems}
            named_stems = default_stems
        nonempty = sorted(p for p in targets if p in other_products or deliveries[p].strip())
        task_notes = [(path, line) for path, line in notes.items()
                      if path in named_notes or note_stems[path] in named_stems]
        notes_only = bool(task_notes) and not nonempty
        note_problems = [(path, line) for path, line in task_notes if unfinished_note(line)]
        relevant_logs = []
        log_pairs = {(delivery_dir, stem)} | {(Path(p).parent, Path(p).stem) for p in targets}
        for path, content in logs.items():
            if (Path(path).parent, Path(path).stem) in log_pairs or references(content, (relative,)):
                relevant_logs.append((path, content))
        reviews = []
        if nonempty:
            for path, conclusion in report_conclusions.items():
                content = deliveries[path]
                same_name = any(Path(path).parent == Path(p).parent and Path(path).stem in
                                (Path(p).stem + '-审核', Path(p).stem + '-review') for p in nonempty)
                if same_name or references(content, nonempty) or references(content, (relative,)):
                    reviews.append((path, conclusion))
        state, detail = recorded_state(text)
        if not nonempty and state in ('received', 'pending'):
            state, detail = 'unknown', ''
        evidence = [(relative, detail)] if detail else []
        if nonempty:
            state = 'received'
            evidence = [(p, labels['receipt']) for p in nonempty]
        succeeded, failed, exit_codes = [], [], []
        for path, content in relevant_logs:
            codes = [int(code) for code in re.findall(r'(?:exit (?:code|status)|退出(?:码|状态|记录))\s*(?:[:：=]|为|是)?\s*(-?\d+)\b', content, re.I)]
            exit_codes.extend(codes)
            if any(code != 0 for code in codes):
                failed.append((path, labels['flagged']))
            success = ('状态：成功；已收到交付，尚未审核。' in content or
                       'Status: succeeded; delivery received, not yet reviewed.' in content)
            if success:
                succeeded.append((path, labels['pending']))
            if re.search(r'Blocked:|卡在哪：|错误：|Error:', content, re.I):
                failed.append((path, labels['flagged']))
        if succeeded and failed:
            state, evidence = 'unknown', succeeded + failed
        elif succeeded and nonempty:
            state, evidence = 'pending', succeeded
        elif failed:
            if not nonempty:
                state = 'unknown'
            evidence = failed
        title = next((re.sub(r'^#\s*(?:任务书|Task brief)\s*[:：]?\s*', '', line, flags=re.I)
                      for line in text.splitlines() if line.startswith('# ')), stem)
        role, assigned = role_for(text, roster)
        report_items = []
        for path, conclusion in reviews:
            content = deliveries[path]
            explicit_date = written_date(content)
            if not explicit_date:
                explicit_date = next((day for p in nonempty if (day := written_date(deliveries.get(p, '')))), None)
            if not explicit_date:
                explicit_date = next((written_date(c) for _, c in relevant_logs if written_date(c)), None)
            target = next((p for p in nonempty if references(content, (p,))), nonempty[0])
            fallback = False
            if not explicit_date:
                try:
                    explicit_date = datetime.fromtimestamp((fleet / target).stat().st_mtime).date()
                    fallback = True
                except OSError:
                    pass
            first = bool(re.search(r'(?im)^\s*[-*]?\s*(?:审核轮次|Review round)\s*[:：]\s*1\b|^#{1,6}\s*(?:首次审核|First review)\b', content))
            report_items.append(dict(file=path, delivery=target, conclusion=conclusion, outcome=outcome(conclusion),
                                     date=explicit_date, fallback=fallback, first=first))
        report_items.sort(key=lambda item: (item['date'] or date.min, natural_key(item['file'])))
        # Receipt and review require a nonempty product. A notes-only handback
        # is missing its product even if marked Complete. An Incomplete/Blocked
        # first line takes precedence over any review and keeps the task blocked.
        if note_problems:
            state, evidence = 'unknown', note_problems
        elif notes_only:
            state, evidence = 'missing', task_notes
        elif report_items:
            state, evidence = report_items[-1]['outcome'], reviews
        if not evidence:
            evidence = [(relative, labels['unknown'])]
        execution = '\n'.join(c for _, c in relevant_logs)
        ended = bool(succeeded or failed or exit_codes or re.search(r'退出(?:记录|码|状态)?(?:为|是|:|：)?\s*0|exit (?:code|record)[^\n]*\b0\b', '\n'.join(deliveries[p] for p, _ in reviews), re.I))
        current = section(text, ('现状', 'Current state'))
        bad_current = bool(re.search(r'调用(?:超时|失败)|当前.*卡住|\bBlocked:|invocation (?:failed|timed out)', current, re.I))
        blocked = bool(note_problems or state == 'returned' or (not report_items and (failed or bad_current)))
        identifier = re.match(r'^(\d{1,6})(?=[\s:：|｜-]|$)', title)
        group = Path(relative).parts[0] + ':' + identifier[1] if identifier else 'file:' + relative
        results.append(dict(file=relative, title=title, group=group, state=state, evidence=evidence, role=role, assigned=assigned,
                            blocked=blocked, outcome=state if state in ('passed', 'returned') else None,
                            ended=ended, received=bool(nonempty), notes_only=notes_only,
                            note_problem=' · '.join(line for _, line in note_problems), reports=report_items, deliveries=nonempty,
                            elapsed=elapsed_record(current + '\n' + execution) if with_roster else None, brief=text))
    return results


# Local color and font values retained from the package visual system.
CSS = """
:root{--deep:#3b2673;--primary:#8a4ed1;--accent:#b35be8;--soft:#e9e6ff;--text:#0f1115;--muted:#686a72;
--canvas:#f7f8fa;--line:#0f11151a;--red:#b64242;--font-zh:'Noto Sans SC','Source Han Sans SC','Microsoft YaHei',sans-serif;
--font-en:'Inter','Noto Sans','Segoe UI',sans-serif}
*{box-sizing:border-box}body{margin:0;color:var(--text);background:var(--canvas);font:14px/1.5 var(--font-zh)}
html[lang=en] body{font-family:var(--font-en),var(--font-zh)}main{max-width:1120px;margin:auto;padding:24px 32px 16px}
header{display:flex;align-items:baseline;justify-content:space-between;gap:16px;margin-bottom:16px}
h1{font-size:30px;line-height:1.2;color:var(--deep);margin:0;letter-spacing:-.03em}.stamp{font-size:12px;color:var(--muted)}
section{padding:16px 20px;border:1px solid var(--line);background:#fff;border-radius:16px;margin-bottom:12px;min-width:0}
.section-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px;margin-bottom:10px}
h2{margin:0;color:var(--deep);font-size:17px;letter-spacing:-.02em}.muted,.empty{color:var(--muted);font-size:12px}
.empty{margin:6px 0}.muted{margin:5px 0}.waiting{background:linear-gradient(115deg,var(--deep),var(--primary));color:#fff;border:0}
.waiting h2,.waiting .muted,.waiting .empty{color:#fff}.waiting .empty{font-size:16px;font-weight:600;margin:8px 0 2px}
.wait-item{display:grid;grid-template-columns:80px minmax(0,1fr);overflow-wrap:anywhere;gap:12px;padding:8px 0;border-top:1px solid #ffffff30}
.wait-item.undated{display:block}.wait-item>div{min-width:0}.waiting-notes{color:#ffffffb3;margin-top:10px;padding-top:6px;border-top:1px solid #ffffff30}.waiting-notes ul{margin:8px 0 0;padding-left:18px}.waiting-notes li{margin-top:6px;overflow-wrap:anywhere}.wait-age{font-weight:700}.wait-item p{margin:0}.wait-question{color:inherit;font-size:inherit}.wait-question summary{display:flex;gap:6px}.wait-question summary:after{content:"+";opacity:.6}.wait-question summary span{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}.wait-question[open] summary span{display:none}.wait-question[open] summary:after{content:"−"}.full-question{padding-top:4px}.who{font-size:11px;opacity:.8}
.work-row{display:grid;grid-template-columns:minmax(0,1fr) minmax(150px,.8fr) auto;gap:8px 16px;
padding:10px 0;border-top:1px solid var(--line);align-items:center;overflow-wrap:anywhere}
.work-row:first-of-type{border-top:0}.title{font-size:14px;font-weight:650;margin:0;color:var(--deep)}
.meta{font-size:11px;color:var(--muted);margin-top:3px}.stage{text-align:right}.badge{display:inline-block;font-size:11px;
padding:3px 8px;border-radius:7px;background:var(--soft);color:var(--deep);font-weight:650;white-space:normal}
.blocked .badge{background:#b6424212;color:var(--red)}.blocked .title{color:var(--red)}.blocked{border-left:3px solid var(--red);padding-left:10px}
.checks{font-size:11px;color:var(--muted);margin-top:3px}.weekly-note{font-weight:400;font-size:11px;color:var(--muted)}.weekly{font-size:13px;font-weight:650;color:var(--deep)}
.done-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px 16px;padding:9px 0;border-top:1px solid var(--line);overflow-wrap:anywhere}
.done-row:first-of-type{border-top:0}.done-row .stage{min-width:90px}.done-row details{grid-column:1/-1}
a{color:var(--deep);text-decoration:none}a:hover{text-decoration:underline}a:focus-visible{outline:2px solid var(--primary);outline-offset:3px}
.people-grid{display:flex;flex-wrap:wrap;gap:8px}.person{flex:1 1 160px;max-width:260px;min-width:0;border:1px solid var(--line);
border-radius:10px;padding:10px 12px;background:var(--canvas);overflow-wrap:anywhere}.person h3{font-size:13px;color:var(--deep);margin:0}
.person .meta{font-size:11px;margin:3px 0 0}.person.human{background:var(--soft)}.person-head{display:flex;justify-content:space-between;gap:8px}
.busy{color:var(--primary);font-weight:650}.idle{color:var(--muted)}details{font-size:11px;color:var(--muted)}summary{cursor:pointer}
.evidence{white-space:pre-wrap;overflow-wrap:anywhere;padding-top:6px}footer{font-size:10px;color:var(--muted);padding:0 3px}
@media(max-width:600px){main{padding:12px 12px 8px}h1{font-size:25px}header{margin-bottom:12px}section{padding:12px 14px;margin-bottom:10px}
h2{font-size:16px}.section-head{margin-bottom:7px;flex-wrap:wrap;gap:4px}.work-row{grid-template-columns:minmax(0,1fr) auto;gap:3px 8px;padding:8px 0}
.work-row .assignment{grid-column:1/-1;grid-row:2}.work-row .stage{grid-column:2;grid-row:1}.title{font-size:13px}
.checks{font-size:10px}.wait-item{grid-template-columns:minmax(66px,max-content) minmax(0,1fr);gap:8px;font-size:12px}.wait-age{font-size:12px;white-space:nowrap}
.waiting .empty{font-size:14px}.person{flex:1 1 calc(50% - 8px);max-width:none;padding:8px 10px}.person .meta{font-size:10px;line-height:1.35}.done-row{padding:8px 0}
.done-row .stage{min-width:74px}.weekly{font-size:12px}.stamp{font-size:10px}.badge{font-size:10px;padding:3px 6px}}
@media print{main{padding:10px}section{break-inside:avoid}details{display:none}}
"""


def natural_key(value):
    return tuple((1, int(part)) if part.isdigit() else (0, part.casefold())
                 for part in re.split(r'(\d+)', value))


EVENT_TITLES = {
    'context_frozen': ('依据已冻结', 'Context frozen'),
    'task_dispatched': ('派出', 'Dispatched'), 'run_started': ('开跑', 'Run started'),
    'run_finished': ('跑完', 'Run finished'), 'delivery_submitted': ('交件', 'Delivery submitted'),
    'delivery_received': ('签收', 'Delivery received'), 'review_recorded': ('复核', 'Independent review'),
    'passed': ('验收通过', 'Accepted'), 'returned': ('退回', 'Returned'),
    'handoff_claimed': ('后续已签领', 'Follow-up claimed'), 'followup_completed': ('后续办毕', 'Follow-up completed'),
    'approval_requested': ('请示', 'Approval requested'), 'approval_decided': ('批复', 'Decision recorded'),
    'default_applied': ('已按默认动作处理', 'Default applied'), 'execution_receipted': ('执行回执', 'Execution receipt'),
    'awaiting_receipt': ('已交，待签收', 'Submitted, awaiting receipt'), 'unknown': ('看不出', 'Unknown'),
}
CHOICES = {'approve': ('批准', 'Approve'), 'reject': ('拒绝', 'Reject'), 'return': ('退回', 'Return')}
REQUEST_CATEGORIES = {
    'direction': ('定方向', 'Set direction'), 'external_commitment': ('对外承诺', 'External commitment'),
    'spend': ('花钱', 'Spending'), 'delete': ('删东西', 'Deletion'),
}
HANDOFF_REASONS = {
    'pending': ('等批复', 'Awaiting approval'), 'reject': ('请示已被拒绝', 'Request rejected'),
    'return': ('请示已被退回', 'Request returned'), 'hold': ('超期默认暂缓', 'Default hold after expiry'),
    'escalate': ('超期默认上报', 'Default escalation after expiry'),
}
CONFIRMATION_LABELS = {
    'choice': ('所选选项', 'Selected option'), 'human_quote': ('人的原话', 'Human’s exact words'),
    'session_ref': ('会话标识', 'Session reference'), 'confirmed_at': ('确认时间', 'Confirmation time'),
}
ORIGINAL_MISSING = ('原件缺失', 'Original missing')
TEXT_PREVIEW_LIMIT = 200 * 1024
BINARY_SUFFIXES = frozenset(('.7z', '.rar', '.tar', '.exe', '.dll', '.pyc', '.docx', '.xlsx', '.pptx',
                             '.docm', '.xlsm', '.pptm', '.odt', '.ods', '.odp'))
EVENT_CSS = """
.work-row>details{grid-column:1/-1}.event-fields{display:grid;grid-template-columns:minmax(6em,max-content) minmax(0,1fr);
gap:3px 14px;margin:6px 0}.event-fields dt{font-weight:600}.event-fields dd{margin:0;overflow-wrap:anywhere}
.waiting details,.waiting a{color:inherit}.waiting a{text-decoration:underline}
.decision-question{font-size:2rem;line-height:1.2;margin:0 0 .4em;color:inherit}
.evidence,.work-row li,.done-row li{overflow-wrap:anywhere}
pre.original{white-space:pre-wrap;overflow-wrap:anywhere}
"""


def artifact_id(delivery_id, item_id):
    return events_api.digest([delivery_id, item_id])


def original_text(name, data):
    """Classify the verified bytes the same way for the task page and the original URL."""
    if data is None or len(data) > TEXT_PREVIEW_LIMIT:
        return None
    suffix = Path(name).suffix.lower()
    mime = mimetypes.types_map.get(suffix, '')
    if (suffix in mimetypes.encodings_map or suffix in BINARY_SUFFIXES
            or mime.startswith(('audio/', 'video/', 'font/', 'application/vnd.ms-',
                                'application/vnd.openxmlformats-officedocument.', 'application/vnd.oasis.opendocument.'))
            or (mime.startswith('image/') and not mime.endswith('+xml'))
            or mime in ('application/octet-stream', 'application/pdf', 'application/zip',
                        'application/msword', 'application/wasm')):
        return None
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        return None
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', text):
        return None
    return text


def delivery_originals(events):
    relocated = {e['responds_to']: e['payload']['artifact_refs'] for e in events
                 if e['type'] == 'delivery_received' and 'artifact_refs' in e['payload']}
    for event in events:
        if event['type'] == 'delivery_submitted':
            for ref in relocated.get(event['event_id'], event['payload']['artifact_refs']):
                yield event, ref


def task_event_records(streams, legacy):
    """Replace only explicitly bound briefs. An event task always has its own identity."""
    files = {task['file']: task for task in legacy}
    by_id = {}
    for task in legacy:
        match = re.search(r'(?im)^\s*(?:[-*]\s+)?(?:task_id|任务单号)\s*[:：=]\s*(.+?)\s*$', task['brief'])
        if match:
            by_id.setdefault(match[1].strip(' \x60'), []).append(task)
    bound, tasks = set(), []
    for stream in streams:
        events = stream['events']
        task_id = stream['task_id'] or stream['task_key']
        dispatch = next((e['payload'] for e in events if e['type'] == 'task_dispatched'), {})
        brief_ref = Path(dispatch.get('brief_ref', '')).as_posix().removeprefix('fleet/')
        explicit = by_id.get(task_id, [])
        bound.update(task['group'] for task in explicit)
        brief = files.get(brief_ref) or (explicit[-1] if explicit else None)
        if brief:
            bound.add(brief['group'])
        stage, acceptance = 'unknown', None
        next_role, received, reviewed = dispatch.get('next_role'), False, False
        # Ignore stale handoffs and unsafe assignments retained by older event streams.
        handoffs = {h['acceptance_id']: h for h in events_api.handoffs(events)
                    if h['action'] in events_api.INTERNAL_ACTIONS}
        first_review = first_acceptance = None
        for event in events:
            kind, payload = event['type'], event['payload']
            if kind == 'task_dispatched':
                stage = kind
            elif kind in ('run_started', 'run_finished'):
                if stage in ('task_dispatched', 'run_started', 'run_finished') or (
                        kind == 'run_started' and acceptance and acceptance['payload']['decision'] == 'returned'):
                    stage = kind
            elif kind == 'delivery_submitted':
                stage, received, reviewed, acceptance = 'awaiting_receipt', False, False, None
            elif kind == 'delivery_received':
                received = True
                stage = 'review_recorded' if reviewed else kind
            elif kind == 'review_recorded':
                if first_review is None:
                    first_review = payload['verdict']
                reviewed = True
                if received:
                    stage = kind
            elif kind == 'acceptance_decided':
                stage, acceptance = payload['decision'], event
                next_role = payload['next_role']
                if first_acceptance is None:
                    first_acceptance = stage
            elif kind in ('handoff_claimed', 'followup_completed') and acceptance:
                handoff = handoffs.get(acceptance['event_id'], {})
                if event['event_id'] in (handoff.get('claim_id'), handoff.get('completion_id')):
                    stage = kind
        passed = acceptance and acceptance['payload']['decision'] == 'passed'
        blocked_handoffs = [h for h in handoffs.values() if h.get('approval_blockers')]
        blocked = bool(stream['error'] or blocked_handoffs or (acceptance and acceptance['payload']['decision'] == 'returned'))
        state = {'task_dispatched': 'dispatched', 'run_started': 'running'}.get(stage, stage)
        tasks.append(dict(task_id=task_id, file=brief['file'] if brief else task_id,
                          title=brief['title'] if brief else dispatch.get('goal', task_id),
                          group='event:' + stream['task_key'], stream=stream, dispatch=dispatch,
                          role=dispatch.get('assignee'), next_role=next_role, state=state, stage=stage, blocked=blocked,
                          passed_at=date.fromisoformat(acceptance['occurred_at'][:10]) if passed else None,
                          blocked_handoffs=blocked_handoffs, first_pass=first_review == first_acceptance == 'passed'))
    return [task for task in legacy if task['group'] not in bound] + tasks


def requests_in(streams):
    for stream in streams:
        pending = {b['request_id']: b for b in events_api.handoff_approval_blockers(stream['events'])
                   if b['status'] in ('pending', 'incomplete')}
        for event in stream['events']:
            if event['type'] == 'approval_requested':
                yield stream, event, pending.get(event['payload']['request_id'])


def board_waiting(card, today, requests):
    waiting, notes = waiting_partition(card, today)
    # Request IDs are unique within a task. A card entry with an ambiguous ID stays visible.
    counts = {}
    for _, event, _ in requests:
        name = event['payload']['request_id']
        counts[name] = counts.get(name, 0) + 1
        counts[event['event_id']] = 1
    def linked(item):
        marker = re.search(r"""(?:^|[\s[(])request_id\s*[:=：]\s*[\x60"']?([^\s\]\x60"'；;,)]+)""", item['raw'], re.I)
        return marker and counts.get(marker[1]) == 1
    return [item for item in waiting if not linked(item)], notes


def task_overview(tasks, today):
    """One current state per task, shared by the page and status line."""
    groups = {}
    for task in tasks:
        groups.setdefault(task['group'], []).append(task)
    active, done_items, firsts = [], [], []

    def version(task):
        versions = re.findall(r'(?i)(?:^|[\s_-])v(\d+)', task['title'] + ' ' + task['file'])
        return max(map(int, versions), default=1)

    def report_order(pair):
        return pair[1]['date'], natural_key(pair[1]['file'])

    for members in groups.values():
        if 'stream' in members[0]:
            task = members[0]
            when = task['passed_at']
            if not when or task['stream']['error']:
                active.append(task)
            elif today - timedelta(days=6) <= when <= today:
                done_items.append((task, dict(date=when, file=task['file'], fallback=False)))
                firsts.append(task['first_pass'])
            elif when < today and task['blocked_handoffs']:
                active.append(task)
            continue
        latest_task = max(members, key=lambda task: (version(task), bool(task['note_problem']), bool(task['reports']),
                                                     task['state'] != 'unknown', task['file']))
        if latest_task['note_problem'] or not latest_task['reports']:
            active.append(latest_task)
            continue
        unique = {}
        for task in members:
            for report in task['reports']:
                if report['date'] and report['date'] <= today:
                    unique[(report['file'], report['delivery'])] = (task, report)
        reports = list(unique.values())
        current = [pair for pair in reports if version(pair[0]) == version(latest_task)]
        if not current:
            continue
        task, report = max(current, key=report_order)
        if report['outcome'] == 'returned':
            active.append(dict(task, state='returned', blocked=True,
                               evidence=[(report['file'], report['conclusion'])]))
            continue
        if report['date'] < today - timedelta(days=6):
            continue
        done_items.append((dict(task, state='passed', blocked=False), report))
        declared = [pair for pair in reports if pair[1]['first']]
        if len(declared) == 1 and not any(pair[1]['date'] < declared[0][1]['date'] for pair in reports):
            firsts.append(declared[0][1]['outcome'] == 'passed')
    done_items.sort(key=lambda pair: (pair[1]['date'], pair[1]['file']), reverse=True)
    ratio = round(100 * sum(firsts) / len(firsts)) if done_items and len(firsts) == len(done_items) else None
    return active, done_items, ratio


def display_escaper(project, lang):
    labels = LABELS[lang]

    def clean(value):
        value = str(value)
        for path in (str(project.absolute()), str(project.absolute()).replace('\\', '/')):
            value = value.replace(path, labels['relative'])
        value = re.sub(r"(?<![\w])(?:[A-Za-z]:[\\/]|\\\\)[^\s`<>\"'|；，。)]+", labels['relative'], value)
        value = re.sub(r"(?<![\w:/<])/(?:[^/\s`<>\"'|；，。)]+/)*[^/\s`<>\"'|；，。)]+", labels['relative'], value)
        return value

    return lambda value: escape(clean(value), quote=True)


def card_settings(card):
    """Read named card fields and table cells, excluding fenced examples."""
    values, fenced = {}, False
    for line in card.splitlines():
        if re.match(r'^\s*(?:\x60{3}|~~~)', line):
            fenced = not fenced
            continue
        if fenced:
            continue
        line = re.sub(r'^\s*[-*+]\s+', '', line).strip().strip('|').replace('**', '').strip()
        pair = re.match(r'(\x60?[^:：|=\x60]+\x60?)\s*[:：|=]\s*(.+)$', line)
        if pair:
            values[pair[1].strip(' \x60').casefold()] = pair[2].strip().strip('\x60"\'')
    return values


def watch_records(project, card):
    fields = card_settings(card)
    record = fields.get('recordpath')
    records, bad_lines = {}, []
    if not record:
        return fields, records, bad_lines
    try:
        path = events_api._rooted_path(project, record, None)
        with path.open('rb') as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    check = json.loads(line.decode('utf-8-sig'))
                    if not (isinstance(check, dict) and isinstance(check.get('check_id'), str)
                            and check['check_id'].strip() and events_api.valid_timestamp(check.get('check_time'))
                            and check.get('check_status') in ('ok', 'failed')):
                        raise ValueError('invalid watcher check')
                    records[check['check_id']] = check
                except (ValueError, UnicodeError):
                    if line.endswith(b'\n'):
                        bad_lines.append(number)
    except (OSError, ValueError, RuntimeError):
        bad_lines.append(None)
    return fields, records, bad_lines


def wake_time(value):
    if not value:
        return None
    # Accept a written absolute time. An interval or time without a zone cannot establish a wake.
    value = re.sub(r'(?:[(（]?\s*(?:拟定|提议|已确认|proposed|confirmed)\s*[)）]?)', '', value, flags=re.I).strip()
    match = re.fullmatch(r'(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d(?::\d\d(?:\.\d+)?)?)\s*'
                         r'(UTC|GMT|Z|(?:UTC|GMT)?[+-]\d\d:\d\d|[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+)+)',
                         value, re.I)
    if not match:
        return None
    clock = match[2] + (':00' if len(match[2]) == 5 else '')
    if '/' in match[3]:
        wall_time = match[1] + 'T' + clock
        if events_api.valid_timestamp(wall_time + 'Z'):
            return wall_time + ' ' + match[3]
        return None
    zone = match[3].upper().removeprefix('UTC').removeprefix('GMT') or 'Z'
    stamp = match[1] + 'T' + clock + zone
    return stamp if events_api.valid_timestamp(stamp) else None


def decision_identity(lang, source, status):
    if not source or not status:
        return '来源不明' if lang == 'zh' else 'Unknown source'
    if (source, status) == ('local_page', 'unverified'):
        return '本机页面，未核身份' if lang == 'zh' else 'Local page, identity unverified'
    if (source, status) == ('execution_session', 'unverified'):
        return '执行会话登记，未核身份' if lang == 'zh' else 'Recorded in the execution session, identity unverified'
    label = '来源：{} · 身份状态：{}' if lang == 'zh' else 'Source: {} · Identity status: {}'
    return label.format(source, status)


class EventPage:
    """The same escaped HTML fragments serve the offline board and the loopback reader."""

    def __init__(self, project, lang, csrf_token=None, roots=None):
        self.project, self.lang, self.csrf, self.roots = Path(project), lang, csrf_token, roots
        self.h = display_escaper(self.project, lang)

    def t(self, zh, en):
        return zh if self.lang == 'zh' else en

    def data(self, value):
        if isinstance(value, (list, dict)):
            value = json.dumps(value, ensure_ascii=False)
        return self.h(value if value is not None else LABELS[self.lang]['unknown'])

    def fields(self, rows):
        return '<dl class="event-fields">' + ''.join('<dt>{}</dt><dd>{}</dd>'.format(self.t(zh, en), self.data(value))
                                                     for zh, en, value in rows) + '</dl>'

    def execution_only(self):
        return self.t('请到执行的会话里确认。', 'Confirm in the execution session.')

    def identity_note(self, event):
        source, status = event.get('actor_source'), event.get('identity_status')
        if event['type'] in ('approval_decided', 'execution_receipted') or not source or not status:
            return ' · ' + self.h(decision_identity(self.lang, source, status))
        return ''

    def choice_label(self, choice):
        return self.t(*CHOICES[choice]) if isinstance(choice, str) and choice in CHOICES else choice

    def request(self, stream, event, *, pending=None, link_task=False):
        p = event['payload']
        category = events_api.human_request_category(p)
        category_name = self.t(*REQUEST_CATEGORIES[category]) if category else p['action_class']
        rows = [('事项', 'Subject', p['subject_ref']), ('类别', 'Action class', category_name),
                ('授权岗', 'Authorized role', p['authorized_role']), ('审批依据', 'Policy', p['policy_ref']),
                ('推荐', 'Recommendation', self.choice_label(p['recommendation'])), ('请示理由', 'Request reason', p['reason']),
                ('到期', 'Due', p['due_at']),
                ('默认动作', 'Default', p['default_action']), ('决定编号', 'Case', p['case_id'])]
        reference = frozen = None
        history = {}
        for earlier in stream['events']:
            if earlier['event_id'] == event['event_id']:
                break
            history[earlier['event_id']] = earlier
            if earlier['type'] == 'acceptance_decided':
                reference = earlier['payload']['reason']
            elif earlier['type'] == 'context_frozen' and earlier['payload']['case_id'] == p['case_id']:
                frozen = earlier['payload']
        ancestor = history.get(event['responds_to'])
        if ancestor and ancestor['type'] == 'approval_requested':
            prior = events_api.request_answers(stream['events']).get(ancestor['event_id'], {})
            if prior.get('superseded_by') == p['request_id']:
                rows.append(('替代请示', 'Replaces request', ancestor['payload']['request_id']))
        while ancestor:
            if ancestor['type'] == 'acceptance_decided':
                reference = ancestor['payload']['reason']
                break
            ancestor = history.get(ancestor['responds_to'])
        if reference:
            rows.append(('验收理由（参考）', 'Acceptance reason (reference)', reference))
        question = p.get('question') or self.t('未记录请示问句', 'Decision question not recorded')
        out = ['<article class="wait-item undated"><div><h2 class="decision-question">{}</h2>'.format(self.h(question)),
               '<dl class="event-fields">']
        for option in p['options']:
            if isinstance(option, dict):
                choice, consequence = option['choice'], option['consequence']
                proceeds = option.get('proceeds')
            else:
                choice, consequence = option, self.t('未记录后果', 'Consequence not recorded')
                proceeds = None
            if proceeds is True:
                handoff = self.t('下一岗可接着办', 'Next role can proceed')
            elif proceeds is False:
                handoff = self.t('下一岗不能接着办', 'Next role cannot proceed')
            else:
                handoff = self.t('未声明能否签领', 'Handoff effect not recorded')
            out.append('<dt>{}</dt><dd>{} · {}</dd>'.format(self.h(self.choice_label(choice)), self.h(consequence), handoff))
        out.append('</dl>')
        if pending:
            if pending['status'] == 'incomplete':
                out.append('<p>{}</p>'.format(self.block_reason(pending)))
            out.append('<p>{}</p>'.format(self.execution_only()))
        task_name = self.h(stream['task_id'])
        if link_task and self.csrf:
            task_name = '<a href="/tasks/{}">{}</a>'.format(quote(stream['task_id'], safe=''), task_name)
        out.extend(['<p>{} · {}{}</p>'.format(task_name, self.h(p['request_id']), self.identity_note(event)), self.fields(rows)])
        if frozen:
            out.append('<details><summary>{}</summary><div class="evidence">{}</div></details>'.format(
                self.t('事前依据', 'Frozen observations'), self.data(frozen['before'])))
        out.append('</div></article>')
        return ''.join(out)

    def inbox(self, requests):
        return ''.join(self.request(s, e, pending=pending, link_task=True) for s, e, pending in requests if pending)

    def block_reason(self, blocker):
        if blocker['status'] == 'does_not_proceed':
            return self.t('“{}”不放行 · {}', '“{}” blocks handoff · {}').format(
                self.h(self.choice_label(blocker['choice'])), self.h(blocker['consequence']))
        if blocker['status'] == 'undeclared':
            return self.t('“{}”未声明能否签领', 'Handoff effect not recorded for “{}”').format(
                self.h(self.choice_label(blocker['choice'])))
        if blocker['status'] == 'incomplete':
            fields = [self.t(*CONFIRMATION_LABELS[key]) for key in blocker['missing']]
            return self.t('确认缺少{}', 'Confirmation missing {}').format(self.t('、', ', ').join(fields))
        return self.t(*HANDOFF_REASONS[blocker['status']])

    def receipt(self, request, event):
        payload = event['payload']
        result = ' · {} · {}'.format(self.h(payload['outcome']), self.h(payload['execution_ref']))
        if not events_api.human_request_category(request):
            return result
        confirmation = events_api.receipt_confirmation(event)
        status = events_api.confirmation_status(request, event)
        if status['status'] != 'approve':
            result += '<p>{}</p>'.format(self.block_reason(status))
        rows = [
            (*labels, self.choice_label(confirmation[key]) if key == 'choice' else confirmation[key])
            for key, labels in CONFIRMATION_LABELS.items() if key in confirmation
        ]
        return result + (self.fields(rows) if rows else '')

    def execution_receipts(self, requests):
        out = []
        for stream, event, _ in requests:
            if not events_api.human_request_category(event['payload']):
                continue
            for answer in stream['events']:
                if answer['responds_to'] != event['event_id'] or answer['type'] != 'execution_receipted':
                    continue
                task_id = self.h(stream['task_id'])
                if self.csrf:
                    task_id = '<a href="/tasks/{}">{}</a>'.format(quote(stream['task_id'], safe=''), task_id)
                out.append('<li>{} · {} · {}{}{}</li>'.format(
                    task_id, self.h(event['payload']['request_id']), self.h(answer['occurred_at']),
                    self.identity_note(answer), self.receipt(event['payload'], answer)))
        if out:
            return '<details><summary>{}</summary><ul>{}</ul></details>'.format(
                self.t('执行回执', 'Execution receipts'), ''.join(out))
        return ''

    def blocked_handoffs(self, task):
        notices = []
        for handoff in task['blocked_handoffs']:
            reasons = ['{} · {}'.format(self.block_reason(b), self.h(b['request_id']))
                       for b in handoff['approval_blockers']]
            notices.append('<p class="meta">{} · {} · {}</p>'.format(
                self.t('下一岗暂不能签领', 'Handoff blocked'), self.h(handoff['next_role']), ' / '.join(reasons)))
        return ''.join(notices)

    def task(self, task):
        stream = task['stream']
        dispatch = task['dispatch']
        by_id = {}
        out = []
        for _, request, status in requests_in([stream]):
            by_id[request['event_id']] = request['payload'], status
            if status:
                out.append(self.request(stream, request, pending=status))
        out.append(self.fields([('单号', 'Task ID', task['task_id']), ('目标', 'Goal', dispatch.get('goal')),
                            ('执行人', 'Assignee', dispatch.get('assignee')), ('复核人', 'Reviewer', dispatch.get('reviewer')),
                            ('验收人', 'Acceptor', dispatch.get('acceptor')), ('条件', 'Criteria', dispatch.get('criteria')),
                            ('下一岗', 'Next role', task['next_role'])]))
        criteria = events_api.revision_criteria(stream['events'])
        if criteria and criteria != dispatch.get('criteria'):
            out.append(self.fields([('重交适用条件', 'Criteria for resubmission', criteria)]))
        if stream['error']:
            out.append('<p>{} {}</p>'.format(self.t('记录损坏，以下仅为可核部分。', 'Damaged history; verified prefix shown.'),
                                              self.h(stream['error'])))
        for delivery, ref in delivery_originals(stream['events']):
            preview = None
            if not isinstance(ref, dict):
                ref = {}
            try:
                filename, checksum, data = events_api.read_original(
                    self.project, ref, self.roots, keep_bytes=TEXT_PREVIEW_LIMIT if self.csrf else 0,
                    pinned_root=bool(self.csrf))
                same = checksum == ref['sha256']
                status = self.t('指纹吻合', 'Verified') if same else self.t('指纹已变', 'Fingerprint changed')
                if same and self.csrf:
                    preview = original_text(filename, data)
            except (KeyError, TypeError, OSError, RuntimeError, ValueError):
                same, status = False, self.t(*ORIGINAL_MISSING)
                root_id = ref.get('root_id', 'project')
                if (not self.csrf and isinstance(root_id, str) and root_id and root_id != 'project'
                        and root_id not in (self.roots or {})):
                    status = self.t('原件根没登记', 'Original root not registered')
            name = '{} ({})'.format(self.data(ref.get('item_id')), self.data(ref.get('path')))
            if self.csrf and same and ref.get('item_id'):
                name = '<a href="/artifacts/{}">{}</a>'.format(artifact_id(delivery['event_id'], ref['item_id']), name)
            out.append('<p class="evidence">{} {} · {} · {} · SHA-256 {}</p>'.format(
                self.t('版本', 'Revision'), self.h(delivery['payload']['revision']), name, status, self.data(ref.get('sha256'))))
            if preview is not None:
                out.append('<details><summary>{}</summary><pre class="original"><code>{}</code></pre></details>'.format(
                    self.t('查看全文', 'Read full text'), escape(preview)))
        out.append('<ol>')
        for event in stream['events']:
            kind, p = event['type'], event['payload']
            stage = p['decision'] if kind == 'acceptance_decided' else kind
            out.append('<li>{} · {} · {}{}'.format(self.h(event['occurred_at']), self.t(*EVENT_TITLES[stage]),
                                                   self.h(event['actor_role']), self.identity_note(event)))
            if kind == 'approval_requested':
                if not events_api.human_request_category(p):
                    out.append('<details><summary>{} · {}</summary>{}</details>'.format(
                        self.t('旧请示详情', 'Archived request details'), self.h(p['request_id']), self.request(stream, event)))
                elif by_id[event['event_id']][1]:
                    out.append(' · ' + self.h(p['request_id']))
                else:
                    out.append(self.request(stream, event))
            elif kind == 'approval_decided':
                out.append(' · {} · {}'.format(self.h(self.choice_label(p['choice'])), self.h(p['reason'])))
            elif kind == 'review_recorded':
                out.append(self.fields([('结论', 'Verdict', p['verdict']), ('审核理由', 'Review findings', p['checks']),
                                        ('审核记录', 'Review record', p['review_ref'])]))
            elif kind == 'acceptance_decided':
                out.append(self.fields([('版本', 'Revision', p['revision']), ('理由', 'Reason', p['reason']),
                                        ('未达条件', 'Unmet criteria', p.get('unmet_criteria', [])),
                                        ('下一岗', 'Next role', p['next_role']), ('后续动作', 'Follow-up action', p['action'])]))
                if event['schema_version'] == events_api.CITED_ACCEPTANCE_VERSION:
                    for rule in p.get('rule_violations', []):
                        source = '{}:{}'.format(rule['path'], rule['line'])
                        out.append(self.fields([('派单条件以外的理由', 'Reason outside assigned criteria', rule['finding']),
                                                ('成文规矩', 'Written rule', rule['quote']), ('出处', 'Source', source)]))
                    if p.get('suggestions'):
                        out.append(self.fields([('下版建议（不阻断）', 'Suggestions (non-blocking)', p['suggestions'])]))
            elif kind == 'execution_receipted':
                request, _ = by_id.get(event['responds_to'], ({}, None))
                out.append(self.receipt(request, event))
            else:
                info_fields = {'run_started': ('run_id', 'provider', 'model', 'effort'), 'run_finished': ('run_id', 'outcome', 'exit_status'),
                               'delivery_submitted': ('revision',), 'default_applied': ('action',),
                               'handoff_claimed': ('receiver_role',), 'followup_completed': ('result_ref',)}
                out.extend(' · ' + self.data(p[k]) for k in info_fields.get(kind, ()))
            out.append('</li>')
        out.append('</ol>')
        return ''.join(out)

    def task_row(self, task, done=False):
        title = self.h(task['title'])
        if self.csrf and task['stream']['task_id']:
            title = '<a href="/tasks/{}">{}</a>'.format(quote(task['task_id'], safe=''), title)
        return ('<article class="{}{}" data-task="{}" data-status="{}" data-blocked="{}"><div><p class="title">{}</p>'
                '<div class="meta">{}</div>{}</div><div class="stage"><span class="badge">{}</span></div>'
                '<details><summary>{}</summary>{}</details></article>').format(
                    'done-row' if done else 'work-row', ' blocked' if task['blocked'] else '', self.h(task['file']),
                    self.h(task['state']), str(task['blocked']).lower(), title, self.h(task['role'] or ''), self.blocked_handoffs(task),
                    self.t(*EVENT_TITLES[task['stage']]), self.t('任务单详情', 'Task details'), self.task(task))

    def watch(self, card):
        fields, checks, bad = watch_records(self.project, card)
        def setting(*names):
            return next((fields[name] for name in names if name in fields), None)
        role = setting('watcher role', 'watch role', 'responsible role', '负责岗', '值守负责岗')
        contact = setting('contact', 'watcher contact', '联系人')
        confirmed = setting('confirmed next wake', 'next wake (confirmed)', '已确认下次唤醒', '下次唤醒（已确认）')
        proposed = setting('proposed next wake', 'next wake (proposed)', '拟定下次唤醒', '下次唤醒（拟定）',
                           '下次唤醒(拟定)', '拟定的下次唤醒')
        written = setting('next wake', 'next_wake', '下次唤醒')
        wake = wake_time(confirmed or proposed or written)
        if wake and not confirmed:
            status = setting('next wake status', 'next_wake_status', '唤醒状态')
            confirmed_value = (status or '').strip().casefold() in ('confirmed', '已确认', '已核实')
            if not status and written:
                confirmed_value = bool(re.search(
                    r'^(?:confirmed|已确认)\s+|[（(]\s*(?:confirmed|已确认)\s*[)）]\s*$', written, re.I))
            if proposed or not confirmed_value:
                wake += ' · ' + self.t('拟定', 'Proposed')
        recent = sorted(checks.values(), key=lambda row: events_api._timestamp_key(row['check_time']), reverse=True)
        success = next((row['check_time'] for row in recent if row['check_status'] == 'ok'), None)
        failed = next((row for row in recent if row['check_status'] == 'failed'), {})
        rows = [('负责岗', 'Watcher role', role), ('联系人', 'Contact', contact), ('下次唤醒', 'Next wake', wake),
                ('最近一次成功', 'Last successful check', success), ('最近一次失败', 'Last failed check', failed.get('check_time')),
                ('失败原因', 'Failure reason', failed.get('message'))]
        out = [self.fields(rows)]
        for number in bad:
            message = (self.t('记录无法读取', 'Record unavailable') if number is None else
                       self.t('坏行 {}', 'Invalid line {}').format(number))
            out.append('<p>{}</p>'.format(message))
        if recent:
            latest = recent[0]
            out.append('<details><summary>{}</summary>'.format(self.t('最近一次检查', 'Latest check')))
            out.append(self.fields([(zh, en, latest.get(key)) for zh, en, key in (
                ('检查编号', 'Check ID', 'check_id'), ('检查时间', 'Check time', 'check_time'),
                ('检查结果', 'Check status', 'check_status'), ('经理在运行', 'Manager running', 'running'),
                ('最近实质活动', 'Last activity', 'last_activity'), ('活动依据', 'Activity evidence', 'last_activity_evidence'),
                ('停滞小时', 'Idle hours', 'idle_hours'), ('有排队工作', 'Queued work', 'queued'),
                ('停滞事件', 'Stall event', 'idle_event'), ('提醒送达状态', 'Wake delivery', 'wake'),
                ('提醒记录', 'Message', 'message'), ('人工询问', 'Human queries', 'human_queries'))]))
            previous = next((c['previous_wake'] for c in recent if isinstance(c.get('previous_wake'), dict)
                             and c['previous_wake']), {})
            out.append(self.fields([('上次提醒编号', 'Previous wake ID', previous.get('wake_id')),
                                    ('接单观察', 'Observed follow-up', previous.get('outcome')),
                                    ('观察时间', 'Observed at', previous.get('observed_at')),
                                    ('接单依据', 'Follow-up evidence', previous.get('evidence'))]))
            out.append('</details>')
        return ''.join(out)


def render_view(project, view, lang=None, *, task_id=None, csrf_token=None, roots=None):
    project = Path(project)
    lang = project_language(project, lang)
    page = EventPage(project, lang, csrf_token, roots)
    card = read(project / 'AGENTS.md', project)
    if view == 'watch':
        title, content = page.t('值守', 'Watcher'), page.watch(card)
    elif view == 'inbox':
        title = page.t('收件箱', 'Inbox')
        requests = list(requests_in(events_api.list_tasks(project)))
        content = page.inbox(requests)
        if not content:
            content = '<p>{}</p>'.format(LABELS[lang]['none'])
        content += page.execution_receipts(requests)
    elif view == 'task':
        stream = events_api.read_task(project, task_id)
        if not stream['events'] and not stream['error']:
            raise KeyError(task_id)
        task = task_event_records([stream], [])[-1]
        title = '{} · {}'.format(page.t('任务单', 'Task'), task['task_id'])
        content = page.task(task) + page.blocked_handoffs(task)
    else:
        raise KeyError(view)
    return ('<!doctype html><html lang="{}"><head><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1"><title>{}</title><style>{}</style></head>'
            '<body><main><header><h1>{}</h1><a href="/">{}</a></header><section>{}</section></main></body></html>').format(
                'zh-CN' if lang == 'zh' else 'en', page.h(title), CSS + EVENT_CSS, page.h(title), LABELS[lang]['title'], content)


def render(project, lang=None, today=None, *, csrf_token=None, roots=None):
    lang = project_language(project, lang)
    today = as_today(today)
    project = Path(project)
    fleet, labels = project / 'fleet', LABELS[lang]
    page = EventPage(project, lang, csrf_token, roots)
    h = page.h

    def link(relative, label=None):
        if csrf_token:
            return h(relative if label is None else label)
        return '<a href="{}">{}</a>'.format(escape(quote(relative, safe='/'), quote=True), h(relative if label is None else label))

    def preferred(index):
        for language in (lang, 'en' if lang == 'zh' else 'zh'):
            path = fleet / MAPS[language][index]
            if path.is_file():
                return path
        return fleet / MAPS[lang][index]

    def unknown(value):
        return labels['yes'] if value else labels['unknown']

    def duration(seconds):
        if seconds is None:
            return labels['unknown']
        minutes = seconds // 60
        if minutes < 60:
            return '{} {}'.format(minutes, '分钟' if lang == 'zh' else 'min')
        hours, minutes = divmod(minutes, 60)
        return '{} {} {} {}'.format(hours, '小时' if lang == 'zh' else 'h', minutes, '分钟' if lang == 'zh' else 'min')

    roster = []
    source = read(preferred(0), fleet)
    if source:
        try:
            roster = roster_rows(source, lang)
        except ValueError:
            pass
    streams = events_api.list_tasks(project)
    tasks = task_records(project, lang)
    if streams:
        tasks = task_event_records(streams, tasks)
    card = read(project / 'AGENTS.md', project)
    requests = list(requests_in(streams))
    waiting, notes = board_waiting(card, today, requests)
    waiting_available = bool(card and re.search(r'^##\s+(?:等我定|Decisions needed)\s*$', card, re.M | re.I))
    active, done_items, ratio = task_overview(tasks, today)
    busy = {task['role'] for task in active if task['state'] in ('dispatched', 'running') and task['role']}
    out = ['<!doctype html>', '<html lang="{}"><head><meta charset="utf-8">'.format('zh-CN' if lang == 'zh' else 'en'),
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           # Live pages receive their CSP from the server, including its exact login-script hash.
           '' if csrf_token else '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'">',
           '<title>{}</title><style>{}</style></head><body><main>'.format(h(labels['title']), CSS + EVENT_CSS if streams or csrf_token else CSS),
           '<header><h1>{}</h1><span class="stamp">{}</span></header>'.format(h(labels['title']), today.isoformat()),
           '<section id="waiting" class="waiting"><div class="section-head"><h2>{}</h2></div>'.format(h(labels['waiting']))]
    if waiting:
        for item in waiting:
            dated = item['date']
            if dated and dated > today:
                age = (f'{dated:%m-%d} 到期' if lang == 'zh' else
                       f'Due {EN_MONTHS[dated.month - 1]} {dated.day}')
            elif item['days'] is None:
                age = labels['unknown']
            elif item['days'] == 0:
                age = labels['today']
            else:
                age = '{} {} {}'.format(labels['age'], item['days'], labels['day'] if item['days'] == 1 else labels['days'])
            date_cell = '<div class="wait-age">{}</div>'.format(h(age)) if item['has_date'] else ''
            out.append('<article class="wait-item{}">{}<div><details class="wait-question"><summary><span>{}</span></summary><p class="full-question">{}</p></details>{}</div></article>'.format(
                '' if item['has_date'] else ' undated', date_cell, h(item['text']), h(item['text']), '<p class="who">{} · {}</p>'.format(h(labels['waiting_for']), h(item['who'])) if item['who'] else ''))
    elif not any(pending for _, _, pending in requests):
        out.append('<p class="empty">{}</p>'.format(h(labels['none'] if waiting_available else labels['empty'])))
    if streams:
        out.extend([page.inbox(requests), page.execution_receipts(requests)])
    if csrf_token:
        out.append('<p><a href="/inbox">{}</a></p>'.format(page.t('收件箱', 'Inbox')))
    if notes:
        out.append('<details class="waiting-notes"><summary>{}</summary><ul>{}</ul></details>'.format(
            h(labels['notes'].format(len(notes))), ''.join('<li>{}</li>'.format(h(item['raw'])) for item in notes)))
    out.append('</section><section id="active"><div class="section-head"><h2>{}</h2><span class="muted">{}</span></div>'.format(h(labels['active']), len(active)))
    for task in active:
        if 'stream' in task:
            out.append(page.task_row(task))
            continue
        state = task['state']
        status = labels[state]
        if task['blocked'] and state not in ('returned', 'missing'):
            status = task['note_problem'] or labels['flagged']
        receipt = labels['no'] if task['notes_only'] else unknown(task['received'])
        review = labels['no'] if state == 'returned' or task['notes_only'] or task['note_problem'] else labels['unknown']
        out.append('<article class="work-row{}" data-task="{}" data-status="{}" data-blocked="{}"><div><p class="title">{}</p><div class="checks">{} · {} · {}</div></div>'.format(
            ' blocked' if task['blocked'] else '', h(task['file']), h(state), str(task['blocked']).lower(), h(task['title']),
            h(labels['ended'] + ': ' + unknown(task['ended'])), h(labels['receipt'] + ': ' + receipt), h(labels['review'] + ': ' + review)))
        out.append('<div class="assignment"><span>{}</span><div class="meta">{}: {}</div></div><div class="stage"><span class="badge">{}</span><div class="meta">{}: {}</div></div></article>'.format(
            h(task['role'] or labels['unidentified']), h(labels['assigned']), h(task['assigned'] or labels['unknown']), h(status), h(labels['elapsed']), h(duration(task['elapsed']))))
    if not active:
        out.append('<p class="empty">{}</p>'.format(h(labels['no_work'] if tasks else labels['empty'])))
    weekly = labels['weekly'].format(len(done_items))
    file_note = (' · ' + labels['file_time']) if any(report['fallback'] for _, report in done_items) else ''
    out.append('</section><section id="done"><div class="section-head"><h2>{}</h2><span class="weekly">{}<small class="weekly-note">{}</small></span></div>'.format(h(labels['done']), h(weekly), h(file_note)))
    if ratio is not None:
        out.append('<p class="muted">{}</p>'.format(h(labels['first'].format(ratio))))
    for task, report in done_items:
        if 'stream' in task:
            out.append(page.task_row(task, done=True))
            continue
        returned = report['outcome'] == 'returned'
        out.append('<article class="done-row{}" data-task="{}" data-status="{}" data-blocked="{}"><div><p class="title">{}</p><div class="meta">{} · {}</div></div><div class="stage"><span class="badge">{}</span><div class="meta">{}</div></div><details><summary>{}</summary><div class="evidence">{}<br>{}</div></details></article>'.format(
            ' blocked' if returned else '', h(task['file']), 'returned' if returned else 'passed', str(returned).lower(), link(report['delivery'], task['title']),
            h(task['role'] or labels['unidentified']), h(task['assigned'] or labels['unknown']), h(labels['returned'] if returned else labels['passed']), h(report['date'].isoformat()), h(labels['details']), h(plain_evidence(report['conclusion'])), link(report['file'])))
    if not done_items:
        out.append('<p class="empty">{}</p>'.format(h(labels['no_done'] if tasks else labels['empty'])))
    out.append('</section><section id="people"><div class="section-head"><h2>{}</h2>'.format(h(labels['people'])))
    chart = '组织图.md' if lang == 'zh' else 'chart.md'
    if read(fleet / chart, fleet):
        out.append(link(chart, labels['chart']))
    out.append('</div>')
    if roster:
        out.append('<div class="people-grid"><article class="person human"><h3>{}</h3><p class="meta">{}</p></article>'.format(h(labels['human']), h(labels['human_role'])))
        for row in roster:
            working = row['Role'] in busy
            out.append('<article class="person" data-role="{}" data-busy="{}"><div class="person-head"><h3>{}</h3><span class="{}">{}</span></div><p class="meta" title="{}">{}</p><p class="meta">{}</p></article>'.format(
                h(row['Role']), str(working).lower(), h(row['Role']), 'busy' if working else 'idle', h(labels['busy'] if working else labels['idle']), h(row['Assigned']), h(labels['assigned_to'].format(re.split(r'[；;]', row['Assigned'], maxsplit=1)[0].strip())), h(labels['reports_to'].format(row['Reports to']))))
        out.append('</div>')
    else:
        out.append('<p class="empty">{}</p>'.format(h(labels['empty'])))
    if streams or csrf_token:
        out.append('<details><summary>{}</summary>{}</details>'.format(page.t('值守', 'Watcher'), page.watch(card)))
        if csrf_token:
            out.append('<a href="/watch">{}</a>'.format(page.t('值守记录', 'Watcher record')))
    footer = page.t('刷新网页可查看最新记录。', 'Refresh the page to see the latest records.') if csrf_token else labels['note']
    out.append('</section><footer>{}</footer></main></body></html>'.format(h(footer)))
    return '\n'.join(out) + '\n'


def status_line(project, lang=None, today=None):
    language = lang if lang in MAPS else 'zh'
    try:
        project = Path(project)
        language = project_language(project, lang)
        today = as_today(today)
        card = read(project / 'AGENTS.md', project)
        tasks = task_records(project, language, with_roster=False)
        streams = events_api.list_tasks(project)
        requests = list(requests_in(streams))
        if streams:
            tasks = task_event_records(streams, tasks)
        available = bool(tasks or re.search(r'^##\s+(?:等我定|Decisions needed)\s*$', card, re.M | re.I))
        if not available:
            return no_records_line(language)
        active, _, _ = task_overview(tasks, today)
        running = sum(task['state'] in ('dispatched', 'running') for task in active)
        waiting = len(board_waiting(card, today, requests)[0]) + sum(1 for _, _, pending in requests if pending)
        if language == 'en':
            return 'Fleet: {} running · {} waiting for you'.format(running, waiting)
        return '舰队：{} 在跑 · {} 等你'.format(running, waiting)
    except BaseException:
        return no_records_line(language)


def no_records_line(language):
    return 'Fleet: no records yet' if language == 'en' else '舰队：还没有记录'


def stdin_project():
    try:
        if sys.stdin.isatty():
            return Path('.')
        payload = json.load(sys.stdin)
        workspace = payload.get('workspace') if isinstance(payload, dict) else None
        project = workspace.get('project_dir') if isinstance(workspace, dict) else None
        if isinstance(project, str) and project.strip():
            return Path(project)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return Path('.')


class StatusParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    quiet = any(arg == '--status-line' or arg.startswith('--status-line=') for arg in argv)
    language = 'en' if '--lang=en' in argv or any(argv[i:i + 2] == ['--lang', 'en'] for i in range(len(argv))) else 'zh'
    parser_type = StatusParser if quiet else argparse.ArgumentParser
    parser = parser_type(description='Generate an offline fleet board. / 生成离线舰队看板。', add_help=not quiet)
    parser.add_argument('--project', type=Path, help='Project root / 项目根目录')
    parser.add_argument('--lang', choices=('zh', 'en'), help='Page language; default: project files / 页面语言；默认按项目文件判断')
    parser.add_argument('--today', help='Window end date, YYYY-MM-DD / 七天窗口的最后日期')
    parser.add_argument('--status-line', action='store_true', help='Print one status line only / 只打印一行状态')
    if quiet:
        try:
            args = parser.parse_args(argv)
            project = args.project if args.project is not None else stdin_project()
            language = project_language(project, args.lang)
            result = status_line(project, language, args.today)
        except BaseException:
            result = no_records_line(language)
        print(result)
        return 0
    args = parser.parse_args(argv)
    project = args.project if args.project is not None else Path('.')
    language = project_language(project, args.lang)
    try:
        today = as_today(args.today)
    except (TypeError, ValueError):
        parser.error('--today requires YYYY-MM-DD')
    output = project / 'fleet' / MAPS[language][5]
    try:
        page = render(project, language, today)
        output.resolve().relative_to(project.resolve())
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(page)
    except (OSError, UnicodeError, ValueError, RuntimeError):
        print('ERROR：看板写入失败，请核对项目目录。' if language == 'zh' else
              'ERROR: Could not write board; check the project directory.', file=sys.stderr)
        return 2
    print('fleet/' + MAPS[language][5])
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    sys.exit(main())
