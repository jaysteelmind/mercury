# 2026-12-09 — protocol_version: 1: agentchange S2d-2c — audit vocabulary for roster participants.
"""Closed-vocabulary extension (S2d-2c plan r2/r3, converged): a registered actor CLASS `participant` admits the
actual roster participant id as an actor (fixed actors keep their meanings and take precedence); labels
participant/incarnation/participant_evidence; kinds roster/vocabulary; link roster_proof. Single events are
validated with the real `audit.pl validate`. argv: SOURCE_ROOT"""
import hashlib, json, subprocess, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve(); tool = src/'packaging/audit/audit.pl'
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-600:], flush=True)
def canon(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
def sha(b): return hashlib.sha256(b).hexdigest()
def event_id(identity, gen, start, end, digest, disc):
    return sha(b'maudit-v1' + b''.join(b'%d:%s' % (len(x.encode()), x.encode()) for x in (identity, gen, '%d-%d' % (start, end), digest, disc)))
def mk(actor, kind='mercury-dispatch', labels=None, links=None):
    raw = b'raw'
    ev = {'schema': 'maudit-v1', 'event_id': None, 'seq': 1, 'ingested': '2026-12-09T10:00:01.000Z', 'ts': None, 'host': 'h',
          'home': '/h', 'project_id': 'p', 'task_id': None, 'launch_id': None, 'session_id': None, 'actor': actor, 'role': None,
          'kind': kind, 'labels': labels or {}, 'summary': 's', 'content': {'inline': 'x', 'blob': None, 'bytes': 1, 'complete_inline': True},
          'links': links or {}, 'flags': [],
          'source': {'kind': 'dispatch-log', 'identity': 'home=/h|stream=state/live/dispatch.log', 'generation': '1:2:0', 'range': [0, 3],
                     'digest': 'sha256:' + sha(raw), 'discriminator': 'record', 'format': None, 'parser_version': 't', 'coverage': 'append-stream'},
          'prev': '0' * 64, 'hash': '0' * 64}
    s = ev['source']; ev['event_id'] = event_id(s['identity'], s['generation'], s['range'][0], s['range'][1], s['digest'], s['discriminator'])
    return ev
def valid(ev):
    with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False, encoding='utf-8') as f:
        f.write(canon(ev) + '\n'); name = f.name
    p = subprocess.run(['perl', str(tool), 'validate', name], capture_output=True, text=True)
    Path(name).unlink(); return p.returncode == 0, p.stderr.strip()
ok, why = valid(mk('codex')); check('V0-fixed-actor-control', ok, why)
for a in ('alpha', 'zeta', 'gemini', 'a-1'):
    ok, why = valid(mk(a)); check('V1-participant-class-actor-' + a, ok, why)
bad = [a for a in ('Alpha', 'al pha', '', 'a' * 41, '1abc', 'ze_ta', '-x') if valid(mk(a))[0]]
check('V2-malformed-actors-refused', not bad, bad)
ok, why = valid(mk('alpha', labels={'participant': 'alpha', 'incarnation': 2, 'participant_evidence': 'binding'}))
check('V3-ownership-labels-registered', ok, why)
ok, _ = valid(mk('alpha', labels={'participant_evidence': 'guessed'}))
check('V4-participant-evidence-is-a-closed-enum', not ok)
for k in ('roster', 'vocabulary'):
    ok, why = valid(mk('mercury', kind=k)); check('V5-kind-registered-' + k, ok, why)
ok, why = valid(mk('alpha', links={'roster_proof': 'a' * 64})); check('V6-roster-proof-link-registered', ok, why)
ok, _ = valid(mk('alpha', links={'roster_proof': 'not-an-event-id'})); check('V6-roster-proof-link-is-an-event-id', not ok)

