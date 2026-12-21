# 2026-12-12 — protocol_version: 1: agentchange S3c-2 — surfaces without an Antigravity reader say "unsupported".
"""Mercury reads native transcripts only for claude and codex (prompt indicator, audit capture). A seat running any
other kind (antigravity) is shown as unsupported on those surfaces, never silently absent. Real home + project with
a hand-written roster seating antigravity (the launcher still refuses such a launch: activation.pl scope); no live
agent, no real agy. argv: SOURCE_ROOT"""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-800:], flush=True)

# U1/U2: the shared rule and the indicator's own answer
o = subprocess.run(['perl', '-e', 'require $ARGV[0]; print join(",", map { "$_=" . MercuryAgentKinds::input_observed($_) } qw(claude codex antigravity nokind)), "\n"',
                    str(src/'packaging/agent-kinds.pl')], capture_output=True, text=True)
check('U1-input-observed-only-for-claude-and-codex', o.stdout.strip() == 'claude=1,codex=1,antigravity=0,nokind=0', o.stdout + o.stderr)
sup = {k: subprocess.run(['perl', str(src/'packaging/prompt-indicator.pl'), '--support', k], capture_output=True, text=True,
                         env={'PATH': '/usr/bin:/bin'}).stdout.strip() for k in ('claude', 'codex', 'antigravity', 'nokind')}
check('U2-prompt-indicator-reports-unsupported-for-antigravity',
      sup == {'claude': 'supported', 'codex': 'supported', 'antigravity': 'unsupported', 'nokind': 'unsupported'}, sup)

