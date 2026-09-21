# codex — 2026-09-21 — protocol_version: 1
"""Real four-pane launch on a private tmux socket, with inert agent/coordinator stubs."""
import hashlib, os, re, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path

src = Path(sys.argv[1]).resolve()
tmux = shutil.which('tmux')
assert tmux, 'tmux required'
passed = 0
def check(name, ok, detail=''):
    global passed
    assert ok, name + ': ' + str(detail)[-3000:]
    passed += 1
    print('PASS ' + name, flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-panel-') as temp:
    home = Path(temp); tools = home/'tools'; tools.mkdir()
    socket = home/'tmux.sock'; repo = home/'repository'; repo.mkdir()
    env = dict(HOME=temp, PATH=str(tools)+':/usr/bin:/bin', SHELL='/bin/bash',
               LANG='C.UTF-8', TERM='xterm-256color', COLORTERM='truecolor',
               MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1',
               MERCURY_ATTACH='0', MERCURY_IDENTITY_FLAGS='0',
               MERCURY_INITIAL_SEND_SETTLE_SECONDS='0', MERCURY_LAUNCH_CLAIM_WAIT_SECONDS='0')
    def script(name, body):
        p = tools/name; p.write_text('#!/bin/sh\n'+body+'\n'); p.chmod(0o755); return str(p)
    script('tmux', 'exec '+shlex.quote(tmux)+' -S '+shlex.quote(str(socket))+' -f /dev/null "$@"')
    agent = script('agent', 'echo inert-agent; exec sleep 600')
    live = script('live', 'printf "%s %s\\n" "$MERCURY_CLAUDE_PANE" "$MERCURY_CODEX_PANE" > "$HOME/routing"\necho live-log-sentinel; exec sleep 600')
    env.update(MERCURY_CLAUDE_BIN=agent, MERCURY_CODEX_BIN=agent, MERCURY_LIVE_BIN=live)
    def run(*args):
        return subprocess.run(args, env=env, text=True, capture_output=True, timeout=25)
    def tx(*args):
        p = run(str(tools/'tmux'), *args); assert p.returncode == 0, p.stderr; return p.stdout
    def mercury(*args): return run(str(src/'bin/mercury'), *args)
    def panes():
        return {r[1]: dict(id=r[0], left=int(r[2]), top=int(r[3]), width=int(r[4]), height=int(r[5]))
                for line in tx('list-panes', '-t', '=panel-test', '-F', '#{pane_id}\t#{pane_title}\t#{pane_left}\t#{pane_top}\t#{pane_width}\t#{pane_height}').splitlines()
                if (r := line.split('\t'))}
    def capture(pane): return tx('capture-pane', '-p', '-t', pane)
    def wait_for(test):
        until = time.monotonic()+12
        while time.monotonic()<until:
            if test(): return True
            time.sleep(.15)
        return False
    try:
        p = run(str(src/'bin/mercury-init'), str(home/'.mercury')); assert p.returncode == 0, p.stderr
        p = mercury('add-project', 'Panel project', str(repo)); assert p.returncode == 0, p.stderr
        p = mercury('--select', '3', '--session', 'panel-test'); assert p.returncode == 0, p.stderr
        ps = panes()
        check('four named panes', set(ps)=={'claude-code','codex','mercury-panel','mercury-live'}, ps)
        a,b,c,d = (ps[n] for n in ('claude-code','codex','mercury-panel','mercury-live'))
        check('agents above management and logs', a['top']==b['top']==0 and c['top']==d['top']>0 and a['left']==c['left']==0 and b['left']==d['left']>0, ps)
        check('bottom row keeps configured share', 4<=c['height']<=8 and c['height']==d['height'], ps)
        check('coordinator targets only agent panes', wait_for(lambda: (home/'routing').exists()) and (home/'routing').read_text().strip()==a['id']+' '+b['id'], ps)
        check('logs remain on bottom right', wait_for(lambda: 'live-log-sentinel' in capture(d['id'])))
        tx('resize-window','-t','=panel-test','-x','140','-y','40')
        check('management shows project identity', wait_for(lambda: all(s in capture(c['id']) for s in ('MERCURY','Panel project',str(repo)))))
        colored = tx('capture-pane','-e','-p','-t',c['id'])
        check('branding uses burnt orange', '\x1b[38;2;204;85;0m' in colored or '38;2;204;85;0' in colored or '38;5;166' in colored, colored)
        record = next(p for p in (home/'.mercury/projects').glob('*/project.md') if 'project_name: Panel project\n' in p.read_text())
        other = home/'second repo'; other.mkdir()
        data = re.sub(r'^repo_dir: .*$', lambda _: 'repo_dir: '+str(other), record.read_text().replace('Panel project','Renamed $(touch NEVER) project'), flags=re.M)
        tmp = record.with_suffix('.tmp'); tmp.write_text(data); tmp.replace(record)
        check('record changes refresh literally', wait_for(lambda: 'Renamed $(touch NEVER) project' in capture(c['id']) and str(other) in capture(c['id'])), capture(c['id']))
        check('identity text is never executed', not (home/'NEVER').exists() and not (repo/'NEVER').exists())
        saved = record.read_bytes(); record.write_text('protocol_version: 999\n')
        check('invalid record fails visibly without stale identity', wait_for(lambda: 'Project record unavailable' in capture(c['id']) and 'Renamed' not in capture(c['id'])))
        record.write_bytes(saved)
        check('record recovers without relaunch', wait_for(lambda: 'Renamed' in capture(c['id'])))
        before = hashlib.sha256(record.read_bytes()).hexdigest()
        tx('resize-window','-t','=panel-test','-x','60','-y','24')
        check('small pane redraw retains project headline and signature', wait_for(lambda: all(s in capture(c['id']) for s in ('Renamed','powered by MERCURY'))))
        check('panel preserves project record', before==hashlib.sha256(record.read_bytes()).hexdigest())
        p = mercury('add-project','--provisional','New idea'); assert p.returncode==0, p.stderr
        provisional = next(p for p in (home/'.mercury/projects').glob('*/project.md') if 'state: provisional\n' in p.read_text())
        command = 'env MERCURY_PROJECT_NAME=Wrong MERCURY_REPO=/wrong '+shlex.join([str(src/'bin/mercury-panel'),str(provisional.parent),provisional.parent.name])
        pending = tx('new-window','-d','-t','=panel-test','-n','provisional','-P','-F','#{pane_id}',command).strip()
        check('provisional panel awaits registration and ignores stale bindings', wait_for(lambda: 'Awaiting registration' in capture(pending) and 'Wrong' not in capture(pending)))
        new_repo = home/'registered'; new_repo.mkdir()
        p = mercury('add-project','--finalize',provisional.parent.name,'Registered project',str(new_repo)); assert p.returncode==0, p.stderr
        check('registration refreshes the same panel', wait_for(lambda: 'Registered project' in capture(pending) and str(new_repo) in capture(pending)))
        p = run(str(src/'bin/mercury-panel'),str(provisional.parent),provisional.parent.name)
        check('redirected panel is plain and read-only', p.returncode==0 and 'Registered project' in p.stdout and '\x1b' not in p.stdout, p.stderr)
        tx('kill-session','-t','=panel-test')
        # A failure while constructing the new bottom-right pane must clean up the partial session.
        counter = home/'splits'
        script('tmux', 'if [ "$1" = split-window ]; then\n n=$(cat '+shlex.quote(str(counter))+' 2>/dev/null || echo 0); n=$((n+1)); echo "$n" > '+shlex.quote(str(counter))+'\n [ "$n" -ne 3 ] || exit 1\nfi\nexec '+shlex.quote(tmux)+' -S '+shlex.quote(str(socket))+' -f /dev/null "$@"')
        p = mercury('--select','3','--session','panel-test')
        check('fourth-pane split failure aborts launch', p.returncode!=0, p.stdout+p.stderr)
        check('failed layout leaves no partial session', run(str(tools/'tmux'),'has-session','-t','=panel-test').returncode!=0)
    finally:
        run(tmux,'-S',str(socket),'kill-server')
print(f'{passed} passed, 0 failed')