# ======== collector attribution (plan r2 §1/§3, r3 §2/§3, r3-disposition rules 1/2) ========
import gzip, os, shutil
T = Path(tempfile.mkdtemp(prefix='mercury-audit-participants-')); H = T/'home'; H.mkdir(); CFG = T/'codex'; CCFG = T/'claude-config'
E = dict(HOME=str(H), CODEX_HOME=str(CFG), CLAUDE_CONFIG_DIR=str(CCFG), PATH=os.environ['PATH'], LANG='C.UTF-8',
         MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0')
STORE_PL = src/'packaging/audit/store.pl'
def run(*a, extra=None, stdin=None):
    return subprocess.run(list(map(str, a)), env=dict(E, **(extra or {})), capture_output=True, text=True, input=stdin, timeout=300)
def collect(c, s): return run(src/'bin/mercury-audit', 'collect', '--project', c, extra={'MERCURY_AUDIT_STORE': str(s)})
def enc(p): return str(p).replace('/', '-').replace('.', '-')
def project(name, repo=None):
    c = H/'.mercury/projects'/name; (c/'state').mkdir(parents=True)
    repo = repo or T/'repos'/name; repo.mkdir(parents=True, exist_ok=True)
    (c/'project.md').write_text(f'protocol_version: 1\nproject_id: {name}\nrepo_dir: {repo}\n\n')
    return c, repo
def roster_state(c, known, seats, rev=5):
    r = {'schema': 1, 'roster_revision': rev, 'seats': seats, 'known': [{'participant': p, 'kind': k} for p, k in known],
         'next_incarnation': {'left': 9, 'right': 9}, 'receipts': [], 'launch_id': 'l-two',
         'binding': {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1}, 'launches': ['l-one', 'l-two']}
    s = {'protocol_version': 2, 'project_id': c.name, 'revision': 1, 'phase': 'formed', 'lead': seats['left']['participant'], 'reviewer': seats['right']['participant'],
         'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': r}
    (c/'state/team.json').write_text(json.dumps(s))
ZK = [('claude-code', 'claude'), ('codex', 'codex'), ('zeta', 'codex'), ('alpha', 'claude')]
ZS = {'left': {'participant': 'alpha', 'kind': 'claude', 'incarnation': 7}, 'right': {'participant': 'zeta', 'kind': 'codex', 'incarnation': 3}}
def rec(kind, payload): return dict(timestamp='2026-12-09T10:00:00.000Z', type=kind, payload=payload)
def msg(role, text): return rec('response_item', dict(type='message', role=role, content=[dict(type='input_text' if role != 'assistant' else 'output_text', text=text)]))
def ident(c): return f'MERCURY identity: project_id={c.name} mode=self collab={c} app=/app session=s launch_id=l-two record={c}/project.md launch_name=T launch_repo=/repo - project name and repo come from the record at use time'
def rollout(name, c, repo, rows, binding=None):
    dev = ident(c) + ('\nMERCURY binding: participant=%s incarnation=%d' % binding if binding else '')
    p = CFG/'sessions/2026/12/09'/('rollout-' + name + '.jsonl'); p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a') as f:
        for r in [rec('session_meta', dict(id=name, cwd=str(repo), cli_version='0.fixture')), msg('developer', dev), msg('user', 'INITIAL')] + rows: f.write(json.dumps(r) + '\n')
    return p
def append(p, rows):
    with p.open('a') as f:
        for r in rows: f.write(json.dumps(r) + '\n')
def events(s): return [json.loads(l) for f in sorted((s/'events').rglob('*.ndjson*')) for l in (gzip.decompress(f.read_bytes()) if f.suffix == '.gz' else f.read_bytes()).splitlines() if l]
def body(s, e):
    co = e['content']
    if co['complete_inline']: return co['inline'] or ''
    k = co['blob'][7:]; return gzip.decompress((s/'blobs/sha256'/k[:2]/(k + '.gz')).read_bytes()).decode()
def by_text(s, text): return [e for e in events(s) if e['kind'] not in ('roster', 'vocabulary') and text in body(s, e)]
def one(s, text):
    m = by_text(s, text); return m[0] if len(m) == 1 else {'_none': [x['kind'] for x in m]}
def proof_ok(s, e, who):
    pid = e.get('links', {}).get('roster_proof'); r = [x for x in events(s) if x['event_id'] == pid]
    if len(r) != 1: return False
    r = r[0]; k = json.loads(body(s, r))
    return r['kind'] == 'roster' and r['seq'] < e['seq'] and r['home'] == e['home'] and r['project_id'] == e['project_id'] and who in [x['participant'] for x in k['known']]
def owner(e): l = e.get('labels', {}); return (e.get('actor'), l.get('participant'), l.get('participant_evidence'), l.get('incarnation'))
def ensure(s): return run(STORE_PL, 'ensure-vocabulary-boundary', s)
def verify(s): p = run(STORE_PL, 'verify', s); return p.returncode == 0, p.stdout + p.stderr

# C0: before the boundary, collection is v1 and non-default evidence is never attributed under v1 rules. agentchange
# S2d-4 (C): a project whose roster has entered strict binding gets the boundary at the collector entry, so pre-boundary
# collection exists only for a project not yet activated - C0 uses the same roster without `binding`, then restores it.
C, R = project('p1'); S = T/'store-a'; roster_state(C, ZK, ZS)
_st = json.loads((C/'state/team.json').read_text())
for _k in ('binding', 'launch_id', 'launches'): _st['roster'].pop(_k)   # a never-launched roster (a launch needs strict binding)
(C/'state/team.json').write_text(json.dumps(_st))
check('C0-fixture-unactivated-roster-readable', run('perl', src/'packaging/team.pl', C, C.name, 'roster').returncode == 0, run('perl', src/'packaging/team.pl', C, C.name, 'roster').stderr)
z0 = rollout('pre-zeta', C, R, [msg('assistant', 'PRE-ZETA-SAYS')], binding=('zeta', 3))
d0 = rollout('pre-legacy', C, R, [msg('assistant', 'PRE-LEGACY-SAYS')])
p = collect(C, S); check('C0-collect-ok', p.returncode == 0, p.stderr)
check('C0-pre-boundary-legacy-is-v1', owner(one(S, 'PRE-LEGACY-SAYS'))[:2] == ('codex', None), one(S, 'PRE-LEGACY-SAYS'))
check('C0-pre-boundary-nondefault-binding-deferred-not-attributed', by_text(S, 'PRE-ZETA-SAYS') == [], [owner(e) for e in by_text(S, 'PRE-ZETA-SAYS')])
check('C0-no-boundary-for-a-project-not-yet-activated', not [e for e in events(S) if e['kind'] == 'vocabulary'], [e['kind'] for e in events(S)])
roster_state(C, ZK, ZS)   # activated again for C1 onward
# C1: the boundary is synchronous, serialized, idempotent and verified
p1 = ensure(S); p2 = ensure(S)
vb = [e for e in events(S) if e['kind'] == 'vocabulary']
check('C1-ensure-boundary-once', p1.returncode == 0 and p2.returncode == 0 and len(vb) == 1 and p1.stdout.strip() == p2.stdout.strip() == vb[0]['event_id'], (p1.stdout, p1.stderr, p2.stdout, len(vb)))
q = run(STORE_PL, 'vocabulary-boundary', S); check('C1-boundary-query', q.returncode == 0 and json.loads(q.stdout).get('event_id') == vb[0]['event_id'], q.stdout + q.stderr)
ok, why = verify(S); check('C1-verify-after-boundary', ok, why)
# C2: after the boundary every native event carries ownership; actors keep their meanings
append(z0, [msg('user', 'Mercury wake: read ZETA-WAKE'), msg('assistant', 'POST-ZETA-SAYS'),
            rec('response_item', dict(type='function_call', name='shell', call_id='zc1', arguments='{"command":["true"]}')),
            rec('response_item', dict(type='function_call_output', call_id='zc1', output='ZETA-TOOL-OUT'))])
append(d0, [msg('assistant', 'POST-LEGACY-SAYS')])
rollout('never-known', C, R, [msg('assistant', 'OMEGA-SAYS')], binding=('omega', 1))
rollout('wrong-kind', C, R, [msg('assistant', 'WRONGKIND-SAYS')], binding=('alpha', 7))
p = collect(C, S); check('C2-collect-ok', p.returncode == 0 and 'deferred' not in p.stderr, p.stderr)
e = one(S, 'POST-ZETA-SAYS'); check('C2-binding-owner-is-actor', owner(e) == ('zeta', 'zeta', 'binding', 3), owner(e) if 'labels' in e else e)
check('C2-roster-proof-links-earlier-same-project-roster', 'labels' in e and proof_ok(S, e, 'zeta'), e.get('links'))
check('C2-pre-boundary-part-collected-now-with-owner', owner(one(S, 'PRE-ZETA-SAYS'))[:3] == ('zeta', 'zeta', 'binding'), one(S, 'PRE-ZETA-SAYS'))
w = one(S, 'ZETA-WAKE'); check('C2-wake-keeps-mercury-actor-recipient-zeta', 'labels' in w and w['actor'] == 'mercury' and w['labels'].get('wake_target') == 'zeta' and w['labels'].get('participant') == 'zeta', w)
o = one(S, 'ZETA-TOOL-OUT'); check('C2-tool-result-keeps-tool-actor', 'labels' in o and o['actor'] == 'tool' and o['labels'].get('participant') == 'zeta', o)
e = one(S, 'POST-LEGACY-SAYS'); check('C2-legacy-rollout-legacy-default', owner(e)[:3] == ('codex', 'codex', 'legacy-default') and proof_ok(S, e, 'codex'), owner(e) if 'labels' in e else e)
for t in ('OMEGA-SAYS', 'WRONGKIND-SAYS'):
    e = one(S, t); check('C2-unestablished-' + t, 'labels' in e and owner(e)[:3] == ('unknown', None, 'unestablished') and 'roster_proof' not in e['links'], e)
ok, why = verify(S); check('C2-verify', ok, why)
# C3: committed ownership is recovered from the store, not from hints or today's roster
proof0 = one(S, 'POST-ZETA-SAYS').get('links', {}).get('roster_proof', 'missing')
roster_state(C, ZK + [('eta', 'codex')], {'left': ZS['left'], 'right': {'participant': 'eta', 'kind': 'codex', 'incarnation': 8}}, rev=6)   # zeta retired, still known
(C/'state/audit/collector-state.json').unlink(missing_ok=True)
append(z0, [msg('assistant', 'RETIRED-ZETA-SAYS')])
p = collect(C, S); e = one(S, 'RETIRED-ZETA-SAYS')
check('C3-retired-owner-kept-with-original-proof', p.returncode == 0 and owner(e) == ('zeta', 'zeta', 'binding', 3) and e['links'].get('roster_proof') == proof0, (p.stderr, e))
(C/'state/team.json').write_text('{not json')   # unreadable live roster
append(z0, [msg('assistant', 'UNREADABLE-ZETA-SAYS')]); new = rollout('new-under-unreadable', C, R, [msg('assistant', 'NEW-UNREADABLE-SAYS')], binding=('zeta', 3))
p = collect(C, S); e = one(S, 'UNREADABLE-ZETA-SAYS')
check('C3-established-source-appends-without-live-roster', owner(e) == ('zeta', 'zeta', 'binding', 3) and e['links'].get('roster_proof') == proof0, (p.stderr, e))
check('C3-new-source-deferred-while-roster-unreadable', by_text(S, 'NEW-UNREADABLE-SAYS') == [], [owner(x) for x in by_text(S, 'NEW-UNREADABLE-SAYS')])
roster_state(C, ZK, ZS); p = collect(C, S)
check('C3-deferred-source-admitted-once-readable', owner(one(S, 'NEW-UNREADABLE-SAYS'))[:3] == ('zeta', 'zeta', 'binding'), one(S, 'NEW-UNREADABLE-SAYS'))
ok, why = verify(S); check('C3-verify', ok, why)
# C4: Claude sessions are owned by their ledger row; conflicting rows are unestablished; same transcript in two projects
def claude_session(repo, sid, lines):
    d = CCFG/'projects'/enc(repo); d.mkdir(parents=True, exist_ok=True); f = d/(sid + '.jsonl')
    with f.open('a') as h:
        for i, txt in enumerate(lines): h.write(json.dumps({'type': 'assistant', 'timestamp': '2026-12-09T10:00:0%d.000Z' % i, 'cwd': str(repo), 'message': {'content': [{'type': 'text', 'text': txt}]}}) + '\n')
    return f
def ledger(c, rows): (c/'state/conversations.tsv').write_text('# mercury conversations v1\n' + ''.join('%s\t%s\t%s\t%s\tl-two\t2026-12-09T09:00:00Z\n' % (sid, who, c.name, c) for sid, who in rows))
SHARED = T/'repos/shared'; SHARED.mkdir(parents=True)
CA, _ = project('pa', SHARED); CB, _ = project('pb', SHARED); SB = T/'store-b'
q = ensure(SB); check('C4-ensure-refuses-absent-store', q.returncode != 0 and not SB.exists(), (q.returncode, q.stderr))
run(STORE_PL, 'init', SB); q = ensure(SB); check('C4-ensure-on-new-store', q.returncode == 0, q.stderr)
roster_state(CA, ZK, ZS); roster_state(CB, [('claude-code', 'claude'), ('codex', 'codex'), ('beta', 'claude')], {'left': {'participant': 'beta', 'kind': 'claude', 'incarnation': 2}, 'right': {'participant': 'codex', 'kind': 'codex', 'incarnation': 1}})
ledger(CA, [('s-shared', 'alpha'), ('s-conflict', 'alpha'), ('s-conflict', 'claude-code')]); ledger(CB, [('s-shared', 'beta')])
tr = claude_session(SHARED, 's-shared', ['SHARED-ONE']); claude_session(SHARED, 's-conflict', ['CONFLICT-ONE'])
collect(CA, SB); e = one(SB, 'SHARED-ONE')
check('C4-ledger-owner', owner(e)[:3] == ('alpha', 'alpha', 'ledger') and proof_ok(SB, e, 'alpha'), e)
check('C4-conflicting-ledger-rows-unestablished', owner(one(SB, 'CONFLICT-ONE'))[:3] == ('unknown', None, 'unestablished'), one(SB, 'CONFLICT-ONE'))
claude_session(SHARED, 's-shared', ['SHARED-TWO']); collect(CB, SB); e = one(SB, 'SHARED-TWO')
check('C4-same-identity-other-project-uses-its-own-owner-and-proof', e.get('project_id') == 'pb' and owner(e)[:3] == ('beta', 'beta', 'ledger') and proof_ok(SB, e, 'beta'), e)
ledger(CA, [('s-shared', 'alpha'), ('s-shared', 'claude-code')]); (CA/'state/audit/collector-state.json').unlink(missing_ok=True)
claude_session(SHARED, 's-shared', ['SHARED-THREE']); collect(CA, SB)
pa = [x for x in by_text(SB, 'SHARED-THREE') if x['project_id'] == 'pa']
check('C4-hint-loss-plus-conflicting-row-keeps-committed-owner', len(pa) == 1 and owner(pa[0])[:3] == ('alpha', 'alpha', 'ledger'), [owner(x) for x in pa])
q = run(STORE_PL, 'source-owners', SB, stdin=json.dumps({'home': str(H/'.mercury'), 'project_id': 'pz', 'identities': [e['source']['identity']]}))
check('C4-source-owner-scoped-foreign-home-finds-nothing', q.returncode == 0 and json.loads(q.stdout)['owners'] == {}, q.stdout + q.stderr)
ok, why = verify(SB); check('C4-verify', ok, why)
# C5: handoff log shards are attributed only to known participants, with proof
(C/'log').mkdir(exist_ok=True); (C/'log/handoff.zeta.md').write_text('- ZETA-HANDOFF line\n'); (C/'log/handoff.omega.md').write_text('- OMEGA-HANDOFF line\n')
collect(C, S); e = one(S, 'ZETA-HANDOFF'); f = one(S, 'OMEGA-HANDOFF')
check('C5-known-shard-attributed-with-proof', e.get('actor') == 'zeta' and proof_ok(S, e, 'zeta'), e)
check('C5-unknown-shard-is-unknown', f.get('actor') == 'unknown' and 'roster_proof' not in f.get('links', {}), f)
# ======== v2 interpretations from committed evidence only (r2 §2, r3 §2) ========
def aud(s, *a, extra=None): return run(src/'bin/mercury-audit', *a, extra=dict(extra or {}, MERCURY_AUDIT_STORE=str(s)))
def attribution(s, e): p = aud(s, 'attribution', e['event_id']); return json.loads(p.stdout) if p.returncode == 0 else {'_err': p.stderr}
def inbox(c, agent, task, frm='claude-code'):
    f = c/'state/inbox'/agent/(task + '.md'); f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f'# Mercury wake inbox\nprotocol_version: 1\ngenerated_by: mercury-live\ntarget_agent: {agent}\nexpected_handoff_fingerprint: {task}|{frm}|{agent}|ready|2026-12-09T10:00:00Z|1:1\n\n## Instruction\nReview the recorded task.\n')
    return f'Mercury wake: read {f} and follow it only if still applicable.'
