# 2026-12-09 — protocol_version: 1: agentchange S2d-2a — plan, memory, registration form, doctor and the
# coordinator status follow the team roster (S2 plan r2 P1: new actions ACTIVE, retained records KNOWN).
"""Disposable home + project built with the real commands; the roster is replaced (alpha/zeta active,
claude-code/codex retired) through a fixture team state. argv: SOURCE_ROOT"""
import json, os, subprocess, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-800:], flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-consumers-') as td:
    h = Path(td)
    env = dict(HOME=td, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', MERCURY_DISABLE_LOCAL_PROFILE='1',
               MERCURY_TELEMETRY_DISABLE='1', MERCURY_FORENSICS='0', MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def run(*args, extra=None, cwd=None):
        return subprocess.run(list(args), env={**env, **(extra or {})}, capture_output=True, text=True, timeout=60, cwd=cwd or td)
    assert run('bash', str(src/'bin/mercury'), 'init', str(h/'.mercury')).returncode == 0
    (h/'repo').mkdir()
    assert run('bash', str(src/'bin/mercury'), 'add-project', 'Cons', str(h/'repo')).returncode == 0
    c = next(x for x in (h/'.mercury/projects').iterdir() if x.name != 'mercury'); pid = c.name
    bound = dict(MERCURY_HOME=str(h/'.mercury'), MERCURY_COLLAB=str(c), MERCURY_PROJECT_ID=pid)
    (c/'state').mkdir(exist_ok=True)
    ids = lambda which: run('perl', str(src/'packaging/roster-ids.pl'), str(c), which)
    p = ids('active')
    check('RI1-implicit-roster-ids', p.returncode == 0 and p.stdout.split() == ['claude-code', 'codex'] and ids('known').stdout.split() == ['claude-code', 'codex'], p.stdout + p.stderr)
    import re as _re
    def set_actors(name, pairs):
        f = c/'plans'/(name + '.md'); t2 = f.read_text(); it = iter(pairs)
        def sub_impl(m): return 'implementer: ' + nxt[0]
        out, n = [], 0
        for line in t2.splitlines():
            if _re.match(r'\s*implementer:', line): line = _re.sub(r'implementer: *.*', 'implementer: ' + pairs[n][0], line)
            elif _re.match(r'\s*validator:', line): line = _re.sub(r'validator: *.*', 'validator: ' + pairs[n][1], line); n = min(n + 1, len(pairs) - 1)
            out.append(line)
        f.write_text('\n'.join(out).replace('autonomy: off', 'autonomy: on') + '\n')
    def plan_cmd(*args, extra=None):
        return run('bash', str(src/'bin/mercury-plan'), *args, extra={**bound, **(extra or {})})
    (c/'state/live').mkdir(parents=True, exist_ok=True)
    plan_cmd('init', 'p-fin')
    set_actors('p-fin', [('codex', 'claude-code'), ('codex', 'claude-code')])
    ps = plan_cmd('start', 'p-fin'); pa = plan_cmd('advance'); pa2 = plan_cmd('advance')
    fin_state = (c/'state/plans/p-fin.state.tsv').read_text() if (c/'state/plans/p-fin.state.tsv').exists() else ''
    fin_ok = ps.returncode == 0 and pa.returncode == 0 and pa2.returncode == 0 and 'complete' in fin_state
    # A plan started and paused under the default pair: its saved row names claude-code (R3b).
    plan_cmd('init', 'p-saved'); set_actors('p-saved', [('claude-code', 'codex'), ('codex', 'claude-code')])
    pss = plan_cmd('start', 'p-saved'); psp = plan_cmd('pause')
    saved_ok = pss.returncode == 0 and psp.returncode == 0
    known = [{'participant': a, 'kind': k} for a, k in (('claude-code', 'claude'), ('codex', 'codex'), ('alpha', 'claude'), ('zeta', 'codex'))]
    roster = {'schema': 1, 'roster_revision': 3, 'seats': {'left': {'participant': 'alpha', 'kind': 'claude', 'incarnation': 2},
              'right': {'participant': 'zeta', 'kind': 'codex', 'incarnation': 2}}, 'known': known, 'next_incarnation': {'left': 3, 'right': 3},
              'receipts': [], 'launch_id': 'l-two', 'launches': ['l-one', 'l-two'], 'binding': {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1}}
    (c/'state/team.json').write_text(json.dumps({'protocol_version': 2, 'project_id': pid, 'revision': 1, 'phase': 'formed', 'lead': 'alpha',
        'reviewer': 'zeta', 'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': roster}))
    check('RI2-roster-ids-follow-roster', ids('active').stdout.split() == ['alpha', 'zeta'] and ids('known').stdout.split() == ['claude-code', 'codex', 'alpha', 'zeta'],
          ids('active').stdout + ids('known').stdout)
    check('RI3-roster-peer', ids('peer').returncode != 0 and run('perl', str(src/'packaging/roster-ids.pl'), str(c), 'peer', 'alpha').stdout.strip() == 'zeta')
    good_team = (c/'state/team.json').read_text()
    bad = []
    for name, body in (('malformed', '{broken'), ('empty-object', '{}'),
                       ('v2-without-roster', json.dumps({**json.loads(good_team), 'roster': None} if False else {k: v for k, v in json.loads(good_team).items() if k != 'roster'})),
                       ('unsupported-version', json.dumps({**json.loads(good_team), 'protocol_version': 99})),
                       ('invalid-live-role', json.dumps({**json.loads(good_team), 'lead': 'never-known'}))):
        (c/'state/team.json').write_text(body)
        r = ids('active')
        if r.returncode == 0: bad.append((name, r.stdout))
    check('RI4-invalid-team-state-fails-closed', not bad, bad)
    (c/'state/team.json').write_text(good_team)
    r = ids('active')
    check('RI5-reader-has-no-spurious-warning', r.returncode == 0 and r.stderr == '', r.stderr)
    (c/'state/team.json').write_text(json.dumps({'protocol_version': 2, 'project_id': pid, 'revision': 1, 'phase': 'formed', 'lead': 'alpha',
        'reviewer': 'zeta', 'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': roster}))
    # plan: phase implementer/validator are ACTIVE participants
    def plan(name, impl, valr):
        (c/'plans').mkdir(exist_ok=True)
        p = run('bash', str(src/'bin/mercury-plan'), 'init', name, extra=bound)
        f = c/'plans'/(name + '.md'); t = f.read_text()
        import re
        t = re.sub(r'implementer: *\S+', 'implementer: ' + impl, t); t = re.sub(r'validator: *\S+', 'validator: ' + valr, t)
        f.write_text(t.replace('autonomy: off', 'autonomy: on'))
        return run('bash', str(src/'bin/mercury-plan'), 'validate', name, extra=bound)
    p = plan('p-new', 'zeta', 'alpha')
    check('PL1-plan-phases-name-active-participants', p.returncode == 0, p.stdout + p.stderr)
    p = plan('p-old', 'codex', 'alpha')
    check('PL2-retired-implementer-refused-for-a-new-plan', p.returncode != 0 and 'codex' in (p.stdout + p.stderr), p.stdout + p.stderr)
    # R1: exact single-id membership
    p = plan('p-multi', 'alpha zeta', 'zeta')
    check('PL3-multi-id-implementer-refused', p.returncode != 0, p.stdout + p.stderr)
    p = plan('p-multival', 'zeta', 'alpha zeta')
    check('PL3-multi-id-validator-refused', p.returncode != 0, p.stdout + p.stderr)
    st_before = sorted(x.name for x in (c/'state/plans').glob('*')) if (c/'state/plans').exists() else []
    p = plan_cmd('start', 'p-multi')
    check('PL3-multi-id-public-start-refused-unchanged', p.returncode != 0 and not (c/'state/plans/p-multi.state.tsv').exists(), p.stdout + p.stderr)
    # R2: a finished plan keeps validating against KNOWN participants; restarting it needs ACTIVE ones
    snap = (c/'plans/p-fin.md').read_bytes()
    p = plan_cmd('validate', 'p-fin')
    check('PL4-finished-plan-validates-against-known-history', fin_ok and p.returncode == 0, (fin_ok, p.stdout + p.stderr, ps.stderr, pa.stderr, pa2.stderr, fin_state[-300:]))
    p = plan_cmd('start', 'p-fin')
    check('PL4-finished-plan-restart-with-retired-actors-refused', p.returncode != 0 and (c/'plans/p-fin.md').read_bytes() == snap, p.stdout + p.stderr)
    # R3b: a saved actor from before the replacement is never republished, even with a corrected spec.
    set_actors('p-saved', [('alpha', 'zeta'), ('zeta', 'alpha')])
    sf = c/'state/plans/p-saved.state.tsv'; before = sf.read_bytes() if sf.exists() else b''
    p = plan_cmd('resume')
    check('PL7-resume-refuses-a-retired-saved-actor', saved_ok and p.returncode != 0 and sf.read_bytes() == before, (saved_ok, p.stdout + p.stderr))
    # The same orphaned saved row reaching the walker (status edited back to started) is parked, not dispatched.
    sf.write_text(sf.read_text().replace('\tpaused\t', '\tstarted\t', 1)) if '\tpaused\t' in sf.read_text() else None
    funcs = h/'live-functions.sh'
    funcs.write_text((src/'bin/mercury-live').read_text().split('case "${1:-run}"', 1)[0].replace('set -euo pipefail', '# hermetic', 1))
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: alpha\nto: zeta\nstatus: done\nupdated: now\n')
    pw = run('bash', '-c', 'source "$1" >/dev/null 2>&1; LIVE_SELF_DIR="$2"; AUTO_HANDOFF=1 phase_walker_tick; true', '_', str(funcs), str(src/'bin'),
             extra={**bound, 'MERCURY_LIVE_DIR': str(c/'state/live')})
    ho = (c/'HANDOFF.md').read_text(); st = sf.read_text()
    check('PL8-walker-parks-a-retired-saved-actor', 'claude-code' not in ho and 'operator-review' in st, (pw.stdout[-300:] + pw.stderr[-300:], ho, st[-300:]))
    plan_cmd('abort', 'p-saved')
    # R3b (round 3): a saved row WITHOUT an actor is never dispatched; only a missing row self-heals.
    tick = lambda: run('bash', '-c', 'source "$1" >/dev/null 2>&1; LIVE_SELF_DIR="$2"; AUTO_HANDOFF=1 phase_walker_tick; true', '_', str(funcs),
                       str(src/'bin'), extra={**bound, 'MERCURY_LIVE_DIR': str(c/'state/live')})
    import re as _re2
    bad = []
    for role in ('implementation', 'validation'):
        name = 'p-trunc-' + role[:4]
        plan_cmd('init', name); set_actors(name, [('alpha', 'zeta'), ('zeta', 'alpha')])
        plan_cmd('start', name); plan_cmd('pause')
        tf = c/'state/plans'/(name + '.state.tsv')
        rows = tf.read_text().splitlines()
        rows = ['1\tdispatch-pending\t7\t%s\t2' % role if r.startswith('1\t') else r for r in rows]
        tf.write_text('\n'.join(rows) + '\n'); snap = tf.read_bytes()
        p = plan_cmd('resume')
        if not (p.returncode != 0 and tf.read_bytes() == snap): bad.append(('resume', role, p.stdout + p.stderr))
        tf.write_text(tf.read_text().replace('\tpaused\t', '\tstarted\t', 1))
        (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: alpha\nto: zeta\nstatus: done\nupdated: now\n')
        hb = (c/'HANDOFF.md').read_bytes(); tick()
        if (c/'HANDOFF.md').read_bytes() != hb: bad.append(('walker', role, (c/'HANDOFF.md').read_text()))
        plan_cmd('abort', name)
    check('PL10-actorless-saved-row-never-dispatched', not bad, bad)
    # control: a MISSING phase row self-heals to the current spec actor
    plan_cmd('init', 'p-heal'); set_actors('p-heal', [('alpha', 'zeta'), ('zeta', 'alpha')])
    plan_cmd('start', 'p-heal')
    hf = c/'state/plans/p-heal.state.tsv'
    hf.unlink()   # no saved state at all: the walker seeds phase 1 from the current spec
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: alpha\nto: zeta\nstatus: done\nupdated: now\n')
    tick()
    check('PL10-missing-row-self-heals-to-current-actor', 'to: alpha' in (c/'HANDOFF.md').read_text(), (c/'HANDOFF.md').read_text())
    plan_cmd('abort', 'p-heal')
    # R3 recovery (round 4): a crash-shaped plan whose metadata points at a MISSING phase row still self-heals
    # through the public controls (pause/resume write a pending row; the walker seeds the current spec actor).
    def crash_shaped(name, meta_status):
        plan_cmd('init', name); set_actors(name, [('alpha', 'zeta'), ('zeta', 'alpha')]); plan_cmd('start', name)
        f = c/'state/plans'/(name + '.state.tsv')
        rows = [r for r in f.read_text().splitlines() if not r.startswith('1\t')]
        rows = [r.replace('\tstarted\t', '\t' + meta_status + '\t', 1) if r.startswith('_plan\t') else r for r in rows]
        f.write_text('\n'.join(rows) + '\n')
    healed = []
    for name, seq in (('p-rec-a', ('resume',)), ('p-rec-b', ('pause', 'resume'))):
        crash_shaped(name, 'paused' if name == 'p-rec-a' else 'started')
        outs = [plan_cmd(v) for v in seq]
        (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: alpha\nto: zeta\nstatus: done\nupdated: now\n')
        tick(); tick()
        ho = (c/'HANDOFF.md').read_text()
        healed.append((name, [o.returncode for o in outs], 'to: alpha' in ho, ho[:160]))
        plan_cmd('abort', name)
    check('PL11-public-controls-preserve-missing-row-self-heal', all(rc == [0] * len(rc) and ok for _, rc, ok, _ in healed), healed)
    # R3: the engine boundary enforces ACTIVE actors (direct plan-ctl start; advance into a retired next phase)
    plan_cmd('abort', 'p-fin')
    plan_cmd('init', 'p-retired'); set_actors('p-retired', [('codex', 'alpha'), ('codex', 'alpha')])
    p = run('bash', str(src/'bin/mercury-live'), 'plan-ctl', 'start', 'p-retired', extra=bound)
    check('PL5-direct-plan-ctl-start-with-retired-actor-refused', p.returncode != 0 and 'not an active participant' in p.stderr
          and not (c/'state/plans/p-retired.state.tsv').exists(), p.stdout + p.stderr)
    # R3a: a cache that cannot be replaced never authorizes from the old snapshot (a default-pair snapshot is
    # in state/live from the earlier one-shot commands; the directory is made read-only).
    snapf = c/'state/live/roster.snapshot'
    snapf.write_text('roster 0\nleft claude-code claude 0\nright codex codex 0\n')   # an earlier run's cache
    stale = True
    plan_cmd('init', 'p-default'); set_actors('p-default', [('claude-code', 'codex'), ('codex', 'claude-code')])
    os.chmod(c/'state/live', 0o500)
    try:
        p = run('bash', str(src/'bin/mercury-live'), 'plan-ctl', 'start', 'p-default', extra=bound)
    finally:
        os.chmod(c/'state/live', 0o700)
    check('PL9-unreplaceable-cache-never-authorizes-from-old-snapshot',
          os.geteuid() == 0 or (p.returncode != 0 and not (c/'state/plans/p-default.state.tsv').exists()), (stale, p.stdout + p.stderr))
    plan_cmd('abort', 'p-default')
    plan_cmd('init', 'p-two'); set_actors('p-two', [('zeta', 'alpha'), ('alpha', 'zeta')])
    ps2 = plan_cmd('start', 'p-two')
    set_actors('p-two', [('zeta', 'alpha'), ('codex', 'zeta')])
    p = plan_cmd('advance')
    stf = (c/'state/plans/p-two.state.tsv').read_text() if (c/'state/plans/p-two.state.tsv').exists() else ''
    check('PL6-advance-into-retired-next-phase-refused', ps2.returncode == 0 and p.returncode != 0 and 'codex' not in stf, (ps2.stderr, p.stdout + p.stderr, stf[-300:]))
    plan_cmd('abort', 'p-two')
    # memory: fact authors are KNOWN (history survives retirement); a never-known author fails
    facts = c/'memory/facts'; facts.mkdir(parents=True, exist_ok=True)
    def fact(name, author):
        (facts/(name + '.md')).write_text('---\nprotocol_version: 1\nid: %s\nauthor: %s\ndate: 2026-12-09\ntype: implementation\ntask_id: t\n---\nfact body\n' % (name, author))
    fact('f-retired', 'codex'); fact('f-new', 'zeta')
    p = run('bash', str(src/'bin/mercury-memory'), 'verify', '--schema-only', extra=bound)
    check('MM1-known-fact-authors-accepted', 'author must be' not in (p.stdout + p.stderr) and 'f-retired' not in (p.stdout + p.stderr), p.stdout + p.stderr)
    fact('f-bad', 'never-known')
    p = run('bash', str(src/'bin/mercury-memory'), 'verify', '--schema-only', extra=bound)
    check('MM2-never-known-fact-author-refused', 'f-bad.md: author' in (p.stdout + p.stderr) and p.returncode != 0, p.stdout + p.stderr)
    (facts/'f-bad.md').unlink()
    p = run('bash', str(src/'bin/mercury-memory'), 'promote', '--agent', 'zeta', 'some-task', extra=bound)
    check('MM3-promote-for-active-participant', p.returncode == 0, p.stderr)
    p = run('bash', str(src/'bin/mercury-memory'), 'promote', '--agent', 'codex', 'some-task', extra=bound)
    check('MM4-promote-refuses-retired-participant', p.returncode != 0, p.stdout)
    # registration form: a NEW project's roster is the implicit default pair (the registry's default
    # participants); the form is validated on stdin, without a project context.
    def form(lead, reviewer):
        return subprocess.run(['perl', str(src/'bin/mercury-register-form'), 'validate'], input=json.dumps(dict(project_name='Cons',
            repo_dir=str(h/'repo'), first_job='x', investigation_dir='', reference_url='', special_instructions='', lead=lead,
            reviewer=reviewer)), capture_output=True, text=True, env=env, timeout=30)
    p = form('codex', 'claude-code')
    check('RF1-new-project-registration-uses-the-default-pair', p.returncode == 0, p.stdout + p.stderr)
    p = form('zeta', 'alpha')
    check('RF2-non-default-registration-roles-refused', p.returncode != 0, p.stdout)
    # doctor: a baton addressed to the active roster participant is an agent delivery
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: t\nfrom: alpha\nto: zeta\nstatus: ready\nupdated: now\n')
    p = run('bash', str(src/'bin/mercury'), 'doctor', extra={**bound, 'MERCURY_DOCTOR_MODE': 'local'})
    check('DR1-doctor-recognizes-roster-recipient', 'baton.delivery' in p.stdout and 'not an agent' not in p.stdout, p.stdout[-600:])
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: t\nfrom: alpha\nto: codex\nstatus: ready\nupdated: now\n')
    p = run('bash', str(src/'bin/mercury'), 'doctor', extra={**bound, 'MERCURY_DOCTOR_MODE': 'local'})
    check('DR2-doctor-retired-recipient-is-not-an-agent', 'to=codex (not an agent)' in p.stdout, p.stdout[-600:])
    good_team = (c/'state/team.json').read_text(); (c/'state/team.json').write_text('{}')
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: t\nfrom: alpha\nto: zeta\nstatus: ready\nupdated: now\n')
    p = run('bash', str(src/'bin/mercury'), 'doctor', extra={**bound, 'MERCURY_DOCTOR_MODE': 'local'})
    check('DR3-doctor-reports-roster-unavailable-not-invented-results', 'roster unavailable' in p.stdout and 'not an agent' not in p.stdout, p.stdout[-800:])
    (c/'state/team.json').write_text(good_team)
rf = (src/'bin/mercury-register-form').read_text()
check('RF3-registration-pair-comes-from-the-registry', 'codex|claude-code' not in rf and "'codex' ? 'claude-code'" not in rf, '')
# coordinator status keys are seat-based and name the roster participants
code = (src/'bin/mercury-live').read_text()
status = code[code.index('\nstatus() {'):code.index('\n}\n', code.index('\nstatus() {'))]
check('LS1-status-reports-seats-not-fixed-ids', 'claude-code' not in status and 'left_participant' in status and 'right_participant' in status, status[:400])
print('\nconsumers-roster: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
