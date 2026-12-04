import hashlib
import importlib.util
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from temp_support import temporary_directory


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'skills/fleet-chart/scripts/fleet_events.py'
spec = importlib.util.spec_from_file_location('fleet_events', SCRIPT)
events = importlib.util.module_from_spec(spec)
spec.loader.exec_module(events)

TASK = 'report'
CRITERION = 'Include the source table'
OBSERVED = '2026-01-01T09:00:00+00:00'


def canonical_hash(value):
    data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(data.encode('utf-8')).hexdigest()


def snapshot(case, heads=None, note='Check the table'):
    policy = {'effective': True, 'authorized_role': 'Coordinator', 'assignee_provider': 'Provider A',
              'reviewer_provider': 'Provider B', 'effort': 'high'}

    def observation(value):
        return {'value': value, 'source_ref': 'brief.md', 'observed_at': OBSERVED}

    return {'case_id': case, 'before': {'criteria': observation([note]),
                                        'dispatch_policy': observation(policy)},
            'visible_heads': heads or {}}


def dispatch_payload():
    return {'case_id': 'assign', 'goal': 'Prepare the report', 'brief_ref': 'brief.md',
            'assignee': 'Writer', 'reviewer': 'Reviewer', 'acceptor': ['Editor', 'Lead'],
            'criteria': [CRITERION], 'item_ids': ['report', 'table'],
            'next_role': 'Archive', 'reason': 'The source table is ready'}


def delivery_payload():
    return {'revision': '1',
            'artifact_refs': [{'item_id': 'report', 'path': 'report.txt'},
                              {'item_id': 'table', 'path': 'table.txt'}],
            'receipt_ref': 'receipt.txt', 'notes_ref': 'notes.md'}


def approval_payload(case, action_class, authorized_role='human'):
    return {'case_id': case, 'request_id': case, 'subject_ref': 'brief.md',
            'action_class': action_class, 'question': 'Should the project adopt the proposed plan?',
            'options': [{'choice': 'approve', 'consequence': 'Adopt the proposed plan.', 'proceeds': True},
                        {'choice': 'reject', 'consequence': 'Keep the current plan.', 'proceeds': False},
                        {'choice': 'return', 'consequence': 'Ask the author for another proposal.', 'proceeds': False}],
            'recommendation': 'approve', 'reason': 'The proposal covers the new scope',
            'authorized_role': authorized_role, 'policy_ref': 'policy.md',
            'due_at': '2026-01-02T09:00:00+00:00', 'default_action': 'hold'}


def execution_payload(choice='approve'):
    quotes = {'approve': 'Use the proposed plan.', 'reject': 'Keep the current plan.',
              'return': 'Revise the proposal.'}
    return {'outcome': 'Consultation recorded', 'execution_ref': 'result.md',
            'confirmation': {'choice': choice, 'human_quote': quotes.get(choice, choice),
                             'session_ref': 'session-1', 'confirmed_at': '2026-01-02T11:15:00+08:00'}}


def write_recorded_approval(project, task, kind, parent, actor, payload, **metadata):
    """Write a historical request or response using its original business key."""
    state = events.read_task(project, task)
    key = state['task_key']
    record = dict(schema_version=1, type=kind, task_id=task, stream_id=key, base_rev=state['head'],
                  responds_to=parent, actor_role=actor, payload=payload, occurred_at=OBSERVED,
                  recorded_at=OBSERVED, **metadata)
    fields = {'approval_requested': ('request_id', 'case_id', 'action_class', 'options',
                                    'recommendation', 'reason', 'authorized_role', 'default_action'),
              'approval_decided': ('choice', 'reason', 'case_id'),
              'execution_receipted': ('outcome',)}[kind]
    identity = {field: payload[field] for field in fields}
    if kind == 'approval_requested' and any(isinstance(option, dict) for option in payload['options']):
        identity['question'] = payload['question']
    identity.update(schema_version=1, type=kind, task_id=task, responds_to=parent)
    record['event_id'] = canonical_hash(identity)
    record['record_hash'] = canonical_hash(record)
    slot = project / 'fleet/events/tasks' / key / (state['head'] + '.json')
    with slot.open('xb') as handle:
        handle.write(json.dumps(record).encode('utf-8'))
    return record


def concurrent_append(args, barrier, results):
    # Both writers must have validated the same version before either publishes.
    publish = events._publish_slot

    def publish_together(tmp, slot):
        barrier.wait(timeout=15)
        publish(tmp, slot)

    with patch.object(events, '_publish_slot', publish_together):
        result = events.append_event(*args)
    results.put((result['status'], result['current_rev']))