roster_state(C, ZK, ZS)
wz = inbox(C, 'zeta', 'task-z', frm='alpha'); append(z0, [msg('user', wz), msg('assistant', 'ZETA-WORKS-ON-TASK-Z')])
wo = inbox(C, 'omega', 'task-o'); omega = CFG/'sessions/2026/12/09/rollout-never-known.jsonl'; append(omega, [msg('user', wo)])
p = collect(C, S); check('T0-collect-ok', p.returncode == 0, p.stderr)
a = attribution(S, one(S, wz)); check('T1-delivery-to-nondefault-participant', a.get('task_id') == 'task-z' and a.get('method') == 'delivery', a)
a = attribution(S, one(S, 'ZETA-WORKS-ON-TASK-Z')); check('T1-zeta-work-follows-task', a.get('task_id') == 'task-z', a)
a = attribution(S, one(S, wo)); check('T2-unestablished-recipient-is-not-a-destination', a.get('task_id') is None, a)
for who in ('zeta', 'omega'):
    f = C/'reviews/task-z'/(who + '.notes.md'); f.parent.mkdir(parents=True, exist_ok=True); f.write_text('# Review\n\ntask_id: task-z\nstatus: accepted\n\nREVIEW-BY-%s\n' % who)
collect(C, S); rv = aud(S, 'reviews', '--json')
rows = {r.get('review_id'): r for r in (json.loads(l) for l in rv.stdout.splitlines() if l.strip().startswith('{'))}
zr, orow = rows.get('reviews/task-z/zeta.notes.md', {}), rows.get('reviews/task-z/omega.notes.md', {})
check('T3-review-author-known-participant-from-path', zr.get('author') == 'zeta' and zr.get('author_basis') == 'path', (zr, rv.stderr))
check('T3-review-author-never-known-not-from-path', orow.get('review_id') and orow.get('author') is None and orow.get('author_basis') == 'unknown', orow)
# identical answers with the live project absent / unreadable / changed (store-only interpretation)
def answers(s): return aud(s, 'query', '--json', '--attribution', '--limit', '100000').stdout
base_ans = answers(S); saved = T/'p1-saved'; shutil.copytree(C, saved)
(C/'state/team.json').write_text('{broken'); same1 = answers(S) == base_ans
shutil.rmtree(C); same2 = answers(S) == base_ans
shutil.copytree(saved, C); roster_state(C, ZK + [('eta', 'codex')], {'left': ZS['left'], 'right': {'participant': 'eta', 'kind': 'codex', 'incarnation': 8}}, rev=9); same3 = answers(S) == base_ans
check('T4-interpretation-independent-of-live-project', same1 and same2 and same3, (same1, same2, same3))
roster_state(C, ZK, ZS)
# ======== older installed collector after the boundary (r3 §1; rule 1 views) ========
OLD = os.environ.get('MERCURY_TEST_OLD_APP')
if not OLD or not (Path(OLD)/'bin/mercury-audit').exists():
    print('SKIP O-older-collector (set MERCURY_TEST_OLD_APP to an installed older Mercury app)')
