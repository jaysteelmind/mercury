"""Typed request wire format and retained transitions; no runtime authority."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(sys.argv[1]).resolve()
passed = failed = 0
DRIVER = r'''
use strict;use warnings;use JSON::PP;
my $j=JSON::PP->new->utf8->canonical;
my $a=$j->decode(do{local $/;<STDIN>});my $before=$j->encode($a);my $v;my $error;
eval {
 require "$ARGV[0]/packaging/input-request-model.pl";
 require "$ARGV[0]/packaging/input-queue-model.pl";
 my $op=$a->{op};
 if($op eq 'descriptor') {
  my $x=MercuryInputRequestModel::validate($a->{dispatch});
  my $y=MercuryInputRequestModel::validate($a->{dispatch});
  die 'nonrepeatable validation' unless $x==$y;$v=$x;
 }elsif($op eq 'counter') {$v=MercuryInputRequestModel::counter($a->{value})}
 elsif($op eq 'render') {
  $v=MercuryInputRequestModel::render($a->{dispatch},$a->{binding});
  my $again=MercuryInputRequestModel::render($a->{dispatch},$a->{binding});
  die 'nondeterministic renderer' unless $j->encode($v) eq $j->encode($again);
  $v->{inbox_hex}=unpack('H*',MercuryInputRequestModel::inbox_bytes($a->{dispatch},$a->{binding}));
 }elsif($op eq 'wake') {$v=MercuryInputRequestModel::wake_payload($a->{binding},$a->{path})}
 elsif($op eq 'origin') {MercuryInputState::validate_origin($a->{origin});MercuryInputState::validate_origin($a->{origin});$v=$a->{origin}}
 elsif($op eq 'item') {MercuryInputQueueModel::item($a->{item});MercuryInputQueueModel::item($a->{item});$v=$a->{item}}
 elsif($op eq 'queue-init') {$v=MercuryInputQueueModel::initialize($a->{binding},'left','1'x32)}
 elsif($op eq 'queue-event') {$v=MercuryInputQueueModel::transition($a->{state},MercuryInputQueueModel::handle($a->{state}),$a->{event})}
 elsif($op eq 'queue-decode') {$v=MercuryInputQueueModel::decode($a->{raw})}
 elsif($op eq 'ledger-init') {$v=MercuryInputState::initialize($a->{binding},$a->{scopes},'clock-fixture')}
 elsif($op eq 'ledger-event') {$v=MercuryInputState::transition($a->{state},'left',MercuryInputState::handle($a->{state},'left'),$a->{event})}
 else {die 'unknown fixture operation'}
 1;
} or $error="$@";
print $j->encode({ok=>defined($error)?JSON::PP::false:JSON::PP::true,value=>$v,error=>$error,
 unchanged=>$before eq $j->encode($a)?JSON::PP::true:JSON::PP::false});
'''


def check(name, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1
        print('PASS ' + name, flush=True)
    else:
        failed += 1
        print('FAIL ' + name + ' ' + str(detail)[-700:], flush=True)


def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def digest(v):
    return hashlib.sha256(canonical(v)).hexdigest()


def descriptor(route='handoff', **identity):
    defaults = {
        'handoff': dict(task_id='task-1', request_sha256='a' * 64, delivery_kind='review', sequence=17),
        'workflow-ask': dict(revision=23), 'workflow-continue': dict(revision=23),
        'workflow-ownership': dict(revision=23, request_sha256='a' * 64),
        'assignment': {}, 'competition': dict(revision=23, phase='submissions')}
    return dict(schema=2, route=route, assignment='b' * 64, identity={**defaults[route], **identity})


binding = dict(schema=1, project_id='fixture', collaboration=dict(path='/fixture/collab', device=1, inode=2),
               mode='strict', launch='l-fixture', seat='left', participant='codex', kind='codex', incarnation=1)
legacy = dict(fingerprint='c' * 64, cap='workflow:old', transport='workflow')


def item(n=1, d=None):
    return dict(id=f'{n:032x}', launch_id='l-fixture', token='retained-token',
                tuple=dict(participant='codex', kind='codex', incarnation=1),
                dispatch=copy.deepcopy(d if d is not None else descriptor()), prompt='canonical instruction')


def origin(row, inbox=None, payload=None):
    if row['dispatch'].get('schema') == 2:
        inbox = inbox or dict(path='state/inbox/codex/unique-1.md', sha256='e' * 64)
        payload = payload or ('Mercury wake: read /fixture/collab/' + inbox['path'] +
            ' and follow it only if still applicable. This was auto-submitted by mercury-live; Operator should not forward or resend it.')
    return dict(kind='delivery', nonce='d' * 32, token=row['token'], tuple=copy.deepcopy(row['tuple']),
                dispatch=copy.deepcopy(row['dispatch']), payload=payload or row['prompt'],
                budget=dict(clock_id='clock-fixture', started=100, deadline=110),
                limits=dict(text=2, submit=2), inbox=inbox, row_id=row['id'])


def handle(v):
    s = v['seats']['left']; a = s['active']
    return dict(binding_digest=digest({k: v[k] for k in ['project_id', 'collaboration', 'app']}), seat='left',
                scope_digest=digest(s['scope']), clock_id=s['clock_id'], revision=s['revision'],
                sequence=s['sequence'], nonce=a['origin']['nonce'] if a else None,
                generation=a['owner']['generation'] if a else 0)


with tempfile.TemporaryDirectory(prefix='mercury-request-model-') as td:
    env = dict(PATH='/usr/bin:/bin', HOME=td, TMPDIR=td, LANG='C.UTF-8',
               PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B', '0'))

    def call(op, **kw):
        r = subprocess.run(['perl', '-e', DRIVER, str(ROOT)], input=json.dumps(dict(op=op, **kw)),
                           text=True, capture_output=True, timeout=8, env=env)
        return json.loads(r.stdout) if r.returncode == 0 else dict(ok=False, error=r.stderr)

    def value(op, **kw):
        r = call(op, **kw)
        assert r.get('ok') and r.get('unchanged'), r
        return r['value']

    def refuses(name, op, **kw):
        r = call(op, **kw); check(name, not r.get('ok') and r.get('unchanged'), r)

    first = call('descriptor', dispatch=descriptor())
    check('typed-descriptor-module-exists-and-accepts-handoff', first.get('ok') and first.get('value') == 2 and first.get('unchanged'), first)
    if not first.get('ok'):
        print(f'{passed} passed; {failed} failed'); sys.exit(1)

    routes = ['handoff', 'workflow-ask', 'workflow-continue', 'workflow-ownership', 'assignment', 'competition']
    for route in routes:
        d = descriptor(route)
        check('typed-route-' + route, value('descriptor', dispatch=d) == 2)
        check('origin-shares-typed-grammar-' + route, value('origin', origin=origin(item(d=d)))['dispatch'] == d)
        check('queue-shares-typed-grammar-' + route, value('item', item=item(d=d))['dispatch'] == d)
    for kind in ['legacy', 'review', 'result', 'transfer']:
        d = descriptor(delivery_kind=kind, sequence=None if kind == 'legacy' else 17)
        check('handoff-kind-' + kind, value('descriptor', dispatch=d) == 2)
    for task in ['task:scope', 't' * 200]:
        r = call('descriptor', dispatch=descriptor(task_id=task))
        check('canonical-task-id-' + str(len(task)), r.get('ok') and r.get('unchanged'), r)
    for phase in ['submissions', 'scoring', 'awaiting-operator']:
        check('competition-phase-' + phase, value('descriptor', dispatch=descriptor('competition', phase=phase)) == 2)
    bad = []
    for key, v in [('schema', '2'), ('schema', True), ('schema', 1), ('schema', 3), ('schema', 2.5),
                   ('assignment', 'A' * 64), ('assignment', 'b' * 63), ('assignment', False),
                   ('route', 'goal-resume'), ('route', 'shutdown'), ('route', 'plan'), ('route', 'peer'), ('route', {})]:
        d = descriptor(); d[key] = v; bad.append((f'top-{key}-{v}', d))
    for key in descriptor():
        d = descriptor(); del d[key]; bad.append(('missing-' + key, d))
    for key in ['cap', 'transport', 'fingerprint', 'authority', 'instruction']:
        d = descriptor(); d[key] = 'unexpected'; bad.append(('extra-' + key, d))
    for route in routes:
        d = descriptor(route); d['identity']['unexpected'] = 'x'; bad.append(('extra-identity-' + route, d))
        d = descriptor(route); d['identity'] = []; bad.append(('array-identity-' + route, d))
        for key in descriptor(route)['identity']:
            d = descriptor(route); del d['identity'][key]; bad.append(('missing-identity-' + route + '-' + key, d))
    for key, v in [('task_id', ''), ('task_id', '../task'), ('task_id', 'x' * 201), ('task_id', 'task\nnext'),
                   ('task_id', True), ('request_sha256', '0' * 63), ('delivery_kind', 'done'),
                   ('sequence', None), ('sequence', '17'), ('sequence', True), ('sequence', -1),
                   ('sequence', 1.5), ('sequence', 9007199254740992)]:
        bad.append(('handoff-' + key + '-' + str(v), descriptor(**{key: v})))
    bad.append(('legacy-sequence-not-null', descriptor(delivery_kind='legacy', sequence=0)))
    for route in ['workflow-ask', 'workflow-continue', 'workflow-ownership', 'competition']:
        for v in ['23', True, -1, 1.5, 9007199254740992, None]:
            bad.append((route + '-revision-' + str(v), descriptor(route, revision=v)))
    for phase in ['formed', 'unassigned', True, 'submissions\n']:
        bad.append(('bad-phase-' + str(phase), descriptor('competition', phase=phase)))
    for name, d in bad:
        refuses('descriptor-rejects-' + name, 'descriptor', dispatch=d)
        refuses('origin-rejects-' + name, 'origin', origin=origin(item(d=d)))
        refuses('queue-rejects-' + name, 'item', item=item(d=d))
    for v in [0, 23, 9007199254740991, '0', '23', '9007199254740991']:
        check('counter-normalizes-copy-' + repr(v), value('counter', value=v) == int(v))
    for v in [True, False, None, -1, '01', '+2', '2.0', '', '1e1', '9' * 200, 9007199254740992, 1.5, [], {}]:
        refuses('counter-rejects-' + repr(v), 'counter', value=v)
    for d in [descriptor('workflow-ask', revision=0), descriptor(sequence=0), descriptor(sequence=9007199254740991)]:
        check('bounded-numeric-counter-edge', value('descriptor', dispatch=d) == 2)
    check('legacy-still-decodes-exactly', value('descriptor', dispatch=legacy) == 1)
    check('legacy-origin-unmodified', value('origin', origin=origin(item(d=legacy))) == origin(item(d=legacy)))
    o = origin(item()); o['inbox'] = None
    refuses('typed-origin-requires-inbox', 'origin', origin=o)
    o = origin(item()); del o['inbox']; del o['row_id']; o.update(kind='goal-resume', payload='/goal resume', policy=dict(enabled=True, cooldown=1, screen_sha256='c' * 64))
    refuses('typed-origin-cannot-be-goal-resume', 'origin', origin=o)
    for key, v in [('cap', ''), ('cap', 'x' * 2049), ('transport', 'x' * 65), ('fingerprint', 'c' * 63), ('schema', 1)]:
        d = {**legacy, key: v}; refuses('legacy-exact-grammar-' + key + str(len(str(v))), 'descriptor', dispatch=d)
    refuses('legacy-cannot-render-instruction', 'render', dispatch=legacy, binding=binding)

    # Independent byte and digest oracle: do not derive expected bytes by calling the renderer.
    for route in routes:
        d = descriptor(route); r = value('render', dispatch=d, binding=binding)
        expected_hash = digest(dict(schema=2, dispatch=d, provenance=binding))
        check('binding-digest-' + route, r['request_binding'] == expected_hash, r)
        instruction = r['instruction']
        expected = ('# Mercury wake inbox\nprotocol_version: 2\ngenerated_by: mercury-live\n'
                    'project_id: fixture\nlaunch_id: l-fixture\ntarget_agent: codex\n'
                    f'route: {route}\nrequest_binding: {expected_hash}\noperator_action_required: no\n'
                    f'\n## Instruction\n{instruction}\n')
        check('exact-inbox-envelope-' + route, r['inbox'] == expected and bytes.fromhex(r['inbox_hex']) == expected.encode())
        check('renderer-grants-no-authority-' + route, r['authority'] == 'none' and '\n' not in instruction and '--lead' not in instruction)
        check('renderer-names-bound-collaboration-' + route, '"/fixture/collab"' in instruction)
        required = {'handoff': ['mercury workflow ack ' + 'a' * 64, 'only if', 'task-1'],
                    'workflow-ask': ['mercury workflow ask', 'only if', 'Operator'],
                    'workflow-continue': ['mercury workflow continue', 'only if', 'authorized'],
                    'workflow-ownership': ['mercury workflow ack ' + 'a' * 64, 'only if'],
                    'assignment': ['mercury team status', 'mercury workflow ready --expect-assignment ' + 'b' * 64, 'stand down'],
                    'competition': ['mercury team status', 'mercury team guide', '23', 'submissions', 'authorized']}[route]
        check('route-instruction-gate-' + route, all(x in instruction for x in required), instruction)
    base_render = value('render', dispatch=descriptor(), binding=binding)
    for k, v in [('project_id', 'other'), ('launch', 'l-other'), ('seat', 'right'), ('participant', 'participant-b'), ('kind', 'claude'), ('incarnation', 2)]:
        b = {**binding, k: v}; r = value('render', dispatch=descriptor(), binding=b)
        check('digest-binds-' + k, r['request_binding'] != base_render['request_binding'])
    for k, v in [('path', '/fixture/other'), ('device', 3), ('inode', 4)]:
        b = {**binding, 'collaboration': {**binding['collaboration'], k: v}}
        check('digest-binds-physical-' + k, value('render', dispatch=descriptor(), binding=b)['request_binding'] != base_render['request_binding'])
    for d in [descriptor(sequence=18), descriptor(task_id='task-2'), descriptor(delivery_kind='result'), descriptor(request_sha256='e' * 64), {**descriptor(), 'assignment': 'f' * 64}]:
        check('digest-binds-exact-request', value('render', dispatch=d, binding=binding)['request_binding'] != base_render['request_binding'])
    for k, v in [('schema', '1'), ('mode', 'legacy'), ('participant', 'a\ncommand'), ('kind', 'codex;send'), ('seat', 'middle'), ('incarnation', '1'), ('launch', 'other'), ('project_id', True), ('authority', 'yes')]:
        refuses('renderer-binding-rejects-' + k, 'render', dispatch=descriptor(), binding={**binding, k: v})
    for path in ['relative', '/a/../b', '/a//b', '/a/', '/a\nnext', '/a\x85next']:
        refuses('renderer-binding-rejects-path-' + repr(path), 'render', dispatch=descriptor(), binding={**binding, 'collaboration': {**binding['collaboration'], 'path': path}})
    unicode_binding = {**binding, 'collaboration': {**binding['collaboration'], 'path': '/fixture/naïve "quoted" `path`'}}
    rendered = value('render', dispatch=descriptor(), binding=unicode_binding)
    check('unicode-inbox-is-exact-utf8', bytes.fromhex(rendered['inbox_hex']) == rendered['inbox'].encode())
    check('path-is-json-quoted-data', json.dumps(unicode_binding['collaboration']['path'], ensure_ascii=False) in rendered['instruction'])
    inbox_path = 'state/inbox/codex/unique-1.md'
    wake = value('wake', binding=binding, path=inbox_path)
    check('exact-small-wake-wrapper', wake == 'Mercury wake: read /fixture/collab/' + inbox_path + ' and follow it only if still applicable. This was auto-submitted by mercury-live; Operator should not forward or resend it.')
    for path in ['state/inbox/claude-code/one.md', 'state/inbox/codex/../one.md', 'state/inbox/codex/.one.md', '/state/inbox/codex/one.md', 'state/inbox/codex/one.txt', 'state/inbox/codex/a\n.md', 'state/inbox/codex/' + 'x' * 500 + '.md']:
        refuses('wake-path-rejects-' + repr(path), 'wake', binding=binding, path=path)

    # Actual pure transitions protect retained rows and digests through retirement.
    qb = {k: binding[k] for k in ['project_id', 'collaboration']}
    pending = value('queue-init', binding=qb)
    def event(v, kind, **kw):
        return value('queue-event', state=v, event=dict(type=kind, **kw))
    idle = event(pending, 'ready', proof=dict(queue_id=pending['queue_id'], pending_sha256=digest(pending), ledger_sha256='e' * 64))
    def enq(v, row, coalesce=True):
        return event(v, 'enqueue', item=row, handoff_coalesce=coalesce)
    def ids(v):
        return [r['item']['id'] for r in v['rows']]
    for route in routes:
        old = item(1, descriptor(route)); new = item(2, descriptor(route)); q = enq(enq(idle, old), new)
        check('exact-v2-request-coalesces-' + route, ids(q) == [new['id']])
    old = item(); new = item(2)
    check('optional-handoff-coalescing-preserved', len(enq(enq(idle, old), new, False)['rows']) == 2)
    for route in routes:
        old = item(1, descriptor(route)); new = item(2, descriptor(route))
        for key, v in [('launch_id', 'l-new'), ('token', 'other-token'), ('tuple', {**new['tuple'], 'incarnation': 2}), ('prompt', 'changed instruction')]:
            changed = {**new, key: v}; q = enq(enq(idle, old), changed)
            check('coalescing-preserves-different-' + route + '-' + key, len(q['rows']) == 2)
        d = {**new['dispatch'], 'assignment': 'e' * 64}; q = enq(enq(idle, old), {**new, 'dispatch': d})
        check('coalescing-preserves-other-assignment-' + route, len(q['rows']) == 2)
    a = item(1, descriptor('workflow-ask')); b = item(2, descriptor('workflow-continue'))
    check('coalescing-preserves-distinct-notice-route', len(enq(enq(idle, a), b)['rows']) == 2)
    b = item(2, descriptor('workflow-ask', revision=24))
    check('coalescing-preserves-distinct-notice-revision', len(enq(enq(idle, a), b)['rows']) == 2)
    for old, new in [(item(1, legacy), item(2, descriptor('workflow-ask'))), (item(1, descriptor('workflow-ask')), item(2, legacy))]:
        check('no-cross-version-coalescing', len(enq(enq(idle, old), new)['rows']) == 2)
    for family in ['workflow', 'team']:
        a = item(1, {**legacy, 'cap': family + ':old'}); b = item(2, {**legacy, 'cap': family + ':new'})
        check('legacy-family-rule-preserved-' + family, ids(enq(enq(idle, a), b)) == [b['id']])
    for route in routes:
        ordinary = item(10, {**legacy, 'cap': 'ordinary'}); q = enq(enq(idle, ordinary), item(11, descriptor(route)))
        check('typed-priority-' + route, ids(q) == ([ordinary['id'], item(11)['id']] if route == 'handoff' else [item(11)['id'], ordinary['id']]))
    scopes = {seat: dict(project_id='fixture', launch_id='l-fixture', seat=seat,
        socket=dict(path='/fixture/tmux.sock', device=1, inode=9), server=dict(pid=100, start='server'), session='$1', created=1,
        window='@1', pane='%1' if seat == 'left' else '%2', process=dict(pid=101 if seat == 'left' else 102, start='provider')) for seat in ['left', 'right']}
    ledger = value('ledger-init', binding={**qb, 'app': dict(path='/fixture/app', device=1, inode=3)}, scopes=scopes)
    worker = dict(pid=201, start='worker')
    def levent(v, kind, **kw):
        return value('ledger-event', state=v, event=dict(type=kind, **kw))
    for d in [legacy, descriptor(), descriptor('workflow-continue')]:
        row = item(d=d); o = origin(row); q = enq(idle, row)
        claimed = event(q, 'claim', row_id=row['id'], ledger=ledger, ledger_handle=handle(ledger), origin=o, worker=worker)
        check('claim-keeps-original-row-hash', claimed['rows'][0]['claim']['row_sha256'] == digest(row))
        check('claim-keeps-original-origin-hash', claimed['rows'][0]['claim']['origin_sha256'] == digest(o))
        check('protected-row-survives-enqueue', claimed['rows'][0] in enq(claimed, item(2, d))['rows'])
        refuses('protected-row-cannot-drop', 'queue-event', state=claimed, event=dict(type='drop', row_id=row['id'], row_sha256=digest(row), reason='obsolete'))
        l = levent(ledger, 'start', origin=o, worker=worker, clock=dict(id='clock-fixture', now=100))
        associated = event(claimed, 'associate', row_id=row['id'], ledger=l, ledger_handle=handle(l), worker=worker)
        receipt = dict(row_id=row['id'], sequence=1, nonce=o['nonce'], queue_sha256=digest(associated))
        l = levent(l, 'associate', receipt=receipt)
        check('associated-row-keeps-dispatch-type', associated['rows'][0]['item']['dispatch'] == d)
        l = levent(l, 'reserve', nonce='e' * 32, buffer_nonce='f' * 32, clock=dict(id='clock-fixture', now=101))
        l = levent(l, 'withdraw'); l = levent(l, 'expire', clock=dict(id='clock-fixture', now=110))
        retired = event(associated, 'retire', row_id=row['id'], ledger=l, ledger_handle=handle(l), worker=worker)
        check('retirement-keeps-exact-origin-and-row-hashes', not retired['rows'] and retired['terminal']['origin_sha256'] == digest(o) and retired['terminal']['row_sha256'] == digest(row))
        l = levent(l, 'queue-ack', receipt=receipt); l = levent(l, 'complete')
        replay = event(associated, 'drop-replay', row_id=row['id'], ledger=l, ledger_handle=handle(l))
        check('retained-replay-can-settle-either-version', not replay['rows'])
    q = enq(idle, item())
    raw = canonical(q).decode().replace('"schema":2', '"schema":2,"schema":2')
    refuses('duplicate-nested-descriptor-json-refuses', 'queue-decode', raw=raw)
    check('typed-queue-json-round-trip', value('queue-decode', raw=canonical(q).decode()) == q)

print(f'{passed} passed; {failed} failed')
sys.exit(bool(failed))
