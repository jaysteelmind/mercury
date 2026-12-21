# 2026-10-04 — protocol_version: 1
# Audit phase 1c-ii-a: the collector (packaging/audit/collect.pl via `mercury-audit collect`), its use of the
# writer's progress query, and the coordinator's supervision entry, final pass and off-interval mark. Private
# temporary homes and stores only; no agent CLIs, no tmux.
import base64, fcntl, gzip, hashlib, json, os, shutil, stat, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]); audit_bin = src / 'bin/mercury-audit'; store_pl = src / 'packaging/audit/store.pl'; lib = src / 'bin/mercury-audit-journal.sh'
passed = 0
def check(name, ok, detail=''):
    global passed
    if not ok: raise AssertionError(name + ': ' + str(detail)[:1500])
    passed += 1; print('PASS ' + name)

tmp = Path(tempfile.mkdtemp(prefix='mercury-audit-collect-')); os.chmod(tmp, 0o700)
HOME = tmp / 'h'; HOME.mkdir(mode=0o700)
def env(**kw):
    e = {'HOME': str(HOME), 'PATH': os.environ['PATH'], 'LANG': 'C.UTF-8'}; e.update(kw); return e
def project(name):
    c = tmp / 'home' / 'projects' / name
    for d in ('state/live', 'state/inbox/codex', 'log', 'reviews', 'notes/claude-code'): (c / d).mkdir(parents=True, exist_ok=True)
    return c
def collect(c, store, **kw):
    p = subprocess.run([str(audit_bin), 'collect', '--project', str(c), *kw.pop('args', [])], capture_output=True, text=True, env=env(MERCURY_AUDIT_STORE=str(store), **kw), timeout=120)
    return p.returncode, p.stdout, p.stderr
def journal(c, kind, *args, content=None, **kw):
    cmd = '. "$1"; shift; audit_journal "$@"'
    a = [str(c), kind] + (['--content', content] if content is not None else []) + list(args)
    subprocess.run(['bash', '-c', cmd, '_', str(lib), *a], env=env(**kw), check=True, timeout=30)
def events(store):
    out = []
    for f in sorted((store / 'events').rglob('*.ndjson*')):
        data = gzip.decompress(f.read_bytes()) if f.suffix == '.gz' else f.read_bytes()
        out += [json.loads(l) for l in data.decode().splitlines() if l]
    return out
def records(store): return sum(len(f.read_text().splitlines()) for f in (store / 'commits').rglob('*.log'))
def verify(store): p = subprocess.run(['perl', str(store_pl), 'verify', str(store)], capture_output=True, text=True, env=env()); return p.returncode, p.stdout + p.stderr
def of(store, rel): return [e for e in events(store) if e['source']['identity'].endswith('|' + rel)]
def content(store, e):
    if e['content']['complete_inline']: return (e['content']['inline'] or '').encode()
    b = e['content']['blob'][7:]; return gzip.decompress((store / 'blobs/sha256' / b[:2] / (b + '.gz')).read_bytes())

# ---- the first pass: every source class ----
C = project('p1'); S = tmp / 'store1'
(C / 'HANDOFF.md').write_text('task_id: t1\nfrom: claude-code\nto: codex\nstatus: ready\n')
(C / 'state/live/dispatch.log').write_text('2026-10-04T10:00:00\tedge-dispatched target=codex\n2026-10-04T10:00:01\tqueue-drop agent=codex\npartial')
(C / 'state/inbox/codex/w1.md').write_text('# Mercury wake inbox\nthe wake\n')
(C / 'log/handoff.codex.md').write_text('# log\nentry one\n')
(C / 'reviews/r1.md').write_text('verdict: accepted\n'); (C / 'notes/claude-code/n1.md').write_text('a note\n')
(C / 'state/live/panes.log').write_bytes(b'\x1b[1mpane bytes\x1b[0m\n')
journal(C, 'mercury-wake', 'wake_target=codex', 'outcome=delivered', 'fingerprint=1:2', 'unregistered=x', content='the delivered prompt', MERCURY_LAUNCH_ID='l-1')
rc, out, err = collect(C, S)
check('a first pass succeeds', rc == 0, (rc, out, err))
rc, v = verify(S); check('the store verifies after the pass (every event valid against the contract)', rc == 0, v)
w = of(S, 'stream=state/audit/journal.ndjson')
check('a journal record becomes its own kind with its registry labels, context and content', len(w) == 1 and w[0]['kind'] == 'mercury-wake' and w[0]['labels'] == {'bytes': 20, 'fingerprint': '1:2', 'outcome': 'delivered', 'wake_target': 'codex'}
      and w[0]['launch_id'] == 'l-1' and w[0]['content']['inline'] == 'the delivered prompt' and w[0]['source']['coverage'] == 'producer-journal', w)
d = of(S, 'stream=state/live/dispatch.log')
check('dispatch lines become mercury-dispatch events; the partial last line waits', [e['labels']['outcome'] for e in d] == ['edge-dispatched', 'queue-drop'] and all('partial' not in (e['content']['inline'] or '') for e in d), d)
check('an inbox wake file is captured whole as mercury-wake', [(e['kind'], e['labels']['wake_target'], e['source']['coverage']) for e in of(S, 'inbox=codex/w1.md')] == [('mercury-wake', 'codex', 'immutable-record')])
check('HANDOFF.md is an observed baton snapshot with its fields', [(e['kind'], e['labels']['baton_status'], e['labels']['baton_to'], e['source']['coverage']) for e in of(S, 'snapshot=HANDOFF.md')] == [('baton', 'ready', 'codex', 'observed-snapshot')])
check('handoff shard lines are handoff events by their agent', [(e['kind'], e['actor']) for e in of(S, 'stream=log/handoff.codex.md')] == [('handoff', 'codex'), ('handoff', 'codex')])
check('reviews and notes are snapshots', [e['kind'] for e in of(S, 'snapshot=reviews/r1.md')] == ['review'] and [e['kind'] for e in of(S, 'snapshot=notes/claude-code/n1.md')] == ['file-snapshot'])
pr = of(S, 'stream=state/live/panes.log')
check('pane bytes are kept as pane-raw, exactly', len(pr) == 1 and pr[0]['kind'] == 'pane-raw' and content(S, pr[0]) == b'\x1b[1mpane bytes\x1b[0m\n', pr)
n_events, n_records = len(events(S)), records(S)
rc, out, err = collect(C, S)
check('a second pass with nothing new adds no event and no completion record', rc == 0 and len(events(S)) == n_events and records(S) == n_records, (len(events(S)), n_events, records(S), n_records))
(C / 'state/audit/collector-state.json').unlink()
rc, out, err = collect(C, S)
check('losing the collector state costs re-reading only: no duplicates', rc == 0 and len(events(S)) == n_events, (len(events(S)), n_events))

# ---- append streams: growth, completion of a partial line, truncation, regrowth, rotation ----
with open(C / 'state/live/dispatch.log', 'a') as f: f.write(' line\n2026-10-04T10:00:03\tedge-parked x\n')
collect(C, S)
d = of(S, 'stream=state/live/dispatch.log')
check('a completed partial line and a new line are captured once each', [e['content']['inline'].split('\t')[-1] for e in d] == ['edge-dispatched target=codex', 'queue-drop agent=codex', 'partial line', 'edge-parked x'], [e['content']['inline'] for e in d])
dl = C / 'state/live/dispatch.log'; ino = dl.stat().st_ino
with open(dl, 'r+') as f: f.truncate(0)
with open(dl, 'a') as f: f.write('2026-10-04T11:00:00\tafter-truncate\n')
check('(setup) the truncation kept the inode', dl.stat().st_ino == ino)
collect(C, S)
d = of(S, 'stream=state/live/dispatch.log')
g = [e for e in d if e['kind'] == 'gap']
check('a same-inode truncation gives a truncated gap and a new epoch, keeping the new prefix', len(g) == 1 and g[0]['labels']['gap_reason'] == 'truncated' and g[0]['source']['generation'].endswith(':1')
      and d[-1]['content']['inline'].endswith('after-truncate') and d[-1]['source']['generation'].endswith(':1'), [(e['kind'], e['source']['generation']) for e in d])