else:
    oldc = lambda: run(Path(OLD)/'bin/mercury-audit', 'collect', '--project', C, extra={'MERCURY_AUDIT_STORE': str(S)})
    append(z0, [msg('assistant', 'OLD-COLLECTED-ZETA-SAYS')]); pre = rollout('preempted', C, R, [msg('assistant', 'PREEMPTED-FIRST-SAYS')], binding=('zeta', 3))
    p = oldc(); check('O1-older-collector-appends', p.returncode == 0, p.stderr)
    e = one(S, 'OLD-COLLECTED-ZETA-SAYS'); check('O1-older-collector-event-has-no-ownership', 'labels' in e and 'participant_evidence' not in e['labels'], e)
    ok, why = verify(S); check('O2-new-verifier-accepts-store-after-old-append', ok, why)
    pv = run(Path(OLD)/'packaging/audit/store.pl', 'verify', S); check('O3-older-verifier-fails-closed-on-new-vocabulary', pv.returncode != 0, pv.stdout + pv.stderr)
    tl = aud(S, 'timeline', '--limit', '100000').stdout
    line = [l for l in tl.splitlines() if 'OLD-COLLECTED-ZETA-SAYS' in l]
    check('O4-timeline-shows-preempted-as-unestablished', len(line) == 1 and 'unestablished' in line[0] and ' codex ' not in line[0].split('[recorded actor')[0], line)
    sh = aud(S, 'show', e['event_id']).stdout; check('O4-show-explains-preemption', 'actor: unestablished (recorded actor codex)' in sh, sh[-600:])
    append(pre, [msg('assistant', 'PREEMPTED-LATER-SAYS')]); p = collect(C, S); f = one(S, 'PREEMPTED-LATER-SAYS')
    check('O5-source-first-taken-by-older-collector-stays-unestablished', owner(f)[:3] == ('unknown', None, 'unestablished'), f)
    ok, why = verify(S); check('O6-verify-after-mixed-collection', ok, why)
