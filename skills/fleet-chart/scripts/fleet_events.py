#!/usr/bin/env python3
"""Append and replay local fleet task events (Python 3.9+)."""
import argparse
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import tempfile


SCHEMA_VERSION = 1
ROOT = 'root'
INTERNAL_ACTIONS = frozenset(('archive', 'revise', 'reassign', 'review', 'prepare', 'hold',
                              'escalate', 'record'))
HANDOFF_EVENTS = ('acceptance_decided', 'handoff_claimed', 'followup_completed')
HASH_RE = re.compile(r'[0-9a-f]{64}')
TIMESTAMP_RE = re.compile(r'([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})'
                          r'(?:\.([0-9]+))?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])')
BEFORE_FIELDS = ('candidates', 'criteria', 'exclusions', 'artifacts', 'rules', 'quota', 'queue')


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def task_key(task_id):
    if not isinstance(task_id, str) or not task_id.strip():
        raise ValueError('task_id must be a nonempty string')
    return hashlib.sha256(task_id.encode('utf-8')).hexdigest()


def _timestamp_key(value):
    match = TIMESTAMP_RE.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError('expected YYYY-MM-DDTHH:MM:SS with optional fractional seconds and Z or ±HH:MM')
    second, fraction, offset = match.groups()
    # Parse only the form supported on 3.9; compare all fractional digits without rounding.
    stamp = datetime.fromisoformat(second + ('+00:00' if offset == 'Z' else offset))
    return stamp, (fraction or '').rstrip('0')


def valid_timestamp(value):
    try:
        _timestamp_key(value)
    except (ValueError, OverflowError):
        return False
    return True


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate JSON object key')
    return result


def _sync_directory(directory):
    if os.name != 'nt':
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _check_store_path(path):
    # Fixed store names may not redirect a reader or writer into another tree.
    if path.resolve() != path:
        raise ValueError('event store path is redirected: ' + path.name)


def _ensure_task_directory(project, key):
    current = project
    for name in ('fleet', 'events', 'tasks', key):
        child = current / name
        _check_store_path(child)
        try:
            child.mkdir()
        except FileExistsError:
            if not child.is_dir():
                raise ValueError('expected event directory: ' + child.name)
        # A competing writer may have created this name and died before syncing it.
        _sync_directory(current)
        current = child
    return current


def _write_temp(handle, data):
    handle.write(data)
    handle.flush()
    os.fsync(handle.fileno())


def _publish_slot(tmp, slot):
    if os.name == 'nt':
        os.rename(tmp, slot)
    else:
        os.link(tmp, slot)


def _write_slot(directory, record):
    data = canonical_bytes(record) + b'\n'
    fd, name = tempfile.mkstemp(prefix='.event-', suffix='.tmp', dir=directory)
    tmp = Path(name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            _write_temp(handle, data)
        try:
            _publish_slot(tmp, directory / (record['base_rev'] + '.json'))
        except FileExistsError:
            return False
        _sync_directory(directory)
        return True
    finally:
        tmp.unlink(missing_ok=True)


def _load_slot(path, key, seen):
    _check_store_path(path)
    if not path.is_file():
        raise ValueError('missing event slot ' + path.name)
    with path.open(encoding='utf-8') as handle:
        record = json.load(handle, object_pairs_hook=_unique_keys)
    if not isinstance(record, dict):
        raise ValueError('event must be an object')
    stored_hash = record.pop('record_hash')
    if stored_hash != digest(record):
        raise ValueError('record_hash mismatch')
    record['record_hash'] = stored_hash
    if type(record['schema_version']) is not int or record['schema_version'] != SCHEMA_VERSION:
        raise ValueError('unsupported schema_version')
    if task_key(record['task_id']) != key or record['stream_id'] != key:
        raise ValueError('incorrect task stream')
    if record['base_rev'] != path.stem:
        raise ValueError('incorrect base_rev for slot')
    response = record['responds_to']
    if (seen and response not in seen) or (not seen and response is not None):
        raise ValueError('broken responds_to')
    if not all(valid_timestamp(record[name]) for name in ('occurred_at', 'recorded_at')):
        raise ValueError('events require timezone-aware timestamps')
    if not all(isinstance(record[name], str) and record[name].strip()
               for name in ('actor_role', 'actor_source', 'identity_status', 'type')):
        raise ValueError('invalid event metadata')
    if not isinstance(record['payload'], dict):
        raise ValueError('payload must be an object')
    _check_payload_times(record['type'], record['payload'])
    expected_id = _record_event_id(record)
    if expected_id != record['event_id'] and record['type'] == 'review_recorded':
        # Earlier reviews omitted the provider from their key, even when they recorded it.
        expected_id = _record_event_id(record, legacy_review=True)
    if record['event_id'] in seen or record['event_id'] != expected_id:
        raise ValueError('repeated or incorrect event_id')
    return record


def _read_stream(directory, task_id=None):
    state = dict(task_id=task_id, task_key=directory.name, head=ROOT, events=[], error=None)
    try:
        _check_store_path(directory)
        try:
            slots = {path.name for path in directory.iterdir() if path.name.endswith('.json')}
        except FileNotFoundError:
            return state
        seen = set()
        # Enumerate names once. A live writer can append after this snapshot.
        while slots:
            name = state['head'] + '.json'
            record = _load_slot(directory / name, directory.name, seen)
            slots.discard(name)
            state['events'].append(record)
            state['task_id'] = record['task_id']
            state['head'] = record['event_id']
            seen.add(record['event_id'])
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, IndexError, AttributeError) as exc:
        state['error'] = '{}: {}'.format(state['head'] + '.json', exc)
    return state


