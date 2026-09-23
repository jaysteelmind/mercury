# codex — 2026-09-23 — protocol_version: 1
"""Graceful dashboard exit: disposable HOME, private tmux, inert agent processes."""
import concurrent.futures, fcntl, json, os, pty, re, select, shlex, signal, struct, subprocess, sys, tempfile, termios, time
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
    def set_mode(value):
        p=team('status');assert p.returncode==0,p.stderr
        p=team('mode',value,'--expect-revision',str(json.loads(p.stdout)['revision']),'--operator-request','Choose the test active agent.')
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
        # codex — 2026-09-23 — protocol_version: 1: compact force control and copy-mode regression.
        for panel_height in [8,9,4]:
            set_lead('claude-code');binding=setup(mode='busy');panel=binding[4]
            tx('resize-pane','-t',panel,'-y','8')
            control=agent_control(binding,'claude-code');(control/'after-escape').write_text('auto')
            tx('send-keys','-t',panel,'Up','Right','y')
            assert wait(lambda:state().get('force_available'))
            tx('resize-pane','-t',panel,'-y',str(panel_height))
            assert tx('display-message','-p','-t',panel,'#{pane_height}').strip()==str(panel_height)
            check(str(panel_height)+'-line dashboard exposes force and confirmation instructions',wait(lambda:state().get('force_available') and 'Force shutdown' in shot(panel) and 'Left/Right' in shot(panel)),shot(panel))
            old=state()['request_id'];tx('send-keys','-t',panel,'Right')
            check(str(panel_height)+'-line force selection is visible before confirmation',wait(lambda:'[ Force shutdown ]' in shot(panel) and 'y confirms' in shot(panel)),shot(panel))
            tx('send-keys','-t',panel,'y')
            check(str(panel_height)+'-line force performs interrupt save and exit',wait(lambda:state().get('phase')=='complete',12) and state()['request_id']!=old and (control/'documents-saved').exists() and (control/'escapes').read_text()=='Esc\n',state())
            statefile.unlink()

        for selected in ['claude-code','codex']:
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

            binding=setup(mode='busy');pane=binding[2] if selected=='claude-code' else binding[3];panel=binding[4]
            tx('resize-pane','-t',panel,'-y','8');tx('copy-mode','-t',pane)
            control=agent_control(binding,selected);(control/'after-escape').write_text('auto')
            tx('send-keys','-t',panel,'Up','Right','y')
            check(selected+' busy copy view exposes compact force without interrupting',wait(lambda:'Force shutdown' in shot(panel)) and not (control/'escapes').exists(),state())
            # User may start scrolling again while deciding whether to force.
            tx('copy-mode','-t',pane);tx('send-keys','-t',panel,'Right','y')
            check(selected+' force exits copy view before sending one actual Esc',wait(lambda:state().get('phase')=='complete',12) and (control/'documents-saved').exists() and (control/'escapes').read_text()=='Esc\n',state())
            statefile.unlink()

            binding=setup();pane=binding[2] if selected=='claude-code' else binding[3];control=agent_control(binding,selected)
            p=coordinator(binding,'reserve_auto_send() { tmux copy-mode -t '+pane+'; }; send_prompt_to_agent '+selected+' "Mercury generated notice" notice race - assignment')
            check(selected+' copy mode entered during preflight defers input',p.returncode==2 and tx('display-message','-p','-t',pane,'#{pane_in_mode}').strip()=='1' and not (control/'input').exists(),(p.stdout,p.stderr))
            kill(binding)
        # Real terminal notifications: explicit assignment overrides disabled background wakes.
        for selected in ['codex','claude-code']:
            peer='claude-code' if selected=='codex' else 'codex'
            set_lead(selected);set_mode(selected);binding=setup();peer_pane=binding[2] if peer=='claude-code' else binding[3]
            agent_mode(binding,peer,'busy' if peer=='claude-code' else 'busy-before')
            assert wait(lambda:'esc to interrupt' in shot(peer_pane))
            p=coordinator(binding,'AUTO_HANDOFF=0; poll_team_state')
            active=agent_control(binding,selected);standby=agent_control(binding,peer)
            check(selected+' receives actual independent-work notice',p.returncode==0 and wait(lambda:(active/'prompt').exists()) and 'work independently' in (active/'prompt').read_text(),p.stderr)
            check(peer+' busy standby queues notice without interrupting or typing',not (standby/'input').exists() and not (standby/'escapes').exists() and 'STAND DOWN' in (live/('queued-'+peer+'.prompts')).read_text())
            agent_mode(binding,peer,'hold');assert wait(lambda:('gpt-test ready' if peer=='codex' else '? for shortcuts') in shot(peer_pane))
            p=coordinator(binding,'flush_agent_queue '+peer)
            check(peer+' receives stand-down notice at safe idle prompt',p.returncode==0 and wait(lambda:(standby/'prompt').exists()) and 'STAND DOWN' in (standby/'prompt').read_text(),p.stderr)
            check(selected+' mode notices do not write documents or send Esc',not (active/'documents-saved').exists() and not (standby/'documents-saved').exists() and not (active/'escapes').exists() and not (standby/'escapes').exists())
            set_mode('dual');p=coordinator(binding,'AUTO_HANDOFF=0; poll_team_state')
            check(selected+' dual return tells both real agents their saved roles',p.returncode==0 and wait(lambda:'now the LEAD' in (active/'prompt').read_text() and 'now the REVIEWER' in (standby/'prompt').read_text()),p.stderr)
            kill(binding)
        # codex — 2026-09-23 — protocol_version: 1: solo agent saves even when the saved lead stands down.
        for active in ['codex','claude-code']:
            peer='claude-code' if active=='codex' else 'codex'
            set_lead(peer);set_mode(active);binding=setup();before_team=team('status').stdout
            p=start(binding,'start-documents')
            check(active+' solo document request selects active agent',p.returncode==0 and state()['lead']==active,p.stderr)
            check(active+' solo updater receives request while standby stays quiet',wait(lambda:state().get('phase')=='saving') and not (agent_control(binding,peer)/'input').exists(),state())
            check(active+' save prompt acknowledges solo ownership','active single agent' in (agent_control(binding,active)/'prompt').read_text())
            check(active+' standby cannot acknowledge document save',acknowledge(binding,peer).returncode!=0)
            p=acknowledge(binding,active)
            check(active+' solo save completes without closing session or changing roles',p.returncode==0 and wait(lambda:state().get('phase')=='complete') and exists(binding[0]) and team('status').stdout==before_team,state())
            kill(binding);binding=setup(mode='auto');p=start(binding)
            check(active+' solo shutdown uses active checkpoint',p.returncode==0 and wait(lambda:state().get('phase')=='complete',12) and state()['lead']==active and list(state()['acks'])==[active],state())
        set_lead('codex');set_mode('claude-code');binding=setup();p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');set_mode('dual')
        check('mode change refuses old solo checkpoint',acknowledge(binding,'claude-code').returncode!=0 and wait(lambda:state().get('phase')=='failed') and exists(binding[0]))
        kill(binding)
        # codex — 2026-09-23 — protocol_version: 1: real Esc, fresh receipt, checkpoint-first exit.
        for lead in ['unassigned','claude-code','codex']:
            set_lead(lead);binding=setup(mode='busy');panel=binding[4]
            chosen='claude-code' if lead=='unassigned' else lead
            peer='codex' if chosen=='claude-code' else 'claude-code'
            control=agent_control(binding,chosen);peer_control=agent_control(binding,peer)
            before_team=team('status').stdout
            (control/'after-escape').write_text('hold')
            tx('send-keys','-t',panel,'Up','Right','y')
            check(lead+' busy exit exposes a force choice',wait(lambda:state().get('force_available') and 'Force shutdown' in shot(panel)),state())
            old=state()['request_id']
            check(lead+' shutdown uses the requested save assignee',state()['lead']==chosen and team('status').stdout==before_team,state())
            tx('send-keys','-t',panel,'y');time.sleep(.15)
            check(lead+' y alone does not force or interrupt',not (control/'escapes').exists() and state()['request_id']==old)
            tx('send-keys','-t',panel,'Right');time.sleep(.15)
            check(lead+' selecting force alone does not interrupt',not (control/'escapes').exists())
            tx('send-keys','-t',panel,'y')
            check(lead+' force interrupts then submits a new save request',wait(lambda:state().get('request_id')!=old and state().get('phase')=='saving' and (control/'began').exists()),state())
            check(lead+' exactly the chosen updater receives one Esc',(control/'escapes').read_text()=='Esc\n' and not (peer_control/'escapes').exists())
            check(lead+' force still waits for documentation',exists(binding[0]) and not state()['acks'] and not (control/'documents-saved').exists(),state())
            check(lead+' replaced request cannot acknowledge or force again',acknowledge(binding,chosen,old).returncode!=0 and cmd('force',old).returncode!=0 and not state()['acks'])
            prompt=(control/'prompt').read_text()
            check(lead+' shutdown prompt preserves roles and scope','only agent responsible' in prompt and ('No lead is assigned' in prompt if lead=='unassigned' else 'current lead' in prompt),prompt)
            p=acknowledge(binding,chosen);assert p.returncode==0,p.stderr
            check(lead+' force closes only after a valid new checkpoint',wait(lambda:state().get('phase')=='complete',12) and not exists(binding[0]) and exists('foreign'),state())
            check(lead+' fallback never reassigns roles',team('status').stdout==before_team)
            statefile.unlink()

        set_lead('claude-code');binding=setup(mode='hold');panel=binding[4]
        control=agent_control(binding,'claude-code');(control/'after-escape').write_text('auto')
        tx('send-keys','-t',panel,'Up','Right','y')
        check('saving timeout offers a confirmed force retry',wait(lambda:state().get('phase')=='failed' and 'Force shutdown' in shot(panel),18),state())
        old=state()['request_id'];tx('send-keys','-t',panel,'Left','y')
        check('force after saving timeout invokes the actual document updater',wait(lambda:state().get('phase')=='complete' and state().get('request_id')!=old,12) and (control/'documents-saved').exists() and (control/'escapes').read_text()=='Esc\n',state())
        statefile.unlink()

        for lead in ['claude-code','codex']:
            set_lead(lead)
            for mode,expected in [('busy-before','busy'),('busy-placeholder','busy'),('busy-draft','blocked'),('busy-permission','blocked'),('busy-shell','blocked')]:
                binding=setup(mode=mode)
                p=coordinator(binding,'shutdown_probe '+lead)
                check(lead+' '+mode+' uses current prompt context',p.returncode==0 and p.stdout.strip()==expected,(p.stdout,p.stderr))
                kill(binding)

        set_lead('claude-code');binding=setup(mode='busy');panel=binding[4]
        control=agent_control(binding,'claude-code')
        tx('send-keys','-t',panel,'Up','Right','y')
        assert wait(lambda:'Force shutdown' in shot(panel));req=state()['request_id']
        tx('send-keys','-t',panel,'Right')
        assert wait(lambda:'[ Force shutdown ]' in shot(panel))
        tx('resize-window','-t','='+binding[0],'-x','45','-y','38')
        tx('send-keys','-t',panel,'y');time.sleep(.3)
        check('shrinking hides and discards the force selection',not (control/'escapes').exists() and state()['request_id']==req)
        tx('resize-window','-t','='+binding[0],'-x','100','-y','38')
        tx('send-keys','-t',panel,'y');time.sleep(.3)
        check('restoring the pane does not restore force confirmation',not (control/'escapes').exists() and state()['request_id']==req)
        tx('send-keys','-t',panel,'Right');assert wait(lambda:'[ Force shutdown ]' in shot(panel))
        tx('resize-pane','-t',panel,'-y','3');tx('send-keys','-t',panel,'y');time.sleep(.3)
        check('too-short pane clears and refuses the force selection',not (control/'escapes').exists() and state()['request_id']==req)
        tx('resize-pane','-t',panel,'-y','8');tx('send-keys','-t',panel,'y');time.sleep(.3)
        check('height recovery requires a fresh force selection',not (control/'escapes').exists() and state()['request_id']==req)
        tx('set-environment','-t','='+binding[0],'MERCURY_LAUNCH_ID','replaced-launch')
        p=cmd('force',req)
        check('force refuses a replaced launch before sending Esc',p.returncode!=0 and not (control/'escapes').exists(),p.stderr)
        kill(binding)
        # Let the previous worker reach its failure before replacing its state file.
        assert wait(lambda:state().get('phase')=='failed');statefile.unlink()

        binding=setup(mode='busy');p=start(binding);assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('force_available'));req=state()['request_id']
        control=agent_control(binding,'claude-code');set_lead('codex')
        p=cmd('force',req)
        check('force refuses a changed team revision before interrupting',p.returncode!=0 and not (control/'escapes').exists(),p.stderr)
        assert wait(lambda:state().get('phase')=='failed')
        check('role-change failure does not offer force',not state().get('force_available'))
        kill(binding);statefile.unlink();set_lead('claude-code')

        for action in ['cancel','reassign']:
            binding=setup(mode='busy');p=start(binding);assert p.returncode==0,p.stderr
            assert wait(lambda:state().get('force_available'));req=state()['request_id']
            control=agent_control(binding,'claude-code')
            p=cmd('force',req,extra={'MERCURY_SHUTDOWN_MESSAGE_SECONDS':'2'});assert p.returncode==0,p.stderr
            if action=='cancel':
                p=cmd('cancel',state()['request_id']);assert p.returncode==0,p.stderr
            else: set_lead('codex')
            time.sleep(2.3)
            check(action+' before the scheduled Esc invalidates interruption',wait(lambda:state().get('phase') in ['cancelled','failed']) and not (control/'escapes').exists() and not (control/'input').exists() and exists(binding[0]),state())
            kill(binding);statefile.unlink();set_lead('claude-code')

        for mode in ['draft','permission','shell','busy']:
            binding=setup(mode='busy');panel=binding[4];control=agent_control(binding,'claude-code')
            tx('send-keys','-t',panel,'Up','Right','y')
            assert wait(lambda:state().get('force_available'))
            req=state()['request_id'];agent_mode(binding,'claude-code',mode)
            if mode!='busy':
                assert wait(lambda:('Operator draft' if mode=='draft' else 'Allow this command' if mode=='permission' else '$') in shot(binding[2]))
                p=cmd('force',req)
                check(mode+' cannot be interrupted as an active agent',p.returncode!=0 and not (control/'escapes').exists() and not (control/'input').exists() and state()['request_id']==req,p.stderr)
            else:
                p=cmd('force',req);assert p.returncode==0,p.stderr
                check('failed interruption never injects into a still-busy agent',wait(lambda:(control/'escapes').exists()) and not (control/'input').exists() and exists(binding[0]),state())
                req=state()['request_id']
            p=cmd('cancel',req);assert p.returncode==0,p.stderr
            check(mode+' cancelled request cannot force or save',cmd('force',req).returncode!=0 and acknowledge(binding,'claude-code',req).returncode!=0 and exists(binding[0]))
            kill(binding);statefile.unlink()

        # codex — 2026-09-23 — protocol_version: 1: top-row save without shutdown.
        # The same terminal delivery and receipt contract applies to a documents-only request.
        for lead in ['unassigned','codex','claude-code']:
            set_lead(lead);binding=setup(mode='auto');panel=binding[4]
            before_team=team('status').stdout
            before_markers={n:(live/n).read_bytes() for n in ['session','mercury-live.pid','instance.md']}
            before_inbox={a:len(inbox(a)) for a in ['codex','claude-code']}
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
            peer='codex' if chosen=='claude-code' else 'claude-code'
            check(lead+' reviewer receives no document request',len(inbox(peer))==before_inbox[peer] and not (agent_control(binding,peer)/'input').exists())
            check(lead+' saves preserve session, processes and runtime markers',exists(binding[0]) and all((live/n).read_bytes()==v for n,v in before_markers.items()) and all(running(int(tx('display-message','-p','-t',pane,'#{pane_pid}'))) for pane in binding[2:5]))
            check(lead+' agent saves into the repository bound by this project',('saved by '+chosen+' for '+state()['request_id']) in (repo/'DOCUMENTATION.md').read_text())
            check(lead+' fallback leaves authoritative team assignment unchanged',team('status').stdout==before_team)
            check(lead+' dashboard confirms documents saved',wait(lambda:'Project documents updated' in shot(panel)),shot(panel))
            check(lead+' documents lifecycle has no farewell or closing phase',state()['messages']==['Requesting project document update','updating project documents','Project documents updated'],state())
            tx('send-keys','-t',panel,'Escape')
            check(lead+' Escape returns from document success to dashboard',wait(lambda:'REPO ' in shot(panel)),shot(panel))
            kill(binding);statefile.unlink()
        set_lead('unassigned');binding=setup(mode='hold')
        p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        assert wait(lambda:state().get('phase')=='saving');req=state()['request_id']
        p=start(binding,'start-documents')
        check('repeated documents confirmation cannot start a duplicate',p.returncode!=0 and state()['request_id']==req,p.stderr)
        p=acknowledge(binding,'codex')
        check('unassigned fallback still refuses the other agent acknowledgement',p.returncode!=0 and not state()['acks'],p.stderr)
        set_lead('claude-code')
        p=acknowledge(binding,'claude-code')
        check('assigning even the fallback lead invalidates its old request revision',p.returncode!=0 and wait(lambda:state().get('phase')=='failed') and exists(binding[0]),state())
        check('documents failure names the document update rather than shutdown','Document update paused' in state()['message'],state())
        kill(binding);statefile.unlink()
        binding=setup(mode='busy');p=start(binding,'start-documents');assert p.returncode==0,p.stderr
        req=state()['request_id'];p=start(binding)
        check('exit cannot overlap an active documents update',p.returncode!=0 and 'already running' in p.stderr and state()['request_id']==req,p.stderr)
        check('busy lead keeps documents request waiting for invocation',wait(lambda:'Waiting for Claude:' in state().get('detail','')) and state()['phase']=='starting',state())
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
        check('Up wraps to selectable last dashboard line',wait(lambda:bool(re.match(r'^╰\[ *\d+\]',next((x for x in shot(panel).splitlines() if 'powered by' in x),'')))),shot(panel))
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
        # Unassigned uses Claude for this save only; invalid state never invents a team.
        binding=setup(mode='auto');set_lead('unassigned');before_team=team('status').stdout;p=start(binding)
        check('unassigned exit defaults to Claude without changing roles',p.returncode==0 and wait(lambda:state().get('phase')=='complete',12) and state()['lead']=='claude-code' and team('status').stdout==before_team,p.stderr)
        binding=setup();before=statefile.read_bytes();set_lead('codex');teamfile=collab/'state/team.json';good=teamfile.read_bytes();teamfile.write_text('broken team state')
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
        agent_mode(binding,'claude-code','auto');assert wait(lambda:'? for shortcuts' in shot(binding[2]))
        p=cmd('force',state()['request_id']);assert p.returncode==0,p.stderr
        check('force retry with an idle updater saves without an unnecessary Esc',wait(lambda:state().get('phase')=='complete',12) and (control/'documents-saved').exists() and not (control/'escapes').exists(),state())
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
        for client,master in clients:
            client.wait(timeout=3);os.close(master)
print(str(passed)+' passed, 0 failed')