# ======== r1 review findings (codex.s2d2c-review.md R1-R5) ========
import time
def fc(cid, cmd): return rec('response_item', dict(type='function_call', name='exec_command', call_id=cid, arguments=json.dumps(dict(cmd=cmd))))
def fo(cid, out): return rec('response_item', dict(type='function_call_output', call_id=cid, output=dict(output=out, exit_code=0)))
def checks(s):
    q = aud(s, 'checks', '--json'); return {r['id']: r for r in (json.loads(l) for l in q.stdout.splitlines() if l.strip().startswith('{'))}
# R1: adding the boundary never changes the interpretation of events committed before it
C1, R1d = project('r1'); S1 = T/'store-r1'
rollout('legacy-checks', C1, R1d, [fc('pt', 'pytest tests/'), fo('pt', '======== 3 passed in 0.04s ========\n')])
collect(C1, S1); before = checks(S1)
ensure(S1); after = checks(S1)
check('R1-pre-boundary-check-rows-exist', any(r.get('actor') == 'codex' for r in before.values()), before)
check('R1-boundary-does-not-change-pre-boundary-results', before and {k: v.get('actor') for k, v in before.items()} == {k: v.get('actor') for k, v in after.items()}, ({k: v.get('actor') for k, v in after.items()}))
# R2: no ownership cache or other derived pointer can replace the establishing owner
z = CFG/'sessions/2026/12/09/rollout-pre-zeta.jsonl'
ident_z = one(S, 'POST-ZETA-SAYS')['source']['identity']
def owners(s, c, ids): q = run(STORE_PL, 'source-owners', s, stdin=json.dumps({'home': str(H/'.mercury'), 'project_id': c.name, 'identities': ids, 'roster_identity': f'home={c}|roster=state/team.json'})); return json.loads(q.stdout)['owners'] if q.returncode == 0 else {'_err': q.stderr}
o0 = owners(S, C, [ident_z]).get(ident_z, {})
for f in (S/'cursors').glob('*'):
    if f.name.startswith('owner-'): f.write_text(json.dumps({'n': 10**9, 'event_id': 'f' * 64}))
