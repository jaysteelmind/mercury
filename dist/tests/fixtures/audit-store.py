# 2026-10-02 — protocol_version: 1
# Audit store phase 1b: the writer (packaging/audit/store.pl). Private store creation and refusal of unsafe
# stores; commit order with raw evidence, blobs, cursors; idempotency and replay without duplicates; crash
# recovery at each commit and seal step; concurrent committers; day rollover and sealing; verification of
# events, evidence and inventory, including its documented limit.
import base64, gzip, hashlib, json, os, shutil, stat, subprocess, sys, tempfile, threading
from pathlib import Path

src = Path(sys.argv[1]); store_pl = src / 'packaging/audit/store.pl'; audit_pl = src / 'packaging/audit/audit.pl'
passed = 0
def check(name, ok, detail=''):
    global passed
    if not ok: raise AssertionError(name + ': ' + str(detail)[:1500])
    passed += 1; print('PASS ' + name)

tmp = Path(tempfile.mkdtemp(prefix='mercury-audit-store-')); os.chmod(tmp, 0o700)
def run(*args, stdin=None, env=None):
    e = {k: v for k, v in os.environ.items() if not k.startswith('MERCURY_')}; e.update(env or {})
    p = subprocess.run(['perl', str(store_pl), *map(str, args)], input=stdin, capture_output=True, env=e)
    return p.returncode, p.stdout.decode(errors='replace'), p.stderr.decode(errors='replace')
def sha(b): return hashlib.sha256(b).hexdigest()
DAY1 = '2026-10-02T10:00:00.000Z'; DAY2 = '2026-10-03T00:00:05.000Z'
def capture(identity, start, data, events, gen='9:9:0', kind='dispatch-log', coverage='append-stream'):
    return json.dumps({'source': {'kind': kind, 'identity': identity, 'generation': gen, 'coverage': coverage, 'format': None, 'parser_version': '1b-test'},
                       'range': [start, start + len(data)], 'raw_b64': base64.b64encode(data).decode(), 'events': events, 'cursor': start + len(data)})
def ev(disc, text, kind='mercury-dispatch', actor='mercury', labels=None, ts=None):
    return {'discriminator': disc, 'ts': ts, 'home': '/h', 'project_id': 'p', 'task_id': None, 'launch_id': None, 'session_id': None,
            'actor': actor, 'role': None, 'kind': kind, 'labels': labels or {}, 'summary': text[:60], 'text': text, 'links': {}, 'flags': []}
def commit(store, lines, env=None):
    return run('commit', store, '-', stdin=('\n'.join(lines) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY1, **(env or {})})
def events_of(store):
    out = []
    for f in sorted((store / 'events').rglob('*.ndjson*')):
        data = gzip.decompress(f.read_bytes()) if f.suffix == '.gz' else f.read_bytes()
        out += [json.loads(l) for l in data.decode().splitlines() if l]
    return out
def mode(p): return stat.S_IMODE(os.lstat(p).st_mode)
def all_private(root):
    bad = []
    for d, ds, fs in os.walk(root):
        if mode(d) != 0o700: bad.append(d)
        bad += [os.path.join(d, f) for f in fs if mode(os.path.join(d, f)) != 0o600]
    return bad

# ---- init and store safety ----
S = tmp / 'store'
rc, out, err = run('init', S); check('init creates a store', rc == 0 and (S / 'inventory.json').is_file(), err)
inv = json.loads((S / 'inventory.json').read_text())
check('the inventory has a store id and no days yet', len(inv.get('store_id', '')) >= 16 and inv.get('days') == {} and inv.get('last_seq') == 0, inv)
check('a new store is private (0700 dirs, 0600 files)', not all_private(S), all_private(S))
rc, out, err = run('init', S); check('init on an existing safe store is a no-op', rc == 0 and json.loads((S / 'inventory.json').read_text())['store_id'] == inv['store_id'], err)
u = tmp / 'unsafe'; run('init', u); os.chmod(u, 0o755)
rc, out, err = commit(u, [capture('i', 0, b'x', [ev('record', 'x')])])
check('an existing store readable by others is refused and not repaired', rc != 0 and 'unsafe' in err and mode(u) == 0o755, (rc, err))
real = tmp / 'real'; run('init', real); link = tmp / 'linked'; link.symlink_to(real)
rc, out, err = commit(link, [capture('i', 0, b'x', [ev('record', 'x')])]); check('a symlinked store root is refused', rc != 0 and 'unsafe' in err, err)
s2 = tmp / 's2'; run('init', s2); shutil.rmtree(s2 / 'events', ignore_errors=True); (tmp / 'elsewhere').mkdir(mode=0o700); (s2 / 'events').symlink_to(tmp / 'elsewhere')
rc, out, err = commit(s2, [capture('i', 0, b'x', [ev('record', 'x')])]); check('a symlinked folder inside the store is refused', rc != 0 and 'unsafe' in err and not list((tmp / 'elsewhere').iterdir()), err)

# ---- commit ----
ID = 'home=/h|stream=state/live/dispatch.log'
big = ('é' * 3000).encode()   # 6000 bytes: beyond the 4096 inline limit, with a 2-byte character on the cut
rc, out, err = commit(S, [capture(ID, 0, b'line one\n', [ev('record', 'line one')]),
                          capture(ID, 9, big, [ev('record', big.decode())])])
check('a commit succeeds', rc == 0, err)
evs = events_of(S); check('two events committed with seq 1 and 2', [e['seq'] for e in evs] == [1, 2], [e['seq'] for e in evs])
day = sorted((S / 'events').rglob('*.ndjson'))[0]
p = subprocess.run(['perl', str(audit_pl), 'validate', str(day)], capture_output=True, text=True); check('committed events validate against the contract', p.returncode == 0, p.stderr)
p = subprocess.run(['perl', str(audit_pl), 'verify-chain', inv['store_id'], '2026-10-02', str(day)], capture_output=True, text=True); check('the day chain verifies', p.returncode == 0, p.stderr)
e2 = evs[1]
check('large content is cut on a UTF-8 boundary and its full text is a blob', e2['content']['complete_inline'] is False and len(e2['content']['inline'].encode()) <= 4096 and e2['content']['bytes'] == len(big) and e2['content']['blob'], e2['content'])
bp = S / 'blobs/sha256' / e2['content']['blob'][7:9] / (e2['content']['blob'][7:] + '.gz')
check('the blob holds the full content', bp.is_file() and gzip.decompress(bp.read_bytes()) == big)
rp = S / 'raw/sha256' / e2['source']['digest'][7:9] / (e2['source']['digest'][7:] + '.gz')
check('the raw source range is kept verbatim at its digest', rp.is_file() and gzip.decompress(rp.read_bytes()) == big and e2['source']['range'] == [9, 9 + len(big)])
cur = list((S / 'cursors').iterdir()); check('the cursor for the source is recorded', len(cur) == 1 and json.loads(cur[0].read_text())['offset'] == 9 + len(big), [c.read_text() for c in cur])
check('everything in the store stays private after commits', not all_private(S), all_private(S))
rc, out, err = run('verify', S); check('verify passes on the committed store', rc == 0, (out, err))

