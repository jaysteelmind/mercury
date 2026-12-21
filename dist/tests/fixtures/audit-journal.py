# 2026-10-03 — protocol_version: 1
# Audit phase 1c-i: the producer journal (bin/mercury-audit-journal.sh), its switches (bin/mercury-audit) and
# Mercury's write sites (bin/mercury-live, coordinator function region sourced). Private temporary homes only;
# no agent CLIs, no tmux (the delivery path's pane primitives are stubbed).
import hashlib, json, os, shutil, stat, subprocess, sys, tempfile, threading, time
from pathlib import Path

src = Path(sys.argv[1]); lib = src / 'bin/mercury-audit-journal.sh'; audit_bin = src / 'bin/mercury-audit'
store_pl = src / 'packaging/audit/store.pl'
passed = 0
def check(name, ok, detail=''):
    global passed
    if not ok: raise AssertionError(name + ': ' + str(detail)[:1500])
    passed += 1; print('PASS ' + name)

tmp = Path(tempfile.mkdtemp(prefix='mercury-audit-journal-')); os.chmod(tmp, 0o700)
HOME = tmp / 'home'; HOME.mkdir(mode=0o700)
def env(**kw):
    e = {'HOME': str(HOME), 'PATH': os.environ['PATH'], 'LANG': 'C.UTF-8'}; e.update(kw); return e
def sh(script, *args, stdin=None, **kw):
    p = subprocess.run(['bash', '-c', script, '_', *map(str, args)], input=stdin, capture_output=True, env=env(**kw), timeout=60)
    return p.returncode, p.stdout.decode(errors='replace'), p.stderr.decode(errors='replace')
def journal(collab): return collab / 'state/audit/journal.ndjson'
def records(collab):
    f = journal(collab)
    return [json.loads(l) for l in f.read_bytes().decode().splitlines()] if f.exists() else []
def failures(collab):
    f = collab / 'state/audit/journal-failures'; return f.stat().st_size if f.exists() else 0
