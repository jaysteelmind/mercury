# 2026-09-22 — protocol_version: 1: Operator role control from the dashboard
# 2026-09-23 — protocol_version: 1: inspect stored state while invalidating records; require visible stale candidate.
"""Role reassignment: team engine (unassigned option) and the dashboard control on a private tmux server.

Disposable HOME, private tmux socket, inert agents. The dashboard runs with a hostile MERCURY_AGENT in its
environment to prove changes are attributed to the Operator, never to an agent identity.
"""
import json, os, re, shlex, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]).resolve(); passed = 0
def check(name, ok, detail=''):
    global passed
    assert ok, name + ': ' + str(detail)[-3000:]
    passed += 1; print('PASS ' + name, flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-role-control-') as temp:
    home = Path(temp); sock = home/'tmux'; repo = home/'repo'; repo.mkdir()
    env = dict(HOME=temp, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8', TERM='xterm-256color',
               MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1',
               MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true')
    def run(*args, extra=None, agent=None):
        e = {**env, **(extra or {})}
        if agent: e['MERCURY_AGENT'] = agent
        return subprocess.run(args, env=e, capture_output=True, text=True, timeout=20)
    p = run(str(src/'bin/mercury-init'), str(home/'.mercury')); assert p.returncode == 0, p.stderr
    p = run(str(src/'bin/mercury'), 'add-project', 'Rolecheck', str(repo)); assert p.returncode == 0, p.stderr
    collab = home/'.mercury/projects/rolecheck'; team_file = collab/'state/team.json'
    bound = dict(MERCURY_HOME=str(home/'.mercury'), MERCURY_COLLAB=str(collab), MERCURY_PROJECT_ID='rolecheck')
    # 2026-12-09 — protocol_version: 1: agents act within a running launch's workflow authority (agentchange S2c).
    bound['MERCURY_LAUNCH_ID'] = 'l-roles'
    (collab/'state').mkdir(exist_ok=True)
    (collab/'state/workflow.json').write_text(json.dumps({'protocol_version':1,'project_id':'rolecheck','revision':0,'launch':'l-roles',
        'ready':{},'receipts':{},'asked':0,'continued':0,'standing_lead':'unassigned','task':None}))
    def team(*args, agent='codex'):
        return run('bash', str(src/'bin/mercury'), 'team', *args, extra=bound, agent=agent)
    def status():
        p = team('status'); assert p.returncode == 0, p.stderr; return json.loads(p.stdout)
    def stored(): return json.loads(team_file.read_text())

    # ---- engine: unassigned is an Operator-selectable role state -------------------------------------
    check('fresh project starts unassigned without state', status()['phase'] == 'unassigned' and not team_file.exists())
    p = team('set', 'codex', '--expect-revision', '0', '--operator-request', 'Codex leads.')
    check('set codex forms team', p.returncode == 0 and status()['lead'] == 'codex' and status()['reviewer'] == 'claude-code', p.stderr)
    p = team('set', 'unassigned', '--expect-revision', '0', '--operator-request', 'Clear roles.')
    check('stale unassign refused', p.returncode != 0 and status()['lead'] == 'codex')
    p = team('set', 'unassigned', '--expect-revision', '1', '--operator-request', 'Clear the roles please.')
    s = status()
    check('set unassigned clears both roles', p.returncode == 0 and s['phase'] == 'unassigned' and s['lead'] == 'unassigned' and s['reviewer'] == 'unassigned' and s['revision'] == 2, p.stderr)
    h = stored()['history'][-1]
    check('unassign recorded with reason and author', h['action'] == 'set' and h['lead'] == 'unassigned' and h['phase'] == 'unassigned' and 'Clear the roles' in h['reason'] and h['author'] == 'codex', h)
    check('unassigned state reloads as valid', team('status').returncode == 0 and team('guide').returncode == 0)
    g = team('guide').stdout
    check('guide describes the dashboard arrow sequence, not a stale key', 'Up/Down' in g and 'key r' not in g, g[-600:])
    check('unassign requires Operator text', team('set', 'unassigned', '--expect-revision', '2', '--operator-request', ' ').returncode != 0)
    check('decide cannot pick unassigned', team('decide', 'unassigned', '--expect-revision', '2', '--operator-request', 'x').returncode != 0)
    check('unknown role refused', team('set', 'operator', '--expect-revision', '2', '--operator-request', 'x').returncode != 0 and status()['revision'] == 2)
    p = team('set', 'claude-code', '--expect-revision', '2', '--operator-request', 'Claude leads now.')
    check('roles can be assigned again after clearing', p.returncode == 0 and status()['lead'] == 'claude-code', p.stderr)

    # A competition in progress can be ended by clearing roles; sealed evidence is retained.
    comp_repo = home/'contest'; comp_repo.mkdir()
    p = run(str(src/'bin/mercury'), 'add-project', 'Contest', str(comp_repo)); assert p.returncode == 0, p.stderr
    cc = home/'.mercury/projects/contest'; (cc/'state').mkdir(exist_ok=True)
    (cc/'state/registration.json').write_text(json.dumps(dict(project_name='Contest', repo_dir=str(comp_repo), first_job='Solve it.',
        investigation_dir='', reference_url='', special_instructions='', lead='competition', reviewer='unassigned')))
    cb = dict(MERCURY_HOME=str(home/'.mercury'), MERCURY_COLLAB=str(cc), MERCURY_PROJECT_ID='contest', MERCURY_LAUNCH_ID='l-roles')
    (cc/'state/workflow.json').write_text(json.dumps({'protocol_version':1,'project_id':'contest','revision':0,'launch':'l-roles',
        'ready':{},'receipts':{},'asked':0,'continued':0,'standing_lead':'unassigned','task':None}))
    paper = home/'paper.md'; paper.write_text('sealed codex solution')
    p = run('bash', str(src/'bin/mercury'), 'team', 'submit', str(paper), extra=cb, agent='codex')
    assert p.returncode == 0, p.stderr
    p = run('bash', str(src/'bin/mercury'), 'team', 'set', 'unassigned', '--expect-revision', '1', '--operator-request', 'Stop the contest.', extra=cb, agent='codex')
    cs = json.loads((cc/'state/team.json').read_text())
    check('clearing ends an unfinished competition and retains its submission', p.returncode == 0 and cs['phase'] == 'unassigned' and 'codex' in cs['submissions'], p.stderr)
    p = run('bash', str(src/'bin/mercury'), 'team', 'submit', str(paper), extra=cb, agent='claude-code')
    check('ended competition accepts no further submissions', p.returncode != 0)

    # ---- dashboard control --------------------------------------------------------------------------
    # Reset the dashboard project to a known unassigned state at a known revision.
    p = team('set', 'unassigned', '--expect-revision', '3', '--operator-request', 'Reset for dashboard checks.')
    assert p.returncode == 0, p.stderr
    def tx(*args):
        p = run('tmux', '-S', str(sock), '-f', '/dev/null', *args); assert p.returncode == 0, p.stderr; return p.stdout
    def shot(): return tx('capture-pane', '-p', '-t', '%0')
    def wait(test, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if test(): return True
            time.sleep(.1)
        return False
    def key(*keys):
        tx('send-keys', '-t', '%0', *keys); time.sleep(.3)
        # Escape has a bounded decoding delay. Do not inspect the old selected row and mistake it
        # for the next selection while Escape is still queued in the panel.
        if keys[-1:] == ('Escape',): assert wait(lambda: not picked()), shot()
    def revision(): return stored()['revision'] if team_file.exists() else 0
    marker = '[ '
    def picked(): return next((l for l in shot().splitlines() if re.match(r'^[╭│╰+|]\[ *\d+\]',l)), '')
    def select_row(label, limit=12):
        for _ in range(limit):
            if label in picked(): return True
            key('Down')
        return label in picked()
    try:
        command = 'env MERCURY_AGENT=codex ' + shlex.join([str(src/'bin/mercury-panel'), str(collab), 'rolecheck'])
        tx('new-session', '-d', '-s', 'dash', '-x', '94', '-y', '18', command)
        check('dashboard renders and advertises row selection', wait(lambda: 'Rolecheck' in shot() and '↑↓ select' in shot()), shot())
        check('dashboard shows unassigned roles', wait(lambda: 'CODEX UNASSIGNED' in shot() and 'CLAUDE UNASSIGNED' in shot()), shot())
        start = revision(); before = [l for l in shot().splitlines() if l.strip()]
        key('x'); key('q'); key('y'); key('Left'); key('Right')
        after = [l for l in shot().splitlines() if l.strip()]
        check('keys without a selected row change nothing and echo nothing', revision() == start and len(after) == len(before) and marker not in shot() and after[0] == before[0], shot())
        key('Down')
        check('Down selects the top identity line with a visible marker', 'Rolecheck' in picked() and 'Esc done' in shot(), shot())
        key('Up')
        check('Up wraps to the last dashboard line', 'powered by MERCURY' in picked(), shot())
        key('Down'); key('Down'); key('Down')
        check('rows without options say so and ignore Left/Right/y', 'TASK' in picked() and 'no options on this row' in shot(), shot())
        key('Right'); key('y')
        check('non-control row cannot change state', revision() == start and 'ROLES ◀' not in shot(), shot())
        check('Down reaches the team row', select_row('CODEX'), shot())
        check('team row offers Left/Right choice and y apply', '←/→ choose' in shot() and 'y apply' in shot(), shot())
        key('Escape')
        check('Escape leaves selection', wait(lambda: marker not in shot()) and '↑↓ select' in shot(), shot())
        select_row('CODEX'); key('Right')
        check('Right shows the next role option inline', wait(lambda: 'Codex leads, Claude reviews' in picked()), shot())
        key('Right')
        check('Right steps to Claude leading', wait(lambda: 'Claude leads, Codex reviews' in picked()) and revision() == start, shot())
        key('Escape')
        check('Escape discards a pending choice', wait(lambda: marker not in shot()) and revision() == start, shot())
        select_row('CODEX'); key('Right'); assert wait(lambda: 'Codex leads, Claude reviews' in picked()), shot(); key('Up')
        check('moving away discards a pending choice', wait(lambda: 'ROLES ◀' not in shot()) and revision() == start, shot())
        key('y')
        check('y without a pending choice changes nothing', revision() == start, shot())
        select_row('CODEX'); key('Left','Left','Left','Left')
        check('Left cycles backwards from the current value', wait(lambda: 'Claude leads, Codex reviews' in picked()), shot())
        key('Left'); key('Left')
        check('cycling returns to the current value marked current', wait(lambda: 'unassigned) (current)' in picked()), shot())
        key('y')
        check('applying the current value is refused locally', wait(lambda: 'NO CHANGE' in shot()) and revision() == start, shot())
        key('Left','Left','Left','Left'); key('y')
        check('y applies Claude as lead', wait(lambda: status()['lead'] == 'claude-code') and revision() == start + 1, status())
        h = stored()['history'][-1]
        check('dashboard change is attributed to the Operator, not the pane environment', h['author'] == 'operator' and 'dashboard' in h['reason'].lower(), h)
        check('dashboard reports the saved change', wait(lambda: 'ROLES UPDATED' in shot()), shot())
        check('dashboard refreshes the team row immediately after applying', wait(lambda: 'CLAUDE LEAD' in shot() and 'CODEX REVIEWER' in shot(), 2.5), shot())
        key('Escape')
        check('dashboard shows the new roles', wait(lambda: 'CLAUDE LEAD' in shot() and 'CODEX REVIEWER' in shot(), 12), shot())
        mode = team_file.stat().st_mode & 0o777
        check('team state stays private', mode == 0o600, oct(mode))
        # 2026-09-23 — protocol_version: 1: single choices prefer lead; dual preserves saved roles.
        select_row('CODEX');key('Right')
        check('first single option defaults to Claude lead',wait(lambda: 'Single: Claude' in picked()),shot())
        solo_base=revision();key('Escape')
        check('solo selection is cancellable',revision()==solo_base and status()['work_mode']=='dual')
        select_row('CODEX');key('Right')
        assert wait(lambda: 'Single: Claude' in picked()), shot()
        p=team('mode','dual','--expect-revision',str(revision()),'--operator-request','Concurrent assignment confirmation.')
        assert p.returncode==0,p.stderr
        concurrent=revision();key('y')
        check('stale single choice is refused',wait(lambda:'CHANGE REFUSED' in shot()) and revision()==concurrent and status()['work_mode']=='dual',shot())
        key('Escape');select_row('CODEX');key('Right')
        tx('resize-window','-t','dash','-x','24','-y','5');key('y')
        check('hidden single choice cannot apply after resize',revision()==concurrent and status()['work_mode']=='dual')
        tx('resize-window','-t','dash','-x','94','-y','18');assert wait(lambda:'CODEX' in shot()),shot()
        select_row('CODEX');key('Right');key('y')
        check('confirm activates single Claude and stands Codex down',wait(lambda:status()['work_mode']=='single' and status()['active_agent']=='claude-code'),status())
        key('Escape')
        check('single assignment is visible on the agent row',wait(lambda:'CODEX STAND BY' in shot() and 'CLAUDE SOLO' in shot()),shot())
        preview=os.environ.get('MERCURY_PANEL_PREVIEW_DIR')
        if preview:
            Path(preview).mkdir(parents=True,exist_ok=True)
            (Path(preview)/'dashboard-single.txt').write_text(shot());(Path(preview)/'dashboard-single.ansi').write_text(tx('capture-pane','-e','-p','-t','%0'))
        select_row('CODEX');key('Right');key('y')
        check('single agent can switch to the saved reviewer',wait(lambda:status()['active_agent']=='codex') and status()['lead']=='claude-code',status())
        key('Escape');select_row('CODEX');key('Right');key('y')
        check('Dual agents restores original lead and reviewer',wait(lambda:status()['work_mode']=='dual') and status()['lead']=='claude-code' and status()['reviewer']=='codex',status())
        key('Escape');start=revision()-1
        # A concurrent change between choosing and applying must not be overwritten.
        select_row('CODEX'); key('Left')
        check('stale-check candidate is visible before concurrent change', wait(lambda: 'Codex leads, Claude reviews' in picked()), shot())
        p = team('set', 'unassigned', '--expect-revision', str(start + 1), '--operator-request', 'Concurrent change by another path.')
        assert p.returncode == 0, p.stderr
        key('y')
        check('stale apply is refused visibly', wait(lambda: 'CHANGE REFUSED' in shot()), shot())
        check('stale apply leaves the concurrent change intact', status()['phase'] == 'unassigned' and revision() == start + 2 and 'Concurrent' in stored()['history'][-1]['reason'], stored()['history'][-1])
        key('Escape')
        check('refreshed dashboard shows the concurrent change', wait(lambda: 'CODEX UNASSIGNED' in shot(), 12), shot())
        select_row('CODEX'); key('Right'); key('y')
        check('dashboard can make Codex lead', wait(lambda: status()['lead'] == 'codex' and status()['reviewer'] == 'claude-code') and revision() == start + 3, status())
        key('Escape'); wait(lambda: 'CODEX LEAD' in shot(), 12)
        select_row('CODEX'); key('Left'); key('y')
        check('dashboard can clear roles', wait(lambda: status()['phase'] == 'unassigned') and revision() == start + 4, status())
        key('Escape')
        base_rev = revision()
        # R1: every status/apply goes through the validated mercury team boundary at use time.
        record = collab/'project.md'; good_record = record.read_text()
        select_row('CODEX'); key('Right')
        check('choice pending before the record changes', wait(lambda: 'Codex leads, Claude reviews' in picked()), shot())
        record.write_text(good_record.replace('state: ready', 'state: bogus'))
        key('y')
        check('invalid record refuses apply at use time', wait(lambda: 'CHANGE REFUSED' in shot()), shot())
        check('invalid record leaves team state unchanged', revision() == base_rev and stored()['phase'] == 'unassigned')
        key('Escape'); select_row('CODEX'); key('Right')
        check('invalid record refuses to start a choice', wait(lambda: 'CONTROL UNAVAILABLE' in shot()) and 'Codex leads, Claude reviews' not in picked(), shot())
        key('Escape')
        record.write_text(good_record.replace('state: ready', 'state: provisional'))
        select_row('CODEX'); key('Right')
        check('provisional record refuses to start a choice', wait(lambda: 'CONTROL UNAVAILABLE' in shot()) and revision() == base_rev, shot())
        key('Escape'); record.write_text(good_record)
        wait(lambda: 'Rolecheck' in shot(), 6)
        for label, original, invalid in (
            ('unsupported schema', 'protocol_version: 1', 'protocol_version: 999'),
            ('conflicting identity', 'project_id: rolecheck', 'project_id: another'),
            ('provisional record', 'state: ready', 'state: provisional'),
        ):
            assert select_row('CODEX'), shot()
            key('Right')
            assert wait(lambda: 'Codex leads, Claude reviews' in picked()), shot()
            before_state = team_file.read_bytes()
            assert original in good_record
            record.write_text(good_record.replace(original, invalid))
            key('y')
            check(label + ' refuses pending apply without changing state',
                  wait(lambda: 'CHANGE REFUSED' in shot()) and team_file.read_bytes() == before_state, shot())
            key('Escape'); record.write_text(good_record)
            assert wait(lambda: 'CODEX UNASSIGNED' in shot() and 'Rolecheck' in shot()), shot()
        # R2: a choice whose row disappears is discarded and can never be applied.
        select_row('CODEX'); key('Right')
        wait(lambda: 'Codex leads, Claude reviews' in picked())
        # Send y immediately after the resize, before waiting for the redraw.
        tx('resize-window', '-t', 'dash', '-x', '24', '-y', '5')
        key('y')
        check('hidden choice is not applied after resize', revision() == base_rev, shot())
        tx('resize-window', '-t', 'dash', '-x', '94', '-y', '18'); time.sleep(.6)
        check('restored pane shows no stale selection or choice', wait(lambda: 'CODEX UNASSIGNED' in shot()) and 'ROLES ◀' not in shot() and marker not in shot(), shot())
        key('y')
        check('y after restore changes nothing', revision() == base_rev)
        # R3: an arrow key split across the input read boundary still navigates; lone Escape still cancels.
        tx('send-keys', '-t', '%0', '-l', 'x' * 255 + '\x1b[B'); time.sleep(.6)
        check('arrow split across a read boundary selects a row', wait(lambda: 'Rolecheck' in picked()), shot())
        key('Escape')
        check('standalone Escape still leaves selection', wait(lambda: marker not in shot()), shot())
        tx('send-keys', '-t', '%0', '-l', 'x' * 254 + '\x1bOB')
        check('SS3 arrow split across a read boundary selects a row', wait(lambda: 'Rolecheck' in picked()), shot())
        key('Escape')
        # Narrow panes keep the selection, the choice and the hint within the width.
        tx('resize-window', '-t', 'dash', '-x', '44', '-y', '14')
        check('narrow dashboard redraws', wait(lambda: all(len(l) <= 44 for l in shot().splitlines()) and 'CODEX' in shot()), shot())
        select_row('CODEX'); key('Right')
        check('narrow pane shows the complete pending choice and hint', wait(lambda: 'Codex leads, Claude reviews' in picked()) and 'y apply' in shot() and all(len(l) <= 44 for l in shot().splitlines()), shot())
        key('Escape')
        # Each split team line is independently selectable; choosing on the second must not collapse it.
        select_row('CLAUDE');number=re.match(r'^[╭│╰+|]\[ *(\d+)\]',picked())[1]
        key('Right')
        check('second team line keeps its number while displaying options',wait(lambda:'Codex leads, Claude reviews' in picked()) and re.match(r'^[╭│╰+|]\[ *(\d+)\]',picked())[1]==number,shot())
        previous=revision();tx('resize-window','-t','dash','-x','94','-y','18');key('y')
        check('merged-away second team line cannot apply a hidden choice',revision()==previous and wait(lambda:not picked()),shot())
        check('project record untouched by navigation', (collab/'project.md').read_text().count('project_name: Rolecheck') == 1)
        # ASCII terminals keep a legible marker and hints.
        tx('respawn-pane', '-k', '-t', '%0', 'env LANG=C LC_ALL=C ' + command)
        tx('resize-window', '-t', 'dash', '-x', '94', '-y', '18')
        check('ASCII dashboard advertises selection', wait(lambda: 'arrows select' in shot()), shot())
        key('Down')
        check('ASCII selection uses a plain marker', shot().splitlines()[0].startswith('+[ 1] Rolecheck') and 'left/right' in shot(), shot())
    finally:
        run('tmux', '-S', str(sock), 'kill-server')
    # Redirected output never enters interactive mode or reads keys.
    p = subprocess.run([str(src/'bin/mercury-panel'), str(collab), 'rolecheck'], input='\x1b[B\x1b[B\x1b[B\x1b[B\x1b[B\x1b[Cy', env=env, capture_output=True, text=True, timeout=20)
    check('noninteractive panel ignores input', p.returncode == 0 and 'powered by MERCURY' in p.stdout and status()['phase'] == 'unassigned' and revision() == base_rev)
print(f'{passed} passed, 0 failed')