def read_task(project, task_id):
    directory = Path(project).resolve() / 'fleet' / 'events' / 'tasks' / task_key(task_id)
    return _read_stream(directory, task_id)


def list_tasks(project):
    directory = Path(project).resolve() / 'fleet' / 'events' / 'tasks'
    _check_store_path(directory)
    try:
        entries = sorted(directory.iterdir())
    except FileNotFoundError:
        return []
    tasks = []
    for entry in entries:
        if HASH_RE.fullmatch(entry.name):
            state = _read_stream(entry)
            if state['events'] or state['error']:
                tasks.append(state)
    return tasks


def _prior_result(state, event_id, base_rev, directory, event_type, responds_to, payload):
    if state['error']:
        raise ValueError('task stream is damaged: ' + state['error'])
    events = state['events']
    for record in events:
        same_review = event_type == record['type'] == 'review_recorded' and _record_event_id(record) == event_id
        if record['event_id'] == event_id or same_review:
            break
    else:
        record = None
    stale = state['head'] != base_rev
    if record is None and not stale:
        return None
    if event_type == 'handoff_claimed':
        message = _claim_block_reason(events)
        if message:
            if stale:
                return dict(status='conflict', code=409, current_rev=state['head'], error=message)
            raise ValueError(message)
    if event_type in HANDOFF_EVENTS:
        _check_handoff_actions(events, event_type, responds_to, payload)
    if record is None:
        return dict(status='conflict', code=409, current_rev=state['head'])
    if record['type'] in HANDOFF_EVENTS:
        _check_handoff_actions(events, record['type'], record['responds_to'], record['payload'])
    # A writer can die immediately after link() and before its directory fsync.
    _sync_directory(directory)
    return dict(status='duplicate', receipt=record, current_rev=state['head'])


def normalize_snapshot(payload):
    before = payload.get('before')
    if not isinstance(before, dict):
        raise ValueError('before must be an object of observations')
    for name in BEFORE_FIELDS:
        before.setdefault(name, dict(value=None, unknown_reason='No observation was recorded.'))
    for name, entry in before.items():
        if not name.strip() or not isinstance(entry, dict) or 'value' not in entry:
            raise ValueError('each before entry needs a name and value')
        if entry['value'] is None:
            reason = entry.get('unknown_reason')
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError('unknown observation needs unknown_reason: ' + name)
            entry.setdefault('source_ref', None)
            entry.setdefault('observed_at', None)
        source = entry.get('source_ref')
        if entry['value'] is not None or source is not None:
            if not isinstance(source, str) or not source.strip():
                raise ValueError('observation needs source_ref: ' + name)
    return payload


def _check_payload_times(event_type, payload):
    if event_type == 'approval_requested':
        due = payload['due_at']
        if due is not None and not valid_timestamp(due):
            raise ValueError('due_at needs a timestamp ending in Z or ±HH:MM')
    elif event_type == 'context_frozen':
        for name, entry in payload['before'].items():
            when = entry.get('observed_at')
            if (entry['value'] is not None or when is not None) and not valid_timestamp(when):
                raise ValueError('observed_at needs a timestamp ending in Z or ±HH:MM: ' + name)


def history_prefix(events, head):
    if head == ROOT:
        return []
    for index, event in enumerate(events):
        if event['event_id'] == head:
            return events[:index + 1]
    raise ValueError('visible head is outside the verified history: ' + str(head))


def validate_snapshot(project, events, payload, occurred_at):
    case_id = payload.get('case_id')
    if not isinstance(case_id, str) or not case_id.strip():
        raise ValueError('a snapshot needs a case_id')
    if any(e['type'] == 'context_frozen' and e['payload']['case_id'] == case_id for e in events):
        raise ValueError('case_id already has a frozen snapshot')
    heads = payload.get('visible_heads')
    if not isinstance(heads, dict):
        raise ValueError('visible_heads must map task IDs to the observed heads')
    cutoff = min(_timestamp_key(datetime.now(timezone.utc).isoformat()), _timestamp_key(occurred_at))
    for entry in payload['before'].values():
        when = entry['observed_at']
        if when and _timestamp_key(when) > cutoff:
            raise ValueError('observation is dated after the freeze')
    for task_id, head in heads.items():
        if events and events[0]['task_id'] == task_id:
            history_prefix(events, head)
        else:
            history_prefix(read_task(project, task_id)['events'], head)


def blind_export(project, task_id, case_id):
    state = read_task(project, task_id)
    snapshot = next((event['payload'] for event in state['events']
                     if event['type'] == 'context_frozen' and event['payload']['case_id'] == case_id), None)
    if snapshot is None:
        raise ValueError('no trusted snapshot for this case')
    history = {}
    for stream, head in snapshot['visible_heads'].items():
        other = state if stream == task_id else read_task(project, stream)
        history[stream] = history_prefix(other['events'], head)
    return dict(before=snapshot['before'], history=history)


def _validate_envelope(event_type, responds_to, base_rev, actor_role, actor_source, identity_status, payload):
    if not all(isinstance(value, str) and value.strip()
               for value in (actor_role, actor_source, identity_status, event_type)):
        raise ValueError('actor_role, actor_source, identity_status and type must be nonempty')
    if event_type == 'approval_decided':
        if (actor_role, actor_source, identity_status) != ('human', 'local_page', 'unverified'):
            raise ValueError('approval decisions require a local human review session')
    elif actor_source == 'local_page':
        raise ValueError('local_page may only record an approval decision')
    if event_type == 'execution_receipted' and actor_source != 'execution_session':
        raise ValueError('an execution-session receipt is required')
    if not isinstance(base_rev, str) or (base_rev != ROOT and not HASH_RE.fullmatch(base_rev)):
        raise ValueError('base_rev must be root or an event ID')
    if responds_to is not None and not (isinstance(responds_to, str) and HASH_RE.fullmatch(responds_to)):
        raise ValueError('responds_to must be null or an event ID')
    if not isinstance(payload, dict):
        raise ValueError('payload must be an object')


