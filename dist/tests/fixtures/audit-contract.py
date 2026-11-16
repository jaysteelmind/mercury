# 2026-10-02 — protocol_version: 1
# Audit store contract (phase 1a): the closed vocabulary is well formed and matches SCHEMA.md; the canonical
# form, chain hash and event identity computed independently here agree byte-for-byte with
# packaging/audit/audit.pl; a valid golden day file validates and verifies; every kind of invalid or tampered
# record is rejected.
import hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path

src = Path(sys.argv[1]); audit = src / 'packaging/audit'; tool = audit / 'audit.pl'
passed = 0
def check(name, ok, detail=''):
    global passed
    if not ok: raise AssertionError(name + ': ' + str(detail)[:1500])
    passed += 1; print('PASS ' + name)

# ---- independent reference implementation of SCHEMA.md §3-§4 ----
def canon_str(s):
    out = []
    for ch in s:
        o = ord(ch)
        if ch == '"': out.append('\\"')
        elif ch == '\\': out.append('\\\\')
        elif ch == '\b': out.append('\\b')
        elif ch == '\f': out.append('\\f')
        elif ch == '\n': out.append('\\n')
        elif ch == '\r': out.append('\\r')
        elif ch == '\t': out.append('\\t')
        elif o < 0x20: out.append('\\u%04x' % o)
        else: out.append(ch)
    return '"' + ''.join(out) + '"'
def canon(v):
    if v is None: return 'null'
    if v is True: return 'true'
    if v is False: return 'false'
    if isinstance(v, int): return str(v)
    if isinstance(v, str): return canon_str(v)
    if isinstance(v, list): return '[' + ','.join(canon(x) for x in v) + ']'
    if isinstance(v, dict): return '{' + ','.join(canon_str(k) + ':' + canon(v[k]) for k in sorted(v)) + '}'
    raise TypeError(type(v))
def sha(b): return hashlib.sha256(b).hexdigest()
def genesis(store, day): return sha(('maudit-v1 genesis\n' + store + '\n' + day).encode())
def chain_hash(prev, ev): e = dict(ev); e.pop('hash', None); return sha((prev + '\n' + canon(e)).encode())
def event_id(identity, gen, start, end, digest, disc):
    # SCHEMA §3: each field as <decimal byte length>:<bytes>, so no value can shift into another field.
    return sha(b'maudit-v1' + b''.join(b'%d:%s' % (len(x.encode()), x.encode()) for x in (identity, gen, '%d-%d' % (start, end), digest, disc)))

def run(*args, stdin=None):
    p = subprocess.run(['perl', str(tool), *args], input=stdin, capture_output=True)
    return p.returncode, p.stdout.decode(), p.stderr.decode()

# ---- 1. vocabulary ----
rows = [l.split('\t') for l in (audit / 'registry.tsv').read_text().splitlines() if l and not l.startswith('#')]
check('every registry row has five fields', all(len(r) == 5 for r in rows), [r for r in rows if len(r) != 5][:3])
seen = set(); dup = [(r[0], r[1]) for r in rows if (r[0], r[1]) in seen or seen.add((r[0], r[1]))]
check('registry entries are unique per type', not dup, dup)
kinds = {r[1] for r in rows if r[0] == 'kind'}; actors = {r[1] for r in rows if r[0] == 'actor'}
check('registry types are the known ones', {r[0] for r in rows} == {'actor', 'kind', 'label', 'link', 'flag', 'coverage', 'source-kind'}, {r[0] for r in rows})
bad = [r for r in rows if r[0] == 'label' and not re.fullmatch(r'string|integer|boolean|enum:[a-z0-9-]+(\|[a-z0-9-]+)*', r[2])]
check('every label has a valid value type', not bad, bad)
bad = [r for r in rows if r[0] == 'label' and r[3] != '*' and not set(r[3].split(',')) <= kinds]
check('labels apply only to registered kinds', not bad, bad)
schema = (audit / 'SCHEMA.md').read_text()
listed = set(re.findall(r'`([a-z-]+)`', schema.split('`actor`:')[1].split('\n')[0]))
check('SCHEMA.md lists exactly the registered actors', listed == actors, (listed, actors))
for k in ('gap', 'health', 'correction', 'unclassified'): check('operational kind %s is registered' % k, k in kinds)
srows = [l.split('\t') for l in (audit / 'sources.tsv').read_text().splitlines() if l and not l.startswith('#')]
cov = {r[1] for r in rows if r[0] == 'coverage'}; sk = {r[1] for r in rows if r[0] == 'source-kind'}
check('every source in the inventory has a registered kind and coverage', all(len(r) == 5 and r[0] in sk and r[1] in cov for r in srows), srows)

