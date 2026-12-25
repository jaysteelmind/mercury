import sys
sys.dont_write_bytecode = True
import activation_fixture as fixture
from activation_fixture import *
# ---------------- registered project ----------------
A = mkrecord('alpha', 'Alpha', T/'repos/alpha')
sel = menu_index('alpha')
r = launch('a1', '--select', sel, env=dict(MERCURY_SEAT='left', MERCURY_INCARNATION='9', MERCURY_LEFT_PANE='%9', MERCURY_RIGHT_PANE='%8', MERCURY_LAUNCH_ID='l-inherited-a1'))
t, w = jread(A/'state/team.json') or {}, jread(A/'state/workflow.json') or {}
ro = t.get('roster') or {}
c, x, live = penv(r, 0), penv(r, 1), penv(r, 2)
Lid = c.get('MERCURY_LAUNCH_ID')
check('A1-registered-launch-succeeds', r.returncode == 0, r.stdout[-400:] + r.stderr[-600:])
check('A1-begin-launch-before-workflow-boot-same-launch', Lid and ro.get('launch_id') == Lid and w.get('launch') == Lid and ro.get('binding', {}).get('mode') == 'strict', (Lid, ro.get('launch_id'), w.get('launch')))
check('A1-pane-env-claude', (c.get('MERCURY_AGENT'), c.get('MERCURY_SEAT'), c.get('MERCURY_INCARNATION')) == ('claude-code', 'left', '1'), c)
check('A1-pane-env-codex', (x.get('MERCURY_AGENT'), x.get('MERCURY_SEAT'), x.get('MERCURY_INCARNATION'), x.get('MERCURY_LAUNCH_ID')) == ('codex', 'right', '1', Lid), x)
ap = flag_value(pane(r, 0), '--append-system-prompt'); ci = codex_instr(pane(r, 1))
check('A1-claude-context-has-exactly-one-binding-line', count_lines(ap, bline('claude-code', 1)) == 1 and 'MERCURY binding:' not in (ap or '').replace(bline('claude-code', 1), ''), ap)
check('A1-codex-context-has-exactly-one-binding-line', count_lines(ci, bline('codex', 1)) == 1 and 'MERCURY binding:' not in (ci or '').replace(bline('codex', 1), ''), ci)
check('A1-coordinator-gets-seat-panes', live.get('MERCURY_LEFT_PANE') == '%0' and live.get('MERCURY_RIGHT_PANE') not in (None, '', '%8'), live)
scrub = pane(r, 0)
check('A1-stale-seat-env-scrubbed', all(f'-u' in scrub and v in scrub for v in ('MERCURY_SEAT', 'MERCURY_INCARNATION', 'MERCURY_LEFT_PANE', 'MERCURY_RIGHT_PANE'))
      and c.get('MERCURY_INCARNATION') != '9' and live.get('MERCURY_SEAT') is None and live.get('MERCURY_INCARNATION') is None, scrub[:40])
# R1: one final launch id everywhere
ledger = (A/'state/conversations.tsv').read_text() if (A/'state/conversations.tsv').exists() else ''
check('A4-fresh-launch-id-replaces-inherited-everywhere', Lid and Lid != 'l-inherited-a1' and Lid in c.get('MERCURY_IDENTITY_LINE', '') and Lid in ledger
      and 'l-inherited-a1' not in ledger and live.get('MERCURY_LAUNCH_ID') == Lid and 'l-inherited-a1' not in (ap or '') and 'l-inherited-a1' not in json.dumps(t), (Lid, ledger[-300:], c.get('MERCURY_IDENTITY_LINE')))
# second launch: new launch, burned+new incarnations
r2 = launch('a1b', '--select', sel); c2 = penv(r2, 0); t2 = jread(A/'state/team.json') or {}
check('A4-relaunch-new-launch-and-incarnations', r2.returncode == 0 and c2.get('MERCURY_LAUNCH_ID') not in (None, Lid) and c2.get('MERCURY_INCARNATION') == '2'
      and t2.get('roster', {}).get('roster_revision') == ro.get('roster_revision', 0) + 1 and (jread(A/'state/workflow.json') or {}).get('launch') == c2.get('MERCURY_LAUNCH_ID'), (r2.stderr[-400:], c2))