def mode(p): return stat.S_IMODE(os.lstat(p).st_mode)
def canon(r): return json.dumps(r, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
CALL = '. "$1"; shift; audit_journal "$@"'

# ---- the record ----
c1 = tmp / 'c1'; c1.mkdir()
text = 'héllo "quoted"\n\ttab \\ back\x01ctl'
rc, out, err = sh(CALL, lib, c1, 'mercury-wake', '--content', text, 'wake_target=codex', 'fingerprint=12:34', MERCURY_LAUNCH_ID='l-1', MERCURY_SESSION_ID='s-1', MERCURY_TASK_ID='t-1', MERCURY_AGENT='mercury')
rs = records(c1)
check('one call appends exactly one record', rc == 0 and out == '' and len(rs) == 1, (rc, out, err, rs))
r = rs[0]
check('the record carries its kind, labels, context and full content', r['kind'] == 'mercury-wake' and r['schema'] == 'mjournal-v1' and r['labels'] == {'fingerprint': '12:34', 'wake_target': 'codex'}
      and (r['launch_id'], r['session_id'], r['task_id'], r['agent']) == ('l-1', 's-1', 't-1', 'mercury') and r['content'] == text, r)
check('the content digest and size are recorded', r['content_sha256'] == hashlib.sha256(text.encode()).hexdigest() and r['content_bytes'] == len(text.encode()), r)
line = journal(c1).read_bytes().decode().splitlines()[0]
check('the record is canonical JSON (sorted keys, compact)', line == canon(r), line)
check('the journal directory is 0700 and the journal 0600', mode(c1 / 'state/audit') == 0o700 and mode(journal(c1)) == 0o600, (oct(mode(c1 / 'state/audit')), oct(mode(journal(c1)))))
rc, out, err = sh(CALL, lib, c1, 'lock', 'lock_name=x', 'lock_action=taken', 'Bad=ignored', 'nokey')
r = records(c1)[-1]
check('a record without content has null content fields; malformed keys are ignored', r['kind'] == 'lock' and r['content'] is None and r['content_bytes'] is None and r['labels'] == {'lock_action': 'taken', 'lock_name': 'x'}, r)
before = len(records(c1)); rc, out, err = sh(CALL, lib, c1, 'not-a-kind', 'a=b')
check('an unknown kind writes nothing and is counted as a failure', rc == 0 and len(records(c1)) == before and failures(c1) == 1, (rc, len(records(c1)), failures(c1)))
# bytes that are not UTF-8 are kept exactly, base64-encoded
rc, out, err = sh('. "$1"; audit_journal "$2" presence --content "$(printf "a\\377b")" "path=$(printf "p\\376")"', lib, c1)
r = records(c1)[-1]
import base64
check('non-UTF-8 content and labels are kept exactly as base64', r['content'] is None and base64.b64decode(r['content_b64']) == b'a\xffb'
      and base64.b64decode(r['labels']['path']) == b'p\xfe' and r['labels_b64'] == {'path': True}, r)
# large content goes to a sidecar named by its digest
big = ('x' * 99 + '\n') * 2000   # 200 000 bytes
rc, out, err = sh('. "$1"; audit_journal "$2" mercury-wake --content "$(cat "$3")" wake_target=claude-code', lib, c1, (lambda p: (p.write_text(big), p)[1])(tmp / 'big.txt'))
r = records(c1)[-1]
side = c1 / 'state/audit' / (r['content_file'] or 'missing')
check('content beyond 64 KiB is written to a sidecar the record names by digest', r['content'] is None and r['content_file'] == 'journal-content/' + hashlib.sha256(big.rstrip('\n').encode()).hexdigest() + '.bin'
      and side.read_bytes() == big.rstrip('\n').encode() and len(canon(r)) < 65536, (r, side))
check('the sidecar is private', mode(side) == 0o600 and mode(side.parent) == 0o700, (oct(mode(side)), oct(mode(side.parent))))

# ---- the caller is never affected ----
CALLER = r'''set -euo pipefail; . "$1"
f() { audit_journal "$2" mercury-dispatch --content "msg" outcome=x; printf 'result'; return 3; }
set +e; v="$(f "$@")"; rc=$?; set -e; printf '%s|%s|%s\n' "$v" "$rc" "${UNSET_PROBE:-unset-ok}"'''
base_c = tmp / 'base'; base_c.mkdir()
rc, base_out, err = sh(CALLER, lib, base_c)
check('a strict caller sees its own output and status only', rc == 0 and base_out == 'result|3|unset-ok\n' and len(records(base_c)) == 1, (rc, base_out, err))
def unaffected(name, prepare, expect_counter=True):
    c = tmp / ('u-' + name); c.mkdir(); prepare(c)
    t0 = time.monotonic(); rc, out, err = sh(CALLER, lib, c); dt = time.monotonic() - t0
    check('unsafe journal (%s): the caller is unaffected' % name, rc == 0 and out == base_out and err == '', (rc, out, err))
    check('unsafe journal (%s): returns within the bound' % name, dt < 8, dt)
    return c
outside = tmp / 'outside'; outside.mkdir(mode=0o700)
c = unaffected('symlinked directory', lambda c: ((c / 'state').mkdir(), (c / 'state/audit').symlink_to(outside)))
check('symlinked directory: nothing is written through the link', not list(outside.iterdir()), list(outside.iterdir()))
c = unaffected('open directory mode', lambda c: ((c / 'state').mkdir(), (c / 'state/audit').mkdir(mode=0o755), os.chmod(c / 'state/audit', 0o755)))
check('open directory mode: no record, and nothing is written into the unsafe directory', not journal(c).exists() and failures(c) == 0 and list((c / 'state/audit').iterdir()) == [], list((c / 'state/audit').iterdir()))
alias = tmp / 'alias'; alias.write_text(''); os.chmod(alias, 0o600)
c = unaffected('hard-linked journal', lambda c: ((c / 'state/audit').mkdir(parents=True, mode=0o700), os.chmod(c / 'state/audit', 0o700), os.link(alias, journal(c))))
check('hard-linked journal: the alias target is unchanged, failure counted', alias.read_text() == '' and failures(c) == 1, (alias.read_text(), failures(c)))
c = unaffected('read-only directory', lambda c: ((c / 'state/audit').mkdir(parents=True), os.chmod(c / 'state/audit', 0o700), os.chmod(c / 'state/audit', 0o500)))
os.chmod(c / 'state/audit', 0o700); check('read-only directory: no record', not journal(c).exists())
c = unaffected('journal is a FIFO (would block)', lambda c: ((c / 'state/audit').mkdir(parents=True), os.chmod(c / 'state/audit', 0o700), os.mkfifo(journal(c), 0o600)))
check('FIFO: the bounded writer gave up and counted a failure', failures(c) == 1, failures(c))
target = tmp / 'target'; target.write_text(''); os.chmod(target, 0o600)
c = unaffected('symlinked journal file', lambda c: ((c / 'state/audit').mkdir(parents=True), os.chmod(c / 'state/audit', 0o700), journal(c).symlink_to(target)))
check('symlinked journal file: the link target is unchanged, failure counted', target.read_text() == '' and failures(c) == 1, (target.read_text(), failures(c)))
nop = tmp / 'c-noperl'; nop.mkdir()
p = subprocess.run([shutil.which('bash'), '-c', CALLER, '_', str(lib), str(nop)], capture_output=True, text=True, env={'HOME': str(HOME), 'PATH': str(tmp / 'empty-path')}, timeout=60)
check('with no perl on PATH, a strict caller is still unaffected (output, status and stderr)', p.returncode == 0 and p.stdout == base_out and p.stderr == '', (p.returncode, p.stdout, p.stderr))
rc, out, err = sh(r'''set -euo pipefail; [ -f "$1" ] && . "$1" 2>/dev/null || true; type audit_journal >/dev/null 2>&1 || audit_journal() { :; }
v="$(audit_journal "$2" lock lock_name=x; printf ok)"; printf '%s\n' "$v"''', tmp / 'no-such-lib.sh', tmp / 'c-nolib')
check('a missing library degrades to the no-op stub', rc == 0 and out == 'ok\n', (rc, out, err))

# ---- concurrent appends are never interleaved ----
cc = tmp / 'conc'; cc.mkdir()
payload = tmp / 'payload.txt'; payload.write_text('y' * 30000)
LOOP = '. "$1"; for i in $(seq 1 60); do audit_journal "$2" mercury-dispatch --content "$3-$i-$(cat "$4")" outcome="$3"; done'
ps = [subprocess.Popen(['bash', '-c', LOOP, '_', str(lib), str(cc), tag, str(payload)], env=env()) for tag in ('A', 'B', 'C')]
[p.wait() for p in ps]
raw = journal(cc).read_bytes().decode().splitlines()
ok = True
try: rs = [json.loads(l) for l in raw]
except ValueError: ok = False; rs = []
check('three concurrent writers: every record is complete and none is interleaved', ok and len(rs) == 180 and all(r['content'].endswith('y' * 30000) for r in rs), (ok, len(raw)))
check('three concurrent writers: each writer\'s records are all present', sorted(r['labels']['outcome'] for r in rs) == ['A'] * 60 + ['B'] * 60 + ['C'] * 60)

# ---- switches ----
STORE = tmp / 'store'
cs = tmp / 'csw'; cs.mkdir()
rc, out, err = sh(CALL, lib, cs, 'lock', 'lock_name=a', MERCURY_AUDIT='0', MERCURY_AUDIT_STORE=str(STORE))
check('MERCURY_AUDIT=0 writes nothing', rc == 0 and not journal(cs).exists(), records(cs))
def audit(*a, **kw): p = subprocess.run([str(audit_bin), *a], capture_output=True, text=True, env=env(MERCURY_AUDIT_STORE=str(STORE), **kw)); return p.returncode, p.stdout, p.stderr
rc, out, err = audit('status'); check('status reports on, and that the store is not created yet', rc == 0 and out.startswith('audit: on\n') and 'not created yet' in out, (out, err))
rc, out, err = audit('disable'); check('disable turns audit off and persists it', rc == 0 and (STORE / 'DISABLED').is_file() and mode(STORE / 'DISABLED') == 0o600, (rc, out, err))
check('disable created a valid private store and recorded the switch', (STORE / 'inventory.json').is_file() and [json.loads(l)['action'] for l in (STORE / 'switches.ndjson').read_text().splitlines()] == ['disable'], (STORE / 'switches.ndjson').read_text() if (STORE / 'switches.ndjson').exists() else None)
rc, out, err = sh(CALL, lib, cs, 'lock', 'lock_name=b', MERCURY_AUDIT_STORE=str(STORE))
check('while disabled, the journal writes nothing', not journal(cs).exists())
rc, out, err = audit('status'); check('status names the persisted switch', 'off (disabled with mercury audit disable)' in out, out)
rc, out, err = audit('status', MERCURY_AUDIT='0'); check('status names the environment switch first', 'off (MERCURY_AUDIT=0' in out, out)
rc, out, err = audit('disable'); check('disable twice is a no-op', rc == 0 and 'already off' in out and len((STORE / 'switches.ndjson').read_text().splitlines()) == 1, out)
rc, out, err = audit('enable'); check('enable turns it back on and records the switch', rc == 0 and not (STORE / 'DISABLED').exists() and [json.loads(l)['action'] for l in (STORE / 'switches.ndjson').read_text().splitlines()] == ['disable', 'enable'], (rc, out, err))
rc, out, err = sh(CALL, lib, cs, 'lock', 'lock_name=c', MERCURY_AUDIT_STORE=str(STORE))
check('after enable, the journal writes again', [r['labels']['lock_name'] for r in records(cs)] == ['c'], records(cs))
p = subprocess.run(['perl', str(store_pl), 'verify', str(STORE)], capture_output=True, text=True, env=env())
check('the store with its switch files still verifies', p.returncode == 0, (p.stdout, p.stderr))
rc, out, err = audit('bogus'); check('an unknown audit command is a usage error', rc == 2 and 'usage' in err, (rc, err))

# ---- Mercury's write sites (coordinator function region, its own copy of the library beside it) ----
region = tmp / 'region'; region.mkdir()
live = (src / 'bin/mercury-live').read_text()
funcs = live[:live.index('case "${1:-run}"')].replace('set -euo pipefail', '# neutralized for hermetic sourcing', 1)
(region / 'live-functions.sh').write_text(funcs); shutil.copy(lib, region / 'mercury-audit-journal.sh')
collab = tmp / 'proj'; (collab / 'state/live').mkdir(parents=True); (collab / 'state/inbox/codex').mkdir(parents=True)
def site(body, **kw):
    pre = 'set -u; source "$1" >/dev/null 2>&1; LIVE_SELF_DIR="$2"; m_emit() { :; }; mkdir -p "$LIVE_DIR"\n'
    return subprocess.run(['bash', '-c', pre + body, '_', str(region / 'live-functions.sh'), str(src/'bin')], capture_output=True, text=True,
                          env=env(MERCURY_HOME=str(collab), MERCURY_COLLAB=str(collab), MERCURY_LIVE_DIR=str(collab / 'state/live'), MERCURY_AUDIT_STORE=str(tmp / 'site-store'), **kw), timeout=60)
def new_records(n0): return records(collab)[n0:]
n0 = len(records(collab)); p = site('f="$(write_inbox_prompt_file codex fixture-label "the full wake body" handoff 9:9)"; printf "%s" "$f"')
rs = new_records(n0)
check('an inbox wake file journals one mercury-wake record with the full prompt', p.returncode == 0 and len(rs) == 1 and rs[0]['kind'] == 'mercury-wake' and rs[0]['content'] == 'the full wake body'
      and rs[0]['labels'] == {'cap_key': 'handoff', 'fingerprint': '9:9', 'label': 'fixture-label', 'outcome': 'inbox-written', 'path': p.stdout, 'wake_target': 'codex'}, (p.stdout, p.stderr, rs))
check('the inbox function still returns only the file name', p.stdout.endswith('.md') and Path(p.stdout).is_file(), p.stdout)
n0 = len(records(collab)); p = site('dispatch_log "edge-dispatched target=codex fp=1:2"')
rs = new_records(n0)
check('a dispatch decision journals one mercury-dispatch record', len(rs) == 1 and rs[0]['kind'] == 'mercury-dispatch' and rs[0]['content'] == 'edge-dispatched target=codex fp=1:2' and rs[0]['labels'] == {'outcome': 'edge-dispatched'}, rs)
check('dispatch.log itself is unchanged in form', (collab / 'state/live/dispatch.log').read_text().rstrip('\n').endswith('\tedge-dispatched target=codex fp=1:2'))
n0 = len(records(collab)); p = site('write_baton_ledger 1:2 codex 1 100 5 armed; write_baton_ledger 1:2 codex 2 200 5 sent; clear_baton_ledger')
rs = new_records(n0)
check('baton-ledger writes journal the prior and the new row', [r['labels'].get('outcome') for r in rs] == ['ledger-armed', 'ledger-sent', 'ledger-cleared']
      and rs[0]['content'] == 'prior: \nnew: 1:2\tcodex\t1\t100\t5\tarmed' and rs[1]['content'] == 'prior: 1:2\tcodex\t1\t100\t5\tarmed\nnew: 1:2\tcodex\t2\t200\t5\tsent'
      and rs[2]['content'] == 'prior: 1:2\tcodex\t2\t200\t5\tsent\nnew: (cleared)', [r['content'] for r in rs])
(collab / 'HANDOFF.md').write_text('task_id: fx\nfrom: claude-code\nto: codex\nstatus: ready\nupdated: 2026-01-01T00:00:00Z\n')
n0 = len(records(collab)); p = site('write_presence_brief claude-code codex "a summary" presence 0 7:7 yes')
rs = new_records(n0)
check('a presence brief journals one presence record with the brief in full', len(rs) == 1 and rs[0]['kind'] == 'presence' and 'summary: a summary' in rs[0]['content'] and rs[0]['labels']['fingerprint'] == '7:7', (p.stderr, rs))
n0 = len(records(collab)); p = site('queue_prompt codex "queued body" 3:3 handoff handoff')
rs = new_records(n0)
check('queueing a prompt journals one queue record (queued) with the prompt', p.returncode == 0 and len(rs) == 1 and rs[0]['kind'] == 'queue' and rs[0]['labels']['queue_action'] == 'queued' and rs[0]['content'] == 'queued body', (p.stderr, rs))
check('the per-tick queue lock is not journaled', not any(r['kind'] == 'lock' for r in rs), rs)
n0 = len(records(collab)); p = site('acquire_instance_lock; release_instance_lock')
rs = new_records(n0)
check('the coordinator instance lock journals taken and released', [(r['kind'], r['labels']['lock_action']) for r in rs] == [('lock', 'taken'), ('lock', 'released')], rs)
STUBS = ('workflow_delivery_gate() { return 0; }; team_delivery_gate() { return 0; }; shutdown_active() { return 1; }; auto_input_enabled() { return 0; }\n'
         'resolve_agent_pane() { printf "%%1"; }; pane_looks_busy() { return 1; }; reserve_auto_send() { return 0; }; compact_prompts_enabled() { return 1; }\n'
         'pane_accepts_input() { return 0; }; tmux() { :; }; submit_claude_wake() { return 0; }\n')
n0 = len(records(collab)); p = site(STUBS + 'send_prompt_to_agent claude-code "direct body" "fixture" "handoff" 5:5 handoff; printf "rc=%s kind=%s" "$?" "$LAST_DELIVERY_KIND"', MERCURY_AUTO_INPUT='1')
rs = new_records(n0)
check('a pane delivery journals the inbox body and exactly one delivered compact wake', 'rc=0 kind=pane' in p.stdout and len(rs) == 2
      and [r['labels']['outcome'] for r in rs] == ['inbox-written', 'delivered'] and rs[0]['content'] == 'direct body'
      and rs[1]['content'].startswith('Mercury wake: read ' + rs[0]['labels']['path']) and rs[1]['labels']['wake_target'] == 'claude-code', (p.stdout, p.stderr, rs))
n0 = len(records(collab)); p = site('dispatch_log "x"', MERCURY_AUDIT='0')
check('with MERCURY_AUDIT=0 the write sites journal nothing', not new_records(n0), new_records(n0))
for r in records(collab): assert canon(r) == canon(json.loads(canon(r)))
check('every journal record written by the sites is a complete JSON object', all(set(r) >= {'schema', 'kind', 'ts', 'labels', 'content'} for r in records(collab)))
# ==== revision r1: codex J1-J6 ====
import signal
def bounded(args, extra=None, timeout=12):
    t0 = time.monotonic(); p = subprocess.Popen([str(a) for a in args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env(**(extra or {})), start_new_session=True)
    try: o, e = p.communicate(timeout=timeout); timed = False
    except subprocess.TimeoutExpired: timed = True; os.killpg(p.pid, signal.SIGKILL); o, e = p.communicate(timeout=3)
    return p.returncode, o.decode(errors='replace'), e.decode(errors='replace'), timed, time.monotonic() - t0
STRICT = 'set -euo pipefail; . "$1"; shift; audit_journal "$@"; printf REACHED; exit 7'
def pdir(name):
    c = tmp / name; (c / 'state/audit').mkdir(parents=True); os.chmod(c / 'state/audit', 0o700); return c
def jrows(c):
    out = []
    for l in journal(c).read_bytes().split(b'\n') if journal(c).exists() else []:
        if not l: continue
        try: out.append(json.loads(l))
        except ValueError: out.append({'invalid_line_bytes': len(l)})
    return out
# J1: failure reporting is bounded too
c = pdir('j1'); os.mkfifo(journal(c), 0o600); os.mkfifo(c / 'state/audit/journal-failures', 0o600)
rc, out, err, timed, dt = bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'x', 'outcome=y'])
check('J1 with both the journal and the failure counter unavailable (FIFOs), the caller continues within the bound', not timed and rc == 7 and out == 'REACHED' and dt < 7, (rc, out, err, timed, dt))
# J2: every path is pinned and every file is checked
c = tmp / 'j2-ancestor'; c.mkdir(); ext = tmp / 'j2-external-state'; ext.mkdir(mode=0o700); (c / 'state').symlink_to(ext, target_is_directory=True)
rc, out, err, timed, dt = bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'x'])
check('J2 a symlinked state ancestor cannot redirect the journal', rc == 7 and not (ext / 'audit').exists(), (rc, list(ext.iterdir())))
c = pdir('j2-counter-link'); ext = tmp / 'j2-outside-counter'; ext.write_bytes(b'PRESERVE'); os.chmod(ext, 0o600); os.link(ext, c / 'state/audit/journal-failures')
rc, out, err, timed, dt = bounded(['bash', '-c', STRICT, '_', lib, c, 'unknown-kind'])
check('J2 a hard-linked failure counter is never written through', rc == 7 and ext.read_bytes() == b'PRESERVE', ext.read_bytes())
c = pdir('j2-sidecar'); content = b'X' * 70000; payload = tmp / 'j2-payload'; payload.write_bytes(content)
cd = c / 'state/audit/journal-content'; cd.mkdir(mode=0o700); bad = cd / (hashlib.sha256(content).hexdigest() + '.bin'); bad.write_bytes(b'WRONG'); os.chmod(bad, 0o644)
rc, out, err, timed, dt = bounded(['bash', '-c', 'set -euo pipefail; . "$1"; audit_journal "$2" presence --content-file "$3"; printf REACHED', '_', lib, c, payload])
rs = jrows(c); side = cd / (rs[-1].get('content_file') or 'x').split('/')[-1] if rs else None
check('J2 a pre-existing sidecar with the wrong bytes is never referenced as the evidence', rs and side and side.exists() and side.read_bytes() == content and mode(side) == 0o600 and rs[-1]['content_sha256'] == hashlib.sha256(content).hexdigest(), (rs, side and side.exists() and side.stat().st_size))
check('J2 the mismatching sidecar is kept aside, not destroyed', any(f.read_bytes() == b'WRONG' for f in cd.iterdir()), [f.name for f in cd.iterdir()])
store = tmp / 'j2-dangling'; subprocess.run(['perl', str(store_pl), 'init', str(store)], check=True, env=env()); target = tmp / 'j2-outside-disabled'; (store / 'DISABLED').symlink_to(target)
rc, out, err, timed, dt = bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(store)})
check('J2 disable never follows a dangling DISABLED symlink', rc != 0 and not target.exists(), (rc, out, err, target.exists()))
real = tmp / 'j2-real-store'; subprocess.run(['perl', str(store_pl), 'init', str(real)], check=True, env=env()); alias = tmp / 'j2-store-link'; alias.symlink_to(real, target_is_directory=True)
rc, out, err, timed, dt = bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(alias)})
check('J2 a symlinked store is refused by the switch, as by the writer', rc != 0 and not (real / 'DISABLED').exists(), (rc, out, err))
# J3: framing survives a short append; the bound covers the whole record
mods = tmp / 'j3-mods'; mods.mkdir()
(mods / 'ShortJournal.pm').write_text(r"""package ShortJournal; use strict; use warnings; my $done = 0;
BEGIN { *CORE::GLOBAL::syswrite = sub (*$;$$) { my ($h, $buf, $len, $off) = @_; $len = length($buf) unless defined $len; $off //= 0; my $p = readlink('/proc/self/fd/' . fileno($h)) // '';
  if (!$done && $p =~ m{/journal[.]ndjson$}) { $done = 1; $len = int($len / 2) } return CORE::syswrite($h, $buf, $len, $off) } } 1;
""")
c = pdir('j3-short')
bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'first event'], {'PERL5LIB': str(mods), 'PERL5OPT': '-MShortJournal'})
bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'second event'])
rs = jrows(c)
check('J3 after a short append, the next record is still a complete, readable line', any(r.get('content') == 'second event' for r in rs), rs)
check('J3 the torn bytes are kept in the journal as evidence (one unreadable line) and counted', sum(1 for r in rs if 'invalid_line_bytes' in r) == 1 and failures(c) == 1, (rs, failures(c)))
c = pdir('j3-short-conc')
bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'torn'], {'PERL5LIB': str(mods), 'PERL5OPT': '-MShortJournal'})
ps = [subprocess.Popen(['bash', '-c', '. "$1"; for i in $(seq 1 20); do audit_journal "$2" mercury-dispatch --content "$3-$i"; done', '_', str(lib), str(c), t], env=env()) for t in ('P', 'Q')]
[p.wait() for p in ps]; rs = jrows(c)
check('J3 concurrent writers after a torn tail: every record is readable', sorted(r['content'] for r in rs if 'content' in r) == sorted(['%s-%d' % (t, i) for t in 'PQ' for i in range(1, 21)]), rs[:3])
c = pdir('j3-label'); rc, out, err, timed, dt = bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', 'outcome=' + 'L' * 70000])
lines = journal(c).read_bytes().split(b'\n')
check('J3 every journal line stays within 64 KiB, even with an oversized label', rc == 7 and all(len(l) + 1 <= 65536 for l in lines), [len(l) for l in lines])
r = jrows(c)[-1]; full = (c / 'state/audit' / r['record_file']).read_bytes() if r.get('record_file') and (c / 'state/audit' / r['record_file']).exists() else b''
check('J3 an oversized record is kept whole in a sidecar the journal line names by digest', full and json.loads(full)['labels']['outcome'] == 'L' * 70000 and r['record_sha256'] == hashlib.sha256(full).hexdigest() and r['record_bytes'] == len(full), r)
# J4: switch state and history stay reconcilable; default first use works
store = tmp / 'j4-store'
def aud(*a, **kw): return bounded([audit_bin, *a], {'MERCURY_AUDIT_STORE': str(store), **kw})
def actions(): return [json.loads(l)['action'] for l in (store / 'switches.ndjson').read_text().splitlines()]
aud('disable'); aud('enable'); log = store / 'switches.ndjson'; os.chmod(log, 0o644)
rc, out, err, timed, dt = aud('disable')
check('J4 a disable that cannot record its history fails, and does not turn capture off unrecorded', rc != 0 and not (store / 'DISABLED').exists(), (rc, err, (store / 'DISABLED').exists()))
os.chmod(log, 0o600); rc, out, err, timed, dt = aud('disable')
check('J4 the retried disable records the transition and turns capture off', rc == 0 and (store / 'DISABLED').is_file() and actions() == ['disable', 'enable', 'disable'], (rc, out, err, actions()))
(store / 'DISABLED').unlink()   # an off state lost outside the command: history says disable, marker gone
rc, out, err, timed, dt = aud('status'); check('J4 status reports a history that disagrees with the switch state', 'history' in out, out)
rc, out, err, timed, dt = aud('disable'); check('J4 disable repairs the state without a duplicate history line', rc == 0 and (store / 'DISABLED').is_file() and actions() == ['disable', 'enable', 'disable'], (out, actions()))
(store / 'switches.ndjson').write_text(''.join(json.dumps({'action': a, 'pid': 1, 'ts': '2026-10-03T00:00:00Z'}) + '\n' for a in ['disable', 'enable'])); os.chmod(store / 'switches.ndjson', 0o600)
rc, out, err, timed, dt = aud('disable'); check('J4 an off marker without its history line is reconciled by recording it', rc == 0 and actions() == ['disable', 'enable', 'disable'], (out, actions()))
check('J4 the message names the audit journal, not all of Mercury', 'audit journal' in out or 'already off' in out, out)
fresh_home = tmp / 'j4-fresh-home'; fresh_home.mkdir()
p = subprocess.run([str(audit_bin), 'disable'], capture_output=True, text=True, env={'HOME': str(fresh_home), 'PATH': os.environ['PATH'], 'LANG': 'C.UTF-8'})
dflt = fresh_home / '.local/share/mercury/audit'
check('J4 the default store is created on first use, with private parents', p.returncode == 0 and (dflt / 'DISABLED').is_file() and mode(dflt) == 0o700 and mode(dflt.parent) == 0o700, (p.returncode, p.stdout, p.stderr))
# J5: every queue removal is recorded once, with its reason
def qsite(c, body, **kw):
    pre = 'set -u; source "$1" >/dev/null 2>&1; LIVE_SELF_DIR="$2"; m_emit() { :; }; mkdir -p "$LIVE_DIR"\n'
    return subprocess.run(['bash', '-c', pre + body, '_', str(region / 'live-functions.sh'), str(src/'bin')], capture_output=True, text=True,
                          env=env(MERCURY_HOME=str(c), MERCURY_COLLAB=str(c), MERCURY_LIVE_DIR=str(c / 'state/live'), MERCURY_LAUNCH_ID='l-q', MERCURY_AUDIT_STORE=str(tmp / 'unused-store'), **kw), timeout=60)