# ---- 2. canonical form, chain hash, identity: Perl agrees with this reference ----
vectors = [{'b': 1, 'a': [True, False, None], 'c': {'z': 'x', 'y': ''}},
           {'s': 'quote " backslash \\ nl \n tab \t cr \r bell \x07 nul \x00 del \x7f unicode é 漢 😀 /slash'},
           {'é': 1, 'e': 2, 'Z': 3, 'a': 4, '😀': 5, '￿': 6}, [], {}, 'plain', 1234567890123, -5]
for i, v in enumerate(vectors):
    rc, out, err = run('canon', stdin=json.dumps(v, ensure_ascii=True).encode())
    check('canonical form vector %d matches the reference' % i, rc == 0 and out == canon(v) + '\n', (rc, out, canon(v), err))
rc, out, err = run('genesis', 'store-1', '2026-10-02')
check('genesis value matches the reference', rc == 0 and out.strip() == genesis('store-1', '2026-10-02'), (out, err))
rc, out, err = run('event-id', 'home=/h|claude-session=abc', '64768:12:0', '100', '250', 'sha256:' + 'ab' * 32, 'call=toolu_1')
check('event identity matches the reference', rc == 0 and out.strip() == event_id('home=/h|claude-session=abc', '64768:12:0', 100, 250, 'sha256:' + 'ab' * 32, 'call=toolu_1'), (out, err))
check('a different discriminator in the same record gives a different identity', event_id('i', 'g', 0, 9, 'd', 'part=0') != event_id('i', 'g', 0, 9, 'd', 'part=1'))
check('the same content at another range gives a different identity', event_id('i', 'g', 0, 9, 'd', 'record') != event_id('i', 'g', 9, 18, 'd', 'record'))

# ---- 3. golden day file ----
STORE, DAY = 'store-1', '2026-10-02'
def mk(seq, kind_, actor_, labels=None, **over):
    raw = ('raw-%d' % seq).encode()
    ev = {'schema': 'maudit-v1', 'event_id': None, 'seq': seq, 'ingested': '2026-10-02T10:00:%02d.000Z' % seq,
          'ts': None, 'host': 'white', 'home': '/home/ice/.mercury', 'project_id': 'mercury', 'task_id': None,
          'launch_id': None, 'session_id': None, 'actor': actor_, 'role': None, 'kind': kind_, 'labels': labels or {},
          'summary': 'event %d' % seq, 'content': {'inline': 'x', 'blob': None, 'bytes': 1, 'complete_inline': True},
          'links': {}, 'flags': [],
          'source': {'kind': 'dispatch-log', 'identity': 'home=/home/ice/.mercury|stream=state/live/dispatch.log',
                     'generation': '1:2:0', 'range': [seq * 10, seq * 10 + len(raw)], 'digest': 'sha256:' + sha(raw), 'discriminator': 'record',
                     'format': None, 'parser_version': '1a', 'coverage': 'append-stream'},
          'prev': None, 'hash': None}
    ev.update(over)
    ev['event_id'] = event_id(ev['source']['identity'], ev['source']['generation'], ev['source']['range'][0], ev['source']['range'][1], ev['source']['digest'], ev['source']['discriminator'])
    return ev
def chain(evs):
    prev = genesis(STORE, DAY); out = []
    for e in evs:
        e = dict(e); e['prev'] = prev; e['hash'] = chain_hash(prev, e); prev = e['hash']; out.append(e)
    return out
good = chain([mk(1, 'mercury-dispatch', 'mercury', {'outcome': 'sent'}),
              mk(2, 'check', 'claude-code', {'suite': 'transfer-ssh', 'result': 'pass', 'passed': 254, 'failed': 0, 'skipped': None, 'check_confidence': 'exact'}),
              mk(3, 'gap', 'mercury', {'gap_reason': 'truncated', 'gap_bytes': None, 'detail': 'panes.log reset'})])
tmp = Path(tempfile.mkdtemp(prefix='mercury-audit-contract-'))
def write(name, evs, raw_lines=None):
    f = tmp / name; f.write_text(''.join((raw_lines or [canon(e) for e in evs])[i] + '\n' for i in range(len(raw_lines or evs)))); return str(f)
