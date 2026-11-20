#!/usr/bin/env python3
"""Make a shareable, offline weekly card from the board's existing records."""
import argparse
from datetime import timedelta
from html import escape
import importlib.util
from pathlib import Path
import re
import sys
from urllib.parse import unquote


def sibling(name):
    spec = importlib.util.spec_from_file_location('_weekly_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    bytecode = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = bytecode
    return module


board = sibling('fleet_board')
chart = sibling('fleet_chart')
OUTPUTS = {'zh': '周报卡.html', 'en': 'weekly.html'}
MISSING_CATEGORY = {'zh': '审核报告里没有这个类别，请核对类别名。',
                    'en': 'No review report lists this category. Check the category name.'}


def project_name(project, card):
    name = next((line[2:].strip() for line in card.splitlines() if line.startswith('# ')), '')
    name = re.sub(r'^(?:AI\s*舰队项目卡|AI Fleet project card|Project card)\s*[:：—-]?\s*', '', name, flags=re.I)
    return name or project.name


def clean(value, project, language):
    """Hide machine paths as on the board; XML escaping happens at rendering."""
    value = str(value)
    hidden = board.LABELS[language]['relative']
    for path in (str(project.absolute()), str(project.absolute()).replace('\\', '/')):
        value = value.replace(path, hidden)
    value = re.sub(r"(?<![\w])(?:[A-Za-z]:[\\/]|\\\\)[^\s`<>\"'|；，。)]+", hidden, value)
    return re.sub(r"(?<![\w:/<])/(?:[^/\s`<>\"'|；，。)]+/)*[^/\s`<>\"'|；，。)]+", hidden, value)


def model_count(rows):
    models = set()
    for row in rows:
        main = re.split(r'[；;]', row['Assigned'], maxsplit=1)[0].strip()
        if not main or re.search(r'〔待定|^(?:待定|待确认|Unknown|TBD|Not assigned)$', main, re.I):
            return None
        alias = re.match(r'^(?:模型|Model)\s+([A-Za-z0-9]+)\s*[:：]', main, re.I)
        models.add(('alias:' + alias[1] if alias else main).casefold())
    return len(models) if models else None


def observed_text(text):
    """Exclude quoted records and fenced examples from factual fields."""
    lines, fenced = [], False
    for line in text.splitlines():
        if re.match(r'^\s*(```|~~~)', line):
            fenced = not fenced
            lines.append('')
        else:
            lines.append('' if fenced or line.lstrip().startswith('>') else line)
    return re.sub(r'<!--[\s\S]*?-->', '', '\n'.join(lines))


RESULT_COLUMNS = {'结果', '审核结果', 'result', 'review result', 'status'}


def tables_with_column(text, names):
    """Yield Markdown tables with one matching column, preserving escaped pipes."""
    lines = text.splitlines()
    for index, line in enumerate(lines[:-1]):
        if not line.strip().startswith('|'):
            continue
        header = chart.cells(line)
        columns = [i for i, value in enumerate(header) if value.casefold() in names]
        separator = chart.cells(lines[index + 1])
        if len(columns) != 1 or len(separator) != len(header) or not all(re.fullmatch(r':?-{3,}:?', c) for c in separator):
            continue
        rows = []
        for row_line in lines[index + 2:]:
            if not row_line.strip().startswith('|'):
                break
            rows.append(chart.cells(row_line))
        if rows:
            yield header, columns[0], rows


def check_failed(value):
    """True for a required change, False for a pass, None for an unrecognized result."""
    result = value.strip('* ')
    if re.match(r'^(?:不通过|未通过|必改|必须修改|Fail(?:ed)?\b|Reject(?:ed)?\b|Changes required\b|Required changes\b)', result, re.I):
        return True
    if result.casefold() in ('通过', 'pass', 'passed'):
        return False
    return None


def issue_count(text):
    """Required changes in a rejected review; suggestions never count."""
    text = observed_text(text)
    conclusion = board.review_result(text)
    if not conclusion:
        return None
    if board.outcome(conclusion) != 'returned':
        return 0
    table_counts = []
    for header, result_column, rows in tables_with_column(text, RESULT_COLUMNS):
        count = 0
        for row in rows:
            if len(row) != len(header):
                return None
            if check_failed(row[result_column]) is True:
                count += 1
        table_counts.append(count)
    if table_counts:
        return sum(table_counts)

    headings = re.findall(r'^#{1,6}\s+(.+?)\s*#*$', text, re.M)
    findings, fixes = [], []
    for heading in headings:
        if re.match(r'^(?:问题(?:清单|列表|与建议)?|错误(?:清单|列表)?|发现的问题|审核问题|待修问题|'
                    r'Issues?|Problems?|Findings?|Errors?|Review findings)(?:\s*[:：].*|\s*\([^)]*\))?$', heading, re.I):
            findings.append(board.section(text, (heading,)))
        elif re.match(r'^(?:必修项(?:与复审条件)?|Required fixes|Required changes)$', heading, re.I):
            fixes.append(board.section(text, (heading,)))
    def count_list(body, required):
        if re.fullmatch(r'(?:无(?:必修项|必改问题)?|没有|暂无|None|No required fixes|No issues|No findings)[.。 ]*', body.strip(), re.I):
            return 0
        items = []
        for line in body.splitlines():
            match = re.match(r'^(\s*)(?:[-*+]\s+|\d+[.)]\s+)(.+)', line)
            if match:
                item = re.sub(r'^\[[ xX]\]\s*', '', match[2].strip())
                items.append((len(match[1].expandtabs(4)), item))
        if items:
            indent = min(item[0] for item in items)
            roots = [item[1] for item in items if item[0] == indent]
            count = 0
            for item in roots:
                if re.match(r'^(?:无(?:必修项|待修问题|问题|错误)?|None|No (?:required fixes|issues|findings))[.。 ]*$', item, re.I):
                    continue
                if re.search(r'不必改|非必改|无需(?:修改|更改)|不需(?:修改|更改)|\bnot required\b|\bno (?:change|fix) (?:is )?required\b', item, re.I):
                    continue
                if re.search(r'建议|可选|非阻断|\b(?:optional|suggestion|recommended?|non[- ]blocking|nice to have)\b', item, re.I) and not re.search(r'必须|必改|\bmust\b|\brequired\b', item, re.I):
                    continue
                if not required and not re.search(r'必须|必改|必修|\bmust\b|\brequired\b', item, re.I):
                    return None
                count += 1
            return count
        return None

    # Required-fixes lists define the blocking scope. A generic findings list
    # needs explicit mandatory wording on each included item.
    bodies = fixes or findings
    if bodies:
        counts = [count_list(body, bool(fixes)) for body in bodies]
        if len(counts) == 1:
            return counts[0]
        positive = [number for number in counts if number]
        if len(positive) == 1 and all(number is not None for number in counts):
            return positive[0]
        return 0 if all(number == 0 for number in counts) else None
    return None


def human_maker(value, roster):
    if not value or '〔待定' in value:
        return None
    humans = {'人', 'human', '用户', 'user', '使用者', '人类'}
    humans.update(row['Role'].casefold() for row in roster if row['Assigned'].strip().casefold() in humans)
    # Parenthesized scopes, as in Human (access); Manager (implementation),
    # do not change who made that decision. One mixed entry still counts once.
    value = re.sub(r'\([^)]*\)|（[^）]*）', '', value)
    names = re.split(r'[；;、,/&+]|\band\b|和|与', value, flags=re.I)
    if any(name.strip(' \t.*。:：').casefold() in humans for name in names):
        return True
    if re.search(r'待定|待确认|未知|\b(?:unknown|tbd|not recorded|unspecified)\b', value, re.I):
        return None
    return False


def decision_entries(text):
    parts = re.split(r'(?m)^##\s+(.+?)\s*$', observed_text(text))
    return zip(parts[1::2], parts[2::2])


def decision_records(text, roster):
    result = []
    for heading, body in decision_entries(text):
        maker = re.search(r'(?im)^[ \t]*[-*]?[ \t]*(?:谁定|Decision maker)[ \t]*[:：][ \t]*([^\r\n]*)$', body)
        if '〔待定' in heading and not re.search(r'\d{4}-\d{2}-\d{2}', heading):
            continue
        # A numbered/date-bearing entry with a missing maker is incomplete,
        # rather than an empty log or an AI decision.
        if not maker and not re.search(r'\d{4}-\d{2}-\d{2}|\bD\d+\b', heading, re.I):
            continue
        result.append(dict(date=board.written_date('## ' + heading), human=human_maker(maker[1], roster) if maker else None))
    return result


def record_values(text, names):
    pattern = r'^[ \t]*[-*]?[ \t]*(?:' + names + r')[ \t]*[:：]([^\n]*)$'
    return {value.strip() for value in re.findall(pattern, text, re.I | re.M)}


def single_date(values):
    if len(values) == 1 and '' not in values:
        try:
            return board.as_today(next(iter(values)))
        except ValueError:
            pass
    return None


def clean_category(value):
    category = value.strip()
    if len(category) >= 4 and category[:2] in ('**', '__') and category.endswith(category[:2]):
        return category[2:-2]
    return category


def trial_rules(decisions, end):
    fields_by_id = {}
    for heading, body in decision_entries(decisions):
        ids = set(re.findall(r'\bD[0-9]+\b', heading))
        if len(ids) != 1 or '〔待定' in heading:
            continue
        identifier, = ids
        categories = record_values(body, '问题类别|Issue category')
        starts = record_values(body, '试行起日|Trial start')
        if not categories and not starts and not record_values(body, '试行规矩|Trial rule'):
            continue
        all_categories, all_starts = fields_by_id.setdefault(identifier, (set(), set()))
        for value in categories:
            category = clean_category(value)
            if category and '〔待定' not in category:
                all_categories.add(category)
        all_starts.update(value for value in starts if value and '〔待定' not in value)

    rules, conflicts, missing = [], [], []
    for identifier in sorted(fields_by_id, key=board.natural_key):
        categories, starts = fields_by_id[identifier]
        if not categories:
            missing.append((identifier, 'category'))
        if not starts:
            missing.append((identifier, 'start'))
        if len(categories) > 1 or len(starts) > 1:
            conflicts.append(identifier)
            continue
        start = single_date(starts)
        if categories and start and start <= end:
            category, = categories
            rules.append(dict(id=identifier, category=category, start=start))
    rules.sort(key=lambda rule: (-rule['start'].toordinal(), board.natural_key(rule['id'])))
    return rules, conflicts, missing


def category_checks(text):
    """Map every named category to its check result, or None if it was only listed."""
    checks = {}
    for header, category_column, rows in tables_with_column(text, {'问题类别', 'issue category'}):
        results = [i for i, name in enumerate(header) if name.casefold() in RESULT_COLUMNS]
        countable = len(results) == 1 and all(len(row) == len(header) for row in rows)
        for row in rows:
            if len(row) != len(header):
                continue
            category = clean_category(row[category_column])
            if category:
                checks.setdefault(category, None)
                failed = check_failed(row[results[0]]) if countable else None
                if failed is not None and checks[category] is not True:
                    checks[category] = failed
    return checks


def trial_counts(decisions, tasks, report_texts, end):
    rules, conflicts, missing = trial_rules(decisions, end)
    if not rules:
        return rules, conflicts, missing
    # The board groups numbered task versions. Unnumbered copies of a brief
    # that refer to the same reviewed delivery also share a single sample.
    delivery_groups, report_deliveries = {}, {}
    for task in tasks:
        for report in task['reports']:
            delivery_groups.setdefault(report['delivery'], set()).add(task['group'])
            report_deliveries.setdefault(report['file'], set()).add(report['delivery'])

    owners = {}
    for delivery, groups in delivery_groups.items():
        numbered = {group for group in groups if not group.startswith('file:')}
        if len(numbered) <= 1:
            owners[delivery] = min(numbered or groups)

    history, seen_categories = {}, set()
    for file, content in report_texts.items():
        text = observed_text(content)
        checks = category_checks(text)
        seen_categories.update(checks)
        groups = {owners.get(delivery) for delivery in report_deliveries.get(file, ())}
        if None in groups or len(groups) != 1:
            continue  # A combined review does not say which task each row checks.
        group, = groups
        # The old metrics can fall back to delivery/log dates or mtime. The
        # trial comparison needs the reviewer's own date to pick the right side.
        day = single_date(record_values(text, '审核日期|日期|Review date|Date'))
        if not day or day > end or not board.review_result(text):
            continue
        for category, failed in checks.items():
            if failed is not None:
                history.setdefault(category, []).append((day, group, failed))

    for rule in rules:
        # Count distinct applicable reviewed tasks on each side across all
        # recorded history. Any failed check/round counts once on that side.
        # A task checked on both sides is one sample in each period.
        before, after = {}, {}
        for day, group, failed in history.get(rule['category'], ()):
            period = before if day < rule['start'] else after
            period[group] = failed or period.get(group, False)
        rule['before'] = (sum(before.values()), len(before))
        rule['after'] = (sum(after.values()), len(after))
        rule['category_seen'] = rule['category'] in seen_categories
    return rules, conflicts, missing


def first_review_hints(project, report_files):
    """Accept explicit first-review links, never infer a round from v1 names."""
    hints, sources = set(), []
    known = {'fleet/' + name: name for name in report_files}
    for name in ('README.md', 'README.zh-CN.md'):
        text = observed_text(board.read(project / name, project))
        text = re.sub(r'(`+).*?\1', '', text)
        found = set()
        for label, target in re.findall(r'(?<![!\\])\[([^\]\n]+)\]\(([^\s)]+)\)', text):
            if not re.fullmatch(r'第一轮审核|首次审核|第一次审核|first review|initial review', label.strip(), re.I):
                continue
            target = unquote(target).split('#', 1)[0]
            if target.startswith('./'):
                target = target[2:]
            if target in known:
                found.add(known[target])
        if found:
            sources.append(name)
            hints.update(found)
    return hints, sources


def collect(project, lang=None, today=None):
    project = Path(project)
    language = board.project_language(project, lang)
    end = board.as_today(today)
    start = end - timedelta(days=6)
    fleet = project / 'fleet'
    report_texts = {}
    tasks = board.task_records(project, language, review_reports=report_texts)
    _, done, _ = board.task_overview(tasks, end)
    # Copied, unnumbered briefs may point at the very same reviewed delivery.
    # Preserve the board's per-task/version rules, then deduplicate that evidence.
    unique_done = {}
    for task, report in done:
        unique_done.setdefault((report['file'], report['delivery']), []).append((task, report))
    all_reports = {report['file']: report for task in tasks for report in task['reports']}
    hints, hint_sources = first_review_hints(project, all_reports)
    firsts = []
    for duplicates in unique_done.values():
        rates = set()
        for task, _ in duplicates:
            reports_for_task = {report['file']: report for member in tasks if member['group'] == task['group']
                                for report in member['reports'] if report['date'] and report['date'] <= end}
            declared = [report for report in reports_for_task.values() if report['first'] or report['file'] in hints]
            if len(declared) == 1 and not any(report['date'] < declared[0]['date'] for report in reports_for_task.values()):
                rates.add(100 if declared[0]['outcome'] == 'passed' else 0)
            else:
                rates.add(None)
        firsts.append(rates.pop() if len(rates) == 1 else None)
    done = [duplicates[0] for duplicates in unique_done.values()]
    ratio = round(sum(firsts) / len(firsts)) if firsts and all(rate is not None for rate in firsts) else None
    # The same report can be attached to several briefs/versions. Count it once.
    reports = {}
    for task in tasks:
        for report in task['reports']:
            if report['date'] and start <= report['date'] <= end:
                reports.setdefault(report['file'], report)
    issue_values = [issue_count(report_texts[path]) for path in reports]
    issues = sum(issue_values) if issue_values and all(v is not None for v in issue_values) else None
    rows, roster_path = [], None
    for language_choice in (language, 'en' if language == 'zh' else 'zh'):
        candidate = fleet / board.MAPS[language_choice][0]
        content = board.read(candidate, fleet)
        if content:
            try:
                rows = board.roster_rows(content, language)
                roster_path = candidate.name
            except ValueError:
                continue
            break
    card = board.read(project / 'AGENTS.md', project)
    waiting, _ = board.waiting_partition(card, end)
    has_section = bool(re.search(r'^##\s+(?:等我定|Decisions needed)\s*$', observed_text(card), re.M | re.I))
    pending, undated_count = 0, 0
    for item in waiting:
        match = re.match(r'^[\[（(]?(\d{4}-\d{2}-\d{2})', item['raw'])
        if not match or board.written_date(match[1]) is None:
            undated_count += 1
        elif item['days'] is not None and 0 <= item['days'] <= 6:
            pending += 1
    # Keep confirmed contributions even when incomplete records make the exact
    # total unknown. Do not reinterpret the existing None/zero semantics.
    questions_at_least = pending
    undated = undated_count > 0
    if undated:
        pending = None
    decided, incomplete_count, decision_source = 0, 0, None
    trials, trial_conflicts = [], []
    trial_missing = []
    for language_choice in (language, 'en' if language == 'zh' else 'zh'):
        candidate = fleet / board.MAPS[language_choice][3]
        content = board.read(candidate, fleet)
        try:
            candidate.resolve().relative_to(fleet.resolve())
            readable_empty = candidate.is_file() and candidate.stat().st_size == 0
        except (OSError, ValueError, RuntimeError):
            readable_empty = False
        if not content and not readable_empty:
            continue
        decision_source = candidate.name
        trials, trial_conflicts, trial_missing = trial_counts(content, tasks, report_texts, end)
        for entry in decision_records(content, rows):
            if entry['date'] and not start <= entry['date'] <= end:
                continue
            if entry['human'] is False:
                continue
            if entry['date'] is None or entry['human'] is None:
                incomplete_count += 1
            else:
                decided += 1
        break
    questions_at_least += decided
    incomplete = incomplete_count > 0
    if incomplete:
        decided = None
    questions_available = bool(decision_source or has_section)
    questions = decided + pending if questions_available and decided is not None and pending is not None else None
    if not questions_available:
        decided = pending = None
        questions_at_least = 0
    return dict(language=language, start=start, end=end, project=clean(project_name(project, card), project, language),
                completed=len(done) or None, first_pass=ratio, issues=issues, questions=questions,
                questions_at_least=questions_at_least, questions_excluded=undated_count + incomplete_count,
                decided=decided, pending=pending, questions_available=questions_available,
                decision_source=decision_source, incomplete_decisions=incomplete, first_sources=hint_sources,
                incomplete_decision_count=incomplete_count, undated_question_count=undated_count,
                models=model_count(rows), roster=roster_path, reports=reports, trials=trials, trial_conflicts=trial_conflicts,
                trial_missing=trial_missing,
                file_time=any(report['fallback'] for task in tasks for report in task['reports']),
                completed_files=[report['file'] for _, report in done],
                issue_unknown=sum(value is None for value in issue_values), undated_questions=undated,
                brief_dirs=sorted({Path(task['file']).parts[0] for task in tasks}),
                review_dirs=sorted({Path(report['file']).parts[0] for task in tasks for report in task['reports']}),
                waiting_heading=next((heading for heading in ('等我定', 'Decisions needed') if re.search(
                    r'^##\s+' + re.escape(heading) + r'\s*$', card, re.M | re.I)), board.MAPS[language][4]))


def trial_section(out, card, project, data, y):
    """Draw into the shared SVG. Its viewBox grows by the measured row heights."""
    language = data['language']
    zh = language == 'zh'
    title = '试行的规矩' if zh else 'Rules on trial'
    trials = data['trials']
    top = y
    rows = [card.svg_text(title, 104, y + 48, size=29, weight=600)]
    y += 96
    if trials:
        legend = '复发单数 / 适用单数' if zh else 'Tasks with a recurrence / applicable tasks'
        rows.append(card.svg_text(legend, 104, y, size=25, fill='#686a72'))
        for trial in trials[:3]:
            y += 16
            start = trial['start'].isoformat()
            since = start + ' 起' if zh else 'from ' + start
            heading = ' · '.join((clean(trial['id'], project, language),
                                  clean(trial['category'], project, language), since))
            for line in card.text_lines(heading, 872, size=27):
                y += 44
                rows.append(card.svg_text(line, 104, y, size=27, weight=600))
            if not trial['category_seen']:
                for line in card.text_lines(MISSING_CATEGORY[language], 850, size=26):
                    y += 44
                    rows.append(card.svg_text(line, 126, y, size=26, fill='#4b4e57'))
                continue
            for key, label, empty in (
                    ('before', '改前' if zh else 'Before', '没有改前记录' if zh else 'No pre-trial records'),
                    ('after', '改后' if zh else 'After', '还没有样本' if zh else 'No samples yet')):
                repeated, applicable = trial[key]
                count = f'{repeated}/{applicable}' if applicable else empty
                y += 44
                rows.append(card.svg_text(f'{label}  {count}', 126, y, size=26, fill='#4b4e57'))
        more = len(trials) - 3
        if more > 0:
            summary = f'另有 {more} 条' if zh else f'{more} more'
            missing = sum(not rule['category_seen'] for rule in trials[3:])
            if missing:
                summary += (f'，其中 {missing} 条的类别没有出现在审核报告里，请核对类别名。' if zh else
                            f'. For {missing} of these, no review report lists the category. Check the category names.')
            for line in card.text_lines(summary, 872, size=25):
                y += 42
                rows.append(card.svg_text(line, 104, y, size=25, fill='#686a72'))
    else:
        empty = '还没有试行记录' if zh else 'No trial rules recorded'
        if data['trial_conflicts']:
            empty = '试行记录有冲突，编号见卡下说明。' if zh else 'Conflicting trial records. See the IDs below the card.'
        elif data['trial_missing']:
            empty = '试行记录需要补全，编号见卡下说明。' if zh else 'Incomplete trial records. See the IDs below the card.'
        rows.append(card.svg_text(empty, 104, y, size=26, fill='#686a72'))
    height = y - top + 32
    out.append('<g id="trial-rules"><rect x="64" y="{}" width="952" height="{}" rx="24" fill="#fff"/>'.format(top, height))
    out.extend(rows)
    out.append('</g>')
    return top + height + 20


def render(project, lang=None, today=None):
    project = Path(project).resolve()
    data = collect(project, lang, today)
    card = sibling('fleet_card')
    language = data['language']
    zh = language == 'zh'
    title = '舰队周报' if zh else 'Fleet weekly report'
    title_labels = ('做完几单', '一次过审的占几成', '审核抓到几处错', '问了你几次') if zh else (
        'Tasks completed', 'First-pass rate', 'Issues caught in review', 'Times you were asked')
    brief_dirs = data['brief_dirs'] or [board.MAPS[language][1]]
    review_dirs = data['review_dirs'] or [board.MAPS[language][2]]
    brief_source = ' + '.join('fleet/' + name + '/' for name in brief_dirs)
    review_source = ' + '.join('fleet/' + name + '/' for name in review_dirs)
    folder = brief_source + ' + ' + review_source
    if zh:
        sources = [folder + '。成品存在且最新审核在本周通过的任务，每单计一次。说明首行写明未完成或卡住的任务除外。',
                   folder + '。本周完成的单中，首审明确通过的单数 ÷ 完成单数。',
                   review_source + '：只数未通过审核的必改问题；优先结果表不通过行，否则数必修项，排除建议，每份报告只计一次。',
                   ('fleet/' + data['decision_source'] if data['decision_source'] else '决定记录（未找到）') +
                   '：本周“谁定”明确含人的条目；加 AGENTS.md「' + data['waiting_heading'] + '」本周新记、仍在等的条目。']
    else:
        sources = [folder + '. Count each task once if its deliverable exists and its latest review passed this week. Exclude tasks whose notes report incomplete or blocked work on the first line.',
                   folder + '. Of the tasks counted as complete this week, the percentage that explicitly passed on the first review.',
                   'Review reports in ' + review_source + ': required changes in rejected reviews only; use failed result rows, otherwise mandatory items; exclude suggestions and count each report once.',
                   ('fleet/' + data['decision_source'] if data['decision_source'] else 'Decision log (not found)') +
                   ': entries explicitly decided by a human this week, plus new requests still pending in AGENTS.md “' + data['waiting_heading'] + '”.']
    if data['first_sources']:
        sources[1] += (' 显式首审链接：' if zh else ' Explicit first-review links: ') + ', '.join(data['first_sources'])
    sources[1] += (' 首审声明冲突或缺失时留空，不凭曾退回或版本名推断首审。' if zh else
                   ' Conflicting or missing first-review declarations stay unknown; prior rejection or a version name alone is not evidence of the first round.')
    if data['file_time']:
        sources[0] += ' 无文内日期时按交付文件时间。' if zh else ' Undated records use delivery file time.'
        sources[2] += ' 无文内日期时按交付文件时间。' if zh else ' Undated records use delivery file time.'
    if data['undated_question_count']:
        sources[3] += (' {} 条仍在等的记录缺有效日期，未计入。'.format(data['undated_question_count']) if zh else
                       ' {} pending request{} excluded for a missing or invalid date.'.format(
                           data['undated_question_count'], 's' if data['undated_question_count'] != 1 else ''))
    if data['issue_unknown']:
        sources[2] += ' 有退回报告没有可数的必改问题清单。' if zh else ' Some rejected reports lack countable required changes.'
    if data['incomplete_decision_count']:
        sources[3] += (' {} 条决定缺有效日期或“谁定”不明确，未计入。'.format(data['incomplete_decision_count']) if zh else
                       ' {} decision{} excluded for a missing or invalid date or unclear decision maker.'.format(
                           data['incomplete_decision_count'], 's' if data['incomplete_decision_count'] != 1 else ''))
    if data['questions_excluded']:
        sources[3] += (' 共 {} 条不完整记录未计入；'.format(data['questions_excluded']) if zh else
                       ' {} incomplete record{} excluded in total; '.format(
                           data['questions_excluded'], 's' if data['questions_excluded'] != 1 else ''))
        if data['questions_at_least']:
            sources[3] += ('卡上显示 ≥{}，表示已确认的次数下限，总数仍未知。'.format(data['questions_at_least']) if zh else
                           'the card shows ≥{} as the confirmed lower bound; the total remains unknown.'.format(data['questions_at_least']))
        else:
            sources[3] += ('本周尚无可确认计入的记录，卡上显示“—”，总数未知。' if zh else
                           'no countable records are confirmed for this week, so the card shows “—”; the total is unknown.')
    unknown_questions_note = ('还没有记录' if zh else 'No records yet')
    if data['questions_available'] and data['questions'] is None:
        if zh:
            unknown_questions_note = ('至少这么多；{} 条缺有效日期或谁定，没算进来' if data['questions_at_least'] else
                                      '{} 条缺有效日期或谁定，没算进来，总数不知道').format(data['questions_excluded'])
        else:
            unknown_questions_note = ('At least this many; {} left out: no valid date or unclear decision maker' if data['questions_at_least'] else
                                      'Total unknown; {} left out: no valid date or unclear decision maker').format(data['questions_excluded'])
    if zh:
        notes = ['这周审核通过的单' if data['completed'] is not None else '这周还没有审核通过的单',
                 '第一次审核就通过的，占审核通过单的比例' if data['first_pass'] is not None else
                 ('还缺第一次审核的记录，暂算不了比例' if data['completed'] else '还没有审核通过的单，暂算不了比例'),
                 '这周审核退回时列出的必改问题条数' if data['issues'] is not None else
                 ('退回记录没写清哪些必须改，暂算不全' if data['reports'] else '这周还没有审核记录'),
                 ('这周没问你' if data['questions'] == 0 else '你定了 {} 件，还有 {} 件在等你'.format(data['decided'], data['pending']))
                 if data['questions'] is not None else unknown_questions_note]
    else:
        notes = ['Tasks that passed review this week' if data['completed'] is not None else 'No tasks passed review this week',
                 'First-review passes as a share of all tasks that passed review' if data['first_pass'] is not None else
                 ('The first review is not recorded, so the rate is unknown' if data['completed'] else 'No passed tasks yet, so there is no rate to show'),
                 'Required changes listed in rejected reviews this week' if data['issues'] is not None else
                 ('Rejected reviews do not clearly identify required changes' if data['reports'] else 'No review records for this week'),
                 ('No questions for you this week' if data['questions'] == 0 else 'You decided {}; {} still waiting for you'.format(data['decided'], data['pending']))
                 if data['questions'] is not None else unknown_questions_note]
    asked = str(data['questions']) if data['questions'] is not None else (
        '≥{}'.format(data['questions_at_least']) if data['questions_at_least'] else '—')
    values = [str(data['completed']) if data['completed'] is not None else '—',
              str(data['first_pass']) + '%' if data['first_pass'] is not None else '—',
              str(data['issues']) if data['issues'] is not None else '—', asked]
    # Native SVG text/geometry is both the screen card and the PNG source.
    # Width 1080 keeps 22px notes readable on a phone after scaling.
    out = ['<rect width="1080" height="100%" fill="#f7f8fa"/>',
           '<rect x="64" y="64" width="52" height="7" rx="3" fill="#8a4ed1"/>',
           card.svg_text(title, 64, 132, size=46, weight=700, fill='#3b2673')]
    y = 197
    project_lines = card.text_lines(data['project'], 952, size=34)
    out.append(card.wrapped_text(data['project'], 64, y, 952, size=34, line_height=44, weight=600))
    y += len(project_lines) * 44 + 8
    out.append(card.svg_text('{} — {}'.format(data['start'].isoformat(), data['end'].isoformat()), 64, y, size=26, fill='#686a72'))
    y += 44
    models = ('舰队里 {} 家模型' if zh else '{} models in the fleet').format(data['models']) if data['models'] is not None else (
        '模型数：—' if zh else 'Models: —')
    out.append(card.svg_text(models, 64, y, size=26, fill='#3b2673', weight=600))
    y += 42
    for key, label, value, note in zip(('completed', 'first-pass', 'issues', 'questions'), title_labels, values, notes):
        note_lines = card.text_lines(note, 872, size=26)
        height = 182 + 32 * (len(note_lines) - 1)
        out.append('<g id="metric-{}"><rect x="64" y="{}" width="952" height="{}" rx="24" fill="#fff"/>'.format(key, y, height))
        out.append(card.svg_text(label, 104, y + 48, size=29, fill='#3b2673', weight=600))
        out.append(card.svg_text(value, 104, y + 113, size=58, fill='#3b2673', weight=700))
        out.append(card.wrapped_text(note, 104, y + 153, 872, size=26, line_height=32, fill='#686a72'))
        out.append('</g>')
        y += height + 20
    y = trial_section(out, card, project, data, y)
    footer = '按现有记录生成 · 文件变了，重新生成就更新' if zh else 'Built from existing records · Run again to refresh'
    out.append(card.svg_text(footer, 64, y + 22, size=23, fill='#686a72'))
    height = max(1350, y + 66)
    svg = '<svg xmlns="http://www.w3.org/2000/svg" id="share-card" width="1080" height="{}" viewBox="0 0 1080 {}" role="img" aria-label="{}" font-family="Noto Sans SC, Source Han Sans SC, Microsoft YaHei, Segoe UI, sans-serif">{}</svg>'.format(
        height, height, title, '\n'.join(out))
    trial_note = ('按审核报告写明的日期累计。试行日前算改前，从试行日到本卡截止日算改后。报告须关联任务并写明审核结论。'
                  '每侧按单去重，结果表中同类项有明确通过或不通过，就计一单适用。其中任一轮有同类项不通过，就计一单复发。'
                  '如果前后任务种类不同，或后来的任务更简单，复发少了也未必是规矩起了作用。换一批同类任务，再看复发是不是还少。'
                  if zh else
                  'Use the dates written in task-linked reports with a review conclusion. Before covers all earlier reviews. '
                  "After runs from the trial start through this card's end date, inclusive. On each side count a task once "
                  'if a result row explicitly passes or fails the category. Count it as a recurrence if any such row fails in any round. '
                  'If the kinds of tasks changed or later tasks were easier, fewer repeat issues alone do not show that the rule helped. '
                  'Check whether the issue remains less common in another batch of comparable tasks.')
    title_labels += ('试行的规矩' if zh else 'Rules on trial',)
    sources.append(trial_note)
    notes_html = ['<strong>{}</strong> {}'.format(escape(label), escape(source))
                  for label, source in zip(title_labels, sources)]
    diagnostics = [f"{rule['id']} ({clean(rule['category'], project, language)}) — {MISSING_CATEGORY[language]}"
                   for rule in data['trials'] if not rule['category_seen']]
    conflict_note = '这条规矩的记录有冲突，没算进来。' if zh else 'This rule has conflicting records and was excluded.'
    diagnostics.extend(f'{identifier} — {conflict_note}' for identifier in data['trial_conflicts'])
    missing_notes = {
        'category': '这条规矩缺问题类别。' if zh else 'This rule is missing the issue category.',
        'start': '这条规矩缺试行起日。' if zh else 'This rule is missing the trial start date.',
    }
    diagnostics.extend(f'{identifier} — {missing_notes[field]}' for identifier, field in data['trial_missing'])
    if diagnostics:
        notes_html[-1] += '<ul>' + ''.join(f'<li>{escape(note)}</li>' for note in diagnostics) + '</ul>'
    details = '<section id="calculation-notes" style="font-size:14px;line-height:1.6;overflow-wrap:anywhere"><h2>{}</h2><ul>{}</ul></section>'.format(
        '这些数怎么算' if zh else 'How these numbers are calculated',
        ''.join(f'<li>{note}</li>' for note in notes_html))
    folder = project.name or ('项目' if zh else 'Project')
    filename = f"fleet-weekly-{folder}-{language}-{data['end'].isoformat()}.png"
    return card.document(svg, language, title, filename, details_html=details)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Generate an offline weekly card. / 生成离线周报卡。')
    parser.add_argument('--project', type=Path, default=Path('.'))
    parser.add_argument('--lang', choices=('zh', 'en'))
    parser.add_argument('--today', help='Window end date, YYYY-MM-DD / 七天窗口的最后日期')
    args = parser.parse_args(argv)
    language = board.project_language(args.project, args.lang)
    try:
        today = board.as_today(args.today)
    except (TypeError, ValueError):
        parser.error('--today requires YYYY-MM-DD')
    output = args.project / 'fleet' / OUTPUTS[language]
    try:
        page = render(args.project, language, today)
        output.resolve().relative_to(args.project.resolve())
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(page)
    except (OSError, UnicodeError, ValueError, RuntimeError):
        print('ERROR：周报卡写入失败，请核对项目目录。' if language == 'zh' else
              'ERROR: Could not write weekly card; check the project directory.', file=sys.stderr)
        return 2
    print('fleet/' + OUTPUTS[language])
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    sys.exit(main())
