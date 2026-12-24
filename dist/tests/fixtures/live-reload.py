"""Private tmux, real panel and live, two stand-in seats. Simulate only release delivery."""
import os, shutil, subprocess, sys, tempfile, time, json
from pathlib import Path
src = Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory(prefix='live-reload-') as tmp:
    home = Path(tmp)
    session = 'reload'
    launch = 'l-20261223T000000Z-10'
    env = dict(HOME=tmp, PATH='/usr/bin:/bin', SHELL='/bin/bash', LANG='C.UTF-8',
               TERM='xterm-256color', MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1')
    def call(*args):
        return subprocess.check_output(args, env=env, text=True,timeout=30).strip()
    def tx(*args):
        return call('tmux','-S',home/'sock','-f','/dev/null',*args)
    def wait(test,timeout=12):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if test(): return
            time.sleep(.1)
        raise AssertionError('timed out')
    root=home/'.mercury'
    call(src/'bin/mercury-init',root)
    collab=root/'projects/mercury'
    live=collab/'state/live'
    live.mkdir(parents=True,exist_ok=True)
    (collab/'HANDOFF.md').write_text('protocol_version: 1\nstatus: idle\n')
    current=home/'current'
    old,new=[home/'versions'/v for v in ('v7.1','v7.2')]
    for app,sha in ((old,'a'),(new,'b')):
        for sub in ('bin','packaging'):
            shutil.copytree(src/sub,app/sub)
        (app/'PROTOCOL_VERSION').write_text('1\n')
        (app/'.mercury-install-root').write_text(f'protocol_version: 1\nversion: {app.name}\nrelease: {app.name}\nchannel_commit: {sha*40}\nstate_schema: 1\ncurrent_link: {current}\ninventory_hash: {"c"*64}\n')
        (app/'bin/mercury-package').write_text('#!/bin/sh\necho inventory_hash='+'c'*64+'\n')
    current.symlink_to(old)
    update=dict(current='v7.1',latest='v7.2',commit='b'*40,actionable=True,label='update now',checked_at=int(time.time()))
    (old/'packaging/panel-state.pl').write_text('$|=1; print q{'+json.dumps(dict(project_id='mercury',mercury_update=update))+'}.chr(10); sleep 600;')
    (old/'bin/mercury-update').write_text('#!/bin/sh\nln -sfn "$HOME/versions/v7.2" "$HOME/current"\n')
    try:
        tx('new-session','-d','-s',session,'-x','125','-y','40','sleep 180')
        for i in range(3): tx('split-window','-d','-t','%0','sleep 180')
        binding=dict(MERCURY_COLLAB=collab,MERCURY_HOME=root,MERCURY_SESSION=session,
                     MERCURY_LAUNCH_ID=launch,MERCURY_PROJECT_ID='mercury',MERCURY_LIVE_DIR=live,
                     MERCURY_LEFT_PANE='%0',MERCURY_RIGHT_PANE='%2')
        for k,v in dict(binding,MERCURY_APP=old).items():tx('set-environment','-t',session,k,str(v))
        tx('respawn-pane','-k','-t','%3','env',*[f'{k}={v}' for k,v in binding.items()],
           'MERCURY_AUDIT=0','MERCURY_DISCOVERY=off','MERCURY_WORKFLOW=1','MERCURY_SUPERVISOR_INTERVAL=1',
           'MERCURY_BATON_RECONCILE_SECONDS=1','MERCURY_PHASE_WALKER_SECONDS=1',old/'bin/mercury-live','run')
        def owner(app):
            return (live/'instance.md').exists() and f'app: {app}/bin\n' in (live/'instance.md').read_text()
        wait(lambda:owner(old))
        pid=(live/'mercury-live.pid').read_text()
        def seats():
            return sorted(l for l in tx('list-panes','-F','#{pane_id} #{pane_pid} #{pane_tty}').splitlines() if l.startswith(('%0 ','%2 ')))
        # A partial terminal line must survive along with the active foreground job.
        tx('send-keys','-t','%0','-l','draft kept across update')
        before=seats()
        assert len(before)==2
        # The initial coordinator remains authoritative on incompatible
        # metadata, a failed standby and failure after provisional publication.
        current.unlink()
        current.symlink_to(new)
        host=tx('show-options','-qv','-t','%1','@mercury_reload')
        assert host and Path(host).is_socket()
        def refused(sha='b'):
            result=subprocess.run(['perl',old/'packaging/live-reload.pl','request',sha*40,'v7.2',
                collab,'mercury',session,'%0','%2',live,launch],env=dict(env,TMUX=str(home/'sock')+',0,0',TMUX_PANE='%1'),
                capture_output=True,timeout=18)
            assert result.returncode!=0 and owner(old) and seats()==before, result
            assert (live/'mercury-live.pid').read_text()==pid
            assert tx('show-environment','-t',session,'MERCURY_APP')=='MERCURY_APP='+str(old)
            os.kill(int(pid),0)
            wait(lambda:not (Path(host).parent/'1/switch').exists())
        refused('d')
        import fcntl
        with open(home/'.install.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            refused()
        print('PASS concurrent installation refused')
        marker=new/'.mercury-install-root'
        original=marker.read_text()
        marker.write_text(original.replace('c'*64,'d'*64))
        refused()
        marker.write_text(original)
        print('PASS inventory mismatch refused')

        (new/'PROTOCOL_VERSION').write_text('2\n')
        refused()
        (new/'PROTOCOL_VERSION').write_text('1\n')
        print('PASS changed release and protocol refused')
        program=new/'bin/mercury-live'
        good=program.read_text()
        program.write_text('#!/bin/bash\nexit 19\n')
        refused()
        print('PASS failed candidate leaves original coordinator running')
        program.write_text(good.replace('    mkdir "$RELOAD_DIR/ready"', '    mkdir "$RELOAD_DIR/ready"\n    while [ ! -d "$standby/verify" ]; do sleep .02; done\n    exit 19'))
        refused()
        print('PASS failed takeover restores both live metadata and tmux binding')
        program.write_text(good.replace('sup_spawn() {', 'sup_spawn() {\n  [ "$1" != 0 ] || exit 19'))
        refused()
        print('PASS worker startup failure rolls back before enabling input')
        program.write_text(good.replace('    audit_register register\n', '    audit_register register\n    exit 19\n'))
        refused()
        print('PASS failure after go restores paused coordinator')
        program.write_text(good.replace('mkdir "$RELOAD_DIR/running";', 'mkdir "$RELOAD_DIR/running"; sleep .4; exit 19;'))
        refused()
        print('PASS startup crash during grace period restores paused coordinator')
        program.write_text(good.replace('mkdir "$RELOAD_DIR/running";', 'mkdir "$RELOAD_DIR/running"; kill -STOP "${SUP_PIDS[0]}";'))
        refused()
        print('PASS stopped replacement worker prevents takeover')
        program.write_text(good.replace('mkdir "$RELOAD_DIR/running";', 'mkdir "$RELOAD_DIR/running"; tmux set-environment -t "$SESSION" MERCURY_APP /changed;'))
        refused()
        print('PASS changed provisional session binding prevents takeover')
        program.write_text(good)
        with open(live/'shutdown.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            refused()
        print('PASS concurrent shutdown keeps original coordinator')
        current.unlink()
        current.symlink_to(old)
        tx('respawn-pane','-k','-t','%1',old/'bin/mercury-panel',collab,'mercury',session,'%0','%2',live,launch)
        def panel(): return tx('capture-pane','-p','-t','%1')
        wait(lambda:'Update available' in panel())
        tx('send-keys','-t','%1','Up','Right')
        wait(lambda:'Update Mercury v7.2' in panel())
        tx('send-keys','-t','%1','y')
        wait(lambda:owner(new) and 'MERCURY v7.2' in panel(),22)
        assert pid!=(live/'mercury-live.pid').read_text() and seats()==before
        assert tx('show-environment','-t',session,'MERCURY_APP')=='MERCURY_APP='+str(new)
        assert not Path('/proc',pid.strip()).exists()
        assert tx('display-message','-p','-t','%0','#{pane_pipe}')=='1'
        assert tx('display-message','-p','-t','%2','#{pane_pipe}')=='1'
        time.sleep(1.3)
        assert owner(new) and 'MERCURY v7.2' in panel()
        os.kill(int((live/'mercury-live.pid').read_text()),0)
        print('PASS panel and live switched while both seats retained their PIDs and terminals')
        assert 'draft kept across update' in tx('capture-pane','-p','-t','%0')
        print('PASS unsent terminal line preserved')
        assert str(old/'bin/mercury-forensics') not in call('ps','-eo','args=')
        print('PASS no recorder left running from previous version')
        third=home/'versions/v7.3'
        shutil.copytree(new,third)
        (third/'.mercury-install-root').write_text(original.replace('v7.2','v7.3').replace('b'*40,'d'*40))
        current.unlink()
        current.symlink_to(third)
        # A link change alone (explicit --activate-now) is not a reload request.
        prior=(live/'mercury-live.pid').read_text()
        notice=home/'reload-request'
        notice.write_text('v7.3 '+'a'*40+'\n')
        time.sleep(2)
        assert owner(new) and (live/'mercury-live.pid').read_text()==prior
        print('PASS stale notification cannot reload a different release')
        temp=home/'next-notice'
        temp.write_text('v7.3 '+'d'*40+'\n')
        temp.replace(notice)
        wait(lambda:owner(third) and 'MERCURY v7.3' in panel(),22)
        assert seats()==before and (live/'mercury-live.pid').read_text()!=prior
        print('PASS terminal update switches coordinator and panel without touching seats')
        def process_running(pid):
            p=subprocess.run(['ps','-o','stat=','-p',pid],capture_output=True,text=True)
            return p.returncode==0 and not p.stdout.strip().startswith('Z')
        dispatchers=sorted((Path(host).parent).glob('*/workers'),key=lambda path:int(path.parent.name))[-1].read_text().splitlines()[:8]
        assert all(process_running(pid) for pid in dispatchers)
        os.kill(int((live/'mercury-live.pid').read_text()),9)
        wait(lambda:'Automatic handoffs are paused' in tx('capture-pane','-p','-t','%3'))
        assert seats()==before
        wait(lambda:not any(process_running(pid) for pid in dispatchers))
        print('PASS post-commit coordinator loss leaves visible recovery guidance')
    except Exception:
        for p in ('%1','%3'):
            try: print(tx('capture-pane','-p','-t',p)[-700:])
            except subprocess.CalledProcessError: pass
        raise
    finally:
        tx('kill-server')
    wait(lambda:not Path(host).parent.exists())
    print('PASS supervisor removed private control directory')