# ---- idempotency ----
rc, out, err = commit(S, [capture(ID, 0, b'line one\n', [ev('record', 'line one')])])
check('committing the same occurrence again adds nothing', rc == 0 and len(events_of(S)) == 2, len(events_of(S)))
for c in (S / 'cursors').iterdir(): c.unlink()
rc, out, err = commit(S, [capture(ID, 0, b'line one\n', [ev('record', 'line one')]), capture(ID, 9, big, [ev('record', big.decode())])])
check('a replay after the cursor was lost adds no duplicates', rc == 0 and len(events_of(S)) == 2, len(events_of(S)))
check('the replay restores the cursor', json.loads(next((S / 'cursors').iterdir()).read_text())['offset'] == 9 + len(big))
for c in (S / 'cursors').iterdir(): c.unlink()
rc, out, err = commit(S, [capture('home=/h|stream=other', 0, b'o', [ev('record', 'other source')])])
cp = [json.loads(c.read_text()) for c in (S / 'cursors').iterdir()]
check('a lost cursor is reconciled from the committed events even when another source commits', any(c['identity'] == ID and c['offset'] == 9 + len(big) for c in cp), cp)
n = len(events_of(S))
rc, out, err = commit(S, [capture(ID, 9 + len(big), b'line one\n', [ev('record', 'line one')])])
check('identical text at another range is a separate event', len(events_of(S)) == n + 1)
rc, out, err = commit(S, [capture('home=/h|claude-session=abc', 0, b'{"multi":1}\n', [ev('part=0', 'hello', kind='agent-message', actor='claude-code'), ev('part=1', 'thinking', kind='agent-reasoning', actor='claude-code', labels={'reasoning_exposure': 'plain'})], kind='claude-jsonl')])
check('a multi-part record yields one event per part', rc == 0 and len(events_of(S)) == n + 3, err)

# ---- crash at each step, then recovery ----
for fault in ('after-raw', 'after-events', 'mid-line'):
    c = tmp / ('crash-' + fault); run('init', c)
    lines = [capture(ID, 0, b'a\n', [ev('record', 'a')]), capture(ID, 2, b'b\n', [ev('record', 'b')])]
    rc, out, err = commit(c, lines, env={'MERCURY_AUDIT_FAULT': fault}); check('fault %s interrupts the commit' % fault, rc != 0, (rc, err))
    rc, out, err = commit(c, lines)
    es = events_of(c); ids = [e['event_id'] for e in es]
    check('after a crash (%s) the next commit recovers with no duplicates' % fault, rc == 0 and len(ids) == len(set(ids)) and {e['content']['inline'] for e in es if e['kind'] == 'mercury-dispatch'} == {'a', 'b'}, (rc, err, [e['kind'] for e in es]))
    rc, out, err = run('verify', c); check('after a crash (%s) the store verifies' % fault, rc == 0, (out, err))
    if fault == 'mid-line': check('a cut partial line is recorded as a health event', any(e['kind'] == 'health' for e in es), [e['kind'] for e in es])

# ---- concurrency ----
cc = tmp / 'conc'; run('init', cc)
conc_results = {}
def worker(tag):
    conc_results[tag] = commit(cc, [capture('home=/h|stream=' + tag, i * 2, b'%02d' % i, [ev('record', '%s-%d' % (tag, i))]) for i in range(100)])
ts_ = [threading.Thread(target=worker, args=(t,)) for t in ('a', 'b')]
[t.start() for t in ts_]; [t.join() for t in ts_]
es = events_of(cc); seqs = [e['seq'] for e in es]
check('both concurrent committers succeed', all(r[0] == 0 for r in conc_results.values()) and len(conc_results) == 2, conc_results)
check('two concurrent committers lose nothing and keep seq strictly increasing', len(es) == 200 and seqs == sorted(seqs) and len(set(seqs)) == 200, (len(es), seqs[:5]))
rc, out, err = run('verify', cc); check('the concurrently written store verifies', rc == 0, (out, err))

