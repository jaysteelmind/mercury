# 2026-10-04 — protocol_version: 1
# Audit phase 1d: the derived SQLite index and the read commands (packaging/audit/index.py via `mercury-audit`),
# the Python requirement, and the streaming store verify. Private temporary homes and stores only.
import gzip, json, os, resource, shutil, sqlite3, stat, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]); audit_bin = src / 'bin/mercury-audit'; store_pl = src / 'packaging/audit/store.pl'; lib = src / 'bin/mercury-audit-journal.sh'
passed = 0
def check(name, ok, detail=''):
    global passed
    if not ok: raise AssertionError(name + ': ' + str(detail)[:1500])
    passed += 1; print('PASS ' + name)

tmp = Path(tempfile.mkdtemp(prefix='mercury-audit-index-')); os.chmod(tmp, 0o700)
HOME = tmp / 'h'; HOME.mkdir(mode=0o700)
def env(**kw):
    e = {'HOME': str(HOME), 'PATH': os.environ['PATH'], 'LANG': 'C.UTF-8'}; e.update(kw); return e
def audit(store, *a, **kw):
    p = subprocess.run([str(audit_bin), *map(str, a)], capture_output=True, text=True, env=env(MERCURY_AUDIT_STORE=str(store), **kw), timeout=600)
    return p.returncode, p.stdout, p.stderr
def project(name):
    c = tmp / 'home' / 'projects' / name
    for d in ('state/live', 'notes/claude-code'): (c / d).mkdir(parents=True, exist_ok=True)
    return c
def events(store):
    out = []
    for f in sorted((store / 'events').rglob('*.ndjson*')):
        data = gzip.decompress(f.read_bytes()) if f.suffix == '.gz' else f.read_bytes()
        out += [json.loads(l) for l in data.decode().splitlines() if l]
    return out
def mode(p): return stat.S_IMODE(os.lstat(p).st_mode)

C = project('p1'); S = tmp / 'store'
(C / 'state/live/dispatch.log').write_text(''.join('2026-10-04T10:00:%02d\t%s target=jaiharness n=%d\n' % (i, 'edge-dispatched' if i % 2 else 'queue-drop', i) for i in range(40)))
(C / 'notes/claude-code/big.md').write_text('B' * 9000 + '\n')
subprocess.run(['bash', '-c', '. "$1"; audit_journal "$2" mercury-wake --content "the wake text" wake_target=jaiharness outcome=delivered fingerprint=1:2', '_', str(lib), str(C)], env=env(MERCURY_AUDIT_STORE=str(S), MERCURY_LAUNCH_ID='l-1'), check=True)
rc, out, err = audit(S, 'collect', '--project', C); assert rc == 0, err
rc, out, err = audit(S, 'index')
n_store = len(events(S))
check('index: built from the committed events', rc == 0 and ('index: %d events' % n_store) in out, (rc, out, err))
idx = S / 'index'; db = idx / 'audit.sqlite'
check('index: private (0700 folder, 0600 files, no WAL)', mode(idx) == 0o700 and all(mode(f) == 0o600 for f in idx.iterdir() if f.is_file()) and not any(f.name.endswith(('-wal', '-shm')) for f in idx.iterdir()), [(f.name, oct(mode(f))) for f in idx.iterdir()])
rc, out, err = audit(S, 'verify'); check('verify passes with the index present (the index is never trusted by verify)', rc == 0, (out, err))
# incremental equals a full rebuild
(C / 'state/live/dispatch.log').open('a').write('2026-10-04T11:00:00\tedge-parked target=claude-code\n')
(C / 'notes/claude-code/big.md').write_text('C' * 9000 + '\n')
audit(S, 'collect', '--project', C); rc, out, err = audit(S, 'index')
def dump(path):
    con = sqlite3.connect(str(path))
    t = {name: sorted(con.execute('SELECT * FROM %s' % name).fetchall(), key=repr) for name in ('events', 'labels', 'links', 'flags', 'segments')}
    con.close(); return t