with tempfile.TemporaryDirectory(prefix='mercury-agsurf-') as td:
    h = Path(td)
    env = dict(HOME=td, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', MERCURY_DISABLE_LOCAL_PROFILE='1',
               MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def run(*args, extra=None):
        return subprocess.run(list(args), env={**env, **(extra or {})}, capture_output=True, text=True, timeout=120, cwd=td)
    assert run('bash', str(src/'bin/mercury'), 'init', str(h/'.mercury')).returncode == 0
    (h/'repo').mkdir()
    assert run('bash', str(src/'bin/mercury'), 'add-project', 'Surf', str(h/'repo')).returncode == 0
    c = next(x for x in (h/'.mercury/projects').iterdir() if x.name != 'mercury'); pid = c.name
    (c/'state').mkdir(exist_ok=True)
    bound = dict(MERCURY_HOME=str(h/'.mercury'), MERCURY_COLLAB=str(c), MERCURY_PROJECT_ID=pid)
    assert run('bash', str(src/'bin/mercury'), 'team', 'set', 'codex', '--expect-revision', '0', '--operator-request', 'x', extra=bound).returncode == 0
    snap = lambda: json.loads(run('perl', str(src/'packaging/panel-state.pl'), str(c), pid).stdout)
    sock = str(h/'tmux.sock')
    def panel(bound=None, size=('120', '10')):   # the dashboard as drawn in a terminal (private tmux server), one settled frame
        tx = lambda *a: subprocess.run(['tmux', '-S', sock, '-f', '/dev/null', *a], env={**env, 'TERM': 'xterm-256color'}, capture_output=True, text=True)
        tx('kill-server')
        args = [str(src/'bin/mercury-panel'), str(c), pid] + (list(bound) if bound else [])
        tx('new-session', '-d', '-x', size[0], '-y', size[1], 'env', 'NO_COLOR=1', 'TERM=xterm-256color', *args)
        shot, last = '', None
        for _ in range(60):
            time.sleep(0.25); shot = tx('capture-pane', '-p', '-t', '%0').stdout
            if 'powered by MERCURY' in shot and shot == last: break
            last = shot
        tx('kill-server'); return shot
    # default pair first: no seat is marked, nothing unsupported is shown
    s = snap()
    check('U3-default-pair-seats-not-marked', [x.get('indicator') for x in s.get('seats', [])] == ['', ''], s.get('seats'))
    check('U4-default-pair-panel-unchanged', 'UNSUPPORTED' not in panel(), panel())
    t = json.loads((c/'state/team.json').read_text())
    known = [{'participant': a, 'kind': k} for a, k in (('claude-code', 'claude'), ('codex', 'codex'), ('antigravity', 'antigravity'))]
    t.update(protocol_version=2, lead='antigravity', reviewer='claude-code', roster={'schema': 1, 'roster_revision': 3, 'seats': {
        'left': {'participant': 'claude-code', 'kind': 'claude', 'incarnation': 2},
        'right': {'participant': 'antigravity', 'kind': 'antigravity', 'incarnation': 2}},
        'known': known, 'next_incarnation': {'left': 3, 'right': 3}, 'receipts': [], 'launch_id': 'l-two', 'launches': ['l-one', 'l-two'],
        'binding': {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1}})
    t['history'] = []
    (c/'state/team.json').write_text(json.dumps(t))
    seats_out = run('perl', str(src/'packaging/roster-ids.pl'), str(c), 'seats')
    check('U0-hand-written-antigravity-roster-is-readable', seats_out.returncode == 0 and 'right antigravity antigravity 2' in seats_out.stdout,
          seats_out.stdout + seats_out.stderr)
    s = snap()
    marks = [(x.get('participant'), x.get('indicator')) for x in s.get('seats', [])]
    check('U3-antigravity-seat-indicator-unsupported', marks == [('antigravity', 'unsupported'), ('claude-code', '')], marks)
    p = panel()
    row = next((l for l in p.splitlines() if 'ANTIGRAVITY' in l.upper() and 'CLAUDE' in l.upper()), '') or \
          next((l for l in p.splitlines() if 'ANTIGRAVITY' in l.upper()), '')
    check('U4-panel-team-row-says-indicator-unsupported', 'INDICATOR UNSUPPORTED' in row and p.count('INDICATOR UNSUPPORTED') == 1, p)
    # U5: audit status names the seat whose kind has no collector
    sleeper = subprocess.Popen(['sleep', '120'])
    try:
        reg = run('bash', str(src/'bin/mercury-audit'), 'register', '--project', str(c), '--pid', str(sleeper.pid), extra=bound)
        st = run('bash', str(src/'bin/mercury-audit'), 'status', extra=bound)
        line = next((l for l in st.stdout.splitlines() if l.startswith('project ' + str(c) + ':')), '')
        check('U5-audit-status-names-capture-unsupported-seat', line.endswith('; antigravity (antigravity): capture unsupported')
              and 'claude-code (claude)' not in line, (reg.returncode, reg.stderr[-300:], st.stdout[-600:]))
        # U9-U11 (r3, codex.s3c2-r2 F2a/F2b): the diagnostic runner's lifecycle. A PATH wrapper stands in for perl only
        # when it runs team.pl roster-peek; every other perl call goes to the real interpreter.
        import shutil, signal
        wb = h/'wrapbin'; wb.mkdir(exist_ok=True); real_perl = shutil.which('perl', path='/usr/bin:/bin')
        (wb/'perl').write_text('#!/bin/bash\n# only the diagnostic helper itself: perl .../team.pl COLLAB PID roster-peek\n'
            'if [ "$#" != 4 ] || [ "${1##*/}" != team.pl ] || [ "$4" != roster-peek ]; then exec ' + real_perl + ' "$@"; fi\n'
            'case "$AGSURF_MODE" in\n'
            ' delayed) out="$(' + real_perl + ' "$@")"; rc=$?; printf "%s" "$out"; exec 1>&-; sleep 0.3; exit $rc ;;\n'
            ' hang) sleep 60 & echo "$$ $!" > "$AGSURF_PIDS"; exec sleep 60 ;;\n'
            'esac\nexec ' + real_perl + ' "$@"\n')
        os.chmod(wb/'perl', 0o755)
        wpath = dict(PATH=str(wb) + ':/usr/bin:/bin')
        def pline(out): return next((l for l in out.splitlines() if l.startswith('project ' + str(c) + ':')), '')
        st = run('bash', str(src/'bin/mercury-audit'), 'status', extra=dict(bound, AGSURF_MODE='delayed', **wpath))
        check('U9-early-eof-delayed-success-keeps-the-note', pline(st.stdout).endswith('; antigravity (antigravity): capture unsupported'), st.stdout[-500:])
        def alive(pids): return [x for x in pids if subprocess.run(['kill', '-0', str(x)], capture_output=True).returncode == 0]
        def recorded(f):
            for _ in range(100):
                if f.exists() and f.read_text().strip(): return [int(x) for x in f.read_text().split()]
                time.sleep(0.05)
            return []
        # U10: cancelling status (TERM to its own process group) stops and reaps the diagnostic and its descendants
        pf = h/'pids-cancel'
        pr = subprocess.Popen(['bash', str(src/'bin/mercury-audit'), 'status'], env={**env, **bound, 'AGSURF_MODE': 'hang', 'AGSURF_PIDS': str(pf), **wpath},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=td, start_new_session=True)
        pids = recorded(pf); t0 = time.time()
        os.killpg(pr.pid, signal.SIGTERM); pr.wait(timeout=20)
        for _ in range(40):
            if not alive(pids): break
            time.sleep(0.05)
        left = alive(pids)
        check('U10-cancelled-status-leaves-no-diagnostic-running', len(pids) == 2 and not left and time.time() - t0 < 5, (pids, left))
        for x in left: subprocess.run(['kill', '-KILL', str(x)])
        # U11: the uncancelled deadline still stops both and returns without the note
        pf = h/'pids-deadline'; t0 = time.time()
        st = run('bash', str(src/'bin/mercury-audit'), 'status', extra=dict(bound, AGSURF_MODE='hang', AGSURF_PIDS=str(pf), **wpath)); dt = time.time() - t0
        pids = recorded(pf); left = alive(pids)
        check('U11-deadline-stops-diagnostic-and-omits-note', len(pids) == 2 and not left and 2.5 < dt < 8 and pline(st.stdout) != ''
              and 'unsupported' not in pline(st.stdout), (dt, pids, left, st.stdout[-300:], st.stderr[-500:], st.returncode))
        for x in left: subprocess.run(['kill', '-KILL', str(x)])
        # default roster: no unsupported note
        t2 = dict(t); t2['roster'] = dict(t['roster']); t2['roster']['seats'] = {
            'left': {'participant': 'claude-code', 'kind': 'claude', 'incarnation': 2}, 'right': {'participant': 'codex', 'kind': 'codex', 'incarnation': 2}}
        t2['lead'] = 'codex'
        (c/'state/team.json').write_text(json.dumps(t2))
        st = run('bash', str(src/'bin/mercury-audit'), 'status', extra=bound)
        line = next((l for l in st.stdout.splitlines() if l.startswith('project ' + str(c) + ':')), '')
        check('U5-audit-status-default-pair-unchanged', line != '' and 'unsupported' not in line, st.stdout[-600:])
        (c/'state/team.json').write_text('{}')
        st = run('bash', str(src/'bin/mercury-audit'), 'status', extra=bound)
        line = next((l for l in st.stdout.splitlines() if l.startswith('project ' + str(c) + ':')), '')
        check('U5-audit-status-unreadable-roster-claims-nothing', line != '' and 'unsupported' not in line and st.returncode == 0, st.stdout[-600:])
    finally:
        sleeper.kill(); sleeper.wait()

    # U7 (r2, codex.s3c2-r1 F1): a BOUND panel (launch, session, live dir) after a real coordinator --handoff marker keeps
    # the capability label beside the Handoff marker, in either seat; default-pair control keeps Handoff only.
    live = c/'state/live'; live.mkdir(parents=True, exist_ok=True)
    launch = 'l-' + time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(time.time() - 60)) + '-1'
    pe = dict(MERCURY_COLLAB=str(c), MERCURY_LAUNCH_ID=launch, MERCURY_SESSION='dashboard', MERCURY_LIVE_DIR=str(live))
    bound_args = ('dashboard', '%1', '%2', str(live), launch)
    def seated(left, right):
        t3 = json.loads(json.dumps(t)); t3['roster']['seats'] = {'left': dict(left, incarnation=2), 'right': dict(right, incarnation=2)}
        t3['lead'], t3['reviewer'] = right['participant'], left['participant']
        (c/'state/team.json').write_text(json.dumps(t3))
    CL, CX, AG = {'participant': 'claude-code', 'kind': 'claude'}, {'participant': 'codex', 'kind': 'codex'}, {'participant': 'antigravity', 'kind': 'antigravity'}
    for tag, left, right in (('right', CL, AG), ('left', AG, CX)):
        seated(left, right)
        (live/'last-input.json').unlink(missing_ok=True)
        run('perl', str(src/'packaging/prompt-indicator.pl'), '--handoff', 'antigravity', extra=pe)
        marker = json.loads((live/'last-input.json').read_text()) if (live/'last-input.json').exists() else {}
        p = panel(bound_args, ('180', '12'))
        row = next((l for l in p.splitlines() if 'ANTIGRAVITY' in l), '')
        check('U7-bound-panel-handoff-keeps-unsupported-' + tag + '-seat', marker.get('agent') == 'antigravity' and marker.get('kind') == 'Handoff'
              and re.search(r'ANTIGRAVITY [A-Z ]*Handoff INDICATOR UNSUPPORTED', row) is not None and p.count('INDICATOR UNSUPPORTED') == 1, (marker, p))
    seated(CL, CX)
    (live/'last-input.json').unlink(missing_ok=True)
    run('perl', str(src/'packaging/prompt-indicator.pl'), '--handoff', 'codex', extra=pe)
    p = panel(bound_args, ('180', '12'))
    check('U7-bound-panel-default-pair-handoff-unchanged', re.search(r'CODEX [A-Z ]*Handoff', p) is not None and 'UNSUPPORTED' not in p, p)