# A2: attach to the live owned session allocates nothing
def rstate(d): return {k: v for k, v in (snap(d/'state') or {}).items() if k in ('team.json', 'workflow.json', 'roster.provisional.json')}
before = rstate(A); se = T/'sess-env'; se.write_text(f'MERCURY_COLLAB={A}\nMERCURY_PROJECT_ID=alpha\n')
r = launch('a2', '--select', sel, env=dict(MTEST_HAS_SESSION='0', MTEST_SESSION_ENV=str(se)))
check('A2-attach-allocates-nothing', rstate(A) == before and not any(l.startswith('new-session') for l in r.calls), (r.returncode, r.stdout[-200:], r.stderr[-300:]))
# A6: spawn failure after begin-launch burns the incarnations, releases the claim; retry gets new ones
rv = (jread(A/'state/team.json') or {}).get('roster', {}).get('roster_revision') or 0
r = launch('a6', '--select', sel, env=dict(MTEST_NS_FAIL='1')); t6 = jread(A/'state/team.json') or {}
claim = list((A/'state/live').glob('launch.claim*')) if (A/'state/live').exists() else []
check('A6-spawn-failure-burns-incarnations-and-releases-claim', r.returncode != 0 and t6.get('roster', {}).get('roster_revision') == rv + 1 and not [p for p in claim if p.is_file() and p.stat().st_size], (r.stderr[-300:], claim))
r = launch('a6b', '--select', sel); c6 = penv(r, 0)
inc6 = ((t6.get('roster') or {}).get('seats') or {}).get('left', {}).get('incarnation')
check('A6-retry-after-spawn-failure-gets-new-incarnations', r.returncode == 0 and inc6 is not None and c6.get('MERCURY_INCARNATION') == str(int(inc6) + 1), (r.stderr[-300:], c6))
# A6b: a failing workflow boot is a named refusal before any session
(A/'state/workflow.json').write_text('{"not": "a workflow"}'); wb = (A/'state/workflow.json').read_bytes()
r = launch('a6c', '--select', sel)
check('A6-workflow-boot-failure-refused-before-session', r.returncode != 0 and not any(l.startswith('new-session') for l in r.calls) and (A/'state/workflow.json').read_bytes() == wb, (r.returncode, r.stderr[-300:]))
(A/'state/workflow.json').unlink()
# A7: a roster naming a non-default participant is refused before any pane
B7 = mkrecord('beta', 'Beta', T/'repos/beta'); sel7 = menu_index('beta')
rr = run('perl', TEAM, B7, 'beta', 'roster'); r0 = json.loads(rr.stdout); r0.pop('implicit', None)
r0['known'].append({'participant': 'zeta', 'kind': 'codex'}); r0['seats']['right']['participant'] = 'zeta'
(B7/'state').mkdir(exist_ok=True)
(B7/'state/team.json').write_text(json.dumps({'protocol_version': 2, 'project_id': 'beta', 'revision': 0, 'phase': 'unassigned', 'lead': 'unassigned', 'reviewer': 'unassigned', 'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': r0}))
tb = (B7/'state/team.json').read_bytes()
r = launch('a7', '--select', sel7)
check('A7-non-default-roster-refused-before-any-pane', r.returncode != 0 and not any(l.startswith('new-session') for l in r.calls) and 'default pair' in r.stderr, (r.returncode, r.stderr[-400:]))
check('A7-team-state-unchanged', (B7/'state/team.json').read_bytes() == tb)

# ---------------- provisional (first contact / import) ----------------
r = launch('a3', '--select', '0'); c3, x3 = penv(r, 0), penv(r, 1); C3 = Path(c3.get('MERCURY_COLLAB', T/'none')); L3 = c3.get('MERCURY_LAUNCH_ID')
pr = jread(C3/'state/roster.provisional.json') or {}
check('A3-first-contact-writes-only-the-provisional-roster', r.returncode == 0 and pr.get('phase') == 'bootstrap' and pr.get('launch_id') == L3
      and not (C3/'state/team.json').exists() and not (C3/'state/workflow.json').exists(), (r.stderr[-300:], pr))
