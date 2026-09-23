# codex — 2026-09-23 — protocol_version: 1
"""Graceful dashboard exit: disposable HOME, private tmux, inert agent processes."""
import concurrent.futures, fcntl, json, os, shlex, signal, subprocess, sys, tempfile, time
from pathlib import Path
src = Path(sys.argv[1]).resolve()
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
        MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_FORENSICS='0',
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
            'MERCURY_CLAUDE_PANE':binding[2],'MERCURY_CODEX_PANE':binding[3],'MERCURY_LIVE_DIR':str(live)}
        return run('bash','-c','. "$1"; LIVE_SELF_DIR="$2"; '+body,'shutdown-test',str(functions),str(src/'bin'),extra=values)
    def inbox(agent):return list((collab/'state/inbox'/agent).glob('*.md'))

    bound=dict(MERCURY_HOME=str(home/'.mercury'),MERCURY_COLLAB=str(collab),MERCURY_PROJECT_ID='exitcheck')
    def team(*args):return run(str(src/'bin/mercury-team'),*args,extra=bound)
    def set_lead(agent):
        p=team('status');assert p.returncode==0,p.stderr
        p=team('set',agent,'--expect-revision',str(json.loads(p.stdout)['revision']),'--operator-request','Set test lead for exit checks.')
        assert p.returncode==0,p.stderr
    set_lead('codex')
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
        for agent,pane in [('claude-code',cp),('codex',dp)]:
            control=home/(session+'-'+agent);control.mkdir();(control/'mode').write_text(mode)
            command=shlex.join(['env','MERCURY_AGENT='+agent,'/usr/bin/python3',str(src/'tests/fixtures/shutdown-agent.py'),agent,str(control)])
            tx('respawn-pane','-k','-t',pane,command)
        # Bind both external helper invocations and pane processes to this private server.
        env['TMUX']=str(sock)+','+tx('display-message','-p','-t',cp,'#{pid}').strip()+',0'
        command='env '+shlex.join([k+'='+v for k,v in env.items() if k.startswith('MERCURY_SHUTDOWN_')])+' '+shlex.join([str(src/'bin/mercury-panel'),str(collab),'exitcheck',session,cp,dp,str(live),launch])
        tx('respawn-pane','-k','-t',panel,command)
        (live/'session').write_text(session+'\n')
        pid=tx('display-message','-p','-t',coordinator,'#{pane_pid}').strip()
        (live/'mercury-live.pid').write_text(pid+'\n')
        (live/'instance.md').write_text('pid: '+pid+'\ncollab: '+str(collab)+'\nsession: '+session+'\nlaunch_id: '+launch+'\n')
        if with_foreign and not exists('foreign'):tx('new-session','-d','-s','foreign',sleeper)
        assert wait(lambda:'Exitcheck' in shot(panel)),shot(panel)
        return session,launch,cp,dp,panel
    def start(binding):
        session,launch,cp,dp,panel=binding
        return cmd('start',session,cp,dp,str(live),launch)
    def acknowledge(binding,agent,request=None):
        request=request or state()['request_id'];launch=binding[1]
        note=collab/'notes'/agent/('shutdown-'+request+'.md');note.parent.mkdir(parents=True,exist_ok=True)
        note.write_text('protocol_version: 1\nauthor: '+agent+'\nrequest_id: '+request+'\nlaunch_id: '+launch+'\n\nSaved task progress, verification and next action.\n')
        return cmd('acknowledge',request,agent,str(note),extra={'MERCURY_AGENT':agent,'MERCURY_LAUNCH_ID':launch})
    def kill(binding):
        if exists(binding[0]):tx('kill-session','-t','='+binding[0])
    try:
        # Lead must really receive a pane submission even with background auto-input disabled.
        set_lead('claude-code');binding=setup(mode='auto')
        tx('send-keys','-t',binding[4],'Up','Right','y')
        control=agent_control(binding,'claude-code')
        check('confirmed exit invokes Claude through actual terminal input',wait(lambda:(control/'began').exists(),8),(state(),[(p.name,p.read_text()) for p in control.glob('*')]))
        check('Claude saves documentation only after receiving the request',wait(lambda:(control/'documents-saved').exists()),state())
        check('agent-driven checkpoint completes shutdown without a manual acknowledgement',wait(lambda:state().get('phase')=='complete',12),state())
        check('reviewer does not save project documentation',not (agent_control(binding,'codex')/'documents-saved').exists())
        statefile.unlink();set_lead('codex')
        binding=setup();session,launch,cp,dp,panel=binding
        # The literal footer is the final selectable line. Merely choosing never exits.
        tx('send-keys','-t',panel,'Up')
        check('Up wraps to selectable last dashboard line',wait(lambda:'▸' in next((x for x in shot(panel).splitlines() if 'powered by' in x),'')),shot(panel))
        tx('send-keys','-t',panel,'Right')
        check('last line offers the exact Exit MERCURY label',wait(lambda:'Exit MERCURY' in shot(panel)),shot(panel))
        check('choice alone never starts shutdown',not statefile.exists() and exists(session))
        tx('send-keys','-t',panel,'Escape')
        check('Escape cancels exit selection',wait(lambda:'Exit MERCURY' not in shot(panel)) and not statefile.exists())
        # Request identity errors must refuse before creating runtime state.
        tx('set-environment','-t','='+session,'MERCURY_LAUNCH_ID','another-launch')
        p=start(binding)
        check('stale launch refuses exit',p.returncode!=0 and not statefile.exists() and exists(session),p.stderr)
        tx('set-environment','-t','='+session,'MERCURY_LAUNCH_ID',launch)
        tx('send-keys','-t',panel,'Up','Right','y')
        check('confirmation clears dashboard with shutdown message',wait(lambda:'MERCURY is shutting down' in shot(panel)) and 'REPO ' not in shot(panel),shot(panel))
        check('saving documents stage is visible',wait(lambda:state().get('phase')=='saving' and 'updating project documents' in shot(panel)),shot(panel))
        req=state()['request_id']
        received=wait(lambda:any(req in p.read_text() and 'Do not acknowledge before saving' in p.read_text() for p in inbox('codex')),3)
        check('lead receives the only documentation checkpoint request',received and state().get('lead')=='codex')
        check('reviewer receives only a stand-down notice',wait(lambda:any(req in p.read_text() and 'Do not update project documentation' in p.read_text() and 'acknowledge' not in p.read_text() and 'Write ' not in p.read_text() for p in inbox('claude-code')),3))
        p=coordinator(binding,'send_prompt_to_agent codex "normal workflow during shutdown" "normal" normal - handoff')
        check('ordinary delivery is deferred while saving',p.returncode==2 and not any('normal workflow during shutdown' in p.read_text() for p in inbox('codex')),p.stderr)
        p=coordinator(binding,'queue_prompt codex "resume this queued work" - resume-test handoff; flush_agent_queue codex')
        check('queued work is preserved during saving',p.returncode==0 and 'resume this queued work' in (live/'queued-codex.prompts').read_text(),p.stderr)
        p=start(binding)
        check('duplicate confirmation cannot create another shutdown',p.returncode!=0 and state()['request_id']==req,p.stderr)
        tx('send-keys','-t',panel,'Down','Right')
        check('arrows during checkpoint saving do not cancel shutdown',state()['phase']=='saving')
        expires=state()['expires'];p=cmd('begin',req,'codex',extra={'MERCURY_AGENT':'codex','MERCURY_LAUNCH_ID':launch})
        check('duplicate receipt does not extend the save deadline',p.returncode==0 and state()['expires']==expires,p.stderr)
        p=cmd('acknowledge',req,'codex',str(home/'missing'),extra={'MERCURY_AGENT':'codex','MERCURY_LAUNCH_ID':launch})
        check('missing checkpoint cannot be acknowledged',p.returncode!=0 and not state().get('acks',{}),p.stderr)
        p=acknowledge(binding,'claude-code')
        check('reviewer cannot acknowledge or unlock shutdown',p.returncode!=0 and not state()['acks'] and state()['phase']=='saving',p.stderr)
        # A legitimate peer update may briefly hold the transaction lock. The acknowledgement waits.
        with (live/'shutdown.lock').open('r+') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX)
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future=pool.submit(acknowledge,binding,'codex')
                time.sleep(.3)
                fcntl.flock(guard,fcntl.LOCK_UN)
                p=future.result()
        check('acknowledgement tolerates brief lock contention',p.returncode==0,p.stderr)
        check('farewell appears before agents exit',wait(lambda:'bye for now' in shot(panel)) and exists(session),state())
        check('final MERCURY screen appears before teardown',wait(lambda:shot(panel).strip()=='MERCURY') and exists(session),state())
        check('lead checkpoint alone permits completed shutdown',wait(lambda:state().get('phase')=='complete',12),state())
        s=state()
        check('shutdown messages appear in requested order',s['messages']==['MERCURY is shutting down','updating project documents','bye for now','MERCURY'],s)
        check('only the selected session closes',not exists(session) and exists('foreign'))
        check('session and active PID markers are cleared',not (live/'session').exists() and not (live/'mercury-live.pid').exists() and not (live/'instance.md').exists() and 'worker_pid' not in s)
        check('durable project checkpoint links only the lead note',list(s['acks'])==['codex'] and Path(s['checkpoint']).is_file() and 'notes/codex/' in Path(s['checkpoint']).read_text() and 'notes/claude-code/' not in Path(s['checkpoint']).read_text())
        # A missing acknowledgement leaves the project alive and lets the Operator return.
        binding=setup();tx('send-keys','-t',binding[4],'Up','Right','y')
        assert wait(lambda:state().get('phase')=='saving')
        check('missing lead acknowledgement pauses shutdown',wait(lambda:state().get('phase')=='failed',16) and exists(binding[0]),state())
        check('checkpoint failure is visible in the dashboard',wait(lambda:'Shutdown paused' in shot(binding[4])),shot(binding[4]))
        check('failure does not claim farewell or delete session marker',state()['messages']==['MERCURY is shutting down','updating project documents'] and (live/'session').exists())
        tx('send-keys','-t',binding[4],'Escape')
        check('Escape returns from failed shutdown to the dashboard',wait(lambda:'REPO ' in shot(binding[4])),shot(binding[4]))
        p=coordinator(binding,'flush_agent_queue codex')
        check('queued work resumes after failed shutdown',p.returncode==0 and not (live/'queued-codex.prompts').read_text().strip() and any('resume this queued work' in p.read_text() for p in inbox('codex')),p.stderr)
        kill(binding)
        # Cancellation is real, and a late acknowledgement cannot revive a cancelled request.
        binding=setup();p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving')
        req=state()['request_id'];p=cmd('cancel',req)
        check('cancel keeps session alive',p.returncode==0 and wait(lambda:state().get('phase')=='cancelled') and exists(binding[0]),p.stderr)
        check('cancel clears the active worker PID marker', 'worker_pid' not in state())
        p=cmd('begin',req,'codex',extra={'MERCURY_AGENT':'codex','MERCURY_LAUNCH_ID':binding[1]})
        check('cancelled request refuses a late lead receipt',p.returncode!=0 and state()['phase']=='cancelled',p.stderr)
        p=acknowledge(binding,'codex',req)
        check('late acknowledgement is refused',p.returncode!=0 and state()['phase']=='cancelled',p.stderr)
        p=run(str(src/'bin/mercury-live'),'shutdown-notify',req,'codex',extra={**bound,'MERCURY_LAUNCH_ID':binding[1]})
        check('cancelled checkpoint cannot be delivered again',p.returncode!=0,p.stderr)
        kill(binding)
        # Bad identity at confirmation must never become a process shutdown.
        binding=setup();record=collab/'project.md';good=record.read_text();record.write_text(good.replace('state: ready','state: bogus'))
        before=statefile.read_bytes();p=start(binding)
        check('invalid project refuses exit without state mutation',p.returncode!=0 and statefile.read_bytes()==before and exists(binding[0]),p.stderr)
        record.write_text(good);kill(binding)
        # A window linked into another session is not exclusively owned by this dashboard.
        binding=setup();before=statefile.read_bytes()
        tx('link-window','-s','='+binding[0]+':0','-t','=foreign:1')
        p=start(binding)
        check('shared window refuses shutdown',p.returncode!=0 and statefile.read_bytes()==before and exists(binding[0]) and exists('foreign'),p.stderr)
        tx('unlink-window','-t','=foreign:1');kill(binding)
        # A misleading PID record must never cause a signal to an unrelated process.
        binding=setup();foreign_pid=tx('display-message','-p','-t','=foreign:0.0','#{pane_pid}').strip()
        (live/'mercury-live.pid').write_text(foreign_pid+'\n')
        p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving')
        p=acknowledge(binding,'codex');assert p.returncode==0,p.stderr
        check('foreign PID record refuses teardown and is preserved',wait(lambda:state().get('phase')=='failed') and exists(binding[0]) and exists('foreign') and (live/'mercury-live.pid').read_text()==foreign_pid+'\n',state())
        kill(binding)
        # A current structured lead is required; neither missing nor invalid state elects one.
        binding=setup();set_lead('unassigned');before=statefile.read_bytes();p=start(binding)
        check('unassigned lead refuses exit with an actionable message',p.returncode!=0 and 'lead' in p.stderr and statefile.read_bytes()==before and exists(binding[0]),p.stderr)
        set_lead('codex');teamfile=collab/'state/team.json';good=teamfile.read_bytes();teamfile.write_text('broken team state')
        p=start(binding)
        check('invalid team state refuses exit without changing shutdown state',p.returncode!=0 and statefile.read_bytes()==before and exists(binding[0]),p.stderr)
        teamfile.write_bytes(good);kill(binding)
        # A reassignment invalidates the in-flight checkpoint instead of accepting the old lead.
        binding=setup();p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');req=state()['request_id']
        set_lead('claude-code');p=acknowledge(binding,'codex',req)
        check('old lead acknowledgement is refused after reassignment',p.returncode!=0 and not state()['acks'],p.stderr)
        check('role change pauses shutdown and leaves the session running',wait(lambda:state().get('phase')=='failed') and exists(binding[0]),state())
        # A fresh request now follows Claude as lead, with no Codex checkpoint needed.
        p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');req=state()['request_id']
        check('new request follows Claude as lead',state().get('lead')=='claude-code' and wait(lambda:any(req in p.read_text() and 'Do not acknowledge before saving' in p.read_text() for p in inbox('claude-code')),3),state())
        p=acknowledge(binding,'codex')
        check('Codex as reviewer cannot acknowledge',p.returncode!=0 and not state()['acks'],p.stderr)
        p=acknowledge(binding,'claude-code');assert p.returncode==0,p.stderr
        check('Claude lead alone completes shutdown',wait(lambda:state().get('phase')=='complete',12) and not exists(binding[0]) and list(state()['acks'])==['claude-code'],state())
        set_lead('codex')
        # Input safety and truthful delivery status use real terminal agents, not canned acknowledgements.
        set_lead('claude-code')
        for mode in ['busy','draft','permission','shell']:
            binding=setup(mode=mode);p=start(binding);assert p.returncode==0,p.stderr
            control=agent_control(binding,'claude-code');req=state()['request_id']
            check(mode+' agent leaves shutdown waiting instead of claiming document saving',wait(lambda:'Waiting for Claude:' in state().get('detail','')) and state()['phase']=='starting' and 'updating project documents' not in state()['messages'] and not (control/'input').exists(),state())
            p=cmd('begin',req,'codex',extra={'MERCURY_AGENT':'codex','MERCURY_LAUNCH_ID':binding[1]})
            check(mode+' reviewer cannot begin document saving',p.returncode!=0 and state()['phase']=='starting',p.stderr)
            if mode=='busy':
                agent_mode(binding,'claude-code','auto')
                check('busy lead is invoked once its prompt becomes idle',wait(lambda:state().get('phase')=='complete',12) and (control/'documents-saved').exists(),state())
            else:
                p=cmd('cancel',req);assert p.returncode==0,p.stderr
                check(mode+' cancellation keeps agents alive',exists(binding[0]) and state()['phase']=='cancelled')
                kill(binding)
        binding=setup(mode='silent');tx('send-keys','-t',binding[4],'Up','Right','y')
        control=agent_control(binding,'claude-code')
        check('submitted request is not a save receipt',wait(lambda:state().get('delivery',{}).get('claude-code',{}).get('submitted_at')) and state()['phase']=='starting' and not (control/'began').exists(),state())
        check('dashboard shows waiting for lead acceptance',wait(lambda:'Waiting for Claude to accept' in shot(binding[4])),shot(binding[4]))
        p=acknowledge(binding,'claude-code')
        check('checkpoint cannot skip the lead receipt',p.returncode!=0 and not state()['acks'],p.stderr)
        check('missing lead receipt pauses with delivery-specific diagnostic',wait(lambda:state().get('phase')=='failed',16) and 'has not confirmed the save request' in state()['message'] and state()['messages']==['MERCURY is shutting down'] and exists(binding[0]),state())
        kill(binding)
        binding=setup(mode='busy');p=start(binding);assert p.returncode==0,p.stderr
        check('undeliverable request reports invocation failure instead of save failure',wait(lambda:state().get('phase')=='failed',16) and 'could not invoke claude-code' in state()['message'] and exists(binding[0]),state())
        kill(binding)
        # A failed tmux input operation must propagate; set -e does not protect functions called in an if.
        binding=setup();p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving')
        agent_mode(binding,'codex','silent')
        assert wait(lambda:'gpt-test ready' in shot(binding[3]))
        p=coordinator(binding,'tmux() { if [ "$1" = send-keys ]; then return 1; else command tmux "$@"; fi; }; if send_prompt_to_agent codex "failure probe" probe failure-probe - shutdown; then exit 0; else exit $?; fi')
        check('tmux submission failures are not reported as delivery success',p.returncode==1,p.stderr)
        req=state()['request_id'];p=cmd('cancel',req);assert p.returncode==0,p.stderr;kill(binding)
        set_lead('codex')
        # Last session shutdown allows tmux to exit naturally, with no kill-server aimed at neighbors.
        tx('kill-session','-t','=foreign')
        binding=setup(with_foreign=False)
        tx('respawn-pane','-k','-t',binding[2],shlex.join(['/usr/bin/python3',str(stubborn_script)])+' & '+sleeper)
        assert wait(stubborn_record.exists)
        stubborn_pid=int(stubborn_record.read_text())
        check('shutdown fixture includes a detached stubborn descendant',running(stubborn_pid))
        p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving')
        p=acknowledge(binding,'codex');assert p.returncode==0,p.stderr
        check('last session exits the tmux server',wait(lambda:state().get('phase')=='complete',12) and run('tmux','-S',str(sock),'list-sessions').returncode!=0,state())
        check('owned stubborn descendants are gone after checkpointed exit',not running(stubborn_pid))
    finally:
        if stubborn_pid and running(stubborn_pid):os.kill(stubborn_pid,signal.SIGKILL)
        run('tmux','-S',str(sock),'kill-server')
print(str(passed)+' passed, 0 failed')
