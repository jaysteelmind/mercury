# 2026-09-21 — protocol_version: 1
"""Real PTY form and launcher tests; all state lives in a disposable HOME."""
import errno
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import signal
import shlex
import struct
import subprocess
import sys
import tempfile
import termios
import time

src = Path(sys.argv[1]).resolve()
helper = src / 'bin/mercury-register-form'
passed = 0

def check(name, condition, detail=''):
    global passed
    if not condition:
        raise AssertionError(name + ': ' + str(detail)[-3500:])
    passed += 1
    print('PASS ' + name, flush=True)

check('form helper available', helper.is_file())
with tempfile.TemporaryDirectory(prefix='mercury-form-') as tmp:
    h = Path(tmp)
    repo = h / "repo space ' $(touch SHOULD_NOT_EXIST)"
    repo.mkdir()
    docs = h / 'investigation docs'
    docs.mkdir()
    env = dict(HOME=tmp, PATH='/usr/bin:/bin', TERM='xterm-256color',
               MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1',
               MERCURY_CLAUDE_BIN='/bin/true', MERCURY_CODEX_BIN='/bin/true',
               MERCURY_LIVE_BIN='/bin/true', MERCURY_ATTACH='0',
               MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='0',
               MERCURY_INITIAL_SEND_SETTLE_SECONDS='0')
    request = dict(project_name='Café test', repo_dir=str(repo), first_job='Inspect first.\nDo not deploy.',
                   investigation_dir=str(docs), reference_url='https://example.org/docs?q=a&b=2',
                   special_instructions='Preserve original files.\nNever upload private documents.',
                   lead='codex', reviewer='claude-code', cybersecurity='no',
                   cybersecurity_name='', cybersecurity_intent='')

    def call(*args, data=None, extra=None):
        return subprocess.run(args, input=data, text=True, capture_output=True,
                              env={**env, **(extra or {})}, cwd=h, timeout=40)

    def validate(value):
        return call('perl', str(helper), 'validate', data=json.dumps(value))

    left = 'antigravity' if '--without-claude' in sys.argv else 'claude-code'
    right = 'antigravity' if '--choose-right' in sys.argv else 'codex'
    select_new = b'0a3\r' if right=='antigravity' else b'0\r'
    if '--symi' in sys.argv:
        left, right, select_new = 'symi','antigravity',b'0a6\r'
    def prompt_for(bindings, argv):
        if bindings.get('MERCURY_AGENT') != 'symi':
            return argv[-1]
        live = Path(bindings['MERCURY_LIVE_DIR'])
        return next(note.read_text() for note in live.glob('symi-start.*')
                    if bindings['MERCURY_LAUNCH_ID'] in note.read_text())
    def bootstrap(c, panes):
        # agentchange S2d-4: the activated launcher created this launch's provisional bootstrap roster and gave each pane
        # its seat and incarnation; verify both (the fixture no longer performs begin-launch itself).
        launch = panes[right][0]['MERCURY_LAUNCH_ID']
        try: pr = json.loads((c/'state/roster.provisional.json').read_text())
        except Exception: pr = {}
        check('bootstrap roster allocated by the launcher for this launch', pr.get('phase') == 'bootstrap' and pr.get('launch_id') == launch, pr)
        check('panes carry their seat and incarnation', all((panes[a][0].get('MERCURY_SEAT'), panes[a][0].get('MERCURY_INCARNATION')) == (seat, str(pr.get('seats', {}).get(seat, {}).get('incarnation')))
                                                            for a, seat in ((left, 'left'), (right, 'right'))), {a: panes[a][0].get('MERCURY_SEAT') for a in panes})

    p = validate(request)
    check('valid context round trips literally', p.returncode == 0 and json.loads(p.stdout) == request, p.stderr)
    for key, value in [('project_name', ''), ('repo_dir', ''), ('first_job', '  '),
                       ('special_instructions', '\x1b[2J'), ('lead', 'other'), ('reviewer', 'codex')]:
        p = validate({**request, key: value})
        check('refuse invalid ' + key, p.returncode != 0, p.stdout)
    p = validate({**request, 'repo_dir': str(h/'not created'), 'investigation_dir': '',
                  'reference_url': '', 'special_instructions': ''})
    check('new repo and empty optional fields accepted', p.returncode == 0, p.stderr)
    p = validate({**request, 'repo_dir': '~/future repo'})
    check('tilde path preserved for agent interpretation', p.returncode == 0 and json.loads(p.stdout)['repo_dir'] == '~/future repo')
    for key in ['project_name', 'repo_dir']:
        p = validate({**request, key: 'bad\nfield'})
        check('multiline requests accepted ' + key, p.returncode == 0 and json.loads(p.stdout)[key] == 'bad\nfield')

    flexible = {**request,
                'investigation_dir': 'Read ~/sparkqwen38.md and ./docs.\nAlso inspect /usr/local/bin/sparky1.\n\tMissing material can be gathered later.',
                'reference_url': 'github.com/example/project — start with README\nOffline: file:///tmp/reference.html\nMore links later.',
                'special_instructions': 'Go deep into low level engineering.\n\tPreserve originals; explain any ambiguity.'}
    p = validate(flexible)
    check('all optional fields accept free-form multiline context verbatim', p.returncode == 0 and json.loads(p.stdout) == flexible, p.stderr)
    for value in [str(h/'missing'), './notes to locate', '~/sparkqwen38.md', 'Ask me where I saved the docs', '',
                  'Investigate $(touch SHOULD_NOT_EXIST); do not run this as a command.']:
        p = validate({**request, 'investigation_dir': value})
        check('investigation context requires no path validation: ' + value, p.returncode == 0 and json.loads(p.stdout)['investigation_dir'] == value and not (h/'SHOULD_NOT_EXIST').exists(), p.stderr)
    for value in ['example.org/docs', 'https://one.example\nhttps://two.example', 'Search the vendor docs', '']:
        p = validate({**request, 'reference_url': value})
        check('reference context requires no URL validation: ' + value, p.returncode == 0 and json.loads(p.stdout)['reference_url'] == value, p.stderr)
    p = validate({**request, 'project_name': 'Please choose a name based on this description. ' * 8})
    check('name description is not constrained to a final display name', p.returncode == 0, p.stderr)
    # Exercise exactly this arbitrary context through terminal launch and finalization below.
    request = {**flexible, 'project_name': 'Call this Café test, or choose a clearer name.\nKeep it short.',
               'repo_dir': 'create a new project folder ~/projects/test'}

    # Operator field report: creation wording and a Markdown investigation document.
    document = h/'sparkqwen38.md'
    document.write_text('# Spark investigation\nPreserve this document.\n')
    sample = {**request, 'project_name': 'sparkdev',
              'repo_dir': 'create a new folder ~/projects/sparkdev',
              'first_job': 'investigate the spark /usr/local/bin/sparky1',
              'investigation_dir': '~/sparkqwen38.md', 'reference_url': '',
              'special_instructions': 'we are going to go deep into low level engineering to optimize'}
    p = validate(sample)
    expected = sample
    check('reported Spark registration preserved for agents', p.returncode == 0 and json.loads(p.stdout) == expected, p.stderr)
    check('validating creation instruction does not create repository', not (h/'projects').exists())
    for wording in ['Create a new folder "~/projects/spark dev"',
                    "please make a directory at '~/projects/spark dev'",
                    'create ~/projects/spark dev']:
        p = validate({**request, 'repo_dir': wording})
        check('creation wording preserved: ' + wording, p.returncode == 0 and json.loads(p.stdout)['repo_dir'] == wording, p.stderr)
    p = validate({**request, 'repo_dir': 'create a new folder ' + str(repo)})
    check('creation wording preserves shell metacharacters as path data', p.returncode == 0 and json.loads(p.stdout)['repo_dir'] == 'create a new folder ' + str(repo) and not (h/'SHOULD_NOT_EXIST').exists(), p.stderr)
    p = validate({**request, 'repo_dir': 'create a new folder somewhere suitable'})
    check('agents may choose a suitable repository path', p.returncode == 0)
    p = validate({**request, 'repo_dir': str(document)})
    check('repository request can reference a document', p.returncode == 0 and json.loads(p.stdout)['repo_dir'] == str(document))
    for value in ['relative/path', 'Use the project next to my existing checkout',
                  'create a new project folder ~/projects/test', 'Choose somewhere suitable.\nUse a short name.']:
        p = validate({**request, 'repo_dir': value})
        check('repository prose round trips: ' + value, p.returncode == 0 and json.loads(p.stdout)['repo_dir'] == value, p.stderr)
    fifo = h/'investigation-pipe'
    os.mkfifo(fifo)
    p = validate({**request, 'investigation_dir': str(fifo)})
    check('investigation mentions are retained without opening special files', p.returncode == 0 and json.loads(p.stdout)['investigation_dir'] == str(fifo))

    def terminal(argv, capture_json=False):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 28, 100, 0, 0))
        before = termios.tcgetattr(slave)
        proc = subprocess.Popen(argv, stdin=slave, stdout=subprocess.PIPE if capture_json else slave, stderr=slave, env=env, cwd=h)
        return proc, master, slave, before

    def read_until(proc, fd, needle, seconds=12):
        out = b''
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if select.select([fd], [], [], .05)[0]:
                try:
                    out += os.read(fd, 65536)
                except OSError as e:
                    if e.errno == errno.EIO:
                        break
                    raise
                if needle in out:
                    return out
            if proc.poll() is not None:
                break
        raise AssertionError(f'terminal did not show {needle!r}: {out[-3000:]!r}')

    def finish(proc, fd, slave, before):
        out = b''
        end = time.monotonic() + 20
        while proc.poll() is None and time.monotonic() < end:
            if select.select([fd], [], [], .05)[0]:
                out += os.read(fd, 65536)
        if proc.poll() is None:
            proc.kill()
            raise AssertionError('terminal process hung')
        check('terminal settings restored', termios.tcgetattr(slave) == before)
        os.close(fd)
        os.close(slave)
        return proc.returncode, out

    proc, fd, slave, before = terminal(['perl', str(helper), 'form'])
    # 2026-10-15 — protocol_version: 1: wait for the footer we assert below;
    # PTY reads may stop immediately after INJECT, before the Tab instructions.
    screen = read_until(proc, fd, b'Esc: cancel')
    check('form shows fields and instructions', all(x in screen for x in
          [b'Project name', b'Repository', b'First job', b'Investigation', b'URL', b'Special instructions', b'Lead', b'Reviewer', b'Tab']))
    os.write(fd, b'\x1b')
    rc, _ = finish(proc, fd, slave, before)
    check('escape cancels without request', rc == 130)
    proc, fd, slave, before = terminal(['perl', str(helper), 'form'])
    read_until(proc, fd, b'INJECT')
    proc.send_signal(signal.SIGTERM)
    rc, _ = finish(proc, fd, slave, before)
    check('termination restores terminal and cancels', rc == 130)

    # Yes details are required in the terminal, and switching back to No drops hidden drafts.
    proc, fd, slave, before = terminal(['perl', str(helper), 'form'], capture_json=True)
    read_until(proc, fd, b'INJECT')
    os.write(fd, b'Example\trepo\tDocument app\t\t\t\t ')
    read_until(proc, fd, b'Cybersecurity project: Yes')
    os.write(fd, b'\tExample company\t\t\t\r')
    read_until(proc, fd, b'cybersecurity_intent is required')
    os.write(fd, b'\x1b[Z\x1b[ZReview our app')
    os.write(fd, b'\x1b[Z\x1b[Z ')
    read_until(proc, fd, b'Cybersecurity project: No')
    os.write(fd, b'\t\t\r')
    rc, _ = finish(proc, fd, slave, before)
    submitted = json.loads(proc.stdout.read()); proc.stdout.close()
    check('Yes-to-No submission discards hidden drafts', rc == 0 and submitted['cybersecurity'] == 'no'
          and submitted['cybersecurity_name'] == '' and submitted['cybersecurity_intent'] == '', submitted)

    # Launch through the real menu with a recording tmux stand-in; no live agents.
    shim = h/'shim'
    shim.mkdir()
    (shim/'tmux').write_text('''#!/usr/bin/env python3
import json, os, sys
with open(os.environ['CAPTURE'], 'a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')
if sys.argv[1] in ['has-session','show-environment']: sys.exit(1)
if sys.argv[1] == 'new-session': print('%0')
if sys.argv[1] == 'split-window': print('%1' if '-v' in sys.argv else '%2')
if sys.argv[1] == '-V': print('tmux 3.4')
''')
    (shim/'tmux').chmod(0o755)
    env['PATH'] = str(shim) + ':' + env['PATH']
    if left == 'symi':
        (shim/'symi').write_text('#!/bin/sh\necho 2026.12.101\n')
        (shim/'symi').chmod(0o755)
        env['MERCURY_CLAUDE_BIN']='/missing/claude'
        request.update(initial_left=left, reviewer=left)
    if left == 'antigravity':
        del env['MERCURY_CLAUDE_BIN']
        (shim/'agy').write_text('#!/bin/sh\necho 1.6.1\n')
        (shim/'agy').chmod(0o755)
        request.update(initial_left=left, reviewer=left)
    if right == 'antigravity':
        env['MERCURY_CODEX_BIN']='/missing/codex'
        (shim/'agy').write_text('#!/bin/sh\necho 1.6.1\n')
        (shim/'agy').chmod(0o755)
        request.update(initial_right=right, lead=right)
    env['CAPTURE'] = str(h/'tmux.jsonl')
    p = call('bash', str(src/'bin/mercury-init'), '--layout', 'v2', str(h/'.mercury'))
    check('isolated home initialized', p.returncode == 0, p.stderr)
    projects = h/'.mercury/projects'
    baseline = sorted(x.name for x in projects.iterdir())
    proc, fd, slave, before = terminal(['bash', str(src/'bin/mercury')])
    read_until(proc, fd, b'Number [')
    os.write(fd, select_new)
    read_until(proc, fd, b'INJECT')
    os.write(fd, b'\x1b')
    read_until(proc, fd, b'Number [')
    check('cancel returns to menu without allocation or tmux', baseline == sorted(x.name for x in projects.iterdir()) and not (h/'tmux.jsonl').exists())
    os.write(fd, select_new)
    read_until(proc, fd, b'INJECT')
    # Empty INJECT validates instead of launching; Shift-Tab returns to name.
    os.write(fd, b'\t'*8 + b'\r')
    read_until(proc, fd, b'required')
    os.write(fd, b'\x1b[Z'*8)
    def paste(s):
        os.write(fd, b'\x1b[200~' + s.encode() + b'\x1b[201~')
    for key in ['project_name','repo_dir','first_job','investigation_dir','reference_url','special_instructions']:
        paste(request[key])
        os.write(fd, b'\t')
    read_until(proc, fd, b'Cybersecurity project: No')
    os.write(fd, b'\t')  # Keep the explicit No choice, then move to roles.
    os.write(fd, b' ')  # Claude default -> Codex lead, Claude reviewer
    os.write(fd, b'\t\r')
    rc, out = finish(proc, fd, slave, before)
    check('inject launches successfully', rc == 0, [line for line in out.decode(errors='replace').splitlines() if 'mercury:' in line])
    new = [x for x in projects.iterdir() if x.name not in baseline and (x/'project.md').is_file()]
    check('inject allocates exactly one permanent provisional record', len(new) == 1, new)
    collab = new[0]
    saved = collab/'state/registration.json'
    check('all submitted values persisted verbatim', json.loads(saved.read_text()) == request)
    check('request private permissions', saved.stat().st_mode & 0o777 == 0o600)
    calls = [json.loads(x) for x in (h/'tmux.jsonl').read_text().splitlines()]
    cmds = [x[-1].splitlines()[1] for x in calls if x[0] == 'respawn-pane']
    panes = {}
    for cmd in cmds:
        try:
            argv = shlex.split(cmd)
        except ValueError as error:
            raise AssertionError("launch command parsing failed: " + repr(cmd)) from error
        if not any(x.startswith('MERCURY_AGENT=') for x in argv): continue
        bindings = dict(x.split('=',1) for x in argv if x.startswith('MERCURY_') and '=' in x)
        panes[bindings['MERCURY_AGENT']] = (bindings, prompt_for(bindings,argv))
    check('lead and reviewer have matched prompts', 'registration lead' in panes[right][1] and
          'reviewer' in panes[left][1] and 'Do not register' in panes[left][1])
    check('lead instructed to interpret all context without blocking registration', 'Interpret all fields' in panes[right][1] and 'Do not delay registration' in panes[right][1])
    check('both agents receive explicit non-cybersecurity context', all('not cybersecurity-related' in pane[1] for pane in panes.values()))
    check('raw form text never becomes shell commands', not (h/'SHOULD_NOT_EXIST').exists() and
          all(request['special_instructions'] not in cmd for cmd in cmds))
    # agentchange S2d-3 (B1) / S2d-4: a pane without a seat and incarnation (a session from an older launcher) is a legacy
    # session: bound registration is refused with restart-required and nothing is written.
    legacy_record = (collab/'project.md').read_bytes()
    legacy_env = {k: v for k, v in panes[right][0].items() if k not in ('MERCURY_SEAT', 'MERCURY_INCARNATION')}
    p = call('bash', str(src/'bin/mercury'), 'add-project', 'Café test', str(repo), extra=legacy_env)
    check('legacy session bound registration restart-required', p.returncode != 0 and 'restart-required' in p.stderr and (collab/'project.md').read_bytes() == legacy_record, p.stderr)
    bootstrap(collab, panes)
    def finalize(agent, name='Café test', path=str(repo)):
        return call('bash', str(src/'bin/mercury'), 'add-project', name, path, extra=panes[agent][0])
    old_record = (collab/'project.md').read_bytes()
    p = finalize(left)
    check('reviewer cannot race lead registration', p.returncode != 0 and (collab/'project.md').read_bytes() == old_record, p.stderr)
    p = finalize(right, path=str(document))
    check('resolved repository must still be a directory', p.returncode != 0 and (collab/'project.md').read_bytes() == old_record, p.stderr)
    p = finalize(right)
    brief = (collab/'project.md').read_text()
    check('lead finalizes same record with all durable context', p.returncode == 0 and 'state: ready' in brief and
          all(request[k] in brief for k in ['project_name','repo_dir','first_job','investigation_dir','reference_url','special_instructions']) and
          f'Lead: {right}' in brief and f'Reviewer: {left}' in brief and 'hard rules' in brief, p.stderr+brief)
    check('No declaration persists in durable brief', '## Project Purpose' in brief and 'not cybersecurity-related' in brief)
    check('request survives finalization for evidence', json.loads(saved.read_text()) == request)
    p = finalize(right)
    check('second finalization refuses', p.returncode != 0)
    # Exercise the opposite real launch routing with a minimal form and Claude as lead.
    minimal = dict(project_name='Second project', repo_dir=str(h/'new repository'), first_job='Write a plan.',
                   investigation_dir='~/sparkqwen38.md', reference_url='', special_instructions='', lead=left, reviewer=right,
                   cybersecurity='yes', cybersecurity_name="Example company ' $(touch SHOULD_NOT_EXIST)",
                   cybersecurity_intent='Review and patch our own application.')
    if left in ('antigravity','symi'): minimal.update(initial_left=left)
    if right == 'antigravity': minimal.update(initial_right=right)
    (h/'tmux.jsonl').unlink()
    baseline = sorted(x.name for x in projects.iterdir())
    proc, fd, slave, before = terminal(['bash', str(src/'bin/mercury')])
    read_until(proc, fd, b'Number [')
    os.write(fd, select_new)
    read_until(proc, fd, b'INJECT')
    for key in ['project_name','repo_dir','first_job','investigation_dir','reference_url','special_instructions']:
        paste('create a new folder ~/new repository' if key == 'repo_dir' else
              '~/sparkqwen38.md' if key == 'investigation_dir' else minimal[key])
        os.write(fd, b'\t')
    os.write(fd, b' ')  # Yes reveals the two required purpose fields.
    read_until(proc, fd, b'Cybersecurity project: Yes')
    os.write(fd, b'\t')
    paste(minimal['cybersecurity_name']); os.write(fd, b'\t')
    paste(minimal['cybersecurity_intent']); os.write(fd, b'\t')
    os.write(fd, b'\t\r')
    rc, out = finish(proc, fd, slave, before)
    check('form launches with creation wording and investigation document', rc == 0, out)
    second = next(x for x in projects.iterdir() if x.name not in baseline and (x/'project.md').is_file())
    check('opposite roles and absent options saved correctly', json.loads((second/'state/registration.json').read_text()) == {**minimal, 'repo_dir': 'create a new folder ~/new repository'})
    calls = [json.loads(x) for x in (h/'tmux.jsonl').read_text().splitlines()]
    panes = {}
    for x in calls:
        if x[0] != 'respawn-pane': continue
        argv = shlex.split(x[-1].splitlines()[1])
        bindings = dict(x.split('=',1) for x in argv if x.startswith('MERCURY_') and '=' in x)
        if 'MERCURY_AGENT' in bindings: panes[bindings['MERCURY_AGENT']] = (bindings, prompt_for(bindings,argv))
    bootstrap(second, panes)
    check('Left lead and Codex reviewer prompts swapped', 'registration lead' in panes[left][1] and 'Do not register' in panes[right][1])
    check('both agents receive cybersecurity purpose literally', all(minimal['cybersecurity_intent'] in pane[1] and 'Example company' in pane[1] and 'not authorization' in pane[1] for pane in panes.values()))
    check('purpose text is never executed', not (h/'SHOULD_NOT_EXIST').exists())
    p = call('bash', str(src/'bin/mercury'), 'add-project', minimal['project_name'], minimal['repo_dir'], extra=panes[left][0])
    check('missing repository still requires lead to create it', p.returncode != 0 and not Path(minimal['repo_dir']).exists())
    Path(minimal['repo_dir']).mkdir()
    p = call('bash', str(src/'bin/mercury'), 'add-project', minimal['project_name'], minimal['repo_dir'], extra=panes[left][0])
    brief2 = (second/'project.md').read_text()
    check('Left agent finalizes minimal form without invented rules', p.returncode == 0 and f'Lead: {left}' in brief2 and f'Reviewer: {right}' in brief2 and 'Write a plan.' in brief2 and '## Special Instructions' not in brief2, p.stderr)
    check('Yes details persist in durable brief', '## Project Purpose' in brief2 and json.dumps(minimal['cybersecurity_name']) in brief2 and minimal['cybersecurity_intent'] in brief2)
    check('investigation document text persisted verbatim and file preserved', '~/sparkqwen38.md' in brief2 and 'Investigation Material' in brief2 and document.read_text() == '# Spark investigation\nPreserve this document.\n')
    # Competition is a third selection, with registration clerical work separate from team roles.
    (h/'tmux.jsonl').unlink()
    baseline = sorted(x.name for x in projects.iterdir())
    competition_repo = h/'competition repo'
    competition = {**minimal, 'project_name':'Competition project', 'repo_dir':'Choose a suitable folder for the competition project',
                   'lead':'competition', 'reviewer':'unassigned', 'cybersecurity':'no',
                   'cybersecurity_name':'', 'cybersecurity_intent':''}
    proc, fd, slave, before = terminal(['bash', str(src/'bin/mercury')])
    read_until(proc, fd, b'Number ['); os.write(fd,select_new); read_until(proc,fd,b'INJECT')
    for key in ['project_name','repo_dir','first_job','investigation_dir','reference_url','special_instructions']:
        paste(competition[key]); os.write(fd,b'\t')
    os.write(fd,b'\t  ')
    read_until(proc,fd,b'Competition: both roles unassigned')
    os.write(fd,b'\t\r')
    rc,out=finish(proc,fd,slave,before)
    check('competition selected through real TUI',rc==0,out)
    third=next(x for x in projects.iterdir() if x.name not in baseline and (x/'project.md').is_file())
    check('competition request assigns neither role',json.loads((third/'state/registration.json').read_text())==competition)
    calls=[json.loads(x) for x in (h/'tmux.jsonl').read_text().splitlines()]
    panes={}
    for x in calls:
        if x[0]!='respawn-pane': continue
        argv=shlex.split(x[-1].splitlines()[1]); bindings=dict(x.split('=',1) for x in argv if x.startswith('MERCURY_') and '=' in x)
        if 'MERCURY_AGENT' in bindings: panes[bindings['MERCURY_AGENT']]=(bindings,prompt_for(bindings,argv))
    bootstrap(third, panes)
    check('both prompts require competition without assigning lead',all('Neither agent is lead or reviewer' in p[1] and 'mercury team guide' in p[1] for p in panes.values()))
    check('Competition passes purpose to both agents', all('not cybersecurity-related' in p[1] for p in panes.values()))
    check('only bootstrap registrar creates repository', 'bootstrap registrar' in panes[left][1] and 'Do not register' in panes[right][1])
    competition_repo.mkdir()
    p=call('bash',str(src/'bin/mercury'),'add-project',competition['project_name'],str(competition_repo),extra=panes[right][0])
    check('competitor cannot race bootstrap registration',p.returncode!=0)
    p=call('bash',str(src/'bin/mercury'),'add-project',competition['project_name'],str(competition_repo),extra=panes[left][0])
    check('bootstrap finalizes interpreted request without team assignment',p.returncode==0 and 'Initial roles: unassigned (Competition)' in (third/'project.md').read_text() and competition['repo_dir'] in (third/'project.md').read_text(),p.stderr)
    # Returning launches resolve the finished brief; form text is never treated as a new task again.
    (h/'tmux.jsonl').unlink()
    p = call('bash', str(src/'bin/mercury'), '--select', '4')
    commands = (h/'tmux.jsonl').read_text()
    check('returning launch reads saved brief rather than replaying registration', p.returncode == 0 and str(second/'project.md') in commands and 'registration lead' not in commands, p.stderr)
    returning_calls = [json.loads(line) for line in commands.splitlines()]
    returning_prompts = [call[-1].replace('\\ ', ' ') for call in returning_calls if call[0] == 'respawn-pane' and 'MERCURY_AGENT=' in call[-1]]
    if left == 'symi':
        returning_prompts = [next(note.read_text() for note in (second/'state/live').glob('symi-start.*')
                             if 'later Operator clarifications' in note.read_text())
                             if 'MERCURY_AGENT=symi' in prompt else prompt for prompt in returning_prompts]
    check('returning agents read current purpose rather than stale registration', len(returning_prompts) == 2 and all('Project Purpose' in prompt and 'later Operator clarifications' in prompt and minimal['cybersecurity_intent'] not in prompt for prompt in returning_prompts))
print(f'{passed} passed, 0 failed')