def append_event(project, task_id, event_type, responds_to, base_rev, actor_role, payload, *,
                 actor_source='cli', identity_status='unverified', occurred_at=None, roots=None):
    project = Path(project).resolve()
    key = task_key(task_id)
    if not project.is_dir():
        raise ValueError('project directory does not exist')
    _validate_envelope(event_type, responds_to, base_rev, actor_role, actor_source, identity_status, payload)
    if occurred_at is not None and not valid_timestamp(occurred_at):
        raise ValueError('occurred_at needs a timestamp ending in Z or ±HH:MM')
    directory = project / 'fleet' / 'events' / 'tasks' / key
    state = _read_stream(directory, task_id)
    if event_type == 'review_recorded':
        _text(payload.get('provider'), 'provider')
    reported = event_type == 'delivery_submitted' and _reported_fingerprints(payload)
    try:
        payload = json.loads(canonical_bytes(payload))
        if event_type == 'delivery_submitted' and not reported:
            payload = _read_delivery(project, payload, roots)
        elif event_type == 'context_frozen':
            payload = normalize_snapshot(payload)
        _check_payload_times(event_type, payload)
        event_id = event_key(task_id, event_type, responds_to, actor_role, payload)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError('invalid payload: ' + str(exc)) from exc
    prior = _prior_result(state, event_id, base_rev, directory, event_type, responds_to, payload)
    if prior:
        return prior
    if state['events']:
        if not any(e['event_id'] == responds_to for e in state['events']):
            raise ValueError('responds_to must identify a committed event on this task')
    elif responds_to is not None:
        raise ValueError('the first event must have a null responds_to')
    now = datetime.now(timezone.utc).isoformat()
    when = now if occurred_at is None else occurred_at
    try:
        if reported:
            payload = _read_delivery(project, payload, roots)
        validate_new(project, state['events'], event_type, responds_to, actor_role, payload, roots, when)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError('invalid payload: ' + str(exc)) from exc
    record = dict(schema_version=SCHEMA_VERSION, task_id=task_id, stream_id=key, type=event_type,
                  event_id=event_id, responds_to=responds_to, base_rev=base_rev, occurred_at=when,
                  recorded_at=now, actor_role=actor_role, actor_source=actor_source,
                  identity_status=identity_status, payload=payload)
    record['record_hash'] = digest(record)
    _ensure_task_directory(project, key)
    if _write_slot(directory, record):
        return dict(status='created', receipt=record, current_rev=event_id)
    # Never rebase after a lost race. Only the caller can reassess a different winner.
    latest = _read_stream(directory, task_id)
    prior = _prior_result(latest, event_id, base_rev, directory, event_type, responds_to, payload)
    if prior is None:
        raise ValueError('occupied event slot disappeared')
    return prior


# Keep file locations and audit metadata out of the business identity.
KEY_FIELDS = {
    'context_frozen': ('case_id',),
    'task_dispatched': ('case_id', 'goal', 'assignee', 'reviewer', 'acceptor', 'criteria',
                        'next_role', 'reason', 'item_ids'),
    'run_started': ('run_id', 'provider', 'model', 'effort'),
    'run_finished': ('run_id', 'exit_status', 'outcome'),
    'delivery_received': ('receiver_role',),
    'review_recorded': ('reviewer', 'verdict'),
    'acceptance_decided': ('review_id', 'case_id', 'decision', 'reason', 'next_role', 'action'),
    'approval_requested': ('request_id', 'case_id', 'action_class', 'options', 'recommendation',
                           'reason', 'authorized_role', 'default_action'),
    'approval_decided': ('choice', 'reason', 'case_id'),
    'default_applied': ('action',),
    'handoff_claimed': ('handoff_id', 'receiver_role'),
    'followup_completed': (),
    'execution_receipted': ('outcome',),
}


def _record_event_id(record, *, legacy_review=False):
    return event_key(record['task_id'], record['type'], record['responds_to'], record['actor_role'],
                     record['payload'], legacy_review=legacy_review)


def event_key(task_id, event_type, responds_to, actor_role, payload, *, legacy_review=False):
    key = dict(schema_version=SCHEMA_VERSION, task_id=task_id, type=event_type,
               responds_to=responds_to)
    if event_type == 'delivery_submitted':
        key['items'] = sorted((r['item_id'], r['sha256']) for r in payload['artifact_refs'])
        key['receipt_sha256'] = payload['receipt_sha256']
    elif event_type in KEY_FIELDS:
        for field in KEY_FIELDS[event_type]:
            key[field] = payload[field]
        if event_type == 'acceptance_decided':
            key['acceptor'] = actor_role
            if key['decision'] == 'returned':
                key['unmet_criteria'] = payload['unmet_criteria']
    else:
        raise ValueError('unknown event type: ' + event_type)
    if event_type == 'review_recorded':
        if 'provider' in payload and not legacy_review:
            key['provider'] = payload['provider']
        # A changed finding is a new review even when its overall verdict stays the same.
        key['checks'] = [check if isinstance(check, str) else [check['criterion'], check['result']]
                         for check in payload['checks']]
    return digest(key)


def handoff_id(acceptance):
    payload = acceptance['payload']
    return digest([acceptance['event_id'], payload['next_role'], payload['action'],
                   payload['revision']])


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(field + ' must be a nonempty string')
    return value