for name, cap, transport, wf, over, want in [
    ('stale handoff', 'handoff', 'handoff', 1, 'queued_handoff_changed() { return 0; };', ('dropped', 'stale-handoff')),
    ('superseded presence', 'presence:fx', 'presence', 1, 'current_actionable_handoff_targets() { return 0; };', ('dropped', 'superseded-by-handoff')),
    ('routine default suppressed', 'default', 'default', 0, '', ('dropped', 'routine-wake-suppressed')),
    ('recorded in inbox', 'handoff', 'handoff', 1, 'send_prompt_to_agent() { LAST_INBOX_FILE=fx; return 4; };', ('drained', 'recorded-in-inbox')),
    ('assignment suppressed', 'handoff', 'handoff', 1, 'send_prompt_to_agent() { return 5; };', ('dropped', 'assignment-suppressed')),
    ('at cap', 'handoff', 'handoff', 1, 'send_prompt_to_agent() { return 3; };', ('dropped', 'at-cap')),
    ('delivered', 'handoff', 'handoff', 1, 'send_prompt_to_agent() { LAST_INBOX_FILE=""; return 0; };', ('drained', 'delivered'))]:
    c = tmp / ('j5-' + name.replace(' ', '-')); (c / 'state/live').mkdir(parents=True)
    wfs = 'workflow_enabled() { return %d; };' % wf
    p = qsite(c, wfs + ' queue_prompt codex "queued body" 3:3 ' + cap + ' ' + transport); assert p.returncode == 0, p.stderr
    pending=(c/'state/live'/('queued-codex-l-q.prompts' if wf==0 else 'queued-codex.prompts')).read_text().rstrip('\n')
    n = len(records(c))
    p = qsite(c, 'shutdown_active() { return 1; }; ' + wfs + ' current_actionable_handoff_targets() { return 1; }; queued_handoff_changed() { return 1; }; ' + over
              + ' flush_agent_queue codex; printf "remaining=%s" "$(wc -c < "$(queue_file codex)")"')
    rs = [r for r in records(c)[n:] if r['kind'] == 'queue']
    check('J5 a queue removal (%s) is recorded exactly once with its reason and item' % name, 'remaining=0' in p.stdout and len(rs) == 1
          and (rs[0]['labels']['queue_action'], rs[0]['labels']['outcome']) == want and rs[0]['labels']['fingerprint'] == '3:3' and rs[0]['content'] == pending, (p.stdout, p.stderr, rs))
