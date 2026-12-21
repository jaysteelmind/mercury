# 2026-12-09 — protocol_version: 1: agentchange S2d-2b — lifecycle (shutdown/document save) requests are seat-keyed.
"""schema 2: seats.{left,right}.{participant,pane,pid,incarnation}. A legacy request (claude_pane/codex_pane/
claude_pid/codex_pid, no schema) is read as left=claude-code, right=codex — the participants it was recorded
for, never today's roster — and rewritten canonically on the next write with every other field verbatim.
Both forms at once, or an invalid seat record, are refused. Agent arguments must be a participant recorded in
the request. Real home + project; no tmux. argv: SOURCE_ROOT"""
import json, subprocess, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-800:], flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-sdroster-') as td:
    h = Path(td)
    env = dict(HOME=td, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', MERCURY_DISABLE_LOCAL_PROFILE='1',
               MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def run(*args, extra=None):
        return subprocess.run(list(args), env={**env, **(extra or {})}, capture_output=True, text=True, timeout=60, cwd=td)
    assert run('bash', str(src/'bin/mercury'), 'init', str(h/'.mercury')).returncode == 0
    (h/'repo').mkdir()
    assert run('bash', str(src/'bin/mercury'), 'add-project', 'Sd', str(h/'repo')).returncode == 0
    c = next(x for x in (h/'.mercury/projects').iterdir() if x.name != 'mercury'); pid = c.name
    (c/'state/live').mkdir(parents=True, exist_ok=True)
    sf = c/'state/live/shutdown.json'
    base = {'protocol_version': 1, 'purpose': 'documents', 'project_id': pid, 'collab': str(c), 'app': str(src), 'session': 's',
            'launch_id': 'l-one', 'socket': '/tmp/x', 'request_id': 'r-1', 'phase': 'starting', 'lead': 'claude-code',
            'team_revision': 1, 'acks': {}, 'interrupts': {'codex': 5}, 'expires': 1234}
    legacy = {**base, 'claude_pane': '%1', 'codex_pane': '%2', 'claude_pid': '11', 'codex_pid': '22'}
    sd = lambda *a: run('perl', str(src/'bin/mercury-shutdown'), a[0], str(c), pid, *a[1:])
    sf.write_text(json.dumps(legacy)); raw = sf.read_bytes()
    p = sd('status', 'r-1'); s = json.loads(p.stdout) if p.returncode == 0 else {}
    seats = s.get('seats', {})
    check('SH1-legacy-request-read-as-recorded-seats',
          seats.get('left', {}).get('participant') == 'claude-code' and seats.get('left', {}).get('pane') == '%1' and seats.get('left', {}).get('pid') == '11'
          and seats.get('right', {}).get('participant') == 'codex' and seats.get('right', {}).get('pane') == '%2' and seats.get('right', {}).get('pid') == '22'
          and 'claude_pane' not in s and s.get('interrupts') == {'codex': 5} and s.get('expires') == 1234, p.stdout + p.stderr)
    check('SH1-read-does-not-rewrite', sf.read_bytes() == raw)
    sf.write_text(json.dumps({**legacy, 'schema': 2, 'seats': {'left': {'participant': 'alpha', 'pane': '%1', 'pid': '11', 'incarnation': 1},
                                                                  'right': {'participant': 'zeta', 'pane': '%2', 'pid': '22', 'incarnation': 1}}}))
    check('SH2-both-forms-refused', sd('status', 'r-1').returncode != 0)
    good = {**base, 'schema': 2, 'lead': 'alpha', 'seats': {'left': {'participant': 'alpha', 'pane': '%1', 'pid': '11', 'incarnation': 1},
                                                             'right': {'participant': 'zeta', 'pane': '%2', 'pid': '22', 'incarnation': 1}}}
    bad = []
    for name, mut in (('missing-seat', lambda s: s['seats'].pop('right')), ('bad-pane', lambda s: s['seats']['left'].__setitem__('pane', 'x')),
                      ('same-participant', lambda s: s['seats']['right'].__setitem__('participant', 'alpha')),
                      ('unknown-key', lambda s: s['seats']['left'].__setitem__('extra', 1)), ('no-schema-no-legacy', lambda s: s.pop('schema'))):
        st = json.loads(json.dumps(good)); mut(st); sf.write_text(json.dumps(st))
        if sd('status', 'r-1').returncode == 0: bad.append(name)
    check('SH3-invalid-seat-records-refused', not bad, bad)
    # An exit that started without a readable roster records seats without participants; still valid.
    noid = json.loads(json.dumps(good)); [noid['seats'][k].pop('participant') for k in ('left', 'right')]; noid['purpose'] = 'shutdown'
    sf.write_text(json.dumps(noid))
    check('SH7-exit-without-roster-seats-still-load', sd('status', 'r-1').returncode == 0, sd('status', 'r-1').stderr)
    # SH8 (R4): explicit version/type and seat invariants; missing identities only for the shutdown fallback.
    bad8 = []
    def refuses(name, st):
        sf.write_text(json.dumps(st)); before = sf.read_bytes(); p = sd('status', 'r-1')
        if p.returncode == 0 or sf.read_bytes() != before: bad8.append(name)
    st = json.loads(json.dumps(good)); st['schema'] = '2oops'; refuses('schema-string-garbage', st)
    st = json.loads(json.dumps(good)); st['schema'] = '2'; refuses('schema-string', st)
    st = json.loads(json.dumps(good)); [st['seats'][k].pop('participant') for k in ('left', 'right')]; refuses('documents-without-participants', st)
    st = json.loads(json.dumps(good)); st['seats']['left'].pop('participant'); refuses('documents-one-participant-missing', st)
    st = json.loads(json.dumps(good)); st['purpose'] = 'shutdown'; st['seats']['left'].pop('participant'); refuses('shutdown-one-participant-missing', st)
    st = json.loads(json.dumps(good)); st['seats']['right']['pane'] = st['seats']['left']['pane']; refuses('duplicate-panes', st)
    st = dict(legacy); st['codex_pid'] = 'abc'; refuses('legacy-nonnumeric-pid', st)
    st = dict(legacy); st['codex_pane'] = st['claude_pane']; refuses('legacy-duplicate-panes', st)
    check('SH8-malformed-lifecycle-records-refused-unchanged', not bad8, bad8)
    sf.write_text(json.dumps(legacy)); check('SH8-valid-legacy-control', sd('status', 'r-1').returncode == 0)
    sf.write_text(json.dumps(good))
    p1 = sd('prompt', 'r-1', 'codex'); p2 = sd('prompt', 'r-1', 'zeta')
    check('SH4-agent-arguments-are-recorded-participants', 'invalid agent' in p1.stderr and 'invalid agent' not in p2.stderr, (p1.stderr, p2.stderr))
    sf.write_text(json.dumps(legacy))
    p = sd('cancel', 'r-1'); w = json.loads(sf.read_text())
    check('SH5-write-is-canonical-and-preserves-fields', p.returncode == 0 and w.get('schema') == 2 and 'codex_pane' not in w
          and w['seats']['right'] == {'participant': 'codex', 'pane': '%2', 'pid': '22'} and w.get('interrupts') == {'codex': 5}
          and w.get('expires') == 1234 and w.get('phase') == 'cancelled', (p.stdout + p.stderr, w))
# SH9 (R3): a new request records each seat's incarnation from the roster (real start-documents, private tmux).
import os, shutil, time as _time
if shutil.which('tmux'):
    with tempfile.TemporaryDirectory(prefix='mercury-sdinc-') as td2:
        h2 = Path(td2)
        env2 = dict(HOME=td2, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', MERCURY_DISABLE_LOCAL_PROFILE='1',
                    MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_AUDIT='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true',
                    MERCURY_DOCUMENTS_TIMEOUT='8')
        def run2(*a, extra=None): return subprocess.run(list(map(str, a)), env={**env2, **(extra or {})}, capture_output=True, text=True, timeout=60, cwd=td2)
        assert run2('bash', src/'bin/mercury', 'init', h2/'.mercury').returncode == 0
        (h2/'repo').mkdir(); assert run2('bash', src/'bin/mercury', 'add-project', 'Inc', h2/'repo').returncode == 0
        c2 = h2/'.mercury/projects/inc'; live2 = c2/'state/live'; live2.mkdir(parents=True, exist_ok=True)
        b2 = dict(MERCURY_HOME=str(h2/'.mercury'), MERCURY_COLLAB=str(c2), MERCURY_PROJECT_ID='inc')
        launch2 = 'l-' + _time.strftime('%Y%m%dT%H%M%SZ', _time.gmtime()) + '-9'
        assert run2('bash', src/'bin/mercury', 'team', 'set', 'codex', '--expect-revision', '0', '--operator-request', 'x', extra=b2).returncode == 0
        assert run2('bash', src/'bin/mercury', 'team', 'begin-launch', '--launch', launch2, '--expect-roster-revision', '0', extra=b2).returncode == 0
        ro = json.loads((c2/'state/team.json').read_text())['roster']['seats']
        sock = h2/'tmux.sock'
        tm = lambda *a: subprocess.run(['tmux', '-S', str(sock), *a], capture_output=True, text=True, env=env2)
        tm('new-session', '-d', '-s', 'incs', '-x', '100', '-y', '30', 'sleep 60')
        lp = tm('display-message', '-p', '-t', 'incs', '#{pane_id}').stdout.strip()
        rp = tm('split-window', '-h', '-t', lp, '-P', '-F', '#{pane_id}', 'sleep 60').stdout.strip()
        spid = tm('display-message', '-p', '-t', lp, '#{pid}').stdout.strip()
        for k, v in (('MERCURY_COLLAB', str(c2)), ('MERCURY_PROJECT_ID', 'inc'), ('MERCURY_LAUNCH_ID', launch2), ('MERCURY_APP', str(src))):
            tm('set-environment', '-t', 'incs', k, v)
        try:
            p = run2('perl', src/'bin/mercury-shutdown', 'start-documents', c2, 'inc', 'incs', lp, rp, live2, launch2,
                     extra={**b2, 'TMUX': f'{sock},{spid},0'})
            w = json.loads((live2/'shutdown.json').read_text()) if (live2/'shutdown.json').exists() else {}
            got = {k: (w.get('seats', {}).get(k, {}).get('participant'), w.get('seats', {}).get(k, {}).get('incarnation')) for k in ('left', 'right')}
            want = {k: (ro[k]['participant'], ro[k]['incarnation']) for k in ('left', 'right')}
            check('SH9-new-request-records-seat-incarnations', got == want, (p.stderr[-300:], got, want))
        finally:
            req = json.loads((live2/'shutdown.json').read_text()).get('request_id') if (live2/'shutdown.json').exists() else None
            if req: run2('perl', src/'bin/mercury-shutdown', 'cancel', c2, 'inc', req, extra=b2)
            tm('kill-server')
else:
    print('SKIP SH9 (tmux unavailable)', flush=True)
code = (src/'bin/mercury-shutdown').read_text()
import re
left = [l for l in code.splitlines() if not l.lstrip().startswith('#') and re.search(r"'claude-code'|'codex'|codex\|claude-code|claude-code\|codex|qw\((?:codex|claude-code)\b|eq 'codex'|=>'codex'", l)]
check('SH6-no-participant-id-literals-in-lifecycle', not left, left[:6])
print('\nshutdown-roster: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
