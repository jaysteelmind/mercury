#!/usr/bin/env python3
# 2026-10-04 — protocol_version: 1
# Mercury audit store, phase 1d: the derived SQLite index and the read commands (timeline, show, query).
# Committed history is validated once per invocation and kept in private seekable temporary snapshots.
# SQLite works in memory; a serialized cache is read/published only through checked directory descriptors.
# The cache is private, derived and never trusted by the writer/collector/verify. Missing serialization
# support falls back to rebuilding the memory index. One builder and shared store lock; no uploads.
#   index.py --store STORE index [--rebuild]
#   index.py --store STORE timeline [--project P] [--task T] [--kind K] [--since TIME] [--limit N]
#   index.py --store STORE show EVENT_ID
#   index.py --store STORE query [--kind K] [--label NAME=VALUE]... [--project P] [--json] [--limit N]
# Requires Python >= 3.8 with sqlite3 (checked by bin/mercury-audit before this runs).
import errno, fcntl, gzip, hashlib, json, os, re, sqlite3, stat, sys, time, tempfile, uuid, subprocess
# Reading audit history must not write interpreter caches into installed or exported code.
sys.dont_write_bytecode = True
# Also works when the regression harness loads this script by absolute importlib path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tasks
import results

SCHEMA_VERSION = 5

def die(msg, code=1):
    sys.stderr.write('mercury audit: %s\n' % msg); sys.exit(code)

def canon(v):
    return json.dumps(v, sort_keys=True, separators=(',', ':'), ensure_ascii=False)

# ---- private, no-follow file access below the store root ----
def open_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    st = os.fstat(fd)
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
        os.close(fd); die('%s is not a private folder of this account' % path, 3)
    return fd

def open_rel(rootfd, rel, missing_ok=True):
    parts = rel.split('/')
    if any(p in ('', '.', '..') for p in parts): die('unsafe store path', 3)
    fd = os.dup(rootfd)
    try:
        for p in parts[:-1]:
            nfd = os.open(p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            st = os.fstat(nfd)
            if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
                os.close(nfd); die('unsafe store folder: ' + rel, 3)
            os.close(fd); fd = nfd
        f = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        st = os.fstat(f)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1 or stat.S_IMODE(st.st_mode) != 0o600:
            os.close(f); die('unsafe store file: ' + rel, 3)
        return f
    except FileNotFoundError:
        if missing_ok: return None
        raise
    finally: os.close(fd)

def read_rel(rootfd, rel, missing_ok=True):
    f = open_rel(rootfd, rel, missing_ok)
    if f is None: return None
    with os.fdopen(f, 'rb') as h: return h.read()

def require(ok, message):
    if not ok: raise ValueError('damaged committed history: ' + message)

def exact(line):
    def integer(s):
        n = int(s); require(-(1 << 63) <= n < (1 << 63), 'integer out of range'); return n
    def nofloat(s): raise ValueError('non-integer JSON number: ' + s)
    def pairs(items):
        d = {}
        for k, v in items:
            require(k not in d, 'duplicate JSON key'); d[k] = v
        return d
    return json.loads(line, parse_int=integer, parse_float=nofloat, parse_constant=nofloat, object_pairs_hook=pairs)

def integer(v): return type(v) is int

def hex64(v): return isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v) is not None

def generation(v): return isinstance(v, str) and re.fullmatch(r'(?:0|[1-9][0-9]*):(?:0|[1-9][0-9]*):(?:0|[1-9][0-9]*)', v) is not None

def identity(v): return isinstance(v, str) and bool(v) and not re.search(r'[\x00-\x1f\x7f]', v)

