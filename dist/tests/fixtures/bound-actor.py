# 2026-12-09 — protocol_version: 1: agentchange S2c — the shared bound-actor predicate (packaging/roster.pl).
"""Unit contract of MercuryRoster::assert_bound, called directly through Perl.
Unbound callers are the Operator/coordinator route; legacy (no binding) admits an active participant of
the running launch only; strict admits only the exact (participant, seat, incarnation, launch) tuple and
refuses a caller without an incarnation with restart-required. argv: SOURCE_ROOT
"""
import json, subprocess, sys
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-800:], flush=True)
PERL = r'''
require $ARGV[0]; require $ARGV[1];
my ($k)=MercuryAgentKinds::load_live($ARGV[2]);
my $r=JSON::PP->new->decode($ARGV[3]); my $c=JSON::PP->new->decode($ARGV[4]);
my ($ok,$why)=MercuryRoster::assert_bound($r,$c);
print(($ok?'ok':'refused').' '.($why//'')."\n");
'''
def bound(roster, ctx):
    p = subprocess.run(['perl', '-MJSON::PP', '-e', PERL, str(src/'packaging/agent-kinds.pl'), str(src/'packaging/roster.pl'),
                        str(src/'bin/mercury-live'), json.dumps(roster), json.dumps(ctx)], capture_output=True, text=True)
    return (p.stdout.strip() or p.stderr.strip())
legacy = {'schema':1,'roster_revision':0,'seats':{'left':{'participant':'claude-code','kind':'claude','incarnation':0},
          'right':{'participant':'codex','kind':'codex','incarnation':0}},'known':[{'participant':'claude-code','kind':'claude'},
          {'participant':'codex','kind':'codex'}],'next_incarnation':{'left':1,'right':1},'receipts':[]}
strict = json.loads(json.dumps(legacy))
strict['seats']['left']['incarnation']=4; strict['seats']['right']['incarnation']=4
strict['next_incarnation']={'left':5,'right':5}; strict['roster_revision']=4; strict['launch_id']='l-four'
strict['launches']=['l-one','l-two','l-three','l-four']; strict['binding']={'mode':'strict','since_launch':'l-one','since_roster_revision':1}
cases = [
 ('B1-unbound-is-operator-route', legacy, {}, 'ok unbound'),
 ('B1-unbound-is-operator-route-strict', strict, {'workflow_launch':'l-four'}, 'ok unbound'),
 ('B2-legacy-active-current-launch', legacy, {'actor':'codex','launch':'l-run','workflow_launch':'l-run'}, 'ok legacy'),
 ('B2-legacy-other-launch', legacy, {'actor':'codex','launch':'l-old','workflow_launch':'l-run'}, 'refused other-launch'),
 ('B2-legacy-no-workflow-authority', legacy, {'actor':'codex','launch':'l-run'}, 'refused no-workflow-authority'),
 ('B2-legacy-empty-workflow-launch', legacy, {'actor':'codex','launch':'l-run','workflow_launch':''}, 'refused no-workflow-authority'),
 ('B2-legacy-no-workflow-state-inactive', legacy, {'actor':'zeta'}, 'refused inactive-participant'),
 ('B2-legacy-inactive-id', legacy, {'actor':'zeta','launch':'l-run','workflow_launch':'l-run'}, 'refused inactive-participant'),
 ('B3-strict-exact-tuple', strict, {'actor':'codex','seat':'right','incarnation':'4','launch':'l-four','workflow_launch':'l-four'}, 'ok strict'),
 ('B3-strict-no-workflow-authority', strict, {'actor':'codex','seat':'right','incarnation':'4','launch':'l-four'}, 'refused no-workflow-authority'),
 ('B3-strict-empty-workflow-launch', strict, {'actor':'codex','seat':'right','incarnation':'4','launch':'l-four','workflow_launch':''}, 'refused no-workflow-authority'),
 ('B3-strict-missing-incarnation', strict, {'actor':'codex','seat':'right','launch':'l-four','workflow_launch':'l-four'}, 'refused restart-required'),
 ('B3-strict-stale-incarnation', strict, {'actor':'codex','seat':'right','incarnation':'3','launch':'l-four','workflow_launch':'l-four'}, 'refused stale-incarnation'),
 ('B3-strict-wrong-seat', strict, {'actor':'codex','seat':'left','incarnation':'4','launch':'l-four','workflow_launch':'l-four'}, 'refused wrong-seat'),
 ('B3-strict-other-launch', strict, {'actor':'codex','seat':'right','incarnation':'4','launch':'l-three','workflow_launch':'l-four'}, 'refused other-launch'),
 ('B3-strict-workflow-launch-mismatch', strict, {'actor':'codex','seat':'right','incarnation':'4','launch':'l-four','workflow_launch':'l-three'}, 'refused other-launch'),
 ('B3-strict-inactive-id', strict, {'actor':'zeta','seat':'right','incarnation':'4','launch':'l-four','workflow_launch':'l-four'}, 'refused inactive-participant'),
 ('B3-strict-malformed-incarnation', strict, {'actor':'codex','seat':'right','incarnation':'4x','launch':'l-four','workflow_launch':'l-four'}, 'refused stale-incarnation'),
 ('B4-legacy-with-stale-tuple-is-refused', legacy, {'actor':'codex','seat':'left','incarnation':'0','launch':'l-run','workflow_launch':'l-run'}, 'refused wrong-seat'),
]
for label, r, c, want in cases:
    got = bound(r, c)
    check(label, got == want, got)
