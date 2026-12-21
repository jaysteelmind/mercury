# 2026-12-09 — protocol_version: 1: agentchange S2d-2b — the dashboard follows the team roster.
"""panel-state's snapshot names each seat's roster participant (display name from its kind; the participant id
is shown when it is not that kind's default), keys roles/agents by roster participants, and the dashboard's
role control offers the roster pair. Real home + project; no live session. argv: SOURCE_ROOT"""
import json, re, subprocess, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-800:], flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-panelroster-') as td:
    h = Path(td)
    env = dict(HOME=td, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', MERCURY_DISABLE_LOCAL_PROFILE='1',
               MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def run(*args, extra=None):
        return subprocess.run(list(args), env={**env, **(extra or {})}, capture_output=True, text=True, timeout=60, cwd=td)
    assert run('bash', str(src/'bin/mercury'), 'init', str(h/'.mercury')).returncode == 0
    (h/'repo').mkdir()
    assert run('bash', str(src/'bin/mercury'), 'add-project', 'Pan', str(h/'repo')).returncode == 0
    c = next(x for x in (h/'.mercury/projects').iterdir() if x.name != 'mercury'); pid = c.name
    (c/'state').mkdir(exist_ok=True)
    bound = dict(MERCURY_HOME=str(h/'.mercury'), MERCURY_COLLAB=str(c), MERCURY_PROJECT_ID=pid)
    assert run('bash', str(src/'bin/mercury'), 'team', 'set', 'codex', '--expect-revision', '0', '--operator-request', 'x', extra=bound).returncode == 0
    snap = lambda: json.loads(run('perl', str(src/'packaging/panel-state.pl'), str(c), pid).stdout)
    s = snap()
    check('PN1-default-roster-snapshot-keeps-todays-pair',
          s.get('roles') == {'codex': 'LEAD', 'claude-code': 'REVIEWER'} and [x.get('name') for x in s.get('seats', [])] == ['Codex', 'Claude'], s.get('roles'))
    t = json.loads((c/'state/team.json').read_text())
    known = [{'participant': a, 'kind': k} for a, k in (('claude-code', 'claude'), ('codex', 'codex'), ('alpha', 'claude'), ('zeta', 'codex'))]
    t.update(protocol_version=2, lead='zeta', reviewer='alpha', roster={'schema': 1, 'roster_revision': 3, 'seats': {
        'left': {'participant': 'alpha', 'kind': 'claude', 'incarnation': 2}, 'right': {'participant': 'zeta', 'kind': 'codex', 'incarnation': 2}},
        'known': known, 'next_incarnation': {'left': 3, 'right': 3}, 'receipts': [], 'launch_id': 'l-two', 'launches': ['l-one', 'l-two'],
        'binding': {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1}})
    t['history'] = []
    (c/'state/team.json').write_text(json.dumps(t))
    s = snap()
    seats = s.get('seats', [])
    check('PN2-roles-and-agents-keyed-by-roster-participants', s.get('roles') == {'zeta': 'LEAD', 'alpha': 'REVIEWER'}
          and sorted(s.get('agents', {})) == ['alpha', 'zeta'], (s.get('roles'), s.get('agents')))
    check('PN3-seat-names-from-kind-with-nondefault-id', [(x.get('seat'), x.get('participant'), x.get('name')) for x in seats]
          == [('right', 'zeta', 'Codex (zeta)'), ('left', 'alpha', 'Claude (alpha)')], seats)
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: t\nfrom: alpha\nto: zeta\nstatus: ready\nupdated: now\n')
    check('PN4-next-actor-display-name-from-roster', snap().get('next') == 'Codex (zeta)', snap().get('next'))
    (c/'state/team.json').write_text('{}')
    s = snap()
    check('PN5-unreadable-roster-shows-seats-not-an-invented-pair', 'codex' not in s.get('roles', {}) and 'claude-code' not in s.get('roles', {})
          and [x.get('participant') for x in s.get('seats', [])] == ['', ''], (s.get('roles'), s.get('seats')))
    # PI1: the prompt indicator records only ACTIVE roster participants (alpha/zeta here; codex retired).
    import time as _t
    (c/'state/team.json').write_text(json.dumps(t))
    launch = 'l-' + _t.strftime('%Y%m%dT%H%M%SZ', _t.gmtime(_t.time() - 60)) + '-1'
    (c/'state/live').mkdir(parents=True, exist_ok=True)
    pe = dict(MERCURY_COLLAB=str(c), MERCURY_LAUNCH_ID=launch, MERCURY_SESSION='s', MERCURY_LIVE_DIR=str(c/'state/live'))
    li = c/'state/live/last-input.json'
    run('perl', str(src/'packaging/prompt-indicator.pl'), '--handoff', 'codex', extra=pe)
    retired_recorded = li.exists() and json.loads(li.read_text()).get('agent') == 'codex'
    run('perl', str(src/'packaging/prompt-indicator.pl'), '--handoff', 'zeta', extra=pe)
    zeta_recorded = li.exists() and json.loads(li.read_text()).get('agent') == 'zeta'
    check('PI1-indicator-records-active-participants-only', zeta_recorded and not retired_recorded, (zeta_recorded, retired_recorded))
    # PN7: an early-return snapshot (project record unavailable) still names both seats, so the panel renders.
    (c/'project.md').write_text('broken\n')
    s = snap()
    check('PN7-early-return-snapshot-still-names-seats', len(s.get('seats', [])) == 2, s.get('seats'))
for f in ('packaging/panel-state.pl', 'bin/mercury-panel', 'packaging/prompt-indicator.pl'):
    code = (src/f).read_text()
    left = [l for l in code.splitlines() if not l.lstrip().startswith('#') and re.search(r"'claude-code'|qw\((?:codex|claude-code)\b|codex\|claude-code|=>'Codex'|=>'Claude'|(?<!\{kind\}) eq 'codex'", l)]   # kind comparisons ({kind} eq 'codex') are not participant ids
    check('PN6-no-fixed-participant-ids-in-' + f.split('/')[-1], not left, left[:4])
print('\npanel-roster: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