def _strings(value, field):
    if not isinstance(value, list) or not value:
        raise ValueError(field + ' must be a nonempty list')
    for item in value:
        _text(item, field)
    if len(set(value)) != len(value):
        raise ValueError(field + ' contains duplicates')
    return value


def _rooted_path(project, ref, roots, *, pinned_root=False):
    if isinstance(ref, str):
        ref = {'path': ref}
    if not isinstance(ref, dict):
        raise ValueError('file reference must have a path')
    root_id = _text(ref.get('root_id', 'project'), 'root_id')
    if root_id == 'project':
        base = project
    elif roots and root_id in roots:
        base = roots[root_id]
    else:
        raise ValueError('unknown original file root: ' + root_id)
    name = _text(ref.get('path'), 'path')
    parts = PureWindowsPath(name)
    if parts.anchor or ':' in name or '..' in parts.parts or parts.is_reserved():
        raise ValueError('file reference must be relative to its registered root')
    registered = Path(base)
    base = registered.resolve(strict=True)
    if pinned_root and base != registered.absolute():
        raise ValueError('registered root was redirected')
    if not base.is_dir():
        raise ValueError('read-only root must be a directory')
    path = (base / name).resolve(strict=True)
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError('file reference is outside its root or is not a regular file')
    return path


def read_original(project, ref, roots=None, *, keep_bytes=0, pinned_root=False, allow_empty=True):
    """Hash one opened original. Keep its exact bytes only if they fit the requested limit (None for all)."""
    path = _rooted_path(project, ref, roots, pinned_root=pinned_root)
    fingerprint = hashlib.sha256()
    data = BytesIO() if keep_bytes != 0 else None
    with path.open('rb') as stream:
        current = _rooted_path(project, ref, roots, pinned_root=pinned_root)
        if current != path or not os.path.samestat(os.fstat(stream.fileno()), current.stat()):
            raise ValueError('original was replaced')
        block = stream.read(1024 * 1024)
        if not block and not allow_empty:
            raise ValueError('empty original: ' + str(path))
        while block:
            fingerprint.update(block)
            if data is not None:
                if keep_bytes is None or data.tell() + len(block) <= keep_bytes:
                    data.write(block)
                else:
                    data = None
            block = stream.read(1024 * 1024)
    return path.name, fingerprint.hexdigest(), data.getvalue() if data is not None else None


def file_sha256(project, ref, roots=None, *, allow_empty=False):
    _, checksum, _ = read_original(project, ref, roots, allow_empty=allow_empty)
    return checksum


def _read_ref(project, ref, roots):
    if isinstance(ref, str):
        ref = {'path': ref}
    if not isinstance(ref, dict):
        raise ValueError('expected a file reference')
    ref = dict(ref)
    ref.setdefault('root_id', 'project')
    _text(ref.get('path'), 'path')
    actual = file_sha256(project, ref, roots)
    if 'sha256' in ref and ref['sha256'] != actual:
        raise ValueError('original fingerprint differs: ' + ref['path'])
    ref['sha256'] = actual
    return ref


def _reported_fingerprints(payload):
    refs = payload.get('artifact_refs')
    return ('receipt_sha256' in payload and isinstance(refs, list) and bool(refs)
            and all(isinstance(ref, dict) and 'sha256' in ref for ref in refs))


def _read_delivery(project, payload, roots):
    refs = payload.get('artifact_refs')
    if not isinstance(refs, list) or not refs:
        raise ValueError('artifact_refs must be a nonempty list')
    refs = [_read_ref(project, ref, roots) for ref in refs]
    for ref in refs:
        _text(ref.get('item_id'), 'item_id')
        ref.setdefault('version', payload['revision'])
    payload['artifact_refs'] = refs
    receipt = _read_ref(project, payload['receipt_ref'], roots)
    if payload.get('receipt_sha256', receipt['sha256']) != receipt['sha256']:
        raise ValueError('inconsistent receipt fingerprint')
    payload.update(receipt_ref=receipt, receipt_sha256=receipt['sha256'])
    return payload


def _latest(events, event_type):
    return next((e for e in reversed(events) if e['type'] == event_type), None)


def _has_reply(events, parent_id, *types):
    return any(e['responds_to'] == parent_id and e['type'] in types for e in events)


def _case_snapshot(events, case_id):
    _text(case_id, 'case_id')
    for event in events:
        if event['type'] == 'context_frozen' and event['payload']['case_id'] == case_id:
            return event
    raise ValueError('case_id must identify a previously frozen context')


def _dispatch_policy(events, dispatch):
    case = _case_snapshot(events, dispatch['case_id'])
    observation = case['payload']['before'].get('dispatch_policy', {})
    policy = observation.get('value')
    if not isinstance(policy, dict) or policy.get('effective') is not True:
        raise ValueError('frozen dispatch_policy must identify an effective authorization')
    _text(observation.get('source_ref'), 'dispatch policy source_ref')
    for field in ('authorized_role', 'assignee_provider', 'reviewer_provider', 'effort'):
        _text(policy.get(field), 'dispatch_policy.' + field)
    if policy['assignee_provider'].strip().casefold() == policy['reviewer_provider'].strip().casefold():
        raise ValueError('independent review requires a different provider')
    return policy


