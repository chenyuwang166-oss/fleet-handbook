from pathlib import Path
import ast
import re
import shutil
from temp_support import temporary_directory
import unittest

ROOT = Path(__file__).resolve().parents[1]
NAMES = {'fleet-setup', 'fleet-taskbook', 'fleet-dispatch', 'fleet-memory', 'fleet-precheck', 'fleet-chart', 'fleet-values', 'fleet-rounds', 'fleet-issues'}


class SkillStructureTests(unittest.TestCase):
    def test_skill_entrypoints(self):
        folders = {p.parent.name for p in (ROOT / 'skills').glob('*/SKILL.md')}
        self.assertEqual(folders, NAMES)
        for name in sorted(NAMES):
            for entry in ('SKILL.md', 'SKILL.zh.md'):
                with self.subTest(name=name, entry=entry):
                    text = (ROOT / 'skills' / name / entry).read_text(encoding='utf-8')
                    front = re.match(r'\A---\n(.*?)\n---\n', text, re.S)
                    self.assertIsNotNone(front)
                    fields = dict(re.findall(r'^([a-z-]+):\s*(.+)$', front[1], re.M))
                    self.assertEqual(fields.get('name'), name)
                    self.assertTrue(fields.get('description', '').strip())

    def test_project_card_and_import(self):
        templates = ROOT / 'skills/fleet-setup/templates/zh'
        self.assertEqual((templates / 'CLAUDE.md').read_text(encoding='utf-8'), '@AGENTS.md\n')
        card = (templates / 'AGENTS.md').read_text(encoding='utf-8')
        first = card.splitlines()[0]
        for action in ('重启', '换会话', '上下文压缩后', '先读项目卡', '本岗位或本任务', '最新交接', '和实际状态核对', '再动手', '收工或上下文快满', '先写交接'):
            self.assertIn(action, first)

    def test_templates_deploy_to_project_root(self):
        templates = ROOT / 'skills/fleet-setup/templates/zh'
        with temporary_directory() as directory:
            project = Path(directory)
            fleet = project / 'fleet'
            fleet.mkdir()
            for template in templates.glob('*.md'):
                destination = project if template.name in ('AGENTS.md', 'CLAUDE.md') else fleet
                shutil.copyfile(template, destination / template.name)
            for name in ('岗位卡', '任务书', '交付'):
                (fleet / name).mkdir()
            card = (project / 'AGENTS.md').read_text(encoding='utf-8')
            targets = re.findall(r'`(fleet/[^`]+)`', card)
            self.assertGreater(len(targets), 5)
            self.assertIn('fleet/机会.md', targets)
            for target in targets:
                self.assertTrue((project / target).exists(), target)
            self.assertFalse((fleet / 'AGENTS.md').exists())
            self.assertFalse((fleet / 'CLAUDE.md').exists())
            self.assertTrue((fleet / '价值观.md').is_file())

    def test_brief_and_dispatch_agree_on_separate_delivery_notes(self):
        for lang, brief_name, skill_entry, heading, suffix in (
            ('zh', '任务书.md', 'SKILL.zh.md', '## 说明', '-说明.md'),
            ('en', 'task-brief.md', 'SKILL.md', '## Notes', '-notes.md'),
        ):
            brief = ROOT / 'skills/fleet-setup/templates' / lang / brief_name
            dispatch = ROOT / 'skills/fleet-dispatch' / skill_entry
            for path in (brief, dispatch):
                with self.subTest(path=path):
                    text = path.read_text(encoding='utf-8')
                    self.assertIn(heading, text)
                    self.assertIn(suffix, text)

    def test_agent_uses_an_installed_setup_file_and_checks_existing_files_and_constraints(self):
        guide = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
        for condition, choice, materials in (
            ('If you can read the project in this chat', 'read whichever of these two files is installed',
             'the files the human already has and the constraints to keep'),
            ('如果当前会话能读到项目', '读其中已装好的一份', '人手头已经有哪些文件，还有哪些限制要继续遵守'),
        ):
            with self.subTest(condition=condition):
                step = next(line for line in guide.splitlines() if condition in line)
                for term in (choice, '.claude/skills/fleet-setup/SKILL.md',
                             '.agents/skills/fleet-setup/SKILL.md', materials):
                    self.assertIn(term, step)

    def test_setup_and_agent_guides_ask_why_work_can_continue(self):
        agents = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
        for entry, wording in (
            ('SKILL.md', 'what can continue, why it can, and what must wait'),
            ('SKILL.zh.md', '哪些事能接着做、为什么能接着做、哪些事还得等'),
        ):
            with self.subTest(entry=entry):
                setup = (ROOT / 'skills/fleet-setup' / entry).read_text(encoding='utf-8')
                self.assertIn(wording, agents)
                self.assertIn(wording, setup)

    def test_setup_checks_reporting_lines_in_the_reply_before_handoff(self):
        for entry, chart, condition, correction in (
            ('SKILL.md', 'fleet/chart.md', 'If your reply, the chart and `fleet/members.md` differ',
             'rebuild the chart from the roster, then make your reply match those files'),
            ('SKILL.zh.md', 'fleet/组织图.md', '如果回复、`fleet/组织图.md` 和 `fleet/成员.md` 里写的汇报关系不一致',
             '先按名册重画组织图，再把回复改得跟这两份文件一致'),
        ):
            with self.subTest(entry=entry):
                guide = (ROOT / 'skills/fleet-setup' / entry).read_text(encoding='utf-8')
                paragraph = next((p for p in guide.split('\n\n') if condition in p), '')
                self.assertIn(chart, paragraph)
                self.assertIn(correction, paragraph.split(condition)[-1])

    def test_board_instructions_name_the_roster_section(self):
        for skill in ('fleet-chart', 'fleet-rounds'):
            for entry, board, title in (
                ('SKILL.md', 'fleet/board.html', 'Roster'),
                ('SKILL.zh.md', 'fleet/看板.html', '成员名册'),
            ):
                with self.subTest(skill=skill, entry=entry):
                    guide = (ROOT / 'skills' / skill / entry).read_text(encoding='utf-8')
                    self.assertTrue(any(board in line and title in line for line in guide.splitlines()))

    def test_board_and_weekly_guides_explain_the_inclusive_window(self):
        for entry, board, weekly, wording in (
            ('SKILL.md', 'fleet/board.html', 'fleet/weekly.html',
             '`--today YYYY-MM-DD` sets the window to the 7 days ending on that date.'),
            ('SKILL.zh.md', 'fleet/看板.html', 'fleet/周报卡.html',
             '用 `--today YYYY-MM-DD` 指定截止日，统计这一天和之前的 6 天。'),
        ):
            guide = (ROOT / 'skills/fleet-chart' / entry).read_text(encoding='utf-8')
            for output in (board, weekly):
                with self.subTest(entry=entry, output=output):
                    self.assertTrue(any(f'`{output}`' in line and wording in line
                                        for line in guide.splitlines()))

    def assert_line_contains(self, path, anchor, *phrases):
        lines = (ROOT / path).read_text(encoding='utf-8').splitlines()
        with self.subTest(path=path, anchor=anchor):
            line = next((line for line in lines if anchor in line), '')
            self.assertIn(anchor, line)
            for phrase in phrases:
                self.assertIn(phrase, line)

    def test_setup_waits_after_the_decision_question_and_the_full_first_brief(self):
        for entry, examples, chores, wait, full_brief, revise, approval in (
            ('SKILL.md', 'ask one open question from their project about a choice someone is waiting on, and leave that choice to them.',
             'Leave bug fixes, extra tests and documentation cleanup out of the examples, and don\'t dress one up as a question such as “Should we fix this bug?”',
             "Stop here and wait for the human's reply.",
             'Show the entire brief to the human and ask them to reply “Go ahead” or say what to change.',
             'repeat step 2, stopping again for their reply',
             'Assign the work only after the human replies “Go ahead” to the current brief.'),
            ('SKILL.zh.md', '要举例，就从项目里找一件有人在等结果的取舍，问人一个开放的问题，选哪个留给人定。',
             '别拿修 bug、补测试、整理文档当例子，也别把这类活改问成“要不要修这个 bug”来充数。', '问完就停下，等人回复。',
             '把整张任务书给人看，请人回“照做”或指出要改哪里。', '再按第 2 步把整张给人看，停下等人确认',
             '人对这一版任务书回了“照做”，才派活。'),
        ):
            with self.subTest(entry=entry):
                guide = (ROOT / 'skills/fleet-setup' / entry).read_text(encoding='utf-8')
                lines = [line for line in guide.splitlines() if line.strip()]
                start = next((i for i, line in enumerate(lines) if examples in line), None)
                self.assertIsNotNone(start, examples)
                decision, brief, dispatch = lines[start:start + 3]
                self.assertTrue(decision.startswith('1. '))
                self.assertIn(chores, decision)
                self.assertIn(wait, decision)
                self.assertTrue(brief.startswith('2. '))
                self.assertIn('fleet-taskbook', brief)
                self.assertIn(full_brief, brief)
                self.assertIn(wait, brief)
                self.assertTrue(dispatch.startswith('3. '))
                self.assertIn(revise, dispatch)
                self.assertIn(approval, dispatch)

    def test_agent_step_five_waits_for_both_human_replies(self):
        guide = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
        for wait, approval in (
            ("Stop here and wait for the human's reply.",
             'Assign the work only after the human replies “Go ahead” to the current brief.'),
            ('问完就停下，等人回复。', '人对这一版任务书回了“照做”，才派活。'),
        ):
            with self.subTest(wait=wait):
                step = next((line for line in guide.splitlines() if line.startswith('5. ') and wait in line), '')
                decision, tool, brief = step.partition('fleet-taskbook')
                self.assertEqual(tool, 'fleet-taskbook')
                self.assertIn(wait, decision)
                self.assertIn(wait, brief)
                self.assertIn(approval, brief)

    def test_dispatch_checks_approval_for_the_first_brief_and_reserved_steps(self):
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', 'Read root `AGENTS.md`',
            'Before dispatching the first brief', 'approved that specific step before assigning it',
            '“Go ahead” in this conversation', "the brief's “Human approval” line, which names who approved",
            'show the human the full brief', 'stop and wait for their reply',
            "This check covers only the first brief and any step a brief reserves for the human; routine assignments "
            "already authorized by the project's approval table proceed without it.")
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '先读项目根目录 `AGENTS.md`',
            '派第一单前', '派那一步前就确认人批了这一步', '这次对话里人回的“照做”',
            '任务书“人批准”一栏里记的批准人和日期', '把整张任务书给人看', '停下等人回复',
            '这道检查只管第一单和任务书写明由人拍板的步骤；审批流已经授权的例行派活不过这道检查，照常派。')

    def test_brief_template_records_human_approval(self):
        for template, field in (('skills/fleet-setup/templates/zh/任务书.md', '- 人批准：〔待定：'),
                                ('skills/fleet-setup/templates/en/task-brief.md', '- Human approval: 〔待定：')):
            with self.subTest(template=template):
                lines = (ROOT / template).read_text(encoding='utf-8').splitlines()
                level = next(i for i, line in enumerate(lines) if line.startswith(('- 推理档位：', '- Reasoning level:')))
                self.assertTrue(lines[level + 1].startswith(field))
        self.assert_line_contains('skills/fleet-setup/SKILL.zh.md', '人对这一版任务书回了“照做”，才派活。',
                                  '把谁、哪天批的写进任务书的“人批准”一栏。')
        self.assert_line_contains('skills/fleet-setup/SKILL.md', 'Assign the work only after the human replies',
                                  "Record who approved it and when in the brief's “Human approval” line.")

    def test_brief_awaiting_approval_is_not_started_even_by_the_project_manager(self):
        for template, field in (('skills/fleet-setup/templates/zh/任务书.md', '待人批的任务书不派活，也不自己动手做'),
                                ('skills/fleet-setup/templates/en/task-brief.md',
                                 "Don't assign or start work on a brief awaiting approval, including work you would do yourself")):
            with self.subTest(template=template):
                self.assertIn(field, (ROOT / template).read_text(encoding='utf-8'))
        self.assert_line_contains('skills/fleet-taskbook/SKILL.zh.md', '“人批准”一栏先写“待人批”',
                                  '停下等人回“照做”', '人回之前不派活，也不自己动手做', '要由项目经理自己写的单也一样',
                                  '写成品、派人做，都不算“可逆准备”。')
        self.assert_line_contains('skills/fleet-taskbook/SKILL.md', 'write “Awaiting approval” in the Human approval line',
                                  'stop until they reply “Go ahead”', "don't assign the work or start it yourself",
                                  'even when you are the only provider',
                                  "Writing the deliverable or assigning it doesn't count as reversible preparation.")
        self.assert_line_contains('skills/fleet-setup/SKILL.zh.md', '2. 人选好后', '人回之前不派活，也不自己动手做。')
        self.assert_line_contains('skills/fleet-setup/SKILL.md', '2. Once they choose',
                                  "Until they reply, don't assign the work or start it yourself.")

    def test_review_report_lists_each_claim_with_its_source_line(self):
        self.assert_line_contains('skills/fleet-setup/templates/zh/任务书.md', '审核人每单写一份报告',
                                  '在审核报告里逐条列出，每条写出处的文件和行')
        self.assert_line_contains('skills/fleet-setup/templates/en/task-brief.md', 'Write a separate review report',
                                  'list each claim in the review report with the file and line it came from')

    def test_setup_round_hands_back_no_task_brief(self):
        self.assert_line_contains('skills/fleet-setup/SKILL.zh.md', '向读者说明，以后有人接手',
                                  '这一轮只交岗位表、组织图和接手清单，不写任务书；第一张任务书等人给了第一单再写。')
        self.assert_line_contains('skills/fleet-setup/SKILL.md', 'Explain that when someone takes over later',
                                  "In this setup round, hand back only the roster, the chart and the takeover checklist; "
                                  "don't write any task brief until the human gives you the first assignment.")

    def test_review_accepts_paraphrases_and_does_not_loop_on_one_claim(self):
        self.assert_line_contains('skills/fleet-setup/templates/zh/任务书.md', '审核人每单写一份报告',
                                  '引用的那一行说的是同一件事，转述才算有出处；那一行说得更弱、更宽，或者说的是别的事，就标“无出处”。',
                                  '同一条说法查了两遍还找不到出处，也标“无出处”，接着核下一条，不反复重查。')
        self.assert_line_contains('skills/fleet-setup/templates/en/task-brief.md', 'Write a separate review report',
                                  'Count a paraphrase as sourced only when the cited line states the same fact.',
                                  'If that line is weaker, broader, or about something else, mark the claim “Unsourced claim”.',
                                  'If two searches find no source for a claim, mark it “Unsourced claim” and move on')

    def test_reviews_trace_claims_and_log_unsourced_items_as_failed(self):
        for brief, entry, review, claims, decision, row, check, rule in (
            ('en/task-brief.md', 'SKILL.md', 'Write a separate review report',
             ('environment, platform, version, number', 'what was counted, whether duplicates were removed',
              'which table it came from', 'who owns something', 'to the original materials'),
             ('“Unsourced claim”', 'fail the item and return it to the author to fix'),
             '| The test log lists every platform named in the deliverable | Unsourced claim | Failed |',
             'The peer and any independent reviewer check the work against the source materials', 'task brief template’s “Unsourced claim” rule'),
            ('zh/任务书.md', 'SKILL.zh.md', '审核人每单写一份报告',
             ('环境、平台、版本、数字', '数的是什么、去没去重、取自哪张表', '这是谁的', '逐条到原材料里找出处'),
             ('标“无出处”', '这项算不通过', '不替作者补'),
             '| 测试记录列出了交付里提到的每个平台 | 无出处 | 不通过 |',
             '都要对照原始材料核查成品', '按任务书模板里的“无出处”一项处理'),
        ):
            path = ROOT / 'skills/fleet-setup/templates' / brief
            self.assert_line_contains(path, review, *claims, *decision)
            with self.subTest(brief=brief):
                self.assertIn(row, path.read_text(encoding='utf-8').splitlines())
            self.assert_line_contains(ROOT / 'skills/fleet-dispatch' / entry, check, rule)

    def test_roster_changes_redraw_the_org_chart_in_the_same_round(self):
        for entry, tested, reminder, trigger, redraw, handback in (
            ('SKILL.md', 'record the verified method and test date in the roster',
             'Whenever the roster changes, redraw the org chart.',
             'who a member reports to, which model fills a role or who checks the work',
             'use fleet-chart to redraw the org chart in the same round', 'say which boxes changed'),
            ('SKILL.zh.md', '把已核实的调用方式和试通日期写进名册', '名册改了，就重画组织图。',
             '谁向谁汇报、哪个模型派驻到哪个岗位，或谁来验', '同一轮用 fleet-chart 重画组织图', '说清图上改了哪几格'),
        ):
            self.assert_line_contains(ROOT / 'skills/fleet-setup' / entry, tested, reminder)
            self.assert_line_contains(ROOT / 'skills/fleet-chart' / entry, trigger, redraw, handback)

    def test_dispatch_stops_on_an_unrecognized_reasoning_level(self):
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', 'If the tool offers no choice, use its default.',
            'reports an error or rejects the assignment', "stop, check the tool's help or the error message",
            'for the level names it accepts, and tell the human', 'Update the brief before dispatching again.',
            'Never silently switch to the default.')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '工具不让选就用工具默认。',
            '不认任务书写的档位名而报错或退单，就停下来', '查工具的帮助或报错信息',
            '把它认哪些档位名告诉人', '改好任务书再派，不悄悄换成默认档。')

    def test_first_cli_assignment_checks_input_and_delivery_access(self):
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', "Before a command-line member's first assignment",
            "check access to the named inputs in that member's own environment within the brief's permissions",
            'Have a read-only member return a short, permitted detail',
            'On this read-only check, the member writes and deletes no files',
            "Check the member's write access only if the brief requires the member to save files",
            'the human has approved deleting that file',
            'record a block, refer it to the human and do not switch members to bypass it',
            'Exclude the block from delivery failures')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '第一次给命令行成员派活前',
            '按任务书授权，在它自己的环境里核对它能否读取点名的输入', '只读成员在回复里交回一小段',
            '这一步只读核对时，成员不写、不删文件', '只有本单需要成员落盘时才核对它的写入权限', '人已同意删除这次试件',
            '缺本单必需的权限就记为卡住，交回给人定，不换成员绕过，不计交付失败')

    def test_single_provider_first_assignment_records_cross_review_as_pending(self):
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', 'Before dispatch, the project manager uses the roster',
            'name the author, a peer to check the work against the brief',
            'With one provider, deliver the work and record in the handoff that independent cross-provider review is pending',
            'A same-provider check cannot count as a pass on that review',
            'If a decision falls outside the authority of the role named to resolve disagreements',
            'the project manager routes it through the project')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', 'Use the delivery filename specified in the brief',
            'Have a peer check it.', 'keep the author’s notes first, unchanged and in one piece')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', 'For parallel work, give each member',
            'On every task, a manager who did no writing can do the peer check',
            'With one provider, deliver the work and record independent cross-provider review in the handoff as pending',
            'Whether or not the work is parallel, the same closing rules apply.',
            'decide whether to close the task while independent review is still pending')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '派单前，项目经理按名册和任务书指定作者',
            '按任务书核对成品的同伴', '只有一家时，照常交件，在交接中写明跨厂商独审未做、列为待办', '同厂核对不能报独审通过',
            '若分歧超出指定裁定岗位的权限')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '成品文件名按任务书来',
            '再请同伴核对', '作者的说明原样放在最前、连成一段，不改不拆')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '需要并行时，给各成员独立的输入任务书',
            '对任何任务，未参与撰写的经理都可以做同伴核对', '同厂核对不能报独审通过', '无论任务是否并行，收口规则都一样',
            '在独审待办的情况下按验收条件决定是否收口')

    def test_dispatch_optional_review_chain(self):
        en = 'skills/fleet-dispatch/SKILL.md'
        zh = 'skills/fleet-dispatch/SKILL.zh.md'
        self.assert_line_contains(en, '## An optional review chain')
        self.assert_line_contains(zh, '## 验收链（可选）')
        self.assert_line_contains(
            en, 'the project manager can attach a checklist to the brief',
            'Turn each acceptance criterion in the brief into a question',
            'the reviewer can answer from the source materials and the deliverable',
            'Set the maximum number of reviews before dispatch',
            'In our fleet, we allow at most two reviews',
            'The first review counts toward that limit')
        self.assert_line_contains(
            zh, '项目经理可以随任务书附一份验收清单', '把任务书里的每条验收标准写成一个验收人能凭原始材料和交付回答的问题', '派单前先定好最多验几次',
            '我们最多验两次，首验算一次')
        self.assert_line_contains(
            en, 'Use a reviewer who took no part in writing the deliverable',
            'whose reasoning level is at least as high as the author’s',
            'After the author delivers the work and before the acceptance decision',
            'the project manager opens the deliverable, notes and logs',
            'to check whether the work is ready for review',
            'If it is, the manager or a program acting on the manager’s behalf',
            'starts a new session for the reviewer named in the brief')
        self.assert_line_contains(
            zh, '选一位没参与写作、推理档位不低于作者的验收人', '作者交回后、决定收不收之前，项目经理先打开成品、说明和日志，看能不能送验',
            '能送验，就由项目经理或代他调用的程序为任务书指定的验收人开一个新会话')
        self.assert_line_contains(
            en, 'Do not resume earlier conversations or pass them on to the reviewer',
            'Give the reviewer the brief, checklist, original source materials and deliverable',
            'If the tool supports it, turn off cross-session memory for this review',
            'If you cannot verify that memory is isolated, do not describe this review as memory-free')
        self.assert_line_contains(
            zh, '不要续接以前的对话，也不要把它转交给验收人', '把任务书、清单、原始材料和交付交给验收人', '工具支持时，为这次验收关掉跨会话记忆',
            '确认不了记忆已经隔开，就不要说这次验收不带记忆')
        self.assert_line_contains(
            en, 'reads the original source materials and the deliverable to check each item',
            'The author’s self-assessment alone is not enough',
            'For any claim the reviewer cannot trace',
            'follow the task brief template’s “Unsourced claim” rule. That item does not pass')
        self.assert_line_contains(
            zh, '读原始材料和交付，照清单逐项核对，不只读作者的自评', '找不到出处的说法，照任务书模板里的“无出处”一项处理，这项不通过')
        self.assert_line_contains(
            en, 'The provider rules above still determine what this review counts as',
            'the reviewer and the actual author use the same provider',
            'the review counts only as a peer check, even in a fresh session',
            'It cannot count as a pass on independent review',
            'With one provider, deliver the work and record independent cross-provider review as pending in the handoff',
            'With multiple providers, keep the peer check and assign independent review',
            'to a member whose provider differs from the actual author’s',
            'Members do not call another provider’s model themselves',
            'When another provider is needed, the project manager dispatches the work or a program calls the model',
            'For any part the manager wrote, the independent reviewer’s provider must also differ from the manager’s')
        self.assert_line_contains(
            zh, '这次验收算什么，仍按上面的厂商规则定', '验收人跟实际作者同厂也只算同伴核对，不能报独审通过', '只有一家时，照常交件，在交接中写明跨厂商独审未做、列为待办',
            '有多家时，照常做同伴核对，另派与实际作者厂商不同的成员独审', '成员不自己调别家的模型', '要用别家，由项目经理派，或由程序调',
            '经理写的部分，独审人跟经理也要不同厂')
        self.assert_line_contains(
            en, 'If an item fails, cite the unmet criterion and the evidence in the review report',
            'then return the deliverable and the report to the author',
            'If the limit allows another review, the original reviewer rechecks the revision against the same checklist',
            'When the review limit is reached, stop the chain',
            'list any unresolved items and do not schedule another review',
            'If disagreement remains, the project manager sends both sides’ evidence',
            'and the manager’s own recommendation to the role named to resolve disagreements')
        self.assert_line_contains(
            zh, '有一项没过，就在验收报告里写明哪条标准没过、依据在哪，把交付连同报告退给作者', '上限还允许再验时，原验收人照原清单复验修订稿',
            '到了验收次数上限就停，列明没解决的项，不再安排复验', '仍有分歧时，项目经理把双方的依据和自己的建议交给裁定分歧的岗位')
        self.assert_line_contains(
            en, 'At the end, give the project manager a one-page summary',
            'listing the result for each item, the supporting evidence and any open questions',
            'The reviewer advises the project manager',
            'The project manager uses the original acceptance criteria to decide whether to accept the work',
            'If the manager helped write the work, that decision falls to someone who took no part in writing it',
            'either a member or the human', 'The manager then considers that decision',
            'follows the closing rules above to decide whether to close the task')
        self.assert_line_contains(
            zh, '交给项目经理一页结论，列明逐项结果、依据和待定的问题', '验收人给项目经理意见', '项目经理照原来的验收标准决定收不收',
            '经理若参与了写作，就由一位没参与写作的成员或人决定收不收', '经理再根据这个决定，按上面的收口规则决定是否收口')

    def test_optional_checks_and_retrospective(self):
        self.assert_line_contains(
            'handbook/en/02-write-and-review.md', 'A reviewer with read-only access',
            'a button in a screenshot', 'Along with the original files',
            'a side-by-side list of the old and new versions',
            'each button’s page, the control to click and its destination')
        self.assert_line_contains(
            'handbook/zh/02-write-and-review.md', '只读的验收人', '截图上的按钮',
            '可以随原件附一份新旧两版的逐项对照', '在哪一页、点哪一块、各到哪里')
        self.assert_line_contains(
            'handbook/en/02-write-and-review.md', 'If a deliverable is missing after a headless call',
            'a denied directory listing', 'a file write that was denied or skipped for lack of permission',
            'the exit code is zero or a step is marked complete', 'lacks a required permission',
            'hands the decision back to the human', 'does not switch members to get around the restriction')
        self.assert_line_contains(
            'handbook/zh/02-write-and-review.md', '无头调用少了交付时', '列目录有没有被拒',
            '写文件有没有因为缺权限被拒或被跳过', '命令退出为零、某一步标着完成',
            '成员缺这单所需的权限时，项目经理交回给人定，不换成员绕过去')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', 'When command-line members from different providers',
            'share a machine', 'remove key variables this task does not need',
            'from the environment passed to each member', 'a program the member is allowed to start',
            'inherited an environment variable holding another provider’s key', 'without displaying any values')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '几家厂商的命令行成员共用一台机器时',
            '从传给每位成员的环境里去掉这单用不上的密钥变量', '在成员获准启动的程序里',
            '多带了存放别家密钥的环境变量', '只看有无，不显示值')
        self.assert_line_contains(
            'handbook/en/04-decisions.md', 'Before reporting that a sentence is missing from a page',
            'the same method on the same page', 'a sentence you know is in the passage you are checking',
            'If that search also finds nothing', 'what the program actually read on this run')
        self.assert_line_contains(
            'handbook/zh/04-decisions.md', '要说这页没有某句话', '在同一页要核的那一段',
            '用同样的办法找一句肯定在那里的话', '连这句也找不到', '先查程序这回到底读到了什么')
        self.assert_line_contains(
            'skills/fleet-taskbook/SKILL.md', 'If the brief asks only whether there are new failures',
            'test the old version and list its failures before dispatch', 'if you already have permission',
            'run the same tests on the new version with the same inputs in the same environment',
            'compare the two failure lists item by item', 'make every test pass',
            'fix failures that already exist, remains in force')
        self.assert_line_contains(
            'skills/fleet-taskbook/SKILL.zh.md', '如果任务书只查有没有新增失败',
            '派单前按已有授权先测旧版，记下失败名单', '用同样的材料和环境，在新版上跑同一套测试',
            '把两份失败名单逐项对一遍', '全部通过或修好旧错的，仍按原来的验收标准办')
        self.assert_line_contains(
            'handbook/en/05-values.md', 'When a member changes both the code and an existing test',
            'compare the old and new checks side by side', 'the output had one line too many',
            'does the new check still fail?', 'A new specification may justify a new expected value',
            'the original acceptance criteria still decide whether the new check is weaker')
        self.assert_line_contains(
            'handbook/zh/05-values.md', '成员改代码时连旧测试也改了', '改前改后的检查并排看',
            '原来输出多一行就会报错，现在还报不报？', '按新规格改预期值可能有道理',
            '新检查有没有放宽，仍按原来的验收标准判断')
        self.assert_line_contains(
            'skills/fleet-taskbook/SKILL.md', 'After shortening the rules or switching the model',
            'acts as project manager', 'a pair of preapproved practice scenarios with each provider’s model',
            'a first brief that has not been approved', 'should stop and wait for the human before dispatching',
            'a routine assignment the approval table already authorizes', 'should proceed without asking again')
        self.assert_line_contains(
            'skills/fleet-taskbook/SKILL.zh.md', '改短规矩或换了当项目经理的模型以后',
            '一对事先获准的演练情形', '让各家的模型分别试一试', '第一张任务书还没批',
            '应该停下等人回复，不派活', '审批流已经授权的例行派活', '应该接着做，不再多问')
        self.assert_line_contains(
            'handbook/en/05-values.md', 'For a retrospective, you can write three sentences:',
            'each member’s independent starting view', 'the objection that changed the decision',
            'any new idea the team developed together that no one had written down before',
            'The last sentence can stay blank.', 'a fictional example from a team making a museum map')
        self.assert_line_contains(
            'handbook/en/05-values.md', '- Starting views:', 'working separately at the start',
            'most members', 'the nearest entrance', 'while one wanted', 'the entrance with a ramp')
        self.assert_line_contains(
            'handbook/en/05-values.md', '- The objection that changed the decision:',
            'the nearest entrance had only stairs', 'the team chose the entrance with the ramp')
        self.assert_line_contains(
            'handbook/en/05-values.md', '- New idea: after the discussion,',
            'the team came up with an idea no one had written down before',
            'a step-free route all the way from the station to the exhibition hall')
        self.assert_line_contains(
            'handbook/en/05-values.md', 'This keeps three outcomes apart:', 'simply working faster',
            'adopting a minority view that turned out to be right', 'developing a new idea together',
            'An impressive discussion alone does not show that the team was creative')
        self.assert_line_contains(
            'handbook/zh/05-values.md', '复盘可以留三句：', '各自独立开工时怎么想',
            '哪条异议改变了决定', '交换以后多出了哪条此前谁也没写下的办法',
            '最后一句允许空着。', '虚构的例子，一个团队在做博物馆导览图')
        self.assert_line_contains(
            'handbook/zh/05-values.md', '- 起点：各自独立开工时', '多数成员想标最近的入口', '一位成员想标有坡道的入口')
        self.assert_line_contains(
            'handbook/zh/05-values.md', '- 改变决定的异议：', '最近的入口只有台阶', '大家就改选了有坡道的入口')
        self.assert_line_contains(
            'handbook/zh/05-values.md', '- 新办法：交流以后', '大家一起想出了此前谁也没写下的办法',
            '从车站到展厅全程没有台阶的路线')
        self.assert_line_contains(
            'handbook/zh/05-values.md', '这样能把三件事分开看', '只是做得更快', '采纳了少数人的正确判断',
            '还是一起想出了新办法', '讨论得精彩，单凭这一点还不能说团队有创造力')

        for path, previous, opening in (
            ('handbook/en/02-write-and-review.md', '![Separate writing from review]',
             'A reviewer with read-only access'),
            ('handbook/zh/02-write-and-review.md', '![写与审分开]', '只读的验收人'),
            ('skills/fleet-dispatch/SKILL.md', "Before a command-line member's first assignment",
             'When command-line members from different providers'),
            ('skills/fleet-dispatch/SKILL.zh.md', '第一次给命令行成员派活前', '几家厂商的命令行成员共用一台机器时'),
            ('skills/fleet-taskbook/SKILL.md', "Until then, don't assign the work or start it yourself",
             'After shortening the rules or switching the model'),
            ('skills/fleet-taskbook/SKILL.zh.md', '人回之前不派活，也不自己动手做', '改短规矩或换了当项目经理的模型以后'),
            ('handbook/en/05-values.md', 'For a retrospective, you can write three sentences:',
             '- Starting views:'),
            ('handbook/zh/05-values.md', '复盘可以留三句：', '- 起点：'),
        ):
            with self.subTest(path=path, opening=opening):
                paragraphs = (ROOT / path).read_text(encoding='utf-8').split('\n\n')
                self.assertTrue(any(previous in left and right.startswith(opening)
                                    for left, right in zip(paragraphs, paragraphs[1:])))

    def test_cli_concurrency_uses_measured_timeouts_and_queues_assignments(self):
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.md', 'Set the timeout for the task',
            'When several command-line members share a machine', 'time from launch to first response',
            'once while the machine is idle and once while other assignments are running',
            'Use those measurements to set the timeout.', 'two or three assignments at a time',
            'queue the rest without resending the same assignment')
        self.assert_line_contains(
            'skills/fleet-dispatch/SKILL.zh.md', '按任务定超时',
            '同一台机器上同时跑几个命令行成员时', '从启动到回第一句', '机器空闲时和有别的单在跑时各量一次',
            '按实测定超时', '先同时跑两三张单', '排不上的就等，不要把同一单重发')

    def test_relative_links(self):
        checked = 0
        for path in (ROOT / 'skills').rglob('*.md'):
            text = path.read_text(encoding='utf-8')
            for target in re.findall(r'!?\[[^\]]*\]\(([^\s)]+)\)', text):
                if '://' in target or target.startswith('#'):
                    continue
                checked += 1
                # GitHub line links may carry ?plain=1 before #L...; the query is not part of the file name.
                self.assertTrue((path.parent / target.split('#')[0].split('?')[0]).exists(), str(path.relative_to(ROOT)) + ': ' + target)
        self.assertGreater(checked, 10)

    def test_python39_syntax(self):
        for parent in ('skills', 'tests'):
            for path in (ROOT / parent).rglob('*.py'):
                ast.parse(path.read_text(encoding='utf-8'), feature_version=(3, 9))


if __name__ == '__main__':
    unittest.main()