inc = dump(db)
S2 = tmp / 'store-copy'; shutil.copytree(S, S2, symlinks=True); shutil.rmtree(S2 / 'index')
rc2, out2, err2 = audit(S2, 'index', '--rebuild')
check('index: the incremental index equals a full rebuild', rc2 == 0 and dump(S2 / 'index/audit.sqlite') == inc and len(inc['events']) == len(events(S)), (len(inc['events']), len(events(S)), err2))
# read commands
rc, out, err = audit(S, 'timeline', '--kind', 'mercury-dispatch')
check('timeline: one line per event of the kind, in seq order', rc == 0 and len(out.splitlines()) == 41 and all('mercury-dispatch' in l for l in out.splitlines()), out[:400])
rc, out, err = audit(S, 'query', '--kind', 'mercury-dispatch', '--label', 'outcome=edge-parked', '--json')
rows = [json.loads(l) for l in out.splitlines()]
check('query --json: canonical events filtered by a label', rc == 0 and len(rows) == 1 and rows[0]['labels']['outcome'] == 'edge-parked' and out.splitlines()[0] == json.dumps(rows[0], sort_keys=True, separators=(',', ':'), ensure_ascii=False), out[:400])
lines = {json.loads(l)['event_id']: l for f in (S / 'events').rglob('*.ndjson') for l in f.read_text().splitlines()}
check('query --json: each line is exactly the stored event line', all(lines.get(json.loads(l)['event_id']) == l for l in out.splitlines()))
wake = [e for e in events(S) if e['kind'] == 'mercury-wake'][0]
rc, out, err = audit(S, 'show', wake['event_id'])
check('show: the event, its content and its verified raw evidence', rc == 0 and '"the wake text"' in out and 'verified' in out and 'stream=state/audit/journal.ndjson' in out, out[-400:])
big = [e for e in events(S) if e['kind'] == 'file-snapshot' and e['content']['blob']][-1]
rc, out, err = audit(S, 'show', big['event_id'])
check('show: long content is read back from its blob in full', rc == 0 and 'C' * 9000 in out and 'from its blob' in out, out[-200:])
rc, out, err = audit(S, 'show', '0' * 64); check('show: an unknown event id is reported', rc == 1 and 'no such event' in err, (rc, err))
rc, out, err = audit(S, 'timeline', '--project', 'no-such-project'); check('timeline: filters that match nothing print nothing', rc == 0 and out == '', out)
# the index is bound to its store
other = tmp / 'store-other'; po = project('other'); (po / 'state/live/dispatch.log').write_text('2026-10-04T10:00:00\tonly one\n')
audit(other, 'collect', '--project', po); shutil.copytree(S / 'index', other / 'index')
rc, out, err = audit(other, 'index')
check('index: an index of another store is never used (rebuilt for this one)', rc == 0 and ('index: %d events' % len(events(other))) in out, (out, err))
# a store changed under its index (the indexed tail no longer matches) forces a rebuild
seg = sorted((S / 'events').rglob('*.ndjson'))[-1]; before = seg.read_bytes()
rc, out, err = audit(S, 'index')
lines_b = before.decode().splitlines(); last = json.loads(lines_b[-1]); last['hash'] = 'f' * 64
seg.write_text('\n'.join(lines_b[:-1] + [json.dumps(last, sort_keys=True, separators=(',', ':'), ensure_ascii=False)]) + '\n')
rc, out, err = audit(S, 'timeline')
con = sqlite3.connect(str(db)); terms = dict(con.execute('SELECT key,terminal FROM segments')); con.close()
check('index: a damaged segment is refused and never legitimized by a rebuild', rc != 0 and 'f' * 64 not in terms.values() and 'chain' in err, (rc, err, terms))
seg.write_bytes(before); audit(S, 'index', '--rebuild')
# only committed events are indexed: bytes past the last completion record are not visible
U = project('uncommitted'); SU = tmp / 'store-u'; (U / 'state/live/dispatch.log').write_text('2026-10-04T10:00:00\tcommitted line\n')
audit(SU, 'collect', '--project', U)
cap = json.dumps({'source': {'kind': 'dispatch-log', 'identity': 'home=/x|stream=y', 'generation': '1:1:0', 'coverage': 'append-stream', 'format': None, 'parser_version': 't'},
                  'range': [0, 3], 'raw_b64': 'aGkK', 'events': [{'discriminator': 'part=1', 'ts': None, 'home': None, 'project_id': None, 'task_id': None, 'launch_id': None, 'session_id': None,
                  'actor': 'mercury', 'role': None, 'kind': 'mercury-dispatch', 'labels': {}, 'summary': 'UNCOMMITTED-EVENT', 'text': 'x', 'links': {}, 'flags': []}], 'cursor': 3})