def _validate_dispatch(events, actor, payload):
    if _latest(events, 'task_dispatched'):
        raise ValueError('task already dispatched')
    policy = _dispatch_policy(events, payload)
    if policy['authorized_role'] != actor:
        raise ValueError('actor lacks the frozen dispatch authorization')
    _strings(payload['criteria'], 'criteria')
    _strings(payload['item_ids'], 'item_ids')
    acceptors = payload['acceptor']
    if isinstance(acceptors, str):
        acceptors = [acceptors]
    for role in _strings(acceptors, 'acceptor') + [payload['reviewer']]:
        if role.strip().casefold() == payload['assignee'].strip().casefold():
            raise ValueError('review and acceptance must be independent of the author')


def _validate_run(events, event_type, parent, actor, payload):
    if event_type == 'run_started':
        dispatch = parent['payload']
        if actor != dispatch['assignee']:
            raise ValueError('run must be started by the assigned role')
        decision = _latest(events, 'acceptance_decided')
        if decision and decision['payload']['decision'] == 'passed':
            raise ValueError('task has already passed acceptance')
        policy = _dispatch_policy(events, dispatch)
        if (payload['provider'], payload['effort']) != (policy['assignee_provider'], policy['effort']):
            raise ValueError('run provider or effort differs from the dispatch policy')
        if any(e['type'] == 'run_started' and e['payload']['run_id'] == payload['run_id']
               for e in events):
            raise ValueError('run_id already started')
    else:
        for field in ('run_id', 'provider', 'model', 'effort'):
            if payload[field] != parent['payload'][field]:
                raise ValueError('finished run differs from its start: ' + field)
        if actor != parent['actor_role'] or _has_reply(events, parent['event_id'], 'run_finished'):
            raise ValueError('run already finished or actor differs')
        if type(payload['exit_status']) is not int:
            raise ValueError('exit_status must be an integer')


def _validate_delivery(events, parent, actor, payload):
    dispatch = _latest(events, 'task_dispatched')
    if not dispatch:
        raise ValueError('delivery requires a dispatch')
    decision = _latest(events, 'acceptance_decided')
    if decision and decision['payload']['decision'] != 'returned':
        raise ValueError('accepted task is closed for delivery')
    if parent != (decision or dispatch):
        raise ValueError('delivery must respond to the dispatch or the most recent return')
    if payload.get('author_role', actor) != dispatch['payload']['assignee']:
        raise ValueError('delivery author must be the assigned role')
    items = _strings([ref['item_id'] for ref in payload['artifact_refs']], 'delivery items')
    if not set(items).issubset(dispatch['payload']['item_ids']):
        raise ValueError('delivery item is absent from the frozen list')


def _open_delivery(events, delivery_id):
    delivery = _latest(events, 'delivery_submitted')
    if not delivery or delivery['event_id'] != delivery_id:
        raise ValueError('this delivery has been superseded')
    receipt = next((e for e in events if e['type'] == 'delivery_received'
                    and e['responds_to'] == delivery_id), None)
    if receipt and _has_reply(events, receipt['event_id'], 'acceptance_decided'):
        raise ValueError('acceptance already decided for this delivery')
    return delivery


def _validate_receipt(project, events, parent, actor, payload, roots):
    delivery = _open_delivery(events, parent['event_id'])['payload']
    if actor != payload['receiver_role'] or _has_reply(events, parent['event_id'], 'delivery_received'):
        raise ValueError('receipt already recorded or receiver differs')
    items = {ref['item_id']: ref['sha256'] for ref in delivery['artifact_refs']}
    if set(_latest(events, 'task_dispatched')['payload']['item_ids']) != set(items):
        raise ValueError('delivery lacks required items')
    replacements = {k: payload[k] for k in ('artifact_refs', 'receipt_ref') if k in payload}
    originals = _read_delivery(project, dict(delivery, **replacements), roots)
    if replacements:
        # A receiver may identify relocated bytes while preserving the original submission.
        relocated = originals['artifact_refs']
        if len(relocated) != len(items) or {r['item_id']: r['sha256'] for r in relocated} != items:
            raise ValueError('relocated items must match the submitted items and fingerprints')
        payload.update(artifact_refs=relocated, receipt_ref=originals['receipt_ref'])


def _validate_review(events, parent, actor, payload):
    _open_delivery(events, parent['event_id'])
    dispatch = _latest(events, 'task_dispatched')['payload']
    if actor != dispatch['reviewer'] or actor != payload['reviewer']:
        raise ValueError('review requires the assigned independent reviewer')
    if payload['verdict'] not in ('passed', 'returned') or not isinstance(payload['checks'], list):
        raise ValueError('review requires checks and a passed or returned verdict')
    if not payload['checks']:
        raise ValueError('review checks must contain evidence')
    for check in payload['checks']:
        if isinstance(check, dict):
            _text(check['criterion'], 'check criterion')
            _text(check['result'], 'check result')
        else:
            _text(check, 'check')
    policy = _dispatch_policy(events, dispatch)
    if payload['provider'] != policy['reviewer_provider']:
        raise ValueError('review provider differs from the independent review assignment')


def _matches_internal_action(payload, assigned):
    return (isinstance(assigned, str) and assigned in INTERNAL_ACTIONS
            and payload.get('action', assigned) == assigned
            and payload.get('action_class', assigned) in (assigned, 'internal_review_only'))


def _check_handoff_actions(events, event_type, responds_to, payload):
    # Claims and completions inherit their action even in records written by older clients.
    steps = [payload]
    while event_type != 'acceptance_decided':
        parent = next((e for e in reversed(events) if e['event_id'] == responds_to), None)
        if parent is None or parent['type'] not in RESPONSE_TYPES[event_type]:
            raise ValueError('invalid responds_to for ' + event_type)
        steps.append(parent['payload'])
        event_type, responds_to = parent['type'], parent['responds_to']
    assigned = steps[-1].get('action')
    if not all(_matches_internal_action(step, assigned) for step in steps):
        raise ValueError('handoff action must match an allowed internal assignment; '
                         'external actions require requests and execution-session receipts')


