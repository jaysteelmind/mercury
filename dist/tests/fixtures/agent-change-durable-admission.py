"""File-level admission in disposable homes. No provider or production request route."""
import copy,fcntl,hashlib,json,os,shutil,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use JSON::PP;
for my $n(qw(roster bootstrap agent-change agent-admission)){require "$ARGV[0]/packaging/$n.pl"}
my $j=JSON::PP->new;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
 my $s=MercuryChange::open_store($ARGV[1],'fixture',$k,$ARGV[2]//'exclusive');
 $out=MercuryAdmission::with_durable_state($s,$ARGV[0],$a,sub {return $_[0]});1;
} or $out={error=>"$@"};print $j->canonical->encode($out);
'''
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-700:],flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-durable-admission-') as td:
    home=Path(td);mh=home/'mercury';c=mh/'projects/fixture';state=c/'state';state.mkdir(parents=True)
    repo=home/'repo';repo.mkdir();(mh/'.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
    project='protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: '+str(repo)+'\ncreated: 2026-12-12T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-12T00:00:00Z\n\nFixture\n'
    (c/'project.md').write_text(project)
    roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),
        known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],
        binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
    team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
    workflow=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
    neutral='protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n'
    tp=state/'team.json';wp=state/'workflow.json';hp=c/'HANDOFF.md'
    tp.write_text(json.dumps(team));wp.write_text(json.dumps(workflow));hp.write_text(neutral)
    (state/'team.lock').touch(mode=0o600);(state/'workflow.lock').touch(mode=0o600)
    live=state/'live';live.mkdir();(live/'shutdown.lock').touch(mode=0o600)
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_HOME=str(mh),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='fixture')
    args=dict(seat='right',kind='antigravity',expect_roster_revision=1,operator_request='Fixture replacement')
    def call(extra=None,opts=None,mode='exclusive',wait=True):
        cmd=['perl','-e',DRIVER,str(ROOT),str(c),mode];kw=dict(env={**env,**(extra or {})},text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if not wait:
            p=subprocess.Popen(cmd,stdin=subprocess.PIPE,**kw);p.stdin.write(json.dumps({**args,**(opts or {})}));p.stdin.close();p.stdin=None;return p
        p=subprocess.run(cmd,input=json.dumps({**args,**(opts or {})}),timeout=12,**kw)
        return json.loads(p.stdout) if p.returncode==0 else dict(error=p.stderr)
    def files():return {str(p.relative_to(c)):(p.read_bytes(),p.stat().st_mode&0o777) for p in c.rglob('*') if p.is_file() and not p.is_symlink()}
    def refuse(label,needle,extra=None,opts=None):
        before=files();o=call(extra,opts);check(label,needle in o.get('error','') and files()==before,o)
    o=call();check('D1-neutral-valid-durable-state',o.get('ok') is True and o.get('runtime_verified') is False,o)
    check('D2-snapshot-binds-exact-team-and-handoff',o.get('digests',{}).get('team')==hashlib.sha256(tp.read_bytes()).hexdigest() and o.get('digests',{}).get('handoff')==hashlib.sha256(hp.read_bytes()).hexdigest(),o)
    check('D3-no-journal-or-reservation-created',not (state/'agent-change.json').exists() and json.loads(tp.read_text())==team)
    bound=dict(MERCURY_AGENT='claude-code',MERCURY_SEAT='left',MERCURY_INCARNATION='1',MERCURY_LAUNCH_ID='l-one')
    o=call(bound);check('D4-exact-staying-caller',o.get('ok') is True,o)
    refuse('D5-outgoing-caller','outgoing-caller',{**bound,'MERCURY_AGENT':'codex','MERCURY_SEAT':'right'})
    for label,changes,needle in [('incarnation',{'MERCURY_INCARNATION':'2'},'stale-incarnation'),('launch',{'MERCURY_LAUNCH_ID':'l-other'},'other-launch'),('seat',{'MERCURY_SEAT':'right'},'wrong-seat'),('project',{'MERCURY_PROJECT_ID':'other'},"MERCURY_PROJECT_ID 'other' differs from physical project ID 'fixture'"),('missing-seat',{'MERCURY_SEAT':''},'wrong-seat')]:
        refuse('D6-binding-'+label,needle,{**bound,**changes})
    for label,opts,needle in [('same',{'kind':'codex'},'same-kind'),('duplicate',{'kind':'claude'},'duplicate-kind'),('unknown',{'kind':'missing'},'unknown-kind'),('revision',{'expect_roster_revision':0},'roster-revision'),('seat',{'seat':'upper'},'invalid-request'),('request',{'operator_request':''},'invalid-request')]:
        refuse('D7-request-'+label,needle,opts=opts)
    single=copy.deepcopy(team);single.update(work_mode='single',active_agent='codex',mode_revision=2);tp.write_text(json.dumps(single))
    refuse('D8-standby-cannot-initiate','standby-caller',bound)
    o=call();check('D9-operator-may-target-active-seat',o.get('ok') is True,o)
    o=call(dict(MERCURY_AGENT='codex',MERCURY_SEAT='right',MERCURY_INCARNATION='1',MERCURY_LAUNCH_ID='l-one'),{'seat':'left'})
    check('D10-active-caller-may-target-standby',o.get('ok') is True,o)
    tp.write_text(json.dumps(team))
    bad=copy.deepcopy(team);bad.update(phase='submissions',lead='unassigned',reviewer='unassigned');tp.write_text(json.dumps(bad));refuse('D11-active-competition','active-competition');tp.write_text(json.dumps(team))
    bad=copy.deepcopy(team);bad['history']=[{'author':'missing'}];tp.write_text(json.dumps(bad));refuse('D12-canonical-team-history','team');tp.write_text(json.dumps(team))
    for path,raw,label,needle in [(tp,'{"project_id":"fixture","project_id":"fixture"}','duplicate-team','duplicate'),(wp,'{}','invalid-workflow','workflow'),(hp,neutral.replace('done','ready'),'unfinished-handoff','handoff'),(c/'project.md',project.replace('state: ready','state: provisional'),'provisional','project-not-ready')]:
        old=path.read_bytes();path.write_text(raw);refuse('D13-'+label,needle);path.write_bytes(old)
    pending=state/'roster.provisional.json';pending.write_text('{}');refuse('D14-pending-bootstrap-preserved','pending-bootstrap');pending.unlink()
    pp=c/'project.md';old=pp.read_bytes();pp.unlink();outside=home/'project-copy';outside.write_bytes(old);pp.symlink_to(outside);refuse('D15-linked-project','record header unavailable: mercury project record: record is not a regular file');pp.unlink();pp.write_bytes(old)
    locks=c/'locks';locks.mkdir();claim=locks/'fixture.lock.md'
    claim_text='protocol_version: 1\ntask_id: fixture\nowner: codex\ncreated: 2020-01-01T00:00:00Z\nexpires: 2020-01-02T00:00:00Z\nrepo: '+str(repo)+'\nclaims: ["a.txt"]\nreason: fixture\n'
    claim.write_text(claim_text);refuse('D16-expired-outgoing-claim-still-blocks','outgoing-claim')
    claim.write_text(claim_text.replace('owner: codex','owner: claude-code'));o=call();check('D17-staying-claim-recorded',o.get('ok') is True and len(o.get('claims',[]))==1,o)
    claim.unlink();claim.symlink_to(outside);refuse('D18-linked-claim','linked');claim.unlink()
    claim.write_text(claim_text.replace('owner: codex','owner: missing'));refuse('D19-unknown-claim-owner','invalid-claim');claim.unlink()
    staying_claim=claim_text.replace('owner: codex','owner: claude-code')
    for field,raw in [('expires',staying_claim.replace('2020-01-02T00:00:00Z','yesterday')),
        ('claims',staying_claim.replace('["a.txt"]','["/external/a.txt"]')),
        ('owner',staying_claim.replace('owner: claude-code\n','')),
        ('header',staying_claim.replace('reason: fixture','informal claim line'))]:
        claim.write_text(raw);before=files();o=call()
        check('D39-claim-diagnostic-'+field,'locks/fixture.lock.md' in o.get('error','') and field in o['error']
            and o['error'].count('agent change admission:')==1 and (field!='header' or 'line 8' in o['error']) and files()==before,o)
        claim.unlink()
    claim.symlink_to(outside);o=call();check('D39-claim-diagnostic-file','locks/fixture.lock.md' in o.get('error','') and 'file' in o['error'] and claim.is_symlink(),o);claim.unlink()
    lifecycle=dict(protocol_version=1,schema=2,project_id='fixture',collab=str(c),app=str(ROOT),purpose='documents',request_id='docs-one',launch_id='l-one',phase='complete',
        seats=dict(left=dict(participant='claude-code',pane='%1',incarnation=1),right=dict(participant='codex',pane='%2',incarnation=1)))
    lp=live/'shutdown.json'
    for phase in ('starting','saving','finishing','farewell','closing','failed','unknown'):
        lp.write_text(json.dumps({**lifecycle,'phase':phase,'expires':1}));refuse('D20-lifecycle-'+phase,'lifecycle')
    for phase in ('complete','incomplete','cancelled'):
        lp.write_text(json.dumps({**lifecycle,'phase':phase}));o=call();check('D21-terminal-lifecycle-'+phase,o.get('ok') is True,o)
    bad=copy.deepcopy(lifecycle);bad['seats']['right']['pane']='%1';lp.write_text(json.dumps(bad));refuse('D22-malformed-terminal-lifecycle','shutdown');lp.unlink()
    plans=c/'plans';plans.mkdir();ps=state/'plans';ps.mkdir();ptr=state/'active-plan'
    spec=plans/'p.md';spec.write_text('plan_id: p\nautonomy: on\n\n## Phase 1\nphase_id: 1\ntitle: One\nimplementer: codex\nvalidator: claude-code\nacceptance: Check output\nmax_revision_rounds: 1\n')
    sf=ps/'p.state.tsv';done='_plan\tcomplete\t1\tp\t1\n1\tdone\t2\tvalidation\t0\tclaude-code\t\t0\t1\n'
    sf.write_text(done);ptr.write_text('p\n');o=call();check('D23-completed-plan-history',o.get('ok') is True,o)
    sf.write_text(done.replace('complete','aborted').replace('\tdone\t','\tdispatch-pending\t'));o=call();check('D24-aborted-plan-history',o.get('ok') is True,o)
    for status in ('started','paused','operator-review'):
        sf.write_text(done.replace('complete',status).replace('\tdone\t','\tawaiting-validation\t'));refuse('D25-unfinished-plan-'+status,'unfinished-plan')
    ptr.unlink();refuse('D26-orphan-unfinished-plan','unfinished-plan')
    sf.write_text(done);ptr.write_text('p\n');sf.write_text(done+done.splitlines()[1]+'\n');refuse('D27-duplicate-plan-row','invalid-plan');sf.write_text(done)
    old=spec.read_text();spec.write_text(old.replace('validator: claude-code','validator: codex'));refuse('D28-invalid-plan-spec','plan');spec.write_text(old)
    held=ps/'p.lock';held.mkdir();before=files();start=time.monotonic();o=call();check('D29-held-plan-lock-refuses-without-reclaim', 'plan-lock-busy' in o.get('error','') and held.is_dir() and files()==before and time.monotonic()-start<4,o);held.rmdir()
    ptr.write_text('../p\n');refuse('D30-unsafe-plan-pointer','invalid-plan');ptr.unlink();sf.unlink();spec.unlink()
    o=call(mode='shared');check('D31-exclusive-lock-required','exclusive team lock required' in o.get('error',''),o)
    # Holding an inner lock cannot become an unbounded inversion: admission refuses.
    with (live/'shutdown.lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);start=time.monotonic();o=call();check('D32-bounded-lifecycle-lock','component-lock-busy' in o.get('error','') and time.monotonic()-start<5,o)
    # Procedural claims are snapshotted by identity, not content alone.
    claim.write_text(claim_text.replace('owner: codex','owner: claude-code'));one=call()
    replacement=locks/'replacement';replacement.write_bytes(claim.read_bytes());replacement.replace(claim);two=call()
    check('D33-claim-replacement-detected',one.get('ok') is True and two.get('ok') is True and one.get('digests',{}).get('claims')!=two.get('digests',{}).get('claims'),[one,two])
    claim.unlink()
    # Narrow isolated source barrier: uncoordinated evidence arriving after the
    # initial snapshot must be detected before the callback. No runtime test hook.
    pkg=home/'fixture-package';shutil.copytree(ROOT/'packaging',pkg)
    ready=home/'snapshot-read';go=home/'continue'
    ap=pkg/'agent-admission.pl';code=ap.read_text();anchor='for my $path(sort keys %files) {'
    assert code.count(anchor)==1
    ap.write_text(code.replace(anchor,'open(my $notice, ">'+str(ready)+'") or die $!; close $notice; my $until=time()+5; until(-e "'+str(go)+'"){time()<$until or die "fixture barrier timeout";sleep .01}\n        '+anchor))
    race_driver=DRIVER.replace('require "$ARGV[0]/packaging/$n.pl"','require (($n eq "agent-admission" ? "$ARGV[3]" : "$ARGV[0]/packaging")."/$n.pl")')
    for label,path,contents in [('new-lifecycle',lp,json.dumps({**lifecycle,'phase':'saving'})),('new-plan',sf,done.replace('complete','paused')),('new-pointer',ptr,'p\n'),('new-claim',claim,claim_text),('new-staying-claim',claim,staying_claim),('changed-project',pp,project.replace('state: ready','state: archived')),('replaced-workflow-lock',state/'workflow.lock','')]:
        for marker in (ready,go):
            if marker.exists():marker.unlink()
        old=path.read_bytes() if path.exists() else None
        p=subprocess.Popen(['perl','-e',race_driver,str(ROOT),str(c),'exclusive',str(pkg)],env=env,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        p.stdin.write(json.dumps(args));p.stdin.close();p.stdin=None
        end=time.monotonic()+8
        while not ready.exists() and p.poll() is None and time.monotonic()<end:time.sleep(.01)
        reached=ready.exists()
        if label=='replaced-workflow-lock':
            replacement=home/'replacement-lock';replacement.write_text(contents);replacement.replace(path)
        else:path.write_text(contents)
        go.touch();out,err=p.communicate(timeout=8)
        try:o=json.loads(out)
        except ValueError:o=dict(error=err)
        check('D34-'+label+'-between-snapshots-refuses',reached and bool(o.get('error')),o)
        if label=='new-staying-claim':check('D42-claim-recheck-diagnostic','locks/fixture.lock.md' in o.get('error','') and 'file' in o['error'],o)
        if old is None:path.unlink()
        else:path.write_bytes(old)
    # The internal callback runs under all ordered locks and can close the gate
    # atomically. The runtime digest here is fixture data, not production proof.
    sf.write_text(done);ptr.write_text('p\n');spec.write_text('plan_id: p\nautonomy: on\n\n## Phase 1\nphase_id: 1\ntitle: One\nimplementer: codex\nvalidator: claude-code\nacceptance: Check output\nmax_revision_rounds: 1\n')
    # Cleanup must preserve the callback error, try every owned lock, and never
    # remove unexpected contents or a replacement lock to make cleanup succeed.
    qspec=plans/'q.md';qspec.write_text(spec.read_text().replace('plan_id: p','plan_id: q'))
    qstate=ps/'q.state.tsv';qstate.write_text(done.replace('\tp\t','\tq\t'))
    for failure in ('nonempty','replaced'):
        sabotage=(r'''open(my $f,'>',"$ARGV[1]/state/plans/q.lock/retained") or die $!;print {$f} 'evidence';close $f;''' if failure=='nonempty' else
            r'''rename("$ARGV[1]/state/plans/q.lock","$ARGV[1]/state/plans/q.saved") or die $!;mkdir("$ARGV[1]/state/plans/q.lock") or die $!;''')
        faulty=DRIVER.replace('sub {return $_[0]}',"sub {"+sabotage+"die qq{fixture-original-error\\n};}")
        r=subprocess.run(['perl','-e',faulty,str(ROOT),str(c)],env=env,text=True,input=json.dumps(args),capture_output=True,timeout=12)
        o=json.loads(r.stdout) if r.returncode==0 else dict(error=r.stderr)
        check('D40-cleanup-all-locks-'+failure,not (ps/'p.lock').exists() and (ps/'q.lock').is_dir() and 'fixture-original-error' in o.get('error','') and 'q.lock' in o['error'],o)
        if (ps/'p.lock').exists():(ps/'p.lock').rmdir()
        if failure=='nonempty':
            check('D41-cleanup-preserves-foreign-file',(ps/'q.lock/retained').read_text()=='evidence')
            (ps/'q.lock/retained').unlink()
        (ps/'q.lock').rmdir()
        if (ps/'q.saved').exists():(ps/'q.saved').rmdir()
    qspec.unlink();qstate.unlink()
    for marker in (ready,go):
        if marker.exists():marker.unlink()
    callback=r'''sub {
        my $v=$_[0];open(my $notice,'>',$ARGV[3]) or die $!;close $notice;
        my $until=Time::HiRes::time()+5;until(-e $ARGV[4]){Time::HiRes::time()<$until or die 'fixture callback timeout';Time::HiRes::sleep(.01)}
        my $q={map {$_=>$v->{$_}} qw(project_id collaboration source_app launch_id seat original_tuple staying_tuple target operator_request authority)};
        @{$q}{qw(schema revision change_id phase attempts current_attempt conflict)}=(1,1,'durable-fixture','requested',[],undef,undef);
        $q->{admission}={%{$v->{digests}},runtime=>Digest::SHA::sha256_hex('fixture-only')};
        MercuryChange::create($s,$q);return {ok=>JSON::PP::true};
    }'''
    transaction_driver=DRIVER.replace('sub {return $_[0]}',callback)
    p=subprocess.Popen(['perl','-e',transaction_driver,str(ROOT),str(c),'exclusive',str(ready),str(go)],env=env,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    p.stdin.write(json.dumps(args));p.stdin.close();p.stdin=None
    end=time.monotonic()+8
    while not ready.exists() and p.poll() is None and time.monotonic()<end:time.sleep(.01)
    for name in ('team.lock','workflow.lock','live/shutdown.lock'):
        blocked=False
        with (state/name).open('r+') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:blocked=True
        check('D35-callback-retains-'+name,ready.exists() and blocked)
    check('D36-callback-retains-plan-lock',(ps/'p.lock').is_dir())
    go.touch();out,err=p.communicate(timeout=8)
    check('D37-request-published-under-admission-locks',p.returncode==0 and json.loads(out).get('ok') is True and (state/'agent-change.json').is_file() and not (ps/'p.lock').exists(),out+err)
    o=call();check('D38-second-controller-refuses-open-change','durable-fixture' in o.get('error',''),o)
print(f'agent-change durable admission: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