size = dl.stat().st_size
with open(dl, 'r+') as f: f.truncate(0)
with open(dl, 'a') as f: f.write('2026-10-04T12:00:00\tregrown past the old cursor with other bytes\n')
check('(setup) regrown beyond the cursor in place', dl.stat().st_size > size and dl.stat().st_ino == ino)
collect(C, S)
g = [e for e in of(S, 'stream=state/live/dispatch.log') if e['kind'] == 'gap']
check('a truncation regrown beyond the cursor is still detected (the last capture no longer matches)', len(g) == 2 and g[-1]['source']['generation'].endswith(':2'), [(e['labels'], e['source']['generation']) for e in g])
dl.rename(C / 'state/live/dispatch.log.1'); dl.write_text('2026-10-04T13:00:00\trotated in\n')
collect(C, S)
d = of(S, 'stream=state/live/dispatch.log')
check('a replaced file (new inode) gives a rotated gap and continues on the new file', d[-2]['kind'] == 'gap' and d[-2]['labels']['gap_reason'] == 'rotated' and d[-1]['content']['inline'].endswith('rotated in'), [(e['kind'], e['labels']) for e in d[-2:]])
rc, v = verify(S); check('the store verifies after truncations and rotation', rc == 0, v)

# ---- the journal: torn lines, sidecars, failures ----
J = C / 'state/audit/journal.ndjson'
with open(J, 'ab') as f: f.write(b'{"kind":"torn')
journal(C, 'queue', 'queue_action=queued', content='after the torn line')
journal(C, 'presence', content='P' * 70000)
journal(C, 'mercury-dispatch', 'outcome=' + 'L' * 70000)
with open(C / 'state/audit/journal-failures', 'ab') as f: f.write(b'xx')
collect(C, S)
j = of(S, 'stream=state/audit/journal.ndjson')
kinds = [e['kind'] for e in j]
check('a torn journal line is kept as unclassified, verbatim', 'unclassified' in kinds and any(content(S, e) == b'{"kind":"torn' for e in j if e['kind'] == 'unclassified'), kinds)
check('the record after it is collected normally', any(e['kind'] == 'queue' and e['content']['inline'] == 'after the torn line' for e in j))
pe = [e for e in j if e['kind'] == 'presence']
check('sidecar content is resolved, verified and kept as the event content', len(pe) == 1 and content(S, pe[0]) == b'P' * 70000, pe)
dd = [e for e in j if e['kind'] == 'mercury-dispatch']
check('a whole-record sidecar is resolved (the oversized label is dropped by type, the record is kept as raw evidence)', len(dd) == 1 and dd[0]['labels'].get('outcome') == 'L' * 70000, [e['labels'] for e in dd])
fl = of(S, 'stream=state/audit/journal-failures')
check('journal write failures become a store-unwritable gap and a health event', [(e['kind'], e['labels'].get('gap_reason') or e['labels'].get('state')) for e in fl] == [('gap', 'store-unwritable'), ('health', 'unhealthy')] and '2 journal write' in fl[0]['labels']['detail'], [(e['kind'], e['labels']) for e in fl])

# ---- snapshots and immutable records: once per version ----
(C / 'HANDOFF.md').write_text('task_id: t1\nfrom: codex\nto: claude-code\nstatus: needs-revision\n')
collect(C, S); collect(C, S)
b = of(S, 'snapshot=HANDOFF.md')
check('a changed HANDOFF is a new observed version (next epoch), captured once', [(e['labels']['baton_status'], e['source']['generation'].split(':')[2]) for e in b] == [('ready', '0'), ('needs-revision', '1')], [(e['labels'], e['source']['generation']) for e in b])
hp = C / 'HANDOFF.md'; st0 = hp.stat()
hp.write_text('task_id: t1\nfrom: codex\nto: claude-code\nstatus: needs-revision\n'.replace('needs-revision', 'needs-attentio'))
os.utime(hp, ns=(st0.st_atime_ns, st0.st_mtime_ns))   # same size and the same mtime: only ctime tells
collect(C, S)
check('a same-size rewrite with an unchanged mtime is still detected (ctime)', [e['labels']['baton_status'] for e in of(S, 'snapshot=HANDOFF.md')] == ['ready', 'needs-revision', 'needs-attentio'], [e['labels'] for e in of(S, 'snapshot=HANDOFF.md')])
(C / 'state/inbox/codex/w1.md').write_text('# Mercury wake inbox\nchanged afterwards\n')
collect(C, S)
check('a changed inbox file is a file-snapshot observation, not a rewrite', [e['kind'] for e in of(S, 'inbox=codex/w1.md')] == ['mercury-wake', 'file-snapshot'])
os.utime(C / 'reviews/r1.md', None)
n = len(events(S)); collect(C, S)
check('a touched but unchanged snapshot adds nothing', len(events(S)) == n)

# ---- switches and off intervals: what is written while audit is off is never collected (Operator decision) ----
def aud(store, *a): return subprocess.run([str(audit_bin), *a], env=env(MERCURY_AUDIT_STORE=str(store)), capture_output=True, text=True, check=True)
aud(S, 'register', '--project', str(C), '--pid', str(os.getpid()))   # a running coordinator of this project
with open(C / 'state/live/dispatch.log', 'a') as f: f.write('2026-10-04T13:59:00\tbefore disable, not yet collected\n')
aud(S, 'disable')
rec = json.loads((S / 'switches.ndjson').read_text().splitlines()[-1])
check('a disable records a boundary snapshot of this known project (stream versions, file digests) and a millisecond time', str(C) in rec['projects'] and 'state/live/dispatch.log' in rec['projects'][str(C)]['streams'] and 'HANDOFF.md' in rec['projects'][str(C)]['files'] and len(rec['ts']) == 24, rec)
journal(C, 'lock', 'lock_name=while-off', MERCURY_AUDIT_STORE=str(S))
with open(C / 'state/live/dispatch.log', 'a') as f: f.write('2026-10-04T14:00:00\twhile disabled\n')
(C / 'notes/claude-code/during-off.md').write_text('written while off\n')
n_off = len(events(S)); rc, out, err = collect(C, S)
check('while disabled, the collector collects nothing', rc == 0 and len(events(S)) == n_off, (len(events(S)), n_off))
aud(S, 'enable')
with open(C / 'state/live/dispatch.log', 'a') as f: f.write('2026-10-04T14:10:00\tafter enable\n')   # immediately: no pass in between
rc, out, err = collect(C, S)
allc = b''.join(content(S, e) for e in events(S))
check('the backlog from before the disable is collected; what was written while off never is; what follows the enable is', rc == 0 and b'before disable, not yet collected' in allc and b'while disabled' not in allc and b'\tafter enable' in allc
      and not any(e['labels'].get('lock_name') == 'while-off' for e in events(S)), (rc, err))
