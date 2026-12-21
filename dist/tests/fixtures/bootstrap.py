# 2026-12-10 — protocol_version: 1: agentchange S2d-3 — provisional bootstrap roster, bound registration and adoption.
"""S2 plan r3 P4 + disposition B1/B2 + S2d-3 plan disposition (R1-R3). Hermetic: a disposable HOME with a real
`mercury-init --layout v2` home; provisional records via `mercury add-project --provisional`; the launcher is NOT
used (S2d-3 is unwired; the fixture performs the provisional begin-launch S2d-4 will perform). argv: SOURCE_ROOT"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

src = Path(sys.argv[1]).resolve(); MERC = src/'bin/mercury'; TEAM = src/'packaging/team.pl'; WF = src/'packaging/workflow.pl'
T = Path(tempfile.mkdtemp(prefix='mercury-bootstrap-')); H = T/'home'; H.mkdir(); HR = H/'.mercury'
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-900:], flush=True)
BASE = dict(HOME=str(H), USER='tester', PATH=os.environ['PATH'], LANG='C.UTF-8', TMPDIR=str(T), MERCURY_DISABLE_LOCAL_PROFILE='1',
            MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_AUDIT='0', MERCURY_LOCK_WAIT_SECONDS='5')
def run(*a, env=None, timeout=120, stdin=None, pass_fds=()):
    return subprocess.run(list(map(str, a)), env=dict(BASE, **(env or {})), capture_output=True, text=True, timeout=timeout, input=stdin, pass_fds=pass_fds)
p = run('bash', src/'bin/mercury-init', HR, '--layout', 'v2')
if p.returncode != 0: print('FATAL init', p.stdout, p.stderr); sys.exit(1)
n = 0
def provisional(label):
    p = run('bash', MERC, 'add-project', '--provisional', label); assert p.returncode == 0, p.stderr
    c = HR/'projects'/label; assert (c/'project.md').is_file(), p.stdout; return c
def repo(name): r = T/'repos'/name; r.mkdir(parents=True, exist_ok=True); return r
def begin(c, launch, expect=0): return run('perl', TEAM, c, c.name, 'begin-launch', '--launch', launch, '--expect-roster-revision', expect)
def pane(c, agent, launch, inc=1, seat=None, mode='MERCURY_FIRST_CONTACT'):
    seat = seat or ('left' if agent == 'claude-code' else 'right')
    e = dict(MERCURY_AGENT=agent, MERCURY_LAUNCH_ID=launch, MERCURY_HOME=str(HR), MERCURY_COLLAB=str(c), MERCURY_PROJECT_ID=c.name, MERCURY_WORKFLOW='0', **{mode: '1'})
    if inc is not None: e.update(MERCURY_SEAT=seat, MERCURY_INCARNATION=str(inc))
    return e
def jread(p):
    try: return json.loads(Path(p).read_text())
    except Exception: return None
def state(c): return (c/'project.md').read_text().split('state: ')[1].split('\n')[0] if (c/'project.md').exists() else None
def files(c): return {str(x.relative_to(c)): x.read_bytes() for x in sorted(c.rglob('*')) if x.is_file() and 'state/audit' not in str(x) and not x.name.endswith('.lock')}
def adopted(c, launch):
    t, w = jread(c/'state/team.json'), jread(c/'state/workflow.json')
    return (state(c) == 'ready' and t and t.get('roster', {}).get('launch_id') == launch and 'phase' not in t['roster'] and
            w and w.get('launch') == launch and w.get('receipts') == {} and w.get('task') is None and not (c/'state/roster.provisional.json').exists())

# P1: provisional begin-launch writes only the provisional roster
c = provisional('p1')
p = begin(c, 'l-p1'); pr = jread(c/'state/roster.provisional.json') or {}
check('P1-provisional-begin-launch', p.returncode == 0 and pr and pr.get('phase') == 'bootstrap' and pr.get('launch_id') == 'l-p1' and pr.get('binding', {}).get('mode') == 'strict'
      and pr.get('seats', {}).get('left', {}).get('incarnation') == 1 and pr.get('seats', {}).get('right', {}).get('incarnation') == 1, (p.stderr, pr))
check('P1-no-team-or-workflow-state', not (c/'state/team.json').exists() and not (c/'state/workflow.json').exists())
check('P1-revision-and-reuse-refused', begin(c, 'l-p1b', 0).returncode != 0 and begin(c, 'l-p1', 1).returncode != 0)
r = run('perl', TEAM, c, c.name, 'roster'); check('P1-roster-reads-provisional', r.returncode == 0 and json.loads(r.stdout).get('launch_id') == 'l-p1', r.stdout + r.stderr)
r = run('bash', MERC, 'team', 'status', env=pane(c, 'codex', 'l-p1')); check('P1-other-team-verbs-still-refused-while-provisional', r.returncode != 0, r.stdout)
# P2: bound finalize (add-project, registrar) adopts; then both panes are bound in the same launch
r = run('bash', MERC, 'add-project', 'Project One', repo('r1'), env=pane(c, 'codex', 'l-p1'))
check('P2-bound-finalize-adopts', r.returncode == 0 and adopted(c, 'l-p1'), (r.stdout, r.stderr, jread(c/'state/workflow.json')))
t = jread(c/'state/team.json') or {}
check('P2-team-roster-carries-provisional-incarnations-and-binding', pr and t.get('roster', {}).get('seats') == pr.get('seats') and t.get('roster', {}).get('binding') == pr.get('binding'), t.get('roster'))
for agent in ('claude-code', 'codex'):
    e = dict(pane(c, agent, 'l-p1'), MERCURY_WORKFLOW='1'); e.pop('MERCURY_FIRST_CONTACT')
    r = run('bash', MERC, 'workflow', 'ready', env=e)
    check('P2-same-session-workflow-ready-' + agent, r.returncode == 0, r.stdout + r.stderr)
# P3: refusals with no write
for tag, kw in (('stale-incarnation', dict(inc=2)), ('other-launch', dict(launch='l-x')), ('inactive-id', dict(agent='zeta'))):
    c3 = provisional('p3-' + tag); begin(c3, 'l-' + tag); before = files(c3)
    r = run('bash', MERC, 'add-project', 'P3', repo('r3' + tag), env=pane(c3, kw.get('agent', 'codex'), kw.get('launch', 'l-' + tag), inc=kw.get('inc', 1)))
    check('P3-refused-no-write-' + tag, r.returncode != 0 and files(c3) == before, (r.stdout, r.stderr))
# P4: legacy provisional session (no provisional roster): bound restart-required; Operator finalize works (B1)
c4 = provisional('p4'); before = files(c4)
r = run('bash', MERC, 'add-project', 'P4', repo('r4'), env=pane(c4, 'codex', 'l-p4', inc=None))
check('P4-legacy-bound-restart-required', r.returncode != 0 and 'restart-required' in r.stderr and files(c4) == before, (r.stdout, r.stderr))
r = run('bash', MERC, 'add-project', '--finalize', 'p4', 'P4', repo('r4'))
check('P4-operator-finalize-works', r.returncode == 0 and state(c4) == 'ready' and not (c4/'state/workflow.json').exists(), r.stderr)
# P5: import, bound and --finalize
SECTIONS_TAIL = '\n## Decisions\n- none.\n\n## Risks & Known Issues\n- none.\n\n## Verification\n- none.\n\n## References\nnone\n'
def dossier(name, rp):
    d = T/(name + '.md'); d.write_text(f'mercury_transfer_version: 1\nproject_name: {name}\nrepo_dir: {rp}\ncollab_dir: {T}/ignored\ncreated: 2026-12-10T00:00:00Z\nsource: external session (test fixture)\n\n## Mission\nm\n\n## First Job\nf\n\n## Repo State\nr\n\n## Completed Work\n- none.\n\n## In-Flight / Next Steps\n- none.\n' + SECTIONS_TAIL); return d
c5 = provisional('p5'); begin(c5, 'l-p5')
r = run('bash', MERC, 'import', dossier('Five', repo('r5')), env=pane(c5, 'codex', 'l-p5', mode='MERCURY_IMPORT_MODE'))
check('P5-bound-import-adopts', r.returncode == 0 and adopted(c5, 'l-p5'), (r.stdout, r.stderr))
c5b = provisional('p5b'); begin(c5b, 'l-p5b')
r = run('bash', MERC, 'import', '--finalize', 'p5b', dossier('FiveB', repo('r5b')))
check('P5-operator-import-finalize-adopts-pending-bootstrap', r.returncode == 0 and adopted(c5b, 'l-p5b'), (r.stdout, r.stderr))
r = run('bash', MERC, 'import', '--dry-run', dossier('FiveB', repo('r5b')), env=pane(c5b, 'codex', 'l-p5b', mode='MERCURY_IMPORT_MODE'))
check('P5-import-dry-run-on-completed-ready-record-refused', r.returncode != 0 and 'already finalized' in r.stderr, r.stderr)
# P6: crash after steps 2-5, recovered by a finalize retry (add-project and import CLIs) and by a team command
def crash_case(tag, step, how):
    c6 = provisional(f'p6-{tag}'); begin(c6, f'l-{tag}'); rp = repo('r6' + tag)
    imp = how == 'import'
    first = (['import', dossier('Six' + tag, rp)] if imp else ['add-project', 'Six' + tag, rp])
    e = pane(c6, 'codex', f'l-{tag}', mode='MERCURY_IMPORT_MODE' if imp else 'MERCURY_FIRST_CONTACT')
    r = run('bash', MERC, *first, env=dict(e, MERCURY_BOOTSTRAP_CRASH_AFTER=str(step)))
    crashed = r.returncode != 0 and (c6/'state/roster.provisional.json').exists() == (step < 5)
    if how in ('add-project', 'import'): r2 = run('bash', MERC, *first, env=e)
    else: r2 = run('perl', TEAM, c6, c6.name, 'status')
    # after step 5 the transaction is complete: a finalize retry is an ordinary 'already finalized' refusal
    want = (r2.returncode != 0 and 'already finalized' in r2.stderr) if (step == 5 and how != 'team') else r2.returncode == 0
    check(f'P6-crash-after-{step}-recovered-by-{how}', crashed and want and adopted(c6, f'l-{tag}'), (r.returncode, r.stderr[-300:], r2.stdout[-200:], r2.stderr[-400:]))
k = 0
for step in (2, 3, 4, 5):
    for how in ('add-project', 'import', 'team'):
        k += 1; crash_case(f'{step}{how[0]}{k}', step, how)
cdone = HR/'projects/p1'; r = run('bash', MERC, 'add-project', 'Project One', repo('r1'), env=pane(cdone, 'codex', 'l-p1'))
check('P6-completed-ready-record-still-refused', r.returncode != 0 and 'already finalized' in r.stderr, r.stderr)
# P7: conflicting workflow evidence keeps everything and names the conflict
c7 = provisional('p7'); begin(c7, 'l-p7')
(c7/'state').mkdir(exist_ok=True)
wf = {'protocol_version': 1, 'project_id': 'p7', 'revision': 3, 'launch': 'l-other', 'ready': {}, 'receipts': {}, 'asked': 0, 'continued': 0, 'standing_lead': 'unassigned', 'task': None}
(c7/'state/workflow.json').write_text(json.dumps(wf)); wb = (c7/'state/workflow.json').read_bytes()
r = run('bash', MERC, 'add-project', 'Seven', repo('r7'), env=pane(c7, 'codex', 'l-p7'))
check('P7-conflict-named-provisional-kept-workflow-untouched', r.returncode != 0 and 'conflict' in r.stderr and (c7/'state/roster.provisional.json').exists() and (c7/'state/workflow.json').read_bytes() == wb, (r.stdout, r.stderr))
# matching prior adoption is accepted
c7b = provisional('p7b'); begin(c7b, 'l-p7b')
(c7b/'state/workflow.json').write_text(json.dumps(dict(wf, project_id='p7b', launch='l-p7b', revision=0)))
r = run('bash', MERC, 'add-project', 'SevenB', repo('r7b'), env=pane(c7b, 'codex', 'l-p7b'))
check('P7-matching-prior-adoption-accepted', r.returncode == 0 and state(c7b) == 'ready' and not (c7b/'state/roster.provisional.json').exists(), (r.stdout, r.stderr))
# P8: direct internal entries without the inherited exclusive descriptor / transaction are refused
c8 = provisional('p8'); begin(c8, 'l-p8'); before = files(c8)
r1 = run('perl', TEAM, c8, c8.name, 'complete-bootstrap'); r2 = run('perl', WF, c8, c8.name, 'adopt-launch')
r3 = run('perl', TEAM, c8, c8.name, 'complete-bootstrap', env=dict(MERCURY_TEAM_LOCK_FD='0'))
check('P8-direct-internal-entries-refused', r1.returncode != 0 and r2.returncode != 0 and r3.returncode != 0 and files(c8) == before, (r1.stderr, r2.stderr, r3.stderr))
# P9: race with a competing begin-launch
c9 = provisional('p9'); begin(c9, 'l-p9'); ready, release = T/'p9.ready', T/'p9.release'
th = {}
def fin(): th['r'] = run('bash', MERC, 'add-project', 'Nine', repo('r9'), env=dict(pane(c9, 'codex', 'l-p9'), MERCURY_BOOTSTRAP_PAUSE=f'{ready}:{release}'))
t1 = threading.Thread(target=fin); t1.start()
for _ in range(400):
    if ready.exists(): break
    time.sleep(0.05)
t0 = time.monotonic(); res = {}
def bl(): res['b'] = begin(c9, 'l-p9-next', 1); res['t'] = time.monotonic() - t0
t2 = threading.Thread(target=bl); t2.start(); time.sleep(1.0); waited = t2.is_alive(); release.write_text('go'); t1.join(); t2.join()
t9 = jread(c9/'state/team.json') or {}; w9 = jread(c9/'state/workflow.json') or {}
# r2: the waiter re-reads under the lock and runs against the REGISTERED roster (revision 1 after adoption)
check('P9-competing-begin-launch-waits-for-finalizer', ready.exists() and waited and th['r'].returncode == 0 and res['b'].returncode == 0 and state(c9) == 'ready'
      and w9.get('launch') == 'l-p9' and t9.get('roster', {}).get('launch_id') == 'l-p9-next' and not (c9/'state/roster.provisional.json').exists(), (waited, th['r'].stderr[-300:], res['b'].stderr))
c9b = provisional('p9b'); begin(c9b, 'l-p9b'); begin(c9b, 'l-p9b-2', 1); before = files(c9b)
r = run('bash', MERC, 'add-project', 'NineB', repo('r9b'), env=pane(c9b, 'codex', 'l-p9b'))
check('P9-begin-launch-won-first-finalizer-refused-before-rename', r.returncode != 0 and files(c9b) == before and state(c9b) == 'provisional', (r.stdout, r.stderr))
# P10: audit enabled with the vocabulary boundary present: observation + adoption + same-session ready, no lock cycle
S = T/'audit-store'; AUD = dict(MERCURY_AUDIT='1', MERCURY_AUDIT_STORE=str(S))
run('perl', src/'packaging/audit/store.pl', 'init', S); q = run('perl', src/'packaging/audit/store.pl', 'ensure-vocabulary-boundary', S)
c10 = provisional('p10'); begin(c10, 'l-p10')
try:
    r = run('bash', MERC, 'add-project', 'Ten', repo('r10'), env=dict(pane(c10, 'codex', 'l-p10'), **AUD), timeout=60)
    ok = r.returncode == 0 and adopted(c10, 'l-p10')
except subprocess.TimeoutExpired as x: ok, r = False, x
e = dict(pane(c10, 'claude-code', 'l-p10'), MERCURY_WORKFLOW='1', **AUD); e.pop('MERCURY_FIRST_CONTACT')
w = run('bash', MERC, 'workflow', 'ready', env=e, timeout=60) if ok else None
check('P10-audit-enabled-boundary-present-finalize-no-lock-cycle', q.returncode == 0 and ok and w and w.returncode == 0, (q.stderr, getattr(r, 'stderr', r), w and w.stderr))
c10b = provisional('p10b'); begin(c10b, 'l-p10b')
r = run('bash', MERC, 'add-project', 'TenB', repo('r10b'), env=dict(pane(c10b, 'codex', 'l-p10b'), MERCURY_BOOTSTRAP_CRASH_AFTER='3', **AUD), timeout=60)
r2 = run('bash', MERC, 'add-project', 'TenB', repo('r10b'), env=dict(pane(c10b, 'codex', 'l-p10b'), **AUD), timeout=60)
check('P10-audit-enabled-retry-completes', r.returncode != 0 and r2.returncode == 0 and adopted(c10b, 'l-p10b'), (r2.stdout, r2.stderr))
# ---- r2 (codex.s2d3-r1-review.md R1-R6) ----
import fcntl
def lockfd(c, mode):
    fd = os.open(str(c/'state/team.lock'), os.O_RDWR | os.O_CREAT, 0o600); fcntl.flock(fd, mode); return fd
def ex_free(c):   # can an INDEPENDENT open file description take the exclusive lock right now?
    fd = os.open(str(c/'state/team.lock'), os.O_RDWR)
    try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); return True
    except OSError: return False
    finally: os.close(fd)
def provroster(c): pr = jread(c/'state/roster.provisional.json'); pr.pop('phase'); return pr
# R1: an ordinary team read must not change the mode of an inherited SHARED descriptor
c11 = HR/'projects/p1'   # adopted, ready
a, b = lockfd(c11, fcntl.LOCK_SH), lockfd(c11, fcntl.LOCK_SH)
r = run('perl', TEAM, c11, c11.name, 'status', env=dict(MERCURY_TEAM_LOCK_FD=str(a)), pass_fds=(a,))
os.close(b); held = not ex_free(c11)
check('R1-contested-inherited-shared-lock-kept-through-team-read', r.returncode == 0 and held, (r.stderr, held)); os.close(a)
a = lockfd(c11, fcntl.LOCK_SH)
r = run('perl', TEAM, c11, c11.name, 'roster', env=dict(MERCURY_TEAM_LOCK_FD=str(a)), pass_fds=(a,))
held = not ex_free(c11)
check('R1-uncontested-inherited-shared-lock-kept-through-team-read', r.returncode == 0 and held, (r.stderr, held)); os.close(a)
c11b = provisional('p11b'); begin(c11b, 'l-p11b')
run('bash', MERC, 'add-project', 'ElevenB', repo('r11b'), env=dict(pane(c11b, 'codex', 'l-p11b'), MERCURY_BOOTSTRAP_CRASH_AFTER='2'))
before = files(c11b); a = lockfd(c11b, fcntl.LOCK_SH)
try: r = run('perl', TEAM, c11b, c11b.name, 'status', env=dict(MERCURY_TEAM_LOCK_FD=str(a)), pass_fds=(a,), timeout=20); hung = False
except subprocess.TimeoutExpired: hung = True
held = not ex_free(c11b)
check('R1-pending-adoption-under-inherited-shared-lock-refused-not-hung-lock-kept', not hung and r.returncode != 0 and held and files(c11b) == before, (hung, not hung and r.stderr, held))
os.close(a)
check('R1-internal-exclusive-continuation-still-adopts', run('perl', TEAM, c11b, c11b.name, 'status').returncode == 0 and adopted(c11b, 'l-p11b'))
# R2: a begin-launch queued behind finalization re-reads phase and roster under the lock
def queued(tag, expect):
    cq = provisional('p12' + tag); begin(cq, 'l-orig-' + tag); rdy, rel = T/(tag + '.ready'), T/(tag + '.release'); th = {}
    def fin(): th['r'] = run('bash', MERC, 'add-project', 'Twelve' + tag, repo('r12' + tag), env=dict(pane(cq, 'codex', 'l-orig-' + tag), MERCURY_BOOTSTRAP_PAUSE=f'{rdy}:{rel}'))
    t1 = threading.Thread(target=fin); t1.start()
    for _ in range(400):
        if rdy.exists(): break
        time.sleep(0.05)
    res = {}
    def bl(): res['b'] = begin(cq, 'l-req-' + tag, expect)
    t2 = threading.Thread(target=bl); t2.start(); time.sleep(1.0); waited = t2.is_alive(); rel.write_text('go'); t1.join(); t2.join()
    return cq, th['r'], res['b'], waited
cq, f, q, waited = queued('a', 0)
t = jread(cq/'state/team.json') or {}
check('R2-queued-stale-revision-refused-after-finalization', waited and f.returncode == 0 and q.returncode != 0 and adopted(cq, 'l-orig-a')
      and t.get('roster', {}).get('roster_revision') == 1 and not (cq/'state/roster.provisional.json').exists()
      and run('perl', TEAM, cq, cq.name, 'status').returncode == 0, (waited, f.stderr[-200:], q.stdout, q.stderr))
cq, f, q, waited = queued('b', 1)
t, w = jread(cq/'state/team.json') or {}, jread(cq/'state/workflow.json') or {}
check('R2-queued-valid-revision-is-a-registered-launch', waited and f.returncode == 0 and q.returncode == 0 and state(cq) == 'ready'
      and t.get('roster', {}).get('launch_id') == 'l-req-b' and t.get('roster', {}).get('roster_revision') == 2 and w.get('launch') == 'l-orig-b'
      and not (cq/'state/roster.provisional.json').exists(), (q.stdout, q.stderr, t.get('roster')))
# R3: a "matching" prior adoption must be complete, valid, own-project state
WF0 = lambda pid, L: {'protocol_version': 1, 'project_id': pid, 'revision': 0, 'launch': L, 'ready': {}, 'receipts': {}, 'asked': 0, 'continued': 0, 'standing_lead': 'unassigned', 'task': None}
def team0(pid, roster): return {'protocol_version': 1, 'project_id': pid, 'revision': 0, 'phase': 'unassigned', 'lead': 'unassigned', 'reviewer': 'unassigned', 'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': roster}
def bad_prior(tag, write):
    c13 = provisional('p13-' + tag); L = 'l-p13-' + tag; begin(c13, L); write(c13, L); before = files(c13)
    r = run('bash', MERC, 'add-project', 'Thirteen' + tag, repo('r13' + tag), env=pane(c13, 'codex', L))
    # every pre-existing record is preserved byte for byte (step 3 may add team.json; nothing existing is replaced)
    kept = {k: v for k, v in before.items() if k != 'project.md'}; now = {k: v for k, v in files(c13).items() if k in kept}
    check('R3-invalid-prior-adoption-refused-' + tag, r.returncode != 0 and 'conflict' in r.stderr and now == kept and (c13/'state/roster.provisional.json').exists()
          and run('perl', TEAM, c13, c13.name, 'status').returncode != 0, (r.stdout, r.stderr[-400:]))
bad_prior('workflow-launch-only', lambda c, L: (c/'state/workflow.json').write_text(json.dumps({'launch': L})))
bad_prior('workflow-foreign-project', lambda c, L: (c/'state/workflow.json').write_text(json.dumps(WF0('elsewhere', L))))
bad_prior('workflow-receipts-list', lambda c, L: (c/'state/workflow.json').write_text(json.dumps(dict(WF0(c.name, L), receipts=[]))))
bad_prior('team-foreign-project', lambda c, L: (c/'state/team.json').write_text(json.dumps(team0('elsewhere', provroster(c)))))
def linkwf(c, L): (T/('wf-' + c.name)).write_text(json.dumps(WF0(c.name, L))); os.symlink(T/('wf-' + c.name), c/'state/workflow.json')
bad_prior('workflow-linked', linkwf)
# r3 (R3 remaining): the full ordinary team reader (load_state + view) gates a prior team
bad_prior('team-history-not-object', lambda c, L: (c/'state/team.json').write_text(json.dumps(dict(team0(c.name, provroster(c)), history=[1]))))
bad_prior('team-history-unknown-author', lambda c, L: (c/'state/team.json').write_text(json.dumps(dict(team0(c.name, provroster(c)), history=[{'revision': 0, 'author': 'nobody-known', 'action': 'set'}]))))
bad_prior('team-assignment-revision-ahead', lambda c, L: (c/'state/team.json').write_text(json.dumps(dict(team0(c.name, provroster(c)), assignment_revision=1))))
c13 = provisional('p13-ok'); begin(c13, 'l-p13-ok'); (c13/'state/team.json').write_text(json.dumps(team0('p13-ok', provroster(c13))))
(c13/'state/workflow.json').write_text(json.dumps(WF0('p13-ok', 'l-p13-ok')))
r = run('bash', MERC, 'add-project', 'ThirteenOK', repo('r13ok'), env=pane(c13, 'codex', 'l-p13-ok'))
check('R3-valid-matching-prior-team-and-workflow-accepted', r.returncode == 0 and state(c13) == 'ready' and not (c13/'state/roster.provisional.json').exists()
      and run('perl', TEAM, c13, c13.name, 'status').returncode == 0, (r.stdout, r.stderr))
# R4: caller and verb are admitted BEFORE any recovery write
def crashed(tag, step):
    c14 = provisional('p14-' + tag); L = 'l-p14-' + tag; begin(c14, L)
    run('bash', MERC, 'add-project', 'Fourteen' + tag, repo('r14' + tag), env=dict(pane(c14, 'codex', L), MERCURY_BOOTSTRAP_CRASH_AFTER=str(step)))
    return c14, L
for step in (2, 3):
    c14, L = crashed(f'stale{step}', step); before = files(c14)
    r = run('perl', TEAM, c14, c14.name, 'status', env=pane(c14, 'codex', L, inc=2))
    check(f'R4-stale-bound-read-after-crash-{step}-refused-without-writes', r.returncode != 0 and 'stale-incarnation' in r.stderr and files(c14) == before, (r.stderr, sorted(set(files(c14)) ^ set(before))))
    c14, L = crashed(f'bl{step}', step); before = files(c14)
    r = run('perl', TEAM, c14, c14.name, 'begin-launch', '--launch', 'l-new', '--expect-roster-revision', '1', env=pane(c14, 'codex', L))
    check(f'R4-bound-begin-launch-after-crash-{step}-refused-without-writes', r.returncode != 0 and 'reserved for the launcher' in r.stderr and files(c14) == before, (r.stderr, sorted(set(files(c14)) ^ set(before))))
    c14, L = crashed(f'cur{step}', step)
    r = run('perl', TEAM, c14, c14.name, 'status', env=pane(c14, 'codex', L))
    check(f'R4-current-bound-read-after-crash-{step}-recovers', r.returncode == 0 and adopted(c14, L), r.stderr)
    c14, L = crashed(f'op{step}', step)
    r = run('perl', TEAM, c14, c14.name, 'status')
    check(f'R4-unbound-read-after-crash-{step}-recovers', r.returncode == 0 and adopted(c14, L), r.stderr)
# R5: the ready record is synced before its rename and its directory after it, before team/workflow publication
so = T/'sync-trace.so'
cc = shutil.which('cc') or shutil.which('gcc')
if cc and run(cc, '-shared', '-fPIC', '-o', so, src/'tests/fixtures/sync-trace.c', '-ldl').returncode == 0:
    c15 = provisional('p15'); begin(c15, 'l-p15'); tr = T/'p15.trace'
    r = run('bash', MERC, 'add-project', 'Fifteen', repo('r15'), env=dict(pane(c15, 'codex', 'l-p15'), LD_PRELOAD=str(so), MTEST_SYNC_TRACE=str(tr)))
    rows = [l.split('\t') for l in tr.read_text().splitlines()] if tr.exists() else []
    def idx(pred):
        for i, x in enumerate(rows):
            if pred(x): return i
        return None
    rec = str(c15/'project.md')
    i_ren = idx(lambda x: x[0] == 'rename' and x[2] == rec and x[3] == '0')
    staged = rows[i_ren][1] if i_ren is not None else None
    i_fs = idx(lambda x: x[0] in ('fsync', 'fdatasync') and x[1] == staged and x[3] == '0')
    i_dir = idx(lambda x: x[0] in ('fsync', 'fdatasync') and x[1] == str(c15) and x[3] == '0' and i_ren is not None and rows.index(x) > i_ren)
    i_team = idx(lambda x: x[0] == 'rename' and x[2] == str(c15/'state/team.json'))
    check('R5-record-synced-renamed-dir-synced-before-team-publication', r.returncode == 0 and adopted(c15, 'l-p15') and None not in (i_ren, i_fs, i_dir, i_team) and i_fs < i_ren < i_dir < i_team,
          (r.stderr[-300:], i_fs, i_ren, i_dir, i_team, rows[:40]))
    c15b = provisional('p15b'); begin(c15b, 'l-p15b')
    r = run('bash', MERC, 'add-project', 'FifteenB', repo('r15b'), env=dict(pane(c15b, 'codex', 'l-p15b'), LD_PRELOAD=str(so), MTEST_FSYNC_FAIL=str(c15b)))
    check('R5-directory-barrier-failure-stops-before-adoption-evidence-kept', r.returncode != 0 and not (c15b/'state/team.json').exists() and not (c15b/'state/workflow.json').exists()
          and (c15b/'state/roster.provisional.json').exists(), (r.stdout, r.stderr))
    r = run('bash', MERC, 'add-project', 'FifteenB', repo('r15b'), env=pane(c15b, 'codex', 'l-p15b'))
    check('R5-retry-after-barrier-failure-adopts', r.returncode == 0 and adopted(c15b, 'l-p15b'), (r.stdout, r.stderr))
    c15c = provisional('p15c'); begin(c15c, 'l-p15c'); before = files(c15c)
    r = run('bash', MERC, 'add-project', 'FifteenC', repo('r15c'), env=dict(pane(c15c, 'codex', 'l-p15c'), LD_PRELOAD=str(so), MTEST_FSYNC_FAIL_GLOB=str(HR/'projects')+'/.finalize-p15c.*/project.md'))
    check('R5-record-barrier-failure-leaves-record-provisional-nothing-written', r.returncode != 0 and state(c15c) == 'provisional' and files(c15c) == before, (r.stdout, r.stderr))
    # r3 (R5a): recovery re-establishes the step-2 barriers (record, its directory) before any publication or cleanup
    def trace_rows(tp): return [l.split('\t') for l in tp.read_text().splitlines()] if tp.exists() else []
    def barrier_before_publication(rows, c):
        sy = [i for i, x in enumerate(rows) if x[0] in ('fsync', 'fdatasync') and x[1] == str(c) and x[3] == '0']
        rec = [i for i, x in enumerate(rows) if x[0] in ('fsync', 'fdatasync') and x[1] == str(c/'project.md') and x[3] == '0']
        pub = [i for i, x in enumerate(rows) if x[0] == 'rename' and x[2] in (str(c/'state/team.json'), str(c/'state/workflow.json'))]
        return bool(sy and rec and pub and max(sy[0], rec[0]) < pub[0])
    for how in ('add-project', 'team'):
        c5a = provisional('p15r-' + how); L = 'l-p15r-' + how; begin(c5a, L); inj = dict(pane(c5a, 'codex', L), LD_PRELOAD=str(so), MTEST_FSYNC_FAIL=str(c5a))
        r1 = run('bash', MERC, 'add-project', 'FifteenR' + how, repo('r15r' + how), env=inj)
        retry = (lambda e: run('bash', MERC, 'add-project', 'FifteenR' + how, repo('r15r' + how), env=e)) if how == 'add-project' else (lambda e: run('perl', TEAM, c5a, c5a.name, 'status', env=e))
        before = files(c5a); r2 = retry(dict(inj, MERCURY_AGENT='') if how == 'team' else inj)
        check(f'R5a-persistent-directory-barrier-failure-keeps-{how}-recovery-incomplete', r1.returncode != 0 and r2.returncode != 0 and files(c5a) == before
              and (c5a/'state/roster.provisional.json').exists() and not (c5a/'state/workflow.json').exists(), (r1.stderr[-200:], r2.stdout[-200:], r2.stderr[-300:]))
        tp = T/f'p15r-{how}.trace'
        r3 = retry(dict(pane(c5a, 'codex', L), LD_PRELOAD=str(so), MTEST_SYNC_TRACE=str(tp), **({'MERCURY_AGENT': ''} if how == 'team' else {})))
        check(f'R5a-{how}-recovery-retries-the-barrier-before-publication', r3.returncode == 0 and adopted(c5a, L) and barrier_before_publication(trace_rows(tp), c5a), (r3.stderr[-300:], trace_rows(tp)[:30]))
    # r3 (R5b): the placed import copy's CONTENT is synced before the ready record, on first attempt and on a reuse
    c5b = provisional('p15i'); begin(c5b, 'l-p15i'); tp = T/'p15i.trace'; d5 = dossier('FifteenI', repo('r15i'))
    copy = c5b/'imports'/'p15i-dossier.md'
    r = run('bash', MERC, 'import', d5, env=dict(pane(c5b, 'codex', 'l-p15i', mode='MERCURY_IMPORT_MODE'), LD_PRELOAD=str(so), MTEST_SYNC_TRACE=str(tp)))
    rows = trace_rows(tp)
    i_copy = [i for i, x in enumerate(rows) if x[0] in ('fsync', 'fdatasync') and x[1] == str(copy) and x[3] == '0']
    i_rec = [i for i, x in enumerate(rows) if x[0] == 'rename' and x[2] == str(c5b/'project.md')]
    check('R5b-import-copy-content-synced-before-ready-record', r.returncode == 0 and adopted(c5b, 'l-p15i') and i_copy and i_rec and i_copy[0] < i_rec[0], (r.stderr[-300:], rows[:30]))
    c5c = provisional('p15j'); begin(c5c, 'l-p15j'); d6 = dossier('FifteenJ', repo('r15j')); copy = c5c/'imports'/'p15j-dossier.md'
    r = run('bash', MERC, 'import', d6, env=dict(pane(c5c, 'codex', 'l-p15j', mode='MERCURY_IMPORT_MODE'), LD_PRELOAD=str(so), MTEST_FSYNC_FAIL=str(copy)))
    check('R5b-copy-barrier-failure-record-stays-provisional-copy-retained', r.returncode != 0 and state(c5c) == 'provisional' and copy.exists()
          and (c5c/'state/roster.provisional.json').exists() and not (c5c/'state/team.json').exists(), (r.stdout, r.stderr))
    tp = T/'p15j.trace'
    r = run('bash', MERC, 'import', d6, env=dict(pane(c5c, 'codex', 'l-p15j', mode='MERCURY_IMPORT_MODE'), LD_PRELOAD=str(so), MTEST_SYNC_TRACE=str(tp)))
    rows = trace_rows(tp)
    i_copy = [i for i, x in enumerate(rows) if x[0] in ('fsync', 'fdatasync') and x[1] == str(copy) and x[3] == '0']
    i_rec = [i for i, x in enumerate(rows) if x[0] == 'rename' and x[2] == str(c5c/'project.md')]
    check('R5b-retry-reusing-the-copy-syncs-it-before-ready-record', r.returncode == 0 and adopted(c5c, 'l-p15j') and i_copy and i_rec and i_copy[0] < i_rec[0], (r.stderr[-300:], rows[:30]))
    # recovery after a crash at step 2 of an import also re-syncs the copy before publication
    c5d = provisional('p15k'); begin(c5d, 'l-p15k'); d7 = dossier('FifteenK', repo('r15k')); copy = c5d/'imports'/'p15k-dossier.md'
    run('bash', MERC, 'import', d7, env=dict(pane(c5d, 'codex', 'l-p15k', mode='MERCURY_IMPORT_MODE'), MERCURY_BOOTSTRAP_CRASH_AFTER='2'))
    tp = T/'p15k.trace'; r = run('perl', TEAM, c5d, c5d.name, 'status', env=dict(LD_PRELOAD=str(so), MTEST_SYNC_TRACE=str(tp))); rows = trace_rows(tp)
    i_copy = [i for i, x in enumerate(rows) if x[0] in ('fsync', 'fdatasync') and x[1] == str(copy) and x[3] == '0']
    i_pub = [i for i, x in enumerate(rows) if x[0] == 'rename' and x[2] == str(c5d/'state/team.json')]
    check('R5b-import-recovery-syncs-copy-before-publication', r.returncode == 0 and adopted(c5d, 'l-p15k') and i_copy and i_pub and i_copy[0] < i_pub[0], (r.stderr[-300:], rows[:30]))
    # r4 (R5b remaining): a pending IMPORT (record created_by: import) requires its regular provenance copy; damaged
    # evidence is refused before any publication and is preserved as found (never repaired)
    for tag, damage in (('missing', lambda cp, d: cp.unlink()), ('linked', lambda cp, d: (cp.unlink(), os.symlink(d, cp))),
                        ('directory', lambda cp, d: (cp.unlink(), cp.mkdir()))):
        cx = provisional('p15x-' + tag); L = 'l-p15x-' + tag; begin(cx, L); dx = dossier('FifteenX' + tag, repo('r15x' + tag)); cp = cx/'imports'/f'{cx.name}-dossier.md'
        run('bash', MERC, 'import', dx, env=dict(pane(cx, 'codex', L, mode='MERCURY_IMPORT_MODE'), MERCURY_BOOTSTRAP_CRASH_AFTER='2'))
        damage(cp, dx); before = files(cx); kind = (cp.is_symlink(), cp.is_dir(), cp.exists())
        r = run('perl', TEAM, cx, cx.name, 'status')
        check('R5b-pending-import-provenance-' + tag + '-refused-evidence-kept', r.returncode != 0 and 'provenance' in r.stderr and files(cx) == before
              and (cp.is_symlink(), cp.is_dir(), cp.exists()) == kind and (cx/'state/roster.provisional.json').exists()
              and not (cx/'state/team.json').exists() and not (cx/'state/workflow.json').exists(), (r.stdout[-200:], r.stderr))
else:
    check('R5-tracer-available (cc)', False, 'no C compiler; the durability ordering cannot be observed')
# R6: the bound caller's project must be the target
cA, cB = provisional('p16a'), provisional('p16b'); begin(cA, 'l-same'); begin(cB, 'l-same'); before = files(cB)
r = run('bash', MERC, 'add-project', '--finalize', 'p16b', 'SixteenB', repo('r16b'), env=pane(cA, 'codex', 'l-same'))
check('R6-bound-finalize-of-another-project-refused', r.returncode != 0 and files(cB) == before and state(cB) == 'provisional', (r.stdout, r.stderr))
cC = provisional('p16c'); begin(cC, 'l-same'); beforeC = files(cC)
r = run('bash', MERC, 'import', '--finalize', 'p16c', dossier('SixteenC', repo('r16c')), env=pane(cA, 'codex', 'l-same', mode='MERCURY_IMPORT_MODE'))
check('R6-bound-import-of-another-project-refused', r.returncode != 0 and files(cC) == beforeC and state(cC) == 'provisional', (r.stdout, r.stderr))
r = run('bash', MERC, 'add-project', '--finalize', 'p16b', 'SixteenB', repo('r16b'))
check('R6-operator-explicit-finalization-still-available', r.returncode == 0 and adopted(cB, 'l-same'), r.stderr)
shutil.rmtree(T) if not os.environ.get('KEEP') else print('kept', T)
print('\nbootstrap: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
