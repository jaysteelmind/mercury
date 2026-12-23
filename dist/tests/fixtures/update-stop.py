# 2026-09-21 — protocol_version: 1
"""Real tmux shutdown on a private socket; never targets the caller's HOME/server."""
import fcntl, json, os, shlex, shutil, subprocess, sys, tempfile, time
from pathlib import Path
src=Path(sys.argv[1]).resolve(); helper=src/'bin/mercury-update-session'; passed=0
tmux=shutil.which('tmux');assert tmux,'tmux is required for the private-session test'
def check(name,yes,detail=''):
    global passed
    assert yes,name+': '+str(detail)[-2500:]
    passed+=1; print('PASS '+name,flush=True)
check('shutdown helper shipped',helper.is_file())
with tempfile.TemporaryDirectory(prefix='mercury-stop-') as tmp:
    w=Path(tmp);h=w/'home';h.mkdir();sock=w/'tmux.sock';root=h/'installation';app=root/'versions/old';home=h/'.mercury'
    (app/'bin').mkdir(parents=True);home.mkdir()
    (app/'.mercury-install-root').write_text(f'current_link: {root}/current\nworkspace: {home}\n')
    (root/'current').symlink_to(app)
    other=h/'other/versions/old';(other/'bin').mkdir(parents=True)
    (other/'.mercury-install-root').write_text(f'current_link: {h}/other/current\n')
    env=dict(HOME=str(h),PATH=str(Path(tmux).parent)+':/usr/bin:/bin',SHELL='/bin/bash',TERM='xterm',TMUX_TMPDIR=str(w),TMUX=f'{sock},0,0',MERCURY_TELEMETRY_DISABLE='1')
    def tm(*args,ok=True):
        p=subprocess.run(['tmux','-S',str(sock),*args],env=env,text=True,capture_output=True)
        if ok: assert p.returncode==0,p.stderr
        return p
    def session(name,application=None):
        tm('new-session','-d','-s',name,'sleep 120')
        if application:
            tm('set-environment','-t','='+name,'MERCURY_APP',str(application))
            tm('set-environment','-t','='+name,'MERCURY_COLLAB',str(home/'projects'/name))
        return int(tm('list-panes','-t','='+name,'-F','#{pane_pid}').stdout.strip())
    def run(*args):return subprocess.run(['perl',str(helper),*args],env=env,cwd=app,text=True,capture_output=True,timeout=30)
    def wait_server_exit(pid):
        # kill-server replies before its socket cleanup/process exit. Starting a
        # replacement on that socket immediately can race the old server.
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            p=subprocess.run(['ps','-o','stat=','-p',str(pid)],env=env,capture_output=True,text=True)
            if not p.stdout.strip() or p.stdout.lstrip().startswith('Z'):return
            time.sleep(.05)
        raise AssertionError('private tmux server did not finish shutting down')
    unrelated=subprocess.Popen(['sleep','120'],env=env)
    orphan=None; pending_co=None
    try:
        session('work-one',app);session('custom-name',app);session('mercury-unrelated');session('other-installation',other)
        co=app/'bin/mercury-live';co.write_text('#!/usr/bin/env bash\ntrap "exit 0" TERM\nwhile :; do sleep .1; done\n');co.chmod(0o755)
        orphan=subprocess.Popen(['bash',str(co),'run'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        sentinel=home/'HANDOFF.md';sentinel.write_text('preserved checkpoint')
        p=run('stop',str(root/'current'),str(home))
        check('owned sessions stopped',p.returncode==0 and tm('has-session','-t','=work-one',ok=False).returncode!=0 and tm('has-session','-t','=custom-name',ok=False).returncode!=0,p.stdout+p.stderr)
        orphan.wait(timeout=5)
        check('orphan coordinator stopped',orphan.returncode is not None)
        check('foreign sessions and process survive',tm('has-session','-t','=mercury-unrelated',ok=False).returncode==0 and tm('has-session','-t','=other-installation',ok=False).returncode==0 and unrelated.poll() is None)
        check('checkpoint retained',sentinel.read_text()=='preserved checkpoint')
        check('shutdown retry is idempotent',run('stop',str(root/'current'),str(home)).returncode==0)
        # A PID file alone is not process identity: never signal a recycled/unrelated PID.
        live=home/'state/live';live.mkdir(parents=True);(live/'mercury-live.pid').write_text(str(unrelated.pid)+'\n')
        p=run('stop',str(root/'current'),str(home))
        check('unrelated pid file never authorizes killing',unrelated.poll() is None,p.stderr)
        (live/'mercury-live.pid').unlink()
        session('shared-owned',app)
        tm('link-window','-s','=shared-owned:0','-t','=mercury-unrelated:1')
        p=run('stop',str(root/'current'),str(home))
        check('shared foreign window refuses before shutdown',p.returncode!=0 and 'shares a tmux window' in p.stderr and tm('has-session','-t','=shared-owned',ok=False).returncode==0)
        tm('unlink-window','-t','=mercury-unrelated:1')
        p=run('stop',str(root/'current'),str(home))
        check('separating shared window allows shutdown',p.returncode==0,p.stdout+p.stderr)
        # Detached worker must survive destruction of its own invoking tmux pane and log completion.
        worker=w/'worker.sh';done=w/'done'
        worker.write_text('#!/usr/bin/env bash\nset -e\nperl '+shlex.quote(str(helper))+' stop '+shlex.quote(str(root/'current'))+' '+shlex.quote(str(home))+'\nsleep .2\nprintf complete > '+shlex.quote(str(done))+'\n')
        command=shlex.join(['perl',str(helper),'run',str(root),'bash',str(worker)])
        tm('new-session','-d','-s','caller','bash --noprofile --norc')
        tm('set-environment','-t','=caller','MERCURY_APP',str(app))
        tm('set-environment','-t','=caller','MERCURY_COLLAB',str(home/'projects/caller'))
        tm('send-keys','-t','=caller:0.0',command,'Enter')
        deadline=time.monotonic()+15
        while time.monotonic()<deadline and not done.exists():time.sleep(.1)
        check('updater survives closing calling pane',done.exists() and tm('has-session','-t','=caller',ok=False).returncode!=0)
        deadline=time.monotonic()+5
        while time.monotonic()<deadline and not list(root.glob('update-run-*/status')):time.sleep(.1)
        records=list(root.glob('update-run-*/status'))
        check('detached result is durable',records and records[0].read_text().strip()=='0')
        p=run('run',str(root),'bash','-c','echo failure-detail; exit 7')
        check('runner propagates failure and output',p.returncode==7 and 'failure-detail' in p.stdout,p.stdout+p.stderr)
        # tmux sanitizes tab delimiters when the caller has no TERM.
        bare_env={k:v for k,v in env.items() if k!='TERM'}
        p=subprocess.run(['perl',str(helper),'stop',str(root/'current'),str(home)],env=bare_env,capture_output=True,text=True)
        check('shutdown inspection works without TERM',p.returncode==0,p.stdout+p.stderr)
        # Sole-session server shutdown leaves a stale socket on some tmux versions.
        server_pid=int(tm('display-message','-p','#{pid}').stdout.strip())
        tm('kill-server');wait_server_exit(server_pid)
        session('sole-owned',app)
        server_pid=int(tm('display-message','-p','#{pid}').stdout.strip())
        p=run('stop',str(root/'current'),str(home))
        check('last owned server stops successfully',p.returncode==0,p.stdout+p.stderr)
        wait_server_exit(server_pid)
        import socket
        stale=socket.socket(socket.AF_UNIX);stale.bind(str(w/'stale.sock'));stale.close()
        stale_env={**env,'TMUX':f'{w}/stale.sock,0,0'}
        p=subprocess.run(['perl',str(helper),'stop',str(root/'current'),str(home)],env=stale_env,capture_output=True,text=True)
        check('stale socket does not block update',p.returncode==0,p.stdout+p.stderr)
        session('mercury-unrelated');session('other-installation',other)
        # Real source updater + installer with a tiny application fixture; package inventory is real.
        fixture=w/'source'; (fixture/'bin').mkdir(parents=True); (fixture/'packaging').mkdir()
        for tool in ['mercury-update','mercury-update-session','mercury-package','mercury-install-state.sh','mercury-resolve.sh','mercury-workspace.sh']:
            shutil.copy2(src/'bin'/tool,fixture/'bin'/tool)
        shutil.copy2(src/'install.sh',fixture/'install.sh')
        shutil.copy2(src/'packaging/project-record.pl',fixture/'packaging/project-record.pl')
        shutil.copy2(co,fixture/'bin/mercury-live')
        launcher=fixture/'bin/mercury'
        launcher.write_text('''#!/usr/bin/env bash
set -e
case "$1" in
 package)
  shift
  if [ "$1" = build ]; then
   shift; while [ $# -gt 0 ]; do case "$1" in --source) source="$2";shift 2;; --output) output="$2";shift 2;; *) shift;; esac;done
   mkdir -p "$output"; cp -pR "$source/." "$output/"; echo 'BUILD PASS'
  else exec "$(dirname "$0")/mercury-package" "$@"; fi;;
 doctor) [ "${FAIL_CHECK:-0}" != 1 ];;
 *) exit 0;;
esac
''');launcher.chmod(0o755);shutil.copy2(launcher,fixture/'bin/mercurynew')
        (fixture/'PROTOCOL_VERSION').write_text('1\n');(fixture/'.gitignore').write_text('')
        (fixture/'packaging/manifest.tsv').write_text('ship\tprefix\tbin/\ttest\nship\tprefix\tpackaging/\ttest\nship\texact\tinstall.sh\ttest\nship\texact\t.gitignore\ttest\nship\texact\tPROTOCOL_VERSION\ttest\n')
        (home/'STARTUP.md').write_text('startup\n');(home/'PROTOCOL_VERSION').write_text('1\n')
        bins=h/'bins';bins.mkdir()
        p=subprocess.run(['bash',str(fixture/'install.sh'),'--install','--confirm','--source',str(fixture),
            '--install-dir',str(root/'versions/v1'),'--current-link',str(root/'current'),'--bin-dir',str(bins),
            '--workspace',str(home),'--project',str(w),'--version','v1'],env=env,cwd=w,capture_output=True,text=True)
        check('real installer fixture ready',p.returncode==0,p.stdout+p.stderr)
        v1=(root/'current').resolve();session('updating',v1)
        def update(*args,extra=None):
            return subprocess.run(['bash',str(root/'current/bin/mercury-update'),'--source',str(fixture),
                '--installed',str(root/'current'),'--bin-dir',str(bins),'--workspace',str(home),'--project',str(w),*args],
                env={**env,**(extra or {})},cwd=w,capture_output=True,text=True,timeout=90)
        # A new launch cannot reserve a runtime while activation holds the install lock.
        source_text=(src/'bin/mercury').read_text()
        claim=source_text[source_text.index('mercury_claim_step() {'):source_text.index('\nmercury_home_lock_wait()')]
        claim_script=w/'claim.sh';claim_script.write_text(claim+'\nmercury_home_lock_wait() { echo 0; }\nmercury_claim_step acquire\n')
        lock=(root/'.install.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            live=w/'runtime';live.mkdir()
            p=subprocess.run(['bash',str(claim_script)],env={**env,'LIVE_DIR':str(live),'SESSION':'test','MERCURY_LAUNCH_ID':'test','HOME_ROOT':str(home),'MERCURY_INSTALL_ROOT_DIR':str(root)},capture_output=True,text=True)
            check('new launcher refuses admission during installation',p.returncode==0 and 'transaction install-lock-held' in p.stdout and not (live/'launch.claim').exists(),p.stdout+p.stderr)
        finally:lock.close()
        (fixture/'bin/payload').write_text('new version')
        p=update('--dry-run','--version','v2')
        check('dry run preserves live sessions',p.returncode==0 and tm('has-session','-t','=updating',ok=False).returncode==0 and (root/'current').resolve()==v1,p.stdout+p.stderr)
        p=update('--confirm','--version','bad',extra={'FAIL_CHECK':'1'})
        check('failed candidate check never stops sessions',p.returncode!=0 and tm('has-session','-t','=updating',ok=False).returncode==0 and (root/'current').resolve()==v1,p.stdout+p.stderr)
        stubborn_path=app/'bin/mercury-live';original_co=stubborn_path.read_text()
        stubborn_path.write_text('#!/usr/bin/env bash\ntrap "" TERM\nwhile :; do sleep .1; done\n')
        stubborn=subprocess.Popen(['bash',str(stubborn_path),'run'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        time.sleep(.1)
        try:
            p=update('--confirm','--version','stubborn')
            check('shutdown refusal preserves current version',p.returncode!=0 and (root/'current').resolve()==v1 and 'did not stop after TERM' in p.stdout,p.stdout+p.stderr)
        finally:
            stubborn.kill();stubborn.wait(timeout=5);stubborn_path.write_text(original_co)
        session('updating',v1)
        p=update('--confirm','--version','v2')
        check('default update stops sessions and activates',p.returncode==0 and tm('has-session','-t','=updating',ok=False).returncode!=0 and (root/'current').resolve()==root/'versions/v2' and 'UPDATE_STOP' in p.stdout,p.stdout+p.stderr)
        check('other installation and unrelated session survive real update',tm('has-session','-t','=other-installation',ok=False).returncode==0 and tm('has-session','-t','=mercury-unrelated',ok=False).returncode==0)
        session('pending',root/'versions/v2');(fixture/'bin/payload').write_text('third version')
        pending_co=subprocess.Popen(['bash',str(root/'versions/v2/bin/mercury-live'),'run'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        p=update('--confirm','--defer','--version','v3')
        check('explicit defer keeps live session and stages',p.returncode==0 and (root/'pending').exists() and tm('has-session','-t','=pending',ok=False).returncode==0,p.stdout+p.stderr)
        p=update()
        check('unconfirmed explicit source cannot activate pending',p.returncode!=0 and (root/'pending').exists() and (root/'current').resolve()==root/'versions/v2' and tm('has-session','-t','=pending',ok=False).returncode==0,p.stdout+p.stderr)
        p=update('--confirm')
        check('normal retry activates pending and stops session',p.returncode==0 and (root/'current').resolve()==root/'versions/v3' and not (root/'pending').exists() and tm('has-session','-t','=pending',ok=False).returncode!=0,p.stdout+p.stderr)
    finally:
        tm('kill-server',ok=False)
        for proc in [orphan,pending_co,unrelated]:
            if proc and proc.poll() is None:proc.terminate();proc.wait(timeout=5)
print(f'{passed} passed, 0 failed')