# ---- day rollover and sealing ----
rc, out, err = run('commit', S, '-', stdin=(capture(ID, 50000, b'next day\n', [ev('record', 'next day', ts='2026-10-01T23:00:00.000Z')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2})
inv = json.loads((S / 'inventory.json').read_text())
check('a new ingestion day seals the previous day', rc == 0 and inv['days']['2026-10-02']['state'] == 'sealed' and (S / 'events/2026/10/2026-10-02.ndjson.gz').is_file() and not (S / 'events/2026/10/2026-10-02.ndjson').exists(), (err, inv['days']))
check('the sealed day records its count and terminal hash', inv['days']['2026-10-02']['count'] == n + 3 and len(inv['days']['2026-10-02']['terminal']) == 64)
last = events_of(S)[-1]
check('a late source time keeps the ingestion day', last['ingested'].startswith('2026-10-03') and last['ts'] == '2026-10-01T23:00:00.000Z' and (S / 'events/2026/10/2026-10-03.ndjson').is_file())
check('seq continues across days', last['seq'] == n + 4, last['seq'])
rc, out, err = run('verify', S); check('verify passes across a sealed and an open day', rc == 0, (out, err))
sc = tmp / 'sealcrash'; run('init', sc); commit(sc, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
rc, out, err = run('commit', sc, '-', stdin=(capture(ID, 2, b'b\n', [ev('record', 'b')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2, 'MERCURY_AUDIT_FAULT': 'after-seal-gz'})
check('a crash while sealing interrupts the commit', rc != 0)
rc, out, err = run('commit', sc, '-', stdin=(capture(ID, 2, b'b\n', [ev('record', 'b')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2})
check('an interrupted seal is completed on the next commit', rc == 0 and json.loads((sc / 'inventory.json').read_text())['days']['2026-10-02']['state'] == 'sealed' and not (sc / 'events/2026/10/2026-10-02.ndjson').exists(), err)
rc, out, err = run('verify', sc); check('the store verifies after the completed seal', rc == 0, (out, err))
si = tmp / 'sealinv'; run('init', si); commit(si, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
rc, out, err = run('commit', si, '-', stdin=(capture(ID, 2, b'b\n', [ev('record', 'b')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2, 'MERCURY_AUDIT_FAULT': 'after-seal-inventory'})
check('a crash after the seal is recorded but before the plain file is removed interrupts the commit', rc != 0 and (si / 'events/2026/10/2026-10-02.ndjson').exists())
rc, out, err = run('commit', si, '-', stdin=(capture(ID, 4, b'c\n', [ev('record', 'c')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2})
check('the next commit removes the leftover plain file of the sealed day', rc == 0 and not (si / 'events/2026/10/2026-10-02.ndjson').exists(), err)
rc, out, err = run('verify', si); check('the store verifies after that recovery', rc == 0, (out, err))

# ---- clock rollback and replay across midnight ----
rb = tmp / 'rollback'; run('init', rb)
commit(rb, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
run('commit', rb, '-', stdin=(capture(ID, 2, b'b\n', [ev('record', 'b')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2})
rc, out, err = run('commit', rb, '-', stdin=(capture(ID, 4, b'c\n', [ev('record', 'c')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': '2026-10-01T12:00:00.000Z'})
inv = json.loads((rb / 'inventory.json').read_text())
check('a clock set back to before a sealed day never reopens it: the event joins the latest day', rc == 0 and '2026-10-01' not in inv['days'] and inv['days']['2026-10-02']['state'] == 'sealed' and inv['days'].get('2026-10-03', {}).get('state') == 'open' and events_of(rb)[-1]['content']['inline'] == 'c', (err, inv['days']))
rc, out, err = run('verify', rb); check('the store verifies after a clock rollback', rc == 0, (out, err))
mn = tmp / 'midnight'; run('init', mn)
rc, out, err = commit(mn, [capture(ID, 0, b'late\n', [ev('record', 'late')])], env={'MERCURY_AUDIT_FAULT': 'after-events'})
rc, out, err = run('commit', mn, '-', stdin=(capture(ID, 0, b'late\n', [ev('record', 'late')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2})
check('a capture committed before midnight with its cursor unadvanced is not committed again the next day', rc == 0 and [e['content']['inline'] for e in events_of(mn) if e['kind'] != 'health'] == ['late'], [(e['kind'], e['content']['inline']) for e in events_of(mn)])

# ---- gap events ----
rc, out, err = commit(S, [json.dumps({'source': {'kind': 'panes-log', 'identity': 'home=/h|stream=state/live/panes.log', 'generation': '9:10:1', 'coverage': 'append-stream', 'format': None, 'parser_version': '1b-test'},
                                       'range': [0, 0], 'raw_b64': '', 'events': [ev('gap', 'panes.log was truncated', kind='gap', labels={'gap_reason': 'truncated', 'gap_bytes': None, 'detail': 'size went from 900 to 10'})], 'cursor': 0})],
                       env={'MERCURY_AUDIT_NOW': DAY2})
check('a gap event commits and validates', rc == 0 and events_of(S)[-1]['kind'] == 'gap' and events_of(S)[-1]['labels']['gap_bytes'] is None, err)

# The launch path must recover malformed ID buckets from verified history only.
repair = tmp / 'repair'
shutil.copytree(rb, repair)
rc, boundary, err = run('ensure-vocabulary-boundary', repair)
check('repair baseline has a boundary', rc == 0 and boundary.strip(), err)
def files(d):
    return {p.relative_to(d):p.read_bytes() for p in d.rglob('*') if p.is_file()}
clean = files(repair)
buckets = sorted((repair/'ids').glob('*.idx'))
check('fixture spans multiple ID buckets', len(buckets) >= 3)
for bucket in buckets[:2]:
    bucket.write_bytes(b'\0'*65 + bucket.read_bytes()[65:])
broken = files(repair)
rc, out, err = run('verify', repair)
check('verify reports malformed buckets and missing events without writing', rc != 0 and 'is malformed' in err
      and 'missing committed event' in err and files(repair) == broken, err)
for label in ('raw', 'archive', 'source', 'link', 'foreign'):
    d = tmp / ('unsafe-' + label)
    shutil.copytree(repair, d)
    if label == 'raw': next((d/'raw').rglob('*.gz')).unlink()
    if label == 'archive': next((d/'events').rglob('*.gz')).unlink()
    if label == 'source': next((d/'sources').glob('*.idx')).write_bytes(b'x'*86)
    if label == 'link':
        target = d / buckets[0].relative_to(repair)
        target.unlink(); target.symlink_to(buckets[0])
    if label == 'foreign':
        with (d / buckets[1].relative_to(repair)).open('ab') as f: f.write(b'a'*64+b'\n')
    initial = files(d)
    rc, out, err = run('ensure-vocabulary-boundary', d)
    check('no ID repair on incompatible '+label, rc != 0 and files(d) == initial, err)
rc, out, err = run('ensure-vocabulary-boundary', repair)
check('launch repairs malformed ID buckets and reuses original boundary', rc == 0 and out == boundary, err)
fixed = files(repair)
check('preserve both damaged originals', all(any(p.name.startswith('ids-'+b.name) and data == broken[b.relative_to(repair)]
      for p,data in fixed.items() if p.parts[0]=='recovered') for b in buckets[:2]))
check('only affected ID files replaced', all(fixed[k] == data for k,data in clean.items() if repair/k not in buckets[:2]))
check('repaired history verifies', run('verify', repair)[0] == 0)
check('repeated launch makes no changes', run('ensure-vocabulary-boundary', repair)[:2] == (0, boundary) and files(repair) == fixed)

# Simulate an interrupted day with both index damage and verified evidence loss.
if sys.platform.startswith('linux'):
    h = tmp/'account'
    parent = h/'.local/share/mercury'
    parent.mkdir(parents=True, mode=0o700)
    active = parent/'audit'
    shutil.copytree(repair, active)
    (active/'DISABLED').write_bytes(b'')
    (active/'DISABLED').chmod(0o600)
    (active/'switches.ndjson').write_bytes(b'{"action":"disable","ts":"2026-10-03T00:00:00.000Z","pid":123}\n')
    (active/'switches.ndjson').chmod(0o600)
    for bucket in buckets[:2]:
        (active/bucket.relative_to(repair)).write_bytes(b'\0'*65)
    for f in (active/'raw').rglob('*.gz'):
        if gzip.decompress(f.read_bytes()): f.unlink()
    with sorted((active/'events').rglob('*.ndjson'))[-1].open('ab') as f:
        f.write(b'{"truncated":7e2e')
    live = active/'live'
    live.mkdir(mode=0o700,exist_ok=True)
    reg = live/'1111111111111111.json'
    reg.write_text(json.dumps(dict(pid=os.getpid())))
    reg.chmod(0o600)
    check('live collector blocks exchange',run('update-id-index',active,env={'HOME':str(h)})[0]!=0 and reg.exists())
    reg.unlink()
    old = files(active)
    env = {'HOME': str(h)}
    rc, out, err = run('verify', active, env=env)
    check('mixed loss is visible and verify never rotates', rc != 0 and 'raw evidence missing' in err
          and 'is malformed' in err and 'beyond the last completion record' in err and files(active)==old,err)
    import fcntl
    with (active/'.lock').open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        check('busy account is untouched', run('update-id-index', active, env=env)[0] != 0 and files(active)==old)
    parent.chmod(0o777)
    check('unsafe parent refuses exchange',run('update-id-index',active,env=env)[0]!=0 and files(active)==old)
    parent.chmod(0o700)
    rc, out, err = run('update-id-index', active, env=dict(env, MERCURY_AUDIT_FAULT='before-exchange'))
    check('interrupted preparation never unpublishes history', rc == 9 and files(active)==old)
    rc, out, err = run('update-id-index', active, env=env)
    check('confirmed loss starts a new account history', rc==0 and 'gap' in out.lower() and run('verify',active)[0]==0,(out,err))
    archive = parent / (active/'previous-store').read_text().strip()
    status = subprocess.run([str(src/'bin/mercury-audit'),'status'],env=dict(env, PATH='/usr/bin:/bin'),capture_output=True,text=True)
    check('audit status names the gap and preserved folder', 'audit gap' in status.stdout.lower() and archive.parent.name in status.stdout,status.stdout+status.stderr)
    check('old store preserved byte for byte', files(archive)==old and mode(archive)==0o700)
    check('audit off survives recovery', (active/'DISABLED').exists() and (active/'switches.ndjson').read_bytes()==old[Path('switches.ndjson')])
    check('new history records a visible gap', [e['kind'] for e in events_of(active)]==['gap'])
    rc, out, err = run('ensure-vocabulary-boundary', active, env=env)
    check('new boundary verifies and no second rotation', rc==0 and out!=boundary and
          run('update-id-index',active,env=env)[0]==0 and run('verify',active)[0]==0 and
          [e['kind'] for e in events_of(active)]==['gap','vocabulary'] and files(archive)==old,err)
    shutil.rmtree(active)
    shutil.copytree(archive, active)
    rc, out, err = run('ensure-vocabulary-boundary',active,env=env)
    check('launch retries recovery after deferred update', rc==0 and run('verify',active)[0]==0
          and [e['kind'] for e in events_of(active)]==['gap','vocabulary'],err)

# ---- verify detects damage ----
def damaged(name, mutate, store_src=S):
    d = tmp / ('dmg-' + name.replace(' ', '-')); shutil.copytree(store_src, d, symlinks=True); mutate(d)
    rc, out, err = run('verify', d); check('verify fails on ' + name, rc != 0 and err.strip(), (rc, out, err))
open_day = lambda d: d / 'events/2026/10/2026-10-03.ndjson'
def edit(d):
    f = open_day(d); ls = f.read_text().splitlines(); e = json.loads(ls[0]); e['summary'] = 'edited'; ls[0] = json.dumps(e, separators=(',', ':'), sort_keys=True, ensure_ascii=False); f.write_text('\n'.join(ls) + '\n')
damaged('an edited event', edit)
def drop_raw_of(digest):
    return lambda d: (d / 'raw/sha256' / digest[7:9] / (digest[7:] + '.gz')).unlink()
damaged('a missing raw object', drop_raw_of(e2['source']['digest']))
damaged('a missing empty raw object (a gap event\'s evidence)', drop_raw_of('sha256:' + sha(b'')))
def corrupt_blob(d):
    x = next((d / 'blobs').rglob('*.gz')); x.write_bytes(gzip.compress(b'not the content'))
damaged('a blob with the wrong content', corrupt_blob)
damaged('a corrupt sealed gzip', lambda d: (d / 'events/2026/10/2026-10-02.ndjson.gz').write_bytes(b'\x1f\x8b broken'))
damaged('a removed day', lambda d: (d / 'events/2026/10/2026-10-02.ndjson.gz').unlink())
def inv_mismatch(d):
    i = json.loads((d / 'inventory.json').read_text()); i['days']['2026-10-02']['count'] += 1; (d / 'inventory.json').write_text(json.dumps(i))
damaged('an inventory that disagrees with a sealed day', inv_mismatch)
def tail_cut(d):
    f = open_day(d); ls = f.read_text().splitlines(); f.write_text('\n'.join(ls[:-1]) + '\n')
    i = json.loads((d / 'inventory.json').read_text()); (d / 'inventory.json').write_text(json.dumps(i))
damaged('an event removed from the middle of a day', lambda d: (lambda f: f.write_text('\n'.join([l for k, l in enumerate(f.read_text().splitlines()) if k != 0]) + '\n'))(open_day(d)))
# The documented limit: rewriting everything consistently (events, completion record, id and source index)
# still verifies (self-consistency, not authenticity).
lim = tmp / 'limit'; shutil.copytree(S, lim, symlinks=True)
f = open_day(lim); ls = f.read_text().splitlines(); gone = json.loads(ls[-1]); f.write_text('\n'.join(ls[:-1]) + '\n')
cl = lim / 'commits/2026/10/2026-10-03.log'; cls = cl.read_text().splitlines(); cl.write_text('\n'.join(cls[:-1]) + '\n')
bucket = lim / 'ids' / (gone['event_id'][:2] + '.idx'); bucket.write_text(''.join(l + '\n' for l in bucket.read_text().splitlines() if l != gone['event_id']))
inv2 = json.loads((lim / 'inventory.json').read_text()); (lim / 'inventory.json').write_text(json.dumps(inv2))
grec = json.loads(cls[-1])   # and the source index entry, if that capture was its source's first record
if grec['identity'] is not None:
    sk = sha(grec['identity'].encode()); sb = lim / 'sources' / (sk[:2] + '.idx')
    sb.write_text(''.join(l + '\n' for l in sb.read_text().splitlines() if l != '%s %020d' % (sk, grec['n'])))
for c in (lim / 'cursors').iterdir(): c.unlink()
rc, out, err = run('verify', lim)
check('documented limit: a consistent removal of the last capture (event, commit record, index) still verifies', rc == 0, (out, err))

# ==== writer revision r1: codex AS1-AS11 ====
def fresh(name): d = tmp / name; run('init', d); return d
def cursor_of(store, ident):
    for c in (store / 'cursors').iterdir():
        j = json.loads(c.read_text())
        if j['identity'] == ident: return j
    return None
# AS1: a partial capture never advances the cursor past events that were not all written
for fault in ('mid-line', 'after-events'):
    a1 = fresh('as1-' + fault)
    parts = [ev('part=0', 'zero'), ev('part=1', 'x' * 9000), ev('part=2', 'two')]
    rc, out, err = commit(a1, [capture(ID, 0, b'x' * 25, parts)], env={'MERCURY_AUDIT_FAULT': fault})
    check('AS1 fault %s interrupts a multi-part capture' % fault, rc != 0)
    rc, out, err = commit(a1, [])
    c = cursor_of(a1, ID)
    check('AS1 after %s the cursor does not cover the incomplete capture' % fault, rc == 0 and (c is None or c['offset'] == 0), (err, c))
    check('AS1 after %s the uncommitted bytes are kept aside, not discarded' % fault, any((a1 / 'recovered').iterdir()) if (a1 / 'recovered').exists() else False)
    rc, out, err = commit(a1, [capture(ID, 0, b'x' * 25, parts)])
    got = sorted(e['source']['discriminator'] for e in events_of(a1) if e['kind'] != 'health')
    check('AS1 after %s the replayed capture commits every part exactly once' % fault, rc == 0 and got == ['part=0', 'part=1', 'part=2'], got)
    rc, out, err = run('verify', a1); check('AS1 after %s the store verifies' % fault, rc == 0, (out, err))
a1c = fresh('as1-cursor')
bad = json.loads(capture(ID, 0, b'12345678', [ev('record', 'x')])); bad['cursor'] = 999
rc, out, err = commit(a1c, [json.dumps(bad)]); check('AS1 a cursor outside the captured range is rejected', rc != 0 and cursor_of(a1c, ID) is None, (rc, err))
# AS2: a replay older than two days is still a duplicate
a2 = fresh('as2')
for k, (now, start, data) in enumerate((('2026-10-02T10:00:00.000Z', 0, b'A'), ('2026-10-03T10:00:00.000Z', 1, b'B'), ('2026-10-04T10:00:00.000Z', 2, b'C'))):
    run('commit', a2, '-', stdin=(capture(ID, start, data, [ev('record', data.decode())]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': now})
for c in (a2 / 'cursors').iterdir(): c.unlink()
rc, out, err = run('commit', a2, '-', stdin=(capture(ID, 0, b'A', [ev('record', 'A')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': '2026-10-04T11:00:00.000Z'})
ids = [e['event_id'] for e in events_of(a2)]
check('AS2 a replay of a capture from two days earlier adds no duplicate', rc == 0 and len(ids) == len(set(ids)) == 3, (err, len(ids), len(set(ids))))
rc, out, err = run('verify', a2); check('AS2 the store verifies before tampering', rc == 0, err)
# A crash after the completion record but before the id index: recovery re-indexes, and a replay adds nothing.
ac = fresh('after-commit')
rc, out, err = commit(ac, [capture(ID, 0, b'q', [ev('record', 'q')])], env={'MERCURY_AUDIT_FAULT': 'after-commit'})
check('a crash after the completion record interrupts the commit', rc != 0)
for c in (ac / 'cursors').iterdir(): c.unlink()
rc, out, err = commit(ac, [capture(ID, 0, b'q', [ev('record', 'q')])])
check('after that crash the capture is committed exactly once and indexed', rc == 0 and [e['content']['inline'] for e in events_of(ac)] == ['q'], (err, [e['kind'] for e in events_of(ac)]))
rc, out, err = run('verify', ac); check('after that crash the store verifies (index matches the events)', rc == 0, (out, err))
# AS2 also needs verify to catch a duplicate that bypassed the writer
d2 = fresh('dup-verify'); commit(d2, [capture(ID, 0, b'a', [ev('record', 'a')])])
f = d2 / 'events/2026/10/2026-10-02.ndjson'; line = f.read_text().splitlines()[0]; e = json.loads(line)
e2_ = dict(e); e2_['seq'] = e['seq'] + 1; e2_['prev'] = e['hash']; e2_.pop('hash')
e2_['hash'] = hashlib.sha256((e2_['prev'] + '\n' + json.dumps(e2_, ensure_ascii=False, sort_keys=True, separators=(',', ':'))).encode()).hexdigest()
f.write_text(line + '\n' + json.dumps(e2_, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n')
rc, out, err = run('verify', d2); check('AS2 verify rejects a duplicate event id written past the writer', rc != 0 and 'duplicate' in err, (out, err))
# AS3: recovery never rolls a cursor back to an older generation, whatever the hash order
a3 = fresh('as3')
commit(a3, [capture(ID, 0, b'012345678', [ev('record', 'old generation')], gen='1:2:0')])
commit(a3, [capture(ID, 0, b'abcd', [ev('record', 'new generation')], gen='1:2:1')])
gens = set()
for seed in range(8):
    for c in (a3 / 'cursors').iterdir(): c.unlink()
    run('commit', a3, '-', stdin=b'', env={'MERCURY_AUDIT_NOW': DAY1, 'PERL_HASH_SEED': str(seed), 'PERL_PERTURB_KEYS': '0'})
    c = cursor_of(a3, ID); gens.add((c['generation'], c['offset']) if c else None)
check('AS3 a reconciled cursor is always the newest generation (8 hash seeds)', gens == {('1:2:1', 4)}, gens)
# AS4: a committed sealed archive is never deleted on a seal-recovery conflict
a4 = fresh('as4'); commit(a4, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
run('commit', a4, '-', stdin=(capture(ID, 2, b'b\n', [ev('record', 'b')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2, 'MERCURY_AUDIT_FAULT': 'after-seal-inventory'})
gzp = a4 / 'events/2026/10/2026-10-02.ndjson.gz'; before = gzp.read_bytes()
(a4 / 'events/2026/10/2026-10-02.ndjson').write_text('{"tampered":true}\n')
rc, out, err = run('commit', a4, '-', stdin=(capture(ID, 2, b'b\n', [ev('record', 'b')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2})
check('AS4 a conflicting leftover never deletes or replaces the committed archive', gzp.exists() and gzp.read_bytes() == before, err)
check('AS4 the conflicting leftover is kept aside and reported', any('2026-10-02' in x.name for x in (a4 / 'recovered').iterdir()) and any(e['kind'] == 'health' and e['labels'].get('state') == 'unhealthy' for e in events_of(a4)), [x.name for x in (a4 / 'recovered').iterdir()] if (a4 / 'recovered').exists() else None)
rc, out, err = run('verify', a4); check('AS4 the store verifies after the conflict was set aside', rc == 0, (out, err))
# AS5: a clock rollback after an explicit seal opens a new segment and never reopens the sealed day
a5 = fresh('as5'); commit(a5, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
run('seal', a5, env={'MERCURY_AUDIT_NOW': DAY2})
inv5 = json.loads((a5 / 'inventory.json').read_text()); sealed = dict(inv5['days']['2026-10-02'])
rc, out, err = run('commit', a5, '-', stdin=(capture(ID, 2, b'b\n', [ev('record', 'b')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': '2026-10-01T09:00:00.000Z'})
inv5 = json.loads((a5 / 'inventory.json').read_text())
check('AS5 after an explicit seal a rolled-back clock leaves the sealed entry unchanged', rc == 0 and inv5['days']['2026-10-02'] == sealed, (err, inv5['days']))
check('AS5 the event goes to a new segment of that day', any(k.startswith('2026-10-02~') and v['state'] == 'open' for k, v in inv5['days'].items()), inv5['days'])
rc, out, err = run('verify', a5); check('AS5 the store verifies after the rollback', rc == 0, (out, err))
# AS6: a failed fsync never acknowledges a capture
mod = tmp / 'perlmods'; mod.mkdir(); (mod / 'FailSync.pm').write_text('package FailSync; use IO::Handle; no warnings "redefine"; *IO::Handle::sync = sub { $! = 5; return undef }; 1;\n')
a6 = fresh('as6')
rc, out, err = commit(a6, [capture(ID, 0, b'12345678', [ev('record', 'x')])], env={'PERL5LIB': str(mod), 'PERL5OPT': '-MFailSync'})
check('AS6 a failed sync fails the commit and publishes no cursor or completion record', rc != 0 and cursor_of(a6, ID) is None and not any((a6 / 'commits').rglob('*.log')) or (rc != 0 and cursor_of(a6, ID) is None and all(not x.read_text().strip() for x in (a6 / 'commits').rglob('*.log'))), (rc, err))
rc, out, err = commit(a6, [capture(ID, 0, b'12345678', [ev('record', 'x')])]); rc2, out2, err2 = run('verify', a6)
check('AS6 the next commit recovers and the store verifies', rc == 0 and rc2 == 0 and len([e for e in events_of(a6) if e['kind'] != 'health']) == 1, (err, err2))
# AS7: writes never leave the store through nested links or hard-link aliases
a7 = fresh('as7'); commit(a7, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
outside = tmp / 'outside-2026'; (a7 / 'events/2026').rename(outside); (a7 / 'events/2026').symlink_to(outside)
before = sorted((p.name, p.stat().st_size) for p in outside.rglob('*') if p.is_file())
rc, out, err = commit(a7, [capture(ID, 2, b'b\n', [ev('record', 'b')])])
check('AS7 a nested symlinked folder is refused and nothing outside the store changes', rc != 0 and 'unsafe' in err and sorted((p.name, p.stat().st_size) for p in outside.rglob('*') if p.is_file()) == before, (rc, err))
a7b = fresh('as7b'); commit(a7b, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
sentinel = tmp / 'alias-sentinel'; os.link(a7b / 'events/2026/10/2026-10-02.ndjson', sentinel); size = sentinel.stat().st_size
rc, out, err = commit(a7b, [capture(ID, 2, b'b\n', [ev('record', 'b')])])
check('AS7 a hard-linked day file is refused and the outside alias is unchanged', rc != 0 and 'unsafe' in err and sentinel.stat().st_size == size, (rc, err))
# AS8: the writer uses the exact number decoder
a8 = fresh('as8')
cap = capture(ID, 0, b'1', [ev('record', 'x', kind='check', labels={'suite': 's', 'passed': 1})]).replace('"passed": 1', '"passed": 1.0000000000000001')
rc, out, err = commit(a8, [cap]); check('AS8 a fractional number in a capture is rejected, never rounded', rc != 0 and not events_of(a8), (rc, err))
# AS9: broken framing of committed history fails verification and is never reclassified as an uncommitted write
a9 = fresh('as9'); commit(a9, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
f = a9 / 'events/2026/10/2026-10-02.ndjson'; f.write_bytes(f.read_bytes()[:-1])
rc, out, err = run('verify', a9); check('AS9 a committed line without its newline fails verification', rc != 0, (out, err))
rc, out, err = commit(a9, [])
check('AS9 damaged committed history is refused, not discarded as an uncommitted write', rc != 0 and f.read_bytes().endswith(b'}'), (rc, err))
a9b = fresh('as9b'); commit(a9b, [capture(ID, 0, b'a\n', [ev('record', 'a')])])
f = a9b / 'events/2026/10/2026-10-02.ndjson'; f.write_bytes(f.read_bytes() + b'\n')
rc, out, err = run('verify', a9b); check('AS9 an empty line in a day file fails verification', rc != 0, (out, err))
# AS10: event links must resolve; a preview must match its blob
a10 = fresh('as10')
commit(a10, [capture(ID, 0, b'c', [ev('record', 'fix', kind='correction', labels={'detail': 'x'}) | {'links': {'corrects': 'a' * 64}}])])
rc, out, err = run('verify', a10); check('AS10 a correction whose target does not exist fails verification', rc != 0 and 'link' in err, (out, err))
a10b = fresh('as10b'); commit(a10b, [capture(ID, 0, b'A' * 5000, [ev('record', 'A' * 5000)])])
f = a10b / 'events/2026/10/2026-10-02.ndjson'; e = json.loads(f.read_text().splitlines()[0]); e['content']['inline'] = 'B' * 4096
def canon_ref(v):
    import json as _j
    return _j.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
prev = e['prev']; e.pop('hash'); e['hash'] = hashlib.sha256((prev + '\n' + canon_ref(e)).encode()).hexdigest()
f.write_text(canon_ref(e) + '\n')
rc, out, err = run('verify', a10b); check('AS10 a preview that differs from its blob fails verification', rc != 0 and ('preview' in err or 'blob' in err), (out, err))
# AS11: a Unicode source identity commits with a cursor and never stalls the store
a11 = fresh('as11'); uid = 'home=/資料|stream=😀'
rc, out, err = commit(a11, [capture(uid, 0, b'u', [ev('record', 'unicode')])])
check('AS11 a Unicode source identity commits and gets a cursor', rc == 0 and cursor_of(a11, uid) is not None and cursor_of(a11, uid)['offset'] == 1, (rc, err))
rc, out, err = commit(a11, [capture(ID, 0, b'a', [ev('record', 'ascii')])])
check('AS11 an unrelated capture after it still commits', rc == 0 and len(events_of(a11)) == 2, (rc, err))
# ==== writer revision r2: codex WR1-WR6 ====
def events_only(store): return [e for e in events_of(store) if e['kind'] != 'health']
# WR1: an explicit seal runs the same recovery first and seals only committed history
for fault in ('after-events', 'after-commit'):
    w1 = fresh('wr1-' + fault)
    rc, out, err = commit(w1, [capture(ID, 0, b'A', [ev('record', 'A')])], env={'MERCURY_AUDIT_FAULT': fault})
    rc, out, err = run('seal', w1, env={'MERCURY_AUDIT_NOW': DAY2}); check('WR1 seal after %s succeeds' % fault, rc == 0, err)
    for c in (w1 / 'cursors').iterdir(): c.unlink()
    rc, out, err = run('commit', w1, '-', stdin=(capture(ID, 0, b'A', [ev('record', 'A')]) + '\n').encode(), env={'MERCURY_AUDIT_NOW': DAY2})
    ids = [e['event_id'] for e in events_only(w1)]
    check('WR1 %s, then seal, then replay: committed exactly once' % fault, rc == 0 and len(ids) == 1, (err, len(ids)))
    rc, out, err = run('verify', w1); check('WR1 %s, then seal, then replay: the store verifies' % fault, rc == 0, (out, err))
# WR2: a torn id-index append is trimmed; a later replay of that capture is not duplicated
w2 = fresh('wr2')
rc, out, err = commit(w2, [capture(ID, 0, b'A', [ev('record', 'A')])], env={'MERCURY_AUDIT_FAULT': 'mid-index'})
check('WR2 a crash in the middle of the index append interrupts the commit', rc != 0)
rc, out, err = commit(w2, [capture('home=/h|stream=other', 0, b'B', [ev('record', 'B')])])
for c in (w2 / 'cursors').iterdir(): c.unlink()
rc, out, err = commit(w2, [capture(ID, 0, b'A', [ev('record', 'A')])])
ids = [e['event_id'] for e in events_only(w2)]
check('WR2 after a torn index append, another capture and a replay: no duplicate', rc == 0 and len(ids) == len(set(ids)) == 2, (err, len(ids), len(set(ids))))
rc, out, err = run('verify', w2); check('WR2 the store and its index verify', rc == 0, (out, err))
# WR3: completion records are validated against what they commit
def logpath(store, key='2026-10-02'): return store / 'commits/2026/10' / (key + '.log')
w3 = fresh('wr3a'); commit(w3, [capture(ID, 0, b'12345678', [ev('record', 'x')])])
lp = logpath(w3); recs = [json.loads(l) for l in lp.read_text().splitlines()]; recs[-1]['terminal'] = '0' * 64; recs[-1]['last_seq'] = 999
lp.write_text(''.join(json.dumps(r, sort_keys=True, separators=(',', ':')) + '\n' for r in recs))
rc, out, err = run('verify', w3); check('WR3 a completion record whose terminal and seq disagree with its events fails verification', rc != 0, (out, err))
rc, out, err = commit(w3, [capture(ID, 8, b'9', [ev('record', 'y')])]); check('WR3 the writer refuses to build on a contradictory completion record', rc != 0 and len(events_of(w3)) == 1, (rc, err))
w3b = fresh('wr3b'); commit(w3b, [capture(ID, 0, b'12345678', [ev('record', 'x')])])
lp = logpath(w3b); recs = [json.loads(l) for l in lp.read_text().splitlines()]; recs[-1]['cursor'] = 999
lp.write_text(''.join(json.dumps(r, sort_keys=True, separators=(',', ':')) + '\n' for r in recs))
for c in (w3b / 'cursors').iterdir(): c.unlink()
rc, out, err = run('verify', w3b); check('WR3 a completion record whose cursor exceeds its evidence fails verification', rc != 0, (out, err))
rc, out, err = commit(w3b, []); check('WR3 recovery never publishes an unjustified cursor', rc != 0 and cursor_of(w3b, ID) is None, (rc, err, cursor_of(w3b, ID)))
w3c = fresh('wr3c'); commit(w3c, [capture(ID, 0, b'12345678', [ev('record', 'x')])])
lp = logpath(w3c); lp.write_bytes(lp.read_bytes()[:-1])
rc, out, err = commit(w3c, [])
check('WR3 a complete, valid completion record that only lost its newline is finished, not moved aside', rc == 0 and len(events_only(w3c)) == 1 and lp.read_bytes().endswith(b'\n'), (rc, err, [e['kind'] for e in events_of(w3c)]))
rc, out, err = run('verify', w3c); check('WR3 the store verifies after finishing that record', rc == 0, (out, err))
# WR4: one transaction stays on the root whose lock it holds
w4 = fresh('wr4'); w4alt = fresh('wr4-replacement'); aside = tmp / 'wr4-aside'
(mod / 'SwapRoot.pm').write_text('package SwapRoot; use IO::Handle; no warnings "redefine"; my $orig = \\&IO::Handle::sync; my $done;\n'
    '*IO::Handle::sync = sub { if (!$done) { $done = 1; rename(%r, %r) or die "swap: $!"; rename(%r, %r) or die "swap: $!"; print STDERR "ROOT_SWAPPED\\n" } return $orig->(@_) }; 1;\n' % (str(w4), str(aside), str(w4alt), str(w4)))
rc, out, err = commit(w4, [capture(ID, 0, b'12345678', [ev('record', 'x')])], env={'PERL5LIB': str(mod), 'PERL5OPT': '-MSwapRoot'})
check('WR4 the root was swapped during the transaction (test setup)', 'ROOT_SWAPPED' in err, err)
check('WR4 nothing was written into the replacement root', not events_of(w4) and not any((w4 / 'cursors').iterdir()), [e['kind'] for e in events_of(w4)])
rc2, out2, err2 = run('verify', aside)
check('WR4 everything of the transaction landed in the locked original root, which verifies', rc != 0 or (rc2 == 0 and len(events_of(aside)) == 1), (rc, err, rc2, err2))
# WR5: a replayed earlier capture never moves the cursor backward
w5 = fresh('wr5'); commit(w5, [capture(ID, 0, b'ab', [ev('record', 'A')]), capture(ID, 2, b'cd', [ev('record', 'B')])])
rc, out, err = commit(w5, [capture(ID, 0, b'ab', [ev('record', 'A')])])
check('WR5 replaying an earlier capture keeps the cursor at the frontier', rc == 0 and cursor_of(w5, ID)['offset'] == 4 and len(events_only(w5)) == 2, (err, cursor_of(w5, ID)))
for c in (w5 / 'cursors').iterdir(): c.unlink()
rc, out, err = commit(w5, []); check('WR5 recovery restores the frontier, not the replayed range', cursor_of(w5, ID)['offset'] == 4, cursor_of(w5, ID))
rc, out, err = run('verify', w5); check('WR5 the store verifies', rc == 0, (out, err))
# WR6: a relative capture file is resolved against the caller's directory
w6 = fresh('wr6'); cwd = tmp / 'callerdir'; cwd.mkdir(); (cwd / 'captures.ndjson').write_text(capture(ID, 0, b'r', [ev('record', 'relative')]) + '\n')
e6 = {k: v for k, v in os.environ.items() if not k.startswith('MERCURY_')}; e6['MERCURY_AUDIT_NOW'] = DAY1
p6 = subprocess.run(['perl', str(store_pl), 'commit', str(w6), 'captures.ndjson'], cwd=str(cwd), capture_output=True, text=True, env=e6)
check('WR6 a relative capture file name is read from the caller\'s directory', p6.returncode == 0 and [e['content']['inline'] for e in events_of(w6)] == ['relative'], p6.stderr)
p6 = subprocess.run(['perl', str(store_pl), 'commit', str(w6), str(cwd / 'captures.ndjson')], capture_output=True, text=True, env=e6)
check('WR6 an absolute capture file name works too (no duplicate)', p6.returncode == 0 and len(events_of(w6)) == 1, p6.stderr)
# ==== writer revision r3: codex WR3-R1, WR3-R2, WR5-R1 ====
def rewrite_last(store, change, key='2026-10-02'):
    lp = logpath(store, key); recs = [json.loads(l) for l in lp.read_text().splitlines()]; change(recs[-1])
    lp.write_text(''.join(json.dumps(r, sort_keys=True, separators=(',', ':')) + '\n' for r in recs))
def drop_cursors(store):
    for c in (store / 'cursors').iterdir(): c.unlink()
# WR3-R1: a completion record's source claims are bound to the events it commits, and its base to prior history
r1 = fresh('wr3r1a'); commit(r1, [capture(ID, 0, b'12345678', [ev('record', 'x')])])
rewrite_last(r1, lambda r: r.update(range=[991, 999], cursor=999)); drop_cursors(r1)
rc, out, err = run('verify', r1); check('WR3-R1 a record whose source range differs from its events fails verification', rc != 0, (out, err))
rc, out, err = commit(r1, []); check('WR3-R1 recovery refuses that record and publishes no cursor', rc != 0 and cursor_of(r1, ID) is None, (rc, err, cursor_of(r1, ID)))
r1b = fresh('wr3r1b'); commit(r1b, [capture(ID, 0, b'12345678', [ev('record', 'x')])])
rewrite_last(r1b, lambda r: r.update(base_generation='9:9:0', base_cursor=999, cursor=999)); drop_cursors(r1b)
rc, out, err = run('verify', r1b); check('WR3-R1 a first record claiming earlier source progress fails verification', rc != 0, (out, err))
rc, out, err = commit(r1b, []); check('WR3-R1 recovery refuses the same unjustified base and publishes no cursor', rc != 0 and cursor_of(r1b, ID) is None, (rc, err, cursor_of(r1b, ID)))
r1c = fresh('wr3r1c'); commit(r1c, [capture(ID, 0, b'12345678', [ev('record', 'x')])])
rc, out, err = commit(r1c, [capture(ID, 0, b'12345678', [ev('record', 'x')])])
recs = [json.loads(l) for l in logpath(r1c).read_text().splitlines()]
check('WR3-R1 a replay that adds no event names its already-committed events as evidence', rc == 0 and recs[-1]['ids'] == [] and recs[-1].get('known') == ['record'], (err, recs[-1]))
rc, out, err = run('verify', r1c); check('WR3-R1 the store with that replay record verifies', rc == 0, (out, err))
rewrite_last(r1c, lambda r: r.update(range=[991, 999], cursor=999, base_cursor=8)); drop_cursors(r1c)
rc, out, err = run('verify', r1c); check('WR3-R1 a no-new-event record whose claimed range has no committed events fails verification', rc != 0, (out, err))
rc, out, err = commit(r1c, []); check('WR3-R1 recovery refuses it too', rc != 0 and cursor_of(r1c, ID) is None, (rc, err, cursor_of(r1c, ID)))
r1d = fresh('wr3r1d'); rc, out, err = commit(r1d, [capture(ID, 0, b'12345678', [])])
check('WR3-R1 a capture without any event is refused (it would carry no evidence)', rc != 0 and not events_of(r1d) and cursor_of(r1d, ID) is None, (rc, err))
# WR3-R2: an inactive source whose cursor cache is lost is rebuilt from its own history before a replay
X = 'home=/h|stream=x.log'; r2 = fresh('wr3r2')
commit(r2, [capture(X, 0, b'xxxxxxxx', [ev('record', 'x')])])
commit(r2, [capture('home=/h|stream=y.log', 0, b'y', [ev('record', 'y')])], env={'MERCURY_AUDIT_NOW': '2026-10-03T10:00:00.000Z'})
commit(r2, [capture('home=/h|stream=z.log', 0, b'z', [ev('record', 'z')])], env={'MERCURY_AUDIT_NOW': '2026-10-04T10:00:00.000Z'})
drop_cursors(r2)
rc, out, err = commit(r2, [], env={'MERCURY_AUDIT_NOW': '2026-10-04T10:00:01.000Z'}); check('WR3-R2 empty recovery succeeds', rc == 0, err)
rc, out, err = commit(r2, [capture(X, 0, b'xxxxxxxx', [ev('record', 'x')])], env={'MERCURY_AUDIT_NOW': '2026-10-04T10:00:02.000Z'})
recs = [json.loads(l) for l in logpath(r2, '2026-10-04').read_text().splitlines()]
check('WR3-R2 the replay record builds on the source\'s committed progress from two days earlier', rc == 0 and recs[-1]['base_generation'] == '9:9:0' and recs[-1]['base_cursor'] == 8 and len(events_only(r2)) == 3, (err, recs[-1]))
check('WR3-R2 the rebuilt cursor is the source\'s frontier', (cursor_of(r2, X) or {}).get('offset') == 8, cursor_of(r2, X))
rc, out, err = run('verify', r2); check('WR3-R2 the store verifies', rc == 0, (out, err))
r2x = tmp / 'wr3r2-noindex'; shutil.copytree(r2, r2x)
for f in (r2x / 'sources').iterdir(): f.unlink()
rc, out, err = run('verify', r2x); check('WR3-R2 verify detects a source index that lost its entries', rc != 0 and 'source index is missing' in err, (out, err))
rc, out, err = commit(r2, [capture(X, 8, b'more', [ev('record', 'more')])], env={'MERCURY_AUDIT_NOW': '2026-10-04T10:00:03.000Z'})
check('WR3-R2 the source continues from its frontier', rc == 0 and cursor_of(r2, X)['offset'] == 12, (err, cursor_of(r2, X)))
# WR5-R1: a delayed retry of an earlier generation never becomes current again, whether or not the inode changed
for name, newgen in (('different inode', '1:3:1'), ('same inode', '1:2:1')):
    w = fresh('wr5r1-' + newgen.replace(':', '-'))
    commit(w, [capture(ID, 0, b'abcd', [ev('record', 'A')], gen='1:2:0'), capture(ID, 0, b'ef', [ev('record', 'B')], gen=newgen)])
    rc, out, err = commit(w, [capture(ID, 0, b'abcd', [ev('record', 'A')], gen='1:2:0')])
    c = cursor_of(w, ID)
    check('WR5-R1 a stale retry (%s) keeps the current generation' % name, rc == 0 and (c['generation'], c['offset']) == (newgen, 2), (err, c))
    drop_cursors(w); commit(w, []); c = cursor_of(w, ID)
    check('WR5-R1 recovery (%s) restores the current generation' % name, (c['generation'], c['offset']) == (newgen, 2), c)
    rc, out, err = run('verify', w); check('WR5-R1 the store (%s) verifies' % name, rc == 0, (out, err))
w = fresh('wr5r1-clash'); commit(w, [capture(ID, 0, b'abcd', [ev('record', 'A')], gen='1:2:0')])
rc, out, err = commit(w, [capture(ID, 0, b'ef', [ev('record', 'B')], gen='1:3:0')])
check('WR5-R1 a different file claiming the current epoch is refused, and the cursor is unchanged', rc != 0 and (cursor_of(w, ID)['generation'], cursor_of(w, ID)['offset']) == ('1:2:0', 4), (rc, err, cursor_of(w, ID)))
# ==== writer revision r4: codex WR7, WR8 ====
# WR7: a capture repeated within one invocation still commits a record with its own evidence
A7 = lambda: capture(ID, 0, b'aaaa', [ev('record', 'A')]); B7 = lambda: capture('home=/h|stream=b7', 0, b'bb', [ev('record', 'B')])
for name, pre, batch, want in (('fresh A, A', [], [A7(), A7()], 1), ('known A, then A, A', [A7()], [A7(), A7()], 1), ('fresh A, B, A', [], [A7(), B7(), A7()], 2)):
    w = fresh('wr7-' + name.replace(' ', '').replace(',', '-'))
    if pre: commit(w, pre)
    rc, out, err = commit(w, batch)
    check('WR7 %s in one invocation succeeds with %d event(s)' % (name, want), rc == 0 and len(events_only(w)) == want, (rc, err, len(events_only(w))))
    recs = [json.loads(l) for l in logpath(w).read_text().splitlines()]
    check('WR7 %s: every source record carries evidence' % name, all(r['ids'] or r['known'] for r in recs if r['identity']), recs)
    rc, out, err = run('verify', w); check('WR7 %s: the store verifies' % name, rc == 0, (out, err))
    rc, out, err = commit(w, [capture(ID, 4, b'next', [ev('record', 'next')])]); check('WR7 %s: a later commit succeeds' % name, rc == 0, (rc, err))
w = fresh('wr7-within'); rc, out, err = commit(w, [capture(ID, 0, b'dd', [ev('record', 'D'), ev('record', 'D')])])
check('WR7 a discriminator repeated within one capture is stored once', rc == 0 and len(events_only(w)) == 1, (rc, err, len(events_only(w))))
rc, out, err = run('verify', w); check('WR7 that store verifies', rc == 0, (out, err))
# WR8: no metadata another writer can replace is read before the lock: a writer paused at its first inventory
# inspection while another writer is started never refuses a healthy store
import time
(mod / 'PauseInventoryStat.pm').write_text(r"""package PauseInventoryStat; use strict; use warnings; my $done = 0;
BEGIN { *CORE::GLOBAL::stat = sub (_) { my ($h) = @_; my $fd = eval { fileno($h) }; my $p = defined($fd) ? (readlink('/proc/self/fd/' . $fd) // '') : '';
  if (!$done && $p =~ m{/inventory[.]json$}) { $done = 1; open my $r, '>', $ENV{PROBE_READY} or die $!; close $r; my $n = 0; while (!-e $ENV{PROBE_RELEASE}) { select undef, undef, undef, 0.01; die 'timed out' if ++$n > 3000 } }
  return CORE::stat($h) } } 1;
""")
w8 = fresh('wr8'); ready = tmp / 'wr8-ready'; release = tmp / 'wr8-release'
e8 = {k: v for k, v in os.environ.items() if not k.startswith('MERCURY_')}; e8.update({'MERCURY_AUDIT_NOW': DAY1})
p1 = subprocess.Popen(['perl', str(store_pl), 'commit', str(w8), '-'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                      env={**e8, 'PERL5LIB': str(mod), 'PERL5OPT': '-MPauseInventoryStat', 'PROBE_READY': str(ready), 'PROBE_RELEASE': str(release)})
p1.stdin.write((capture('home=/h|stream=a8', 0, b'a', [ev('record', 'a')]) + '\n').encode()); p1.stdin.close(); p1.stdin = None
t0 = time.monotonic()
while not ready.exists() and p1.poll() is None and time.monotonic() - t0 < 10: time.sleep(0.01)
check('WR8 the first writer paused at its inventory inspection (test setup)', ready.exists(), p1.poll())
p2 = subprocess.Popen(['perl', str(store_pl), 'commit', str(w8), '-'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e8)
p2.stdin.write((capture('home=/h|stream=b8', 0, b'b', [ev('record', 'b')]) + '\n').encode()); p2.stdin.close(); p2.stdin = None
t0 = time.monotonic()
while p2.poll() is None and time.monotonic() - t0 < 1.5: time.sleep(0.01)
release.write_text('go')
o1, e1 = p1.communicate(timeout=90); o2, e2 = p2.communicate(timeout=90)
check('WR8 both writers succeed when one is paused mid-inspection', p1.returncode == 0 and p2.returncode == 0, (p1.returncode, e1.decode(), p2.returncode, e2.decode()))
check('WR8 both captures are committed', len(events_only(w8)) == 2, len(events_only(w8)))
rc, out, err = run('verify', w8); check('WR8 the store verifies', rc == 0, (out, err))
# WR8 also for readers: verify paused at its inventory inspection while a writer commits
ready.unlink(); release.unlink()
p1 = subprocess.Popen(['perl', str(store_pl), 'verify', str(w8)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                      env={**e8, 'PERL5LIB': str(mod), 'PERL5OPT': '-MPauseInventoryStat', 'PROBE_READY': str(ready), 'PROBE_RELEASE': str(release)})
t0 = time.monotonic()
while not ready.exists() and p1.poll() is None and time.monotonic() - t0 < 10: time.sleep(0.01)
check('WR8 verify paused at its inventory inspection (test setup)', ready.exists(), p1.poll())
p2 = subprocess.Popen(['perl', str(store_pl), 'commit', str(w8), '-'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**e8, 'MERCURY_AUDIT_NOW': DAY2})   # a new day: the writer seals and rewrites the inventory
p2.stdin.write((capture('home=/h|stream=c8', 0, b'c', [ev('record', 'c')]) + '\n').encode()); p2.stdin.close(); p2.stdin = None
t0 = time.monotonic()
while p2.poll() is None and time.monotonic() - t0 < 1.5: time.sleep(0.01)
release.write_text('go')
o1, e1 = p1.communicate(timeout=90); o2, e2 = p2.communicate(timeout=90)
check('WR8 a verify paused mid-inspection and a concurrent writer both succeed', p1.returncode == 0 and p2.returncode == 0 and len(events_only(w8)) == 3, (p1.returncode, e1.decode(), p2.returncode, e2.decode()))
# ==== phase 1c-ii-a: progress, the collector's cursor source ====
def progress(store, ids):
    p = subprocess.run(['perl', str(store_pl), 'progress', str(store)], input=('\n'.join(ids) + '\n').encode(), capture_output=True)
    return p.returncode, [json.loads(l) for l in p.stdout.decode().splitlines()], p.stderr.decode()
pg = fresh('progress'); PX = 'home=/h|stream=p.log'
rc, rows, err = progress(pg, [PX])
check('progress: a source without history has null progress', rc == 0 and rows == [{'identity': PX, 'generation': None, 'offset': None, 'range': None, 'digest': None}], (rc, rows, err))
commit(pg, [capture(PX, 0, b'one\n', [ev('part=1', 'one')]), capture(PX, 4, b'two\n', [ev('part=1', 'two')])])
rc, rows, err = progress(pg, [PX, 'home=/h|stream=other', 'bad\x01id'])
r = rows[0]
check('progress: the latest record\'s generation, offset, range and digest', rc == 0 and (r['generation'], r['offset'], r['range'], r['digest']) == ('9:9:0', 8, [4, 8], 'sha256:' + sha(b'two\n')), rows)
check('progress: an unrelated source is null and an invalid identity is reported, not fatal', rows[1]['generation'] is None and rows[2].get('error') == 'invalid identity', rows)
for c in (pg / 'cursors').iterdir(): c.unlink()
rc, rows, err = progress(pg, [PX])
check('progress: a lost cursor cache is rebuilt from the validated history', rc == 0 and (rows[0]['offset'], rows[0]['range']) == (8, [4, 8]) and cursor_of(pg, PX)['offset'] == 8, (rows, err))
rewrite_last(pg, lambda r: r.update(range=[991, 999], cursor=999)); drop_cursors(pg)
rc, rows, err = progress(pg, [PX])
check('progress: a contradictory record is refused, never reported as progress', rc != 0 and not rows, (rc, rows, err))
rc, out, err = run('verify', pg); check('progress: verify still sees the damage', rc != 0)
print(str(passed) + ' passed, 0 failed')