c = tmp / 'j5-replace'; (c / 'state/live').mkdir(parents=True)
qsite(c, 'workflow_enabled() { return 1; }; queue_prompt codex "team one" 1:1 team:1:review default; queue_prompt codex "team two" 2:2 team:1:review default')
rs = [r for r in records(c) if r['kind'] == 'queue']
tuple_token=(c/'state/live/queued-codex.prompts').read_text().split('\t')[3]
check('J5 a coalescing enqueue records the replaced item as dropped (replaced) and the new one as queued', [(r['labels']['queue_action'], r['labels'].get('outcome')) for r in rs] == [('queued', None), ('dropped', 'replaced'), ('queued', None)]
      and rs[1]['content'] == '1:1\tteam:1:review\tdefault\t'+tuple_token+'\tteam one', [(r['labels'], r['content']) for r in rs])
# J6: presence briefs are recorded byte for byte
c = tmp / 'j6'; (c / 'state/live').mkdir(parents=True); (c / 'HANDOFF.md').write_text('task_id: fx\nfrom: claude-code\nto: codex\nstatus: ready\nupdated: fx\n')
p = qsite(c, 'write_presence_brief claude-code codex "synthetic summary" presence 0 7:7 yes; presence_file claude-code')
f = Path(p.stdout.strip()); r = ([x for x in records(c) if x['kind'] == 'presence'] or [{'content': '', 'content_sha256': ''}])[-1]
check('J6 a presence brief is recorded byte for byte, final newline included', f.read_bytes() == r['content'].encode() and r['content_sha256'] == hashlib.sha256(f.read_bytes()).hexdigest(), (len(f.read_bytes()), len(r['content'].encode())))
# r1 survivors: a crash-torn tail, a failing switch-log write, and a symlinked store reached without init
c = pdir('j3-crash-torn'); journal(c).write_bytes(b'{"kind":"mercury-dispatch","torn'); os.chmod(journal(c), 0o600)
bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'after crash'])
rs = jrows(c)
check('J3 a tail torn by a crashed writer is kept, and the next record is its own readable line', any(r.get('content') == 'after crash' for r in rs) and journal(c).read_bytes().startswith(b'{"kind":"mercury-dispatch","torn\n'), journal(c).read_bytes()[:80])
(mods / 'FailSwitchLog.pm').write_text(r"""package FailSwitchLog; use strict; use warnings;
BEGIN { *CORE::GLOBAL::syswrite = sub (*$;$$) { my ($h, $buf, $len, $off) = @_; my $p = readlink('/proc/self/fd/' . fileno($h)) // '';
  if ($p =~ m{/switches[.]ndjson$}) { $! = 28; return undef } return CORE::syswrite($h, $buf, defined $len ? $len : length $buf, $off // 0) } } 1;
""")
store = tmp / 'j4-writefail'
rc, out, err, timed, dt = bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(store), 'PERL5LIB': str(mods), 'PERL5OPT': '-MFailSwitchLog'})
check('J4 a disable whose history write fails leaves capture on', rc != 0 and not (store / 'DISABLED').exists(), (rc, out, err))
rc, out, err, timed, dt = bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(store)})
check('J4 the retry records the disable and turns capture off', rc == 0 and (store / 'DISABLED').is_file() and [json.loads(l)['action'] for l in (store / 'switches.ndjson').read_text().splitlines()] == ['disable'], (rc, out, err))
real = tmp / 'j2-real-off'; bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(real)}); alias = tmp / 'j2-off-link'; alias.symlink_to(real, target_is_directory=True)
rc, out, err, timed, dt = bounded([audit_bin, 'enable'], {'MERCURY_AUDIT_STORE': str(alias)})
check('J2 enable through a symlinked store is refused and changes nothing', rc != 0 and (real / 'DISABLED').is_file(), (rc, out, err))
# an append still in progress (modeled: one writer's append split in two with a pause) is never interleaved or
# mistaken for a torn tail by a second producer: the boundary check and the append are serialized
(mods / 'SlowJournal.pm').write_text(r"""package SlowJournal; use strict; use warnings; my $done = 0;
BEGIN { *CORE::GLOBAL::syswrite = sub (*$;$$) { my ($h, $buf, $len, $off) = @_; $len = length($buf) unless defined $len; $off //= 0; my $p = readlink('/proc/self/fd/' . fileno($h)) // '';
  if (!$done && $p =~ m{/journal[.]ndjson$} && $len > 2) { $done = 1; my $half = int($len / 2); my $a = CORE::syswrite($h, $buf, $half, $off); select undef, undef, undef, 1.5; my $b = CORE::syswrite($h, $buf, $len - $half, $off + $half); return $a + $b }
  return CORE::syswrite($h, $buf, $len, $off) } } 1;
""")
c = pdir('j3-inprogress')
slow = subprocess.Popen(['bash', '-c', STRICT, '_', str(lib), str(c), 'mercury-dispatch', '--content', 'slow one'], env=env(PERL5LIB=str(mods), PERL5OPT='-MSlowJournal'), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(0.5)
bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'fast one']); slow.wait(timeout=20)
raw = journal(c).read_bytes()
check('J3 a second producer waits for an append in progress: two whole lines, no blank line', raw.count(b'\n') == 2 and sorted(json.loads(l)['content'] for l in raw.splitlines()) == ['fast one', 'slow one'], raw[:200])
# ==== revision r2: codex J4-R1, J5-R1, J7, J8 ====
import fcntl
# J4-R1: only complete, valid switch-history records are authority; torn ones are kept, terminated and reported
(mods / 'ShortSwitchLog.pm').write_text(r"""package ShortSwitchLog; use strict; use warnings; my $done = 0;
BEGIN { *CORE::GLOBAL::syswrite = sub (*$;$$) { my ($h, $buf, $len, $off) = @_; $len = length($buf) unless defined $len; $off //= 0; my $p = readlink('/proc/self/fd/' . fileno($h)) // '';
  if (!$done && $p =~ m{/switches[.]ndjson$}) { $done = 1; my $cut = index($buf, ',') + 1; return CORE::syswrite($h, $buf, $cut, $off) } return CORE::syswrite($h, $buf, $len, $off) } } 1;
""")
def sw_lines(st): return (st / 'switches.ndjson').read_bytes().split(b'\n')
def sw_valid(st):
    out = []
    for l in sw_lines(st):
        try: out.append(json.loads(l)['action'])
        except (ValueError, KeyError): pass
    return out