REC_KEYS = set('base_cursor base_generation capture_generation cursor day_len digest first_seq generation identity ids key known last_seq n prev_terminal range terminal'.split())
def record_shape(r):
    require(isinstance(r, dict) and set(r) == REC_KEYS, 'not a completion record')
    require(all(integer(r[k]) and r[k] >= (1 if k == 'n' else 0) for k in ('n', 'day_len', 'last_seq')), 'bad record counters')
    require(isinstance(r['ids'], list) and all(hex64(x) for x in r['ids']), 'bad record ids')
    require(hex64(r['terminal']) and hex64(r['prev_terminal']), 'bad terminal')
    require(isinstance(r['known'], list) and all(identity(x) for x in r['known']), 'bad known evidence')
    if r['identity'] is not None:
        require(identity(r['identity']), 'bad identity')
        rr = r['range']; require(isinstance(rr, list) and len(rr) == 2 and all(integer(x) for x in rr) and 0 <= rr[0] <= rr[1], 'bad range')
        require(generation(r['capture_generation']) and generation(r['generation']) and integer(r['cursor']) and isinstance(r['digest'], str) and re.fullmatch('sha256:[0-9a-f]{64}', r['digest']), 'bad progress')
        bg, bo = r['base_generation'], r['base_cursor']
        require((generation(bg) and integer(bo)) if bg is not None else bo is None, 'bad base progress')
        require(r['ids'] or r['known'], 'source record has no evidence')
        cg, co = r['capture_generation'], rr[1]
        if bg is not None:
            be, ce = int(bg.split(':')[2]), int(cg.split(':')[2])
            if bg == cg: co = max(bo, co)
            elif ce < be: cg, co = bg, bo
            else: require(ce > be, 'conflicting generation')
        require((cg, co) == (r['generation'], r['cursor']), 'unjustified source progress')
    else:
        require(r['base_generation'] is None and r['base_cursor'] is None and not r['known'], 'source-less record claims progress')

def key_sort(k):
    day, _, n = k.partition('~')
    return (day, int(n) if n else 1)

