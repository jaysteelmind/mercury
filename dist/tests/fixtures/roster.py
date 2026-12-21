# 2026-12-09 — protocol_version: 1: agentchange S2a roster core.
"""SHIPPED hermetic test of the team roster (packaging/roster.pl via packaging/team.pl).

Proves: an untouched project has an implicit default roster equal to today's pair and its team status
is byte-identical to the pre-roster output; schema invariants refuse malformed rosters as a whole;
begin-launch atomically reserves and activates both seats' incarnations, bumps only roster_revision and
never touches team/assignment revisions; membership is decided per record (live roles active, completed
competition evidence known and byte-identical); the version fence (protocol 2 once a nondefault id is
known, never lowered); an older team.pl refuses a v2 state without modifying it. Disposable state only.
argv: SOURCE_ROOT [OLDER_TEAM_PL]
"""
import json, os, subprocess, sys, tempfile, hashlib, threading
from pathlib import Path

src = Path(sys.argv[1]).resolve()
older = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] else None
TEAM = src / 'packaging/team.pl'
passed = 0
failed = 0


def check(label, ok, detail=''):
    global passed, failed
    if ok:
        passed += 1
        print('PASS ' + label, flush=True)
    else:
        failed += 1
        print('FAIL ' + label + ((' -- ' + str(detail)[-1500:]) if detail else ''), flush=True)


ENV = dict(PATH='/usr/bin:/bin', LANG='C.UTF-8', HOME='/nonexistent')


def team(collab, *args, agent=None, script=TEAM, extra=None):
    env = dict(ENV)
    if agent:
        env['MERCURY_AGENT'] = agent
    env.update(extra or {})
    return subprocess.run(['perl', str(script), str(collab), 'proj', *args], env=env,
                          capture_output=True, text=True, timeout=30)


def new_collab(td, name, state=None):
    c = Path(td) / name / 'proj'
    (c / 'state').mkdir(parents=True)
    if state is not None:
        (c / 'state/team.json').write_text(json.dumps(state, indent=2, sort_keys=True))
    return c


def read(c):
    return json.loads((c / 'state/team.json').read_text())


def raw(c):
    return (c / 'state/team.json').read_bytes()


def default_roster(**over):
    r = {
        'schema': 1, 'roster_revision': 0,
        'seats': {'left': {'participant': 'claude-code', 'kind': 'claude', 'incarnation': 0},
                  'right': {'participant': 'codex', 'kind': 'codex', 'incarnation': 0}},
        'known': [{'participant': 'claude-code', 'kind': 'claude'}, {'participant': 'codex', 'kind': 'codex'}],
        'next_incarnation': {'left': 1, 'right': 1},
        'receipts': [],
    }
    r.update(over)
    return r


def zeta_roster(**over):
    """right seat replaced: codex -> zeta (kind codex); codex retained in known."""
    r = default_roster()
    r['seats']['right'] = {'participant': 'zeta', 'kind': 'codex', 'incarnation': 3}
    r['known'] = [{'participant': 'claude-code', 'kind': 'claude'}, {'participant': 'codex', 'kind': 'codex'},
                  {'participant': 'zeta', 'kind': 'codex'}]
    r['seats']['left']['incarnation'] = 2
    r['next_incarnation'] = {'left': 3, 'right': 4}
    r['roster_revision'] = 5
    r['launch_id'] = 'l-two'
    r['binding'] = {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1}
    r['launches'] = ['l-one', 'l-two']
    r.update(over)
    return r


def ballot(a_scores, b_scores, a='claude-code', b='codex'):
    crit = ['understanding', 'correctness', 'completeness', 'verification', 'maintainability']
    return {a: {k: {'score': s, 'evidence': 'e'} for k, s in zip(crit, a_scores)},
            b: {k: {'score': s, 'evidence': 'e'} for k, s in zip(crit, b_scores)}}


def base_state(**over):
    s = {'protocol_version': 1, 'project_id': 'proj', 'revision': 0, 'phase': 'unassigned',
         'lead': 'unassigned', 'reviewer': 'unassigned', 'first_job': '', 'submissions': {},
         'scores': {}, 'history': []}
    s.update(over)
    return s