st = tmp / 'j4r1-disable'
rc, out, err, timed, dt = bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(st), 'PERL5LIB': str(mods), 'PERL5OPT': '-MShortSwitchLog'})
check('J4-R1 a disable whose history write is torn fails, leaves capture on, and keeps the fragment (terminated where possible)', rc != 0 and not (st / 'DISABLED').exists() and (st / 'switches.ndjson').read_bytes() in (b'{"action":"disable",', b'{"action":"disable",\n'), (rc, err, (st / 'switches.ndjson').read_bytes()))
rc, out, err, timed, dt = bounded([audit_bin, 'status'], {'MERCURY_AUDIT_STORE': str(st)})
check('J4-R1 status reports damaged switch history', 'damaged' in out, out)
rc, out, err, timed, dt = bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(st)})
ls = sw_lines(st)
check('J4-R1 the retry keeps the torn bytes as their own line and records a complete disable', rc == 0 and (st / 'DISABLED').is_file() and ls[0] == b'{"action":"disable",' and sw_valid(st) == ['disable'] and ls[-1] == b'', (rc, out, err, ls))
st = tmp / 'j4r1-enable'; bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(st)})
rc, out, err, timed, dt = bounded([audit_bin, 'enable'], {'MERCURY_AUDIT_STORE': str(st), 'PERL5LIB': str(mods), 'PERL5OPT': '-MShortSwitchLog'})
check('J4-R1 an enable whose history write is torn fails and leaves capture off', rc != 0 and (st / 'DISABLED').is_file(), (rc, err))
rc, out, err, timed, dt = bounded([audit_bin, 'enable'], {'MERCURY_AUDIT_STORE': str(st)})
check('J4-R1 the retried enable is a complete record on its own line, never concatenated to the fragment', rc == 0 and not (st / 'DISABLED').exists() and sw_valid(st) == ['disable', 'enable'] and b'{"action":"enable",' in sw_lines(st), (rc, out, err, sw_lines(st)))
rc, out, err, timed, dt = bounded([audit_bin, 'status'], {'MERCURY_AUDIT_STORE': str(st)})
check('J4-R1 status still reports the retained damaged line', 'damaged' in out and 'audit: on' in out, out)
st = tmp / 'j4r1-crash'; bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(st)}); bounded([audit_bin, 'enable'], {'MERCURY_AUDIT_STORE': str(st)})
with open(st / 'switches.ndjson', 'ab') as f: f.write(b'{"action":"disable","pid":9,"ts":"2026')   # a crash mid-append, no marker
rc, out, err, timed, dt = bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(st)})
check('J4-R1 after a crash-torn history line, disable records a complete transition', rc == 0 and (st / 'DISABLED').is_file() and sw_valid(st) == ['disable', 'enable', 'disable'], (rc, out, err, sw_lines(st)))
# J5-R1: empty queue fields keep their place
c = tmp / 'j5r1'; (c / 'state/live').mkdir(parents=True)
qsite(c, 'workflow_enabled() { return 1; }; queue_prompt codex "queued body"')   # defaults: fingerprint -, empty cap key, transport default
pending=(c/'state/live/queued-codex.prompts').read_text().rstrip('\n')
n = len(records(c))
p = qsite(c, 'shutdown_active() { return 1; }; workflow_enabled() { return 1; }; current_actionable_handoff_targets() { return 1; }; queued_handoff_changed() { return 1; }; '
          'send_prompt_to_agent() { LAST_INBOX_FILE=""; return 0; }; flush_agent_queue codex')
