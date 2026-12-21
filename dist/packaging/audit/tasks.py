#!/usr/bin/env python3
# 2026-10-06 — protocol_version: 1
# Versioned interpretations of committed evidence. No source paths are opened here, and no original
# event is changed. The caller validates and pins the complete committed snapshot before invoking this.
import hashlib
import json
import re
from collections import defaultdict

VERSION = 'task-attribution-v2'
NATIVE = {'claude-jsonl', 'codex-rollout'}
INPUT = {'agent-input', 'operator-prompt', 'mercury-wake'}


DEFAULT_IDS = ('codex', 'claude-code', 'operator')
PARTICIPANT = re.compile(r'[a-z][a-z0-9-]{0,39}')
PREEMPTED = 'recorded by an older collector after the participant vocabulary boundary; its participant is not established'


class Membership:
    """Participant evidence from the committed snapshot only (agentchange S2d-2c, v2 interpretations).

    Every decision is specific to the event: its position relative to the store's `vocabulary` boundary (by seq)
    and the committed `roster` event it links (roster_proof). Before the boundary the v1 rules hold unchanged.
    After it a participant id in a record counts only when its linked earlier same-scope roster lists it, and a
    native event without ownership labels (written by an older collector) is not established attribution."""

    def __init__(self):
        self.boundary_seq = None
        self.rosters = {}                  # roster event id -> (scope, seq, known ids)

    def observe(self, e, text):
        if self.boundary_seq is None and e['kind'] == 'vocabulary' and e['source']['identity'].startswith('store=') and e['source']['identity'].endswith('|component=vocabulary'):
            self.boundary_seq = e['seq']
        if e['kind'] == 'roster':
            try:
                ids = {x['participant'] for x in json.loads(text)['known'] if isinstance(x, dict) and isinstance(x.get('participant'), str)}
            except (ValueError, TypeError, KeyError):
                return
            self.rosters[e['event_id']] = ((e['home'], e['project_id']), e['seq'], ids)

    def after(self, e):
        return self.boundary_seq is not None and e['seq'] > self.boundary_seq

    def proven(self, e, pid):
        r = self.rosters.get(e['links'].get('roster_proof'))
        return bool(r) and r[0] == (e['home'], e['project_id']) and r[1] < e['seq'] and pid in r[2]

    def ok(self, e, pid):
        if not isinstance(pid, str):
            return False
        if not self.after(e):
            return pid in DEFAULT_IDS
        return pid == 'operator' or (PARTICIPANT.fullmatch(pid) is not None and self.proven(e, pid))

    def preempted(self, e):
        return self.after(e) and e['source']['kind'] in NATIVE and 'participant_evidence' not in e['labels']

    def owner(self, e):
        """The native source's established participant, or None (unestablished or preempted)."""
        l = e['labels']
        if 'participant_evidence' in l:
            p = l.get('participant')
            return p if p and self.proven(e, p) else None
        if self.preempted(e):
            return None
        return 'codex' if e['source']['kind'] == 'codex-rollout' else 'claude-code'

    def actor(self, e):
        """The actor a view presents: a preempted agent claim is shown as unestablished, never as attribution."""
        return 'unestablished' if self.preempted(e) and e['actor'] not in ('mercury', 'operator', 'tool', 'unknown') else e['actor']


PREEMPTED_IDS = set()   # event ids the last resolve() found preempted (views present them as unestablished)


def task_id(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}', value) else None


def native_id(value):
    return value if isinstance(value, str) and 0 < len(value) <= 512 and not re.search(r'[\x00-\x20\x7f]', value) else None


def headers(text):
    """Only the initial metadata block; code fences, quotations and body prose stop the scan."""
    result = defaultdict(list)
    started = False
    for line in text.splitlines()[:64]:
        if not started and (not line.strip() or line.startswith(('# ', '<!--'))):
            continue
        match = re.fullmatch(r'([a-z][a-z0-9_]*):[ \t]*(.*)', line)
        if not match:
            break
        started = True
        result[match[1]].append(match[2].strip())
    return result


def fingerprint(value, ok=None):
    if not isinstance(value, str):
        return None
    ok = ok or (lambda p: p in DEFAULT_IDS)
    fields = value.split('|')
    return task_id(fields[0]) if len(fields) == 6 and ok(fields[1]) and ok(fields[2]) and fields[3] in ('ready', 'in-progress', 'needs-validation', 'needs-revision', 'blocked', 'done') else None