def interrupted_append(args, stage):
    publish = events._publish_slot
    write_temp = events._write_temp
    sync = os.fsync
    observed = {}

    def partial(handle, data):
        handle.write(data[:len(data) // 2])
        handle.flush()
        os._exit(73)

    def interrupt_publish(tmp, slot):
        if not observed['handle'].closed or not observed.get('synced'):
            raise AssertionError('Temporary file must be fsynced and closed before publishing')
        if stage == 'published':
            publish(tmp, slot)
        os._exit(73)

    def watch_write(handle, data):
        observed['handle'] = handle
        observed['fd'] = handle.fileno()
        write_temp(handle, data)

    def watch_sync(fd):
        sync(fd)
        if fd == observed.get('fd'):
            observed['synced'] = True

    if stage == 'partial':
        with patch.object(events, '_write_temp', partial):
            events.append_event(*args)
    else:
        with patch.object(events, '_write_temp', watch_write), patch.object(os, 'fsync', watch_sync):
            with patch.object(events, '_publish_slot', interrupt_publish):
                events.append_event(*args)


def claim_then_stop(args):
    if events.append_event(*args)['status'] == 'created':
        os._exit(73)


class FleetEventTests(unittest.TestCase):
    def setUp(self):
        directory = temporary_directory()
        self.project = Path(directory.__enter__())
        self.addCleanup(directory.__exit__, None, None, None)
        for name in ('brief.md', 'notes.md', 'review.md', 'policy.md', 'report.txt',
                     'table.txt', 'result.md', 'run.log', 'receipt.txt'):
            (self.project / name).write_bytes((name + '\r\n').encode('utf-8'))

    def append(self, kind, parent, actor, payload, task=TASK, **kwargs):
        head = events.read_task(self.project, task)['head']
        return events.append_event(self.project, task, kind, parent, head, actor,
                                   payload, **kwargs)

    def created(self, kind, parent, actor, payload, task=TASK, **kwargs):
        result = self.append(kind, parent, actor, payload, task, **kwargs)
        self.assertEqual(result['status'], 'created', result)
        return result['receipt']['event_id']

    def freeze(self, case, task=TASK, heads=None, note='Check the table'):
        head = events.read_task(self.project, task)['head']
        return self.created('context_frozen', None if head == 'root' else head,
                            'Coordinator', snapshot(case, heads, note), task)

    def dispatch(self, task=TASK):
        return self.created('task_dispatched', self.freeze('assign', task), 'Coordinator',
                            dispatch_payload(), task)

    def deliver(self, parent, task=TASK):
        return self.created('delivery_submitted', parent, 'Writer', delivery_payload(), task)

    def receive(self, delivery, task=TASK):
        return self.created('delivery_received', delivery, 'Receiver',
                            {'receiver_role': 'Receiver'}, task)

    def review(self, delivery, verdict, task=TASK):
        return self.created('review_recorded', delivery, 'Reviewer',
                            {'checks': [CRITERION], 'reviewer': 'Reviewer', 'provider': 'Provider B',
                             'verdict': verdict, 'review_ref': 'review.md'}, task)

    def acceptance(self, review, verdict, case='accept'):
        payload = {'case_id': case, 'review_id': review, 'decision': verdict,
                   'reason': 'Compare the table with the brief', 'next_role': 'Archive',
                   'action': 'archive', 'revision': '1'}
        if verdict == 'returned':
            payload.update(unmet_criteria=[CRITERION], next_role='Writer', action='revise')
        return payload

    def pending_acceptance(self, verdict, task=TASK):
        dispatch = self.dispatch(task)
        delivery = self.deliver(dispatch, task)
        receipt = self.receive(delivery, task)
        review = self.review(delivery, verdict, task)
        self.freeze('accept', task)
        return dispatch, delivery, receipt, self.acceptance(review, verdict)

    def records(self, kind, task=TASK):
        chain = events.read_task(self.project, task)
        self.assertIsNone(chain['error'], chain)
        return [event for event in chain['events'] if event['type'] == kind]

    def accepted_handoff(self, task=TASK):
        _, _, received, decision = self.pending_acceptance('passed', task)
        accepted = self.append('acceptance_decided', received, 'Editor', decision, task)['receipt']
        return accepted['event_id'], dict(handoff_id=events.handoff_id(accepted), receiver_role='Archive')

    def request_approval(self, name, task=TASK, category='direction', default='hold'):
        payload = dict(approval_payload(name, category), default_action=default, due_at='2000-01-01T00:00:00Z')
        return self.created('approval_requested', self.freeze(name, task), 'Coordinator', payload, task)

    def record_fixture(self, kind, parent, actor, payload, task=TASK, **metadata):
        record = write_recorded_approval(self.project, task, kind, parent, actor, payload, **metadata)
        return record['event_id']

    def cli(self, *args):
        return subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), *map(str, args)],
                              cwd=self.project, capture_output=True, encoding='utf-8',
                              timeout=20)

    def cli_json(self, *args, code=0):
        result = self.cli(*args)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        return json.loads(result.stdout)

    def finish_process(self, process, expected):
        process.join(30)
        if process.is_alive():
            process.terminate()
            process.join(10)
            self.fail('Writer did not finish')
        self.assertEqual(process.exitcode, expected)

    def race(self, *calls):
        ctx = multiprocessing.get_context('spawn')
        barrier = ctx.Barrier(len(calls))
        results = ctx.Queue()
        processes = [ctx.Process(target=concurrent_append, args=(call, barrier, results))
                     for call in calls]
        try:
            for process in processes:
                process.start()
            for process in processes:
                self.finish_process(process, 0)
            return [results.get(timeout=5) for _ in processes]
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join(10)
            results.close()
            results.join_thread()

    def test_delivery_retries_before_after_acceptance_and_in_new_process(self):
        dispatch = self.dispatch()
        args = (self.project, TASK, 'delivery_submitted', dispatch, dispatch, 'Writer',
                delivery_payload())
        first = events.append_event(*args)
        self.assertEqual(first['status'], 'created')
        retry = events.append_event(*args)
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', first['receipt']))
        delivery = first['receipt']['event_id']
        received = self.receive(delivery)
        review = self.review(delivery, 'passed')
        self.freeze('accept')
        self.created('acceptance_decided', received, 'Editor', self.acceptance(review, 'passed'))
        retry = events.append_event(*args)
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', first['receipt']))
        payload = self.project / 'submission.json'
        payload.write_text(json.dumps(delivery_payload()), encoding='utf-8')
        restart = self.cli('submit', '--project', self.project, '--task-id', TASK,
                           '--actor-role', 'Writer', '--responds-to', dispatch,
                           '--base-rev', dispatch, '--payload-file', payload)
        self.assertEqual(restart.returncode, 0, restart.stdout + restart.stderr)
        self.assertEqual(len(restart.stdout.splitlines()), 1)
        replay = json.loads(restart.stdout)
        self.assertEqual((replay['status'], replay['receipt']), ('duplicate', first['receipt']))
        self.assertEqual(self.records('delivery_submitted'), [first['receipt']])

    def test_unchanged_bytes_responding_to_return_can_be_received_again(self):
        _, delivery, received, decision = self.pending_acceptance('returned')
        returned = self.created('acceptance_decided', received, 'Editor', decision)
        resubmission = self.deliver(returned)
        self.assertNotEqual(resubmission, delivery)
        second = self.receive(resubmission)
        self.assertNotEqual(second, received)
        self.assertEqual([r['responds_to'] for r in self.records('delivery_received')],
                         [delivery, resubmission])

    def test_retry_with_all_fingerprints_after_originals_are_removed(self):
        dispatch = self.dispatch()
        folder = self.project / 'originals'
        folder.mkdir()
        payload = delivery_payload()
        for ref in payload['artifact_refs']:
            (self.project / ref['path']).rename(folder / ref['path'])
            ref['root_id'] = 'originals'
        receipt = folder / payload['receipt_ref']
        (self.project / payload['receipt_ref']).rename(receipt)
        payload['receipt_ref'] = {'path': receipt.name, 'root_id': 'originals'}
        first = self.append('delivery_submitted', dispatch, 'Writer', payload, roots={'originals': folder})['receipt']
        for ref in payload['artifact_refs']:
            original = folder / ref['path']
            ref['sha256'] = hashlib.sha256(original.read_bytes()).hexdigest()
            original.unlink()
        payload['receipt_sha256'] = hashlib.sha256(receipt.read_bytes()).hexdigest()
        receipt.unlink()
        folder.rmdir()
        with patch.object(events, 'file_sha256', side_effect=AssertionError('read removed original')):
            retry = events.append_event(self.project, TASK, 'delivery_submitted', dispatch,
                                        dispatch, 'Writer', payload)
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', first))
        cli = self.cli_json('submit', '--project', self.project, '--task-id', TASK, '--actor-role', 'Writer',
                            '--responds-to', dispatch, '--base-rev', dispatch, '--payload', json.dumps(payload),
                            '--read-root', 'originals=' + str(folder))
        self.assertEqual((cli['status'], cli['receipt']), ('duplicate', first))
        self.assertEqual(self.records('delivery_submitted'), [first])

    def test_new_or_partly_fingerprinted_submission_checks_the_files(self):
        dispatch = self.dispatch()
        payload = delivery_payload()
        for ref in payload['artifact_refs']:
            ref['sha256'] = hashlib.sha256((self.project / ref['path']).read_bytes()).hexdigest()
        payload['receipt_sha256'] = hashlib.sha256((self.project / 'receipt.txt').read_bytes()).hexdigest()
        first = self.created('delivery_submitted', dispatch, 'Writer', payload)
        (self.project / 'report.txt').write_bytes(b'Changed report')
        with self.assertRaises(ValueError):
            self.append('delivery_submitted', dispatch, 'Writer', dict(payload, receipt_sha256='0' * 64))
        del payload['artifact_refs'][1]['sha256']
        with self.assertRaises(ValueError):
            self.append('delivery_submitted', dispatch, 'Writer', payload)
        self.assertEqual([r['event_id'] for r in self.records('delivery_submitted')], [first])

    def test_moved_and_renamed_files_return_original_receipt(self):
        dispatch = self.dispatch()
        first = self.append('delivery_submitted', dispatch, 'Writer', delivery_payload())
        (self.project / 'moved').mkdir()
        payload = delivery_payload()
        for ref in payload['artifact_refs']:
            path = 'moved/' + ref['item_id'] + '.data'
            (self.project / ref['path']).rename(self.project / path)
            ref['path'] = path
        payload['artifact_refs'].reverse()
        (self.project / 'receipt.txt').rename(self.project / 'moved/record.txt')
        payload.update(receipt_ref='moved/record.txt', revision='different label')
        retry = self.append('delivery_submitted', dispatch, 'Receiver', payload)
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', first['receipt']))
        self.assertEqual(self.records('delivery_submitted'), [first['receipt']])

    def test_freeze_item_list_and_verify_originals_again_on_receipt(self):
        dispatch = self.dispatch()
        unknown_item = delivery_payload()
        unknown_item['artifact_refs'][0]['item_id'] = 'unlisted'
        with self.assertRaises(ValueError):
            self.append('delivery_submitted', dispatch, 'Writer', unknown_item)
        delivery = self.deliver(dispatch)
        recorded = self.records('delivery_submitted')[0]['payload']
        expected = hashlib.sha256((self.project / 'receipt.txt').read_bytes()).hexdigest()
        self.assertEqual(recorded['receipt_sha256'], expected)
        (self.project / 'report.txt').write_bytes(b'different bytes')
        with self.assertRaises(ValueError):
            self.receive(delivery)
        self.assertEqual(self.records('delivery_received'), [])

    def test_proxy_submission_and_receipt_at_a_registered_new_location(self):
        dispatch = self.dispatch()
        submitted = self.append('delivery_submitted', dispatch, 'Receiver',
                                dict(delivery_payload(), author_role='Writer'))['receipt']
        self.assertEqual((submitted['actor_role'], submitted['payload']['author_role']),
                         ('Receiver', 'Writer'))
        new_root = self.project / 'retained'
        new_root.mkdir()
        originals = submitted['payload']['artifact_refs']
        relocated = []
        for original in originals:
            name = original['item_id'] + '.data'
            (self.project / original['path']).rename(new_root / name)
            relocated.append({'item_id': original['item_id'], 'path': name, 'root_id': 'archive'})
        self.created('delivery_received', submitted['event_id'], 'Receiver',
                     {'receiver_role': 'Receiver', 'artifact_refs': relocated},
                     roots={'archive': new_root})
        viewed = self.cli_json('show', '--project', self.project, '--task-id', TASK,
                               '--read-root', 'archive=' + str(new_root))
        self.assertCountEqual([(a['item_id'], a['status']) for a in viewed['artifacts']],
                              [('report', 'verified'), ('table', 'verified')])
        self.assertEqual(self.records('delivery_submitted'), [submitted])

    def test_receipt_raw_bytes_distinguish_deliveries_with_the_same_items(self):
        dispatch = self.dispatch()
        first = self.deliver(dispatch)
        (self.project / 'receipt.txt').write_bytes(b'receipt.txt\n')
        second = self.deliver(dispatch)
        self.assertNotEqual(first, second)
        submissions = self.records('delivery_submitted')
        self.assertNotEqual(submissions[0]['payload']['receipt_sha256'],
                            submissions[1]['payload']['receipt_sha256'])
        for record in submissions:
            data = dict(record)
            stored = data.pop('record_hash')
            self.assertEqual(stored, canonical_hash(data))

    def test_delivery_business_key_is_checked_even_with_a_matching_record_hash(self):
        task = '汇总'
        dispatch = self.dispatch(task)
        submission = delivery_payload()
        submission['artifact_refs'].reverse()
        delivered = self.created('delivery_submitted', dispatch, 'Writer', submission, task)
        pairs = [(item, hashlib.sha256((self.project / (item + '.txt')).read_bytes()).hexdigest())
                 for item in ('report', 'table')]
        key = {'schema_version': 1, 'task_id': task, 'type': 'delivery_submitted',
               'responds_to': dispatch, 'items': pairs,
               'receipt_sha256': hashlib.sha256((self.project / 'receipt.txt').read_bytes()).hexdigest()}
        self.assertEqual(delivered, canonical_hash(key))
        folder = self.project / 'fleet/events/tasks' / events.task_key(task)
        slot = folder / (dispatch + '.json')
        record = json.loads(slot.read_text(encoding='utf-8'))
        del record['record_hash']
        record['event_id'] = '0' * 64
        record['record_hash'] = canonical_hash(record)
        slot.write_text(json.dumps(record), encoding='utf-8')
        broken = events.read_task(self.project, task)
        self.assertTrue(broken['error'])
        self.assertEqual(broken['head'], dispatch)
        self.deliver(self.dispatch())
        self.assertIsNone(events.read_task(self.project, TASK)['error'])

    def test_spawn_acceptors_race_for_the_same_slot(self):
        _, _, receipt, decision = self.pending_acceptance('passed')
        head = events.read_task(self.project, TASK)['head']
        outcomes = self.race(*[(self.project, TASK, 'acceptance_decided', receipt, head,
                                actor, decision) for actor in ('Editor', 'Lead')])
        accepted = self.records('acceptance_decided')
        self.assertEqual(len(accepted), 1)
        self.assertCountEqual(outcomes, [(status, accepted[0]['event_id'])
                                         for status in ('created', 'conflict')])

    def test_spawn_new_delivery_and_return_race_for_the_same_slot(self):
        dispatch, _, received, decision = self.pending_acceptance('returned')
        head = events.read_task(self.project, TASK)['head']
        (self.project / 'replacement.txt').write_bytes(b'Updated content')
        new = delivery_payload()
        new['artifact_refs'][0]['path'] = 'replacement.txt'
        outcomes = self.race((self.project, TASK, 'delivery_submitted', dispatch, head,
                              'Writer', new),
                             (self.project, TASK, 'acceptance_decided', received, head,
                              'Editor', decision))
        chain = events.read_task(self.project, TASK)
        self.assertIsNone(chain['error'])
        self.assertCountEqual(outcomes, [(status, chain['head']) for status in ('created', 'conflict')])
        self.assertEqual(sum(r['base_rev'] == head for r in chain['events']), 1)

    def test_spawn_separate_tasks_and_duplicate_writers(self):
        tasks = ['tables', 'figures']
        calls = [(self.project, task, 'context_frozen', None, 'root', 'Coordinator',
                  snapshot('assign')) for task in tasks]
        self.assertCountEqual([status for status, _ in self.race(*calls)], ['created', 'created'])
        self.assertCountEqual([t['task_id'] for t in events.list_tasks(self.project)], tasks)
        dispatch = self.dispatch()
        call = (self.project, TASK, 'delivery_submitted', dispatch, dispatch, 'Writer',
                delivery_payload())
        outcomes = self.race(call, call)
        submitted = self.records('delivery_submitted')
        self.assertEqual(len(submitted), 1)
        self.assertCountEqual(outcomes, [(status, submitted[0]['event_id'])
                                         for status in ('created', 'duplicate')])

    def test_process_interruptions_before_and_after_publish(self):
        ctx = multiprocessing.get_context('spawn')
        for stage in ('partial', 'synced', 'published'):
            with self.subTest(stage=stage):
                task = 'report-' + stage
                dispatch = self.dispatch(task)
                args = (self.project, task, 'delivery_submitted', dispatch, dispatch, 'Writer',
                        delivery_payload())
                process = ctx.Process(target=interrupted_append, args=(args, stage))
                process.start()
                self.finish_process(process, 73)
                self.assertEqual(len(self.records('delivery_submitted', task)), int(stage == 'published'))
                recovered = events.append_event(*args)
                self.assertEqual(recovered['status'], 'duplicate' if stage == 'published' else 'created')
                self.assertEqual(self.records('delivery_submitted', task), [recovered['receipt']])

    def test_claim_survives_process_exit_and_completes_once(self):
        _, _, received, decision = self.pending_acceptance('passed')
        acceptance = self.created('acceptance_decided', received, 'Editor', decision)
        accepted = self.records('acceptance_decided')[0]
        key = events.handoff_id(accepted)
        expected = json.dumps([acceptance, 'Archive', 'archive', '1'], separators=(',', ':')).encode('utf-8')
        self.assertEqual(key, hashlib.sha256(expected).hexdigest())
        show_args = ('show', '--project', self.project, '--task-id', TASK)
        self.assertEqual(self.cli_json(*show_args)['handoffs'][0]['status'], 'pending')
        args = (self.project, TASK, 'handoff_claimed', acceptance, acceptance, 'Archive',
                {'handoff_id': key, 'receiver_role': 'Archive'})
        process = multiprocessing.get_context('spawn').Process(target=claim_then_stop, args=(args,))
        process.start()
        self.finish_process(process, 73)
        retry = events.append_event(*args)
        self.assertEqual(retry['status'], 'duplicate')
        self.assertEqual(self.records('handoff_claimed'), [retry['receipt']])
        claim = retry['receipt']['event_id']
        after_crash = self.cli_json(*show_args)['handoffs']
        self.assertEqual([(h['status'], h['claim_id']) for h in after_crash], [('claimed', claim)])
        completed = self.created('followup_completed', claim, 'Archive', {'result_ref': 'result.md'})
        repeated = self.append('followup_completed', claim, 'Archive', {'result_ref': 'result.md'})
        self.assertEqual((repeated['status'], repeated['receipt']['event_id']), ('duplicate', completed))
        done = self.cli_json(*show_args)['handoffs']
        self.assertEqual([(h['status'], h['completion_id']) for h in done], [('completed', completed)])

    def test_all_internal_actions_can_be_assigned_claimed_and_completed(self):
        for action in ('archive', 'revise', 'reassign', 'review', 'prepare', 'hold', 'escalate', 'record'):
            with self.subTest(action=action):
                _, _, receipt, decision = self.pending_acceptance('passed', action)
                accepted = self.append('acceptance_decided', receipt, 'Editor',
                                       dict(decision, action=action), action)['receipt']
                claim = self.created('handoff_claimed', accepted['event_id'], 'Archive', {
                    'receiver_role': 'Archive', 'action': action,
                    'handoff_id': events.handoff_id(accepted)}, action)
                self.created('followup_completed', claim, 'Archive',
                             {'result_ref': 'result.md', 'action': action}, action)

    def test_claim_waits_for_every_approval_across_processes(self):
        acceptance, claim = self.accepted_handoff()
        requests = {name: self.request_approval(name) for name in ('choose-scope', 'choose-audience')}
        command = ('claim', '--project', self.project, '--task-id', TASK, '--actor-role', 'Archive',
                   '--responds-to', acceptance, '--payload', json.dumps(claim), '--base-rev')
        for name, request in requests.items():
            state = events.read_task(self.project, TASK)
            head = state['head']
            with self.assertRaisesRegex(ValueError, name):
                events.validate_new(self.project, state['events'], 'handoff_claimed', acceptance,
                                    'Archive', claim, None, OBSERVED)
            denied = self.cli_json(*command, head, code=2)
            self.assertIn(name + ' (pending)', denied['error'])
            self.assertEqual(self.records('handoff_claimed'), [])
            receipt = self.cli_json('execution-receipt', '--project', self.project, '--task-id', TASK,
                                    '--actor-role', 'Coordinator', '--responds-to', request,
                                    '--base-rev', head, '--payload', json.dumps(execution_payload()))
            self.assertEqual(receipt['status'], 'created')
            self.assertEqual(receipt['receipt']['actor_source'], 'execution_session')
            self.assertEqual(receipt['receipt']['identity_status'], 'unverified')
        head = events.read_task(self.project, TASK)['head']
        first = self.cli_json(*command, head)
        self.assertEqual(first['status'], 'created')
        request = self.request_approval('next-direction')
        replay = self.cli_json(*command, head)
        self.assertEqual((replay['status'], replay['receipt']), ('duplicate', first['receipt']))
        self.assertEqual(self.append('handoff_claimed', acceptance, 'Archive', claim)['receipt'], first['receipt'])
        with self.assertRaisesRegex(ValueError, 'next-direction'):
            self.append('handoff_claimed', acceptance, 'Reviewer', dict(claim, receiver_role='Reviewer'))
        history = self.cli_json('show', '--project', self.project, '--task-id', TASK)['events']
        self.assertIn(first['receipt'], history)
        self.record_fixture('approval_decided', request, 'human', dict(
            choice='approve', case_id='next-direction', reason='Adopt this direction'))
        retry = self.cli_json(*command, head)
        self.assertEqual(retry['status'], 'duplicate')
        self.assertEqual(retry['receipt'], first['receipt'])
        self.assertEqual(self.records('handoff_claimed'), [first['receipt']])

    def test_refusal_return_and_expired_defaults_keep_claim_blocked(self):
        for outcome in ('reject', 'return', 'hold', 'escalate'):
            with self.subTest(outcome=outcome):
                acceptance, claim = self.accepted_handoff(outcome)
                name = 'choose-plan'
                request = self.request_approval(name, outcome, default=outcome if outcome == 'escalate' else 'hold')
                if outcome in ('reject', 'return'):
                    self.record_fixture('approval_decided', request, 'human', dict(
                        choice=outcome, case_id=name, reason='Needs revision'), outcome)
                else:
                    self.created('default_applied', request, 'Coordinator', {'action': outcome}, outcome)
                with self.assertRaises(ValueError) as error:
                    self.append('handoff_claimed', acceptance, 'Archive', claim, outcome)
                self.assertIn('{} ({})'.format(name, outcome), str(error.exception))
                shown = self.cli_json('show', '--project', self.project, '--task-id', outcome)['handoffs']
                self.assertEqual(shown[0]['approval_blockers'], [dict(request_id=name, status=outcome)])
                self.assertEqual(self.records('handoff_claimed', outcome), [])

    def test_execution_receipt_without_human_confirmation_cannot_release_claim_or_block_another_task(self):
        acceptance, claim = self.accepted_handoff()
        request = self.request_approval('send-report', category='external_send')
        self.created('execution_receipted', request, 'Coordinator', dict(
            execution_ref='result.md', outcome='Completed'), actor_source='execution_session')
        with self.assertRaisesRegex(ValueError, 'send-report') as blocked:
            self.append('handoff_claimed', acceptance, 'Archive', claim)
        fields = execution_payload()['confirmation'].keys()
        for name in fields:
            self.assertIn(name, str(blocked.exception))
        blocker, = events.show_task(self.project, TASK)['handoffs'][0]['approval_blockers']
        self.assertEqual(blocker['status'], 'incomplete')
        self.assertCountEqual(blocker['missing'], fields)
        other = 'summary'
        acceptance, claim = self.accepted_handoff(other)
        self.created('handoff_claimed', acceptance, 'Archive', claim, other)

    def test_each_missing_confirmation_field_blocks_until_one_receipt_has_all_four(self):
        cases = [('choice', 'direction'), ('human_quote', 'external_commitment'),
                 ('session_ref', 'spend'), ('confirmed_at', 'delete')]
        for missing, category in cases:
            with self.subTest(missing=missing, category=category):
                acceptance, claim = self.accepted_handoff(missing)
                request = self.request_approval('choose-scope', missing, category)
                complete = execution_payload()
                partial = complete['confirmation'].copy()
                del partial[missing]
                args = ('execution_receipted', request, 'Coordinator')
                source = {'task': missing, 'actor_source': 'execution_session'}
                first = self.append(*args, dict(complete, confirmation=partial), **source)
                self.assertEqual(first['status'], 'created')
                with self.assertRaisesRegex(ValueError, missing):
                    self.append('handoff_claimed', acceptance, 'Archive', claim, missing)
                blocker, = events.show_task(self.project, missing)['handoffs'][0]['approval_blockers']
                self.assertEqual(blocker, dict(request_id='choose-scope', status='incomplete', missing=[missing]))

                # The missing field must belong to the same confirmation as the other three.
                only_missing = {missing: complete['confirmation'][missing]}
                self.created(*args, dict(complete, confirmation=only_missing), **source)
                with self.assertRaises(ValueError):
                    self.append('handoff_claimed', acceptance, 'Archive', claim, missing)
                final = self.append(*args, complete, **source)
                self.assertEqual(final['status'], 'created')
                self.assertNotEqual(first['receipt']['event_id'], final['receipt']['event_id'])
                self.created('handoff_claimed', acceptance, 'Archive', claim, missing)
                retry = self.append(*args, dict(complete, confirmation=partial), **source)
                self.assertEqual((retry['status'], retry['receipt']), ('duplicate', first['receipt']))
                retry = self.append(*args, complete, **source)
                self.assertEqual((retry['status'], retry['receipt']), ('duplicate', final['receipt']))
                self.assertEqual(len(self.records('execution_receipted', missing)), 3)

    def test_any_offered_option_can_explicitly_release_the_handoff(self):
        for choice in ('扩大目标', '维持原目标', 'reject', '批准', 'Approve'):
            with self.subTest(choice=choice):
                acceptance, claim = self.accepted_handoff(choice)
                payload = approval_payload('plan', 'direction')
                payload['options'][0]['choice'] = payload['recommendation'] = choice
                payload['options'] = [payload['options'][0], payload['options'][2]]
                request = self.created('approval_requested', self.freeze('plan', choice),
                                       'Coordinator', payload, choice)
                args = ('execution_receipted', request, 'Coordinator', execution_payload(choice), choice)
                result = self.append(*args, actor_source='execution_session')
                self.assertEqual(result['status'], 'created')
                retry = self.append(*args, actor_source='execution_session')
                self.assertEqual((retry['status'], retry['receipt']), ('duplicate', result['receipt']))
                with self.assertRaises(ValueError):
                    self.append('execution_receipted', request, 'Coordinator', execution_payload('return'), choice,
                                actor_source='execution_session')
                self.created('handoff_claimed', acceptance, 'Archive', claim, choice)

    def test_only_an_explicit_replacement_can_change_a_confirmed_handoff(self):
        acceptance, claim = self.accepted_handoff()
        payload = approval_payload('original', 'direction')
        payload['options'][0].update(proceeds=False, consequence='Wait for the scope review.')
        original = self.created('approval_requested', self.freeze('original'), 'Coordinator', payload)
        args = ('execution_receipted', original, 'Coordinator', execution_payload())
        first = self.append(*args, actor_source='execution_session')
        self.assertEqual(first['status'], 'created')
        blocker, = events.handoff_approval_blockers(events.read_task(self.project, TASK)['events'])
        self.assertEqual(blocker, dict(request_id='original', status='does_not_proceed',
                                       choice='approve', consequence='Wait for the scope review.'))
        with self.assertRaises(ValueError):
            self.append('execution_receipted', original, 'Coordinator', execution_payload('return'),
                        actor_source='execution_session')
        other = self.request_approval('independent')
        self.freeze('replacement')
        replacement_payload = approval_payload('replacement', 'direction')
        with self.assertRaises(ValueError):
            self.append('approval_requested', other, 'Coordinator', replacement_payload)
        for invalid in (dict(replacement_payload, subject_ref='other.md'),
                        dict(replacement_payload, action_class='spend')):
            with self.subTest(substitution=invalid['subject_ref'], kind=invalid['action_class']):
                with self.assertRaises(ValueError):
                    self.append('approval_requested', original, 'Coordinator', invalid)
        new = self.created('approval_requested', original, 'Coordinator', replacement_payload)
        with self.assertRaisesRegex(ValueError, 'replacement'):
            self.append('handoff_claimed', acceptance, 'Archive', claim)
        self.freeze('another-replacement')
        with self.assertRaises(ValueError):
            self.append('approval_requested', original, 'Coordinator',
                        approval_payload('another-replacement', 'direction'))
        self.created('execution_receipted', new, 'Coordinator', execution_payload(), actor_source='execution_session')
        with self.assertRaisesRegex(ValueError, 'independent'):
            self.append('handoff_claimed', acceptance, 'Archive', claim)
        self.created('execution_receipted', other, 'Coordinator', execution_payload(), actor_source='execution_session')
        self.created('handoff_claimed', acceptance, 'Archive', claim)
        self.assertEqual(self.append(*args, actor_source='execution_session')['receipt'], first['receipt'])

    def test_undeclared_legacy_options_remain_readable_and_can_be_reissued(self):
        acceptance, claim = self.accepted_handoff()
        case = 'old-plan'
        frozen = self.freeze(case)
        payload = approval_payload(case, 'direction')
        for option in payload['options']:
            del option['proceeds']
        old = write_recorded_approval(self.project, TASK, 'approval_requested', frozen, 'Coordinator', payload)
        replay = self.append('approval_requested', frozen, 'Coordinator', payload)
        self.assertEqual((replay['status'], replay['receipt']), ('duplicate', old))
        self.freeze('updated-plan')
        new = self.created('approval_requested', old['event_id'], 'Coordinator',
                           approval_payload('updated-plan', 'direction'))
        self.created('execution_receipted', new, 'Coordinator', execution_payload(), actor_source='execution_session')
        self.created('handoff_claimed', acceptance, 'Archive', claim)
        self.assertEqual(self.records('approval_requested')[0], old)

    def test_confirmed_refusals_and_defaults_cannot_be_overridden_by_an_execution_receipt(self):
        for choice in ('reject', 'return', 'hold', 'escalate'):
            with self.subTest(choice=choice):
                acceptance, claim = self.accepted_handoff(choice)
                request = self.request_approval('choose-plan', choice,
                                                default=choice if choice in ('hold', 'escalate') else 'hold')
                if choice in ('hold', 'escalate'):
                    self.created('execution_receipted', request, 'Coordinator', dict(
                        execution_ref='result.md', outcome='Waiting for the session reference',
                        confirmation={'choice': 'approve'}), choice, actor_source='execution_session')
                    self.created('default_applied', request, 'Coordinator', {'action': choice}, choice)
                    self.freeze('replacement', choice)
                    with self.assertRaises(ValueError):
                        self.append('approval_requested', request, 'Coordinator',
                                    approval_payload('replacement', 'direction'), task=choice)
                else:
                    self.created('execution_receipted', request, 'Coordinator', execution_payload(choice),
                                 choice, actor_source='execution_session')
                with self.assertRaises(ValueError):
                    self.append('execution_receipted', request, 'Coordinator', execution_payload(),
                                choice, actor_source='execution_session')
                blocker, = events.show_task(self.project, choice)['handoffs'][0]['approval_blockers']
                if choice in ('hold', 'escalate'):
                    self.assertEqual(blocker, dict(request_id='choose-plan', status=choice))
                else:
                    chosen = next(o for o in approval_payload('choose-plan', 'direction')['options']
                                  if o['choice'] == choice)
                    self.assertEqual(blocker, dict(request_id='choose-plan', status='does_not_proceed',
                                                   choice=choice, consequence=chosen['consequence']))
                with self.assertRaisesRegex(ValueError, choice):
                    self.append('handoff_claimed', acceptance, 'Archive', claim, choice)

    def test_confirmation_checks_the_offered_choice_time_and_source(self):
        acceptance, claim = self.accepted_handoff()
        proposed = approval_payload('plan', 'direction')
        proposed['options'] = [{'choice': 'compare', 'consequence': 'Compare the alternatives.', 'proceeds': False}]
        proposed['recommendation'] = 'compare'
        request = self.created('approval_requested', self.freeze('plan'), 'Coordinator', proposed)
        receipt = execution_payload('compare')
        args = ('execution_receipted', request, 'Coordinator')
        for change in ({'choice': 'approve'}, {'confirmed_at': '2026-01-02T11:15:00'},
                       {'confirmed_at': '2026-02-30T09:00:00Z'}, {'human_quote': ['yes']}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.append(*args, dict(receipt, confirmation=dict(receipt['confirmation'], **change)),
                            actor_source='execution_session')
        for source, identity in (('local_page', 'unverified'), ('cli', 'unverified'),
                                 ('execution_session', 'verified')):
            with self.subTest(source=source, identity=identity), self.assertRaises(ValueError):
                self.append(*args, receipt, actor_source=source, identity_status=identity)
        self.assertEqual(self.records('execution_receipted'), [])
        self.created(*args, receipt, actor_source='execution_session')
        with self.assertRaisesRegex(ValueError, 'plan'):
            self.append('handoff_claimed', acceptance, 'Archive', claim)

    def test_legacy_push_and_its_original_receipt_can_be_completed_without_rewriting_history(self):
        acceptance, claim = self.accepted_handoff()
        frozen = self.freeze('push')
        payload = dict(approval_payload('push', 'push'), options=['approve', 'reject'])
        del payload['question']
        request = self.record_fixture('approval_requested', frozen, 'Coordinator', payload)
        outcome = dict(execution_ref='result.md', outcome='Consultation recorded')
        original = write_recorded_approval(self.project, TASK, 'execution_receipted', request, 'Coordinator',
                                           outcome, actor_source='execution_session', identity_status='unverified')
        with self.assertRaisesRegex(ValueError, 'push'):
            self.append('handoff_claimed', acceptance, 'Archive', claim)
        args = ('execution_receipted', request, 'Coordinator')
        legacy = self.append(*args, execution_payload(), actor_source='execution_session')
        self.assertEqual(legacy['status'], 'created')
        with self.assertRaisesRegex(ValueError, 'push'):
            self.append('handoff_claimed', acceptance, 'Archive', claim)
        self.freeze('renew-push')
        replacement = self.created('approval_requested', request, 'Coordinator',
                                   approval_payload('renew-push', 'external_commitment'))
        complete = self.append('execution_receipted', replacement, 'Coordinator', execution_payload(),
                               actor_source='execution_session')
        self.assertEqual(complete['status'], 'created')
        self.created('handoff_claimed', acceptance, 'Archive', claim)
        replay = self.cli_json('execution-receipt', '--project', self.project, '--task-id', TASK,
                               '--responds-to', request, '--base-rev', original['base_rev'],
                               '--actor-role', 'Coordinator', '--payload', json.dumps(outcome))
        self.assertEqual((replay['status'], replay['receipt']), ('duplicate', original))
        self.assertEqual(self.records('execution_receipted'), [original, legacy['receipt'], complete['receipt']])

    def test_replaying_an_unbound_extension_on_an_old_receipt_cannot_create_an_approval(self):
        acceptance, claim = self.accepted_handoff()
        request = self.request_approval('choose-direction')
        payload = execution_payload()
        old = write_recorded_approval(self.project, TASK, 'execution_receipted', request, 'Coordinator', payload,
                                      actor_source='execution_session', identity_status='unverified')
        retry = self.append('execution_receipted', request, 'Coordinator', payload, actor_source='execution_session')
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', old))
        self.assertEqual(self.records('execution_receipted'), [old])
        with self.assertRaisesRegex(ValueError, 'choose-direction'):
            self.append('handoff_claimed', acceptance, 'Archive', claim)

    def test_request_winning_a_claim_race_blocks_retry(self):
        acceptance, claim = self.accepted_handoff()
        case = 'choose-plan'
        head = self.freeze(case)
        write_slot = events._write_slot

        def request_wins(directory, record):
            if record['type'] == 'handoff_claimed':
                self.created('approval_requested', head, 'Coordinator', approval_payload(case, 'direction'))
            return write_slot(directory, record)

        with patch.object(events, '_write_slot', request_wins):
            lost = self.append('handoff_claimed', acceptance, 'Archive', claim)
        self.assertEqual(lost['status'], 'conflict')
        self.assertIn(case, lost['error'])
        with self.assertRaisesRegex(ValueError, case):
            self.append('handoff_claimed', acceptance, 'Archive', claim)
        self.assertEqual(self.records('handoff_claimed'), [])

    def test_unlisted_actions_cannot_open_change_or_replay_a_handoff(self):
        blocked = ('publish', 'pay', 'send_email', 'remove', 'ExternalSend', 'unlisted')

        def reject(kind, parent, actor, payload):
            for action in blocked:
                with self.subTest(kind=kind, action=action):
                    with self.assertRaises(ValueError) as error:
                        self.append(kind, parent, actor, dict(payload, action=action))
                    self.assertIn('request', str(error.exception).lower())
                    self.assertIn('execution', str(error.exception).lower())

        _, _, receipt, decision = self.pending_acceptance('passed')
        reject('acceptance_decided', receipt, 'Editor', decision)
        accepted = self.append('acceptance_decided', receipt, 'Editor', decision)['receipt']
        claim = {'receiver_role': 'Archive', 'handoff_id': events.handoff_id(accepted)}
        result = {'result_ref': 'result.md'}
        reject('handoff_claimed', accepted['event_id'], 'Archive', claim)
        with self.assertRaises(ValueError):
            self.append('handoff_claimed', accepted['event_id'], 'Archive', dict(claim, action='revise'))
        claimed = self.created('handoff_claimed', accepted['event_id'], 'Archive', claim)
        reject('followup_completed', claimed, 'Archive', result)
        self.created('followup_completed', claimed, 'Archive', result)
        reject('handoff_claimed', accepted['event_id'], 'Archive', claim)
        reject('followup_completed', claimed, 'Archive', result)
        self.assertEqual(len(self.records('handoff_claimed')), 1)
        self.assertEqual(len(self.records('followup_completed')), 1)

    def test_an_old_external_claim_can_be_retrieved_without_authorizing_completion(self):
        _, _, receipt, decision = self.pending_acceptance('passed')
        # Simulate the records a client could commit before the internal list was fixed.
        with patch.object(events, 'INTERNAL_ACTIONS', events.INTERNAL_ACTIONS | {'publish'}):
            accepted = self.append('acceptance_decided', receipt, 'Editor',
                                   dict(decision, action='publish'))['receipt']
            claim = {'receiver_role': 'Archive', 'handoff_id': events.handoff_id(accepted)}
            claimed = self.created('handoff_claimed', accepted['event_id'], 'Archive', claim)
        retry = self.append('handoff_claimed', accepted['event_id'], 'Archive', claim)
        self.assertEqual((retry['status'], retry['receipt']['event_id']), ('duplicate', claimed))
        with self.assertRaises(ValueError):
            self.append('followup_completed', claimed, 'Archive', {'result_ref': 'result.md'})
        self.assertEqual(self.records('followup_completed'), [])

    def test_corrupt_json_hash_or_missing_link_is_local_to_one_task(self):
        for damage in ('bad-json', 'bad-hash', 'gap'):
            with self.subTest(damage=damage):
                dispatch = self.dispatch(damage)
                self.deliver(dispatch, damage)
                chain = events.read_task(self.project, damage)
                root_event = chain['events'][0]['event_id']
                folder = self.project / 'fleet/events/tasks' / events.task_key(damage)
                slot = folder / (root_event + '.json')
                if damage == 'bad-json':
                    slot.write_bytes(b'{')
                elif damage == 'bad-hash':
                    changed = json.loads(slot.read_text(encoding='utf-8'))
                    changed['payload']['brief_ref'] = 'other-brief.md'
                    slot.write_text(json.dumps(changed), encoding='utf-8')
                else:
                    slot.unlink()
                broken = events.read_task(self.project, damage)
                self.assertTrue(broken['error'])
                self.assertEqual(broken['head'], root_event)
                self.assertEqual(len(broken['events']), 1)
                with self.assertRaises(ValueError):
                    self.append('context_frozen', root_event, 'Coordinator', snapshot('repair'), damage)
        dispatch = self.dispatch()
        self.deliver(dispatch)
        tasks = events.list_tasks(self.project)
        self.assertCountEqual([t['task_id'] for t in tasks if t['error']],
                              ['bad-json', 'bad-hash', 'gap'])
        self.assertEqual([t['task_id'] for t in tasks if not t['error']], [TASK])
        listed = self.cli_json('list', '--project', self.project)['tasks']
        self.assertCountEqual([(t['task_id'], t['head'], t['error']) for t in listed],
                              [(t['task_id'], t['head'], t['error']) for t in tasks])

    def test_blind_input_stops_at_each_pinned_head(self):
        other = 'sources'
        prior = self.freeze('collect', other, note='Original evidence')
        self.freeze('update', other, note='Hidden later evidence')
        dispatch = self.dispatch()
        submitted = self.deliver(dispatch)
        received = self.receive(submitted)
        review = self.review(submitted, 'passed')
        self.freeze('accept', heads={other: prior, TASK: dispatch})
        decision = self.acceptance(review, 'passed')
        decision['reason'] = 'Hidden decision rationale'
        accepted = self.created('acceptance_decided', received, 'Editor', decision)
        self.freeze('consequences', note='Hidden result')
        exported = events.blind_export(self.project, TASK, 'accept')
        exported_cli = self.cli_json('blind-export', '--project', self.project,
                                     '--task-id', TASK, '--case-id', 'accept')
        self.assertEqual(exported_cli, exported)
        self.assertEqual(set(exported), {'before', 'history'})
        self.assertEqual([r['event_id'] for r in exported['history'][other]], [prior])
        self.assertEqual(exported['history'][TASK][-1]['event_id'], dispatch)
        self.assertEqual(exported['before']['criteria']['value'], ['Check the table'])
        unknowns = [entry for entry in exported['before'].values() if entry['value'] is None]
        self.assertTrue(unknowns)
        for entry in unknowns:
            self.assertTrue(entry['unknown_reason'])
            self.assertIn('source_ref', entry)
            self.assertIn('observed_at', entry)
        serialized = json.dumps(exported)
        self.assertIn('Original evidence', serialized)
        for hidden in ('Hidden later evidence', 'Hidden decision rationale', 'Hidden result',
                       submitted, received, review, accepted):
            self.assertNotIn(hidden, serialized)

    def cited_rule(self):
        quote = 'D017: Do not cite rankings in outgoing letters.'
        (self.project / 'decisions.md').write_text('# Decisions\n' + quote + '\n', encoding='utf-8')
        return {'finding': 'Paragraph 2 cites a ranking.', 'path': 'decisions.md', 'line': 2, 'quote': quote}

    def outside_return(self):
        rule = self.cited_rule()
        _, _, receipt, passed = self.pending_acceptance('passed')
        decision = dict(passed, decision='returned', action='revise', next_role='Writer',
                        reason=rule['finding'], rule_violations=[rule])
        return receipt, decision

    def test_return_basis_a_assigned_condition_still_returns(self):
        _, _, receipt, decision = self.pending_acceptance('returned')
        result = self.append('acceptance_decided', receipt, 'Editor', decision)
        self.assertEqual(result['status'], 'created')
        self.assertEqual(result['receipt']['schema_version'], 1)
        self.assertEqual(result['receipt']['payload']['unmet_criteria'], [CRITERION])

    def test_return_basis_b_passed_review_and_omitted_written_rule(self):
        receipt, decision = self.outside_return()
        self.created('acceptance_decided', receipt, 'Editor', decision)
        self.assertEqual(self.records('review_recorded')[0]['payload']['verdict'], 'passed')
        accepted = self.records('acceptance_decided')[0]['payload']
        self.assertEqual(accepted['rule_violations'], decision['rule_violations'])
        self.assertFalse(accepted.get('unmet_criteria'))
        self.assertEqual(self.records('task_dispatched')[0]['payload']['criteria'], [CRITERION])

    def test_return_basis_c_uncited_finding_is_only_a_suggestion(self):
        _, _, receipt, passed = self.pending_acceptance('passed')
        tip = 'I prefer a shorter greeting.'
        attempted = dict(passed, decision='returned', action='revise', next_role='Writer',
                         rule_violations=[{'finding': tip}])
        with self.assertRaisesRegex(ValueError, 'needs finding, path, line and quote'):
            self.append('acceptance_decided', receipt, 'Editor', attempted)
        self.assertEqual(self.records('acceptance_decided'), [])
        self.created('acceptance_decided', receipt, 'Editor', dict(passed, suggestions=[tip]))
        accepted = self.records('acceptance_decided')[0]['payload']
        self.assertEqual((accepted['decision'], accepted['suggestions']), ('passed', [tip]))
        self.assertEqual(events.show_task(self.project, TASK)['revision_criteria'], [CRITERION])

    def test_return_basis_d_mixed_findings_on_the_bilingual_board(self):
        rule = self.cited_rule()
        _, _, receipt, decision = self.pending_acceptance('returned')
        decision.update(rule_violations=[rule], suggestions=['Shorten <greeting>.'])
        self.created('acceptance_decided', receipt, 'Editor', decision)
        board_spec = importlib.util.spec_from_file_location('fleet_board', SCRIPT.with_name('fleet_board.py'))
        board = importlib.util.module_from_spec(board_spec)
        board_spec.loader.exec_module(board)
        for lang, labels in [('zh', ('未达条件', '派单条件以外的理由', '下版建议（不阻断）', '重交适用条件')),
                             ('en', ('Unmet criteria', 'Reason outside assigned criteria',
                                     'Suggestions (non-blocking)', 'Criteria for resubmission'))]:
            page = board.render_view(self.project, 'task', lang, task_id=TASK)
            for value in (*labels, CRITERION, rule['finding'], rule['quote'], 'decisions.md:2', 'Shorten &lt;greeting&gt;.'):
                self.assertIn(value, page)
            self.assertNotIn('<greeting>', page)

    def test_return_basis_missing_source_rejects_entire_return(self):
        receipt, decision = self.outside_return()
        missing = dict(decision['rule_violations'][0], path='absent.md')
        decision['rule_violations'].append(missing)
        decision['unmet_criteria'] = [CRITERION]
        with self.assertRaisesRegex(ValueError, 'cannot read rule source'):
            self.append('acceptance_decided', receipt, 'Editor', decision)
        self.assertEqual(self.records('acceptance_decided'), [])

    def test_return_basis_missing_or_wrong_entry_rejects(self):
        receipt, decision = self.outside_return()
        item = decision['rule_violations'][0]
        for changes in ({'line': 8}, {'line': 1}, {'quote': 'D017: Ban all numbers.'},
                        {'line': True}, {'line': 0}, {'path': '../decisions.md'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.append('acceptance_decided', receipt, 'Editor',
                            dict(decision, rule_violations=[dict(item, **changes)]))
        self.assertEqual(self.records('acceptance_decided'), [])

    def test_return_basis_only_suggestions_cannot_return(self):
        _, _, receipt, passed = self.pending_acceptance('passed')
        tip = 'Use a shorter greeting.'
        decision = dict(passed, decision='returned', reason=tip, unmet_criteria=[], suggestions=[tip])
        with self.assertRaisesRegex(ValueError, 'suggestions cannot block'):
            self.append('acceptance_decided', receipt, 'Editor', decision)
        with self.assertRaisesRegex(ValueError, 'must come from the dispatch criteria'):
            self.append('acceptance_decided', receipt, 'Editor', dict(decision, unmet_criteria=[tip]))
        self.assertEqual(self.records('acceptance_decided'), [])

    def test_return_basis_resubmission_uses_carried_criteria(self):
        receipt, decision = self.outside_return()
        quote = decision['rule_violations'][0]['quote']
        returned = self.created('acceptance_decided', receipt, 'Editor', dict(decision, suggestions=['Shorten it.']))
        self.assertEqual(self.cli_json('show', '--project', self.project, '--task-id', TASK)['revision_criteria'],
                         [CRITERION, quote])
        revised = self.created('delivery_submitted', returned, 'Writer', dict(delivery_payload(), revision='2'))
        received = self.receive(revised)
        review = self.created('review_recorded', revised, 'Reviewer',
                              dict(checks=[{'criterion': CRITERION, 'result': 'passed'},
                                           {'criterion': quote, 'result': 'still cites a ranking'}],
                                   verdict='returned', reviewer='Reviewer', provider='Provider B', review_ref='review.md'))
        self.freeze('accept-v2')
        payload = dict(self.acceptance(review, 'returned', 'accept-v2'), revision='2', unmet_criteria=[quote])
        self.created('acceptance_decided', received, 'Editor', payload)
        self.assertEqual(len(self.records('task_dispatched')), 1)
        self.assertEqual([r['payload']['revision'] for r in self.records('acceptance_decided')], ['1', '2'])

    def test_return_basis_retries_bind_rule_and_suggestions(self):
        receipt, decision = self.outside_return()
        decision['suggestions'] = ['Shorten the greeting.']
        first = self.append('acceptance_decided', receipt, 'Editor', decision)['receipt']
        (self.project / 'decisions.md').write_text('Updated after acceptance.', encoding='utf-8')
        retry = self.append('acceptance_decided', receipt, 'Editor', decision)
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', first))
        for change in ({'suggestions': ['Add a headline.']},
                       {'rule_violations': [dict(decision['rule_violations'][0], finding='Different finding')]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.append('acceptance_decided', receipt, 'Editor', dict(decision, **change))
        self.assertEqual(self.records('acceptance_decided'), [first])

    def test_return_basis_legacy_extension_is_not_a_verified_rule(self):
        _, _, receipt, decision = self.pending_acceptance('returned')
        result = self.append('acceptance_decided', receipt, 'Editor', decision)['receipt']
        # An old writer could persist arbitrary extension fields without binding them in its key.
        slot = self.project / 'fleet/events/tasks' / result['stream_id'] / (result['base_rev'] + '.json')
        result['payload']['rule_violations'] = [{'finding': 'Unaudited old extension'}]
        result.pop('record_hash')
        result['record_hash'] = canonical_hash(result)
        slot.write_bytes(json.dumps(result).encode('utf-8'))
        state = events.show_task(self.project, TASK)
        self.assertIsNone(state['error'])
        self.assertEqual(state['revision_criteria'], [CRITERION])

    def test_acceptance_requires_matching_receipt_review_revision_and_independence(self):
        dispatch = self.dispatch()
        submitted = self.deliver(dispatch)
        received = self.receive(submitted)
        self.freeze('accept')
        with self.assertRaises(ValueError):
            self.append('acceptance_decided', received, 'Editor', self.acceptance('missing', 'passed'))
        review = self.review(submitted, 'passed')
        valid = self.acceptance(review, 'passed')
        for parent, actor, changes in [(submitted, 'Editor', {}), (received, 'Writer', {}),
                                      (received, 'Editor', {'revision': '2'}),
                                      (received, 'Editor', {'decision': 'returned'})]:
            with self.subTest(parent=parent, actor=actor, changes=changes), self.assertRaises(ValueError):
                self.append('acceptance_decided', parent, actor, dict(valid, **changes))
        self.assertEqual(self.records('acceptance_decided'), [])
        self.created('acceptance_decided', received, 'Editor', valid)

    def test_old_receipt_and_review_cannot_accept_the_new_submission(self):
        dispatch, _, old_receipt, decision = self.pending_acceptance('passed')
        (self.project / 'second.txt').write_bytes(b'Revised source text')
        replacement = delivery_payload()
        replacement['artifact_refs'][0]['path'] = 'second.txt'
        second = self.created('delivery_submitted', dispatch, 'Writer', replacement)
        with self.assertRaises(ValueError):
            self.append('acceptance_decided', old_receipt, 'Editor', decision)
        new_receipt = self.receive(second)
        with self.assertRaises(ValueError):
            self.append('acceptance_decided', new_receipt, 'Editor', decision)
        new_review = self.review(second, 'passed')
        self.freeze('accept revised report')
        self.created('acceptance_decided', new_receipt, 'Editor',
                     self.acceptance(new_review, 'passed', case='accept revised report'))
        self.assertEqual(len(self.records('acceptance_decided')), 1)

    def test_review_findings_distinguish_reviews_with_the_same_verdict(self):
        submitted = self.deliver(self.dispatch())
        review = {'checks': [{'criterion': CRITERION, 'result': 'Table incomplete'}],
                  'reviewer': 'Reviewer', 'provider': 'Provider B', 'verdict': 'returned',
                  'review_ref': 'review.md'}
        first = self.created('review_recorded', submitted, 'Reviewer', review)
        review['checks'] = [{'criterion': CRITERION, 'result': 'Table missing its source'}]
        second = self.append('review_recorded', submitted, 'Reviewer', review)
        self.assertEqual(second['status'], 'created')
        self.assertNotEqual(second['receipt']['event_id'], first)
        (self.project / 'review.md').rename(self.project / 'rechecked.md')
        retry = self.append('review_recorded', submitted, 'Reviewer', dict(review, review_ref='rechecked.md'))
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', second['receipt']))
        self.assertEqual(len(self.records('review_recorded')), 2)

    def test_review_requires_the_actual_assigned_provider_even_on_retry(self):
        submitted = self.deliver(self.dispatch())
        review = {'checks': [CRITERION], 'reviewer': 'Reviewer', 'verdict': 'passed', 'review_ref': 'review.md'}
        for attempt in ('first', 'retry'):
            for fields in ({}, {'provider': ''}, {'provider': 'Provider A'}):
                with self.subTest(attempt=attempt, fields=fields), self.assertRaises(ValueError):
                    self.append('review_recorded', submitted, 'Reviewer', dict(review, **fields))
            if attempt == 'first':
                self.created('review_recorded', submitted, 'Reviewer', dict(review, provider='Provider B'))
        records = self.records('review_recorded')
        self.assertEqual([r['payload']['provider'] for r in records], ['Provider B'])

    def test_legacy_reviews_can_be_replayed_and_missing_provider_can_be_documented(self):
        for has_provider, task in ((True, 'tables'), (False, 'figures')):
            with self.subTest(task=task):
                submitted = self.deliver(self.dispatch(task), task)
                received = self.receive(submitted, task)
                self.review(submitted, 'passed', task)
                slot = self.project / 'fleet/events/tasks' / events.task_key(task) / (received + '.json')
                old = json.loads(slot.read_text(encoding='utf-8'))
                payload = old['payload'].copy()
                old['event_id'] = canonical_hash({
                    'schema_version': 1, 'task_id': task, 'type': 'review_recorded',
                    'responds_to': submitted, 'reviewer': 'Reviewer', 'verdict': 'passed',
                    'checks': [CRITERION]})
                if not has_provider:
                    del old['payload']['provider']
                del old['record_hash']
                old['record_hash'] = canonical_hash(old)
                slot.write_text(json.dumps(old), encoding='utf-8')
                self.assertEqual(self.records('review_recorded', task), [old])
                if has_provider:
                    retry = self.append('review_recorded', submitted, 'Reviewer', payload, task)
                    self.assertEqual((retry['status'], retry['receipt']), ('duplicate', old))
                    trusted = old['event_id']
                else:
                    self.freeze('undocumented', task)
                    with self.assertRaises(ValueError):
                        self.append('acceptance_decided', received, 'Editor',
                                    self.acceptance(old['event_id'], 'passed', 'undocumented'), task)
                    trusted = self.created('review_recorded', submitted, 'Reviewer', payload, task)
                    self.assertNotEqual(trusted, old['event_id'])
                self.freeze('accept', task)
                self.created('acceptance_decided', received, 'Editor', self.acceptance(trusted, 'passed'), task)

    def test_external_requests_only_take_execution_session_receipts(self):
        categories = ('external_commitment', 'external_send', 'spend', 'delete', 'push', 'send_email')
        for kind in categories:
            with self.subTest(kind=kind):
                frozen = self.freeze(kind)
                request = self.created('approval_requested', frozen, 'Coordinator', approval_payload(kind, kind))
                for choice in ('approve', 'reject', 'return'):
                    with self.subTest(choice=choice), self.assertRaises(ValueError):
                        self.append('approval_decided', request, 'human', {
                            'choice': choice, 'case_id': kind, 'reason': 'Checked the request'},
                            actor_source='local_page')
                with self.assertRaises(ValueError):
                    self.append('default_applied', request, 'Coordinator', {'action': 'hold'})
                receipt = {'execution_ref': 'result.md', 'outcome': 'Recorded by executor'}
                with self.assertRaises(ValueError):
                    self.append('execution_receipted', request, 'Coordinator', receipt,
                                actor_source='local_page')
                self.created('execution_receipted', request, 'Coordinator', receipt,
                             actor_source='execution_session')
                with self.assertRaises(ValueError):
                    self.append('execution_receipted', request, 'Coordinator', receipt, actor_source='cli')
        self.assertEqual(self.records('approval_decided'), [])
        self.assertEqual(len(self.records('execution_receipted')), len(categories))

    def test_only_human_reserved_requests_can_be_filed_and_none_take_board_decisions(self):
        frozen = self.freeze('scope')
        for kind, role in [('internal_review_only', 'human'), ('research', 'human'), ('', 'human'),
                           ('direction', 'Reviewer')]:
            with self.subTest(kind=kind, role=role), self.assertRaises(ValueError):
                self.append('approval_requested', frozen, 'Coordinator', approval_payload('scope', kind, role))
        request = self.created('approval_requested', frozen, 'Coordinator', approval_payload('scope', 'direction'))
        answer = dict(case_id='scope', choice='approve', reason='Adopt this scope')
        for source in ('local_page', 'cli', 'execution_session'):
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.append('approval_decided', request, 'human', answer, actor_source=source)
        self.assertEqual(self.records('approval_decided'), [])

    def test_request_needs_its_own_question_reason_and_distinct_explained_choices(self):
        frozen = self.freeze('scope')
        request = approval_payload('scope', 'direction')
        bad_fields = [
            {'question': None}, {'question': '  '}, {'question': 'An update'},
            {'question': '??'}, {'question': '……？'}, {'question': 'First? Second?'},
            {'question': 'Which scope\nshould we adopt?'},
            {'options': []}, {'options': ['approve', 'return']},
            {'options': [{'choice': '', 'consequence': 'Keep the plan.', 'proceeds': False}]},
            {'options': [{'choice': 'approve', 'proceeds': True}]},
            {'options': [{'choice': 'approve', 'consequence': ' ', 'proceeds': True}]},
            {'options': request['options'] * 2},
            {'options': [request['options'][0], dict(request['options'][0], choice=' approve ')]},
            {'recommendation': 'missing'}, {'recommendation': {}}, {'reason': ' '},
        ]
        for fields in bad_fields:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.append('approval_requested', frozen, 'Coordinator', dict(request, **fields))
        valid, second = request['options'][:2]
        undeclared = {key: value for key, value in second.items() if key != 'proceeds'}
        for bad in [undeclared] + [dict(second, proceeds=value) for value in (None, 0, 1, 'false', 'true')]:
            with self.subTest(option=bad), self.assertRaisesRegex(ValueError, 'proceeds'):
                self.append('approval_requested', frozen, 'Coordinator', dict(request, options=[valid, bad]))
        with self.assertRaises(ValueError):
            self.append('approval_requested', frozen, 'Coordinator', {k: v for k, v in request.items()
                                                                       if k != 'question'})
        request['question'] = '项目是否采用拟议方向？'
        first = self.append('approval_requested', frozen, 'Coordinator', request)
        self.assertEqual(first['status'], 'created')
        retry = self.append('approval_requested', frozen, 'Coordinator', request)
        self.assertEqual((retry['status'], retry['receipt']), ('duplicate', first['receipt']))
        for fields in ({'recommendation': []}, {'action_class': []}, {'options': [{}]}):
            with self.subTest(stale=fields), self.assertRaises(ValueError):
                events.append_event(self.project, TASK, 'approval_requested', frozen, frozen,
                                    'Coordinator', dict(request, **fields))
        for changed in ({'question': 'Should the project change its scope?'},
                        {'options': [dict(request['options'][0], proceeds=False), *request['options'][1:]]},
                        {'options': [dict(request['options'][0], consequence='End the current plan.'),
                                     *request['options'][1:]]}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.append('approval_requested', frozen, 'Coordinator', dict(request, **changed))
        self.assertEqual(len(self.records('approval_requested')), 1)

    def test_old_routine_and_nonhuman_requests_are_read_only_and_do_not_block_handoff(self):
        acceptance, claim = self.accepted_handoff()
        for kind, role in (('internal_review_only', 'human'), ('external_send', 'Reviewer')):
            frozen = self.freeze(kind)
            old = dict(approval_payload(kind, kind, role), options=['approve', 'reject', 'return'])
            if role == 'human':
                del old['question']
            record = write_recorded_approval(self.project, TASK, 'approval_requested', frozen, 'Coordinator', old)
            request = record['event_id']
            retry = self.cli_json('request', '--project', self.project, '--task-id', TASK, '--base-rev', frozen,
                                  '--responds-to', frozen, '--actor-role', 'Coordinator', '--payload', json.dumps(old))
            self.assertEqual((retry['status'], retry['receipt']), ('duplicate', record))
            with self.assertRaises(ValueError):
                self.append('approval_requested', frozen, 'Coordinator', dict(old, request_id='another-request'))
            with self.assertRaises(ValueError):
                self.append('approval_decided', request, 'human', dict(
                    case_id=kind, choice='approve', reason='Reviewed the brief'), actor_source='local_page')
            if role == 'human':
                answer = dict(case_id=kind, choice='approve', reason='Reviewed the brief')
                decided = write_recorded_approval(self.project, TASK, 'approval_decided', request, 'human', answer,
                                                  actor_source='local_page', identity_status='unverified')
                replay = self.append('approval_decided', request, 'human', answer, actor_source='local_page')
                self.assertEqual((replay['status'], replay['receipt']), ('duplicate', decided))
                with self.assertRaises(ValueError):
                    self.append('approval_decided', request, 'human', dict(answer, choice='reject'),
                                actor_source='local_page')
        self.assertEqual(len(self.records('approval_requested')), 2)
        self.created('handoff_claimed', acceptance, 'Archive', claim)

    def test_legacy_external_request_key_and_missing_metadata_still_verify(self):
        acceptance, claim = self.accepted_handoff()
        frozen = self.freeze('send')
        old = dict(approval_payload('send', 'external_send'), options=['approve', 'reject'])
        del old['question']
        self.record_fixture('approval_requested', frozen, 'Coordinator', old, actor_source='cli')
        with self.assertRaisesRegex(ValueError, r'send \(pending\)'):
            self.append('handoff_claimed', acceptance, 'Archive', claim)
        record = self.records('approval_requested')[0]
        self.assertNotIn('identity_status', record)
        slot = self.project / 'fleet/events/tasks' / events.task_key(TASK) / (frozen + '.json')
        del record['actor_source']
        slot.write_bytes(json.dumps(record).encode('utf-8'))
        self.assertIn('record_hash mismatch', events.read_task(self.project, TASK)['error'])

    def test_only_predeclared_safe_defaults_apply_after_due_time(self):
        expired = '2000-01-01T00:00:00+00:00'
        future = '9999-01-01T00:00:00+00:00'
        cases = [('due', expired, 'hold', 'hold'), ('early', future, 'hold', 'hold'),
                 ('different', expired, 'escalate', 'hold'), ('unsafe', expired, 'delete', 'delete')]
        for name, due, declared, attempted in cases:
            with self.subTest(case=name):
                frozen = self.freeze(name)
                request = approval_payload(name, 'direction')
                request.update(due_at=due, default_action=declared)
                parent = self.created('approval_requested', frozen, 'Coordinator', request)
                if name == 'due':
                    self.created('default_applied', parent, 'Coordinator', {'action': attempted})
                    with self.assertRaises(ValueError):
                        self.append('approval_decided', parent, 'human', {
                            'case_id': name, 'choice': 'approve', 'reason': 'Checked the request'},
                            actor_source='local_page')
                else:
                    with self.assertRaises(ValueError):
                        self.append('default_applied', parent, 'Coordinator', {'action': attempted})
        self.assertEqual(len(self.records('default_applied')), 1)

    def test_timestamp_grammar_applies_to_events_observations_and_requests(self):
        invalid = '2026-01-02T09:00:00+0000'
        for stamp in (invalid, '2026-01-02 09:00:00Z', '2026-01-02T09:00:00',
                      '2026-02-30T09:00:00Z', '2026-01-02T09:00:00+00:60'):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                self.append('context_frozen', None, 'Coordinator', snapshot('assign'), occurred_at=stamp)
        evidence = snapshot('assign')
        evidence['before']['criteria']['observed_at'] = invalid
        with self.assertRaises(ValueError):
            self.append('context_frozen', None, 'Coordinator', evidence)
        evidence['before']['criteria']['observed_at'] = '2026-01-01T09:00:00.1-02:30'
        frozen = self.created('context_frozen', None, 'Coordinator', evidence,
                              occurred_at='2026-01-02T09:00:00.123456789Z')
        request = approval_payload('assign', 'direction')
        with self.assertRaises(ValueError):
            self.append('approval_requested', frozen, 'Coordinator', dict(request, due_at=invalid))
        parent = self.created('approval_requested', frozen, 'Coordinator',
                              dict(request, due_at='2026-01-02T09:00:00.12+08:00'))
        with self.assertRaises(ValueError):
            self.append('approval_requested', frozen, 'Coordinator', dict(request, due_at=invalid))
        with self.assertRaises(ValueError):
            self.append('context_frozen', None, 'Coordinator', evidence, occurred_at=invalid)
        self.created('default_applied', parent, 'Coordinator', {'action': 'hold'})
        self.assertIsNone(events.read_task(self.project, TASK)['error'])

    def test_replay_rejects_compact_timezone_even_with_valid_hash(self):
        self.freeze('assign')
        slot = self.project / 'fleet/events/tasks' / events.task_key(TASK) / 'root.json'
        record = json.loads(slot.read_text(encoding='utf-8'))
        del record['record_hash']
        record['recorded_at'] = '2026-01-02T09:00:00+0000'
        record['record_hash'] = canonical_hash(record)
        slot.write_text(json.dumps(record), encoding='utf-8')
        broken = events.read_task(self.project, TASK)
        self.assertTrue(broken['error'])
        self.assertEqual((broken['head'], broken['events']), ('root', []))

    def test_dispatch_checks_frozen_authorization_and_independent_provider(self):
        for label, change, actor in [('inactive', {'effective': False}, 'Coordinator'),
                                     ('same-provider', {'reviewer_provider': 'Provider A'}, 'Coordinator'),
                                     ('no-effort', {'effort': ''}, 'Coordinator'),
                                     ('wrong-role', {}, 'Writer')]:
            with self.subTest(case=label):
                payload = snapshot('assign')
                payload['before']['dispatch_policy']['value'].update(change)
                frozen = self.created('context_frozen', None, 'Coordinator', payload, label)
                with self.assertRaises(ValueError):
                    self.append('task_dispatched', frozen, actor, dispatch_payload(), label)

    def test_run_failure_is_recordable_and_does_not_create_a_delivery(self):
        dispatch = self.dispatch()
        run = {'run_id': 'draft', 'provider': 'Provider A', 'model': 'General model',
               'effort': 'high', 'log_ref': 'run.log'}
        started = self.created('run_started', dispatch, 'Writer', run)
        finished = dict(run, exit_status=1, outcome='Source file unreadable')
        self.created('run_finished', started, 'Writer', finished)
        self.assertEqual(self.records('run_finished')[0]['payload']['exit_status'], 1)
        self.assertEqual(self.records('delivery_submitted'), [])

    def test_cli_codes_and_absent_decision_command(self):
        payload = self.project / 'snapshot.json'
        payload.write_text(json.dumps(snapshot('assign')), encoding='utf-8')
        common = ['--project', self.project, '--task-id', TASK, '--actor-role', 'Coordinator',
                  '--payload-file', payload]
        first = self.cli('freeze', *common, '--base-rev', 'root')
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(len(first.stdout.splitlines()), 1)
        self.assertEqual(json.loads(first.stdout)['status'], 'created')
        head = json.loads(first.stdout)['receipt']['event_id']
        payload.write_text(json.dumps(snapshot('second')), encoding='utf-8')
        clash = self.cli('freeze', *common, '--base-rev', 'root', '--responds-to', head)
        self.assertEqual(clash.returncode, 3, clash.stdout + clash.stderr)
        self.assertEqual(len(clash.stdout.splitlines()), 1)
        self.assertEqual(json.loads(clash.stdout)['current_rev'], head)
        bad = self.cli('freeze', *common, '--base-rev', head)
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(len(bad.stdout.splitlines()), 1)
        self.assertEqual(json.loads(bad.stdout)['status'], 'error')
        for command in ('approval-decided', 'approval_decided', 'approve', 'decide'):
            rejected = self.cli_json(command, code=2)
            self.assertEqual(rejected['status'], 'error')
            self.assertIn('invalid choice', rejected['error'])

    def test_installer_copies_script_to_both_hosts_and_preserves_conflict(self):
        command = [sys.executable, '-I', '-B', str(ROOT / 'install.py'),
                   '--project', str(self.project)]
        installed = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=30)
        self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
        copies = [self.project / host / 'skills/fleet-chart/scripts/fleet_events.py'
                  for host in ('.agents', '.claude')]
        for path in copies:
            self.assertEqual(path.read_bytes(), SCRIPT.read_bytes())
        copies[1].write_bytes(b'Local version\n')
        again = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=30)
        self.assertNotEqual(again.returncode, 0)
        self.assertEqual(copies[1].read_bytes(), b'Local version\n')


if __name__ == '__main__':
    unittest.main()