rs = [r for r in records(c)[n:] if r['kind'] == 'queue']
check('J5-R1 an empty cap key stays empty in the removal labels; the prompt stays whole', len(rs) == 1 and rs[0]['labels']['fingerprint'] == '-' and rs[0]['labels']['cap_key'] == ''
      and rs[0]['labels']['transport'] == 'default' and rs[0]['content'] == pending and pending.split('\t',4)[4] == 'queued body', rs)
c = tmp / 'j5r1-tabs'; (c / 'state/live').mkdir(parents=True)
qsite(c, 'workflow_enabled() { return 0; }; queue_prompt codex "body\twith tab" 4:4 "" handoff; queue_prompt codex "second" 4:4 "" handoff')
rs = [r for r in records(c) if r['kind'] == 'queue']
tuple_token=(c/'state/live/queued-codex-l-q.prompts').read_text().split('\t')[3]
check('J5-R1 a coalesced entry with an empty cap key and a tab in its prompt keeps every field', [(r['labels']['queue_action'], r['labels'].get('outcome')) for r in rs] == [('queued', None), ('dropped', 'replaced'), ('queued', None)]
      and rs[1]['labels']['cap_key'] == '' and rs[1]['labels']['transport'] == 'handoff' and rs[1]['content'] == '4:4\t\thandoff\t'+tuple_token+'\tbody\twith tab', [(r['labels'], r['content']) for r in rs])
