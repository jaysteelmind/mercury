# 2026-12-09 — protocol_version: 1: agentchange S2d-1 — workflow state follows the roster (S2 plan r2 P1).
"""Real team.pl + workflow.pl, disposable state. Roster alpha (claude, left) / zeta (codex, right) after the
default pair retired. Proves: retained terminal evidence by retired ids (accepted delivery, receipts, last
transition) still loads and stays byte-identical through new writes; readiness and dual-mode requirements
use the ACTIVE pair; a non-terminal delivery or a standing lead naming a retired id is invalid; a retired id
cannot act; no fixed participant pair remains in workflow.pl. argv: SOURCE_ROOT
"""
import hashlib, json, re, subprocess, sys, tempfile
from pathlib import Path
src = Path(sys.argv[1]).resolve()
passed = failed = 0
def check(label, ok, detail=''):
    global passed, failed
    if ok: passed += 1; print('PASS ' + label, flush=True)
    else: failed += 1; print('FAIL ' + label + ' -- ' + str(detail)[-800:], flush=True)
H = lambda s: hashlib.sha256(s.encode()).hexdigest()
with tempfile.TemporaryDirectory(prefix='mercury-wfroster-') as td:
    c = Path(td)/'fixture'; (c/'state').mkdir(parents=True)
    (c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: fixture\nfrom: alpha\nto: alpha\nstatus: in-progress\n')
    base = dict(HOME=td, PATH='/usr/bin:/bin', LANG='C.UTF-8')
    def call(script, *args, extra=None):
        return subprocess.run(['perl', str(src/'packaging'/script), str(c), 'fixture', *args], env={**base, **(extra or {})},
                              capture_output=True, text=True, timeout=20)
    known = [{'participant': p, 'kind': k} for p, k in (('claude-code', 'claude'), ('codex', 'codex'), ('alpha', 'claude'), ('zeta', 'codex'))]
    roster = {'schema': 1, 'roster_revision': 3, 'seats': {'left': {'participant': 'alpha', 'kind': 'claude', 'incarnation': 2},
              'right': {'participant': 'zeta', 'kind': 'codex', 'incarnation': 2}}, 'known': known,
              'next_incarnation': {'left': 3, 'right': 3}, 'receipts': [], 'launch_id': 'l-two', 'launches': ['l-one', 'l-two'],
              'binding': {'mode': 'strict', 'since_launch': 'l-one', 'since_roster_revision': 1}}
    team = {'protocol_version': 2, 'project_id': 'fixture', 'revision': 1, 'phase': 'formed', 'lead': 'alpha', 'reviewer': 'zeta',
            'first_job': '', 'submissions': {}, 'scores': {}, 'history': [], 'roster': roster}
    (c/'state/team.json').write_text(json.dumps(team))
    st = call('team.pl', 'status'); assert st.returncode == 0, st.stderr
    tm = st.stdout
    evidence = {'delivery': {'id': H('d'), 'kind': 'review', 'stage': 'accepted', 'from': 'claude-code', 'to': 'codex',
                             'implementer': 'claude-code', 'return_to': 'claude-code', 'progress_at': '1'},
                'receipts': {'codex': H('r1'), 'claude-code': H('r2')}, 'receipt_assignments': {'codex': H('a1')},
                'last_transition': {'actor': 'codex', 'command': 'accept', 'options': {}, 'before': H('b'), 'after': H('a')}}
    wf = {'protocol_version': 1, 'project_id': 'fixture', 'revision': 5, 'launch': 'l-two', 'ready': {}, 'asked': 0, 'continued': 0,
          'standing_lead': 'unassigned', 'task': None, **evidence}
    def write_wf(**over):
        (c/'state/workflow.json').write_text(json.dumps({**wf, **over}))
    def w(*args, agent=None, seat=None, inc=None):
        e = {'MERCURY_LAUNCH_ID': 'l-two', 'MERCURY_WORKFLOW_TEAM': tm}
        if agent: e.update(MERCURY_AGENT=agent)
        if seat: e.update(MERCURY_SEAT=seat, MERCURY_INCARNATION=str(inc))
        return call('workflow.pl', *args, extra=e)
    write_wf()
    p = w('status')
    check('WR1-terminal-evidence-by-retired-ids-loads', p.returncode == 0, p.stderr)
    p = w('ready', agent='zeta', seat='right', inc=2)
    s = json.loads((c/'state/workflow.json').read_text())
    check('WR2-active-participant-ready-keeps-evidence-byte-identical',
          p.returncode == 0 and all(json.dumps(s.get(k), sort_keys=True) == json.dumps(v, sort_keys=True) for k, v in evidence.items()), p.stderr)
    p = w('ready', agent='codex', seat='right', inc=2)
    check('WR3-retired-id-cannot-act', p.returncode != 0, p.stdout)
    p = w('ready', agent='alpha', seat='left', inc=2)
    st = json.loads(w('status').stdout) if p.returncode == 0 else {}
    check('WR4-dual-mode-requires-the-active-pair', p.returncode == 0 and st.get('phase') not in (None, 'loading'), (p.stderr, st.get('phase')))
    write_wf(delivery={**evidence['delivery'], 'stage': 'pending'})
    check('WR5-non-terminal-delivery-naming-retired-id-invalid', w('status').returncode != 0)
    write_wf(standing_lead='codex')
    check('WR6-standing-lead-must-be-active', w('status').returncode != 0)
    write_wf(ready={'codex': H('x')})
    check('WR7-readiness-of-retired-id-invalid', w('status').returncode != 0)
    write_wf(last_transition={**evidence['last_transition'], 'actor': 'never-known'})
    check('WR8-never-known-evidence-invalid', w('status').returncode != 0)
    # WR10 (codex s2d1 F1): task.author follows the task's lifecycle — active/paused need an ACTIVE
    # participant (or the unbound 'operator' sentinel), a complete task may keep a KNOWN retired author.
    def task(status, author='__absent__'):
        t = {'id': 'fixture', 'request': 'do it', 'launch': 'l-two', 'status': status, 'resume_policy': 'ask'}
        if author != '__absent__': t['author'] = author
        return t
    cases = [('active-retired', task('active', 'codex'), False), ('paused-retired', task('paused', 'codex'), False),
             ('active-never-known', task('active', 'never-known'), False), ('complete-never-known', task('complete', 'never-known'), False),
             ('active-object', task('active', {'x': 1}), False), ('complete-object', task('complete', {'x': 1}), False),
             ('active-missing', task('active'), False), ('complete-missing', task('complete'), False),
             ('active-current', task('active', 'alpha'), True), ('paused-operator', task('paused', 'operator'), True),
             ('complete-known-retired', task('complete', 'codex'), True)]
    bad = []
    for name, tk, ok in cases:
        write_wf(task=tk)
        r = w('status').returncode
        if (r == 0) != ok: bad.append((name, r))
    check('WR10-task-author-membership-by-lifecycle', not bad, bad)
    # WR11: a write against an invalid task author is refused before projection recovery; both files unchanged.
    handoff = (c/'HANDOFF.md').read_text(); after = handoff.replace('to: alpha', 'to: zeta')
    write_wf(task=task('active', 'codex'), projection={'before': H(handoff), 'after': H(after), 'body': after})
    before = ((c/'HANDOFF.md').read_bytes(), (c/'state/workflow.json').read_bytes())
    p = w('ready', agent='zeta', seat='right', inc=2)
    check('WR11-invalid-author-refused-before-projection-recovery',
          p.returncode != 0 and before == ((c/'HANDOFF.md').read_bytes(), (c/'state/workflow.json').read_bytes()), p.stderr)
code = (src/'packaging/workflow.pl').read_text()
left = [l for l in code.splitlines() if re.search(r"codex|claude-code", l) and not l.lstrip().startswith('#')]
check('WR9-no-fixed-participant-pair-in-workflow', not left, left)
print('\nworkflow-roster: %d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