(S/'cursors'/'owner-planted.json').write_text(json.dumps({'n': 1, 'event_id': '0' * 64}))
o1 = owners(S, C, [ident_z]).get(ident_z, {})
check('R2-owner-is-the-establishing-event-regardless-of-derived-files', o0.get('participant') == 'zeta' and (o0.get('participant'), o0.get('participant_evidence'), o0.get('incarnation'), o0.get('roster_proof'), o0.get('event_id')) == (o1.get('participant'), o1.get('participant_evidence'), o1.get('incarnation'), o1.get('roster_proof'), o1.get('event_id')), (o0, o1))
append(z, [msg('assistant', 'AFTER-PLANT-ZETA-SAYS')]); collect(C, S); e = one(S, 'AFTER-PLANT-ZETA-SAYS')
check('R2-append-after-planted-pointer-keeps-owner-and-proof', owner(e)[:3] == ('zeta', 'zeta', 'binding') and e['links'].get('roster_proof') == o0.get('roster_proof'), e)
# R3: complete participant ids; declared authors need committed proof; fingerprints need committed proof
C3, R3d = project('r3'); S3 = T/'store-r3'; run(STORE_PL, 'init', S3); ensure(S3)
roster_state(C3, [('claude-code', 'claude'), ('codex', 'codex'), ('codex-helper', 'codex')], {'left': {'participant': 'claude-code', 'kind': 'claude', 'incarnation': 1}, 'right': {'participant': 'codex-helper', 'kind': 'codex', 'incarnation': 2}})
def rv(c, name, author=None, rid='rv'):
    f = c/'reviews/task-r'/name; f.parent.mkdir(parents=True, exist_ok=True)
    blk = '' if author is None else '```mercury-review\n' + json.dumps({'schema': 'mercury-review-v1', 'review_id': rid, 'author': author, 'verdict': 'accepted', 'findings': [], 'dispositions': [], 'supersedes': []}) + '\n```\n'
    f.write_text('# Review\n\ntask_id: task-r\n' + ('status: accepted\n' if author is None else '') + '\n' + blk + 'BODY ' + name + '\n')
rv(C3, 'codex-helper.notes.md'); rv(C3, 'codex-helper.declared.md', 'codex-helper', 'rv-ch'); rv(C3, 'zeta2.declared.md', 'omega', 'rv-om')
collect(C3, S3)
rows3 = [json.loads(l) for l in aud(S3, 'reviews', '--json').stdout.splitlines() if l.strip().startswith('{')]
byid = lambda s: [r for r in rows3 if s in json.dumps(r)]
n = [r for r in rows3 if r.get('review_id') == 'reviews/task-r/codex-helper.notes.md']
check('R3-prefix-name-is-the-complete-participant', len(n) == 1 and n[0].get('author') == 'codex-helper', n)
d = [r for r in rows3 if r.get('review_id') == 'rv-ch']
check('R3-correct-declaration-accepted', len(d) == 1 and d[0].get('author') == 'codex-helper' and d[0].get('state') != 'invalid', d)
om = [r for r in rows3 if r.get('review_id') == 'rv-om']
check('R3-never-known-declared-author-not-established', len(om) == 1 and om[0].get('author') is None and om[0].get('declared_author') == 'omega', om)
ev3 = [x for x in events(S3) if x['kind'] == 'review']
check('R3-review-events-carry-committed-proof', ev3 and all(proof_ok(S3, x, 'codex-helper') for x in ev3), [x.get('links') for x in ev3])
# fingerprint: a post-boundary inbox naming a never-known participant is not a task claim; a known one is
wk = inbox(C3, 'codex-helper', 'task-k'); wn = inbox(C3, 'codex-helper', 'task-n', frm='omega')
rollout('r3-helper', C3, R3d, [msg('user', wk), msg('user', wn)], binding=('codex-helper', 2)); collect(C3, S3)
a = attribution(S3, one(S3, wk)); b = attribution(S3, one(S3, wn))
check('R3-fingerprint-known-participants-proven', a.get('task_id') == 'task-k', a)
check('R3-fingerprint-never-known-participant-refused', b.get('task_id') is None, b)
inbox_ev = [x for x in events(S3) if x['source']['kind'] == 'mercury-inbox']
check('R3-inbox-events-carry-committed-proof', inbox_ev and all(proof_ok(S3, x, 'codex-helper') for x in inbox_ev), [x.get('links') for x in inbox_ev])
# R4: ownership lookup over a long pre-boundary history is linear, bounded and quick
S4 = T/'store-r4'; run(STORE_PL, 'init', S4); ident4 = 'home=/h|stream=long'
caps = ''.join(json.dumps({'source': {'kind': 'dispatch-log', 'identity': ident4, 'generation': '1:2:0', 'coverage': 'append-stream', 'format': None, 'parser_version': 't'},
    'range': [i * 2, i * 2 + 2], 'raw_b64': 'eHgK' if False else __import__('base64').b64encode(b'x\n').decode(), 'events': [{'discriminator': 'part=1', 'ts': None, 'home': '/h', 'project_id': 'p', 'task_id': None,
    'launch_id': None, 'session_id': None, 'actor': 'mercury', 'role': None, 'kind': 'mercury-dispatch', 'labels': {}, 'summary': 's%d' % i, 'text': 'x%d' % i, 'links': {}, 'flags': []}]}) + '\n' for i in range(800))