# J7: concurrent first use: a directory another producer just created is reopened and checked, not a failure
(mods / 'PauseMkdir.pm').write_text(r"""package PauseMkdir; use strict; use warnings; my %done;
BEGIN { *CORE::GLOBAL::mkdir = sub { my ($d, $m) = @_; if ($d eq $ENV{PAUSE_AT} && !$done{$d}++) { open my $r, '>', $ENV{PROBE_READY} or die; close $r; my $n = 0; while (!-e $ENV{PROBE_RELEASE}) { select undef, undef, undef, 0.01; last if ++$n > 1500 } }
  return CORE::mkdir($d, defined $m ? $m : 0777) } } 1;
""")
for comp, setup in (('state', lambda c: None), ('audit', lambda c: (c / 'state').mkdir()), ('journal-content', lambda c: ((c / 'state/audit').mkdir(parents=True), os.chmod(c / 'state/audit', 0o700)))):
    c = tmp / ('j7-' + comp); c.mkdir(); setup(c)
    ready = tmp / ('j7-ready-' + comp); release = tmp / ('j7-release-' + comp)
    big_args = ['--content-file', str(tmp / 'j7-big')] if comp == 'journal-content' else ['--content', 'A']
    (tmp / 'j7-big').write_bytes(b'A' * 70000)
    pa = subprocess.Popen(['bash', '-c', STRICT, '_', str(lib), str(c), 'mercury-dispatch', *big_args], env=env(PERL5LIB=str(mods), PERL5OPT='-MPauseMkdir', PAUSE_AT=comp, PROBE_READY=str(ready), PROBE_RELEASE=str(release)), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    t0 = time.monotonic()
    while not ready.exists() and time.monotonic() - t0 < 10: time.sleep(0.01)
    rb = bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', *(['--content-file', str(tmp / 'j7-big')] if comp == 'journal-content' else ['--content', 'B'])])
    release.write_text('go'); oa, ea = pa.communicate(timeout=20)
    rs = jrows(c)
    check('J7 two first-use producers racing to create %s both record (no silent loss)' % comp, ready.exists() and pa.returncode == 7 and rb[0] == 7 and len(rs) == 2 and failures(c) == 0, (ready.exists(), pa.returncode, rb[:3], rs, failures(c)))
# J8: a producer that cannot get the journal lock in time fails observably, before the hard deadline
c = pdir('j8'); bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'seed'])
with open(journal(c), 'r+b') as hold:
    fcntl.flock(hold, fcntl.LOCK_EX)
    rc, out, err, timed, dt = bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'contended'])