def _validate_acceptance(events, parent, actor, payload):
    _check_handoff_actions(events, 'acceptance_decided', parent['event_id'], payload)
    delivery = _open_delivery(events, parent['responds_to'])
    dispatch = _latest(events, 'task_dispatched')['payload']
    acceptors = dispatch['acceptor']
    if actor not in ([acceptors] if isinstance(acceptors, str) else acceptors):
        raise ValueError('actor is not an assigned acceptor')
    if actor == delivery['payload'].get('author_role', delivery['actor_role']):
        raise ValueError('author cannot accept their own delivery')
    if payload['revision'] != delivery['payload']['revision']:
        raise ValueError('acceptance revision differs from the received delivery')
    review = None
    if payload.get('review_id') is not None:
        review = next((e for e in reversed(events) if e['type'] == 'review_recorded'
                       and e['responds_to'] == delivery['event_id']), None)
        if not review or review['event_id'] != payload['review_id']:
            raise ValueError('review_id must identify the current review of this delivery')
    if payload['decision'] == 'passed':
        if not review or review['payload']['verdict'] != 'passed':
            raise ValueError('acceptance requires a passing independent review of this delivery')
        if not review['payload'].get('provider'):
            raise ValueError('acceptance requires a review with the actual provider recorded')
    elif payload['decision'] == 'returned':
        unmet = _strings(payload['unmet_criteria'], 'unmet_criteria')
        if not set(unmet).issubset(dispatch['criteria']):
            raise ValueError('unmet conditions must come from the dispatch criteria')
    else:
        raise ValueError('decision must be passed or returned')


def _validate_request(events, payload):
    if any(e['type'] == 'approval_requested' and e['payload']['request_id'] == payload['request_id']
           for e in events):
        raise ValueError('request_id must be unique on this task')
    _strings(payload['options'], 'options')
    if payload['default_action'] is not None:
        _text(payload['default_action'], 'default_action')


def _validate_answer(events, event_type, parent, payload):
    request = parent['payload']
    if request['action_class'] != 'internal_review_only' or request['authorized_role'] != 'human':
        raise ValueError('only internal reviews assigned to a human can be decided on the board')
    if _has_reply(events, parent['event_id'], 'approval_decided', 'default_applied', 'execution_receipted'):
        raise ValueError('request is no longer pending')
    if event_type == 'approval_decided':
        if payload['choice'] not in ('approve', 'reject', 'return'):
            raise ValueError('choice must be approve, reject or return')
        if payload['choice'] not in request['options']:
            raise ValueError('choice must be one of the request options')
        if payload['case_id'] != request['case_id']:
            raise ValueError('decision must reference the frozen case shown for this request')
    else:
        if payload['action'] not in ('hold', 'escalate') or payload['action'] != request['default_action']:
            raise ValueError('only the predefined safe default can be applied')
        due = request['due_at']
        if due is None or _timestamp_key(due) > _timestamp_key(datetime.now(timezone.utc).isoformat()):
            raise ValueError('request is not due')


def handoff_approval_blockers(events):
    """Return the task's requests that have not received an explicit approval."""
    answers = {event['responds_to']: event for event in events
               if event['type'] in ('approval_decided', 'default_applied')}
    blockers = []
    for request in events:
        if request['type'] != 'approval_requested':
            continue
        answer = answers.get(request['event_id'])
        status = 'pending'
        if answer is not None:
            if answer['type'] == 'approval_decided':
                status = answer['payload']['choice']
                if status == 'approve':
                    continue
            else:
                status = answer['payload']['action']
        blockers.append(dict(request_id=request['payload']['request_id'], status=status))
    return blockers


def _claim_block_reason(events):
    blockers = handoff_approval_blockers(events)
    if blockers:
        return 'Handoff requires approval of: ' + ', '.join(
            '{request_id} ({status})'.format(**blocker) for blocker in blockers)
    return None


def _validate_handoff(events, event_type, parent, actor, payload):
    if event_type == 'handoff_claimed':
        message = _claim_block_reason(events)
        if message:
            raise ValueError(message)
    _check_handoff_actions(events, event_type, parent['event_id'], payload)
    if _has_reply(events, parent['event_id'], event_type):
        raise ValueError('handoff has already been handled')
    if event_type == 'handoff_claimed':
        assignment = parent['payload']
        if payload['handoff_id'] != handoff_id(parent):
            raise ValueError('handoff_id does not match the acceptance')
        if actor != assignment['next_role'] or actor != payload['receiver_role']:
            raise ValueError('handoff must be claimed by the assigned next role')
    elif actor != parent['payload']['receiver_role']:
        raise ValueError('follow-up must be completed by the claimant')


RESPONSE_TYPES = {
    'task_dispatched': ('context_frozen',),
    'run_started': ('task_dispatched',),
    'run_finished': ('run_started',),
    'delivery_submitted': ('task_dispatched', 'acceptance_decided'),
    'delivery_received': ('delivery_submitted',),
    'review_recorded': ('delivery_submitted',),
    'acceptance_decided': ('delivery_received',),
    'approval_decided': ('approval_requested',),
    'default_applied': ('approval_requested',),
    'handoff_claimed': ('acceptance_decided',),
    'followup_completed': ('handoff_claimed',),
    'execution_receipted': ('approval_requested',),
}