def answer(task=None, confidence='unknown', method='none', evidence=(), candidates=(), reason='no committed task evidence'):
    return dict(version=VERSION, task_id=task, confidence=confidence, method=method,
                evidence=sorted(set(evidence)), candidates=sorted(set(candidates or ([task] if task else []))), reason=reason)


def scope(e):
    return e['home'], e['project_id']


def scoped(e):
    return all(isinstance(v, str) and v for v in scope(e))


def group(e):
    s = e['source']
    return (*scope(e), s['kind'], s['identity'], s['generation'], e['session_id'])


def text_content(store, e):
    c = e['content']
    if c['complete_inline']:
        return c['inline'] or ''
    if c['blob']:
        b = store.obj('blobs', c['blob'])
        if b is None:
            raise ValueError('task evidence blob is missing or changed')
        try:
            return b.decode('utf-8')
        except UnicodeDecodeError:
            pass
    return ''


def declaration(e, text, ok=None):
    """Task metadata has an explicit source and grammar, never a search through arbitrary prose."""
    claims = set()
    direct = task_id(e['task_id'])
    if direct:
        claims.add(direct)
    method = 'record-task' if direct else 'none'
    confidence = 'inferred' if e['labels'].get('task_inference') == 'baton-interval' else 'explicit'
    kind, sk = e['kind'], e['source']['kind']
    h = headers(text) if sk in ('collab-snapshot', 'mercury-inbox') else {}
    if sk == 'collab-snapshot' and kind in ('review', 'baton', 'presence', 'lock'):
        values = [task_id(v.split(' · ', 1)[0]) for v in h.get('task_id', [])]
        claims.update(v for v in values if v)
        if any(values):
            method = 'document-header'
        # A folder association is weaker than an explicit document header, but contradictions matter.
        m = re.fullmatch(r'reviews/([^/]+)/[^\n]+', e['labels'].get('path', '')) if kind == 'review' else None
        path_task = task_id(m[1]) if m else None
        if path_task:
            if not claims:
                confidence, method = 'inferred', 'review-path'
            claims.add(path_task)
    if sk == 'mercury-inbox' and h.get('generated_by') == ['mercury-live'] and h.get('protocol_version') == ['1']:
        claims.update(t for t in (fingerprint(v, ok) for v in h.get('expected_handoff_fingerprint', [])) if t)
        if claims:
            method = 'inbox-fingerprint'
    if sk == 'mercury-journal':
        t = fingerprint(e['labels'].get('fingerprint'), ok)
        if kind == 'baton':
            m = re.search(r'^new: ([^\t\n]+)\t', text, re.M)
            t = fingerprint(m[1], ok) if m else None
        if t:
            claims.add(t); method = 'journal-fingerprint'
    if sk == 'collab-snapshot' and kind == 'handoff':
        m = re.match(r'^\S+ ([a-z][a-z0-9-]{0,39}): task=([A-Za-z0-9_.:-]+)(?:\s|$)', text)
        if m and (ok or (lambda p: p in DEFAULT_IDS))(m[1]) and m[1] != 'operator' and task_id(m[2]):
            claims.add(m[2]); method = 'handoff-header'
    if len(claims) > 1:
        return answer(confidence='ambiguous', method='conflicting-declarations', evidence=[e['event_id']], candidates=claims, reason='committed task declarations disagree')
    if claims:
        return answer(next(iter(claims)), confidence, method, [e['event_id']], reason='task declared by the recorded metadata' if confidence == 'explicit' else 'task inferred from recorded context')
    return None


