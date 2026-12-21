# 2026-09-21 — protocol_version: 1
"""Real four-pane launch on a private tmux socket, with inert agent/coordinator stubs."""
import fcntl, hashlib, json, os, pty, re, select, shlex, shutil, signal, struct, subprocess, sys, tempfile, termios, time
from pathlib import Path

src = Path(sys.argv[1]).resolve()
launcher = [os.environ.get('MERCURY_TEST_OLDBASH','bash'), str(src/'bin/mercury')]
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
    config=home/'tmux.conf';config.write_text('')
    tmux_exec = 'exec '+shlex.quote(tmux)+' -S '+shlex.quote(str(socket))+' -f '+shlex.quote(str(config))+' '
    script('tmux', 'if [ "$1" = new-session ]; then\n shift\n '+tmux_exec+'new-session -x "${TEST_PANE_COLUMNS:-191}" -y "${TEST_PANE_ROWS:-54}" "$@"\nfi\n'+tmux_exec+'"$@"')
    agent = script('agent', 'case "$*" in *"debug prompt-input"*) exit 0;; esac\necho inert-agent; exec sleep 600')
    live = script('mercury-live', r'''printf "%s %s\n" "$MERCURY_CLAUDE_PANE" "$MERCURY_CODEX_PANE" > "$HOME/routing"
mkdir -p "$MERCURY_LIVE_DIR"
printf '%s\n' "$$" > "$MERCURY_LIVE_DIR/mercury-live.pid"
printf 'pid: %s\ncollab: %s\nsession: %s\nlaunch_id: %s\nstart: %s\n' "$$" "$MERCURY_COLLAB" "$MERCURY_SESSION" "$MERCURY_LAUNCH_ID" "$(ps -o lstart= -p $$ | sed 's/^ *//')" > "$MERCURY_LIVE_DIR/instance.md"
echo live-log-sentinel
sleep 600 & wait
''')
    env.update(MERCURY_CLAUDE_BIN=agent, MERCURY_CODEX_BIN=agent, MERCURY_LIVE_BIN=live)
    def run(*args):
        return subprocess.run(args, env=env, text=True, capture_output=True, timeout=25)
    def tx(*args):
        p = run(str(tools/'tmux'), *args); assert p.returncode == 0, p.stderr; return p.stdout
    def mercury(*args): return run(*launcher, *args)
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
        # 2026-09-23 — protocol_version: 1: launch leaves normal input; mouse scrolling remains available.
        check('fresh Mercury panes start in normal input mode',all(tx('display-message','-p','-t',p['id'],'#{pane_in_mode}').strip()=='0' for p in ps.values()))
        check('agents above management and logs', a['top']==b['top']==0 and c['top']==d['top']>0 and a['left']==c['left']==0 and b['left']==d['left']>0, ps)
        check('default bottom row is eight lines on a tall terminal', c['height']==d['height']==8 and a['height']==b['height']>8, ps)
        def eight_rows():
            return [int(n) for n in re.findall(r'^[^\d\n]*(\d+) ', capture(c['id']), re.M)]==list(range(1,9))
        check('all eight numbered dashboard rows fit without blank padding', wait_for(eight_rows), capture(c['id']))
        tx('resize-pane','-t',c['id'],'-y','12')
        resized = panes()
        check('user can enlarge the bottom row', resized['mercury-panel']['height']==resized['mercury-live']['height']==12, resized)
        check('coordinator targets only agent panes', wait_for(lambda: (home/'routing').exists()) and (home/'routing').read_text().strip()==a['id']+' '+b['id'], ps)
        check('logs remain on bottom right', wait_for(lambda: 'live-log-sentinel' in capture(d['id'])))
        tx('resize-window','-t','=panel-test','-x','140','-y','40')
        tx('resize-pane','-t',c['id'],'-y','12')
        check('management shows project identity', wait_for(lambda: all(s in capture(c['id']) for s in ('powered by MERCURY','Panel project',str(repo)))))
        colored = tx('capture-pane','-e','-p','-t',c['id'])
        check('branding uses burnt orange', '\x1b[38;2;204;85;0m' in colored or '38;2;204;85;0' in colored or '38;5;166' in colored, colored)
        record = next(p for p in (home/'.mercury/projects').glob('*/project.md') if 'project_name: Panel project\n' in p.read_text())
        collab = record.parent
        runtime = collab/'state/live'; inst = runtime/'instance.md'
        assert wait_for(inst.exists)
        metadata = inst.read_text()
        launch = re.search(r'^launch_id: (.+)$',metadata,re.M).group(1)
        def status(launch_arg=launch):
            p = run('perl',str(src/'packaging/panel-state.pl'),str(collab),collab.name,'panel-test',a['id'],b['id'],str(runtime),launch_arg)
            assert p.returncode==0,p.stderr
            return json.loads(p.stdout)
        live_status=status()
        check('coordinator identity produces a green running light',live_status['coordinator']['label']=='RUNNING' and live_status['coordinator']['tone']=='green',live_status)
        check('agent lights use bound processes',all(v['label']=='RUNNING' for v in live_status['agents'].values()),live_status)
        inst.write_text(re.sub(r'^start: .*$', 'start: unrelated process start',metadata,flags=re.M))
        check('reused PID cannot impersonate coordinator',status()['coordinator']['tone']!='green')
        inst.write_text(metadata.replace('collab: '+str(collab),'collab: /another/project'))
        check('other project metadata cannot turn light green',status()['coordinator']['tone']!='green')
        inst.write_text(metadata)
        foreign=status('wrong-launch')
        check('other launch binding never borrows running agents',foreign['coordinator']['tone']!='green' and all(v['tone']!='green' for v in foreign['agents'].values()),foreign)
        tx('respawn-pane','-k','-t',b['id'],'exec /bin/sh')
        exited=status()
        check('shell left after agent exit is not a running agent',exited['agents']['codex']['label']=='EXITED' and exited['attention']['tone']=='red',exited)
        check('agent exit leaves the dashboard and peer alive',tx('display-message','-p','-t',c['id'],'#{pane_dead}').strip()=='0' and exited['agents']['claude-code']['label']=='RUNNING')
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
        tx('resize-pane','-t',c['id'],'-y','8')
        # 2026-11-22 — protocol_version: 1: a narrow footer keeps the complete version before the branding prefix.
        check('small pane redraw retains project headline and signature', wait_for(lambda: 'Renamed' in capture(c['id']) and re.search(r'MERCURY (dev|unknown|v[0-9.]+|build [0-9]{4}-[0-9]{2}-[0-9]{2}) ', capture(c['id']).splitlines()[-1] if capture(c['id']).splitlines() else '')), capture(c['id']))
        check('panel preserves project record', before==hashlib.sha256(record.read_bytes()).hexdigest())
        p = mercury('add-project','--provisional','New idea'); assert p.returncode==0, p.stderr
        provisional = next(p for p in (home/'.mercury/projects').glob('*/project.md') if 'state: provisional\n' in p.read_text())
        command = 'env MERCURY_PROJECT_NAME=Wrong MERCURY_REPO=/wrong '+shlex.join([str(src/'bin/mercury-panel'),str(provisional.parent),provisional.parent.name])
        pending = tx('new-window','-d','-t','=panel-test','-n','provisional','-P','-F','#{pane_id}',command).strip()
        check('panel refuses inherited identity of another project',
              wait_for(lambda: 'PROJECT IDENTITY/FORMAT REFUSAL' in capture(pending)))
        tx('kill-window','-t',pending)
        command = shlex.join(['env','MERCURY_PROJECT_ID='+provisional.parent.name,
                              'MERCURY_COLLAB='+str(provisional.parent),
                              'MERCURY_PROJECT_NAME=Wrong','MERCURY_REPO=/wrong',
                              str(src/'bin/mercury-panel'),str(provisional.parent),provisional.parent.name])
        pending = tx('new-window','-d','-t','=panel-test','-n','registered','-P','-F','#{pane_id}',command).strip()
        check('provisional panel awaits registration and ignores stale bindings', wait_for(lambda: 'Awaiting registration' in capture(pending) and 'Wrong' not in capture(pending)))
        new_repo = home/'registered'; new_repo.mkdir()
        p = mercury('add-project','--finalize',provisional.parent.name,'Registered project',str(new_repo)); assert p.returncode==0, p.stderr
        check('registration refreshes the same panel', wait_for(lambda: 'Registered project' in capture(pending) and str(new_repo) in capture(pending)))
        p = run(str(src/'bin/mercury-panel'),str(provisional.parent),provisional.parent.name)
        check('redirected panel is plain and read-only', p.returncode==0 and 'Registered project' in p.stdout and '\x1b' not in p.stdout, p.stderr)
        tx('kill-session','-t','=panel-test')
        for rows in (24, 80, 12):
            env['TEST_PANE_ROWS']=str(rows)
            p=mercury('--select','3','--session','panel-test'); assert p.returncode==0,p.stdout+p.stderr
            current=panes(); bottom=current['mercury-panel']['height']; top=current['claude-code']['height']
            check('fixture uses requested window height '+str(rows),top+bottom+1==rows,current)
            check('compact default on '+str(rows)+'-line terminal', bottom==current['mercury-live']['height'] and bottom==min(8,(rows-2)//2) and top>bottom, current)
            tx('kill-session','-t','=panel-test')
        env['TEST_PANE_ROWS']='54'
        env['MERCURY_LIVE_PERCENT']='40'
        p=mercury('--select','3','--session','panel-test'); assert p.returncode==0,p.stdout+p.stderr
        current=panes()
        check('explicit percentage still overrides compact default', current['mercury-panel']['height']==current['mercury-live']['height']==21, current)
        tx('kill-session','-t','=panel-test')
        del env['MERCURY_LIVE_PERCENT']
        # A real attached terminal must not expand an initially detached 80x24 layout.
        config.write_text('set -g status 2\n')
        script('tmux',tmux_exec+'"$@"')
        for expected in (8,11):
            master,slave=pty.openpty()
            fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',54,191,0,0))
            proc=subprocess.Popen([*launcher,'--select','3','--session','panel-test'],
                                  env={**env,'MERCURY_ATTACH':'1'},stdin=slave,stdout=slave,stderr=slave)
            terminal_output=bytearray()
            def attached():
                if select.select([master],[],[],.05)[0]: terminal_output.extend(os.read(master,65536))
                p=run(str(tools/'tmux'),'list-clients','-t','=panel-test','-F','#{client_width}x#{client_height}')
                return p.returncode==0 and '191x54' in p.stdout
            try:
                check('launcher attaches to actual terminal',wait_for(attached),terminal_output.decode(errors='replace'))
                current=panes()
                check('first attach is compact' if expected==8 else 'reattach preserves manual resize',
                      wait_for(lambda: panes()['mercury-panel']['height']==panes()['mercury-live']['height']==expected),panes())
                if expected==8:
                    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',60,191,0,0));proc.send_signal(signal.SIGWINCH)
                    check('window still follows terminal enlargement',wait_for(lambda: tx('display-message','-p','-t',current['codex']['id'],'#{window_height}').strip()=='58'))
                    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',54,191,0,0));proc.send_signal(signal.SIGWINCH)
                    check('window still follows terminal reduction',wait_for(lambda: tx('display-message','-p','-t',current['codex']['id'],'#{window_height}').strip()=='52'))
                tx('resize-pane','-t',current['mercury-panel']['id'],'-y','11')
                check('attached user resize remains available',panes()['mercury-panel']['height']==11)
                tx('detach-client','-s','panel-test')
                proc.wait(timeout=10)
            finally:
                if proc.poll() is None:proc.kill();proc.wait()
                os.close(master);os.close(slave)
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