check('A3-provisional-panes-bound', (c3.get('MERCURY_SEAT'), c3.get('MERCURY_INCARNATION'), x3.get('MERCURY_SEAT'), x3.get('MERCURY_INCARNATION')) == ('left', '1', 'right', '1'), (c3, x3))
def in_pane(envd, *cmd):
    e = {k: v for k, v in envd.items() if k.startswith('MERCURY_')}
    return run(*cmd, env=e)
(T/'repos/r3').mkdir(parents=True, exist_ok=True)
r = in_pane(x3, 'bash', MERC, 'add-project', 'Three', T/'repos/r3')
t3, w3 = jread(C3/'state/team.json') or {}, jread(C3/'state/workflow.json') or {}
check('A3-same-session-bound-finalize-adopts', r.returncode == 0 and t3.get('roster', {}).get('launch_id') == L3 and w3.get('launch') == L3 and not (C3/'state/roster.provisional.json').exists(), (r.stdout[-200:], r.stderr[-400:]))
e3 = dict(c3, MERCURY_WORKFLOW='1'); e3.pop('MERCURY_FIRST_CONTACT', None)
r = in_pane(e3, 'bash', MERC, 'workflow', 'ready')
check('A3-same-session-bound-workflow-ready', r.returncode == 0, r.stderr[-400:])
r = launch('a3i', '--select', '1'); ci3 = penv(r, 0); Ci = Path(ci3.get('MERCURY_COLLAB', T/'none'))
check('A3-import-launch-writes-provisional-roster-and-binds', r.returncode == 0 and (jread(Ci/'state/roster.provisional.json') or {}).get('launch_id') == ci3.get('MERCURY_LAUNCH_ID') and ci3.get('MERCURY_INCARNATION') == '1', r.stderr[-300:])

# ---------------- A5: legacy window -> strict ----------------
G5 = mkrecord('gamma', 'Gamma', T/'repos/gamma'); sel5 = menu_index('gamma')
r = run('bash', src/'bin/mercury-workflow', 'boot', env=dict(MERCURY_HOME=str(HR), MERCURY_COLLAB=str(G5), MERCURY_PROJECT_ID='gamma', MERCURY_LAUNCH_ID='l-legacy-1'))
legacy = dict(MERCURY_AGENT='codex', MERCURY_LAUNCH_ID='l-legacy-1', MERCURY_HOME=str(HR), MERCURY_COLLAB=str(G5), MERCURY_PROJECT_ID='gamma', MERCURY_WORKFLOW='1')
r = run('bash', MERC, 'workflow', 'ready', env=legacy)
check('A5-legacy-pane-admitted-before-activation', r.returncode == 0, r.stderr[-300:])
r = launch('a5', '--select', sel5); c5 = penv(r, 0); x5 = penv(r, 1)
r1 = run('bash', MERC, 'workflow', 'ready', env=legacy)
check('A5-same-legacy-env-refused-after-activation', r1.returncode != 0 and 'restart-required' in r1.stderr, r1.stderr[-300:])
r2 = in_pane(dict(x5, MERCURY_WORKFLOW='1'), 'bash', MERC, 'workflow', 'ready')
check('A5-new-tuple-accepted', r2.returncode == 0, r2.stderr[-300:])
r = launch('a5b', '--select', sel5)
r3 = in_pane(dict(x5, MERCURY_WORKFLOW='1'), 'bash', MERC, 'workflow', 'ready')
check('A5-relaunch-makes-previous-tuple-stale', r3.returncode != 0 and ('stale-incarnation' in r3.stderr or 'other-launch' in r3.stderr), r3.stderr[-300:])

# ---------------- R3 route matrix (launcher level): where the binding line reaches ----------------
def route(tag, env):
    r = launch(tag, '--select', sel, env=env); a, cx = flag_value(pane(r, 0), '--append-system-prompt'), codex_instr(pane(r, 1)); n = penv(r, 0).get('MERCURY_INCARNATION')
    return r, (bline('claude-code', n) in (a or '')), (bline('codex', n) in (cx or '')), cx, penv(r, 0).get('MERCURY_LAUNCH_ID')
