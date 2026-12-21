# 2026-12-11 — protocol_version: 1: agentchange S2d-4 — activation: the launcher's begin-launch, per-pane binding, the
# vocabulary boundary before activation, the older-coordinator gate, and the older-launcher proofs.
"""Plan: notes/claude-code/20261208-agentchange-s2d4-plan.md + -plan-r2.md + -plan-r3.md. Hermetic: a disposable HOME
with a real `mercury-init --layout v2` home, a tmux shim recording every pane command (no real tmux server), stub
agents (a Codex stub that answers `debug prompt-input`), a private audit store. argv: SOURCE_ROOT.
Older-app cases use MERCURY_TEST_OLD_APP (read-only; skipped with a named reason when unset)."""
import json, os, shlex, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]).resolve(); MERC = src/'bin/mercury'; TEAM = src/'packaging/team.pl'; STORE_PL = src/'packaging/audit/store.pl'
OLD = os.environ.get('MERCURY_TEST_OLD_APP', '')
T = Path(tempfile.mkdtemp(prefix='mercury-activation-')); H = T/'home'; H.mkdir(); HR = H/'.mercury'; P = HR/'projects'
STORE = T/'audit-store'
passed = failed = skipped = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-1200:], flush=True)
def skip(label, why):
    global skipped; skipped += 1; print(f'SKIP {label} ({why})', flush=True)