class Store:
    def __init__(self, path):
        self.path = path
        self.fd = open_dir(path)
        try: self.lockfd = os.open('.lock', os.O_RDWR | os.O_NOFOLLOW, dir_fd=self.fd)
        except FileNotFoundError: die('%s is not an audit store' % path, 3)
        st = os.fstat(self.lockfd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600: die('unsafe store lock', 3)
        deadline = time.monotonic() + 60
        while True:   # the store's shared lock: never reads while the writer commits
            try: fcntl.flock(self.lockfd, fcntl.LOCK_SH | fcntl.LOCK_NB); break
            except OSError as e:
                if e.errno not in (errno.EAGAIN, errno.EACCES) or time.monotonic() > deadline: die('the store is busy; try again', 4)
                time.sleep(0.1)
        inv = read_rel(self.fd, 'inventory.json', missing_ok=False)
        self.inv = exact(inv)
        self.store_id = self.inv['store_id']

    def segments(self):
        return sorted(self.inv.get('days', {}), key=key_sort)

    def validate(self):
        # Use the writer verifier itself for registry/contract, evidence, links and authoritative
        # indexes. Passing the held descriptor avoids reopening a replaced store path. Our shared
        # lock remains held across both this check and the private segment snapshots below.
        verifier = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'store.pl')
        with tempfile.TemporaryFile() as errors:
            result = subprocess.run(['perl', verifier, 'verify-committed-fd', str(self.fd)],
                                    pass_fds=(self.fd,), stdout=subprocess.DEVNULL, stderr=errors)
            if result.returncode:
                errors.seek(0)
                die('committed history failed verification: ' + errors.read(65536).decode('utf-8', 'replace').strip())
        # Every command validates the committed chain and completion evidence once. Private temporary
        # snapshots provide stable, seekable event slices, including for gzip; never one day read per result.
        self.files, self.ends = {}, {}
        seq = last_n = 0; progress = {}; seen = set()
        for k in self.segments():
            require(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:~[1-9][0-9]*)?', k) is not None, 'invalid segment key')
            y, m = k.split('~')[0].split('-')[:2]
            log = read_rel(self.fd, 'commits/%s/%s/%s.log' % (y, m, k)) or b''
            records = []
            for line in log[:log.rfind(b'\n') + 1].splitlines():
                if line:
                    r = exact(line); record_shape(r); records.append(r)
            end = records[-1]['day_len'] if records else 0
            d = self.inv['days'][k]; sealed = d.get('state') == 'sealed'
            fd = open_rel(self.fd, 'events/%s/%s/%s.ndjson%s' % (y, m, k, '.gz' if sealed else ''), False)
            tmp = tempfile.TemporaryFile(); self.files[k] = tmp
            with os.fdopen(fd, 'rb') as source:
                if sealed:
                    sha = hashlib.sha256()
                    for chunk in iter(lambda: source.read(1 << 20), b''): sha.update(chunk)
                    require(sha.hexdigest() == d.get('sha256'), 'sealed segment digest mismatch')
                    source.seek(0); data = gzip.GzipFile(fileobj=source)
                else: data = source
                left = end
                while left:
                    chunk = data.read(min(left, 1 << 20))
                    require(chunk, 'committed segment is short'); tmp.write(chunk); left -= len(chunk)
                if sealed: require(not data.read(1), 'sealed bytes beyond completion')
            tmp.seek(0); pos = count = 0; prev = hashlib.sha256(('maudit-v1 genesis\n%s\n%s' % (self.store_id, k)).encode()).hexdigest()
            sha = hashlib.sha256()
            for r in records:
                require(r['key'] == k and r['n'] > last_n and pos <= r['day_len'] <= end, 'record order or boundary')
                require(r['prev_terminal'] == prev, 'previous terminal mismatch')
                require(r['first_seq'] == (seq + 1 if r['ids'] else None), 'first sequence mismatch')
                if r['identity'] is not None:
                    require(progress.get(r['identity'], (None, None)) == (r['base_generation'], r['base_cursor']), 'source base progress mismatch')
                    for disc in r['known']:
                        fields = [r['identity'], r['capture_generation'], '%d-%d' % tuple(r['range']), r['digest'], disc]
                        eid = hashlib.sha256(b'maudit-v1' + b''.join(str(len(x.encode())).encode() + b':' + x.encode() for x in fields)).hexdigest()
                        require(eid in seen, 'known evidence was not committed at that position')
                for eid in r['ids']:
                    line = tmp.readline(r['day_len'] - pos + 1)
                    require(line.endswith(b'\n') and pos + len(line) <= r['day_len'], 'record line boundary')
                    e = exact(line); require(canon(e).encode() + b'\n' == line, 'event is not canonical')
                    require(e['event_id'] == eid and eid not in seen and e['seq'] == seq + 1 and e['prev'] == prev, 'event identity/sequence mismatch')
                    expected = hashlib.sha256(prev.encode() + b'\n' + canon({a:b for a,b in e.items() if a != 'hash'}).encode()).hexdigest()
                    require(e['hash'] == expected, 'event chain broken')
                    if r['identity'] is not None:
                        src = e['source']; require((src['identity'], src['generation'], src['range'], src['digest']) == (r['identity'], r['capture_generation'], r['range'], r['digest']), 'record/source mismatch')
                    seen.add(eid); seq = e['seq']; prev = e['hash']; pos += len(line); count += 1; sha.update(line)
                require(pos == r['day_len'] and (prev, seq) == (r['terminal'], r['last_seq']), 'record terminal/count mismatch')
                if r['identity'] is not None: progress[r['identity']] = (r['generation'], r['cursor'])
                last_n = r['n']
            if sealed: require(d.get('count') == count and d.get('terminal') == prev, 'sealed inventory mismatch')
            self.ends[k] = (end, prev, sha.hexdigest())

    def prefix_digest(self, k, length):
        f = self.files[k]; f.seek(0); sha = hashlib.sha256()
        while length:
            b = f.read(min(length, 1 << 20))
            if not b: return None
            sha.update(b); length -= len(b)
        return sha.hexdigest()

    def lines(self, k, offset=0):
        f = self.files[k]; f.seek(offset)
        while offset < self.ends[k][0]:
            line = f.readline(); yield offset, line[:-1], exact(line); offset += len(line)

    def obj(self, kind, digest):
        mo = re.match(r'\Asha256:([0-9a-f]{64})\Z', digest or '')
        if not mo: return None
        h = mo.group(1)
        gz = read_rel(self.fd, '%s/sha256/%s/%s.gz' % (kind, h[:2], h))
        if gz is None: return None
        b = gzip.decompress(gz)
        return b if hashlib.sha256(b).hexdigest() == h else None