ids = []; ROUTES = {}
CODEX_HOME = T/'codex-home'; CLAUDE_CFG = T/'claude-config'
def toml_str(v):   # developer_instructions="<TOML basic string>" -> text (TOML basic escapes are JSON-compatible here)
    inner = v.split('=', 1)[1]; inner = inner[1:-1] if inner.startswith('"') and inner.endswith('"') else inner
    return json.loads('"' + inner + '"')
def synth(tag, r):
    # Synthetic native sources carrying exactly what this launch delivered: Claude's transcript under the minted
    # --session-id (its ledger row was written by the launch), Codex's rollout opening with the rendered developer text.
    repo = T/'repos/alpha'; cargv, xargv = pane(r, 0), pane(r, 1)
    sid = flag_value(cargv, '--session-id')
    if not sid: return   # the launch did not produce panes (its own check already failed)
    d = CLAUDE_CFG/'projects'/str(repo).replace('/', '-').replace('.', '-'); d.mkdir(parents=True, exist_ok=True)
    with (d/(sid + '.jsonl')).open('a') as h:
        h.write(json.dumps({'type': 'assistant', 'timestamp': '2026-12-11T10:00:00.000Z', 'cwd': str(repo), 'message': {'content': [{'type': 'text', 'text': f'R3-CLAUDE-{tag}'}]}}) + '\n')
    ci_ = codex_instr(xargv); dev = toml_str(ci_) if ci_ else None
    rp = CODEX_HOME/'sessions/2026/12/11'/f'rollout-r3{tag}.jsonl'; rp.parent.mkdir(parents=True, exist_ok=True)
    rows = [dict(timestamp='2026-12-11T10:00:00.000Z', type='session_meta', payload=dict(id='r3' + tag, cwd=str(repo), cli_version='0.fixture'))]
    if dev is not None: rows.append(dict(timestamp='2026-12-11T10:00:00.000Z', type='response_item', payload=dict(type='message', role='developer', content=[dict(type='input_text', text=dev)])))
    rows += [dict(timestamp='2026-12-11T10:00:01.000Z', type='response_item', payload=dict(type='message', role='user', content=[dict(type='input_text', text='INITIAL')])),
             dict(timestamp='2026-12-11T10:00:02.000Z', type='response_item', payload=dict(type='message', role='assistant', content=[dict(type='output_text', text=f'R3-CODEX-{tag}')]))]
    rp.write_text(''.join(json.dumps(x) + '\n' for x in rows))
def owner_of(text):
    for e in events():
        if e.get('kind') in ('roster', 'vocabulary'): continue
        co = e.get('content') or {}
        if text in (co.get('inline') or ''):
            l = e.get('labels', {}); return (e.get('actor'), l.get('participant'), l.get('participant_evidence'), l.get('incarnation'))
    return None
r, cl, co, cx, lid = route('m1', {}); ids.append(lid); ROUTES['m1'] = r
check('R3-generic-identity-on-both-lines', r.returncode == 0 and cl and co, (r.stderr[-200:], cx))
r, cl, co, cx, lid = route('m2', dict(MERCURY_IDENTITY_FLAGS='0')); ids.append(lid); ROUTES['m2'] = r
check('R3-identity-flags-off-no-binding-line', r.returncode == 0 and not cl and not co, cx)
r, cl, co, cx, lid = route('m3', dict(MTEST_CODEX_RENDER_FAIL='1')); ids.append(lid); ROUTES['m3'] = r
check('R3-codex-renderer-failure-claude-line-only-codex-flag-omitted', r.returncode == 0 and cl and cx is None, (r.stderr[-300:], cx))
led = (A/'state/conversations.tsv').read_text() if (A/'state/conversations.tsv').exists() else ''
for tag, rr_ in ROUTES.items(): synth(tag, rr_)
rc_ = run('bash', src/'bin/mercury-audit', 'collect', '--project', A, env=dict(MERCURY_AUDIT='1', CODEX_HOME=str(CODEX_HOME), CLAUDE_CONFIG_DIR=str(CLAUDE_CFG)))
inc1 = int(penv(ROUTES['m1'], 1).get('MERCURY_INCARNATION') or 0)
want = {'m1': (('claude-code', 'claude-code', 'ledger', None), ('codex', 'codex', 'binding', inc1)),
        'm2': (('claude-code', 'claude-code', 'ledger', None), ('codex', 'codex', 'legacy-default', None)),
        'm3': (('claude-code', 'claude-code', 'ledger', None), ('codex', 'codex', 'legacy-default', None))}
