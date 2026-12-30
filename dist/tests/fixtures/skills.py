"""Skills through the public command in two disposable projects."""
import os, subprocess, sys, tempfile
from pathlib import Path

src = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    root = home/'.mercury'
    env = dict(HOME=tmp, PATH=os.environ['PATH'], MERCURY_DISABLE_LOCAL_PROFILE='1',
               MERCURY_TELEMETRY_DISABLE='1', LANG='C')
    def run(*args, **kw):
        return subprocess.run(args, cwd=home, text=True, capture_output=True, timeout=20, **kw)
    def must(*args):
        p = run(*args, env=env)
        assert not p.returncode, p.stderr
    must(src/'bin/mercury-init', root)
    for name in ('orchard','meadow'):
        (home/name).mkdir()
        must(src/'bin/mercury', 'add-project', name, home/name)
    def skill(*args, data='', project='orchard', agent='', fail=False):
        binding = dict(env, MERCURY_HOME=str(root), MERCURY_PROJECT_ID=project,
                       MERCURY_COLLAB=str(root/'projects'/project))
        if agent:
            binding['MERCURY_AGENT'] = agent
        p = run(src/'bin/mercury', 'skills', *args, input=data, env=binding)
        assert (p.returncode==2 if fail else p.returncode==0), (args, p.stderr, p.stdout)
        print('PASS', *args, flush=True)
        return p.stdout
    local = root/'projects/orchard/skills'
    assert not skill('index').strip() and not local.exists()
    skill('create','compile','--global', data='Build defaults\nPrivate body')
    assert 'Build defaults' in skill('index', project='meadow')
    assert 'Private body' not in skill('index')
    for agent in ('codex','claude-code','antigravity'):
        skill('create','compile',agent=agent,data='no',fail=True)
    skill('propose','compile',agent='codex',data='Project build\nRun make')
    assert 'Private body' in skill('show','compile')
    token=skill('review','compile').splitlines()[0].split()[-1]
    skill('approve','compile',token,agent='codex',fail=True)
    skill('approve','compile','wrong',fail=True)
    skill('approve','compile',token)
    assert 'Run make' in skill('show','compile',agent='antigravity')
    assert 'Run make' not in skill('show','compile',project='meadow')
    assert (local/'compile/SKILL.md').is_file()
    skill('disable','compile')
    assert 'Build defaults' in skill('index')
    skill('enable','compile')
    skill('edit','compile',data='Changed')
    assert 'Changed' in skill('index')
    assert 'Project build' in skill('history','compile')
    skill('rollback','compile','1')
    assert 'Run make' in skill('show','compile')
    skill('promote','compile',fail=True)
    skill('create','lint',data='Lint here')
    skill('promote','lint')
    assert 'Lint here' in skill('show','lint',project='meadow')
    skill('delete','lint')
    skill('rollback','lint','1')
    skill('propose','lint','--global',agent='claude-code',data='Draft')
    assert 'pending' in skill('list')
    skill('reject','lint','--global')
    assert 'Draft' not in skill('show','lint','--global')
    skill('create','../bad',data='Oops',fail=True)
    skill('create','bad',data='\x1b[2J',fail=True)
    skill('create','bad',data='x'*70000,fail=True)
    (local/'linked').symlink_to(home)
    skill('create','linked',data='bad',fail=True)
    assert not (home/'SKILL.md').exists()
    (local/'linked').unlink()
    skill('propose','compile',agent='antigravity',data='New draft')
    token=skill('review','compile').splitlines()[0].split()[-1]
    skill('edit','compile',data='New operator guidance')
    skill('approve','compile',token,fail=True)
    assert 'operator guidance' in skill('show','compile')
    def outside(*args):
        result = run(src/'bin/mercury','skills',*args,env=env)
        assert result.returncode==0, result.stderr
        return result.stdout
    assert 'Build defaults' in outside('list','--global')
    assert 'operator guidance' in outside('--project-id','orchard','show','compile')
    skill('propose','other',data='Keep this pending',agent='codex')
    skill('create','other',data='unexpected',fail=True)
    skill('reject','other')
    skill('create','utf',data='Crème brûlée\n🍏')
    assert '🍏' in skill('show','utf')
    assert 'skills/' in (src/'packaging/manifest.tsv').read_text()
    print('PASS unbound shell, pending conflicts, Unicode, export boundary')

    # Drive the same manager used by the dashboard in a private terminal.
    import time
    import shlex
    socket = home/'skills.socket'
    def tmux(*args):
        result = run('tmux','-S',socket,'-f','/dev/null',*args,
                     env=dict(env,SHELL='/bin/bash',TERM='xterm-256color'))
        assert result.returncode == 0, result.stderr
        return result.stdout
    def screen(expected, *keys):
        if keys:
            tmux('send-keys',*keys)
        end = time.monotonic()+8
        while time.monotonic() < end:
            frame = tmux('capture-pane','-p')
            if expected in frame:
                return
            time.sleep(.1)
        raise AssertionError((expected,frame))
    skill('propose','shipping',data='Check release log',agent='codex')
    assert 'shipping absent v0 pending' in skill('list')
    try:
        cmd = shlex.join([str(src/'bin/mercury'),'skills','--project-id','orchard','manage'])
        tmux('new-session','-d','-s','skills','-x','90','-y','8',cmd)
        screen('2 pending')  # shipping plus the stale compile proposal
        screen('Skill name','5','Enter')
        screen('Check release log','shipping','Enter')
        screen('enabled v1','a','Enter')
        screen('project >','Enter')
        screen('global >','g','Enter')
        screen('Build defaults','1','Enter')
        screen('global >','Enter')
        tmux('send-keys','q','Enter')
        assert 'Check release log' in skill('show','shipping')
        print('PASS panel review, activation and global browsing')
    finally:
        run('tmux','-S',socket,'kill-server',env=env)
    (local/'stray').write_text('unrelated')
    (local/'broken').mkdir()
    (local/'broken/SKILL.md').write_text('Missing revision marker')
    assert 'operator guidance' in skill('index')
    assert 'broken' in skill('list')
    skill('show','broken',fail=True)
    skill('create','windows',data='Test 👩‍💻\r\nCheck output\r\n')
    assert 'Test 👩‍💻\nCheck output' in skill('show','windows')
    skill('create','bidi',data='bad\u202e',fail=True)
    print('PASS isolate invalid entries, normalize CRLF, allow joined emoji, reject bidi overrides')
    (local/'compile/SKILL.md').write_text('missing header')
    assert 'Build defaults' not in skill('index')
    skill('show','compile',fail=True)
    print('PASS invalid override cannot silently select global guidance')