cp = run(STORE_PL, 'commit', S4, '-', stdin=caps); check('R4-fixture-800-records', cp.returncode == 0, cp.stderr[-300:])
ensure(S4); t0 = time.monotonic()
q = run(STORE_PL, 'source-owners', S4, stdin=json.dumps({'home': '/h', 'project_id': 'p', 'identities': [ident4]})); dt = time.monotonic() - t0
check('R4-800-record-history-owner-lookup-under-5s', q.returncode == 0 and json.loads(q.stdout)['owners'] == {} and dt < 5, (dt, q.stderr[-300:]))
# R4b: foreign-scope post-boundary history of a shared source identity is scanned linearly (no owner; late owner)
S4b = T/'store-r4b'; run(STORE_PL, 'init', S4b); ensure(S4b); ident4b = 'claude=-shared|session=s-big'
def capb(i, project, labels=None):
    return json.dumps({'source': {'kind': 'claude-jsonl', 'identity': ident4b, 'generation': '1:9:0', 'coverage': 'append-stream', 'format': None, 'parser_version': 't'},
        'range': [i * 2, i * 2 + 2], 'raw_b64': __import__('base64').b64encode(b'y\n').decode(), 'events': [{'discriminator': 'part=1', 'ts': None, 'home': '/h', 'project_id': project, 'task_id': None,
        'launch_id': None, 'session_id': 's-big', 'actor': 'unknown', 'role': None, 'kind': 'agent-message', 'labels': labels or {'participant_evidence': 'unestablished'}, 'summary': 's', 'text': 'y%d' % i, 'links': {}, 'flags': []}]}) + '\n'
cp = run(STORE_PL, 'commit', S4b, '-', stdin=''.join(capb(i, 'p') for i in range(400))); check('R4b-fixture-400-foreign-post-boundary-records', cp.returncode == 0, cp.stderr[-300:])
def lookup4b(project):
    t0 = time.monotonic(); q = run(STORE_PL, 'source-owners', S4b, stdin=json.dumps({'home': '/h', 'project_id': project, 'identities': [ident4b]})); return q, time.monotonic() - t0
q, dt = lookup4b('other'); check('R4b-no-owner-after-400-foreign-records-under-5s', q.returncode == 0 and json.loads(q.stdout)['owners'] == {} and dt < 5, (dt, q.stderr[-300:]))
cp = run(STORE_PL, 'commit', S4b, '-', stdin=capb(400, 'other') + capb(401, 'other', {'participant_evidence': 'legacy-default'}))
late = [x for x in events(S4b) if x['project_id'] == 'other']
q, dt = lookup4b('other'); o = json.loads(q.stdout)['owners'].get(ident4b, {}) if q.returncode == 0 else {}
check('R4b-late-same-scope-establishment-is-first-in-scope-and-quick', cp.returncode == 0 and o.get('event_id') == min(late, key=lambda x: x['seq'])['event_id'] and o.get('participant_evidence') == 'unestablished' and dt < 5, (dt, o, q.stderr[-300:]))
q, dt = lookup4b('p'); o = json.loads(q.stdout)['owners'].get(ident4b, {}) if q.returncode == 0 else {}
check('R4b-same-scope-early-return', o.get('event_id') == min([x for x in events(S4b) if x['project_id'] == 'p'], key=lambda x: x['seq'])['event_id'] and dt < 5, (dt, o))
ok, why = verify(S4b); check('R4b-verify', ok, why)
# R5: the Claude no-ledger legacy fallback needs evidence that the session predates roster activation
C5a, R5a = project('r5-strict'); C5b, R5b = project('r5-never'); S5 = T/'store-r5'; run(STORE_PL, 'init', S5); ensure(S5)
r = {'schema': 1, 'roster_revision': 1, 'seats': {'left': {'participant': 'claude-code', 'kind': 'claude', 'incarnation': 1}, 'right': {'participant': 'codex', 'kind': 'codex', 'incarnation': 1}},
     'known': [{'participant': 'claude-code', 'kind': 'claude'}, {'participant': 'codex', 'kind': 'codex'}], 'next_incarnation': {'left': 2, 'right': 2}, 'receipts': [],
     'launch_id': 'l-two', 'binding': {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1}, 'launches': ['l-one', 'l-two']}