# ---- the index ----
DDL = '''
CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS segments (key TEXT PRIMARY KEY, offset INTEGER NOT NULL, terminal TEXT NOT NULL, digest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, ts TEXT, ingested TEXT NOT NULL, kind TEXT NOT NULL,
  actor TEXT NOT NULL, project_id TEXT, task_id TEXT, launch_id TEXT, session_id TEXT, summary TEXT NOT NULL, identity TEXT NOT NULL,
  generation TEXT NOT NULL, range_start INTEGER NOT NULL, range_end INTEGER NOT NULL, coverage TEXT NOT NULL, segment TEXT NOT NULL,
  line_offset INTEGER NOT NULL, line_len INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS labels (event_id TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS links (event_id TEXT NOT NULL, name TEXT NOT NULL, target TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS flags (event_id TEXT NOT NULL, flag TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS events_kind ON events(kind);
CREATE INDEX IF NOT EXISTS events_project ON events(project_id, task_id);
CREATE INDEX IF NOT EXISTS labels_nv ON labels(name, value);
'''

def index_dir(store):
    try: os.mkdir('index', 0o700, dir_fd=store.fd)
    except FileExistsError: pass
    fd = os.open('index', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=store.fd)
    st = os.fstat(fd)
    if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700: die('the index folder is not private', 3)
    return fd

def connect(store, ifd, name='audit.sqlite'):
    # SQLite only ever sees memory. All filesystem I/O uses our checked descriptors, so neither
    # its canonicalized filename nor its implicit rollback-journal opens can follow a swapped path.
    db = sqlite3.connect(':memory:', isolation_level=None)
    db.execute('PRAGMA temp_store=MEMORY'); db.execute('PRAGMA trusted_schema=OFF')
    data = read_rel(ifd, name)
    if data and hasattr(db, 'deserialize'):
        try:
            db.deserialize(data)
            require(db.execute('PRAGMA quick_check').fetchone()[0] == 'ok', 'damaged SQLite cache')
        except (sqlite3.DatabaseError, ValueError):
            db.close(); db = sqlite3.connect(':memory:', isolation_level=None)
    return db

def publish(store, ifd, db):
    # Python versions without SQLite serialization rebuild the same memory index per invocation;
    # the read commands still work. No pathname-based SQLite fallback is allowed.
    if not hasattr(db, 'serialize'): return
    st = os.stat('index', dir_fd=store.fd, follow_symlinks=False); pinned = os.fstat(ifd)
    if (st.st_dev, st.st_ino) != (pinned.st_dev, pinned.st_ino): die('the index folder changed; retry', 3)
    name = '.audit.sqlite.' + uuid.uuid4().hex
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=ifd)
    try:
        with os.fdopen(fd, 'wb') as f: f.write(db.serialize()); f.flush()
        os.replace(name, 'audit.sqlite', src_dir_fd=ifd, dst_dir_fd=ifd)
    finally:
        try: os.unlink(name, dir_fd=ifd)
        except FileNotFoundError: pass