def completed_competition(winner_tie=False):
    """Formed by competition between claude-code and codex (optionally via a tie + Operator decide)."""
    if winner_tie:
        b = ballot([3] * 5, [3] * 5)
        sc = {'ballot': b, 'totals': {'claude-code': 15, 'codex': 15}, 'winner': 'tie'}
        scores = {'claude-code': sc, 'codex': json.loads(json.dumps(sc))}
    else:
        b = ballot([5] * 5, [2] * 5)
        sc = {'ballot': b, 'totals': {'claude-code': 25, 'codex': 10}, 'winner': 'claude-code'}
        scores = {'claude-code': sc, 'codex': json.loads(json.dumps(sc))}
    return base_state(revision=4, phase='formed', lead='claude-code', reviewer='codex',
                      submissions={'claude-code': 'paper A', 'codex': 'paper B'}, scores=scores,
                      history=[{'revision': 4, 'action': 'decide' if winner_tie else 'score', 'author': 'operator',
                                'updated': '2026-12-01T00:00:00Z', 'reason': 'x', 'phase': 'formed',
                                'lead': 'claude-code', 'reviewer': 'codex', 'work_mode': 'dual',
                                'active_agent': 'unassigned'}])


with tempfile.TemporaryDirectory(prefix='mercury-roster-') as td:
    pre = os.environ.get('MERCURY_TEST_PRE_TEAM')  # optional pre-roster team.pl for byte comparison

    # ---- R1: implicit default roster; status unchanged ----
    c = new_collab(td, 'r1')
    p = team(c, 'roster')
    ok = p.returncode == 0
    r = json.loads(p.stdout) if ok else {}
    check('R1-implicit-roster-is-the-default-pair',
          ok and r.get('seats', {}).get('left', {}).get('participant') == 'claude-code'
          and r['seats']['right']['participant'] == 'codex' and r['seats']['left']['kind'] == 'claude'
          and r['seats']['right']['kind'] == 'codex' and r.get('roster_revision') == 0
          and 'binding' not in r and r.get('implicit') is True, p.stdout + p.stderr)
    check('R1-roster-read-writes-nothing', not (c / 'state/team.json').exists() and not (c / 'state/team.lock').exists())
    if pre:
        for name, st in [('fresh', None), ('formed', completed_competition()), ('tie', completed_competition(True))]:
            a = new_collab(td, 'r1a-' + name, st)
            b = new_collab(td, 'r1b-' + name, st)
            pa = team(a, 'status', script=Path(pre))
            pb = team(b, 'status')
            check('R1-status-byte-identical-' + name, pa.stdout == pb.stdout and pa.returncode == pb.returncode,
                  (pa.stdout, pb.stdout, pb.stderr))
        # a mutation on a default project produces the same state as before (no roster written, v1)
        a = new_collab(td, 'r1m-a'); b = new_collab(td, 'r1m-b')
        args = ('set', 'codex', '--expect-revision', '0', '--operator-request', 'Codex leads.')
        pa = team(a, *args, script=Path(pre)); pb = team(b, *args)
        sa, sb = read(a), read(b)
        for s in (sa, sb):
            for h in s['history']:
                h['updated'] = 'T'
        check('R1-default-mutation-state-identical', pb.returncode == 0 and sa == sb, (sa, sb, pb.stderr))

    # ---- R2: schema invariants refuse the whole roster ----
    def bad(name, mutate, proto=1):
        st = base_state(protocol_version=proto)
        ro = zeta_roster() if proto == 2 else default_roster()
        mutate(ro)
        st['roster'] = ro
        cc = new_collab(td, 'r2-' + name, st)
        before = raw(cc)
        p1 = team(cc, 'status'); p2 = team(cc, 'roster')
        ok = p1.returncode != 0 and p2.returncode != 0 and raw(cc) == before
        if not ok:
            check('R2-refuse-' + name, False, p1.stdout + p1.stderr + p2.stdout)
        return ok

    def seat(r, s, **kv):
        r['seats'][s].update(kv)

    cases = [
        ('duplicate-known', lambda r: r['known'].append({'participant': 'codex', 'kind': 'codex'}), 1),
        ('kind-change', lambda r: r['known'].__setitem__(1, {'participant': 'codex', 'kind': 'claude'}), 1),
        ('active-kind-mismatch', lambda r: seat(r, 'right', kind='claude'), 1),
        ('active-not-known', lambda r: seat(r, 'right', participant='omega'), 1),
        ('duplicate-active-participant', lambda r: seat(r, 'right', participant='claude-code', kind='claude'), 1),
        ('unknown-kind', lambda r: (r['known'].append({'participant': 'zz', 'kind': 'nokind'})), 1),
        ('bad-seat-name', lambda r: r['seats'].__setitem__('middle', r['seats'].pop('right')), 1),
        ('missing-seat', lambda r: r['seats'].pop('right'), 1),
        ('incarnation-not-below-next', lambda r: seat(r, 'left', incarnation=1), 1),
        ('negative-roster-revision', lambda r: r.__setitem__('roster_revision', -1), 1),
        ('bad-participant-id', lambda r: (r['known'].append({'participant': 'Bad!', 'kind': 'codex'})), 1),
        ('unknown-roster-key', lambda r: r.__setitem__('extra', 1), 1),
        ('schema-unsupported', lambda r: r.__setitem__('schema', 2), 1),
        ('strict-zero-incarnation', lambda r: seat(r, 'left', incarnation=0), 2),
        ('strict-without-launch', lambda r: r.pop('launch_id'), 2),
        ('bad-binding-mode', lambda r: r['binding'].__setitem__('mode', 'loose'), 2),
        ('duplicate-active-kind', lambda r: (seat(r, 'left', participant='codex', kind='codex')), 2),
        ('next-incarnation-missing', lambda r: r['next_incarnation'].pop('left'), 2),
        ('launch-record-missing', lambda r: r.pop('launches'), 2),
        ('launch-record-duplicate', lambda r: r['launches'].append('l-one'), 2),
        ('launch-record-not-ending-current', lambda r: r['launches'].append('l-three'), 2),
        ('launch-record-without-binding', lambda r: r.__setitem__('launches', ['l-x']), 1),
        ('reserved-id-operator', lambda r: r['known'].append({'participant': 'operator', 'kind': 'codex'}), 2),
        ('reserved-id-unknown', lambda r: r['known'].append({'participant': 'unknown', 'kind': 'codex'}), 2),
        ('reserved-id-mercury', lambda r: r['known'].append({'participant': 'mercury', 'kind': 'claude'}), 2),
        ('reserved-id-tool', lambda r: r['known'].append({'participant': 'tool', 'kind': 'codex'}), 2),
        ('reserved-id-unassigned', lambda r: r['known'].append({'participant': 'unassigned', 'kind': 'codex'}), 2),
        ('reserved-id-competition', lambda r: r['known'].append({'participant': 'competition', 'kind': 'codex'}), 2),
    ]
    allok = all([bad(n, f, v) for n, f, v in cases])
    # control: the same mutation with an ordinary id is accepted, so the reserved-id refusals test the reserved rule
    st = base_state(protocol_version=2); ro = zeta_roster(); ro['known'].append({'participant': 'alpha', 'kind': 'codex'}); st['roster'] = ro
    cc = new_collab(td, 'r2-reserved-control', st); p = team(cc, 'roster')
    check('R2-reserved-id-control-ordinary-id-accepted', p.returncode == 0, p.stdout + p.stderr)
    if allok:
        check('R2-schema-invariants-refuse-whole-roster', True)
    # version/roster consistency
    st = base_state(protocol_version=1, roster=zeta_roster(), lead='claude-code', reviewer='zeta', phase='formed')
    cc = new_collab(td, 'r2-v1-nondefault', st)
    check('R2-v1-with-nondefault-known-refused', team(cc, 'status').returncode != 0)
    st = base_state(protocol_version=2)
    cc = new_collab(td, 'r2-v2-without-roster', st)
    check('R2-v2-without-roster-refused', team(cc, 'status').returncode != 0)
    st = base_state(protocol_version=3, roster=zeta_roster())
    cc = new_collab(td, 'r2-v3', st)
    check('R2-unknown-protocol-refused', team(cc, 'status').returncode != 0)

    # ---- R3: begin-launch ----
    c = new_collab(td, 'r3', base_state(revision=2, phase='formed', lead='codex', reviewer='claude-code',
                                         assignment_revision=2,
                                         history=[{'revision': 2, 'action': 'set', 'author': 'operator',
                                                   'updated': 'T', 'reason': 'r', 'phase': 'formed', 'lead': 'codex',
                                                   'reviewer': 'claude-code', 'work_mode': 'dual',
                                                   'active_agent': 'unassigned'}]))
    before = read(c)
    p = team(c, 'begin-launch', '--launch', 'l-one', '--expect-roster-revision', '0')
    s = read(c) if p.returncode == 0 else {}
    ro = s.get('roster', {})
    check('R3-begin-launch-reserves-and-activates-both-seats',
          p.returncode == 0 and ro.get('seats', {}).get('left', {}).get('incarnation') == 1
          and ro['seats']['right']['incarnation'] == 1 and ro['next_incarnation'] == {'left': 2, 'right': 2}
          and ro['launch_id'] == 'l-one' and ro['roster_revision'] == 1
          and ro['binding'] == {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1},
          p.stdout + p.stderr)
    check('R3-team-and-assignment-revision-untouched',
          s.get('revision') == before['revision'] and s.get('history') == before['history']
          and s.get('protocol_version') == 1 and s.get('lead') == 'codex'
          and json.loads(team(c, 'status').stdout).get('assignment_revision') == 2, s)
    p2 = team(c, 'begin-launch', '--launch', 'l-two', '--expect-roster-revision', '1')
    ro2 = read(c).get('roster', {})
    check('R3-next-launch-new-incarnations-binding-kept',
          p2.returncode == 0 and ro2.get('seats', {}).get('left', {}).get('incarnation') == 2 and ro2['seats']['right']['incarnation'] == 2
          and ro2['launch_id'] == 'l-two' and ro2['binding']['since_launch'] == 'l-one' and ro2['roster_revision'] == 2,
          p2.stderr)
    snap = raw(c)
    p3 = team(c, 'begin-launch', '--launch', 'l-three', '--expect-roster-revision', '1')
    check('R3-stale-expected-roster-revision-refused', p3.returncode != 0 and raw(c) == snap, p3.stderr)
    p4 = team(c, 'begin-launch', '--launch', 'l-three', '--expect-roster-revision', '2', agent='codex')
    check('R3-bound-caller-refused', p4.returncode != 0 and raw(c) == snap, p4.stderr)
    p5 = team(c, 'begin-launch', '--launch', 'l-two', '--expect-roster-revision', '2')
    check('R3-launch-id-reuse-refused', p5.returncode != 0 and raw(c) == snap, p5.stderr)
    p6 = team(c, 'begin-launch', '--launch', 'bad id!', '--expect-roster-revision', '2')
    check('R3-invalid-launch-id-refused', p6.returncode != 0 and raw(c) == snap, p6.stderr)
    # role edits are unaffected by a launch in between (independent revisions)
    pr = team(c, 'set', 'claude-code', '--expect-revision', '2', '--operator-request', 'Claude leads.')
    check('R3-role-edit-unaffected-by-launch', pr.returncode == 0 and read(c).get('roster', {}).get('roster_revision') == 2, pr.stderr)
    # concurrent begin-launch: each serialised by the lock; exactly one wins per expected revision
    c2 = new_collab(td, 'r3c')
    res = []

    def go(i):
        res.append(team(c2, 'begin-launch', '--launch', 'l-c%d' % i, '--expect-roster-revision', '0').returncode)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    ro = read(c2).get('roster', {})
    check('R3-concurrent-begin-launch-serialised',
          res.count(0) == 1 and ro.get('roster_revision') == 1 and ro.get('next_incarnation') == {'left': 2, 'right': 2}, (res, ro))

    # ---- R4: membership per record (P1) ----
    def with_zeta(st, **over):
        st = json.loads(json.dumps(st))
        st['protocol_version'] = 2
        st['roster'] = zeta_roster()
        st.update(over)
        return st

    for tie in (False, True):
        tag = 'tie' if tie else 'won'
        st = with_zeta(completed_competition(tie), reviewer='zeta')
        cc = new_collab(td, 'r4-' + tag, st)
        sub_before = json.dumps({k: read(cc)[k] for k in ('submissions', 'scores')}, sort_keys=True)
        p = team(cc, 'status')
        check('R4-completed-competition-loads-after-replacement-' + tag, p.returncode == 0, p.stderr)
        pm = team(cc, 'mode', 'single', '--expect-revision', '4', '--operator-request', 'Single.')
        after = read(cc)
        check('R4-completed-competition-evidence-byte-identical-' + tag,
              pm.returncode == 0 and json.dumps({k: after[k] for k in ('submissions', 'scores')}, sort_keys=True) == sub_before
              and after.get('protocol_version') == 2, pm.stderr)
    # live role held by a retired id is refused
    st = with_zeta(completed_competition(), reviewer='codex')
    cc = new_collab(td, 'r4-retired-role', st)
    check('R4-live-role-by-retired-id-refused', team(cc, 'status').returncode != 0)
    # A->B->A: codex back on the right seat, zeta known; old evidence still loads
    st = with_zeta(completed_competition())
    st['roster']['seats']['right'] = {'participant': 'codex', 'kind': 'codex', 'incarnation': 3}
    cc = new_collab(td, 'r4-aba', st)
    p = team(cc, 'status')
    check('R4-a-b-a-loads-and-stays-v2', p.returncode == 0 and read(cc)['protocol_version'] == 2, p.stderr)
    # competition in progress needs its pair active
    st = with_zeta(base_state(revision=1, phase='scoring', submissions={'claude-code': 'a', 'codex': 'b'}))
    cc = new_collab(td, 'r4-inprogress', st)
    check('R4-competition-in-progress-with-retired-participant-refused', team(cc, 'status').returncode != 0)
    # fixed competition participants: a new competition among the current pair
    st = with_zeta(base_state(phase='submissions'))
    cc = new_collab(td, 'r4-newcomp', st)
    (cc / 'state/workflow.json').write_text(json.dumps({'launch': 'l-two'}))   # the running launch's authority (S2c)
    f = Path(td) / 'paper.txt'; f.write_text('my paper')
    pz = team(cc, 'submit', str(f), agent='zeta', extra={'MERCURY_SEAT': 'right', 'MERCURY_INCARNATION': '3', 'MERCURY_LAUNCH_ID': 'l-two'})
    s = read(cc)
    check('R4-new-competition-fixes-current-pair',
          pz.returncode == 0 and s.get('competition', {}).get('participants') == ['claude-code', 'zeta'], (pz.stderr, s.get('competition')))
    pc = team(cc, 'submit', str(f), agent='codex', extra={'MERCURY_SEAT': 'right', 'MERCURY_INCARNATION': '3', 'MERCURY_LAUNCH_ID': 'l-two'})
    check('R4-retired-id-cannot-act', pc.returncode != 0, pc.stdout)
    # peer from roster
    st = with_zeta(base_state())
    cc = new_collab(td, 'r4-peer', st)
    ps = team(cc, 'set', 'zeta', '--expect-revision', '0', '--operator-request', 'Zeta leads.')
    s = read(cc)
    check('R4-form-team-peer-from-roster', ps.returncode == 0 and s['lead'] == 'zeta' and s['reviewer'] == 'claude-code', ps.stderr)
    pm = team(cc, 'set', 'codex', '--expect-revision', '1', '--operator-request', 'Codex leads.')
    check('R4-set-retired-id-refused', pm.returncode != 0)

    # ---- R5: version fence ----
    st = with_zeta(base_state())
    cc = new_collab(td, 'r5', st)
    team(cc, 'set', 'claude-code', '--expect-revision', '0', '--operator-request', 'x')
    check('R5-nondefault-known-written-as-v2', read(cc)['protocol_version'] == 2)
    if older and older.is_file():
        snap = raw(cc)
        po = team(cc, 'status', script=older)
        pw = team(cc, 'set', 'claude-code', '--expect-revision', '1', '--operator-request', 'x', script=older)
        check('R5-older-team-refuses-v2-unchanged', po.returncode != 0 and pw.returncode != 0 and raw(cc) == snap,
              po.stdout + po.stderr)
        c1 = new_collab(td, 'r5-v1')
        team(c1, 'begin-launch', '--launch', 'l-one', '--expect-roster-revision', '0')
        pv = team(c1, 'set', 'codex', '--expect-revision', '0', '--operator-request', 'x', script=older)
        check('R5-older-team-keeps-default-v1-roster', pv.returncode == 0 and read(c1).get('roster', {}).get('launch_id') == 'l-one',
              pv.stderr)
    elif os.environ.get('MERCURY_TEST_REQUIRE_OLDER') == '1':
        check('R5-older-team-available', False, 'pass the older team.pl via MERCURY_TEST_OLDER_TEAM')
    else:
        print('SKIP R5-older-team (set MERCURY_TEST_OLDER_TEAM to an older release team.pl)', flush=True)

    # ---- R6: kinds come from the S1 registry ----
    st = base_state(roster=default_roster())
    st['roster']['seats']['right']['kind'] = 'gemini'
    st['roster']['known'][1]['kind'] = 'gemini'
    cc = new_collab(td, 'r6')
    (cc / 'state/team.json').write_text(json.dumps(st))
    check('R6-kind-outside-registry-refused', team(cc, 'status').returncode != 0)

    # ---- R7: launch ids are never reused (A->B->A, middle id later), state unchanged on refusal ----
    c = new_collab(td, 'r7')
    seq = ['l-A', 'l-B', 'l-C', 'l-D']
    oks = [team(c, 'begin-launch', '--launch', l, '--expect-roster-revision', str(i)).returncode == 0 for i, l in enumerate(seq)]
    snap = raw(c)
    pa = team(c, 'begin-launch', '--launch', 'l-A', '--expect-roster-revision', '4')
    pb = team(c, 'begin-launch', '--launch', 'l-B', '--expect-roster-revision', '4')
    check('R7-launch-id-reuse-refused-including-non-consecutive',
          all(oks) and pa.returncode != 0 and pb.returncode != 0 and raw(c) == snap, (oks, pa.stderr, pb.stderr))
    # The workflow consequence (Codex s2a trace): a replayed launch would re-authorise an old task.
    c = new_collab(td, 'r7wf')
    (c / 'HANDOFF.md').write_text('protocol_version: 1\ntask_id: fixture\nfrom: claude-code\nto: claude-code\nstatus: in-progress\n')
    def call(script, *args, extra=None):
        env = dict(ENV, HOME=str(c)); env.update(extra or {})
        return subprocess.run(['perl', str(src / 'packaging' / script), str(c), 'proj', *args], env=env,
                              capture_output=True, text=True, timeout=20)
    call('team.pl', 'set', 'claude-code', '--expect-revision', '0', '--operator-request', 'Fixture roles.')
    tm = call('team.pl', 'status').stdout
    phases = []
    replay_refused = False
    for rev, launch in enumerate(['l-A', 'l-B', 'l-A']):
        pl = call('team.pl', 'begin-launch', '--launch', launch, '--expect-roster-revision', str(rev))
        if pl.returncode != 0:
            replay_refused = rev == 2
            break
        seats = json.loads((c / 'state/team.json').read_text())['roster']['seats']
        def wf(*args, actor=None):
            e = {'MERCURY_LAUNCH_ID': launch, 'MERCURY_WORKFLOW_TEAM': tm}
            if actor:   # the strict binding tuple of this launch (S2c)
                seat = 'left' if seats['left']['participant'] == actor else 'right'
                e.update(MERCURY_AGENT=actor, MERCURY_SEAT=seat, MERCURY_INCARNATION=str(seats[seat]['incarnation']))
            return call('workflow.pl', *args, extra=e)
        wf('boot'); wf('ready', actor='claude-code'); wf('ready', actor='codex')
        if rev == 0:
            wf('start', 'fixture', '--operator-request', 'One task, no automatic continuation.', actor='claude-code')
        st = wf('status')
        phases.append(json.loads(st.stdout).get('phase') if st.returncode == 0 else st.stderr)
    check('R7-replayed-launch-cannot-reauthorise-old-task', replay_refused and phases == ['active', 'ask-user'], phases)

    # ---- R8: compatibility ids keep their authoritative kinds (coupled known+seat change) ----
    def swapped(inactive):
        st = base_state(protocol_version=2)
        r = zeta_roster()
        if inactive:   # codex retired (zeta on the right) and recorded with the claude kind
            r['known'][1]['kind'] = 'claude'
        else:          # both compatibility ids active with swapped kinds
            r['seats']['left'].update(participant='claude-code', kind='codex')
            r['seats']['right'] = {'participant': 'codex', 'kind': 'claude', 'incarnation': 3}
            r['known'][0]['kind'] = 'codex'; r['known'][1]['kind'] = 'claude'
        st['roster'] = r
        cc = new_collab(td, 'r8-%s' % inactive, st)
        return team(cc, 'status').returncode != 0 and team(cc, 'roster').returncode != 0
    check('R8-compatibility-id-kind-reassignment-refused', swapped(False) and swapped(True))

    # ---- R9: history actors and roles must be known (sentinels and omissions kept) ----
    def hist(entry, name):
        st = with_zeta(base_state(revision=1, history=[dict({'revision': 1, 'action': 'set', 'updated': 'T', 'reason': 'r',
                                                            'phase': 'formed', 'work_mode': 'dual'}, **entry)]))
        st['phase'] = 'unassigned'
        cc = new_collab(td, 'r9-' + name, st)
        return cc
    cc = hist({'author': 'codex', 'lead': 'codex', 'reviewer': 'claude-code', 'active_agent': 'unassigned'}, 'retired')
    pr = team(cc, 'status')
    pm = team(cc, 'set', 'zeta', '--expect-revision', '1', '--operator-request', 'z')
    check('R9-retired-known-history-accepted', pr.returncode == 0 and pm.returncode == 0, pr.stderr + pm.stderr)
    cc = hist({'author': 'operator', 'lead': 'unassigned', 'reviewer': 'unassigned'}, 'sentinels')
    check('R9-operator-and-unassigned-sentinels-accepted', team(cc, 'status').returncode == 0)
    bad = 0
    for name, entry in [('author', {'author': 'never-known'}), ('lead', {'author': 'operator', 'lead': 'never-known', 'reviewer': 'codex'}),
                        ('reviewer', {'author': 'operator', 'lead': 'codex', 'reviewer': 'also-never-known'}),
                        ('active', {'author': 'operator', 'active_agent': 'never-known'})]:
        cc = hist(entry, 'unknown-' + name)
        snap = raw(cc)
        r1 = team(cc, 'status'); r2 = team(cc, 'set', 'zeta', '--expect-revision', '1', '--operator-request', 'z')
        if not (r1.returncode != 0 and r2.returncode != 0 and raw(cc) == snap):
            bad += 1; check('R9-never-known-history-refused-' + name, False, r1.stdout + r2.stdout)
    if not bad:
        check('R9-never-known-history-refused-read-and-mutation', True)

    # ---- R10: allocation is durably published; a sync failure never reports success ----
    import shutil
    for where in ('file', 'dir'):
        root = Path(td) / ('sync-' + where)
        shutil.copytree(src / 'packaging', root / 'packaging'); shutil.copytree(src / 'bin', root / 'bin')
        tp = root / 'packaging/team.pl'
        code = tp.read_text()
        marker = 'SYNC_POINT_FILE' if where == 'file' else 'SYNC_POINT_DIR'
        if ('# ' + marker) not in code:
            check('R10-sync-point-present-' + where, False, marker)
            continue
        tp.write_text(code.replace('# ' + marker, 'fail("injected sync failure"); # ' + marker))
        cc = new_collab(td, 'r10-' + where)
        p = team(cc, 'begin-launch', '--launch', 'l-one', '--expect-roster-revision', '0', script=tp)
        visible = (cc / 'state/team.json').exists()
        check('R10-sync-failure-no-success-' + where,
              p.returncode != 0 and 'launch_id' not in p.stdout and (visible == (where == 'dir')), (p.stdout, p.stderr, visible))
        if where == 'dir':
            p2 = team(cc, 'begin-launch', '--launch', 'l-two', '--expect-roster-revision', '1')
            ro = read(cc).get('roster', {})
            check('R10-unconfirmed-allocation-is-burned', p2.returncode == 0 and ro.get('seats', {}).get('left', {}).get('incarnation') == 2, p2.stderr)

    # ---- R11: team mutations by a bound caller pass the shared bound-actor check (S2c) ----
    def bound_env(agent, seat=None, inc=None, launch=None):
        e = {}
        if seat: e['MERCURY_SEAT'] = seat
        if inc is not None: e['MERCURY_INCARNATION'] = str(inc)
        if launch: e['MERCURY_LAUNCH_ID'] = launch
        return e
    c = new_collab(td, 'r11')
    pl = team(c, 'set', 'codex', '--expect-revision', '0', '--operator-request', 'legacy agent edit', agent='claude-code')
    check('R11-legacy-bound-edit-without-workflow-authority-refused', pl.returncode != 0 and 'no-workflow-authority' in pl.stderr
          and not (c / 'state/team.json').exists(), pl.stderr)
    team(c, 'set', 'codex', '--expect-revision', '0', '--operator-request', 'Operator edit')
    (c / 'state/workflow.json').write_text(json.dumps({'launch': 'l-run'}))
    snap = raw(c)
    po = team(c, 'set', 'claude-code', '--expect-revision', '1', '--operator-request', 'x', agent='codex', extra=bound_env('codex', launch='l-old'))
    check('R11-legacy-other-launch-refused-unchanged', po.returncode != 0 and 'other-launch' in po.stderr and raw(c) == snap, po.stderr)
    pg = team(c, 'set', 'claude-code', '--expect-revision', '1', '--operator-request', 'x', agent='codex', extra=bound_env('codex', launch='l-run'))
    check('R11-legacy-running-launch-admitted', pg.returncode == 0, pg.stderr)
    team(c, 'begin-launch', '--launch', 'l-new', '--expect-roster-revision', '0')
    (c / 'state/workflow.json').write_text(json.dumps({'launch': 'l-new'}))
    ro = read(c)['roster']
    inc = ro['seats']['right']['incarnation']
    snap = raw(c)
    bad = []
    for name, e, why in [('missing-incarnation', bound_env('codex', 'right', None, 'l-new'), 'restart-required'),
                         ('stale-incarnation', bound_env('codex', 'right', inc - 1 if inc > 1 else 99, 'l-new'), 'stale-incarnation'),
                         ('wrong-seat', bound_env('codex', 'left', inc, 'l-new'), 'wrong-seat'),
                         ('other-launch', bound_env('codex', 'right', inc, 'l-run'), 'other-launch')]:
        p = team(c, 'set', 'codex', '--expect-revision', '2', '--operator-request', 'x', agent='codex', extra=e)
        if not (p.returncode != 0 and why in p.stderr and raw(c) == snap):
            bad.append((name, p.stderr))
    check('R11-strict-stale-tuples-refused-unchanged', not bad, bad)
    pz = team(c, 'set', 'zeta', '--expect-revision', '2', '--operator-request', 'x', agent='zeta', extra=bound_env('zeta', 'right', inc, 'l-new'))
    check('R11-strict-inactive-participant-refused', pz.returncode != 0 and raw(c) == snap, pz.stderr)
    pk = team(c, 'set', 'codex', '--expect-revision', '2', '--operator-request', 'x', agent='codex', extra=bound_env('codex', 'right', inc, 'l-new'))
    check('R11-strict-exact-tuple-admitted', pk.returncode == 0 and read(c)['lead'] == 'codex', pk.stderr)
    pop = team(c, 'set', 'claude-code', '--expect-revision', '3', '--operator-request', 'Operator edit')
    check('R11-operator-route-unchanged', pop.returncode == 0, pop.stderr)

print('\nroster: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