# U8 (r2, codex.s3c2-r1 F2): audit status never waits on, recovers or changes a project with a pending bootstrap adoption.
import fcntl
with tempfile.TemporaryDirectory(prefix='mercury-agsurf-pend-') as td:
    T = Path(td); H = T/'home'; H.mkdir(); HR = H/'.mercury'
    env2 = dict(HOME=str(H), USER='tester', PATH='/usr/bin:/bin', LANG='C.UTF-8', TMPDIR=str(T), MERCURY_DISABLE_LOCAL_PROFILE='1',
                MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_LOCK_WAIT_SECONDS='5')
    def run2(*a, extra=None, timeout=120):
        return subprocess.run(list(map(str, a)), env=dict(env2, **(extra or {})), capture_output=True, text=True, timeout=timeout, cwd=td)
    assert run2('bash', src/'bin/mercury-init', HR, '--layout', 'v2').returncode == 0
    assert run2('bash', src/'bin/mercury', 'add-project', '--provisional', 'pend').returncode == 0
    cp = HR/'projects/pend'; (T/'repo').mkdir()
    assert run2('perl', src/'packaging/team.pl', cp, 'pend', 'begin-launch', '--launch', 'l-pend', '--expect-roster-revision', '0').returncode == 0
    sleeper = subprocess.Popen(['sleep', '120'])
    try:
        reg = run2('bash', src/'bin/mercury-audit', 'register', '--project', cp, '--pid', sleeper.pid)   # registered BEFORE the crash
        pane = dict(MERCURY_AGENT='codex', MERCURY_LAUNCH_ID='l-pend', MERCURY_HOME=str(HR), MERCURY_COLLAB=str(cp), MERCURY_PROJECT_ID='pend',
                    MERCURY_WORKFLOW='0', MERCURY_FIRST_CONTACT='1', MERCURY_SEAT='right', MERCURY_INCARNATION='1', MERCURY_BOOTSTRAP_CRASH_AFTER='2')
        crash = run2('bash', src/'bin/mercury', 'add-project', 'Pend', T/'repo', extra=pane)
        def files(): return {str(x.relative_to(cp)): x.read_bytes() for x in sorted(cp.rglob('*')) if x.is_file() and 'state/audit' not in str(x) and not x.name.endswith('.lock')}
        pending = (cp/'state/roster.provisional.json').exists() and not (cp/'state/team.json').exists() and not (cp/'state/workflow.json').exists()
        check('U8-fixture-is-a-registered-pending-adoption', reg.returncode == 0 and crash.returncode != 0 and pending, (reg.stderr[-300:], crash.stderr[-300:], sorted(files())))
        before = files()
        lk = os.open(str(cp/'state/team.lock'), os.O_RDWR | os.O_CREAT, 0o600); fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            t0 = time.time()
            try: st = run2('bash', src/'bin/mercury-audit', 'status', timeout=20); hung = False
            except subprocess.TimeoutExpired: hung, st = True, None
            dt = time.time() - t0
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN); os.close(lk)
        line = next((l for l in (st.stdout if st else '').splitlines() if l.startswith('project ' + str(cp) + ':')), '')
        check('U8-held-team-lock-status-returns-promptly-without-note', not hung and dt < 8 and st.returncode == 0 and line != '' and 'unsupported' not in line, (hung, dt, st and st.stdout[-400:]))
        check('U8-held-team-lock-project-unchanged', files() == before)
        st = run2('bash', src/'bin/mercury-audit', 'status', timeout=20)
        line = next((l for l in st.stdout.splitlines() if l.startswith('project ' + str(cp) + ':')), '')
        check('U8-unlocked-pending-status-never-recovers-adoption', st.returncode == 0 and line != '' and files() == before
              and (cp/'state/roster.provisional.json').exists() and not (cp/'state/team.json').exists() and not (cp/'state/workflow.json').exists(),
              (st.stdout[-400:], sorted(files())))
        pk = run2('perl', src/'packaging/team.pl', cp, 'pend', 'roster-peek')
        check('U8-roster-peek-refuses-pending-and-writes-nothing', pk.returncode != 0 and 'pending' in pk.stderr and files() == before, pk.stderr)
        rd = run2('perl', src/'packaging/team.pl', cp, 'pend', 'roster')
        check('U8-control-explicit-roster-read-still-recovers', rd.returncode == 0 and (cp/'state/team.json').exists() and not (cp/'state/roster.provisional.json').exists(), rd.stderr[-300:])
    finally:
        sleeper.kill(); sleeper.wait()

gate = (src/'bin/mercury-package').read_text()
check('U6-suite-in-publication-gate', bool(re.search(r'^\s*local setup_tests=\(.*\bmercury-antigravity-surfaces\b', gate, re.M)))
print('\nantigravity-surfaces: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