def build(store, rebuild=False):
    store.validate()
    ifd = index_dir(store)
    lk = os.open('.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=ifd)
    st = os.fstat(lk)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600: die('unsafe index lock', 3)
    deadline = time.monotonic() + 10
    while True:
        try: fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB); break
        except BlockingIOError:
            if time.monotonic() > deadline: die('the index is being built by another command; try again', 4)
            time.sleep(0.1)
    try:
        db = connect(store, ifd)
        try: meta = dict(db.execute('SELECT name, value FROM meta'))
        except sqlite3.DatabaseError: meta = {}
        if rebuild or meta.get('store_id') != store.store_id or meta.get('schema') != str(SCHEMA_VERSION) or not consistent(store, db):
            db.close(); db = sqlite3.connect(':memory:', isolation_level=None)
            db.execute('PRAGMA temp_store=MEMORY'); db.execute('PRAGMA trusted_schema=OFF'); db.executescript(DDL)
            db.execute('INSERT INTO meta VALUES (?,?)', ('store_id', store.store_id)); db.execute('INSERT INTO meta VALUES (?,?)', ('schema', str(SCHEMA_VERSION)))
        update(store, db)
        # Task associations are interpretations of this validated committed snapshot. Recompute rather
        # than trusting persisted cache rows or editing the canonical task_id/hash of an older event.
        attribution = tasks.resolve(store)
        db.execute('BEGIN')
        db.execute('DROP TABLE IF EXISTS task_attribution')
        db.execute('CREATE TABLE task_attribution (event_id TEXT PRIMARY KEY, task_id TEXT, confidence TEXT NOT NULL, interpretation TEXT NOT NULL)')
        db.executemany('INSERT INTO task_attribution VALUES (?,?,?,?)',
                       ((eid, a['task_id'], a['confidence'], canon(a)) for eid, a in attribution.items()))
        db.execute('CREATE INDEX task_attribution_task ON task_attribution(task_id)')
        # v2 (agentchange S2d-2c): native events an older collector committed after the participant boundary.
        db.execute('DROP TABLE IF EXISTS unestablished')
        db.execute('CREATE TABLE unestablished (event_id TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO unestablished VALUES (?)', ((x,) for x in sorted(tasks.PREEMPTED_IDS)))
        checks, reviews = results.resolve(store, attribution)
        for table, records in (('check_results', checks), ('review_results', reviews)):
            db.execute('DROP TABLE IF EXISTS ' + table)
            db.execute('CREATE TABLE ' + table + ' (id TEXT PRIMARY KEY, seq INTEGER NOT NULL, payload TEXT NOT NULL)')
            db.executemany('INSERT INTO ' + table + ' VALUES (?,?,?)', ((r['id'], r['seq'], canon(r)) for r in records))
        db.execute('COMMIT')
        publish(store, ifd, db)
        return db
    finally: os.close(lk); os.close(ifd)

def consistent(store, db):
    try:
        for key, off, term, digest in db.execute('SELECT key, offset, terminal, digest FROM segments'):
            if key not in store.ends or off > store.ends[key][0] or store.prefix_digest(key, off) != digest: return False
        return True
    except sqlite3.DatabaseError: return False