def native_records(raw):
    def unique(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise ValueError('duplicate native field')
            out[key] = value
        return out
    rows = []
    offset = 0
    for part in raw.split(b'\n')[:-1]:
        line = part + b'\n'
        try:
            r = json.loads(line, object_pairs_hook=unique)
            if not isinstance(r, dict):
                r = {}
        except (ValueError, UnicodeDecodeError):
            r = {}
        rows.append((offset, r)); offset += len(line)
    return rows


def locate(e, rows):
    """Locate an existing collector event inside its raw capture, without relying on cache hints."""
    disc = e['source']['discriminator']
    m = re.match(r'part=([1-9][0-9]*)(?:[.#]|$)', disc)
    if m:
        n = int(m[1]) - 1
        return [rows[n]] if n < len(rows) else []
    m = re.match(r'(call|result)=([^#]+)(?:#|$)', disc)
    if m and e['source']['kind'] == 'claude-jsonl':
        name, key = ('tool_use', 'id') if m[1] == 'call' else ('tool_result', 'tool_use_id')
        found = []
        for off, r in rows:
            content = r.get('message', {}).get('content') if isinstance(r.get('message'), dict) else None
            if isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get('type') == name and b.get(key) == m[2]:
                        found.append((off, r))
        return found
    return []


def metadata(e, rows):
    matches = locate(e, rows)
    if len(matches) != 1:
        return dict(position=None, invalid=True)
    offset, r = matches[0]
    s = e['source']; pos = s['range'][0] + offset
    if not r or not isinstance(r.get('type'), str):
        return dict(position=pos, invalid=True, stop=True)
    m = dict(position=pos, invalid=False, uuid=None, parent=None, call=None, prompt=False, prompt_text=None, stop=False)
    if s['kind'] == 'claude-jsonl':
        if r.get('sessionId') is not None and r['sessionId'] != e['session_id']:
            return dict(position=pos, invalid=True, stop=True)
        m['uuid'] = native_id(r.get('uuid')); m['parent'] = native_id(r.get('parentUuid'))
        body = r.get('message', {}).get('content') if isinstance(r.get('message'), dict) else None
        m['prompt'] = r.get('type') == 'user' and isinstance(body, str)
        if m['prompt']:
            m['prompt_text'] = body
        elif r.get('type') == 'user' and isinstance(body, list):
            part = re.fullmatch(r'part=[1-9][0-9]*\.([1-9][0-9]*)', s['discriminator'])
            block = body[int(part[1]) - 1] if part and int(part[1]) <= len(body) else None
            m['prompt'] = isinstance(block, dict) and block.get('type') != 'tool_result'
            if m['prompt'] and block.get('type') == 'text' and isinstance(block.get('text'), str):
                m['prompt_text'] = block['text']
        m['stop'] = r.get('type') == 'system' and r.get('subtype') == 'compact_boundary'
        match = re.match(r'(?:call|result)=([^#]+)(?:#|$)', s['discriminator'])
        m['call'] = match[1] if match else None
    else:
        payload = r.get('payload') if isinstance(r.get('payload'), dict) else {}
        m['prompt'] = r.get('type') == 'response_item' and payload.get('type') == 'message' and payload.get('role') == 'user'
        m['call'] = native_id(payload.get('call_id'))
        m['stop'] = r.get('type') in ('compacted', 'session_meta') or (r.get('type') == 'event_msg' and payload.get('type') in ('task_started', 'task_complete', 'turn_aborted'))
    return m


def inherit(parents, method, weakened=False):
    ids, values = zip(*parents)
    candidates = sorted({t for a in values for t in a['candidates']})
    known = [a for a in values if a['task_id']]
    if len(candidates) > 1 or any(a['confidence'] == 'ambiguous' for a in values) or (known and len(known) != len(values)):
        return answer(confidence='ambiguous', method=method, evidence=ids, candidates=candidates, reason='linked evidence does not establish one task')
    if not known:
        return answer(method=method, evidence=ids, reason='linked evidence has no established task')
    confidence = 'inferred' if weakened or any(a['confidence'] == 'inferred' for a in values) else 'linked'
    return answer(known[0]['task_id'], confidence, method, ids, reason='task follows the recorded link' if confidence == 'linked' else 'task follows inferred context; the association is uncertain')


def resolve(store):
    """Build a deterministic projection from the already validated, committed snapshot."""
    events, metas, seeds, edges, terminal = {}, {}, {}, {}, {}
    deliveries, inboxes, batons = defaultdict(list), defaultdict(list), defaultdict(list)
    baton_states = {}
    off_boundaries = defaultdict(list)
    native_groups = defaultdict(list)
    last_capture, raw_rows = None, []
    members = Membership()
    PREEMPTED_IDS.clear()
    for key in store.segments():
        for _, _, original in store.lines(key):
            # Keep metadata, not potentially huge inline payloads, across the complete traversal.
            e = {k: original[k] for k in ('event_id', 'seq', 'kind', 'actor', 'home', 'project_id', 'task_id', 'launch_id', 'session_id', 'ts', 'source', 'links', 'labels')}
            eid = e['event_id']; events[eid] = e
            sk = e['source']['kind']
            text = text_content(store, original) if sk not in NATIVE or e['kind'] in INPUT else ''
            members.observe(e, text)
            if members.preempted(e):
                PREEMPTED_IDS.add(eid)
            seed = declaration(e, text, lambda p, e=e: members.ok(e, p))
            if seed:
                seeds[eid] = seed
            if e['kind'] == 'gap' and e['labels'].get('gap_reason') == 'audit-off' and e['ts'] and scoped(e):
                off_boundaries[scope(e)].append((e['ts'], eid))
            if sk == 'mercury-inbox' and scoped(e):
                h = headers(text)
                if h.get('generated_by') == ['mercury-live'] and h.get('protocol_version') == ['1']:
                    target = h.get('target_agent', [None])[0]
                    rel = e['labels'].get('path', '')
                    collab = e['source']['identity'].rsplit('|inbox=', 1)[0]
                    collab = collab[5:] if collab.startswith('home=') else ''
                    path = rel if rel.startswith('/') else collab + '/' + rel
                    inboxes[(*scope(e), target, path)].append(eid)
                    if '\n## Instruction\n' in text:
                        body = text.split('\n## Instruction\n', 1)[1]
                        deliveries[(*scope(e), target, hashlib.sha256(body.encode()).hexdigest())].append(eid)
            if sk == 'mercury-journal' and e['kind'] == 'mercury-wake' and scoped(e):
                target = e['labels'].get('wake_target')
                deliveries[(*scope(e), target, hashlib.sha256(text.encode()).hexdigest())].append(eid)
                # External inbox roots can be resolved only by an actually recorded absolute path.
                path = e['labels'].get('path')
                if isinstance(path, str) and path.startswith('/'):
                    inboxes[(*scope(e), target, path)].append(eid)
            if sk == 'mercury-journal' and e['kind'] == 'baton' and e['ts'] and e['launch_id'] and scoped(e):
                batons[(*scope(e), e['launch_id'])].append(eid)
                row = re.search(r'^new: ([^\t\n]+)\t', text, re.M)
                fields = row[1].split('|') if row else []
                baton_states[eid] = (fields[2], fields[3] != 'done') if len(fields) == 6 and fingerprint(row[1], lambda p, e=e: members.ok(e, p)) else (None, False)
            if sk not in NATIVE:
                continue
            s = e['source']; capture = (s['identity'], s['generation'], tuple(s['range']), s['digest'])
            if capture != last_capture:
                raw = store.obj('raw', s['digest'])
                if raw is None:
                    raise ValueError('native task evidence missing or changed')
                raw_rows = native_records(raw); last_capture = capture
            m = metadata(e, raw_rows); metas[eid] = m
            native_groups[group(e)].append(eid)
            if m.get('prompt') and e['kind'] in INPUT and scoped(e):
                if m.get('prompt_text') is not None:
                    text = m['prompt_text']
                target = m['target'] = members.owner(e)
                if target is None:   # v2: an unestablished or preempted recipient is never a delivery destination
                    m['unestablished'] = PREEMPTED if members.preempted(e) else 'the recipient participant of this input is not established'
                    continue
                wake = re.fullmatch(r'Mercury wake: read ([^\n]+) and follow it only if still applicable\.(?: This was auto-submitted by mercury-live; Operator should not forward or resend it\.)?\n?', text)
                # Complete collection order is resolved below, once all committed deliveries are known.
                m['delivery'] = (*scope(e), target, hashlib.sha256(text.encode()).hexdigest())
                m['inbox'] = (*scope(e), target, wake[1]) if wake else None

    # Inputs can be collected before their inbox/journal. All candidates must agree; wall time does not
    # disambiguate identical deliveries. An unrecorded wake reference never opens its named live path.
    for eid, m in metas.items():
        if 'delivery' not in m:
            continue
        refs = deliveries.get(m['delivery'], []) + (inboxes.get(m['inbox'], []) if m['inbox'] else [])
        if refs:
            edges[eid] = (sorted(set(refs)), 'delivery', False)
        elif m['inbox']:
            terminal[eid] = answer(reason='the named inbox has no committed evidence for this project and recipient')

    # Native causal context is bounded by source identity, generation and session, not by ingestion order
    # or the project's current baton. A new input clears old inferred context, even when unbound.
    for ids in native_groups.values():
        ordered = sorted(ids, key=lambda x: (metas[x]['position'] if metas[x]['position'] is not None else -1, x))
        calls, uuids, records = defaultdict(list), defaultdict(list), defaultdict(list)
        for eid in ordered:
            e, m = events[eid], metas[eid]
            if m['invalid']:
                terminal[eid] = answer(reason='the native record cannot be located unambiguously')
                if m['position'] is not None:
                    records[m['position']].append(eid)
                continue
            records[m['position']].append(eid)
            if m['uuid']:
                uuids[m['uuid']].append(eid)
            if e['kind'] == 'tool-call' and m['call']:
                calls[m['call']].append(eid)
        active = []
        for pos in sorted(records):
            record = records[pos]
            prompts = [x for x in record if metas[x].get('prompt')]
            for eid in record:
                e, m = events[eid], metas[eid]
                if m['invalid']:
                    continue
                if e['kind'] == 'tool-result':
                    refs = [x for x in calls[m['call']] if metas[x]['position'] < pos] if m['call'] else []
                    if refs:
                        edges[eid] = (refs, 'call', False)
                    else:
                        terminal[eid] = answer(reason='the result has no preceding committed call in this source generation')
                    continue
                derived = e['links'].get('derived_from')
                if derived:
                    if derived in events and group(e) == group(events[derived]):
                        edges[eid] = ([derived], 'derived-event', False)
                    else:
                        terminal[eid] = answer(reason='the derived event has no same-source parent')
                    continue
                if eid in seeds or eid in edges or eid in terminal:
                    continue
                if eid in prompts:
                    # A native parent on a new user message is conversation history, not a declaration
                    # that the user's next instruction belongs to that history's task.
                    continue
                if m['parent']:
                    refs = [x for x in uuids[m['parent']] if metas[x]['position'] < pos and not events[x]['links'].get('derived_from')]
                    if refs:
                        edges[eid] = (refs, 'native-parent', False)
                    else:
                        terminal[eid] = answer(reason='the explicit native parent is missing or is not earlier in this source')
                elif active and e['kind'] not in ('startup-doc', 'unclassified', 'gap'):
                    edges[eid] = (active[:], 'source-order', True)
            if prompts:
                active = prompts
            if any(metas[x].get('stop') for x in record):
                active = []

    # Time is only a disclosed inference and only from producer-journal observations in the same launch.
    # Snapshot files never prove uninterrupted intervals. Results and missing causal links never use it.
    for eid, m in metas.items():
        e = events[eid]
        if not m.get('prompt') or eid in seeds or eid in edges or eid in terminal or not e['ts'] or not e['launch_id']:
            continue
        bs = [x for x in batons[(*scope(e), e['launch_id'])] if events[x]['ts'] <= e['ts']]
        if bs:
            latest = max(events[x]['ts'] for x in bs)
            fences = [x for ts, x in off_boundaries[scope(e)] if latest <= ts <= e['ts']]
            if fences:
                terminal[eid] = answer(method='baton-interval', evidence=fences, reason='a recorded audit-off gap interrupts the baton interval')
                continue
            refs = [x for x in bs if events[x]['ts'] == latest]
            target = m.get('target')
            if target is None:
                terminal[eid] = answer(method='baton-interval', evidence=refs, reason=m.get('unestablished', 'the recipient participant of this input is not established'))
                continue
            if all(baton_states[x] == (target, True) for x in refs):
                edges[eid] = (refs, 'baton-interval', True)
            else:
                terminal[eid] = answer(method='baton-interval', evidence=refs, reason='the latest baton is closed, cleared, or assigned elsewhere')

    # Iterative traversal avoids recursion limits for long native parent chains. Cyclic evidence is
    # explicitly unknown; it cannot bootstrap a task. Interpretations never alter committed records.
    resolved = {}
    for start in events:
        todo = [(start, False)]
        visiting = set()
        while todo:
            eid, finish = todo.pop()
            if eid in resolved:
                continue
            if eid in seeds:
                resolved[eid] = seeds[eid]; continue
            if eid in terminal:
                resolved[eid] = terminal[eid]; continue
            edge = edges.get(eid)
            if not edge:
                resolved[eid] = answer(); continue
            refs, method, weak = edge
            if finish:
                resolved[eid] = inherit([(x, resolved.get(x, answer(reason='cyclic task evidence'))) for x in refs], method, weak)
                visiting.discard(eid)
            elif eid in visiting:
                resolved[eid] = answer(reason='cyclic task evidence')
            else:
                visiting.add(eid); todo.append((eid, True))
                todo.extend((x, False) for x in reversed(refs) if x not in resolved)
    return resolved
