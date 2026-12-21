"""Ordinary writer gate matrix; disposable home, no model or running coordinator."""
import copy,fcntl,hashlib,json,os,shutil,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-700:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-change-gates-') as td:
    home=Path(td);mh=home/'mercury';c=mh/'projects/fixture';s=c/'state';s.mkdir(parents=True)
    repo=home/'repo';repo.mkdir();(mh/'.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
    (c/'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: '+str(repo)+'\ncreated: 2026-12-12T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-12T00:00:00Z\n\n')
    for name in ('memory','plans','notes','log','reviews','boards'):(c/name).mkdir()
    roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),
        known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
    team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
    workflow=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
    neutral='protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n'
    (s/'team.lock').touch(mode=0o600);(s/'workflow.lock').touch(mode=0o600)
    st=c.stat();ap=ROOT.stat();digest=hashlib.sha256(b'fixture').hexdigest()
    request=dict(schema=1,revision=1,change_id='gate-fixture',project_id='fixture',collaboration=dict(path=str(c),device=st.st_dev,inode=st.st_ino),
        source_app=dict(path=str(ROOT),device=ap.st_dev,inode=ap.st_ino),launch_id='l-one',seat='right',original_tuple=roster['seats']['right'],staying_tuple=roster['seats']['left'],
        target=dict(participant='antigravity',kind='antigravity'),operator_request='Fixture change',authority=dict(roster_revision=1,team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=0),
        admission={k:digest for k in ('team','workflow','handoff','claims','plan','lifecycle','runtime')},phase='requested',attempts=[],current_attempt=None,conflict=None)
    jp=s/'agent-change.json';origin=s/'agent-changes/gate-fixture/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(request))
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_HOME=str(mh),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='fixture',MERCURY_LAUNCH_ID='l-one',MERCURY_TELEMETRY_DISABLE='1',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true')
    reserve=r'''use JSON::PP;require "$ARGV[0]/packaging/roster.pl";my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
        my $j=JSON::PP->new;my $r=$j->decode(do{local $/;<STDIN>});print $j->encode(MercuryRoster::reserve_change_attempt($r,$k,
        {change_id=>'gate-fixture',launch_id=>'l-one',seat=>'right',kind=>'antigravity',attempt_kind=>'initial',expect_revision=>1}));'''
    reserved=json.loads(subprocess.check_output(['perl','-e',reserve,str(ROOT)],env=env,text=True,input=json.dumps(roster)))
    def reset(phase='requested'):
        (s/'team.json').write_text(json.dumps(team));(s/'workflow.json').write_text(json.dumps(workflow));(c/'HANDOFF.md').write_text(neutral)
        if phase is None:
            if jp.exists():jp.unlink()
        elif phase=='invalid':jp.write_text('{}')
        else:
            q=copy.deepcopy(request);q['phase']=phase
            if phase!='requested':q['revision']=2
            if phase=='cancelled':q['outcome']=dict(reason='Fixture cancel',reservation_state='none')
            if phase in ('reserving','reserved'):
                q['attempts']=[dict(reservation=reserved['receipt'],status='reserved' if phase=='reserved' else 'intent')]
                q['current_attempt']=reserved['receipt']['attempt_id']
                if phase=='reserved':(s/'team.json').write_text(json.dumps({**team,'roster':reserved['roster']}))
            jp.write_text(json.dumps(q))
    def run(cmd,actor='',extra=None,pass_fds=()):
        binding={} if not actor else dict(MERCURY_AGENT=actor,MERCURY_SEAT='left' if actor=='claude-code' else 'right',MERCURY_INCARNATION='1')
        return subprocess.run(cmd,env={**env,**binding,**(extra or {})},capture_output=True,text=True,timeout=12,pass_fds=pass_fds)
    def files():return {str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file() and not p.is_symlink() and not p.name.endswith('.lock')}
    def tool(name,*args):return ['bash',str(ROOT/'bin'/name),*args]
    def teamcmd(*args):return ['perl',str(ROOT/'packaging/team.pl'),str(c),'fixture',*args]
    cases=[('team-set',teamcmd('set','claude-code','--expect-revision','2','--operator-request','Fixture roles')),
        ('team-mode',teamcmd('mode','codex','--expect-revision','2','--operator-request','Fixture mode')),
        ('memory-index',tool('mercury-memory','index')),('memory-packet',tool('mercury-memory','recall','--packet','fixture')),
        ('memory-prune',tool('mercury-memory','prune-state')),('plan-init',tool('mercury-plan','init','gate-plan')),
        ('direct-plan-control',tool('mercury-live','plan-ctl','pause'))]
    cases += [('team-submit',teamcmd('submit',str(c/'paper.md'))),('team-score',teamcmd('score',str(c/'ballot.json'))),
        ('team-decide',teamcmd('decide','codex','--expect-revision','2','--operator-request','Fixture decision'))]
    for verb in ('start','pause','resume','advance','abort'):
        args=['gate-plan'] if verb=='start' else []
        cases.append(('plan-'+verb,tool('mercury-plan',verb,*args)))
        if verb!='pause':cases.append(('direct-plan-'+verb,tool('mercury-live','plan-ctl',verb,*args)))
    for phase in ('requested','preflighted','reserving','reserved','invalid'):
        for actor in ('','claude-code','codex'):
            for label,cmd in cases:
                reset(phase);before=files();p=run(cmd,actor)
                # Eligible normal callers must hit the change gate, not a later
                # state/argument failure that happens to prevent this fixture write.
                expected='agent change' if phase=='invalid' else 'gate-fixture'
                check('G1-'+phase+'-'+(actor or 'operator')+'-'+label,p.returncode!=0 and expected in p.stderr and files()==before,p.stdout+p.stderr)
                # A pre-fix writer may create these disposable outputs; reset them
                # so every matrix row starts independently and exposes its bypass.
                generated=c/'plans/gate-plan.md'
                if generated.exists():generated.unlink()
    reset();before=files();p=run(teamcmd('begin-launch','--launch','l-two','--expect-roster-revision','1'))
    check('G2-ordinary-begin-launch-refuses-before-incarnation-burn',p.returncode!=0 and 'gate-fixture' in p.stderr and files()==before,p.stdout+p.stderr)
    reset()
    for actor,extra in [('antigravity',{'MERCURY_INCARNATION':'2'}),('codex',{'MERCURY_INCARNATION':'9'}),('claude-code',{'MERCURY_LAUNCH_ID':'l-stale'})]:
        before=files();p=run(tool('mercury-memory','index'),actor,extra)
        check('G12-inactive-or-stale-never-gains-write-'+actor,p.returncode!=0 and files()==before,p.stdout+p.stderr)
    marker=c/'finalization-write'
    cmd=['perl',str(ROOT/'packaging/team-lock-exec.pl'),'--exclusive',str(c),'--','perl','-e','open(my $f,">",$ARGV[0]) or die $!;print {$f} "written";',str(marker)]
    for actor in ('','claude-code','codex'):
        p=run(cmd,actor);check('G3-finalization-wrapper-'+(actor or 'operator'),p.returncode!=0 and 'gate-fixture' in p.stderr and not marker.exists(),p.stdout+p.stderr)
        if marker.exists():marker.unlink()
    # Read-only tools continue to inspect valid open change state.
    for label,cmd in [('team',teamcmd('status')),('roster',teamcmd('roster-peek')),('workflow',tool('mercury-workflow','status')),
        ('memory-recall',tool('mercury-memory','recall','fixture')),('memory-dry-run',tool('mercury-memory','prune-state','--dry-run')),('plan-list',tool('mercury-plan','list'))]:
        before=files();p=run(cmd);check('G4-read-only-'+label,p.returncode==0 and files()==before,p.stdout+p.stderr)
    # Absent/terminal journal keeps normal Operator and active-participant writes.
    for phase in (None,'cancelled'):
        for actor in ('','claude-code','codex'):
            reset(phase);p=run(tool('mercury-plan','init','allowed-plan'),actor)
            target=c/'plans/allowed-plan.md';check('G5-normal-'+str(phase)+'-'+(actor or 'operator'),p.returncode==0 and target.is_file(),p.stdout+p.stderr)
            if target.exists():target.unlink()
    reset()
    # An internal reservation is not an ordinary mutation exception. A fabricated
    # descriptor/attempt must still fail and preserve every authority record.
    before=files();p=run(teamcmd('change-reserve','--change','gate-fixture','--expect-attempt','gate-fixture/right/2','--expect-roster-revision','1'),extra={'MERCURY_TEAM_LOCK_FD':'0'})
    check('G6-reservation-does-not-become-generic-bypass',p.returncode!=0 and files()==before,p.stdout+p.stderr)
    # A read that would publish bootstrap recovery is a writer. Explicit internal
    # routes must not step around the gate just because they inherit team EX.
    provisional=s/'roster.provisional.json'
    for label,command,inherited in [('recovering-status',teamcmd('status'),False),
        ('complete-bootstrap',teamcmd('complete-bootstrap'),True),
        ('adopt-launch',['perl',str(ROOT/'packaging/workflow.pl'),str(c),'fixture','adopt-launch'],True)]:
        reset();provisional.write_text(json.dumps({**roster,'phase':'bootstrap'}));before=files()
        if inherited:
            with (s/'team.lock').open('r+') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX);p=run(command,extra={'MERCURY_TEAM_LOCK_FD':str(lock.fileno())},pass_fds=(lock.fileno(),))
        else:p=run(command)
        check('G7-bootstrap-'+label,p.returncode!=0 and 'gate-fixture' in p.stderr and files()==before,p.stdout+p.stderr)
        if provisional.exists():provisional.unlink()
    for helper in ('bound-exec.pl','team-lock-exec.pl'):
        reset()
        with (s/'team.lock').open('r+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX);p=run(['perl',str(ROOT/'packaging'/helper),'--enter',str(c),str(lock.fileno())],pass_fds=(lock.fileno(),))
        check('G8-unbound-inherited-entry-'+helper,p.returncode!=0 and 'gate-fixture' in p.stderr,p.stdout+p.stderr)
    reset(None)
    with (s/'team.lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        p=run(['perl',str(ROOT/'packaging/bound-exec.pl'),'--enter',str(c),str(lock.fileno())],'claude-code',pass_fds=(lock.fileno(),))
        kept_exclusive=False
        with (s/'team.lock').open('r') as independent:
            try:fcntl.flock(independent,fcntl.LOCK_SH|fcntl.LOCK_NB)
            except BlockingIOError:kept_exclusive=True
        check('G9-inherited-exclusive-lock-not-downgraded',p.returncode==0 and kept_exclusive,p.stdout+p.stderr)
    # A waiting unbound writer must inspect a request that wins team EX first.
    # The mutant removes only the ordinary gate call, proving the race control
    # would expose an omitted gate without a production fault switch.
    for keep_gate in (True,False):
        reset(None);label='kept' if keep_gate else 'removed';root=home/('race-'+label)
        shutil.copytree(ROOT/'bin',root/'bin');shutil.copytree(ROOT/'packaging',root/'packaging')
        ready=home/('before-lock-'+label);helper=root/'packaging/bound-exec.pl';code=helper.read_text()
        anchor='    flock($lock, LOCK_SH) or fail(\'cannot lock team state\') unless $exclusive;'
        assert code.count(anchor)==1
        code=code.replace(anchor,'    open(my $notice, ">'+str(ready)+'") or die $!;close $notice;\n'+anchor)
        if not keep_gate:
            gate="    MercuryChange::assert_mutation($store,'ordinary writer');"
            assert code.count(gate)==1;code=code.replace(gate,'    # isolated negative control: gate removed')
        helper.write_text(code)
        before_memory={p.name:p.read_bytes() for p in (c/'memory').iterdir() if p.is_file()}
        q=copy.deepcopy(request);q['change_id']='race-'+label
        create=r'''use JSON::PP;for my $n(qw(roster bootstrap agent-change)){require "$ARGV[0]/packaging/$n.pl"}
            my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
            my $store=MercuryChange::inherited_store($ARGV[1],'fixture',$k);
            MercuryChange::create($store,JSON::PP->new->decode(do{local $/;<STDIN>}));'''
        with (s/'team.lock').open('r+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            pending=subprocess.Popen(['bash',str(root/'bin/mercury-memory'),'index'],env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            until=time.monotonic()+5
            while not ready.exists() and pending.poll() is None and time.monotonic()<until:time.sleep(.01)
            waited=ready.exists() and pending.poll() is None
            p=subprocess.run(['perl','-e',create,str(ROOT),str(c)],env={**env,'MERCURY_TEAM_LOCK_FD':str(lock.fileno())},
                pass_fds=(lock.fileno(),),input=json.dumps(q),capture_output=True,text=True,timeout=8)
        out,err=pending.communicate(timeout=12)
        after_memory={p.name:p.read_bytes() for p in (c/'memory').iterdir() if p.is_file()}
        if keep_gate:check('G10-waiting-unbound-writer-sees-new-request',waited and p.returncode==0 and pending.returncode!=0 and 'race-kept' in err and before_memory==after_memory,p.stderr+out+err)
        else:check('G11-negative-control-missing-gate-writes',waited and p.returncode==0 and pending.returncode==0 and before_memory!=after_memory,p.stderr+out+err)
    saved=home/'saved-state';s.rename(saved)
    for direct in (False,True):
        for verb in ('pause','resume','advance','abort'):
            cmd=tool('mercury-live','plan-ctl',verb) if direct else tool('mercury-plan',verb)
            p=run(cmd);check('G13-fresh-control-no-state-'+str(direct)+'-'+verb,p.returncode!=0 and not s.exists(),p.stdout+p.stderr)
            if s.exists():shutil.rmtree(s)
    saved.rename(s)
print(f'agent-change ordinary gates: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