TEXT_FIELDS = {
    'task_dispatched': ('goal', 'brief_ref', 'assignee', 'reviewer', 'next_role', 'reason'),
    'run_started': ('run_id', 'provider', 'model', 'effort', 'log_ref'),
    'run_finished': ('run_id', 'provider', 'model', 'effort', 'log_ref', 'outcome'),
    'delivery_submitted': ('notes_ref',),
    'delivery_received': ('receiver_role',),
    'review_recorded': ('reviewer', 'review_ref'),
    'acceptance_decided': ('case_id', 'reason', 'next_role', 'action'),
    'approval_requested': ('request_id', 'subject_ref', 'action_class', 'recommendation', 'reason',
                           'authorized_role', 'policy_ref'),
    'approval_decided': ('reason',),
    'handoff_claimed': ('receiver_role', 'handoff_id'),
    'followup_completed': ('result_ref',),
    'execution_receipted': ('execution_ref', 'outcome'),
}


def validate_new(project, events, event_type, responds_to, actor_role, payload, roots, occurred_at):
    if event_type == 'context_frozen':
        validate_snapshot(project, events, payload, occurred_at)
        return
    parent = next((e for e in events if e['event_id'] == responds_to), None)
    if parent is None:
        raise ValueError('freeze a context before the first decision')
    if event_type in RESPONSE_TYPES and parent['type'] not in RESPONSE_TYPES[event_type]:
        raise ValueError('invalid responds_to for ' + event_type)
    for field in TEXT_FIELDS.get(event_type, ()):
        _text(payload.get(field), field)
    if event_type in ('delivery_submitted', 'acceptance_decided') and type(payload.get('revision')) is not int:
        _text(payload.get('revision'), 'revision')

    decisions = ('task_dispatched', 'acceptance_decided', 'approval_requested')
    if event_type in decisions:
        snapshot = _case_snapshot(events, payload['case_id'])
        if _timestamp_key(occurred_at) < _timestamp_key(snapshot['occurred_at']):
            raise ValueError('decision predates its frozen context')
        if event_type == 'task_dispatched' and snapshot != parent:
            raise ValueError('dispatch must respond to its own frozen context')
        if any(e['type'] in decisions and e['payload']['case_id'] == payload['case_id'] for e in events):
            raise ValueError('freeze a separate case for each decision')

    if event_type == 'task_dispatched':
        _validate_dispatch(events, actor_role, payload)
    elif event_type in ('run_started', 'run_finished'):
        _validate_run(events, event_type, parent, actor_role, payload)
    elif event_type == 'delivery_submitted':
        _validate_delivery(events, parent, actor_role, payload)
    elif event_type == 'delivery_received':
        _validate_receipt(project, events, parent, actor_role, payload, roots)
    elif event_type == 'review_recorded':
        _validate_review(events, parent, actor_role, payload)
    elif event_type == 'acceptance_decided':
        _validate_acceptance(events, parent, actor_role, payload)
    elif event_type == 'approval_requested':
        _validate_request(events, payload)
    elif event_type in ('approval_decided', 'default_applied'):
        _validate_answer(events, event_type, parent, payload)
    elif event_type in ('handoff_claimed', 'followup_completed'):
        _validate_handoff(events, event_type, parent, actor_role, payload)
    elif event_type == 'execution_receipted':
        if _has_reply(events, parent['event_id'], event_type):
            raise ValueError('execution receipt already recorded for this request')


COMMANDS = {
    'freeze': ('context_frozen', 'case_id, before, visible_heads'),
    'dispatch': ('task_dispatched', 'case_id, goal, brief_ref, assignee, reviewer, acceptor, criteria, '
                 'next_role, reason, item_ids'),
    'start': ('run_started', 'run_id, provider, model, effort, log_ref'),
    'finish': ('run_finished', 'run_id, provider, model, effort, log_ref, exit_status, outcome'),
    'submit': ('delivery_submitted', 'revision, artifact_refs, receipt_ref, notes_ref'),
    'receive': ('delivery_received', 'receiver_role'),
    'review': ('review_recorded', 'checks, review_ref, reviewer, provider, verdict'),
    'accept': ('acceptance_decided', 'review_id, case_id, decision, reason, next_role, action, revision; '
               'include unmet_criteria for a return'),
    'request': ('approval_requested', 'case_id, request_id, subject_ref, action_class, options, '
                'recommendation, reason, authorized_role, policy_ref, due_at, default_action'),
    'claim': ('handoff_claimed', 'handoff_id, receiver_role (optional action must match the assignment)'),
    'complete': ('followup_completed', 'result_ref (optional action must match the assignment)'),
    'execution-receipt': ('execution_receipted', 'execution_ref, outcome'),
}
COMMAND_NOTES = {
    'freeze': 'before maps fact names to {value, source_ref, observed_at}. For an unknown, use '
              '{value: null, unknown_reason: "..."}. visible_heads maps task IDs to event IDs. '
              'For dispatch, record before.dispatch_policy with a sourced value containing '
              'effective (true), authorized_role, assignee_provider, reviewer_provider and effort.',
    'dispatch': 'Respond to the freeze for this case. criteria and item_ids are lists of strings. '
                'Use distinct assignee and reviewer roles and providers.',
    'submit': 'Respond to the dispatch or the return. Each artifact_refs entry identifies an item_id, '
              'path, root_id, version and sha256. Use project-relative paths. A path or {path, root_id} '
              'identifies the receipt. For retries, supply every item sha256 and receipt_sha256 '
              'from the first receipt to recover it even if the files are gone.',
    'review': 'Name the actual review provider. Record each check as text or an object with '
              'criterion and result. Use passed or returned.',
    'accept': 'Respond to the receipt for the current submission. Use passed or returned. '
              'Freeze the evidence for this decision under its own case_id first. '
              'Allowed handoff actions: {}.'.format(', '.join(sorted(INTERNAL_ACTIONS))),
    'request': 'Freeze the request under its own case_id first. An external action is confirmed '
               'in the execution session. Record the result with execution-receipt.',
}


class EventArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def make_parser():
    parser = EventArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name, (event_type, fields) in COMMANDS.items():
        description = 'Payload for {}: {}. {}'.format(event_type, fields, COMMAND_NOTES.get(name, ''))
        command = commands.add_parser(name, help=event_type, description=description)
        add_project_options(command)
        command.add_argument('--actor-role', required=True)
        command.add_argument('--base-rev', required=True, help='head read by the sender, or root')
        command.add_argument('--responds-to', help='original business target; omit for the first freeze')
        command.add_argument('--occurred-at', help='event time with UTC offset')
        payload = command.add_mutually_exclusive_group(required=True)
        payload.add_argument('--payload-file', type=Path, help='UTF-8 JSON object')
        payload.add_argument('--payload', help='inline JSON object')
    for name, description in (('show', 'Read a task and its handoffs'),
                              ('list', 'List tasks with their last trusted revisions'),
                              ('blind-export', 'Export the evidence visible before a decision')):
        command = commands.add_parser(name, help=description)
        add_project_options(command, task=name != 'list', roots=name == 'show')
        if name == 'blind-export':
            command.add_argument('--case-id', required=True)
    return parser


def add_project_options(parser, *, task=True, roots=True):
    parser.add_argument('--project', type=Path, default=Path.cwd())
    if task:
        parser.add_argument('--task-id', required=True)
    if roots:
        parser.add_argument('--read-root', action='append', default=[], metavar='ID=PATH',
                            help='register an additional read-only artifact root for this invocation')


def read_roots(values, *, check_directories=True):
    roots = {}
    for value in values:
        name, separator, directory = value.partition('=')
        if not separator or not name.strip() or name == 'project' or name in roots:
            raise ValueError('--read-root needs a unique ID=PATH (project is reserved)')
        if not directory or (check_directories and not Path(directory).is_dir()):
            raise ValueError('read-only root directory does not exist')
        roots[name] = Path(directory)
    return roots


def handoffs(events):
    pending = {}
    claims = {}
    excluded = set()
    for event in events:
        kind, payload, event_id = event['type'], event['payload'], event['event_id']
        if kind == 'acceptance_decided' and payload.get('next_role'):
            key = handoff_id(event)
            pending[key] = dict(handoff_id=key, acceptance_id=event_id, next_role=payload['next_role'],
                                action=payload['action'], revision=payload['revision'], status='pending')
        elif kind == 'handoff_claimed':
            key = payload['handoff_id']
            pending[key].update(status='claimed', claim_id=event_id)
            claims[event_id] = key
        elif kind == 'followup_completed':
            key = claims[event['responds_to']]
            pending[key].update(status='completed', completion_id=event_id, result_ref=payload['result_ref'])
        else:
            continue
        # Keep historical records visible without offering a legacy external action to the next role.
        if not _matches_internal_action(payload, pending[key]['action']):
            excluded.add(key)
    entries = [entry for key, entry in pending.items() if key not in excluded]
    blockers = handoff_approval_blockers(events)
    for entry in entries:
        if entry['status'] == 'pending' and blockers:
            entry['approval_blockers'] = blockers
    return entries


def show_task(project, task_id, roots=None):
    state = read_task(project, task_id)
    events = state['events']
    state['handoffs'] = handoffs(events)
    artifacts = []
    relocated = {e['responds_to']: e['payload']['artifact_refs'] for e in events
                 if e['type'] == 'delivery_received' and 'artifact_refs' in e['payload']}
    for event in events:
        if event['type'] != 'delivery_submitted':
            continue
        for ref in relocated.get(event['event_id'], event['payload']['artifact_refs']):
            if not isinstance(ref, dict):
                ref = {}
            try:
                current = file_sha256(project, ref, roots, allow_empty=True)
                status = 'verified' if current == ref['sha256'] else 'changed'
            except (KeyError, TypeError, OSError, RuntimeError, ValueError):
                status = 'unavailable'
            artifacts.append(dict(delivery_id=event['event_id'], item_id=ref.get('item_id'),
                                  revision=event['payload']['revision'], status=status))
    state['artifacts'] = artifacts
    return state


def execute(args):
    if args.command == 'list':
        return dict(tasks=[{k: v for k, v in task.items() if k != 'events'}
                           for task in list_tasks(args.project)])
    if args.command == 'blind-export':
        return blind_export(args.project, args.task_id, args.case_id)
    # A fingerprint-only retry can succeed after the entire original root has moved.
    roots = read_roots(args.read_root, check_directories=args.command != 'submit')
    if args.command == 'show':
        return show_task(args.project, args.task_id, roots)
    raw = args.payload if args.payload_file is None else args.payload_file.read_text(encoding='utf-8-sig')
    payload = json.loads(raw, object_pairs_hook=_unique_keys)
    source = 'execution_session' if args.command == 'execution-receipt' else 'cli'
    return append_event(args.project, args.task_id, COMMANDS[args.command][0], args.responds_to,
                        args.base_rev, args.actor_role, payload, actor_source=source,
                        occurred_at=args.occurred_at, roots=roots)


def main(argv=None):
    try:
        result = execute(make_parser().parse_args(argv))
    except (OSError, ValueError, RuntimeError) as exc:
        result = dict(status='error', error=str(exc))
    print(json.dumps(result, ensure_ascii=False, separators=(',', ':'), allow_nan=False))
    if result.get('status') == 'conflict':
        return 3
    return 2 if result.get('error') else 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())

