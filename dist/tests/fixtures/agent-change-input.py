"""Finite input mutation boundary; private authority, inert endpoints and private tmux."""
import base64,copy,fcntl,hashlib,json,os,shutil,signal,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-700:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-input-boundary-') as td:
    h=Path(td);c=h/'fixture';s=c/'state';s.mkdir(parents=True);(s/'team.lock').touch(mode=0o600)
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_LAUNCH_ID='l-one')
    r=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),
        known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
    t=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=r)
    w=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
    def save(): (s/'team.json').write_text(json.dumps(t));(s/'workflow.json').write_text(json.dumps(w))
    save()
    def run(verb,arg,extra=None):return subprocess.run(['perl',str(ROOT/'packaging/live-admission.pl'),str(c),'fixture',verb,arg],env={**env,**(extra or {})},text=True,capture_output=True,timeout=6)
    def snapshot():return {str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file()}
    token=run('capture','codex').stdout.strip();assert token
    env.update(MERCURY_LEFT_PANE='%1',MERCURY_RIGHT_PANE='%2')
    tools=h/'tools';tools.mkdir();sent=h/'sent';ready=h/'key-ready';go=h/'key-go';mode=h/'key-mode'
    endpoint=tools/'tmux';endpoint.write_text('''#!/usr/bin/python3
import fcntl,json,os,time
from pathlib import Path
h=Path(os.environ['HOME'])
with (h/'fixture/state/team.lock').open('r+') as lock:
    try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);(h/'key-unlocked').touch()
    except BlockingIOError: pass
(h/'key-pid').write_text(json.dumps(dict(pid=os.getpid(),start=Path('/proc/self/stat').read_text().rsplit(')',1)[1].split()[19])))
(h/'key-ready').touch()
if (h/'key-mode').exists() and (h/'key-mode').read_text()=='pause':
    while not (h/'key-go').exists():time.sleep(.01)
with (h/'sent').open('a') as f:f.write(json.dumps(__import__('sys').argv[1:])+'\\n')
''');endpoint.chmod(0o700)
    keyenv={**env,'PATH':str(tools)+':/usr/bin:/bin'}
    def keyargs(token=token,actor='codex',pane='%2',action='keys',*values,root=ROOT):
        return ['perl',str(root/'packaging/live-input.pl'),str(c),'fixture',token,actor,pane,action,*(values or ('C-m',))]
    def key(*args,extra=None,**kw):
        return subprocess.run(keyargs(*args,**kw),env={**keyenv,**(extra or {})},capture_output=True,text=True,timeout=6)
    def reset_keys():
        for p in (sent,ready,go,mode,h/'key-unlocked',h/'key-pid'):p.unlink(missing_ok=True)
    def rows():return [json.loads(l) for l in sent.read_text().splitlines()] if sent.exists() else []
    for action,values in [('text',('literal $() `text`',)),('keys',('C-m',)),('keys',('C-u',)),('keys',('C-e','C-u'))]:
        reset_keys();p=key(token,'codex','%2',action,*values)
        want=['send-keys','-t','%2',*(['-l','--',values[0]] if action=='text' else values)]
        check('I1-current-key-'+repr(values),p.returncode==0 and rows()==[want] and not (h/'key-unlocked').exists(),p.stdout+p.stderr+repr(rows()))
    for label,kwargs,extra in [('wrong-pane',{'pane':'%1'},{}),('wrong-actor',{'actor':'claude-code'},{}),
                              ('stale-launch',{}, {'MERCURY_LAUNCH_ID':'l-old'}),('missing-pane-binding',{}, {'MERCURY_RIGHT_PANE':''}),
                              ('aliased-panes',{}, {'MERCURY_LEFT_PANE':'%2'}),('bound-candidate',{}, {'MERCURY_AGENT':'antigravity'})]:
        reset_keys();p=key(**kwargs,extra=extra)
        check('I2-refuse-'+label,p.returncode!=0 and ('input' in p.stderr or 'delivery' in p.stderr) and not sent.exists(),p.stdout+p.stderr)
    for extra in ({'MERCURY_LEFT_PANE':'','MERCURY_CLAUDE_PANE':'%1'},{'MERCURY_RIGHT_PANE':'','MERCURY_CODEX_PANE':'%2'}):
        reset_keys();p=key(extra=extra)
        check('I19-empty-seat-variable-uses-legacy-fallback-'+next(iter(extra)),p.returncode==0 and len(rows())==1,p.stdout+p.stderr)
    reset_keys();p=key(extra={'MERCURY_RIGHT_PANE':'0','MERCURY_CODEX_PANE':'%2'})
    check('I20-invalid-nonempty-seat-variable-does-not-fallback',p.returncode!=0 and not sent.exists(),p.stdout+p.stderr)
    t['roster']['seats']['right']['incarnation']=2;t['roster']['next_incarnation']['right']=3;t['roster']['roster_revision']=2;save()
    reset_keys();p=key();check('I3-stale-incarnation-no-key',p.returncode==5 and 'tuple' in p.stderr and not sent.exists(),p.stderr)
    token=run('capture','codex').stdout.strip()
    # Explicit action grammar has no arbitrary command, control chord or tmux option route.
    for action,values in [('shell',('touch bad',)),('keys',('C-c',)),('keys',('-X','cancel')),('keys',('C-e','C-m'))]:
        reset_keys();p=key(token,'codex','%2',action,*values)
        check('I4-finite-action-'+repr(values),p.returncode==2 and 'input' in p.stderr and not sent.exists(),p.stderr)
    st=c.stat();ap=ROOT.stat();digest=hashlib.sha256(b'fixture').hexdigest()
    q=dict(schema=1,revision=1,change_id='input-change',project_id='fixture',collaboration=dict(path=str(c),device=st.st_dev,inode=st.st_ino),source_app=dict(path=str(ROOT),device=ap.st_dev,inode=ap.st_ino),launch_id='l-one',seat='right',original_tuple=t['roster']['seats']['right'],staying_tuple=t['roster']['seats']['left'],target=dict(participant='antigravity',kind='antigravity'),operator_request='Fixture change',authority=dict(roster_revision=2,team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=0),admission={k:digest for k in ('team','workflow','handoff','claims','plan','lifecycle','runtime')},phase='requested',attempts=[],current_attempt=None,conflict=None)
    jp=s/'agent-change.json';origin=s/'agent-changes/input-change/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(q))
    for raw,label in [(json.dumps(q),'open'),('{}','malformed')]:
        reset_keys();jp.write_text(raw);p=key(token)
        check('I5-gate-'+label,p.returncode==2 and 'agent change' in p.stderr and not sent.exists(),p.stderr)
    jp.unlink()
    def wait_ready(p):
        until=time.monotonic()+3
        while not ready.exists() and p.poll() is None and time.monotonic()<until:time.sleep(.01)
        return ready.exists() and p.poll() is None
    reset_keys();mode.write_text('pause')
    p=subprocess.Popen(keyargs(token),env=keyenv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    waiting=wait_ready(p);excluded=False
    with (s/'team.lock').open('r+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:excluded=True
    go.touch();out,err=p.communicate(timeout=6)
    check('I6-key-retains-team-lock-through-operation',waiting and excluded and p.returncode==0 and len(rows())==1,out+err)
    reset_keys();mode.write_text('pause');begin=time.monotonic();p=key(token)
    dt=time.monotonic()-begin;go.touch();time.sleep(.1);got=False
    with (s/'team.lock').open('r+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);got=True
        except BlockingIOError:pass
    check('I7-stalled-key-bounded-cleanup',p.returncode==2 and 'timeout' in p.stderr and dt<2 and ready.exists() and not sent.exists() and got,(dt,p.stdout,p.stderr))
    reset_keys();mode.write_text('pause');p=subprocess.Popen(keyargs(token),env=keyenv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    waiting=wait_ready(p)
    if p.poll() is None:p.terminate()
    out,err=p.communicate(timeout=3);go.touch();time.sleep(.1)
    check('I8-termination-cleans-inflight-key',waiting and p.returncode!=0 and not sent.exists(),out+err)
    # TERM immediately after fork must still clean the client. This barrier is
    # copied test source only; it enlarges the parent's signal-handler window.
    early=h/'early-term';shutil.copytree(ROOT/'bin',early/'bin');shutil.copytree(ROOT/'packaging',early/'packaging')
    early_helper=early/'packaging/live-input.pl';code=early_helper.read_text();anchor='    close $write;\n';assert code.count(anchor)==1
    marker=h/'parent-after-fork';early_helper.write_text(code.replace(anchor,'    open(my $notice, ">'+str(marker)+'") or die $!;close $notice;sleep .5;\n'+anchor))
    reset_keys();mode.write_text('pause');p=subprocess.Popen(keyargs(token,root=early),env=keyenv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    waiting=wait_ready(p) and marker.exists()
    if p.poll() is None:p.terminate()
    out,err=p.communicate(timeout=3);go.touch();time.sleep(.1)
    check('I17-termination-after-fork-cleans-client',waiting and p.returncode!=0 and not sent.exists(),out+err+repr(rows()))
    reset_keys();mode.write_text('pause');p=subprocess.Popen(keyargs(token),env=keyenv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    waiting=wait_ready(p)
    if p.poll() is None:p.kill()
    out,err=p.communicate(timeout=3);time.sleep(2.2);got=False
    with (s/'team.lock').open('r+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);got=True
        except BlockingIOError:pass
    check('I18-parent-death-does-not-pin-team-lock',waiting and p.returncode!=0 and got and not sent.exists(),out+err)
    # A failing pre-fix control must not leave its inert client behind.
    if (h/'key-pid').exists():
        owned=json.loads((h/'key-pid').read_text());process=Path('/proc')/str(owned['pid'])/'stat'
        try:
            if process.read_text().rsplit(')',1)[1].split()[19]==owned['start']:os.kill(owned['pid'],signal.SIGKILL)
        except (FileNotFoundError,ProcessLookupError):pass
    # The same delivery keeps its original tuple across text and Enter.
    reset_keys();typed=key(token,'codex','%2','text','old delivery')
    t['roster']['seats']['right']['incarnation']=3;t['roster']['next_incarnation']['right']=4;t['roster']['roster_revision']=3;save()
    enter=key(token)
    check('I10-publication-between-text-and-enter',typed.returncode==0 and enter.returncode==5 and rows()==[['send-keys','-t','%2','-l','--','old delivery']],typed.stderr+enter.stderr+repr(rows()))
    stale=token;token=run('capture','codex').stdout.strip()
    # Deterministic publication-wins ordering, with a barrier only in an isolated copy.
    root=h/'isolated';shutil.copytree(ROOT/'bin',root/'bin');shutil.copytree(ROOT/'packaging',root/'packaging')
    helper=root/'packaging/live-input.pl';code=helper.read_text();anchor="    my $store=MercuryChange::open_store($collab,$id,$k,'shared');";assert code.count(anchor)==1
    notice=h/'before-input-lock';helper.write_text(code.replace(anchor,'    open(my $notice, ">'+str(notice)+'") or die $!;close $notice;\n'+anchor))
    q=copy.deepcopy(q);q['original_tuple']=copy.deepcopy(t['roster']['seats']['right']);q['authority']['roster_revision']=t['roster']['roster_revision']
    origin.write_text(json.dumps(q))
    reset_keys()
    with (s/'team.lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        child=subprocess.Popen(keyargs(token,root=root),env=keyenv,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        until=time.monotonic()+2
        while not notice.exists() and child.poll() is None and time.monotonic()<until:time.sleep(.01)
        waiting=notice.exists() and child.poll() is None;jp.write_text(json.dumps(q))
    out,err=child.communicate(timeout=6)
    check('I11-publication-before-key-refuses-operation',waiting and child.returncode==2 and 'input-change' in err and not sent.exists(),out+err);jp.unlink()
    admission=root/'packaging/live-admission.pl';code=admission.read_text();anchor="    MercuryChange::same($wanted,$current) or fail(5,'delivery tuple is no longer current');";assert code.count(anchor)==1
    admission.write_text(code.replace(anchor,'    # isolated negative control: omitted tuple equality'))
    reset_keys();p=key(stale,root=root)
    check('I12-negative-control-stale-tuple-writes',p.returncode==0 and rows()==[['send-keys','-t','%2','C-m']],p.stdout+p.stderr+repr(rows()))
    # The actual input guard must remain load-bearing even with no provider.
    code=helper.read_text();anchor="    send_key($store->{lock},'tmux','send-keys','-t',$pane,@key);";assert code.count(anchor)==1
    helper.write_text(code.replace(anchor,'    flock($store->{lock},8) or die $!; # isolated lock-removal mutant\n'+anchor))
    reset_keys();p=key(token,root=root)
    check('I13-negative-control-unlocked-key-observed',p.returncode==0 and (h/'key-unlocked').exists() and len(rows())==1,p.stdout+p.stderr)
    # A genuine legacy first use creates only the ordinary team serialization lock.
    reset_keys();(s/'team.json').unlink();(s/'workflow.json').unlink();(s/'team.lock').unlink()
    legacy=run('capture','codex').stdout.strip();p=key(legacy)
    check('I14-legacy-first-key-serialized',p.returncode==0 and (s/'team.lock').is_file() and len(rows())==1 and not (h/'key-unlocked').exists(),p.stdout+p.stderr)
    save();p=key(legacy)
    check('I15-legacy-token-not-accepted-after-activation',p.returncode==5 and len(rows())==1,p.stdout+p.stderr)
    saved=copy.deepcopy(t);t['lead']='antigravity';t['protocol_version']=2
    t['roster']['known'].append(dict(participant='antigravity',kind='antigravity'))
    t['roster']['seats']['right']['participant']='antigravity';t['roster']['seats']['right']['kind']='antigravity';save()
    unsupported=run('capture','antigravity');assert unsupported.returncode==0,unsupported.stderr
    reset_keys();p=key(unsupported.stdout.strip(),'antigravity')
    check('I16-unqualified-kind-cannot-use-key-leaf',p.returncode==2 and 'unqualified-screen-set' in p.stderr and not sent.exists(),p.stdout+p.stderr)
    t=saved;save()
    # Real private tmux, two inert line receivers; no agent provider is started.
    tmux=shutil.which('tmux',path='/usr/bin:/bin');assert tmux
    sock=str(h/'private.sock');receiver=h/'receiver.py'
    receiver.write_text('import sys\nfrom pathlib import Path\nfor line in sys.stdin: Path(sys.argv[1]).open("a").write(line)\n')
    import shlex
    def tm(*a):return subprocess.run([tmux,'-S',sock,*a],env={**env,'TMUX':''},capture_output=True,text=True,timeout=5)
    try:
        left=tm('-f','/dev/null','new-session','-d','-s','input-test','-P','-F','#{pane_id}',shlex.join(['/usr/bin/python3','-u',str(receiver),str(h/'left-input')]))
        right=tm('split-window','-h','-t','input-test','-P','-F','#{pane_id}',shlex.join(['/usr/bin/python3','-u',str(receiver),str(h/'right-input')]))
        assert left.returncode==right.returncode==0,(left.stderr,right.stderr)
        real={'PERL_JSON_PP_USE_B':os.environ.get('PERL_JSON_PP_USE_B','0'),'PATH':'/usr/bin:/bin','TMUX':sock+',0,0','MERCURY_LEFT_PANE':left.stdout.strip(),'MERCURY_RIGHT_PANE':right.stdout.strip()}
        textcall=key(token,'codex',right.stdout.strip(),'text','fixture-only',extra=real)
        enter=key(token,pane=right.stdout.strip(),extra=real)
        until=time.monotonic()+2
        while not (h/'right-input').exists() and time.monotonic()<until:time.sleep(.01)
        check('I9-private-tmux-exact-pane-text-and-enter',textcall.returncode==enter.returncode==0 and (h/'right-input').exists() and (h/'right-input').read_text()=='fixture-only\n' and not (h/'left-input').exists(),textcall.stderr+enter.stderr)
        for literal in ('-t'+left.stdout.strip(),'-R','--'):
            expected=(h/'right-input').read_text()+literal+'\n'
            textcall=key(token,'codex',right.stdout.strip(),'text',literal,extra=real)
            enter=key(token,pane=right.stdout.strip(),extra=real)
            until=time.monotonic()+1
            while (h/'right-input').read_text()!=expected and time.monotonic()<until:time.sleep(.01)
            check('I21-private-tmux-dash-leading-text-'+literal,textcall.returncode==enter.returncode==0 and (h/'right-input').read_text()==expected and not (h/'left-input').exists(),textcall.stderr+enter.stderr+repr((h/'right-input').read_text()))
    finally:tm('kill-server')
print(f'agent-change input boundary: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