for tag, (wc, wx) in want.items():
    gc, gx = owner_of(f'R3-CLAUDE-{tag}'), owner_of(f'R3-CODEX-{tag}')
    check(f'R3-collector-contract-{tag}', gc == wc and gx == wx, (rc_.returncode, rc_.stderr[-300:], gc, gx))
check('R3-claude-ledger-row-on-every-generic-route', all(i and any(i in l and 'claude-code' in l for l in led.splitlines()) for i in ids), (ids, led[-400:]))

# ---------------- V: the vocabulary boundary precedes activation ----------------
def fresh_store(): shutil.rmtree(STORE, ignore_errors=True)
D = mkrecord('delta', 'Delta', T/'repos/delta'); seld = menu_index('delta')
fresh_store()
r = launch('v1', '--select', seld, env=dict(MERCURY_AUDIT='1'))
check('V1-absent-store-boundary-committed-on-activation', r.returncode == 0 and boundary() is not None and (jread(D/'state/team.json') or {}).get('roster', {}).get('binding'), r.stderr[-300:])
fresh_store(); STORE.parent.mkdir(parents=True, exist_ok=True); STORE.write_text('not a store')
before = rstate(D)
r = launch('v2', '--select', seld, env=dict(MERCURY_AUDIT='1'))
check('V2-unavailable-store-refused-before-begin-launch', r.returncode != 0 and rstate(D) == before and not any(l.startswith('new-session') for l in r.calls) and 'boundary' in r.stderr, (r.returncode, r.stderr[-300:]))
STORE.unlink()
run('perl', STORE_PL, 'init', STORE)
inventory = STORE/'inventory.json'
inv = jread(inventory)
inv['days']['2026-12-11'] = dict(state='sealed', sha256='0'*64)
inventory.write_text(json.dumps(inv))
before = rstate(D)
r = launch('v2missing', '--select', seld, env=dict(MERCURY_AUDIT='0'))
check('V2-missing-archive-names-cause-and-verification', r.returncode != 0 and rstate(D) == before
      and not any(l.startswith('new-session') for l in r.calls) and 'sealed archive of 2026-12-11' in r.stderr
      and 'mercury audit verify' in r.stderr, r.stderr[-500:])
for tag, env in (('disabled-marker', {}), ('env-off', dict(MERCURY_AUDIT='0'))):
    fresh_store(); run('perl', STORE_PL, 'init', STORE)
    if tag == 'disabled-marker': (STORE/'DISABLED').write_text('')
    E = mkrecord('eps-' + tag, 'Eps' + tag, T/('repos/eps-' + tag)); sele = menu_index('eps-' + tag)
    r = launch('v3' + tag, '--select', sele, env=env)
    ev = events()
    check(f'V3-audit-off-{tag}-boundary-before-activation-no-content', r.returncode == 0 and boundary() is not None and [e.get('kind') for e in ev] == ['vocabulary']
          and ((STORE/'DISABLED').exists() == (tag == 'disabled-marker')) and (jread(E/'state/team.json') or {}).get('roster', {}).get('binding'), (r.stderr[-300:], [e.get('kind') for e in ev]))
# ordering: the boundary commit precedes the team roster publication (trace of the two writes)
so = T/'sync-trace.so'; cc = shutil.which('cc') or shutil.which('gcc')
if cc and run(cc, '-shared', '-fPIC', '-o', so, src/'tests/fixtures/sync-trace.c', '-ldl').returncode == 0:
    fresh_store(); Z = mkrecord('zeta-order', 'ZetaOrder', T/'repos/zeta'); selz = menu_index('zeta-order'); tr = T/'v4.trace'
    r = launch('v4', '--select', selz, env=dict(LD_PRELOAD=str(so), MTEST_SYNC_TRACE=str(tr), MERCURY_AUDIT='1'))
    rows = [l.split('\t') for l in tr.read_text().splitlines()] if tr.exists() else []
    i_store = next((i for i, x in enumerate(rows) if x[0] in ('fsync', 'fdatasync') and (x[1] + '/').startswith(str(STORE) + '/') and x[3] == '0'), None)   # the store renames relatively; its synced writes resolve
    i_team = next((i for i, x in enumerate(rows) if x[0] == 'rename' and x[2] == str(Z/'state/team.json')), None)
    check('V4-boundary-commit-precedes-roster-publication', r.returncode == 0 and None not in (i_store, i_team) and i_store < i_team, (r.stderr[-200:], i_store, i_team))