ga = [e for e in of(S, 'stream=state/live/dispatch.log') if e['kind'] == 'gap' and e['labels']['gap_reason'] == 'audit-off']
check('the skipped bytes are exactly the off interval, as a truthful audit-off gap with their size', len(ga) == 1 and ga[0]['labels']['gap_bytes'] == len('2026-10-04T14:00:00\twhile disabled\n'), [e['labels'] for e in ga])
check('a snapshot version written while off is not collected; an audit-off gap marks it', b'written while off' not in allc and [e['labels']['gap_reason'] for e in of(S, 'snapshot=notes/claude-code/during-off.md')] == ['audit-off'], [e['kind'] for e in of(S, 'snapshot=notes/claude-code/during-off.md')])
(C / 'notes/claude-code/during-off.md').write_text('changed after enable\n')
(C / 'state/audit/collector-state.json').unlink(); collect(C, S); collect(C, S)
allc = b''.join(content(S, e) for e in events(S))
check('after a restart without collector state: still exact (the boundaries are store records), changes after enable collected once', allc.count(b'\tafter enable') == 1 and allc.count(b'changed after enable') == 1 and b'while disabled' not in allc)
# a quick disable and enable with no pass in between, and a stream replaced while off
R2 = project('rapid'); SR = tmp / 'store-rapid'; dr = R2 / 'state/live/dispatch.log'; dr.write_text('2026-10-04T10:00:00\tA before\n')
collect(R2, SR)   # A is collected before the disable
aud(SR, 'register', '--project', str(R2), '--pid', str(os.getpid()))
aud(SR, 'disable')
with open(dr, 'a') as f: f.write('2026-10-04T10:00:01\tB off, old file\n')
dr.rename(R2 / 'state/live/dispatch.log.1'); dr.write_text('2026-10-04T10:00:02\tC off, new file\n')
aud(SR, 'enable')
with open(dr, 'a') as f: f.write('2026-10-04T10:00:03\tD after\n')
collect(R2, SR)
allr = b''.join(content(SR, e) for e in events(SR))
check('a quick disable and enable between passes, with the file replaced while off: nothing written while off is collected, from the old file or the new one', b'A before' in allr and b'B off' not in allr and b'C off' not in allr and b'D after' in allr, allr[-300:])
sw = [e for e in events(S) if e['source']['identity'].endswith('|stream=switches.ndjson')]
check('switch history becomes audit-off gaps (disable, enable), never skipped itself', [(e['kind'], e['labels']['gap_reason']) for e in sw] == [('gap', 'audit-off'), ('gap', 'audit-off')] and sw[0]['ts'].endswith('Z'), [(e['kind'], e['labels']) for e in sw])
with open(S / 'switches.ndjson', 'a') as f: f.write('{"action":"dis\n')
collect(C, S)
sw = [e for e in events(S) if e['source']['identity'].endswith('|stream=switches.ndjson')]
check('a damaged switch line is kept as unclassified once it is complete', [e['kind'] for e in sw] == ['gap', 'gap', 'unclassified'], [e['kind'] for e in sw])
(C / 'state/audit/off.ndjson').write_text('{"action":"start","launch_id":"l-off","ts":"2026-10-04T09:00:00.000Z"}\n{"action":"stop","launch_id":"l-off","ts":"2026-10-04T09:30:00.000Z"}\n'); os.chmod(C / 'state/audit/off.ndjson', 0o600)
collect(C, S)
off = of(S, 'stream=state/audit/off.ndjson')
check('an environment-off launch interval becomes audit-off gaps with its launch id', [(e['kind'], e['labels']['gap_reason'], e['launch_id']) for e in off] == [('gap', 'audit-off', 'l-off')] * 2, [(e['kind'], e['labels']) for e in off])
rc, out, err = collect(C, S, MERCURY_AUDIT='0')
check('MERCURY_AUDIT=0: the collector does nothing', rc == 0 and out == '' and err == '')
fp = project('fresh-after-off'); (fp / 'state/live/dispatch.log').write_text('2026-10-04T15:00:00\tolder project content\n')
collect(fp, S)
unknown = [e for e in of(S, 'stream=state/live/dispatch.log') if e['source']['identity'].startswith('home=%s|' % fp)]
check('a previously unknown project cannot treat undated content as pre-disable backlog', len(unknown) == 1 and unknown[0]['kind'] == 'gap' and unknown[0]['labels']['gap_reason'] == 'audit-off' and unknown[0]['labels']['gap_bytes'] == (fp / 'state/live/dispatch.log').stat().st_size)