# ---- W: workflow mutations by a bound caller (real team.pl + workflow.pl, disposable state) ----
import tempfile
with tempfile.TemporaryDirectory(prefix='mercury-bound-') as td:
    c = Path(td)/'fixture'; (c/'state').mkdir(parents=True)
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: fixture\nfrom: claude-code\nto: claude-code\nstatus: in-progress\n')
    base = dict(HOME=td, PATH='/usr/bin:/bin', LANG='C.UTF-8')
    def call(script, *args, extra=None):
        return subprocess.run(['perl', str(src/'packaging'/script), str(c), 'fixture', *args], env={**base, **(extra or {})},
                              capture_output=True, text=True, timeout=20)
    call('team.pl', 'set', 'claude-code', '--expect-revision', '0', '--operator-request', 'roles')
    tm = call('team.pl', 'status').stdout
    def wf(*args, launch, agent=None, seat=None, inc=None):
        e = {'MERCURY_LAUNCH_ID': launch, 'MERCURY_WORKFLOW_TEAM': tm}
        if agent: e['MERCURY_AGENT'] = agent
        if seat: e['MERCURY_SEAT'] = seat
        if inc is not None: e['MERCURY_INCARNATION'] = str(inc)
        return call('workflow.pl', *args, extra=e)
    wf('boot', launch='l-one')
    p = wf('ready', launch='l-one', agent='codex')
    check('W1-legacy-running-launch-ready', p.returncode == 0, p.stderr)
    p = wf('ready', launch='l-old', agent='codex')
    check('W1-legacy-other-launch-refused', p.returncode != 0, p.stderr)
    call('team.pl', 'begin-launch', '--launch', 'l-two', '--expect-roster-revision', '0')
    inc = json.loads((c/'state/team.json').read_text())['roster']['seats']['right']['incarnation']
    wf('boot', launch='l-two')
    snap = (c/'state/workflow.json').read_bytes()
    bad = []
    for name, kw, why in [('missing-incarnation', dict(seat='right'), 'restart-required'),
                          ('stale-incarnation', dict(seat='right', inc=inc + 7), 'stale-incarnation'),
                          ('wrong-seat', dict(seat='left', inc=inc), 'wrong-seat'),
                          ('inactive', dict(seat='right', inc=inc), 'inactive-participant')]:
        agent = 'zeta' if name == 'inactive' else 'codex'
        p = wf('ready', launch='l-two', agent=agent, **kw)
        if not (p.returncode != 0 and (why in p.stderr or name == 'inactive') and (c/'state/workflow.json').read_bytes() == snap):
            bad.append((name, p.stderr))
    check('W2-strict-stale-tuples-refused-state-unchanged', not bad, bad)
    p = wf('ready', launch='l-two', agent='codex', seat='right', inc=inc)
    check('W2-strict-exact-tuple-ready', p.returncode == 0, p.stderr)
    p = wf('ready', launch='l-one', agent='codex', seat='right', inc=inc)
    check('W2-strict-old-launch-refused', p.returncode != 0, p.stderr)
    # W4: bound boot/sync are refused before any write, including pending projection recovery (R2).
    import hashlib
    handoff = (c/'HANDOFF.md').read_text()
    wsnap = (c/'state/workflow.json').read_text()
    def pending():
        (c/'HANDOFF.md').write_text(handoff)
        s = json.loads(wsnap); after = handoff.replace('to: claude-code', 'to: codex')
        s['projection'] = dict(before=hashlib.sha256(handoff.encode()).hexdigest(), after=hashlib.sha256(after.encode()).hexdigest(), body=after)
        (c/'state/workflow.json').write_text(json.dumps(s))
    def shas():
        return (hashlib.sha256((c/'HANDOFF.md').read_bytes()).hexdigest(), hashlib.sha256((c/'state/workflow.json').read_bytes()).hexdigest())
    bad = []
    for verb in ('boot', 'sync'):
        pending(); before = shas()
        p = wf(verb, launch='l-two', agent='codex', seat='right', inc=inc)
        if not (p.returncode != 0 and 'coordinator-owned' in p.stderr and shas() == before):
            bad.append((verb, p.returncode, p.stderr))
    check('W4-bound-boot-and-sync-refused-before-projection-recovery', not bad, bad)
    pending(); before = shas()
    p = wf('sync', launch='l-two')
    check('W4-unbound-sync-recovers-projection', p.returncode == 0 and shas() != before, p.stderr)
    (c/'HANDOFF.md').write_text(handoff); (c/'state/workflow.json').write_text(wsnap)
    # W5: missing or empty workflow authority refuses a bound write (team and workflow bytes unchanged) (R1).
    tsnap = (c/'state/team.json').read_bytes()
    bad = []
    for label, state in (('absent', None), ('empty-launch', {'launch': ''})):
        if state is None: (c/'state/workflow.json').unlink()
        else: (c/'state/workflow.json').write_text(json.dumps(state))
        wbytes = (c/'state/workflow.json').read_bytes() if state is not None else None
        p = call('team.pl', 'set', 'codex', '--expect-revision', str(json.loads(tsnap)['revision']), '--operator-request', 'x',
                 extra={'MERCURY_AGENT': 'codex', 'MERCURY_SEAT': 'right', 'MERCURY_INCARNATION': str(inc), 'MERCURY_LAUNCH_ID': 'l-two'})
        after_w = (c/'state/workflow.json').read_bytes() if (c/'state/workflow.json').exists() else None
        if not (p.returncode != 0 and 'no-workflow-authority' in p.stderr and (c/'state/team.json').read_bytes() == tsnap and after_w == wbytes):
            bad.append((label, p.stderr))
    check('W5-missing-workflow-authority-refuses-bound-team-write', not bad, bad)
    (c/'state/workflow.json').write_text(wsnap)
    p = wf('boot', launch='l-three')
    check('W3-coordinator-route-unbound-unchanged', p.returncode == 0, p.stderr)