subprocess.run(['perl', str(store_pl), 'commit', str(SU), '-'], input=(cap + '\n').encode(), env=env(MERCURY_AUDIT_FAULT='after-events'), capture_output=True)
check('(setup) an uncommitted event line sits past the last completion record', b'UNCOMMITTED-EVENT' in b''.join(f.read_bytes() for f in (SU / 'events').rglob('*.ndjson')))
rc, out, err = audit(SU, 'timeline', '--limit', '100')
check('index: an event past the last completion record is never indexed or shown', rc == 0 and 'UNCOMMITTED-EVENT' not in out and 'committed line' in out, out)
# one index builder at a time
import fcntl
with open(SU / 'index/.lock', 'r+') as lk:
    fcntl.flock(lk, fcntl.LOCK_EX); t0 = time.monotonic(); rc, out, err = audit(SU, 'index'); dt = time.monotonic() - t0
check('index: a second builder waits briefly, then reports the index busy (no hang, no concurrent build)', rc == 4 and 'being built' in err and 8 < dt < 30, (rc, err, dt))
# Python requirement
nopy = tmp / 'nopy'; nopy.mkdir()
for t in ('bash', 'perl', 'dirname', 'awk', 'sed', 'cat', 'env', 'rm', 'mkdir'):
    w = shutil.which(t)
    if w: (nopy / t).symlink_to(w)
rc, out, err = audit(S, 'timeline', PATH=str(nopy))
check('without Python 3, the read commands say what they need and change nothing', rc == 3 and 'Python 3.8' in err, (rc, err))
rc, out, err = audit(S, 'verify', PATH=str(nopy)); check('without Python 3, verify still works', rc == 0, (out, err))
rc, out, err = audit(S, 'collect', '--project', C, PATH=str(nopy)); check('without Python 3, collection still works', rc == 0, err)
fakepy = tmp / 'fakepy'; fakepy.mkdir(); real = shutil.which('python3')
(fakepy / 'python3').write_text('#!/bin/sh\ncase "$*" in *sqlite3*) exit 1 ;; esac\nexec %s "$@"\n' % real); os.chmod(fakepy / 'python3', 0o700)
rc, out, err = audit(S, 'timeline', PATH=str(fakepy) + ':' + os.environ['PATH'])
check('with Python 3 but no sqlite3 module, the read commands say so', rc == 3 and 'sqlite3' in err, (rc, err))
# streaming verify: memory is bounded by one record's slice and does not grow with the segment
def make(name, lines):
    L = project(name); SL = tmp / ('store-' + name)
    with open(L / 'state/live/dispatch.log', 'w') as f:
        for i in range(lines): f.write('2026-10-04T10:00:00\tedge-dispatched target=jaiharness line %06d %s\n' % (i, 'x' * 120))
    for _ in range(1 + lines // 25000):
        rc, out, err = audit(SL, 'collect', '--project', L, '--budget', str(4 << 20), '--seconds', '300'); assert rc == 0, err
    return SL, sum(f.stat().st_size for f in (SL / 'events').rglob('*.ndjson'))
def peak(cmd):
    p = subprocess.run(['python3', '-c', 'import resource, subprocess, sys; r = subprocess.run(sys.argv[1:], capture_output=True); print(r.returncode, resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)', *cmd], capture_output=True, text=True, env=env())
    rc, kb = p.stdout.split(); return int(rc), int(kb) * 1024
# Use enough history to exceed the fixed decompression/record working set. A
# 45,000-line segment can be smaller than that working set even when memory is
# bounded; sixfold history still must grow RSS by less than one third of its size.
small, ss = make('small', 15000); large, ls_ = make('large', 90000)
rcs, ms = peak(['perl', str(store_pl), 'verify', str(small)]); rcl, ml = peak(['perl', str(store_pl), 'verify', str(large)])
check('streaming verify: increasing the segment sixfold (%d to %d MB) grows memory by less than a third of that (%d to %d MB)' % (ss >> 20, ls_ >> 20, ms >> 20, ml >> 20), rcs == 0 and rcl == 0 and (ml - ms) < (ls_ - ss) / 3 and ml < ls_, (rcs, rcl, ms >> 20, ml >> 20))
for st in (small, large): subprocess.run(['perl', str(store_pl), 'seal', str(st)], env=env(MERCURY_AUDIT_NOW='2030-01-02T00:00:00.000Z'), check=True)
rcs, zs = peak(['perl', str(store_pl), 'verify', str(small)]); rcl, zl = peak(['perl', str(store_pl), 'verify', str(large)])
check('streaming verify: sealed segments (read through a gunzip stream) verify within the same bound (%d to %d MB)' % (zs >> 20, zl >> 20), rcs == 0 and rcl == 0 and list((large / 'events').rglob('*.gz')) and zl < ls_ and (zl - zs) < (ls_ - ss) / 3, (rcs, rcl, zs >> 20, zl >> 20))
print(str(passed) + ' passed, 0 failed')
shutil.rmtree(tmp, ignore_errors=True)