check('J8 under a held journal lock the caller continues before the deadline', rc == 7 and out == 'REACHED' and dt < 5, (rc, out, dt))
check('J8 the lost capture is recorded durably as a failure for the collector', failures(c) == 1 and [r['content'] for r in jrows(c)] == ['seed'], (failures(c), jrows(c)))
bounded(['bash', '-c', STRICT, '_', lib, c, 'mercury-dispatch', '--content', 'later'])
check('J8 after the lock is released, capture continues', [r['content'] for r in jrows(c)] == ['seed', 'later'], jrows(c))
# ==== revision r3: codex J4-R2 — recovered history is made durable before the switch changes ====
(mods / 'FailHistorySync.pm').write_text(r"""package FailHistorySync; use strict; use warnings; use IO::Handle; no warnings 'redefine'; my $orig = \&IO::Handle::sync;
*IO::Handle::sync = sub { my ($h) = @_; my $p = readlink('/proc/self/fd/' . fileno($h)) // '';
  if ($p =~ m{/switches[.]ndjson$}) { open my $l, '>>', $ENV{SYNC_LOG} or die; print {$l} "sync\n"; close $l;
    my $n = -s $ENV{SYNC_LOG}; if (!defined $ENV{FAIL_SYNCS} || $n / 5 <= $ENV{FAIL_SYNCS}) { $! = 5; return undef } }
  return $orig->(@_) }; 1;
""")
def syncs(f): return f.read_text().count('sync') if f.exists() else 0
for name, fails in (('transient', '1'), ('persistent', None)):
    st = tmp / ('j4r2-' + name); slog = tmp / ('j4r2-' + name + '.log')
    ex = {'MERCURY_AUDIT_STORE': str(st), 'PERL5LIB': str(mods), 'PERL5OPT': '-MFailHistorySync', 'SYNC_LOG': str(slog)}
    if fails: ex['FAIL_SYNCS'] = fails
    rc, out, err, timed, dt = bounded([audit_bin, 'disable'], ex)
    check('J4-R2 (%s) a disable whose history cannot be synced fails and stays on' % name, rc != 0 and not (st / 'DISABLED').exists() and syncs(slog) == 1, (rc, err, syncs(slog)))
    rc, out, err, timed, dt = bounded([audit_bin, 'disable'], ex)
    if fails:
        check('J4-R2 (transient) the retry syncs the recovered history, then turns capture off', rc == 0 and (st / 'DISABLED').is_file() and syncs(slog) >= 2, (rc, out, err, syncs(slog)))
    else:
        check('J4-R2 (persistent) the retry attempts the sync again, fails, and capture stays on', rc != 0 and not (st / 'DISABLED').exists() and syncs(slog) >= 2, (rc, out, err, syncs(slog)))
st = tmp / 'j4r2-enable'; slog = tmp / 'j4r2-enable.log'; bounded([audit_bin, 'disable'], {'MERCURY_AUDIT_STORE': str(st)})
ex = {'MERCURY_AUDIT_STORE': str(st), 'PERL5LIB': str(mods), 'PERL5OPT': '-MFailHistorySync', 'SYNC_LOG': str(slog), 'FAIL_SYNCS': '1'}
rc, out, err, timed, dt = bounded([audit_bin, 'enable'], ex)
check('J4-R2 an enable whose history cannot be synced fails and stays off', rc != 0 and (st / 'DISABLED').is_file(), (rc, err))
rc, out, err, timed, dt = bounded([audit_bin, 'enable'], ex)
check('J4-R2 the retried enable syncs the recovered history, then turns capture on', rc == 0 and not (st / 'DISABLED').exists() and syncs(slog) >= 2, (rc, out, err, syncs(slog)))
# ==== revision r4: codex J4-R3 — the history's directory entry is durable before the switch changes ====
(mods / 'TraceSync.pm').write_text(r"""package TraceSync; use strict; use warnings; use IO::Handle; no warnings 'redefine'; my $orig = \&IO::Handle::sync; my %n;
*IO::Handle::sync = sub { my ($h) = @_; my $p = readlink('/proc/self/fd/' . fileno($h)) // ''; my $what = $p =~ m{/switches[.]ndjson$} ? 'file' : $p eq $ENV{STORE_DIR} ? 'dir' : 'other';
  my $marker = -e "$ENV{STORE_DIR}/DISABLED" ? 1 : 0; open my $l, '>>', $ENV{SYNC_TRACE} or die; print {$l} "$what $marker\n"; close $l;
  if (($ENV{FAIL_SYNC} // '') eq $what && ++$n{$what} <= ($ENV{FAIL_TIMES} // 99)) { $! = 5; return undef }
  return $orig->(@_) }; 1;
""")
def trace(f): return [tuple(l.split()) for l in f.read_text().splitlines()] if f.exists() else []
def traced(st, tag, *args, **kw):
    tr = tmp / ('trace-' + tag)
    ex = {'MERCURY_AUDIT_STORE': str(st), 'PERL5LIB': str(mods), 'PERL5OPT': '-MTraceSync', 'SYNC_TRACE': str(tr), 'STORE_DIR': str(st)}; ex.update(kw)
    return bounded([audit_bin, *args], ex), trace(tr)
st = tmp / 'j4r3-fresh'; subprocess.run(['perl', str(store_pl), 'init', str(st)], check=True, env=env())
(rc, out, err, *_), tr = traced(st, 'fresh', 'disable')
sw = [t for t in tr if t[0] in ('file', 'dir')]
check('J4-R3 a first disable syncs the new history file and then its folder, both before DISABLED exists', rc == 0 and (st / 'DISABLED').is_file() and sw[:2] == [('file', '0'), ('dir', '0')], (rc, err, tr))
st = tmp / 'j4r3-fresh-dirfail'; subprocess.run(['perl', str(store_pl), 'init', str(st)], check=True, env=env())
(rc, out, err, *_), tr = traced(st, 'fresh-dirfail', 'disable', FAIL_SYNC='dir')
check('J4-R3 a first disable whose folder sync fails stops before DISABLED, with an error', rc != 0 and not (st / 'DISABLED').exists() and 'durable' in err, (rc, err, tr))
st = tmp / 'j4r3-recovered'; subprocess.run(['perl', str(store_pl), 'init', str(st)], check=True, env=env())
traced(st, 'rec-1', 'disable', FAIL_SYNC='file')
(rc, out, err, *_), tr = traced(st, 'rec-2', 'disable', FAIL_SYNC='dir')
check('J4-R3 a recovered disable whose folder sync fails stops before DISABLED', rc != 0 and not (st / 'DISABLED').exists(), (rc, err, tr))
(rc, out, err, *_), tr = traced(st, 'rec-3', 'disable')
sw = [t for t in tr if t[0] in ('file', 'dir')]
check('J4-R3 a recovered disable syncs the file and then the folder before DISABLED, then disables', rc == 0 and (st / 'DISABLED').is_file() and sw[:2] == [('file', '0'), ('dir', '0')], (rc, err, tr))
(rc, out, err, *_), tr = traced(st, 'rec-4', 'enable', FAIL_SYNC='dir')
check('J4-R3 an enable whose folder sync fails stops with capture still off', rc != 0 and (st / 'DISABLED').is_file(), (rc, err, tr))
print(str(passed) + ' passed, 0 failed')
shutil.rmtree(tmp, ignore_errors=True)