SHIM = T/'shim'; SHIM.mkdir()
(SHIM/'tmux').write_text(r'''#!/usr/bin/env bash
printf '%s\n' "$*" >> "${MTEST_TMUX_CALLS:-/dev/null}"
if [ "${1:-}" = respawn-pane ]; then printf '%s\n' "$5" | sed -n '2p' >> "${MTEST_SK:-/dev/null}"; exit 0; fi
case "${1:-}" in
  has-session) exit "${MTEST_HAS_SESSION:-1}" ;;
  new-session) if [ "${MTEST_NS_FAIL:-0}" = 1 ]; then echo 'new-session refused (test)' >&2; exit 1; fi; echo '%0 $0' ;;
  split-window) n="$(cat "$MTEST_SPLIT" 2>/dev/null || echo 1)"; echo "%$n"; echo $((n+1)) > "$MTEST_SPLIT" ;;
  show-environment) if [ -n "${MTEST_SESSION_ENV:-}" ] && [ "${2:-}" = -t ]; then cat "$MTEST_SESSION_ENV"; exit 0; fi; exit 1 ;;
  display-message) echo 40 ;;
  -V) echo 'tmux 3.4' ;;
esac
exit 0
''')
# Codex stub: `debug prompt-input` renders a base developer message plus the -c developer_instructions value, so the
# launcher's renderer resolves ("none"); with MTEST_CODEX_RENDER_FAIL=1 it fails (renderer-failure route).
(SHIM/'codex-stub').write_text(r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
if 'debug' in a and 'prompt-input' in a:
    if os.environ.get('MTEST_CODEX_RENDER_FAIL') == '1': sys.exit(3)
    msgs = [{'role': 'developer', 'content': [{'type': 'input_text', 'text': 'base'}]}]
    for i, x in enumerate(a):
        if x == '-c' and i + 1 < len(a) and a[i+1].startswith('developer_instructions='):
            v = a[i+1].split('=', 1)[1]
            if v.startswith('"') and v.endswith('"'): v = v[1:-1]
            msgs.append({'role': 'developer', 'content': [{'type': 'input_text', 'text': v}]})
    print(json.dumps(msgs)); sys.exit(0)
sys.exit(0)
''')
for f in ('tmux', 'codex-stub'): os.chmod(SHIM/f, 0o755)
BASE = dict(HOME=str(H), USER='tester', PATH=f'{SHIM}:{os.environ["PATH"]}', LANG='C.UTF-8', TMPDIR=str(T), MERCURY_DISABLE_LOCAL_PROFILE='1',
            MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN=str(SHIM/'codex-stub'),
            MERCURY_LIVE_BIN='/bin/true', MERCURY_ATTACH='0', MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='0', MERCURY_AUDIT_STORE=str(STORE),
            MERCURY_PROJECTS_FILE=str(T/'no-registry.tsv'), MERCURY_LOCK_WAIT_SECONDS='5', MERCURY_IDENTITY_RENDER_TIMEOUT='5')
def run(*a, env=None, timeout=120):
    return subprocess.run(list(map(str, a)), env=dict(BASE, **(env or {})), capture_output=True, text=True, timeout=timeout)
p = run('bash', src/'bin/mercury-init', HR, '--layout', 'v2')
if p.returncode != 0: print('FATAL init', p.stdout, p.stderr); sys.exit(1)

def mkrecord(pid, name, repo, state='ready'):
    d = P/pid; d.mkdir(parents=True, exist_ok=True); Path(repo).mkdir(parents=True, exist_ok=True)
    (d/'project.md').write_text(f'protocol_version: 1\nrecord: project\nproject_id: {pid}\nproject_name: {name}\nstate: {state}\nrepo_dir: {repo}\n'
                                f'created: 2026-12-01T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-01T00:00:00Z\n\n# Project Brief: {name}\n')
    return d
class L:
    def __init__(s, tag, args, env): s.tag, s.args, s.env = tag, args, env
def launch(tag, *args, env=None):
    w = T/'l'/tag; w.mkdir(parents=True, exist_ok=True)
    for f in ('calls', 'sk'): (w/f).write_text('')
    (w/'split').write_text('1')
    e = dict(MTEST_TMUX_CALLS=str(w/'calls'), MTEST_SK=str(w/'sk'), MTEST_SPLIT=str(w/'split'), **(env or {}))
    r = run('bash', MERC, *args, env=e, timeout=180)
    r.sk = [l for l in (w/'sk').read_text().splitlines()]; r.calls = (w/'calls').read_text().splitlines()
    return r
def argv_of(cmd):
    if '&& exec env ' in cmd: cmd = cmd.split('&& exec env ', 1)[1]
    elif cmd.startswith('env '): cmd = cmd[4:]
    return shlex.split(cmd)
def assigns(argv):
    out = {}
    for x in argv:
        if '=' in x and x.split('=', 1)[0].replace('_', '').isalnum() and x.split('=', 1)[0].isupper(): out.setdefault(x.split('=', 1)[0], x.split('=', 1)[1])
    return out
def pane(r, n): return argv_of(r.sk[n]) if len(r.sk) > n else []
def penv(r, n): return assigns(pane(r, n))
def flag_value(argv, flag):
    for i, x in enumerate(argv):
        if x == flag and i + 1 < len(argv): return argv[i+1]
    return None
def codex_instr(argv):
    for i, x in enumerate(argv):
        if x == '-c' and i + 1 < len(argv) and argv[i+1].startswith('developer_instructions='): return argv[i+1]
    return None
def jread(p):
    try: return json.loads(Path(p).read_text())
    except Exception: return None
def events(store=STORE):
    out = []
    for f in sorted((store/'events').rglob('*.ndjson')) if (store/'events').exists() else []:
        out += [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
    return out
def boundary(store=STORE):
    r = run('perl', STORE_PL, 'vocabulary-boundary', store)
    try: return json.loads(r.stdout).get('event_id')
    except Exception: return None
def snap(d):
    d = Path(d); return {str(x.relative_to(d)): x.read_bytes() for x in sorted(d.rglob('*')) if x.is_file() and not x.name.endswith('.lock') and '/live/' not in '/' + str(x.relative_to(d)) + '/'} if d.exists() else None
def bline(p, n): return f'MERCURY binding: participant={p} incarnation={n}'
def count_lines(text, line): return sum(1 for l in (text or '').replace('\\n', '\n').split('\n') if l == line)
def menu_index(pid):   # the --select number whose dry run selects projects/<pid>
    for i in range(3, 60):
        r = run('bash', MERC, '--select', str(i), '--dry-run'); o = r.stdout + r.stderr
        if 'out of range' in o: return None
        if f'collab={P}/{pid} ' in o: return str(i)
    print(f'FATAL: no menu entry selects {pid}'); sys.exit(1)