def update(store, db):
    db.execute('BEGIN')
    for key in store.segments():
        row = db.execute('SELECT offset FROM segments WHERE key=?', (key,)).fetchone(); off = row[0] if row else 0
        for pos, line, e in store.lines(key, off):
            s = e['source']
            db.execute('INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (e['seq'], e['event_id'], e['ts'], e['ingested'], e['kind'], e['actor'], e['project_id'], e['task_id'], e['launch_id'], e['session_id'], e['summary'], s['identity'], s['generation'], s['range'][0], s['range'][1], s['coverage'], key, pos, len(line)))
            for n, v in e['labels'].items(): db.execute('INSERT INTO labels VALUES (?,?,?)', (e['event_id'], n, canon(v)))
            for n, v in e['links'].items(): db.execute('INSERT INTO links VALUES (?,?,?)', (e['event_id'], n, v))
            for f in e['flags']: db.execute('INSERT INTO flags VALUES (?,?)', (e['event_id'], f))
        db.execute('INSERT OR REPLACE INTO segments VALUES (?,?,?,?)', (key, *store.ends[key]))
    db.execute('COMMIT')

def event_line(store, db, eid):
    r = db.execute('SELECT segment,line_offset,line_len FROM events WHERE event_id=?', (eid,)).fetchone()
    if not r: return None
    f = store.files[r[0]]; f.seek(r[1]); e = exact(f.read(r[2]))
    require(e.get('event_id') == eid, 'index offset does not match the event')
    return e

def where(args):
    w, p = [], []
    if args.get('project'): w.append('project_id = ?'); p.append(args['project'])
    if args.get('task'): w.append('event_id IN (SELECT event_id FROM task_attribution WHERE task_id = ?)'); p.append(args['task'])
    if args.get('task-confidence'): w.append('event_id IN (SELECT event_id FROM task_attribution WHERE confidence = ?)'); p.append(args['task-confidence'])
    if args.get('kind'): w.append('kind IN (' + ','.join('?' for _ in args['kind']) + ')'); p.extend(args['kind'])
    if args.get('since'): w.append('COALESCE(ts, ingested) >= ?'); p.append(args['since'])
    for nv in args.get('label', []):
        n, _, v = nv.partition('=')
        w.append('event_id IN (SELECT event_id FROM labels WHERE name = ? AND (value = ? OR value = ?))'); p += [n, v, canon(v)]
    return (' WHERE ' + ' AND '.join(w) if w else ''), p

def main(argv):
    if len(argv) < 3 or argv[0] != '--store': die('usage: index.py --store STORE index|timeline|show|query ...', 2)
    store = Store(argv[1]); cmd = argv[2]; rest = argv[3:]
    args = {'kind': [], 'label': []}; pos = []; i = 0
    while i < len(rest):
        a = rest[i]
        if a in ('--project', '--task', '--since', '--limit', '--task-confidence', '--status', '--outcome', '--family', '--finding', '--review', '--author', '--disposition', '--verdict', '--record', '--state', '--text', '--failed-at-least'):
            if i + 1 >= len(rest): die('%s needs a value' % a, 2)
            args[a[2:]] = rest[i + 1]; i += 2
        elif a in ('--kind', '--label'): args[a[2:]].append(rest[i + 1]); i += 2
        elif a in ('--json', '--rebuild', '--attribution', '--summary'): args[a[2:]] = True; i += 1
        else: pos.append(a); i += 1
    if args.get('task-confidence') not in (None, 'explicit', 'linked', 'inferred', 'ambiguous', 'unknown'):
        die('task confidence must be explicit, linked, inferred, ambiguous or unknown', 2)
    special = {'status','outcome','family','finding','review','author','disposition','verdict','record','state','text','failed-at-least','summary'}
    if cmd not in ('checks', 'reviews') and special.intersection(args): die('recognition filters require checks or reviews', 2)
    if cmd in ('checks', 'reviews'):
        if pos: die('unexpected argument: ' + pos[0], 2)
        common = {'project','task','task-confidence','since','limit','json','summary','text'}
        allowed = common | ({'status','outcome','family','failed-at-least'} if cmd=='checks' else {'finding','review','author','disposition','verdict','record','state'})
        if any(name not in allowed and value for name,value in args.items()): die('unsupported filter for ' + cmd, 2)
        for name, allowed in (('status', results.STATUSES), ('outcome', results.OUTCOMES), ('disposition', results.DISPOSITIONS), ('verdict', results.VERDICTS)):
            if args.get(name) is not None and args[name] not in allowed: die('invalid ' + name + ' filter', 2)
        if args.get('state') not in (None,'recorded','superseded','ambiguous','invalid'): die('invalid state filter', 2)
        if args.get('record') not in (None,'review','finding','disposition','invalid-review'): die('invalid record filter', 2)
        for name in ('limit', 'failed-at-least'):
            if name in args and not re.fullmatch(r'[0-9]{1,9}', args[name]): die(name + ' must be a nonnegative integer', 2)
    db = build(store, rebuild=bool(args.get('rebuild')))
    if cmd in ('checks', 'reviews'):
        results.render(db, cmd, args, canon)
        return 0
    def attribution(eid):
        row = db.execute('SELECT interpretation FROM task_attribution WHERE event_id=?', (eid,)).fetchone()
        return exact(row[0]) if row else tasks.answer()
    def preempted(eid):
        return db.execute('SELECT 1 FROM unestablished WHERE event_id=?', (eid,)).fetchone() is not None
    limit = int(args.get('limit') or 1000)
    if cmd == 'index':
        n = db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
        print('index: %d events (store %s)' % (n, store.store_id)); return 0
    if cmd in ('timeline', 'query'):
        w, p = where(args)
        rows = db.execute('SELECT event_id, seq, COALESCE(ts, ingested), kind, actor, summary FROM events%s ORDER BY seq LIMIT ?' % w, p + [limit]).fetchall()
        for eid, seq, t, kind, actor, summ in rows:
            if args.get('json'):
                e = event_line(store, db, eid)
                w = {'event': e, 'attribution': attribution(eid)}
                if preempted(eid): w['participant'] = {'actor': 'unestablished', 'recorded_actor': e['actor'], 'reason': tasks.PREEMPTED}
                sys.stdout.write(canon(w if args.get('attribution') else e) + '\n')
            else:
                a = attribution(eid)
                if preempted(eid): actor, summ = 'unestablished', summ + '  [recorded actor %s: %s]' % (actor, tasks.PREEMPTED)
                sys.stdout.write('%d  %s  %-16s %-12s %s  [task=%s; %s]\n' % (seq, t, kind, actor, summ, a['task_id'] or '-', a['confidence']))
        return 0
    if cmd in ('show', 'attribution'):
        if len(pos) != 1: die('usage: mercury audit %s EVENT_ID' % cmd, 2)
        e = event_line(store, db, pos[0])
        if e is None: die('no such event: %s' % pos[0], 1)
        if cmd == 'attribution':
            sys.stdout.write(canon(attribution(pos[0])) + '\n'); return 0
        sys.stdout.write(json.dumps(e, sort_keys=True, indent=2, ensure_ascii=False) + '\n')
        sys.stdout.write('--- task attribution (derived; original event above is unchanged) ---\n')
        sys.stdout.write(json.dumps(attribution(pos[0]), sort_keys=True, indent=2, ensure_ascii=False) + '\n')
        if preempted(pos[0]):
            sys.stdout.write('--- participant (derived) ---\nactor: unestablished (recorded actor %s)\nreason: %s\n' % (e['actor'], tasks.PREEMPTED))
        c = e['content']
        if c.get('blob'):
            b = store.obj('blobs', c['blob'])
            sys.stdout.write('--- content (%d bytes, from its blob%s) ---\n' % (c['bytes'], '' if b is not None else ': MISSING OR DAMAGED'))
            if b is not None: sys.stdout.write(b.decode('utf-8', 'replace') + ('' if b.endswith(b'\n') else '\n'))
        raw = store.obj('raw', e['source']['digest'])
        sys.stdout.write('--- raw evidence %s [%d,%d): %s ---\n' % (e['source']['identity'], e['source']['range'][0], e['source']['range'][1],
                         'verified (%d bytes)' % len(raw) if raw is not None else 'MISSING OR DAMAGED'))
        return 0
    die('unknown command %s' % cmd, 2)

if __name__ == '__main__':
    try: sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.DatabaseError) as e: die(str(e), 1)