# ---- health: an unsafe journal folder, a busy or failing writer ----
U = project('unsafe'); SU = tmp / 'store-u'
(U / 'state/audit').mkdir(mode=0o755); os.chmod(U / 'state/audit', 0o755); (U / 'state/audit/journal.ndjson').write_text('{"x":1}\n')
collect(U, SU); collect(U, SU)
h = [e for e in events(SU) if e['kind'] == 'health']
check('an unsafe journal folder is reported once (per condition and day) and not collected', len(h) == 1 and h[0]['labels']['state'] == 'unsafe' and not of(SU, 'stream=state/audit/journal.ndjson'), [(e['kind'], e['labels']) for e in events(SU)])
r0 = records(SU); collect(U, SU); collect(U, SU)
check('repeated passes over the unsafe folder add no completion records (the condition is already committed)', records(SU) == r0, (r0, records(SU)))
(U / 'notes/claude-code/huge.md').write_bytes(b'z' * (9 << 20)); collect(U, SU); collect(U, SU)
lag = [e for e in events(SU) if e['kind'] == 'health' and e['labels']['state'] == 'lagging']
check('a snapshot too large to collect is reported (once), not skipped silently', len(lag) == 1 and 'huge.md' in lag[0]['labels']['detail'] and not of(SU, 'snapshot=notes/claude-code/huge.md'), [e['labels'] for e in lag])
r1 = records(SU); collect(U, SU); collect(U, SU)
check('two standing conditions in one project add no completion records on later passes', records(SU) == r1, (r1, records(SU)))
with open(S / '.lock', 'r+') as lk:
    fcntl.flock(lk, fcntl.LOCK_EX)
    t0 = time.monotonic(); p = subprocess.Popen([str(audit_bin), 'collect', '--project', str(C)], env=env(MERCURY_AUDIT_STORE=str(S)), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(2)
    busy_running = p.poll() is None
fail_store_pl = tmp / 'failing-store.pl'
fail_store_pl.write_text('#!/usr/bin/env perl\nexec("perl", $ENV{REAL_STORE_PL}, @ARGV) unless ($ARGV[0] // "") eq "commit"; exit 6;\n')
p.communicate(timeout=120)
check('(setup) a held store lock makes the writer wait', busy_running)
(C / 'notes/claude-code/n2.md').write_text('second note\n')
rc, out, err = collect(C, S, MERCURY_AUDIT_STORE_PL=str(fail_store_pl), REAL_STORE_PL=str(store_pl))
n2 = of(S, 'snapshot=notes/claude-code/n2.md')
check('a refused commit fails the pass without advancing (exit 1)', rc == 1 and json.loads((C / 'state/audit/collector-state.json').read_text())['streak'] >= 1, (rc, err))
rc, out, err = collect(C, S)
hh = [e for e in events(S) if e['kind'] == 'health' and '|component=collector' in e['source']['identity']]
check('the next good pass commits what was pending (the snapshot hint was not kept by the failed pass)', rc == 0 and len(of(S, 'snapshot=notes/claude-code/n2.md')) == 1, (rc, err))
check('recovery is reported as a lagging health event with the failure', len(hh) >= 1 and hh[-1]['labels']['state'] == 'lagging' and 'refused or failed' in hh[-1]['labels']['detail'], [e['labels'] for e in hh])

# ---- budget and fairness ----
B = project('budget'); SB = tmp / 'store-b'
(B / 'state/live/dispatch.log').write_text(''.join('2026-10-04T10:00:%02d\tline %d %s\n' % (i % 60, i, 'x' * 200) for i in range(3000)))
for i in range(20): (B / ('notes/claude-code/b%02d.md' % i)).write_text('note %d\n' % i * 50)
passes = 0
while passes < 30:
    passes += 1; rc, out, err = collect(B, SB, args=['--budget', '200000'])
    assert rc == 0, err
    if len(of(SB, 'stream=state/live/dispatch.log')) == 3000 and all(of(SB, 'snapshot=notes/claude-code/b%02d.md' % i) for i in range(20)): break
check('a byte budget spreads the work over passes and everything is eventually collected', passes > 1 and passes < 30, passes)
check('the budget bounds each pass: the dispatch log is split into several captures', len({tuple(e['source']['range']) for e in of(SB, 'stream=state/live/dispatch.log')}) > 3, len({tuple(e['source']['range']) for e in of(SB, 'stream=state/live/dispatch.log')}))
check('no line is collected twice across budgeted passes', len(of(SB, 'stream=state/live/dispatch.log')) == 3000 and len({e['event_id'] for e in events(SB)}) == len(events(SB)))

B2 = project('budget-tiny'); SB2 = tmp / 'store-b2'
(B2 / 'state/live/dispatch.log').write_text(''.join('2026-10-04T10:00:00\tlong line %d %s\n' % (i, 'y' * 300) for i in range(3)))
for _ in range(6): collect(B2, SB2, args=['--budget', '50'])
check('a budget smaller than one line still makes progress (one line per pass at least)', len(of(SB2, 'stream=state/live/dispatch.log')) == 3, len(of(SB2, 'stream=state/live/dispatch.log')))
# ---- exclusions and two projects ----
X = project('px'); SX = X / 'notes' / 'store-inside'
(X / 'notes/claude-code/real.md').write_text('real\n')
collect(X, SX)
check('a store inside the project is never collected as a source', not [e for e in events(SX) if 'store-inside' in e['source']['identity']] and of(SX, 'snapshot=notes/claude-code/real.md'), [e['source']['identity'] for e in events(SX)])
P2 = project('p2'); collect(P2, S)  # establish this previously unseen empty project after the off interval
(P2 / 'state/live/dispatch.log').write_text('2026-10-04T10:00:00\tp2 only\n')
collect(P2, S)
check('two projects share one store with separate identities and no cross capture', [e['content']['inline'].split('\t')[-1] for e in events(S) if e['source']['identity'] == 'home=%s|stream=state/live/dispatch.log' % P2] == ['p2 only']
      and not any('p2 only' in (e['content']['inline'] or '') for e in events(S) if e['source']['identity'].startswith('home=%s|' % C)))
rc, v = verify(S); check('the shared store verifies', rc == 0, v)

# ---- the coordinator: supervision entry, final pass, off-interval mark ----
region = tmp / 'region'; region.mkdir()
live = (src / 'bin/mercury-live').read_text()
(region / 'live-functions.sh').write_text(live[:live.index('case "${1:-run}"')].replace('set -euo pipefail', '# neutralized for hermetic sourcing', 1))
shutil.copy(lib, region / 'mercury-audit-journal.sh')
def site(c, body, **kw):
    pre = 'set -u; source "$1" >/dev/null 2>&1; m_emit() { :; }; mkdir -p "$LIVE_DIR"\n'
    return subprocess.run(['bash', '-c', pre + body, '_', str(region / 'live-functions.sh')], capture_output=True, text=True,
                          env=env(MERCURY_HOME=str(c), MERCURY_COLLAB=str(c), MERCURY_LIVE_DIR=str(c / 'state/live'), MERCURY_AUDIT_BIN=str(audit_bin), **kw), timeout=120)
L = project('live'); SL = tmp / 'store-l'
p = site(L, 'audit_collector_enabled && echo on || echo off', MERCURY_AUDIT_STORE=str(SL))
check('the collector entry is enabled when audit is on and the command exists', p.stdout.strip() == 'on', p.stdout + p.stderr)
p = site(L, 'audit_collector_enabled && echo on || echo off', MERCURY_AUDIT_STORE=str(SL), MERCURY_AUDIT='0')
check('the collector entry is disabled by MERCURY_AUDIT=0', p.stdout.strip() == 'off', p.stdout)
p = site(L, 'AUDIT_BIN=/nonexistent; audit_collector_enabled && echo on || echo off', MERCURY_AUDIT_STORE=str(SL))
check('the collector entry is disabled when the command is absent', p.stdout.strip() == 'off', p.stdout)
check('the supervisor registers the collector, and the legacy entry only while audit is not collecting (A5)', 'sup_register audit-collector   "run_audit_collector"           \'audit_collector_enabled\'' in live
      and 'sup_register forensics         "run_forensics_module"          \'[ "$MERCURY_FORENSICS" = "1" ] && [ -x "$FORENSICS_BIN" ] && [ ! -x "$AUDIT_BIN" ]\'' in live)
(L / 'state/live/dispatch.log').write_text('2026-10-04T10:00:00\tfinal pass line\n')
t0 = time.monotonic(); p = site(L, 'audit_final_pass; echo done', MERCURY_AUDIT_STORE=str(SL))
check('the final pass collects what is pending', 'done' in p.stdout and [e['content']['inline'].split('\t')[-1] for e in of(SL, 'stream=state/live/dispatch.log')] == ['final pass line'], (p.stdout, p.stderr))
p = site(L, 'audit_off_mark start; audit_off_mark stop', MERCURY_AUDIT_STORE=str(SL), MERCURY_AUDIT='0', MERCURY_LAUNCH_ID='l-envoff')
ol = [json.loads(l) for l in (L / 'state/audit/off.ndjson').read_text().splitlines()]
check('a launch with MERCURY_AUDIT=0 marks only its interval: start, stop, launch id, time and a boundary snapshot (no content)', [(r['action'], r['launch_id'], sorted(r)) for r in ol] == [('start', 'l-envoff', ['action', 'launch_id', 'scope', 'snapshot', 'ts']), ('stop', 'l-envoff', ['action', 'launch_id', 'scope', 'snapshot', 'ts'])]
      and all(all(len(v.split(':')) == 4 for v in r['snapshot']['streams'].values()) and all(len(d) == 64 for d in r['snapshot']['files'].values()) for r in ol), ol)
p = site(L, 'audit_off_mark start', MERCURY_AUDIT_STORE=str(SL))
check('with audit on, no off mark is written', len((L / 'state/audit/off.ndjson').read_text().splitlines()) == 2)
rc, out, err = collect(L, SL)
check('the collector turns the environment-off interval into audit-off gaps', [e['labels']['gap_reason'] for e in of(SL, 'stream=state/audit/off.ndjson')] == ['audit-off', 'audit-off'])
# ==== revision r1: codex C1-C6 ====
def raw_objects(store):
    out = []
    for f in (store / 'raw').rglob('*.gz'): out.append(gzip.decompress(f.read_bytes()))
    for f in (store / 'blobs').rglob('*.gz'): out.append(gzip.decompress(f.read_bytes()))
    return out
def paused(c, store, point, action, **kw):   # run a pass that pauses at a test point, act, then release it
    ready = tmp / ('ready-' + point + str(time.monotonic())); release = tmp / ('release-' + point + str(time.monotonic()))
    p = subprocess.Popen([str(audit_bin), 'collect', '--project', str(c), *kw.pop('args', [])], env=env(MERCURY_AUDIT_STORE=str(store), MERCURY_AUDIT_COLLECT_PAUSE='%s:%s:%s' % (point, ready, release), **kw), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    t0 = time.monotonic()
    while not ready.exists() and p.poll() is None and time.monotonic() - t0 < 30: time.sleep(0.02)
    hit = ready.exists(); action(); release.write_text('go'); o, e = p.communicate(timeout=120)
    return hit, p.returncode, e.decode()
# C1: hints never hide what the selected store does not hold, nor a version changed while being read
C1 = project('c1'); (C1 / 'notes/claude-code/n.md').write_text('the note\n'); SA = tmp / 'c1-store-a'; SB_ = tmp / 'c1-store-b'
collect(C1, SA); collect(C1, SB_)
check('C1 a fresh store gets every snapshot even though another store already holds it', of(SB_, 'snapshot=notes/claude-code/n.md'), [e['source']['identity'] for e in events(SB_)])
C1b = project('c1b'); nf = C1b / 'notes/claude-code/r.md'; nf.write_text('version A\n'); S1b = tmp / 'c1b-store'
hit, rc, err = paused(C1b, S1b, 'after-read', lambda: nf.write_text('version B\n'))
collect(C1b, S1b); collect(C1b, S1b)
vers = [content(S1b, e) for e in of(S1b, 'snapshot=notes/claude-code/r.md')]
check('C1 a version replaced while it was being read is captured at a later pass', hit and b'version B\n' in vers, (hit, rc, err, vers))
# C2: ancestor links never lead outside the project
C2 = project('c2'); ext = tmp / 'c2-external'; ext.mkdir(mode=0o700); (ext / 'secret.md').write_text('SENTINEL-NOTES\n')
shutil.rmtree(C2 / 'notes'); (C2 / 'notes').symlink_to(ext, target_is_directory=True); S2 = tmp / 'c2-store'
rc, out, err = collect(C2, S2)
check('C2 a linked snapshot root is not followed', rc == 0 and not any(b'SENTINEL-NOTES' in b for b in raw_objects(S2)), [e['source']['identity'] for e in events(S2)])
check('C2 the linked root is reported as unsafe health', any(e['kind'] == 'health' and e['labels']['state'] == 'unsafe' and 'notes' in e['labels']['detail'] for e in events(S2)), [e['labels'] for e in events(S2) if e['kind'] == 'health'])
C2b = project('c2b'); ext2 = tmp / 'c2-external-state'; ext2.mkdir(mode=0o700)
shutil.rmtree(C2b / 'state'); (C2b / 'state').symlink_to(ext2, target_is_directory=True)
rc, out, err = collect(C2b, tmp / 'c2b-store')
# agentchange S2d-4 r2 (R1): the team roster is read through state/, so with a linked state folder the project's activation
# cannot be established: the pass is refused (exit 1) before any content is admitted - still nothing through the link.
check('C2 a linked state folder is neither read nor written through', rc == 1 and list(ext2.iterdir()) == [], (rc, list(ext2.rglob('*'))))
# C3: the whole-record sidecar is retained in the store itself
C3 = project('c3'); S3 = tmp / 'c3-store'
journal(C3, 'mercury-dispatch', 'unregistered_meta=' + 'M' * 76000 + 'END-OF-META')
collect(C3, S3)
check('C3 the exact whole-record sidecar bytes are raw evidence in the store', any(b'END-OF-META' in b and b'"unregistered_meta"' in b for b in raw_objects(S3)), len(raw_objects(S3)))
shutil.rmtree(C3)
rc, v = verify(S3)
check('C3 after the project is gone, the store still verifies with that evidence', rc == 0 and any(b'END-OF-META' in b for b in raw_objects(S3)), v)
ev3 = [e for e in events(S3) if e['kind'] == 'mercury-dispatch']
check('C3 the event links to the retained sidecar evidence', len(ev3) == 1 and ev3[0]['links'].get('parent') in {e['event_id'] for e in events(S3)}, [e['links'] for e in ev3])
# C4: an unsupported or malformed journal record never blocks the records after it
C4 = project('c4'); S4 = tmp / 'c4-store'; (C4 / 'state/audit').mkdir(parents=True); os.chmod(C4 / 'state/audit', 0o700)
bad = [{'schema': 'mjournal-v1', 'kind': 'not-a-kind', 'labels': {}, 'ts': '2026-10-04T10:00:00.000Z'},
       {'schema': 'mjournal-v1', 'kind': 'queue', 'labels': {'queue_action': 'queued'}, 'ts': 'not a time', 'launch_id': 7},
       {'schema': 'mjournal-v1', 'kind': 'queue', 'labels': 'not an object'}]
(C4 / 'state/audit/journal.ndjson').write_text(''.join(json.dumps(b) + '\n' for b in bad)); os.chmod(C4 / 'state/audit/journal.ndjson', 0o600)
journal(C4, 'queue', 'queue_action=drained', content='the valid one')
rc, out, err = collect(C4, S4)
k4 = [(e['kind'], e['summary'] if e['kind'] == 'unclassified' else '') for e in of(S4, 'stream=state/audit/journal.ndjson')]
check('C4 malformed records are kept as unclassified with a reason, and the valid record after them is collected', rc == 0 and [k for k, d in k4] == ['unclassified', 'unclassified', 'unclassified', 'queue'] and [d.split(': ', 1)[1].split(' (')[0] for k, d in k4[:3]] == ['an unsupported journal kind', 'a malformed launch_id', 'labels that are not an object'], (rc, err, k4))
# C5: concurrent passes over one project never duplicate a line
C5 = project('c5'); S5 = tmp / 'c5-store'; (C5 / 'state/live/dispatch.log').write_text('2026-10-04T10:00:00\tline one\n2026-10-04T10:00:01\tline two\n')
def other(): collect(C5, S5)
hit, rc, err = paused(C5, S5, 'after-progress', other, args=['--budget', '35'])   # one line, not both
collect(C5, S5)
lines = [e['content']['inline'].split('\t')[-1] for e in of(S5, 'stream=state/live/dispatch.log')]
check('C5 a pass overlapping another never duplicates a line', hit and sorted(lines) == ['line one', 'line two'], (hit, rc, err, lines))
C5b = project('c5b'); (C5b / 'state/live/dispatch.log').write_text('2026-10-04T10:00:00\tother project\n')
hit, rc, err = paused(C5, S5, 'after-progress', lambda: collect(C5b, S5))
check('C5 another project is collected while one project\'s pass is running', hit and len(of(S5, 'stream=state/live/dispatch.log')) and [e['content']['inline'].split('\t')[-1] for e in events(S5) if e['source']['identity'] == 'home=%s|stream=state/live/dispatch.log' % C5b] == ['other project'], (hit, rc, err))
# C6: a same-size rewrite and a disappeared stream are reported
C6 = project('c6'); S6 = tmp / 'c6-store'; dl6 = C6 / 'state/live/dispatch.log'; dl6.write_text('2026-10-04T10:00:00\tAAAA\n')
collect(C6, S6); ino6 = dl6.stat().st_ino
with open(dl6, 'r+') as f: f.write('2026-10-04T10:00:00\tBBBB\n')
check('(setup) same size, same inode', dl6.stat().st_ino == ino6)
collect(C6, S6); collect(C6, S6)
d6 = of(S6, 'stream=state/live/dispatch.log')
check('C6 a same-size rewrite in place gives a gap and the new bytes in the next epoch', [e['kind'] for e in d6] == ['mercury-dispatch', 'gap', 'mercury-dispatch'] and d6[-1]['content']['inline'].endswith('BBBB') and d6[-1]['source']['generation'].endswith(':1'), [(e['kind'], e['source']['generation']) for e in d6])
dl6.unlink(); collect(C6, S6)
(C6 / 'state/audit/collector-state.json').unlink(); collect(C6, S6)
gone = [e for e in of(S6, 'stream=state/live/dispatch.log') if e['kind'] == 'gap' and e['labels']['gap_reason'] == 'disappeared']
check('C6 a stream that disappears is reported once, also after the collector state is lost', len(gone) == 1, [(e['kind'], e['labels']) for e in of(S6, 'stream=state/live/dispatch.log')])
dl6.write_text('2026-10-04T11:00:00\tback again\n'); collect(C6, S6)
d6 = of(S6, 'stream=state/live/dispatch.log')
check('C6 a stream that comes back is collected from its start, without a second gap', d6[-1]['content']['inline'].endswith('back again') and [e['labels']['gap_reason'] for e in d6 if e['kind'] == 'gap'] == ['unknown', 'disappeared'], [(e['kind'], e['labels']) for e in d6])
rc, v = verify(S6); check('C6 the store verifies', rc == 0, v)
# a coordinator started while audit is off marks its own start (it was not running at the disable)
L2 = project('late'); SL2 = tmp / 'store-late'; dl2b = L2 / 'state/live/dispatch.log'; dl2b.write_text('2026-10-04T10:00:00\tbefore\n')
collect(L2, SL2); aud(SL2, 'disable')
site(L2, 'audit_off_mark start', MERCURY_AUDIT_STORE=str(SL2), MERCURY_LAUNCH_ID='l-late')
aud(SL2, 'register', '--project', str(L2), '--pid', str(os.getpid()))
with open(dl2b, 'a') as f: f.write('2026-10-04T10:01:00\tduring, started while off\n')
aud(SL2, 'enable')
with open(dl2b, 'a') as f: f.write('2026-10-04T10:02:00\tafter\n')
collect(L2, SL2)
d = [e['content']['inline'].split('\t')[-1] for e in of(SL2, 'stream=state/live/dispatch.log') if e['kind'] != 'gap']
check('a coordinator started while off: its launch is skipped exactly from its own start mark to the enable', d == ['before', 'after'], d)
RG = project('reg'); SRG = tmp / 'store-reg'
p = site(RG, 'audit_register register; ls "$(audit_store_dir)/live"', MERCURY_AUDIT_STORE=str(SRG))
entries = [json.loads(f.read_text()) for f in (SRG / 'live').glob('*.json')] if (SRG / 'live').is_dir() else []
check('the coordinator registers itself (its project and pid) so switches can record its positions', len(entries) == 1 and entries[0]['collab'] == str(RG), (p.stdout, p.stderr, entries))
p = site(RG, 'audit_register unregister', MERCURY_AUDIT_STORE=str(SRG))
check('a coordinator that registered under another pid is not unregistered by this one', len(list((SRG / 'live').glob('*.json'))) == 1)
p = site(RG, 'audit_register register; audit_register unregister', MERCURY_AUDIT_STORE=str(SRG))
check('a coordinator unregisters itself at exit', list((SRG / 'live').glob('*.json')) == [], list((SRG / 'live').iterdir()))
rc, v = verify(SRG); check('the store with its live folder verifies', rc == 0, v)
# ==== phase 1c-ii-b: environment-off launches are skipped exactly; the A5 cut-over ====
E1 = project('envoff'); SE = tmp / 'store-envoff'; dle = E1 / 'state/live/dispatch.log'
dle.write_text('2026-10-04T10:00:00\tbefore the off launch\n'); collect(E1, SE)
site(E1, 'audit_off_mark start', MERCURY_AUDIT='0', MERCURY_AUDIT_STORE=str(SE), MERCURY_LAUNCH_ID='l-e1')
with open(dle, 'a') as f: f.write('2026-10-04T10:01:00\tduring the off launch\n')
site(E1, 'audit_off_mark stop', MERCURY_AUDIT='0', MERCURY_AUDIT_STORE=str(SE), MERCURY_LAUNCH_ID='l-e1')
with open(dle, 'a') as f: f.write('2026-10-04T10:02:00\tafter the off launch\n')
collect(E1, SE)
de = of(SE, 'stream=state/live/dispatch.log')
check('an environment-off launch: bytes before and after are collected, the bytes during it never are', [e['content']['inline'].split('\t')[-1] for e in de if e['kind'] != 'gap'] == ['before the off launch', 'after the off launch']
      and [e['labels']['gap_bytes'] for e in de if e['kind'] == 'gap'] == [len('2026-10-04T10:01:00\tduring the off launch\n')], [(e['kind'], e['labels']) for e in de])
E2 = project('envoff-nostop'); SE2 = tmp / 'store-envoff2'; dl2 = E2 / 'state/live/dispatch.log'
dl2.write_text('2026-10-04T10:00:00\tbefore\n'); collect(E2, SE2)
site(E2, 'audit_off_mark start', MERCURY_AUDIT='0', MERCURY_AUDIT_STORE=str(SE2), MERCURY_LAUNCH_ID='l-e2')
with open(dl2, 'a') as f: f.write('2026-10-04T10:01:00\tduring a launch that never wrote its stop\n')
collect(E2, SE2)
with open(dl2, 'a') as f: f.write('2026-10-04T10:05:00\tafter the first observation\n')
(E2 / 'state/audit/collector-state.json').unlink(); collect(E2, SE2); collect(E2, SE2)
d2 = [e['content']['inline'].split('\t')[-1] for e in of(SE2, 'stream=state/live/dispatch.log') if e['kind'] != 'gap']
check('an environment-off launch without a stop is closed at its first observation (kept in the store), not forever', d2 == ['before', 'after the first observation'], d2)
# A5: the legacy recorder is not registered while audit collects; m_emit goes to the journal, never the spool
fx = tmp / 'forensics-stub'; fx.write_text('#!/bin/sh\nexit 0\n'); os.chmod(fx, 0o700)
PRED = '[ "$MERCURY_FORENSICS" = "1" ] && [ -x "$FORENSICS_BIN" ] && [ ! -x "$AUDIT_BIN" ] && echo legacy || echo audit'
A5 = project('a5'); SA5 = tmp / 'store-a5'
p = site(A5, 'MERCURY_FORENSICS=1; FORENSICS_BIN=%s; %s' % (fx, PRED), MERCURY_AUDIT_STORE=str(SA5))
check('A5 with audit on, the legacy forensics entry is not registered', p.stdout.strip() == 'audit', p.stdout + p.stderr)
p = site(A5, 'MERCURY_FORENSICS=1; FORENSICS_BIN=%s; %s' % (fx, PRED), MERCURY_AUDIT_STORE=str(SA5), MERCURY_AUDIT='0')
check('A5 with MERCURY_AUDIT=0 and the audit module installed, the legacy entry stays off (off captures nothing)', p.stdout.strip() == 'audit', p.stdout)
p = site(A5, 'MERCURY_FORENSICS=1; FORENSICS_BIN=%s; AUDIT_BIN=/nonexistent; %s' % (fx, PRED), MERCURY_AUDIT_STORE=str(SA5))
check('A5 in an install without the audit module, the legacy entry runs as before', p.stdout.strip() == 'legacy', p.stdout)
ebin = tmp / 'emit-bin'; ebin.mkdir()
for f in ('mercury-emit.sh', 'mercury-audit-journal.sh', 'mercury-audit'): shutil.copy(src / 'bin' / f, ebin / f)
spool = tmp / 'spool'; (spool / 'events').mkdir(parents=True); (spool / 'events/old.ndjson').write_bytes(b'{"historical":1}\n')
before = {f.name: f.read_bytes() for f in (spool / 'events').iterdir()}
def emit(*args, **kw):
    return subprocess.run(['bash', '-c', 'set -euo pipefail; . "$1/mercury-emit.sh"; shift; m_emit "$@"; echo ok', '_', str(ebin), *args], capture_output=True, text=True,
                          env=env(**{'MERCURY_COLLAB': str(A5), 'MERCURY_TELEMETRY_DIR': str(spool), 'MERCURY_AUDIT_STORE': str(SA5), **kw}), timeout=60)
p = emit('doctor', 'summary', 'doctor.summary', 'success', 'pass=12', 'warn=0', 'fail=0')
p2 = emit('live', 'dispatch', 'live.dispatch', 'success', 'msg=already journaled by dispatch_log')
jr = [json.loads(l) for l in (A5 / 'state/audit/journal.ndjson').read_text().splitlines()]
check('A5 with audit on, m_emit writes the journal (a check record) and never the spool', p.stdout.strip() == 'ok' and [r['kind'] for r in jr] == ['check'] and jr[0]['labels']['suite'] == 'doctor' and jr[0]['labels']['result'] == 'pass'
      and {f.name: f.read_bytes() for f in (spool / 'events').iterdir()} == before, (p.stdout, p.stderr, jr, list((spool / 'events').iterdir())))
check('A5 dispatch events are not doubled (the dispatch site journals them)', p2.stdout.strip() == 'ok' and len(jr) == 1)
p = emit('doctor', 'summary', 'doctor.summary', 'success', 'pass=1', MERCURY_AUDIT='0')
check('A5 with MERCURY_AUDIT=0, m_emit writes nothing: not the spool, not the journal', list((spool / 'events').iterdir()) == [spool / 'events/old.ndjson'] and len((A5 / 'state/audit/journal.ndjson').read_text().splitlines()) == 1, list((spool / 'events').iterdir()))
lbin = tmp / 'legacy-bin'; lbin.mkdir(); shutil.copy(src / 'bin/mercury-emit.sh', lbin / 'mercury-emit.sh')
p = subprocess.run(['bash', '-c', 'set -euo pipefail; . "$1/mercury-emit.sh"; m_emit doctor summary doctor.summary success pass=1; echo ok', '_', str(lbin)], capture_output=True, text=True, env=env(MERCURY_COLLAB=str(A5), MERCURY_TELEMETRY_DIR=str(spool)), timeout=60)
check('A5 without the audit module installed, m_emit writes the legacy spool as before', p.stdout.strip() == 'ok' and len(list((spool / 'events').iterdir())) == 2, list((spool / 'events').iterdir()))
check('A5 the historical spool file is byte-identical', (spool / 'events/old.ndjson').read_bytes() == b'{"historical":1}\n')
[os.unlink(f) for f in (spool / 'events').iterdir() if f.name != 'old.ndjson']
p = emit('launcher', 'L01', 'launch.started', 'success', 'argv=--select 1', MERCURY_COLLAB='')
check('A5 with no bound project, m_emit writes nothing anywhere while audit is on', p.stdout.strip() == 'ok' and list((spool / 'events').iterdir()) == [spool / 'events/old.ndjson'] and len((A5 / 'state/audit/journal.ndjson').read_text().splitlines()) == 1)
bare = tmp / 'a5-bare'; bare.mkdir()
p = emit('doctor', 'summary', 'doctor.summary', 'success', 'pass=1', MERCURY_COLLAB=str(bare))
check('A5 m_emit never creates state in a folder without it (a checked export or fresh workspace stays clean)', p.stdout.strip() == 'ok' and list(bare.iterdir()) == [], list(bare.rglob('*')))
collect(A5, SA5)
ck = [e for e in events(SA5) if e['kind'] == 'check']
check('A5 the collector stores the check with its registry labels', len(ck) == 1 and ck[0]['labels'] == {'outcome': 'success', 'passed': 12, 'failed': 0, 'result': 'pass', 'suite': 'doctor'}, [e['labels'] for e in ck])
rc, v = verify(SA5); check('A5 the store verifies', rc == 0, v)
# ==== 1c-ii-a revision r2: codex C7, C2-R1, C4-R1, N1 ====
# C7: the store (and its exports) is excluded whatever root a walk starts from
S7 = tmp / 'c7-store'; subprocess.run(['perl', str(store_pl), 'init', str(S7)], check=True, env=env())
(S7 / 'exports/codex').mkdir(parents=True); (S7 / 'exports/codex/should-not-be-captured.md').write_text('SENTINEL-EXPORT\n')
C7 = project('c7')
for name, root in (('inside exports', S7 / 'exports'), ('the store root', S7)):
    rc, out, err = collect(C7, S7, MERCURY_INBOX_DIR=str(root))
    check('C7 an inbox root %s is never collected' % name, rc == 0 and not any(b'SENTINEL-EXPORT' in b for b in raw_objects(S7)), [e['source']['identity'] for e in events(S7)])
ext_inbox = tmp / 'c7-inbox'; (ext_inbox / 'codex').mkdir(parents=True); (ext_inbox / 'codex/w.md').write_text('external inbox wake\n')
collect(C7, S7, MERCURY_INBOX_DIR=str(ext_inbox))
check('C7 a normal external inbox root is still collected', any(e['source']['identity'].endswith('|inbox=codex/w.md') for e in events(S7)))
# C2-R1: an unsafe leaf is reported, distinct from a missing one, and capture resumes when it is safe again
C8 = project('c8'); S8 = tmp / 'c8-store'; (C8 / 'state/audit').mkdir(parents=True); os.chmod(C8 / 'state/audit', 0o700)
outside = tmp / 'c8-outside'; outside.write_text('{"x":1}\n'); (C8 / 'state/audit/journal.ndjson').symlink_to(outside)
collect(C8, S8); collect(C8, S8)
hu = [e['labels']['detail'] for e in events(S8) if e['kind'] == 'health' and e['labels']['state'] == 'unsafe']
check('C2-R1 a linked journal file is reported as unsafe health once, never read', len([d for d in hu if 'journal.ndjson' in d]) == 1 and not of(S8, 'stream=state/audit/journal.ndjson'), hu)
(C8 / 'state/audit/journal.ndjson').unlink(); os.mkfifo(C8 / 'state/audit/journal.ndjson', 0o600)
collect(C8, S8)
hu = [e['labels']['detail'] for e in events(S8) if e['kind'] == 'health' and e['labels']['state'] == 'unsafe']
check('C2-R1 a non-regular journal (a FIFO) is reported too, and the pass does not block', any('journal.ndjson' in d and 'regular' in d for d in hu), hu)
(C8 / 'state/audit/journal.ndjson').unlink(); dl8 = C8 / 'state/live/dispatch.log'; dl8.write_text('2026-10-04T10:00:00\tx\n'); collect(C8, S8); os.chmod(dl8, 0)
collect(C8, S8)
hu = [e['labels']['detail'] for e in events(S8) if e['kind'] == 'health' and e['labels']['state'] == 'unsafe']
check('C2-R1 an unreadable stream is reported as unsafe, not as disappeared', any('dispatch.log' in d for d in hu) and not any(e['kind'] == 'gap' and e['labels']['gap_reason'] == 'disappeared' for e in of(S8, 'stream=state/live/dispatch.log')), (hu, [e['labels'] for e in of(S8, 'stream=state/live/dispatch.log')]))
os.chmod(dl8, 0o600)
with open(dl8, 'a') as f: f.write('2026-10-04T10:01:00\ty\n')
collect(C8, S8)
check('C2-R1 once safe again, capture resumes where it was', [e['content']['inline'].split('\t')[-1] for e in of(S8, 'stream=state/live/dispatch.log') if e['kind'] != 'gap'] == ['x', 'y'])
# C4-R1: an impossible switch date never blocks the history after it
S9 = tmp / 'c9-store'; subprocess.run([str(audit_bin), 'disable'], env=env(MERCURY_AUDIT_STORE=str(S9)), check=True, capture_output=True)
subprocess.run([str(audit_bin), 'enable'], env=env(MERCURY_AUDIT_STORE=str(S9)), check=True, capture_output=True)
good = (S9 / 'switches.ndjson').read_text().splitlines()
bad9 = ['{"action":"disable","pid":1,"ts":"2026-99-99T99:99:99Z"}', '{"action":["disable"],"pid":1,"ts":"2026-10-04T10:00:00Z"}', '{"action":"enable","pid":{},"ts":{"a":1}}']
(S9 / 'switches.ndjson').write_text('\n'.join(bad9 + good) + '\n'); os.chmod(S9 / 'switches.ndjson', 0o600)
C9 = project('c9'); rc1, _, e1 = collect(C9, S9); rc2, _, e2 = collect(C9, S9)
sw9 = [e['kind'] for e in events(S9) if e['source']['identity'].endswith('|stream=switches.ndjson')]
check('C4-R1 impossible or non-scalar switch records are kept as unclassified, and the valid ones after them are collected', rc1 == 0 and rc2 == 0 and sw9 == ['unclassified'] * 3 + ['gap', 'gap'], (rc1, e1, sw9))
rc, v = verify(S9); check('C4-R1 the store verifies', rc == 0, v)
# N1: a malformed collector state is discarded, never an outage
C10 = project('c10'); S10 = tmp / 'c10-store'; (C10 / 'notes/claude-code/a.md').write_text('a\n'); collect(C10, S10)
st = json.loads((C10 / 'state/audit/collector-state.json').read_text()); st['snap'] = []; st['stream'] = 'x'; st['rr'] = 'many'; st['streak'] = -3
(C10 / 'state/audit/collector-state.json').write_text(json.dumps(st))
(C10 / 'notes/claude-code/a.md').write_text('changed\n'); rc, out, err = collect(C10, S10)
check('N1 a malformed collector state is discarded and the change is collected', rc == 0 and [content(S10, e) for e in of(S10, 'snapshot=notes/claude-code/a.md')][-1] == b'changed\n', (rc, err))
# ==== 1c-ii-b revision r2: the boundary contract (codex B1-B6) ====
def stored(store): return b''.join(raw_objects(store))
def fresh_proj(name, text='2026-10-04T10:00:00\tbefore\n'):
    c = project(name); st = tmp / ('store-' + name); (c / 'state/live/dispatch.log').write_text(text); collect(c, st); return c, st, c / 'state/live/dispatch.log'
# B1: a pass already running when audit is disabled never commits what follows the disable
c, st, dl = fresh_proj('b1')
with open(dl, 'a') as f: f.write('2026-10-04T10:01:00\tbacklog before the disable\n')
def disable_then_write():
    aud(st, 'disable')
    with open(dl, 'a') as f: f.write('2026-10-04T10:02:00\tOFF-IN-FLIGHT-SECRET\n')
hit, rc, err = paused(c, st, 'after-progress', disable_then_write)
check('B1 a pass that read the switch state before a disable cannot commit (the writer refuses)', hit and rc == 1 and b'OFF-IN-FLIGHT-SECRET' not in stored(st), (hit, rc, err))
aud(st, 'enable'); collect(c, st)
check('B1 after enable, the backlog from before the disable is collected and the in-flight off line never is', b'backlog before the disable' in stored(st) and b'OFF-IN-FLIGHT-SECRET' not in stored(st))
c, st, dl = fresh_proj('b1-rapid')
def rapid():
    aud(st, 'disable')
    with open(dl, 'a') as f: f.write('2026-10-04T10:02:00\tRAPID-OFF-SECRET\n')
    aud(st, 'enable')
hit, rc, err = paused(c, st, 'after-progress', rapid)
collect(c, st)
check('B1 a rapid disable and enable while a pass is running: the pass is refused and the off bytes never collected', hit and rc == 1 and b'RAPID-OFF-SECRET' not in stored(st), (hit, rc, err))
# B2: a log rewritten in place while off never leaks, whatever its new size; genuine backlog is kept
base = '2026-10-04T10:00:00\t' + 'p' * 75 + '\n'   # 96 bytes, collected
for name, newtext in (('shorter', 'OFF-SHORT\n'), ('equal', 'OFF-EQUAL-' + 'q' * 85 + '\n'), ('longer', 'OFF-LONGER-' + 'r' * 170 + '\n')):
    c, st, dl = fresh_proj('b2-' + name, base)
    aud(st, 'disable')
    with open(dl, 'r+') as f: f.truncate(0)
    with open(dl, 'a') as f: f.write(newtext)
    aud(st, 'enable')
    with open(dl, 'a') as f: f.write('2026-10-04T11:00:00\tafter enable\n')
    collect(c, st); allb = stored(st)
    check('B2 a %s rewrite while off is never collected; the line after enable is' % name, b'OFF-' not in allb and b'after enable' in allb, allb[-200:])
c, st, dl = fresh_proj('b2-replaced', base)
aud(st, 'disable'); dl.rename(dl.with_name('dispatch.log.old')); dl.write_text('OFF-REPLACED\n'); aud(st, 'enable')
with open(dl, 'a') as f: f.write('2026-10-04T11:00:00\tafter enable\n')
collect(c, st)
check('B2 a file replaced while off (another inode): the new file\'s off content is not collected', b'OFF-REPLACED' not in stored(st) and b'after enable' in stored(st))
c, st, dl = fresh_proj('b2-backlog', base)
with open(dl, 'a') as f: f.write('2026-10-04T10:00:30\tgenuine backlog\n')
aud(st, 'disable')
with open(dl, 'a') as f: f.write('OFF-APPENDED\n')
aud(st, 'enable'); collect(c, st)
check('B2 genuine backlog before the disable is collected; appended off bytes are not', b'genuine backlog' in stored(st) and b'OFF-APPENDED' not in stored(st))
# B3: a known project with no running coordinator, and changes before a late start mark
c, st, dl = fresh_proj('b3')   # collected once: known to the store, never registered as running
aud(st, 'disable')
with open(dl, 'a') as f: f.write('OFF-NO-COORDINATOR\n')
aud(st, 'enable')
with open(dl, 'a') as f: f.write('2026-10-04T11:00:00\ton again\n')
collect(c, st)
check('B3 a known project without a running coordinator: its off bytes are never collected', b'OFF-NO-COORDINATOR' not in stored(st) and b'on again' in stored(st))
c, st, dl = fresh_proj('b3-late')
aud(st, 'disable')
with open(dl, 'a') as f: f.write('OFF-BEFORE-LATE-START\n')
site(c, 'audit_off_mark start', MERCURY_AUDIT_STORE=str(st), MERCURY_LAUNCH_ID='l-b3')
with open(dl, 'a') as f: f.write('OFF-AFTER-LATE-START\n')
aud(st, 'enable'); collect(c, st)
check('B3 changes before and after a late coordinator start while off are both skipped', b'OFF-BEFORE-LATE-START' not in stored(st) and b'OFF-AFTER-LATE-START' not in stored(st))
# B4: an excluded snapshot version stays excluded across metadata changes and state loss
c, st, dl = fresh_proj('b4'); note = c / 'notes/claude-code/off.md'
aud(st, 'disable'); note.write_text('OFF-SNAPSHOT-UNCHANGED-CONTENT\n'); aud(st, 'enable'); collect(c, st)
time.sleep(0.12); os.chmod(note, 0o600); collect(c, st)
(c / 'state/audit/collector-state.json').unlink(); collect(c, st)
check('B4 a version produced while off stays excluded after a metadata change and state loss', b'OFF-SNAPSHOT-UNCHANGED-CONTENT' not in stored(st), [e['kind'] for e in of(st, 'snapshot=notes/claude-code/off.md')])
note.write_text('a later legitimate version\n'); collect(c, st)
check('B4 a later version with new content is collected', b'a later legitimate version' in stored(st))
# B5: recovering an off launch without a stop closes it for streams and files alike
c, st, dl = fresh_proj('b5')
site(c, 'audit_off_mark start', MERCURY_AUDIT_STORE=str(st), MERCURY_AUDIT='0', MERCURY_LAUNCH_ID='l-b5')
with open(dl, 'a') as f: f.write('OFF-CRASHED-LAUNCH\n')
collect(c, st)   # closes the unended interval at first observation
(c / 'notes/claude-code/after.md').write_text('a note after recovery\n')
with open(dl, 'a') as f: f.write('2026-10-04T12:00:00\tline after recovery\n')
collect(c, st); collect(c, st)
check('B5 after recovering an unended off launch, later notes and lines are collected, the off bytes never', b'a note after recovery' in stored(st) and b'line after recovery' in stored(st) and b'OFF-CRASHED-LAUNCH' not in stored(st))
# B6: a torn switch record is damaged evidence, never a boundary
c, st, dl = fresh_proj('b6')
aud(st, 'disable'); aud(st, 'enable')   # one complete pair
with open(st / 'switches.ndjson', 'a') as f: f.write('{"action":"disable","pid":1,"projects":{},"ts":"2026-10-04T13:00:00.000Z"}')   # no final newline
with open(dl, 'a') as f: f.write('2026-10-04T13:00:01\tON-AFTER-TORN-DISABLE\n')
collect(c, st)
check('B6 a switch record without its final newline is not applied: the next line is collected, no false gap', b'ON-AFTER-TORN-DISABLE' in stored(st)
      and not [e for e in of(st, 'stream=state/live/dispatch.log') if e['kind'] == 'gap' and e['labels']['gap_reason'] == 'audit-off'], [e['labels'] for e in of(st, 'stream=state/live/dispatch.log')])
print(str(passed) + ' passed, 0 failed')
shutil.rmtree(tmp, ignore_errors=True)