gf = write('good.ndjson', good)
rc, out, err = run('validate', gf); check('the golden day file validates', rc == 0, (out, err))
rc, out, err = run('verify-chain', STORE, DAY, gf); check('the golden day file verifies its chain', rc == 0, (out, err))
# 2026-11-15: events collected before the jaiharness -> symi rename keep their actor and source kind.
hf = write('historical.ndjson', chain([mk(1, 'agent-message', 'jaiharness', {}, source={**mk(1, 'check', 'mercury', {})['source'], 'kind': 'jaiharness-rollout'})]))
rc, out, err = run('validate', hf); check('historical jaiharness events stay valid after the symi rename', rc == 0, (out, err))

# ---- 4. invalid records are rejected ----
def invalid(name, evs, raw_lines=None, cmd='validate'):
    f = write(name + '.ndjson', evs, raw_lines)
    rc, out, err = run(cmd, *((STORE, DAY) if cmd == 'verify-chain' else ()), f)
    check('rejected: ' + name, rc != 0 and err.strip(), (rc, out, err))
def bad(**over): return chain([mk(1, 'mercury-dispatch', 'mercury', {'outcome': 'sent'}, **over)])
invalid('unregistered kind', bad(kind='made-up'))
invalid('unregistered actor', bad(actor='someone'))
invalid('unregistered label', chain([mk(1, 'check', 'symi', {'colour': 'blue'})]))
invalid('label of the wrong type', chain([mk(1, 'check', 'symi', {'passed': '254'})]))
invalid('enum label outside its values', chain([mk(1, 'check', 'symi', {'result': 'maybe'})]))
invalid('label not applicable to the kind', chain([mk(1, 'mercury-dispatch', 'mercury', {'suite': 'x'})]))
e = bad()[0]; del e['task_id']; invalid('a missing envelope key', chain([e]))
invalid('an extra top-level key', bad(extra='x'))
invalid('unsorted flags', bad(flags=['possible-secret:url-credentials', 'possible-secret:aws-key']))
invalid('an unregistered flag', bad(flags=['possible-secret:nonsense']))
invalid('an unregistered link', bad(links={'related': 'x'}))
invalid('inline content over 4096 bytes', bad(content={'inline': 'x' * 4097, 'blob': None, 'bytes': 4097, 'complete_inline': True}))
invalid('incomplete inline content without a blob', bad(content={'inline': 'x', 'blob': None, 'bytes': 9000, 'complete_inline': False}))
invalid('an event id that does not match its source', chain([dict(mk(1, 'mercury-dispatch', 'mercury', {}), event_id='0' * 64)]))
e = bad()[0]; e['prev'] = 'zz'; invalid('a non-hex prev field', [], [canon(e)], cmd='verify-chain')
e = bad()[0]; e['labels']['bytes'] = 1.5; invalid('a float value', [], [json.dumps(e, ensure_ascii=False, sort_keys=True, separators=(',', ':'))])
# ---- 5. tampering is detected by the chain ----
t = [dict(e) for e in good]; t[1]['summary'] = 'edited'; invalid('an edited event', [], [canon(e) for e in t], cmd='verify-chain')
invalid('reordered events', [], [canon(e) for e in (good[1], good[0], good[2])], cmd='verify-chain')
invalid('a deleted middle event', [], [canon(e) for e in (good[0], good[2])], cmd='verify-chain')
invalid('non-increasing seq', chain([mk(2, 'mercury-dispatch', 'mercury', {}), mk(2, 'mercury-dispatch', 'mercury', {})]), cmd='verify-chain')
invalid('a non-canonical line (extra whitespace)', [], [json.dumps(good[0])] + [canon(e) for e in good[1:]], cmd='verify-chain')
invalid('a chain that starts from the wrong genesis', [], [canon(e) for e in good[1:]], cmd='verify-chain')
check('verification reports the first broken line', 'line 2' in run('verify-chain', STORE, DAY, write('e2.ndjson', [], [canon(good[0])] + [canon(dict(good[1], summary='x'))]))[2])
# ---- 6. an initialized Mercury home carries the contract (packaging/audit) ----
home = tmp / 'home'; home.mkdir()
env = {k: v for k, v in os.environ.items() if not k.startswith('MERCURY_')}
env.update(HOME=str(home), MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0')
p = subprocess.run(['bash', str(src / 'bin/mercury'), 'init', str(home / '.mercury')], env=env, cwd=str(home), stdin=subprocess.DEVNULL, capture_output=True, text=True)
check('an initialized home carries the audit contract files', p.returncode == 0 and all((home / '.mercury/packaging/audit' / f).is_file() for f in ('SCHEMA.md', 'registry.tsv', 'sources.tsv', 'audit.pl')), (p.returncode, p.stderr[-400:]))
# ---- AC1: exact integer domain (signed 64-bit); number tokens checked before any lossy decoding ----
for raw, ok in (('null', True), ('1', True), ('-9223372036854775808', True), ('9223372036854775807', True),
                ('9223372036854775808', False), ('-9223372036854775809', False), ('18446744073709551616', False),
                ('1.0', False), ('1.0000000000000001', False), ('1e3', False), ('-0', True), ('{"a":[1,2.5]}', False), ('{"s":"1.5 inside a string is text"}', True)):
    rc, out, err = run('canon', stdin=raw.encode())
    want = canon(json.loads(raw)) if ok else None
    check('canon %s %s' % ('accepts' if ok else 'rejects', raw), (rc == 0 and out == want + '\n') if ok else (rc != 0 and ('integer' in err or 'number' in err)), (rc, out, err))
def validate_one(e):
    f = tmp / 'one.ndjson'; f.write_text(canon(e) + '\n'); return run('validate', str(f))
base = chain([mk(1, 'mercury-dispatch', 'mercury', {'outcome': 'sent'})])[0]
for tok in ('1.0', '1.0000000000000001', '1e0'):
    f = tmp / 'tok.ndjson'; f.write_text(canon(base).replace('"seq":1', '"seq":' + tok) + '\n')
    rc, out, err = run('validate', str(f)); check('validate rejects a seq written as %s' % tok, rc != 0, (rc, err))
# ---- AC2: unambiguous identity; enforced field grammar ----
check('event ids of the two crafted tuples differ (length-prefixed encoding)', event_id('origin\0split', '1:2:0', 0, 1, 'd', 'r') != event_id('origin', 'split\x001:2:0', 0, 1, 'd', 'r'))
for field, value in (('identity', 'origin' + chr(0) + 'split'), ('identity', 'tab' + chr(9) + 'here'), ('generation', 'split' + chr(0) + '1:2:0'), ('generation', '1:2'), ('generation', 'a:b:c'), ('discriminator', 'call' + chr(10) + 'x'), ('discriminator', '')):
    e = json.loads(canon(base)); e['source'][field] = value
    e['event_id'] = event_id(e['source']['identity'], e['source']['generation'], *e['source']['range'], e['source']['digest'], e['source']['discriminator'])
    e = chain([e])[0]; rc, out, err = validate_one(e)
    check('validate rejects source.%s = %r' % (field, value), rc != 0, (rc, err))
e = json.loads(canon(base)); e['source']['identity'] = 'home=/home/ice/Prøjekt 漢|claude-session=é'
e['event_id'] = event_id(e['source']['identity'], e['source']['generation'], *e['source']['range'], e['source']['digest'], e['source']['discriminator'])
rc, out, err = validate_one(chain([e])[0]); check('a non-ASCII source identity is valid', rc == 0, err)
sch = (audit / 'SCHEMA.md').read_text()
check('SCHEMA.md documents the discriminator forms for derived and correction events', 'call=<id>#derived=' in sch and 'correction=' in sch and 'length-prefixed' in sch)
# ---- AC3: declared invariants are enforced ----
def with_content(c): e = json.loads(canon(base)); e['content'] = c; return chain([e])[0]
pre4096 = ('é' * 2048)  # 4096 bytes exactly
cases_bad = {
  'no content but declared bytes': {'inline': None, 'blob': None, 'bytes': 5, 'complete_inline': True},
  'binary content without a blob': {'inline': None, 'blob': None, 'bytes': 9, 'complete_inline': False},
  'an incomplete preview shorter than its declared full length requires': {'inline': 'preview', 'blob': 'sha256:' + '1' * 64, 'bytes': 1, 'complete_inline': False},
  'a long text with a one-byte preview': {'inline': 'x', 'blob': 'sha256:' + '1' * 64, 'bytes': 9000, 'complete_inline': False},
  'complete inline content that also names a blob': {'inline': 'x', 'blob': 'sha256:' + '1' * 64, 'bytes': 1, 'complete_inline': True},
}
for name, c in cases_bad.items():
    rc, out, err = validate_one(with_content(c)); check('validate rejects ' + name, rc != 0, (rc, err))
cases_ok = {
  'no content': {'inline': None, 'blob': None, 'bytes': 0, 'complete_inline': True},
  'empty text': {'inline': '', 'blob': None, 'bytes': 0, 'complete_inline': True},
  'binary content in a blob': {'inline': None, 'blob': 'sha256:' + '2' * 64, 'bytes': 9, 'complete_inline': False},
  'a long text cut on a multibyte boundary': {'inline': ('x' + 'é' * 2047), 'blob': 'sha256:' + '3' * 64, 'bytes': 9000, 'complete_inline': False},
  'exactly 4096 bytes inline': {'inline': pre4096, 'blob': None, 'bytes': 4096, 'complete_inline': True},
}
for name, c in cases_ok.items():
    rc, out, err = validate_one(with_content(c)); check('validate accepts ' + name, rc == 0, (rc, err))
def kind_links(kind, links, labels=None):
    e = json.loads(canon(base)); e['kind'] = kind; e['actor'] = 'claude-code'; e['labels'] = labels or {}; e['links'] = links; return chain([e])[0]
hexid = 'a' * 64
for name, e, ok in (('a correction without links.corrects', kind_links('correction', {}), False),
                    ('a correction naming its target', kind_links('correction', {'corrects': hexid}), True),
                    ('a derived command without links.derived_from', kind_links('command', {}), False),
                    ('a derived command whose derived_from is not an event id', kind_links('command', {'derived_from': 'not-an-event-id'}), False),
                    ('a derived command naming its generic event', kind_links('command', {'derived_from': hexid}), True),
                    ('a call id that is not namespaced', kind_links('tool-call', {'call_id': 'toolu_1'}), False),
                    ('a namespaced call id', kind_links('tool-call', {'call_id': 'claude-jsonl:abc:toolu_1'}), True),
                    ('a parent link that is not an event id', kind_links('tool-result', {'parent': 'x'}), False)):
    rc, out, err = validate_one(e); check(('validate accepts ' if ok else 'validate rejects ') + name, (rc == 0) if ok else (rc != 0), (rc, err))
for t in ('2026-99-99T99:99:99.999Z', '2026-02-30T10:00:00.000Z', '2026-10-02T24:00:00.000Z'):
    e = json.loads(canon(base)); e['ingested'] = t; rc, out, err = validate_one(chain([e])[0]); check('validate rejects the impossible time ' + t, rc != 0, (rc, err))
e = json.loads(canon(base)); e['ingested'] = '2028-02-29T23:59:59.999Z'; rc, out, err = validate_one(chain([e])[0]); check('validate accepts a real leap-day time', rc == 0, err)
for cov, sk in (('append-stream', 'dispatch-log'), ('immutable-record', 'mercury-inbox'), ('observed-snapshot', 'collab-snapshot'), ('producer-journal', 'mercury-journal')):
    e = json.loads(canon(base)); e['source']['coverage'] = cov; e['source']['kind'] = sk
    e['event_id'] = event_id(e['source']['identity'], e['source']['generation'], *e['source']['range'], e['source']['digest'], e['source']['discriminator'])
    rc, out, err = validate_one(chain([e])[0]); check('a %s source (%s) validates' % (cov, sk), rc == 0, err)
# ---- AC4: source inventory and provenance wording ----
inbox = [r for r in srows if r[0] == 'mercury-inbox'][0]
check('the inbox source names the coordinator\'s inbox location (per agent, with its override)', 'state/inbox/<agent>/' in inbox[2] and 'MERCURY_INBOX_DIR' in inbox[2], inbox)
snap = [r for r in srows if r[0] == 'collab-snapshot'][0]
check('the snapshot source states it is not every version and that shell-produced content is not reconstructable', 'not every version' in snap[4] and 'not reconstructable' in snap[4] and 'only via' not in snap[4], snap)
op = [r for r in rows if r[0] == 'kind' and r[1] == 'operator-prompt'][0]
check('operator-prompt requires positive evidence of human authorship', 'positive evidence' in op[4], op)
check('input of unestablished origin has its own kind', any(r[0] == 'kind' and r[1] == 'agent-input' for r in rows))
print(str(passed) + ' passed, 0 failed')
