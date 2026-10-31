# 2026-09-23 — protocol_version: 1
"""Graceful dashboard exit: disposable HOME, private tmux, inert agent processes."""
import concurrent.futures, fcntl, json, os, pty, re, select, shlex, signal, struct, subprocess, sys, tempfile, termios, time
from pathlib import Path
src = Path(sys.argv[1]).resolve()
# A runner timeout or hangup must still reach the finally/with cleanup below (private tmux server, temp HOME).
for _sig in (signal.SIGTERM, signal.SIGHUP): signal.signal(_sig, lambda n, _f: sys.exit(128 + n))
passed = 0
def check(name, ok, detail=''):
    global passed
    assert ok, name + ': ' + str(detail)[-2500:]
    passed += 1
    print('PASS ' + name, flush=True)
def wait(test, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test(): return True
        time.sleep(.05)
    return False
check('shutdown helper is shipped and executable', os.access(src/'bin/mercury-shutdown', os.X_OK))
with tempfile.TemporaryDirectory(prefix='mercury-shutdown-') as td:
    home=Path(td);repo=home/'repo';repo.mkdir();sock=home/'tmux.sock'
    env=dict(HOME=td,PATH='/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',
        MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_FORENSICS='0',MERCURY_AUDIT='0',
        MERCURY_SHUTDOWN_TIMEOUT='12',MERCURY_SHUTDOWN_MESSAGE_SECONDS='.25',
        MERCURY_HANDOFF_AUTO_INPUT='0',MERCURY_PEER_AUTO_INPUT='0',MERCURY_PRESENCE_AUTO_INPUT='0',
        MERCURY_PRESENCE_TRIGGER_AUTO_INPUT='0')
    def run(*args, extra=None):
        return subprocess.run(args,env={**env,**(extra or {})},text=True,capture_output=True,timeout=15)
    def must(*args, extra=None):
        p=run(*args,extra=extra);assert p.returncode==0,(args,p.stdout,p.stderr);return p.stdout
    must(str(src/'bin/mercury-init'),str(home/'.mercury'))
    must(str(src/'bin/mercury'),'add-project','Exitcheck',str(repo))
    collab=home/'.mercury/projects/exitcheck';live=collab/'state/live';live.mkdir(parents=True,exist_ok=True)
    statefile=live/'shutdown.json'
    functions=home/'live-functions'
    functions.write_text((src/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
    def coordinator(binding,body):
        values={**bound,'MERCURY_SESSION':binding[0],'MERCURY_LAUNCH_ID':binding[1],
            'MERCURY_CLAUDE_PANE':binding[2],'MERCURY_JAIHARNESS_PANE':binding[3],'MERCURY_LIVE_DIR':str(live)}
        return run('bash','-c','. "$1"; LIVE_SELF_DIR="$2"; '+body,'shutdown-test',str(functions),str(src/'bin'),extra=values)
    def inbox(agent):return list((collab/'state/inbox'/agent).glob('*.md'))

    bound=dict(MERCURY_HOME=str(home/'.mercury'),MERCURY_COLLAB=str(collab),MERCURY_PROJECT_ID='exitcheck')
    def team(*args):return run(str(src/'bin/mercury-team'),*args,extra=bound)
    def set_lead(agent):
        p=team('status');assert p.returncode==0,p.stderr
        p=team('set',agent,'--expect-revision',str(json.loads(p.stdout)['revision']),'--operator-request','Set test lead for exit checks.')
        assert p.returncode==0,p.stderr
    def set_mode(value):
        p=team('status');assert p.returncode==0,p.stderr
        p=team('mode',value,'--expect-revision',str(json.loads(p.stdout)['revision']),'--operator-request','Choose the test active agent.')
        assert p.returncode==0,p.stderr
    set_lead('jaiharness')
    def tx(*args):return must('tmux','-S',str(sock),'-f','/dev/null',*args)
    def exists(name):return run('tmux','-S',str(sock),'has-session','-t','='+name).returncode==0
    def state():
        if not statefile.exists():return {}
        return json.loads(statefile.read_text())
    def cmd(action,*args,extra=None):
        return run(str(src/'bin/mercury-shutdown'),action,str(collab),'exitcheck',*args,extra={**bound,**(extra or {})})
    def shot(pane):return tx('capture-pane','-p','-t',pane)
    sleeper='exec /bin/sh -c '+shlex.quote('trap "exit 0" TERM; while :; do sleep 1; done')
    stubborn_pid=None
    stubborn_script=home/'stubborn.py';stubborn_record=home/'stubborn.pid'
    stubborn_script.write_text('import os, signal, time\nfrom pathlib import Path\nos.setsid()\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nsignal.signal(signal.SIGHUP, signal.SIG_IGN)\nPath('+repr(str(stubborn_record))+').write_text(str(os.getpid()))\nwhile True: time.sleep(1)\n')
    def running(pid):
        p=run('ps','-o','stat=','-p',str(pid))
        return p.returncode==0 and bool(p.stdout.strip()) and not p.stdout.strip().startswith('Z')
    generation=0
    clients=[]
    def agent_control(binding, agent):return home/(binding[0]+'-'+agent)
    def agent_mode(binding,agent,mode):
        control=agent_control(binding,agent);control.mkdir(exist_ok=True);(control/'mode').write_text(mode)
    def setup(with_foreign=True, mode='hold'):
        global generation
        generation+=1;session='exit'+str(generation);launch='l-exit-'+str(generation)
        cp=tx('new-session','-d','-s',session,'-x','100','-y','38','-P','-F','#{pane_id}',sleeper).strip()
        dp=tx('split-window','-h','-t',cp,'-P','-F','#{pane_id}',sleeper).strip()
        panel=tx('split-window','-v','-t',cp,'-l','18','-P','-F','#{pane_id}',sleeper).strip()
        coordinator=tx('split-window','-v','-t',dp,'-l','18','-P','-F','#{pane_id}',sleeper).strip()
        values={**bound,'MERCURY_APP':str(src),'MERCURY_SESSION':session,'MERCURY_LAUNCH_ID':launch,'MERCURY_LIVE_DIR':str(live)}
        for key,val in values.items():tx('set-environment','-t','='+session,key,val)
        for agent,pane in [('claude-code',cp),('jaiharness',dp)]:
            control=home/(session+'-'+agent);control.mkdir();(control/'mode').write_text(mode)
            command=shlex.join(['env','MERCURY_AGENT='+agent,'/usr/bin/python3',str(src/'tests/fixtures/shutdown-agent.py'),agent,str(control)])
            tx('respawn-pane','-k','-t',pane,command+'; '+sleeper)
        # Bind both external helper invocations and pane processes to this private server.
        env['TMUX']=str(sock)+','+tx('display-message','-p','-t',cp,'#{pid}').strip()+',0'
        command='env '+shlex.join([k+'='+v for k,v in env.items() if k.startswith('MERCURY_SHUTDOWN_')])+' '+shlex.join([str(src/'bin/mercury-panel'),str(collab),'exitcheck',session,cp,dp,str(live),launch])
        tx('respawn-pane','-k','-t',panel,command+'; '+sleeper)
        (live/'session').write_text(session+'\n')
        pid=tx('display-message','-p','-t',coordinator,'#{pane_pid}').strip()
        (live/'mercury-live.pid').write_text(pid+'\n')
        (live/'instance.md').write_text('pid: '+pid+'\ncollab: '+str(collab)+'\nsession: '+session+'\nlaunch_id: '+launch+'\n')
        if with_foreign and not exists('foreign'):tx('new-session','-d','-s','foreign',sleeper)
        assert wait(lambda:'Exitcheck' in shot(panel)),shot(panel)
        return session,launch,cp,dp,panel
    def start(binding, action='start'):
        session,launch,cp,dp,panel=binding
        return cmd(action,session,cp,dp,str(live),launch)
    def acknowledge(binding,agent,request=None):
        request=request or state()['request_id'];launch=binding[1]
        note=collab/'notes'/agent/(('documents-' if request.startswith('docs-') else 'shutdown-')+request+'.md');note.parent.mkdir(parents=True,exist_ok=True)
        note.write_text('protocol_version: 1\nauthor: '+agent+'\nrequest_id: '+request+'\nlaunch_id: '+launch+'\n\nSaved task progress, verification and next action.\n')
        return cmd('acknowledge',request,agent,str(note),extra={'MERCURY_AGENT':agent,'MERCURY_LAUNCH_ID':launch})
    def kill(binding):
        if exists(binding[0]):tx('kill-session','-t','='+binding[0])
    try:
        # Losing session identity must not prevent releasing our own document-update request.
        binding=setup(mode='hold');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:(agent_control(binding,'jaiharness')/'began').exists())
        worker=state()['worker_pid'];os.kill(worker,signal.SIGSTOP)
        assert wait(lambda:'T' in run('ps','-o','stat=','-p',str(worker)).stdout)
        try:
            tx('set-environment','-t','='+binding[0],'MERCURY_LAUNCH_ID','changed-launch')
            p=cmd('cancel',state()['request_id'])
            check('changed identity still permits document cancellation without input injection',p.returncode==0 and state()['phase']=='cancelled' and not (agent_control(binding,'jaiharness')/'escapes').exists(),(p.stderr,state()))
        finally:os.kill(worker,signal.SIGCONT)
        kill(binding);statefile.unlink()
        # A slow but successful interruption must retain its chance to update documents.
        binding=setup(mode='busy');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:(agent_control(binding,'jaiharness')/'escapes').exists(),3)
        time.sleep(3)
        check('documents keep waiting for a slowly interrupted lead',state()['phase']=='starting',state())
        agent_mode(binding,'jaiharness','auto')
        check('slowly interrupted lead eventually saves before the original deadline',wait(lambda:state().get('phase')=='complete',8) and ('for '+state()['request_id']) in (repo/'DOCUMENTATION.md').read_text(),state())
        kill(binding);statefile.unlink()
        # Validation itself may cross the save deadline; it may not commit a late receipt.
        binding=setup(mode='hold');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:(agent_control(binding,'jaiharness')/'began').exists())
        worker=state()['worker_pid'];os.kill(worker,signal.SIGSTOP)
        assert wait(lambda:'T' in run('ps','-o','stat=','-p',str(worker)).stdout)
        slow=home/'slow-ack';slow.mkdir();tool=slow/'tmux';tool.write_text('#!/bin/sh\nsleep .4\nexec /usr/bin/tmux "$@"\n');tool.chmod(0o755)
        original_path=env['PATH']
        try:
            saved=state();saved['save_until_mono']=time.monotonic()+.3;statefile.write_text(json.dumps(saved));env['PATH']=str(slow)+':'+original_path
            p=acknowledge(binding,'jaiharness')
            check('document acknowledgement cannot cross the save deadline during validation',p.returncode!=0 and not state()['acks'],(p.stdout,p.stderr,state()))
        finally:env['PATH']=original_path;os.kill(worker,signal.SIGCONT)
        assert wait(lambda:state().get('phase')=='incomplete',5),state()
        kill(binding);statefile.unlink()
        # 2026-10-14 — protocol_version: 1: document updates interrupt and always leave a truthful result.
        for selected in ['jaiharness','claude-code']:
            set_lead(selected);binding=setup(mode='busy')
            for a in ['jaiharness','claude-code']:(agent_control(binding,a)/'after-escape').write_text('auto')
            before=time.monotonic();markers={n:(live/n).read_bytes() for n in ['session','mercury-live.pid','instance.md']}
            p=start(binding,'start-documents');assert p.returncode==0,p.stderr
            deadline=state()['expires']
            check(selected+' document update interrupts busy agents',wait(lambda:all((agent_control(binding,a)/'escapes').exists() for a in ['jaiharness','claude-code']),3),state())
            check(selected+' interrupted updater saves actual repository documentation',wait(lambda:state().get('phase')=='complete',14) and ('saved by '+selected+' for '+state()['request_id']) in (repo/'DOCUMENTATION.md').read_text(),state())
            s=state();check('document receipt never extends its deadline',s['expires']==deadline and time.monotonic()-before<14,s)
            check('document result retains the exact acknowledged bytes',s['documentation']=='agent-reported' and (Path(s['checkpoint']).parent/'agent-checkpoint.md').read_bytes()==Path(s['acks'][selected]['path']).read_bytes(),s)
            check('document saving preserves session and runtime ownership',exists(binding[0]) and all((live/n).read_bytes()==v for n,v in markers.items()))
            check('document saving resumes every process it paused',all('T' not in run('ps','-o','stat=','-p',str(pid)).stdout for pid in s.get('paused',{}) if pid not in s.get('already_paused',{})),s)
            check('document recovery has its own latest pointer',str(Path(s['checkpoint']).parent) in (collab/'state/documents/latest.md').read_text() and '/state/documents/' in s['checkpoint'])
            check('document request is no longer an ordinary-work gate',cmd('active',binding[1]).returncode!=0)
            kill(binding);statefile.unlink()
        set_lead('jaiharness')
        for mode in ['busy','draft','permission','shell','silent','hold']:
            binding=setup(mode=mode);before=time.monotonic();p=start(binding,'start-documents');assert p.returncode==0,p.stderr
            req=state()['request_id']
            check(mode+' documents finish within the budget without closing',wait(lambda:state().get('phase')=='incomplete',14) and exists(binding[0]) and time.monotonic()-before<14,state())
            s=state();check(mode+' documents never report an unsaved refresh as complete',s['documentation']=='pending' and 'pending' in s['message'].lower() and 'Documentation refresh pending' in Path(s['checkpoint']).read_text(),s)
            check(mode+' document recovery retains outcome', (Path(s['checkpoint']).parent/'outcome.json').is_file())
            check(mode+' documents resume paused processes',all('T' not in run('ps','-o','stat=','-p',str(pid)).stdout for pid in s.get('paused',{}) if pid not in s.get('already_paused',{})),s)
            check(mode+' stale document receipt is refused',cmd('begin',req,'jaiharness',extra={'MERCURY_AGENT':'jaiharness','MERCURY_LAUNCH_ID':binding[1]}).returncode!=0)
            if mode in ['draft','permission','shell']:check(mode+' documents preserve unknown input',not (agent_control(binding,'jaiharness')/'input').exists() and not (agent_control(binding,'jaiharness')/'escapes').exists())
            if mode=='hold':check('expired document save is interrupted', (agent_control(binding,'jaiharness')/'escapes').exists())
            kill(binding);statefile.unlink()
        binding=setup(mode='hold');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving' and (agent_control(binding,'jaiharness')/'began').exists())
        req=state()['request_id'];deadline=state()['expires'];pid=state()['worker_pid'];os.kill(pid,signal.SIGKILL)
        check('dead document worker does not reopen ordinary delivery',cmd('active',binding[1]).returncode==0)
        p=cmd('resume',req);check('document worker resumes its original request and deadline',p.returncode==0 and state()['expires']==deadline and state()['request_id']==req,p.stderr)
        p=acknowledge(binding,'jaiharness');assert p.returncode==0,p.stderr
        check('resumed document worker finishes without closing',wait(lambda:state().get('phase')=='complete',14) and exists(binding[0]),state())
        kill(binding);statefile.unlink()
        binding=setup(mode='hold');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');req=state()['request_id']
        p=cmd('cancel',req);check('cancelling documents interrupts the save turn',p.returncode==0 and (agent_control(binding,'jaiharness')/'escapes').exists() and state()['phase']=='cancelled',state())
        check('document cancellation releases paused work',all('T' not in run('ps','-o','stat=','-p',str(pid)).stdout for pid in state().get('paused',{})),state())
        check('document cancellation rejects a late save',acknowledge(binding,'jaiharness').returncode!=0)
        kill(binding);statefile.unlink()
        # A delayed worker cannot reopen or extend the document save window.
        for mode,action in [('silent','begin'),('hold','acknowledge')]:
            binding=setup(mode=mode);p=start(binding,'start-documents');assert p.returncode==0,p.stderr
            assert wait(lambda:state().get('delivery',{}).get('jaiharness',{}).get('submitted_at'))
            if action=='acknowledge':assert wait(lambda:(agent_control(binding,'jaiharness')/'began').exists())
            worker=state()['worker_pid'];os.kill(worker,signal.SIGSTOP)
            assert wait(lambda:'T' in run('ps','-o','stat=','-p',str(worker)).stdout)
            try:
                saved=state();saved['save_until_mono']=time.monotonic()-.1;statefile.write_text(json.dumps(saved))
                p=cmd('begin',saved['request_id'],'jaiharness',extra={'MERCURY_AGENT':'jaiharness','MERCURY_LAUNCH_ID':binding[1]}) if action=='begin' else acknowledge(binding,'jaiharness')
                check('documents '+action+' rejects the expired window',p.returncode!=0,(p.stdout,p.stderr))
            finally:os.kill(worker,signal.SIGCONT)
            check('expired document worker releases its pauses',wait(lambda:state().get('phase')=='incomplete',5) and exists(binding[0]),state())
            check('a submitted documents prompt is not duplicated',len((agent_control(binding,'jaiharness')/'input').read_text().splitlines())==1)
            kill(binding);statefile.unlink()
        binding=setup(mode='hold');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving' and (agent_control(binding,'jaiharness')/'began').exists())
        req=state()['request_id'];worker=state()['worker_pid'];os.kill(worker,signal.SIGKILL)
        saved=state();saved['phase']='finishing';saved['deadline_mono']=time.monotonic()-.1;statefile.write_text(json.dumps(saved))
        p=cmd('resume',req)
        check('documents recover an expired worker during final cleanup',p.returncode==0 and wait(lambda:state().get('phase')=='incomplete',5) and exists(binding[0]),(p.stderr,state()))
        check('recovered cleanup resumes reviewer',all('T' not in run('ps','-o','stat=','-p',str(pid)).stdout for pid in state().get('paused',{})),state())
        kill(binding);statefile.unlink()
        binding=setup(mode='hold');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');worker=state()['worker_pid'];os.kill(worker,signal.SIGSTOP)
        assert wait(lambda:'T' in run('ps','-o','stat=','-p',str(worker)).stdout)
        record=collab/'project.md';original=record.read_bytes();record.write_text('partially edited record')
        check('document editing cannot reopen ordinary work',cmd('active',binding[1]).returncode==0)
        p=cmd('cancel',state()['request_id'])
        check('documents can be cancelled while their project record is being edited',p.returncode==0 and state()['phase']=='cancelled',p.stderr)
        record.write_bytes(original);os.kill(worker,signal.SIGCONT);kill(binding);statefile.unlink()
        binding=setup(mode='hold');outside=home/'documents-outside';outside.mkdir();target=collab/'state/documents';saved=collab/'state/documents-saved';target.rename(saved);target.symlink_to(outside,target_is_directory=True)
        p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        check('unsafe document recovery never claims an update',wait(lambda:state().get('phase')=='failed') and exists(binding[0]) and not list(outside.iterdir()),state())
        p=cmd('cancel',state()['request_id']);check('failed document recovery can be cancelled',p.returncode==0 and cmd('active',binding[1]).returncode!=0,p.stderr)
        target.unlink();saved.rename(target);kill(binding);statefile.unlink()
        binding=setup(mode='hold');before=time.monotonic()
        p=cmd('start-documents',binding[0],binding[2],binding[3],str(live),binding[1],extra={'MERCURY_DOCUMENTS_TIMEOUT':'8'})
        check('documents have an independent timeout override',p.returncode==0 and state()['deadline_mono']<=before+8.5,(p.stderr,state()))
        p=cmd('cancel',state()['request_id']);assert p.returncode==0,p.stderr
        kill(binding);statefile.unlink()
        # 2026-10-14 — protocol_version: 1: bounded exit, independent recovery.
        for selected in ['claude-code','jaiharness']:
            set_lead(selected);binding=setup(mode='busy')
            for a in ['claude-code','jaiharness']:(agent_control(binding,a)/'after-escape').write_text('auto')
            before=time.monotonic();p=start(binding);assert p.returncode==0,p.stderr
            req=state()['request_id'];deadline=state()['expires']
            check(selected+' ordinary exit interrupts both agents',wait(lambda:all((agent_control(binding,a)/'escapes').exists() for a in ['claude-code','jaiharness']),3),state())
            check(selected+' saves and closes within one deadline',wait(lambda:state().get('phase')=='complete',14) and time.monotonic()-before<14 and not exists(binding[0]),state())
            s=state();check('receipt never extends the overall deadline',s['expires']==deadline,s)
            check('save acknowledgement is described honestly',s['documentation']=='agent-reported' and 'Agent-reported documentation update' in Path(s['checkpoint']).read_text(),s)
            check('recovery records current task and baton', 'handoff' in Path(s['checkpoint']).read_text().lower() and (Path(s['checkpoint']).parent/'project.md').exists())
            check('foreign session survives',exists('foreign'))
            check('completed request evidence survives next request', (Path(s['checkpoint']).parent/'outcome.json').is_file())
            statefile.unlink()

        set_lead('jaiharness')
        for mode in ['busy','draft','permission','shell','silent','hold']:
            binding=setup(mode=mode);before=time.monotonic();p=start(binding);assert p.returncode==0,p.stderr
            req=state()['request_id'];deadline=state()['expires']
            check(mode+' closes even without a model checkpoint',wait(lambda:state().get('phase')=='complete',14) and not exists(binding[0]) and time.monotonic()-before<14,state())
            s=state();text=Path(s['checkpoint']).read_text()
            check(mode+' fallback explicitly leaves narrative refresh pending',s['documentation']=='pending' and 'Documentation refresh pending' in text and s['expires']==deadline,s)
            check(mode+' recovery is private',Path(s['checkpoint']).stat().st_mode & 0o077==0)
            if mode in ['draft','permission','shell']:
                check(mode+' never submitted unknown input',all(not (agent_control(binding,a)/'input').exists() for a in ['claude-code','jaiharness']))
            if mode=='draft':check('visible draft preserved in recovery', 'Operator draft' in (Path(s['checkpoint']).parent/'jaiharness-screen.txt').read_text())
            check('late receipt cannot restart a closed exit',cmd('begin',req,'jaiharness',extra={'MERCURY_AGENT':'jaiharness','MERCURY_LAUNCH_ID':binding[1]}).returncode!=0)
            statefile.unlink()

        # A delayed receipt uses the original deadline, and only the selected updater can save.
        binding=setup(mode='silent');p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('delivery',{}).get('jaiharness',{}).get('submitted_at'))
        req=state()['request_id'];deadline=state()['expires'];time.sleep(.5)
        p=cmd('begin',req,'jaiharness',extra={'MERCURY_AGENT':'jaiharness','MERCURY_LAUNCH_ID':binding[1]})
        check('late begin never resets total budget',p.returncode==0 and state()['expires']==deadline,p.stderr)
        check('reviewer cannot acknowledge',acknowledge(binding,'claude-code').returncode!=0 and not state()['acks'])
        p=acknowledge(binding,'jaiharness');assert p.returncode==0,p.stderr
        check('late valid save closes with original deadline',wait(lambda:state().get('phase')=='complete',14) and state()['expires']==deadline,state())
        statefile.unlink()

        # Receipt and acknowledgement expire even when the worker is delayed.
        for mode,action in [('silent','begin'),('hold','acknowledge')]:
            binding=setup(mode=mode);p=start(binding);assert p.returncode==0,p.stderr
            assert wait(lambda:state().get('delivery',{}).get('jaiharness',{}).get('submitted_at'))
            if action=='acknowledge':assert wait(lambda:state().get('phase')=='saving' and (agent_control(binding,'jaiharness')/'began').exists())
            worker=state()['worker_pid'];os.kill(worker,signal.SIGSTOP)
            assert wait(lambda:'T' in run('ps','-o','stat=','-p',str(worker)).stdout)
            try:
                # Clock position models a delayed worker, without changing the request or its identity.
                saved=state();saved['save_until_mono']=time.monotonic()-.1;statefile.write_text(json.dumps(saved))
                if action=='begin':p=cmd('begin',saved['request_id'],'jaiharness',extra={'MERCURY_AGENT':'jaiharness','MERCURY_LAUNCH_ID':binding[1]})
                else:p=acknowledge(binding,'jaiharness')
                check(action+' refuses a save after its window',p.returncode!=0,(p.stdout,p.stderr))
            finally:os.kill(worker,signal.SIGCONT)
            assert wait(lambda:state().get('phase')=='complete',14),state()
            statefile.unlink()

        # A nonstandard direct agent pane cannot be paused under tmux; use recovery promptly.
        binding=setup(mode='busy');control=agent_control(binding,'jaiharness')
        tx('respawn-pane','-k','-t',binding[3],shlex.join(['env','MERCURY_AGENT=jaiharness','/usr/bin/python3',str(src/'tests/fixtures/shutdown-agent.py'),'jaiharness',str(control)]))
        p=start(binding);assert p.returncode==0,p.stderr
        check('direct pane uses bounded recovery instead of a false pause',wait(lambda:state().get('phase')=='complete',14) and state()['documentation']=='pending',state())
        statefile.unlink()

        # Slow preflight does not silently add a second budget.
        binding=setup(mode='silent');shim=home/'slow';shim.mkdir();tool=shim/'tmux'
        tool.write_text('#!/bin/sh\ncase " $* " in *list-sessions*) sleep 1 ;; esac\nexec /usr/bin/tmux "$@"\n');tool.chmod(0o755)
        before=time.time();before_mono=time.monotonic();p=cmd('start',binding[0],binding[2],binding[3],str(live),binding[1],extra={'PATH':str(shim)+':'+env['PATH']})
        assert p.returncode==0,p.stderr
        check('preflight consumes the original total budget',state()['expires']<=before+float(env['MERCURY_SHUTDOWN_TIMEOUT'])+.5 and state()['deadline_mono']<=before_mono+float(env['MERCURY_SHUTDOWN_TIMEOUT'])+.5,state())
        p=cmd('cancel',state()['request_id']);assert p.returncode==0,p.stderr
        kill(binding);statefile.unlink()

        # Cancellation resumes exactly the processes paused by this request.
        binding=setup(mode='hold');p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:bool(state().get('paused')))
        req=state()['request_id'];p=cmd('cancel',req)
        check('cancel resumes paused agents and preserves session',p.returncode==0 and exists(binding[0]) and wait(lambda:all('T' not in run('ps','-o','stat=','-p',str(pid)).stdout for pid in state().get('paused',{}))),state())
        check('cancelled receipt and force are refused',acknowledge(binding,'jaiharness').returncode!=0 and cmd('force',req).returncode!=0)
        kill(binding);statefile.unlink()

        # A pause that existed before the request is not ours to undo.
        binding=setup(mode='hold');peer_root=int(tx('display-message','-p','-t',binding[2],'#{pane_pid}'));peer_pid=next(int(row.split()[0]) for row in run('ps','-eo','pid=,ppid=').stdout.splitlines() if row.split()[1]==str(peer_root))
        os.kill(peer_pid,signal.SIGSTOP);p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:bool(state().get('paused')))
        p=cmd('cancel',state()['request_id'])
        check('cancellation preserves a pre-existing pause',p.returncode==0 and 'T' in run('ps','-o','stat=','-p',str(peer_pid)).stdout)
        os.kill(peer_pid,signal.SIGCONT);kill(binding);statefile.unlink()

        # Final persistence failure occurs after trees pause; dashboard must remain usable.
        binding=setup(mode='silent');p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:bool(state().get('checkpoint')))
        recdir=Path(state()['checkpoint']).parent;recdir.chmod(0o500)
        try:
            check('failed final checkpoint is visible without resuming agent work',wait(lambda:state().get('phase')=='failed',14) and exists(binding[0]) and 'T' not in run('ps','-o','stat=','-p',tx('display-message','-p','-t',binding[4],'#{pane_pid}').strip()).stdout,state())
            check('paused agent work stays paused after failed final write',any('T' in run('ps','-o','stat=','-p',str(pid)).stdout for pid in state()['paused']))
            p=cmd('cancel',state()['request_id']);check('final-write failure remains cancellable',p.returncode==0,p.stderr)
        finally:recdir.chmod(0o700)
        kill(binding);statefile.unlink()

        # An exit takes priority over an in-progress document update.
        binding=setup(mode='hold');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');old=state()['request_id'];p=start(binding)
        check('exit supersedes stalled documents-only request',p.returncode==0 and state()['request_id']!=old,p.stderr)
        check('superseded updater cannot acknowledge',acknowledge(binding,'jaiharness',old).returncode!=0)
        check('superseding exit still closes',wait(lambda:state().get('phase')=='complete',14),state())
        statefile.unlink()

        # Roles choose an updater; they cannot veto an owned session exit.
        for kind in ['invalid','changed']:
            binding=setup(mode='silent');teamfile=collab/'state/team.json';good=teamfile.read_bytes()
            if kind=='invalid':teamfile.write_text('invalid')
            p=start(binding);assert p.returncode==0,p.stderr
            if kind=='changed':set_lead('claude-code')
            check(kind+' team does not block safe fallback exit',wait(lambda:state().get('phase')=='complete',14),state())
            teamfile.write_bytes(good);statefile.unlink()

        # Mutable documentation is not the authority for an already confirmed exit.
        binding=setup(mode='hold');p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving')
        record=collab/'project.md';good=record.read_bytes()
        try:
            record.write_text('partially updated project document\n')
            check('exit intent survives a damaged project record',cmd('active',binding[1]).returncode==0)
            check('owned exit still closes using recovery',wait(lambda:state().get('phase')=='complete',14) and not exists(binding[0]),state())
            check('initial project record is retained for repair', (Path(state()['checkpoint']).parent/'initial-project.md').read_bytes()==good)
        finally:record.write_bytes(good)
        statefile.unlink()

        # Persisted intent gates work even if the worker has failed.
        binding=setup(mode='silent');p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:bool(state().get('checkpoint')))
        req=state()['request_id'];s=state();os.kill(s['worker_pid'],signal.SIGKILL)
        check('dead worker cannot release ordinary work gate',cmd('active',binding[1]).returncode==0)
        p=cmd('resume',req);assert p.returncode==0,p.stderr
        check('resume retains request and deadline',state()['request_id']==req and state()['expires']==s['expires'])
        check('resumed worker finishes exit',wait(lambda:state().get('phase')=='complete',14),state())
        statefile.unlink()

        # Unsafe storage fails truthfully and leaves exit intent latched until cancel.
        binding=setup(mode='silent');target=collab/'state/shutdown';saved=collab/'state/shutdown-saved'
        target.rename(saved);outside=home/'outside';outside.mkdir(exist_ok=True);target.symlink_to(outside,target_is_directory=True)
        p=start(binding);assert p.returncode==0,p.stderr
        check('unsafe recovery path never claims success',wait(lambda:state().get('phase')=='failed') and exists(binding[0]) and not list(outside.iterdir()),state())
        check('failure does not resume ordinary work',cmd('active',binding[1]).returncode==0)
        req=state()['request_id'];p=cmd('cancel',req)
        check('failed exit can be explicitly cancelled',p.returncode==0 and cmd('active',binding[1]).returncode!=0)
        target.unlink();saved.rename(target);kill(binding);statefile.unlink()

        # Changed launch identities and shared windows must remain protected.
        binding=setup();tx('set-environment','-t','='+binding[0],'MERCURY_LAUNCH_ID','replacement')
        p=start(binding);check('mismatched launch is refused before any interruption',p.returncode!=0 and not statefile.exists() and all(not (agent_control(binding,a)/'escapes').exists() for a in ['jaiharness','claude-code']),p.stderr)
        kill(binding)

        binding=setup();tx('link-window','-s','='+binding[0]+':0','-t','=foreign:1')
        p=start(binding);check('shared window refuses exit before mutation',p.returncode!=0 and not statefile.exists() and exists('foreign'),p.stderr)
        tx('unlink-window','-t','=foreign:1');kill(binding)
        binding=setup(mode='auto');foreign_pid=tx('display-message','-p','-t','=foreign:0.0','#{pane_pid}').strip()
        (live/'mercury-live.pid').write_text(foreign_pid+'\n');p=start(binding);assert p.returncode==0,p.stderr
        check('foreign coordinator record prevents teardown',wait(lambda:state().get('phase')=='failed') and exists(binding[0]) and running(int(foreign_pid)),state())
        p=cmd('cancel',state()['request_id']);assert p.returncode==0,p.stderr
        kill(binding);statefile.unlink()

        # Freeze the tree before terminal teardown: no TERM handler may spawn an orphan.
        binding=setup(mode='auto');late=home/'late.pid';script=home/'late.py'
        script.write_text('import os,signal,subprocess,time\nfrom pathlib import Path\ndef end(*a):\n p=subprocess.Popen(["sleep","60"],start_new_session=True)\n Path('+repr(str(late))+').write_text(str(p.pid))\n raise SystemExit\nsignal.signal(signal.SIGTERM,end)\nwhile True: time.sleep(.05)\n')
        coordinator_pane=[x for x in tx('list-panes','-t','='+binding[0],'-F','#{pane_id}').splitlines() if x not in binding[2:]][0]
        tx('respawn-pane','-k','-t',coordinator_pane,shlex.join(['/usr/bin/python3',str(script)]))
        pid=tx('display-message','-p','-t',coordinator_pane,'#{pane_pid}').strip()
        (live/'mercury-live.pid').write_text(pid+'\n');(live/'instance.md').write_text('pid: '+pid+'\nsession: '+binding[0]+'\nlaunch_id: '+binding[1]+'\n')
        p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='complete',14),state()
        late_pid=int(late.read_text()) if late.exists() else None
        try:check('teardown cannot leave a new detached child alive',not late_pid or not running(late_pid))
        finally:
            if late_pid and running(late_pid):os.kill(late_pid,signal.SIGKILL)
        statefile.unlink()

        # Compact dashboard shows the single deadline; no force loop.
        for height in [4,8]:
            binding=setup(mode='silent');panel=binding[4]
            tx('send-keys','-t',panel,'Up','Right','y');assert wait(lambda:state().get('phase')=='starting')
            tx('resize-pane','-t',panel,'-y',str(height))
            check(str(height)+' line exit shows countdown and cancellation',wait(lambda:'remaining' in shot(panel) and 'Esc cancels' in shot(panel),4),shot(panel))
            check('exit has no Force retry loop','Force shutdown' not in shot(panel))
            p=cmd('cancel',state()['request_id']);assert p.returncode==0,p.stderr
            kill(binding);statefile.unlink()
        for selected in ['claude-code','jaiharness']:
            set_lead(selected);binding=setup(mode='auto');pane=binding[2] if selected=='claude-code' else binding[3]
            control=agent_control(binding,selected)
            # An attached client reproduces copy-mode command prompts from the field screenshot.
            master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',38,100,0,0))
            tx('select-pane','-t',pane)
            client=subprocess.Popen(['tmux','-S',str(sock),'attach-session','-t','='+binding[0]],env=env,stdin=slave,stdout=slave,stderr=slave,start_new_session=True)
            os.close(slave);clients.append((client,master))
            assert wait(lambda:bool(tx('list-clients','-t','='+binding[0])))
            tx('copy-mode','-t',pane)
            check(selected+' copy view really active',tx('display-message','-p','-t',pane,'#{pane_in_mode}').strip()=='1')
            p=coordinator(binding,'send_prompt_to_agent '+selected+' "Mercury generated notice" notice copy-test - assignment')
            check(selected+' generated notices defer without entering copy commands',p.returncode==2 and tx('display-message','-p','-t',pane,'#{pane_in_mode}').strip()=='1' and not (control/'input').exists(),(p.stdout,p.stderr))
            output=b''
            while select.select([master],[],[],.03)[0]:output+=os.read(master,65536)
            check(selected+' attached client never opens a goto-line prompt',b'goto line' not in output)
            p=start(binding,'start-documents')
            check(selected+' explicit save exits copy view and reaches actual agent',p.returncode==0 and wait(lambda:state().get('phase')=='complete',12) and (control/'documents-saved').exists() and tx('display-message','-p','-t',pane,'#{pane_in_mode}').strip()=='0' and not (control/'escapes').exists(),state())
            os.write(master,b'normal-client-input\r')
            check(selected+' client keyboard reaches agent after explicit save',wait(lambda:(control/'input').exists() and 'normal-client-input' in (control/'input').read_text()))
            kill(binding);client.wait(timeout=3);os.close(master);clients.remove((client,master));statefile.unlink()
        # Real terminal notifications: explicit assignment overrides disabled background wakes.
        for selected in ['jaiharness','claude-code']:
            peer='claude-code' if selected=='jaiharness' else 'jaiharness'
            set_lead(selected);set_mode(selected);binding=setup();peer_pane=binding[2] if peer=='claude-code' else binding[3]
            agent_mode(binding,peer,'busy' if peer=='claude-code' else 'busy-before')
            assert wait(lambda:('esc to interrupt' if peer=='claude-code' else 'Esc cancel') in shot(peer_pane))
            p=coordinator(binding,'AUTO_HANDOFF=0; poll_team_state')
            active=agent_control(binding,selected);standby=agent_control(binding,peer)
            check(selected+' receives actual independent-work notice',p.returncode==0 and wait(lambda:(active/'prompt').exists()) and 'work independently' in (active/'prompt').read_text(),p.stderr)
            check(peer+' busy standby queues notice without interrupting or typing',not (standby/'input').exists() and not (standby/'escapes').exists() and 'STAND DOWN' in (live/('queued-'+peer+'.prompts')).read_text())
            agent_mode(binding,peer,'hold');assert wait(lambda:('· Ready' if peer=='jaiharness' else '? for shortcuts') in shot(peer_pane))
            p=coordinator(binding,'flush_agent_queue '+peer)
            check(peer+' receives stand-down notice at safe idle prompt',p.returncode==0 and wait(lambda:(standby/'prompt').exists()) and 'STAND DOWN' in (standby/'prompt').read_text(),p.stderr)
            check(selected+' mode notices do not write documents or send Esc',not (active/'documents-saved').exists() and not (standby/'documents-saved').exists() and not (active/'escapes').exists() and not (standby/'escapes').exists())
            set_mode('dual');p=coordinator(binding,'AUTO_HANDOFF=0; poll_team_state')
            check(selected+' dual return tells both real agents their saved roles',p.returncode==0 and wait(lambda:'now the LEAD' in (active/'prompt').read_text() and 'now the REVIEWER' in (standby/'prompt').read_text()),p.stderr)
            kill(binding)
        # 2026-09-23 — protocol_version: 1: top-row save without shutdown.
        # The same terminal delivery and receipt contract applies to a documents-only request.
        for lead in ['unassigned','jaiharness','claude-code']:
            set_lead(lead);binding=setup(mode='auto');panel=binding[4]
            before_team=team('status').stdout
            before_markers={n:(live/n).read_bytes() for n in ['session','mercury-live.pid','instance.md']}
            before_inbox={a:len(inbox(a)) for a in ['jaiharness','claude-code']}
            tx('send-keys','-t',panel,'Down')
            check(lead+' first selectable row is the top identity line',wait(lambda:bool(re.match(r'^╭\[ *1\]',shot(panel).splitlines()[0]))),shot(panel))
            tx('send-keys','-t',panel,'Right')
            check(lead+' top line offers Update project documents',wait(lambda:'Update project documents' in shot(panel).splitlines()[0]),shot(panel))
            check(lead+' selecting documents alone does not invoke agents',not statefile.exists())
            tx('send-keys','-t',panel,'Escape')
            assert wait(lambda:'Update project documents' not in shot(panel))
            check(lead+' Escape discards the document choice',not statefile.exists())
            tx('send-keys','-t',panel,'Down','Right','y')
            chosen='claude-code' if lead=='unassigned' else lead
            control=agent_control(binding,chosen)
            check(lead+' documents request reaches the actual chosen agent terminal',wait(lambda:(control/'documents-saved').exists()),state())
            check(lead+' agent acknowledgement completes documents-only request',wait(lambda:state().get('phase')=='complete') and state().get('purpose')=='documents',state())
            prompt=(control/'prompt').read_text()
            check(lead+' request covers this project documents and preserves ownership',str(collab) in prompt and 'all relevant project documents' in prompt and "reviewer's shards" in prompt and 'HANDOFF only if you hold it' in prompt,prompt)
            peer='jaiharness' if chosen=='claude-code' else 'claude-code'
            check(lead+' reviewer receives no document request',len(inbox(peer))==before_inbox[peer] and not (agent_control(binding,peer)/'input').exists())
            check(lead+' saves preserve session, processes and runtime markers',exists(binding[0]) and all((live/n).read_bytes()==v for n,v in before_markers.items()) and all(running(int(tx('display-message','-p','-t',pane,'#{pane_pid}'))) for pane in binding[2:5]))
            check(lead+' agent saves into the repository bound by this project',('saved by '+chosen+' for '+state()['request_id']) in (repo/'DOCUMENTATION.md').read_text())
            check(lead+' fallback leaves authoritative team assignment unchanged',team('status').stdout==before_team)
            check(lead+' dashboard confirms documents saved',wait(lambda:'Agent reported project documents updated' in shot(panel)),shot(panel))
            check(lead+' documents lifecycle has no farewell or closing phase',state()['messages']==['Requesting project document update','updating project documents','Agent reported project documents updated'],state())
            tx('send-keys','-t',panel,'Escape')
            check(lead+' Escape returns from document success to dashboard',wait(lambda:'REPO ' in shot(panel)),shot(panel))
            kill(binding);statefile.unlink()
        set_lead('unassigned');binding=setup(mode='hold')
        p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');req=state()['request_id']
        p=start(binding,'start-documents')
        check('repeated documents confirmation cannot start a duplicate',p.returncode!=0 and state()['request_id']==req,p.stderr)
        p=acknowledge(binding,'jaiharness')
        check('unassigned fallback still refuses the other agent acknowledgement',p.returncode!=0 and not state()['acks'],p.stderr)
        set_lead('claude-code')
        p=acknowledge(binding,'claude-code')
        check('assigning even the fallback lead invalidates its old request revision',p.returncode!=0 and wait(lambda:state().get('phase')=='incomplete') and exists(binding[0]),state())
        check('documents failure names the document update rather than shutdown','document refresh pending' in state()['message'],state())
        kill(binding);statefile.unlink()
        binding=setup(mode='busy');(agent_control(binding,'claude-code')/'after-escape').write_text('hold')
        p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        req=state()['request_id']
        check('busy lead is interrupted and begins its document update',wait(lambda:state().get('phase')=='saving') and (agent_control(binding,'claude-code')/'escapes').exists(),state())
        req=state()['request_id'];p=cmd('cancel',req);assert p.returncode==0,p.stderr
        check('document cancellation preserves the session and refuses later receipt',exists(binding[0]) and cmd('begin',req,'claude-code',extra={'MERCURY_AGENT':'claude-code','MERCURY_LAUNCH_ID':binding[1]}).returncode!=0)
        kill(binding);statefile.unlink()
        binding=setup();teamfile=collab/'state/team.json';good=teamfile.read_bytes();teamfile.write_text('invalid state')
        p=start(binding,'start-documents')
        check('invalid team never silently defaults document updates to Claude',p.returncode!=0 and not statefile.exists(),p.stderr)
        teamfile.write_bytes(good)
        record=collab/'project.md';good=record.read_text();record.write_text(good.replace('state: ready','state: bogus'))
        p=start(binding,'start-documents')
        check('invalid project cannot request document updates',p.returncode!=0 and not statefile.exists(),p.stderr)
        record.write_text(good)
        # A competing onboarding team is not an ordinary unassigned team.
        teamfile=collab/'state/team.json';saved_team=teamfile.read_bytes();teamfile.unlink()
        registration=collab/'state/registration.json'
        registration.write_text(json.dumps(dict(project_name='Exitcheck',repo_dir=str(repo),first_job='Test task',
            lead='competition',reviewer='unassigned',investigation_dir='',reference_url='',special_instructions='')))
        p=start(binding,'start-documents')
        check('blind competition does not silently pick a document updater',p.returncode!=0 and 'team selection' in p.stderr and not statefile.exists(),p.stderr)
        registration.unlink();teamfile.write_bytes(saved_team)
        # Reusing panes under a different launch or project must refuse before document delivery.
        tx('set-environment','-t','='+binding[0],'MERCURY_PROJECT_ID','another-project')
        p=start(binding,'start-documents')
        check('document updates refuse a mismatched session project',p.returncode!=0 and not statefile.exists(),p.stderr)
        tx('set-environment','-t','='+binding[0],'MERCURY_PROJECT_ID','exitcheck')
        tx('send-keys','-t',binding[4],'Down','Right')
        assert wait(lambda:'Update project documents' in shot(binding[4]))
        tx('resize-window','-t','='+binding[0],'-x','25','-y','38')
        tx('send-keys','-t',binding[4],'y');time.sleep(.4)
        check('invisible document choice after shrinking cannot be applied',not statefile.exists())
        kill(binding)
        # Exercise the actual coordinator/supervisor/collector, not just an inert pane.
        for auditing in ['0','1']:
            env['MERCURY_AUDIT']=auditing
            binding=setup(mode='auto');panes=tx('list-panes','-t','='+binding[0],'-F','#{pane_id}').splitlines()
            cpane=next(x for x in panes if x not in binding[2:])
            (live/'mercury-live.pid').unlink();(live/'instance.md').unlink()
            values={**bound,'MERCURY_SESSION':binding[0],'MERCURY_LAUNCH_ID':binding[1],
                    'MERCURY_CLAUDE_PANE':binding[2],'MERCURY_JAIHARNESS_PANE':binding[3],'MERCURY_LIVE_DIR':str(live),
                    'MERCURY_AUDIT':auditing,'MERCURY_DISCOVERY':'off','MERCURY_AUTO_HANDOFF':'0',
                    'MERCURY_PEER_LISTENER':'0','MERCURY_PRESENCE_LISTENER':'0','MERCURY_PRESENCE_TRIGGER':'0'}
            tx('respawn-pane','-k','-t',cpane,shlex.join(['env']+[k+'='+v for k,v in values.items()]+[str(src/'bin/mercury-live'),'run'])+'; '+sleeper)
            assert wait(lambda:'raw pane text display disabled' in shot(cpane),10),shot(cpane)
            time.sleep(.2)
            p=start(binding);assert p.returncode==0,p.stderr
            check('real coordinator exits with audit '+auditing,wait(lambda:state().get('phase')=='complete',14) and not exists(binding[0]),state())
            if auditing=='0':check('off launch closed its audit exclusion', '"action":"stop"' in (collab/'state/audit/off.ndjson').read_text())
            if auditing=='1':
                records=[json.loads(line) for line in (collab/'state/audit/journal.ndjson').read_text().splitlines()]
                check('agent stop records survive bounded shutdown', {r['labels'].get('agent_name') for r in records if r['kind']=='resume' and r['labels'].get('outcome')=='stop'}=={'jaiharness','claude-code'})
            check('no shutdown-launched collector remains', not any(str(collab) in line and 'mercury-audit collect' in line for line in run('ps','-eo','args=').stdout.splitlines()))
            statefile.unlink()
        binding=setup(mode='auto')
        tx('respawn-pane','-k','-t',binding[2],shlex.join(['/usr/bin/python3',str(stubborn_script)])+' & '+sleeper)
        assert wait(stubborn_record.exists);stubborn_pid=int(stubborn_record.read_text())
        check('fixture has detached stubborn worker',running(stubborn_pid))
        p=start(binding);assert p.returncode==0,p.stderr
        check('detached owned worker is removed',wait(lambda:state().get('phase')=='complete',14) and not running(stubborn_pid),state())
        statefile.unlink()
        tx('kill-session','-t','=foreign');binding=setup(with_foreign=False,mode='auto')
        p=start(binding);assert p.returncode==0,p.stderr
        check('last owned session closes the server naturally',wait(lambda:state().get('phase')=='complete',14) and run('tmux','-S',str(sock),'list-sessions').returncode!=0,state())

    finally:
        if stubborn_pid and running(stubborn_pid):os.kill(stubborn_pid,signal.SIGKILL)
        run('tmux','-S',str(sock),'kill-server')
        for client,master in clients:
            client.wait(timeout=3);os.close(master)
print(str(passed)+' passed, 0 failed')
