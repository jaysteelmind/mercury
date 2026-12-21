# 2026-12-09 — protocol_version: 1: agentchange S2d-2b R1/R2 — long-running observers follow roster changes.
"""The dashboard's --watch process and the prompt indicator's --watch process re-read the roster while running:
valid->renamed, valid->unreadable and unreadable->valid transitions are reflected without a restart; a retired
participant's transcript is no longer recorded and the replacement's bound conversation is. Disposable HOME;
real Claude-format transcript under a launch-bound ledger. argv: SOURCE_ROOT"""
import copy, datetime, json, os, select, signal, subprocess, sys, tempfile, time
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-800:], flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-watchers-') as td:
    h = Path(td)
    env = dict(HOME=td, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', LC_ALL='C.UTF-8', MERCURY_DISABLE_LOCAL_PROFILE='1',
               MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_AUDIT='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def run(*a): return subprocess.run(list(map(str, a)), env=env, cwd=td, text=True, capture_output=True, timeout=30)
    def must(p): assert p.returncode == 0, (p.args, p.stdout, p.stderr); return p
    must(run('bash', src/'bin/mercury', 'init', h/'.mercury')); (h/'repo').mkdir()
    must(run('bash', src/'bin/mercury', 'add-project', 'Watchers', h/'repo'))
    c = h/'.mercury/projects/watchers'; state = c/'state/team.json'; live = c/'state/live'; live.mkdir(parents=True, exist_ok=True)
    launch = 'l-' + time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(time.time() - 60)) + '-1'
    env.update(MERCURY_HOME=str(h/'.mercury'), MERCURY_COLLAB=str(c), MERCURY_PROJECT_ID=c.name, MERCURY_LAUNCH_ID=launch,
               MERCURY_SESSION='isolated-watchers', MERCURY_LIVE_DIR=str(live), MERCURY_PANEL_STATE_INTERVAL='0.5')
    must(run('bash', src/'bin/mercury', 'team', 'set', 'codex', '--expect-revision', '0', '--operator-request', 'roles'))
    must(run('bash', src/'bin/mercury', 'team', 'begin-launch', '--launch', launch, '--expect-roster-revision', '0'))
    default = json.loads(state.read_text()); renamed = copy.deepcopy(default); renamed.update(protocol_version=2, lead='zeta', reviewer='alpha')
    for seat, p in (('left', 'alpha'), ('right', 'zeta')):
        e = renamed['roster']['seats'][seat]; e['participant'] = p; e['incarnation'] += 1
        renamed['roster']['next_incarnation'][seat] += 1; renamed['roster']['known'].append(dict(participant=p, kind=e['kind']))
    renamed['roster']['roster_revision'] += 1
    def setteam(t):
        tmp = state.with_suffix('.tmp'); tmp.write_text(json.dumps(t)); tmp.replace(state)
    def start(args): return subprocess.Popen(list(map(str, args)), env=env, cwd=td, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    def stop(p):
        os.killpg(p.pid, signal.SIGTERM)
        try: p.communicate(timeout=3)
        except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.communicate()
    def latest(p, want, seconds=8):
        end = time.monotonic() + seconds; s = {}
        while time.monotonic() < end:
            if not select.select([p.stdout], [], [], 1)[0]: continue
            s = json.loads(p.stdout.readline())
            if want(s): return s
        return s
    ids = lambda s: [x.get('participant') for x in s.get('seats', [])]
    p = start(['perl', src/'packaging/panel-state.pl', c, c.name, '--watch'])
    try:
        a = latest(p, lambda s: ids(s) == ['codex', 'claude-code'])
        setteam(renamed); b = latest(p, lambda s: ids(s) == ['zeta', 'alpha'])
        setteam({}); i = latest(p, lambda s: ids(s) == ['', ''])
    finally: stop(p)
    check('WD1-dashboard-watch-follows-valid-to-changed', ids(b) == ['zeta', 'alpha'] and b.get('roles') == {'zeta': 'LEAD', 'alpha': 'REVIEWER'}, (ids(a), ids(b), b.get('roles')))
    check('WD2-dashboard-watch-valid-to-unreadable-shows-bare-seats', ids(i) == ['', ''], ids(i))
    p = start(['perl', src/'packaging/panel-state.pl', c, c.name, '--watch'])
    try:
        i0 = latest(p, lambda s: ids(s) == ['', '']); setteam(renamed); r = latest(p, lambda s: ids(s) == ['zeta', 'alpha'])
    finally: stop(p)
    check('WD3-dashboard-watch-recovers-after-unreadable-start', ids(i0) == ['', ''] and ids(r) == ['zeta', 'alpha'], (ids(i0), ids(r)))
    # prompt indicator with a real launch-bound Claude transcript
    setteam(default)
    tdir = h/'.claude/projects'/str(c).replace('/', '-').replace('.', '-'); tdir.mkdir(parents=True)
    ledger = c/'state/conversations.tsv'; li = live/'last-input.json'
    def bind(sid, agent): ledger.write_text(f'{sid}\t{agent}\tx\tx\t{launch}\tx\n')
    def event(sid):
        at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')
        row = dict(type='user', timestamp=at, sessionId=sid, origin={'kind': 'human'}, promptSource='typed', message={'content': 'fixture input'})
        with (tdir/(sid + '.jsonl')).open('a') as f: f.write(json.dumps(row) + '\n')
    def cur(): return json.loads(li.read_text()) if li.exists() else None
    def wait_for(pred, seconds=6):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            r = cur()
            if pred(r): return r
            time.sleep(.1)
        return cur()
    bind('old-chat', 'claude-code'); event('old-chat')
    p = start(['perl', src/'packaging/prompt-indicator.pl', '--watch'])
    try:
        first = wait_for(lambda r: r and r['agent'] == 'claude-code')
        setteam({}); time.sleep(1.5); event('old-chat')
        unread = wait_for(lambda r: r and r['at'] > first['at'], 3)
        setteam(renamed); bind('new-chat', 'alpha'); time.sleep(1.5); event('old-chat')
        retired = wait_for(lambda r: r and r['at'] > first['at'], 3)
        event('new-chat'); fresh = wait_for(lambda r: r and r['agent'] == 'alpha', 8)
    finally: stop(p)
    check('WP0-positive-control-records-the-bound-transcript', bool(first) and first['agent'] == 'claude-code', first)
    check('WP1-unreadable-roster-records-nothing-new', unread == first, (first, unread))
    check('WP2-retired-participant-transcript-not-recorded', retired == first, (first, retired))
    check('WP3-replacement-conversation-recorded-without-restart', bool(fresh) and fresh['agent'] == 'alpha', fresh)
    # ---- R2a: Codex rollouts keep the owner their own evidence names (identity-line participant; legacy
    # rollouts without one belong to the default codex participant) through rediscovery and restart.
    setteam(default); ledger.unlink(missing_ok=True)
    day = time.strftime('%Y/%m/%d', time.gmtime()); rdir = h/'.codex/sessions'/day; rdir.mkdir(parents=True)
    def rollout(name, participant=None):
        ident = f'MERCURY identity: project_id={c.name} mode=project collab={c} app=x session=s launch_id={launch} record=x launch_name=x launch_repo=x'
        text = ident + ' - end' + (f'\nMERCURY binding: participant={participant} incarnation=2' if participant else '')
        lines = [dict(type='session_meta', payload=dict(id=name, cwd=str(h/'repo'), source='cli')),
                 dict(type='response_item', payload=dict(type='message', role='developer', content=[dict(type='input_text', text=text)])),
                 dict(type='response_item', payload=dict(type='message', role='user', content=[dict(type='input_text', text='start')]))]
        f = rdir/f'rollout-{name}.jsonl'; f.write_text(''.join(json.dumps(x) + '\n' for x in lines)); return f
    def cevent(f):
        at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')
        with f.open('a') as fh: fh.write(json.dumps(dict(timestamp=at, type='event_msg', payload=dict(type='user_message', message='codex input'))) + '\n')
    li.unlink(missing_ok=True)
    old = rollout('old-codex'); cevent(old)
    p = start(['perl', src/'packaging/prompt-indicator.pl', '--watch'])
    try:
        c0 = wait_for(lambda r: r and r['agent'] == 'codex', 8)
        setteam(renamed); time.sleep(1.5); cevent(old)
        c1 = wait_for(lambda r: r and r['at'] > c0['at'], 7) if c0 else None
        z = rollout('zeta-codex', 'zeta'); cevent(z)
        c2 = wait_for(lambda r: r and r['agent'] == 'zeta', 8)
    finally: stop(p)
    check('WC0-legacy-codex-rollout-recorded-for-default-participant', bool(c0) and c0['agent'] == 'codex', c0)
    check('WC1-retired-codex-rollout-not-reassigned-in-process', c1 == c0, (c0, c1))
    check('WC2-replacement-with-own-evidence-recorded', bool(c2) and c2['agent'] == 'zeta', c2)
    (rdir/'rollout-zeta-codex.jsonl').unlink(); li.unlink(missing_ok=True)
    p = start(['perl', src/'packaging/prompt-indicator.pl', '--watch'])
    try:
        time.sleep(1.5); cevent(old); c3 = wait_for(lambda r: r is not None, 6)
    finally: stop(p)
    check('WC3-retired-codex-rollout-not-reassigned-after-restart', c3 is None, c3)
    # ---- R2b: a pending write never publishes a participant that is no longer active.
    setteam(default); li.unlink(missing_ok=True); bind('pend-chat', 'claude-code')
    for path in rdir.glob('*.jsonl'): path.unlink()
    p = start(['perl', src/'packaging/prompt-indicator.pl', '--watch'])
    try:
        (tdir/'pend-chat.jsonl').touch(); time.sleep(6)          # discovered before any input
        os.chmod(live, 0o500); event('pend-chat'); time.sleep(2.5)  # read while unwritable: pending
        setteam(renamed); time.sleep(2.5); os.chmod(live, 0o700); time.sleep(2.5)
        stale = cur()
    finally:
        os.chmod(live, 0o700); stop(p)
    check('WP4-pending-write-of-retired-participant-dropped', not (stale and stale.get('agent') == 'claude-code'), stale)
    setteam(default); li.unlink(missing_ok=True)
    p = start(['perl', src/'packaging/prompt-indicator.pl', '--watch'])
    try:
        time.sleep(6); os.chmod(live, 0o500); event('pend-chat'); time.sleep(2.5); os.chmod(live, 0o700)
        kept = wait_for(lambda r: r and r['agent'] == 'claude-code', 5)
    finally:
        os.chmod(live, 0o700); stop(p)
    check('WP5-pending-write-retried-when-membership-unchanged', bool(kept) and kept['agent'] == 'claude-code', kept)
    # ---- R2a (round 3): owner evidence is a dedicated, strictly formatted line -----------------------------
    # `MERCURY binding: participant=<id> incarnation=<n>` (nothing else on the line). Free text in the identity
    # line (project name, paths) is never parsed; malformed or conflicting binding lines are refused; legacy
    # sources without any binding line belong to the default codex participant.
    READER = r"""require $ARGV[0]; open(my $fh,'<',$ARGV[1]) or die; my $b=codex_admission($fh,$ARGV[2]);
                 print(($b->{status}//'').' '.($b->{participant}//'-')."\n");"""
    def owner_of(lines_text):
        f = h/'owner-probe.jsonl'
        rows = [dict(type='session_meta', payload=dict(id='probe', cwd=str(h/'repo'), source='cli')),
                dict(type='response_item', payload=dict(type='message', role='developer', content=[dict(type='input_text', text=lines_text)])),
                dict(type='response_item', payload=dict(type='message', role='user', content=[dict(type='input_text', text='start')]))]
        f.write_text(''.join(json.dumps(x) + '\n' for x in rows))
        r = subprocess.run(['perl', '-I', str(src/'packaging/audit'), '-MJSON::PP', '-e', READER, str(src/'packaging/audit/boundary.pl'), str(f), str(c)],
                           env=env, capture_output=True, text=True, timeout=20)
        return (r.stdout.strip() or r.stderr.strip()[-200:])
    ident = lambda name='x': f'MERCURY identity: project_id={c.name} mode=project collab={c} app=x session=s launch_id={launch} record=x launch_name={name} launch_repo=x - end'
    matrix = [
        ('legacy-no-binding', ident(), 'match -'),
        ('display-name-text-is-not-a-binding', ident('Study participant=zeta'), 'match -'),
        ('valid-binding-line', ident() + '\nMERCURY binding: participant=zeta incarnation=2', 'match zeta'),
        ('binding-empty-participant', ident() + '\nMERCURY binding: participant= incarnation=2', 'other -'),
        ('binding-uppercase', ident() + '\nMERCURY binding: participant=Zeta incarnation=2', 'other -'),
        ('binding-underscore', ident() + '\nMERCURY binding: participant=ze_ta incarnation=2', 'other -'),
        ('binding-overlong', ident() + '\nMERCURY binding: participant=' + 'a' * 41 + ' incarnation=2', 'other -'),
        ('binding-missing-incarnation', ident() + '\nMERCURY binding: participant=zeta', 'other -'),
        ('binding-same-line-duplicate', ident() + '\nMERCURY binding: participant=codex participant=zeta incarnation=2', 'other -'),
        ('binding-extra-text', ident() + '\nMERCURY binding: participant=zeta incarnation=2 note', 'other -'),
        ('binding-lines-conflict', ident() + '\nMERCURY binding: participant=codex incarnation=1\nMERCURY binding: participant=zeta incarnation=2', 'other -'),
        ('binding-lines-agree', ident() + '\nMERCURY binding: participant=zeta incarnation=2\nMERCURY binding: participant=zeta incarnation=2', 'match zeta'),
        ('binding-incarnation-conflict', ident() + '\nMERCURY binding: participant=zeta incarnation=1\nMERCURY binding: participant=zeta incarnation=2', 'other -'),
    ]
    bad = [(n, got, want) for n, text, want in matrix for got in [owner_of(text)] if got != want]
    check('WO1-owner-evidence-reader-matrix', not bad, bad)
    # observer: a legacy source whose project name contains "participant=zeta" stays the default codex's input
    setteam(default); li.unlink(missing_ok=True); ledger.unlink(missing_ok=True)
    for path in rdir.glob('*.jsonl'): path.unlink()
    for path in tdir.glob('*.jsonl'): path.unlink()
    f = rdir/'rollout-named.jsonl'
    rows = [dict(type='session_meta', payload=dict(id='named', cwd=str(h/'repo'), source='cli')),
            dict(type='response_item', payload=dict(type='message', role='developer', content=[dict(type='input_text', text=ident('Study participant=zeta'))])),
            dict(type='response_item', payload=dict(type='message', role='user', content=[dict(type='input_text', text='start')]))]
    f.write_text(''.join(json.dumps(x) + '\n' for x in rows)); cevent(f)
    p = start(['perl', src/'packaging/prompt-indicator.pl', '--watch'])
    try: named = wait_for(lambda r: r is not None, 8)
    finally: stop(p)
    check('WO2-display-text-never-becomes-owner-in-the-observer', bool(named) and named['agent'] == 'codex', named)
print('\nwatchers-roster: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