(C5a/'state/team.json').write_text(json.dumps({'protocol_version': 1, 'project_id': C5a.name, 'revision': 1, 'phase': 'formed', 'lead': 'claude-code', 'reviewer': 'codex', 'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': r}))
pr = run('perl', src/'packaging/team.pl', C5a, C5a.name, 'roster'); check('R5-fixture-strict-default-roster-valid', pr.returncode == 0, pr.stdout + pr.stderr)
claude_session(R5a, 's-strict', ['STRICT-NO-LEDGER']); claude_session(R5b, 's-never', ['NEVER-ACTIVATED-NO-LEDGER'])
collect(C5a, S5); collect(C5b, S5)
check('R5-activated-roster-no-ledger-is-unestablished', owner(one(S5, 'STRICT-NO-LEDGER'))[:3] == ('unknown', None, 'unestablished'), one(S5, 'STRICT-NO-LEDGER'))
check('R5-never-activated-no-ledger-is-legacy-default', owner(one(S5, 'NEVER-ACTIVATED-NO-LEDGER'))[:3] == ('claude-code', 'claude-code', 'legacy-default'), one(S5, 'NEVER-ACTIVATED-NO-LEDGER'))
# ---- S2d-4 r2 (codex.s2d4-r1-review R1): an activated project whose roster cannot be read is never collected under
# pre-boundary (legacy) rules: the pass is refused, nothing is admitted, and a retry after repair collects under v2 ----
def strict_state(c): return {'protocol_version': 1, 'project_id': c.name, 'revision': 1, 'phase': 'formed', 'lead': 'claude-code', 'reviewer': 'codex', 'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': r}
C6, R6 = project('r6-damaged'); S6 = T/'store-r6'; run(STORE_PL, 'init', S6)
(C6/'state/team.json').write_text(json.dumps(strict_state(C6))); good6 = (C6/'state/team.json').read_bytes()
claude_session(R6, 's-damaged', ['DAMAGED-ROSTER-SAYS'])
(C6/'state/team.json').write_text('{"truncated'); bad6 = (C6/'state/team.json').read_bytes()
for tag, cmd in (('cli', lambda: collect(C6, S6)), ('direct', lambda: run('perl', src/'packaging/audit/collect.pl', '--store', S6, '--project', C6))):
    p = cmd()
    ev6 = events(S6) if (S6/'events').exists() else []
    check('R1-unreadable-roster-fresh-store-refused-not-legacy-' + tag, p.returncode != 0 and not [e for e in ev6 if e['kind'] == 'vocabulary']
          and not (by_text(S6, 'DAMAGED-ROSTER-SAYS') if ev6 else []), (p.returncode, p.stderr[-300:], [e['kind'] for e in ev6]))
check('R1-damaged-roster-left-as-found', (C6/'state/team.json').read_bytes() == bad6)
(C6/'state/team.json').write_bytes(good6); p = collect(C6, S6)
check('R1-retry-after-repair-boundary-then-unestablished', p.returncode == 0 and len([e for e in events(S6) if e['kind'] == 'vocabulary']) == 1
      and owner(one(S6, 'DAMAGED-ROSTER-SAYS'))[:3] == ('unknown', None, 'unestablished'), (p.stderr[-300:], one(S6, 'DAMAGED-ROSTER-SAYS')))
# ---- R3: the batched ownership lookup stays within the store writer's input limits (4 MiB, 100,000 identities) ----
import uuid
C7, R7 = project('r7-many'); S7 = T/'store-r7'; run(STORE_PL, 'init', S7); ensure(S7)
(C7/'state/team.json').write_text(json.dumps(strict_state(C7)))
d7 = CCFG/'projects'/enc(R7); d7.mkdir(parents=True, exist_ok=True)
for _ in range(50000): (d7/(str(uuid.uuid4()) + '.jsonl')).touch()
p = run('perl', src/'packaging/audit/collect.pl', '--store', S7, '--project', C7, '--seconds', '0')
st7 = json.loads((C7/'state/audit/collector-state.json').read_text()) if (C7/'state/audit/collector-state.json').exists() else {}
check('R3-over-limit-owner-lookup-batched-pass-succeeds', p.returncode == 0 and not st7.get('last_error'), (p.returncode, p.stderr[-300:], st7.get('last_error')))
# merged correctly: with one identity per batch a committed owner is still found for a new capture of its source
claude_session(SHARED, 's-shared', ['SHARED-BATCHED']); (CA/'state/audit/collector-state.json').unlink(missing_ok=True)
p = run(src/'bin/mercury-audit', 'collect', '--project', CA, extra={'MERCURY_AUDIT_STORE': str(SB), 'MERCURY_AUDIT_OWNER_BATCH_IDS': '1'})
pa = [x for x in by_text(SB, 'SHARED-BATCHED') if x['project_id'] == 'pa']
check('R3-small-batches-merge-committed-owner', p.returncode == 0 and len(pa) == 1 and owner(pa[0])[:3] == ('alpha', 'alpha', 'ledger'), (p.stderr[-300:], [owner(x) for x in pa]))
shutil.rmtree(T) if not os.environ.get('KEEP') else print('kept', T)
print('\naudit-participants: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