# ---- S: lifecycle (mercury-shutdown) — agents only begin/acknowledge, as the exact binding ----
with tempfile.TemporaryDirectory(prefix='mercury-bound-sd-') as td:
    base = dict(HOME=td, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', MERCURY_DISABLE_LOCAL_PROFILE='1',
                MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def mercury(*args):
        p = subprocess.run(['bash', str(src/'bin/mercury'), *args], env=base, cwd=td, capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, (args, p.stdout, p.stderr)
    mercury('init', str(Path(td)/'.mercury'))
    (Path(td)/'repo').mkdir()
    mercury('add-project', 'Proj', str(Path(td)/'repo'))
    c = next(x for x in (Path(td)/'.mercury/projects').iterdir() if x.name != 'mercury')
    pid = c.name
    (c/'state/live').mkdir(parents=True, exist_ok=True)
    def team_pl(*args, extra=None):
        return subprocess.run(['perl', str(src/'packaging/team.pl'), str(c), pid, *args], env={**base, **(extra or {})},
                              capture_output=True, text=True, timeout=20)
    team_pl('set', 'claude-code', '--expect-revision', '0', '--operator-request', 'roles')
    team_pl('begin-launch', '--launch', 'l-two', '--expect-roster-revision', '0')
    inc = json.loads((c/'state/team.json').read_text())['roster']['seats']['left']['incarnation']
    def sd(*args, agent=None, seat=None, inc=None, launch='l-two'):
        e = {'MERCURY_LAUNCH_ID': launch}
        if agent: e['MERCURY_AGENT'] = agent
        if seat: e['MERCURY_SEAT'] = seat
        if inc is not None: e['MERCURY_INCARNATION'] = str(inc)
        return subprocess.run(['perl', str(src/'bin/mercury-shutdown'), args[0], str(c), pid, *args[1:]],
                              env={**base, **e}, capture_output=True, text=True, timeout=20)
    bad = [v for v in ('cancel', 'resume', 'deliver', 'prompt', 'force')
           if 'not available to a bound agent' not in sd(v, 'r-1', 'claude-code', agent='claude-code').stderr]
    check('S1-operator-lifecycle-verbs-refuse-bound-agents', not bad, bad)
    wfstate = json.dumps({'protocol_version': 1, 'project_id': pid, 'revision': 0, 'launch': 'l-two',
        'ready': {}, 'receipts': {}, 'asked': 0, 'continued': 0, 'standing_lead': 'unassigned', 'task': None})
    (c/'state/workflow.json').write_text(wfstate)
    p = sd('begin', 'r-1', 'claude-code', agent='claude-code', seat='left', inc=inc + 5)
    check('S2-begin-stale-incarnation-refused', 'binding refused (stale-incarnation)' in p.stderr, p.stderr)
    p = sd('acknowledge', 'r-1', 'claude-code', '/x', agent='claude-code', seat='left')
    check('S2-acknowledge-missing-incarnation-refused', 'binding refused (restart-required)' in p.stderr, p.stderr)
    (c/'state/workflow.json').unlink()
    p = sd('begin', 'r-1', 'claude-code', agent='claude-code', seat='left', inc=inc)
    check('S2-begin-without-workflow-authority-refused', 'binding refused (no-workflow-authority)' in p.stderr, p.stderr)
    (c/'state/workflow.json').write_text(wfstate)
    p = sd('begin', 'r-1', 'claude-code', agent='claude-code', seat='left', inc=inc)
    check('S2-begin-exact-binding-passes-the-check', p.returncode != 0 and 'binding refused' not in p.stderr, p.stderr)
    # S3: the lifecycle's team-lock wait is bounded (R3): an exclusive holder that never releases yields a
    # bounded refusal for begin and acknowledge; a timely release succeeds past the lock.
    import fcntl as _fcntl, time as _time
    holder = open(c/'state/team.lock', 'a+'); _fcntl.flock(holder, _fcntl.LOCK_EX)
    slow = []
    for verb, extra_args in (('begin', ()), ('acknowledge', ('/x',))):
        t0 = _time.time(); p = sd(verb, 'r-1', 'claude-code', *extra_args, agent='claude-code', seat='left', inc=inc); dt = _time.time() - t0
        if not (p.returncode != 0 and dt < 8 and 'team state is busy' in p.stderr): slow.append((verb, round(dt, 1), p.stderr))
    check('S3-lifecycle-team-lock-wait-bounded', not slow, slow)
    import threading
    threading.Timer(0.5, lambda: _fcntl.flock(holder, _fcntl.LOCK_UN)).start()
    p = sd('begin', 'r-1', 'claude-code', agent='claude-code', seat='left', inc=inc)
    check('S3-timely-release-passes-the-lock', 'team state is busy' not in p.stderr and 'binding refused' not in p.stderr, p.stderr)
    holder.close()
    # ---- X: shell writers (plan, memory, plan-ctl) run under team.lock as the exact binding ----
    import time, shutil
    tup = dict(agent='claude-code', seat='left', inc=inc)
    def writer(prog, *args, agent=None, seat=None, inc=None, launch='l-two', extra=None, root=src):
        e = {'MERCURY_LAUNCH_ID': launch, 'MERCURY_HOME': str(Path(td)/'.mercury'), 'MERCURY_COLLAB': str(c),
             'MERCURY_PROJECT_ID': pid}
        if agent: e['MERCURY_AGENT'] = agent
        if seat: e['MERCURY_SEAT'] = seat
        if inc is not None: e['MERCURY_INCARNATION'] = str(inc)
        e.update(extra or {})
        return subprocess.run(['bash', str(root/'bin'/prog), *args], env={**base, **e}, capture_output=True, text=True, timeout=60)
    p = writer('mercury-plan', 'init', 'p-stale', agent='claude-code', seat='left', inc=inc + 3)
    check('X1-plan-init-stale-binding-refused-nothing-written', p.returncode != 0 and 'binding refused' in p.stderr
          and not (c/'plans/p-stale.md').exists(), p.stdout + p.stderr)
    p = writer('mercury-plan', 'init', 'p-ok', **tup)
    check('X1-plan-init-exact-binding-writes', p.returncode == 0 and (c/'plans/p-ok.md').exists(), p.stdout + p.stderr)
    p = writer('mercury-plan', 'init', 'p-op')
    check('X1-plan-init-operator-route-unchanged', p.returncode == 0 and (c/'plans/p-op.md').exists(), p.stderr)
    p = writer('mercury-memory', 'prune-state', agent='claude-code', seat='left')
    check('X2-memory-write-missing-incarnation-refused', p.returncode != 0 and 'restart-required' in p.stderr, p.stderr)
    p = writer('mercury-memory', 'prune-state', '--dry-run', agent='claude-code', seat='left')
    check('X2-memory-read-only-dry-run-not-gated', p.returncode == 0, p.stderr)
    p = writer('mercury-memory', 'prune-state', **tup)
    check('X2-memory-write-exact-binding', p.returncode == 0, p.stderr)
    p = writer('mercury-live', 'plan-ctl', 'pause', agent='claude-code', seat='left', inc=inc + 3)
    check('X3-plan-ctl-direct-entry-stale-binding-refused', p.returncode != 0 and 'binding refused' in p.stderr, p.stderr)
    p = writer('mercury-plan', 'init', 'p-forged', agent='claude-code', seat='left', inc=inc + 3, extra={'MERCURY_TEAM_LOCK_FD': '0'})
    check('X4-forged-lock-variable-not-trusted', p.returncode != 0 and 'binding refused' in p.stderr
          and not (c/'plans/p-forged.md').exists(), p.stderr)
    # X5: a writer paused after validation holds team.lock; a roster transition waits for its committed write,
    # and afterwards the old incarnation's write is refused. The pause lives in a fixture copy, not production.
    hold = Path(td)/'hold'
    shutil.copytree(src/'bin', hold/'bin'); shutil.copytree(src/'packaging', hold/'packaging')
    for extra_dir in ('templates', 'docs'):
        if (src/extra_dir).exists(): shutil.copytree(src/extra_dir, hold/extra_dir, symlinks=True)
    mp = hold/'bin/mercury-plan'
    code = mp.read_text()
    marker = 'init)     plan_bound_writer "$@"; shift; cmd_init "$@" ;;'
    if marker in code:
        mp.write_text(code.replace(marker, 'init)     plan_bound_writer "$@"; shift; [ -n "${MERCURY_TEAM_LOCK_FD:-}" ] && sleep 2; cmd_init "$@" ;;'))
        e = {**base, 'MERCURY_LAUNCH_ID': 'l-two', 'MERCURY_HOME': str(Path(td)/'.mercury'), 'MERCURY_COLLAB': str(c),
             'MERCURY_PROJECT_ID': pid, 'MERCURY_AGENT': 'claude-code', 'MERCURY_SEAT': 'left', 'MERCURY_INCARNATION': str(inc)}
        bg = subprocess.Popen(['bash', str(mp), 'init', 'p-held'], env=e, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(0.8)
        rr = json.loads((c/'state/team.json').read_text())['roster']['roster_revision']
        t0 = time.time()
        pl = team_pl('begin-launch', '--launch', 'l-three', '--expect-roster-revision', str(rr))
        waited = time.time() - t0
        bg.wait(timeout=30)
        written = (c/'plans/p-held.md').exists()
        check('X5-transition-waits-for-the-locked-writer', pl.returncode == 0 and waited >= 0.8 and bg.returncode == 0 and written,
              (waited, pl.stderr, bg.returncode, written))
        p = writer('mercury-plan', 'init', 'p-after', agent='claude-code', seat='left', inc=inc, launch='l-two')
        check('X5-old-incarnation-refused-after-transition', p.returncode != 0 and 'binding refused' in p.stderr
              and not (c/'plans/p-after.md').exists(), p.stderr)
    else:
        check('X5-hold-marker-present', False, 'mercury-plan init branch changed')
    # ---- X6–X10 (codex s2c-r2 R4/R5): an inherited descriptor proves nothing by itself ----
    import os, fcntl as _f
    def with_fd(fdlock, prog, *args, **kw):
        fd = os.open(str(c/'state/team.lock'), os.O_RDWR)
        if fdlock: _f.flock(fd, fdlock)
        try:
            e = {'MERCURY_TEAM_LOCK_FD': str(fd)}; e.update(kw.pop('extra', {}))
            p = subprocess.run(['bash', str(src/'bin'/prog), *args], env={**base, 'MERCURY_LAUNCH_ID': kw.pop('launch', 'l-three'),
                'MERCURY_HOME': str(Path(td)/'.mercury'), 'MERCURY_COLLAB': str(c), 'MERCURY_PROJECT_ID': pid,
                'MERCURY_AGENT': 'claude-code', 'MERCURY_SEAT': 'left', 'MERCURY_INCARNATION': str(kw.pop('inc')), **e},
                pass_fds=(fd,), capture_output=True, text=True, timeout=60)
        finally:
            os.close(fd)
        return p
    ro = json.loads((c/'state/team.json').read_text())['roster']; cur = ro['seats']['left']['incarnation']
    (c/'state/workflow.json').write_text(json.dumps({**json.loads((c/'state/workflow.json').read_text()), 'launch': ro['launch_id']}))
    bad = []
    for name, prog, args in (('plan', 'mercury-plan', ('init', 'p-fd-stale')), ('memory', 'mercury-memory', ('prune-state',)),
                             ('plan-ctl', 'mercury-live', ('plan-ctl', 'pause'))):
        for lockmode, label in ((0, 'unlocked'), (_f.LOCK_SH, 'shared')):
            p = with_fd(lockmode, prog, *args, inc=cur + 9, launch=ro['launch_id'])
            if not (p.returncode != 0 and 'binding refused' in p.stderr): bad.append((name, label, p.returncode, p.stderr[-200:]))
    check('X6-inherited-team-lock-descriptor-never-skips-the-binding-check', not bad and not (c/'plans/p-fd-stale.md').exists(), bad)
    # X7: an independent exclusive holder blocks a current-tuple writer that inherited an unlocked descriptor.
    holder = os.open(str(c/'state/team.lock'), os.O_RDWR); _f.flock(holder, _f.LOCK_EX)
    fd = os.open(str(c/'state/team.lock'), os.O_RDWR)
    proc = subprocess.Popen(['bash', str(src/'bin/mercury-plan'), 'init', 'p-fd-wait'], env={**base, 'MERCURY_LAUNCH_ID': ro['launch_id'],
        'MERCURY_HOME': str(Path(td)/'.mercury'), 'MERCURY_COLLAB': str(c), 'MERCURY_PROJECT_ID': pid, 'MERCURY_AGENT': 'claude-code',
        'MERCURY_SEAT': 'left', 'MERCURY_INCARNATION': str(cur), 'MERCURY_TEAM_LOCK_FD': str(fd)}, pass_fds=(fd,),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    os.close(fd)
    time.sleep(1.0)
    during = (c/'plans/p-fd-wait.md').exists()
    _f.flock(holder, _f.LOCK_UN); os.close(holder)
    proc.wait(timeout=30)
    check('X7-exclusive-holder-blocks-inherited-descriptor-writer', not during and proc.returncode == 0 and (c/'plans/p-fd-wait.md').exists(),
          (during, proc.returncode, proc.stderr.read()[-300:]))
    # X8: legitimate nested continuation (plan -> plan-ctl) with the current tuple still works.
    p = writer('mercury-plan', 'start', 'p-ok', agent='claude-code', seat='left', inc=cur, launch=ro['launch_id'])
    check('X8-nested-plan-to-plan-ctl-continuation', 'binding refused' not in p.stderr, p.stdout + p.stderr)
    # X9 (R5): memory write classification follows argv tokens.
    p = writer('mercury-memory', 'recall', 'a --packet b', agent='claude-code', seat='left', inc=cur + 9, launch=ro['launch_id'])
    check('X9-query-text-containing-option-is-read-only', p.returncode == 0 and 'binding refused' not in p.stderr, p.stderr)
    p = writer('mercury-memory', 'recall', '--packet', 'anything', agent='claude-code', seat='left', inc=cur + 9, launch=ro['launch_id'])
    check('X9-real-packet-write-is-gated', p.returncode != 0 and 'binding refused' in p.stderr, p.stderr)
    p = writer('mercury-memory', 'prune-state', '--days', '--dry-run', agent='claude-code', seat='left', inc=cur + 9, launch=ro['launch_id'])
    check('X9-dry-run-classification-uses-tokens', 'binding refused' in p.stderr, p.stdout + p.stderr)
print('\nbound-actor: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