else:
    check('V4-tracer-available (cc)', False, 'no C compiler')
# concurrent manual collection during the launch -> exactly one boundary
fresh_store(); run('perl', STORE_PL, 'init', STORE); K = mkrecord('kappa', 'Kappa', T/'repos/kappa'); selk = menu_index('kappa')
coll = subprocess.Popen(['bash', str(src/'bin/mercury-audit'), 'collect', '--project', str(K)], env=dict(BASE, MERCURY_AUDIT='1'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
r = launch('v5', '--select', selk, env=dict(MERCURY_AUDIT='1')); coll.wait(timeout=120)
check('V5-concurrent-collection-exactly-one-boundary', r.returncode == 0 and sum(1 for e in events() if e.get('kind') == 'vocabulary') == 1, (r.stderr[-200:], [e.get('kind') for e in events()]))

# ---------------- C: the collector entry ensures the boundary for an activated project ----------------
for tag, cmd in (('direct-collect-pl', lambda c: ['perl', src/'packaging/audit/collect.pl', '--store', STORE, '--project', c]),
                 ('cli-collect', lambda c: ['bash', src/'bin/mercury-audit', 'collect', '--project', c]),
                 ('observe-only-register', lambda c: ['bash', src/'bin/mercury-audit', 'register', '--project', c, '--pid', str(os.getpid()), '--launch', 'l-x', '--inbox', ''])):
    fresh_store(); run('perl', STORE_PL, 'init', STORE)
    Cc = mkrecord('c-' + tag, 'C' + tag, T/('repos/c-' + tag)); run('perl', TEAM, Cc, Cc.name, 'begin-launch', '--launch', 'l-c-' + tag, '--expect-roster-revision', '0')
    r = run(*cmd(Cc), env=dict(MERCURY_AUDIT='1'))
    check(f'C-{tag}-collector-establishes-boundary-for-activated-project', boundary() is not None, (r.returncode, r.stderr[-300:]))

# ---------------- G: the older-coordinator gate ----------------
FAKE = T/'older-app'; (FAKE/'bin').mkdir(parents=True); (FAKE/'packaging/audit').mkdir(parents=True)
for s in ('mercury-live', 'mercury', 'mercury-audit'): (FAKE/'bin'/s).write_text('#!/usr/bin/env bash\nsleep 300\n'); os.chmod(FAKE/'bin'/s, 0o755)
Gp = mkrecord('gee', 'Gee', T/'repos/gee'); selg = menu_index('gee'); (Gp/'state/live').mkdir(parents=True, exist_ok=True)
def start_proc(argv, env=None): return subprocess.Popen(list(map(str, argv)), env=dict(BASE, **(env or {})), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
def lstart(pid): return subprocess.run(['ps', '-o', 'lstart=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
def gate_case(label, proc, want_refused, meta=None):
    time.sleep(0.3)
    inst = Gp/'state/live/instance.md'
    if meta: inst.write_text(meta)
    elif inst.exists(): inst.unlink()
    before = rstate(Gp)
    r = launch('g-' + label, '--select', selg)
    if proc: os.killpg(proc.pid, signal.SIGTERM); proc.wait()
    if inst.exists(): inst.unlink()
    if want_refused:
        named = 'older' in r.stderr.lower() or 'unresolved' in r.stderr.lower()
        check(f'{label}-refused', r.returncode != 0 and not any(l.startswith('new-session') for l in r.calls) and rstate(Gp) == before and named, (r.returncode, r.stderr[-400:]))
    else:
        check(f'{label}-proceeds', r.returncode == 0, (r.returncode, r.stderr[-400:]))
pg = start_proc(['bash', FAKE/'bin/mercury-live', 'run'], env=dict(MERCURY_COLLAB=str(Gp)))
gate_case('G1-live-older-coordinator-with-metadata', pg, True, meta=f'pid: {pg.pid}\ncollab: {Gp}\nsession: s\nlaunch_id: l\nstart: {lstart(pg.pid)}\napp: {FAKE}/bin\n')
pg = start_proc(['bash', FAKE/'bin/mercury-live', 'run'], env=dict(MERCURY_COLLAB=str(Gp)))
gate_case('G2-live-older-coordinator-metadata-missing', pg, True)
if OLD and Path(OLD, 'packaging/audit/collect.pl').exists():
    rdy, rel = T/'g3.ready', T/'g3.release'; fresh_store(); run('perl', STORE_PL, 'init', STORE)
    env = {k: v for k, v in BASE.items()}; env.update(MERCURY_AUDIT='1', MERCURY_AUDIT_COLLECT_PAUSE=f'after-progress:{rdy}:{rel}')
    pc = subprocess.Popen(['bash', f'{OLD}/bin/mercury-audit', 'collect', '--project', str(Gp)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(200):
        if rdy.exists(): break
        time.sleep(0.05)
    before = snap(Gp/'state'); r = launch('g3', '--select', selg); rel.write_text('go'); pc.wait(timeout=60)
    check('G3-installed-older-collector-after-exec-refused', rdy.exists() and r.returncode != 0 and not any(l.startswith('new-session') for l in r.calls), (rdy.exists(), r.returncode, r.stderr[-400:]))
else: skip('G3-installed-older-collector-after-exec-refused', 'MERCURY_TEST_OLD_APP unset')
gate_case('G4-dead-pid-metadata-not-evidence', None, False, meta=f'pid: 999999\ncollab: {Gp}\nsession: s\nlaunch_id: l\nstart: Thu Jan  1 00:00:00 1970\napp: {FAKE}/bin\n')
rdy, rel = T/'g5.ready', T/'g5.release'; fresh_store(); run('perl', STORE_PL, 'init', STORE)
env = dict(MERCURY_AUDIT='1', MERCURY_AUDIT_COLLECT_PAUSE=f'after-progress:{rdy}:{rel}')
pc = start_proc(['perl', src/'packaging/audit/collect.pl', '--store', STORE, '--project', Gp], env=env)
for _ in range(200):
    if rdy.exists(): break
    time.sleep(0.05)
nd = start_proc(['python3', '-c', 'import ctypes,time; ctypes.CDLL(None).prctl(4,0,0,0,0); time.sleep(300)'])
data = start_proc(['python3', '-c', 'import time; time.sleep(300)', f'{FAKE}/bin/mercury', OLD and f'{OLD}/bin/mercury' or 'x'])
r = launch('g5', '--select', selg); rel.write_text('go'); pc.wait(timeout=60)
for p_ in (nd, data): os.killpg(p_.pid, signal.SIGTERM); p_.wait()
check('G5-current-app-collector-unrelated-protected-and-data-path-processes-proceed', r.returncode == 0, (r.returncode, r.stderr[-400:]))
pg = start_proc(['bash', FAKE/'bin/mercury-live', 'run'])
gate_case('G6-older-coordinator-project-unknown-unresolved', pg, True)
# r2 (codex.s2d4-r1-review R2): live instance metadata without a positive app identity is unresolved, whatever the cwd
lp = start_proc(['sleep', '300']); time.sleep(0.3); inst = Gp/'state/live/instance.md'
for tag, app_line, want in (('missing-app', None, 2), ('blank-app', 'app: \n', 2), ('relative-app', 'app: bin\n', 2), ('root-bin', 'app: /bin\n', 2), ('root-bin-slashes', 'app: /bin///\n', 2),
                            ('current-app', f'app: {src}/bin\n', 0), ('older-app', f'app: {FAKE}/bin\n', 2)):
    inst.write_text(f'pid: {lp.pid}\ncollab: {Gp}\nsession: s\nlaunch_id: l\nstart: {lstart(lp.pid)}\n' + (app_line or ''))
    r = subprocess.run(['perl', str(src/'packaging/activation.pl'), 'gate', str(src), str(Gp)], cwd=str(src), env=BASE, capture_output=True, text=True)
    check(f'G7-live-instance-{tag}-from-app-cwd', r.returncode == want and (want == 0 or 'live' in r.stderr), (r.returncode, r.stderr[-300:]))
os.killpg(lp.pid, signal.SIGTERM); lp.wait(); inst.unlink()

# ---------------- O: the installed older launcher ----------------
if OLD and Path(OLD, 'bin/mercury').exists():
    O1 = mkrecord('omicron', 'Omicron', T/'repos/omicron'); selo = menu_index('omicron')
    run('perl', TEAM, O1, 'omicron', 'begin-launch', '--launch', 'l-o1', '--expect-roster-revision', '0')
    t = jread(O1/'state/team.json'); ro = t['roster']; ro['known'].append({'participant': 'zeta', 'kind': 'codex'})
    ro['seats']['right']['participant'] = 'zeta'; t['protocol_version'] = 2; (O1/'state/team.json').write_text(json.dumps(t))
    before = snap(O1/'state'); w = T/'l/o1'; w.mkdir(parents=True, exist_ok=True); (w/'calls').write_text(''); (w/'split').write_text('1')
    r = run('bash', f'{OLD}/bin/mercury', '--select', selo, env=dict(MTEST_TMUX_CALLS=str(w/'calls'), MTEST_SK=str(w/'sk'), MTEST_SPLIT=str(w/'split')))
    calls = (w/'calls').read_text().splitlines(); after = snap(O1/'state')
    check('O1-older-launcher-refuses-v2-roster-no-session-state-unchanged', r.returncode != 0 and not any(l.startswith('new-session') for l in calls)
          and {k: v for k, v in (after or {}).items() if k.startswith('team') or k.startswith('workflow')} == {k: v for k, v in (before or {}).items() if k.startswith('team') or k.startswith('workflow')}, (r.returncode, r.stderr[-400:]))
    r = launch('o1-new', '--select', selo)
    # the older launcher died holding its claim; the new launcher reclaims it (past runtime admission) and then refuses
    # the nondefault roster by name - it never reports the project as busy
    check('O1-new-launcher-reclaims-the-older-stale-claim-then-refuses-by-scope', r.returncode != 0 and 'default pair' in r.stderr and 'running' not in r.stderr.lower(), (r.returncode, r.stderr[-300:]))
    O2 = mkrecord('omega', 'Omega', T/'repos/omega'); selw = menu_index('omega')
    run('perl', TEAM, O2, 'omega', 'begin-launch', '--launch', 'l-o2', '--expect-roster-revision', '0')
    w = T/'l/o2'; w.mkdir(parents=True, exist_ok=True); (w/'calls').write_text(''); (w/'split').write_text('1'); (w/'sk').write_text('')
    r = run('bash', f'{OLD}/bin/mercury', '--select', selw, env=dict(MTEST_TMUX_CALLS=str(w/'calls'), MTEST_SK=str(w/'sk'), MTEST_SPLIT=str(w/'split')))
    calls = (w/'calls').read_text().splitlines(); sk = (w/'sk').read_text().splitlines()
    oldx = assigns(argv_of(sk[1])) if len(sk) > 1 else {}
    check('O2-older-launcher-runs-v1-default-with-binding (documented limit)', r.returncode == 0 and any(l.startswith('new-session') for l in calls), (r.returncode, r.stderr[-300:]))
    rr = run('bash', MERC, 'workflow', 'ready', env=dict({k: v for k, v in oldx.items() if k.startswith('MERCURY_')}, MERCURY_WORKFLOW='1'))
    check('O2-older-launch-pane-bound-write-through-new-binaries-restart-required', rr.returncode != 0 and 'restart-required' in rr.stderr, (oldx.get('MERCURY_AGENT'), rr.stderr[-300:]))
else:
    for l in ('O1-older-launcher-refuses-v2-roster', 'O2-older-launcher-v1-default-limit'): skip(l, 'MERCURY_TEST_OLD_APP unset')

shutil.rmtree(T, ignore_errors=True) if not os.environ.get('KEEP') else print('kept', T)
from activation_fixture import passed, failed, skipped
print(f'\nactivation: {passed} passed, {failed} failed, {skipped} skipped')
sys.exit(1 if failed else 0)
