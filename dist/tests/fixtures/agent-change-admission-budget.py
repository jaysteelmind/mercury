"""Aggregate admission validation time: isolated canonical helpers, no providers."""
import fcntl,json,os,shutil,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use JSON::PP;
for my $n(qw(roster bootstrap agent-change agent-admission)){require "$ARGV[0]/packaging/$n.pl"}
my $out;my $j=JSON::PP->new;
eval {
 my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
 my $s=MercuryChange::open_store($ARGV[1],'fixture',$k,'exclusive');
 open(my $mark,'>',"$ENV{HOME}/entered") or die $!;close $mark;
 $out=MercuryAdmission::with_durable_state($s,$ARGV[0],{seat=>'right',kind=>'antigravity',expect_roster_revision=>1,operator_request=>'Fixture change'},sub {
   open(my $f,'>',"$ENV{HOME}/callback") or die $!;close $f;return {ok=>JSON::PP::true};
 });1;
} or $out={error=>"$@"};
# The dynamically scoped transaction budget must not poison later standalone
# delivery checks, which use inspect without scanning plan/claim history.
$out->{standalone}=eval{MercuryAdmission::inspect($ARGV[2],$ARGV[1],'fixture','/bin/sh','-c','printf standalone')};
print $j->canonical->encode($out);
'''
def check(label,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-800:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-admission-budget-') as td:
    h=Path(td);mh=h/'mercury';c=mh/'projects/fixture';s=c/'state';live=s/'live';live.mkdir(parents=True)
    (mh/'.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
    (c/'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: '+td+'\ncreated: 2026-12-12T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-12T00:00:00Z\n\n')
    roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
    team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
    workflow=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
    (s/'team.json').write_text(json.dumps(team));(s/'workflow.json').write_text(json.dumps(workflow));(c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n')
    for p in (s/'team.lock',s/'workflow.lock',live/'shutdown.lock'):p.touch(mode=0o600)
    env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_HOME=str(mh),MERCURY_COLLAB=str(c),MERCURY_PROJECT_ID='fixture')
    def snapshot():return {str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file()}
    def reset():
        for p in (h/'entered',h/'callback',h/'inspect-pids'):p.unlink(missing_ok=True)
    def start(root=ROOT,driver=DRIVER):
        reset();return subprocess.Popen(['perl','-e',driver,str(root),str(c),str(mh)],env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    def finish(p):
        out,err=p.communicate(timeout=12)
        try:return json.loads(out)
        except ValueError:return dict(error=err+out)
    def call(root=ROOT,driver=DRIVER):
        before=time.monotonic();o=finish(start(root,driver));return o,time.monotonic()-before
    def unlocked():
        for p in (s/'team.lock',s/'workflow.lock',live/'shutdown.lock'):
            with p.open('r+') as lock:
                try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:return False
        return not list((s/'plans').glob('*.lock'))
    def clone(name):
        root=h/name;shutil.copytree(ROOT/'packaging',root/'packaging');shutil.copytree(ROOT/'bin',root/'bin');return root
    o,dt=call();check('B1-normal-small-snapshot',o.get('ok') and o.get('standalone')=='standalone' and (h/'callback').exists() and unlocked(),(o,dt))
    # Three individually legal 1.3s canonical calls cannot each reset the total.
    delayed=clone('delayed');rp=delayed/'bin/mercury-resolve.sh';rp.write_text('sleep 1.3\n'+rp.read_text())
    tp=delayed/'packaging/team.pl';tp.write_text('BEGIN { select undef,undef,undef,1.3; }\n'+tp.read_text())
    before=snapshot();o,dt=call(delayed)
    check('B2-canonical-helpers-share-one-budget','admission-budget-exhausted' in o.get('error','') and 2.7<dt<3.7 and not (h/'callback').exists() and snapshot()==before,(o,dt))
    check('B3-timeout-releases-component-and-team-locks',unlocked(),o)
    check('B4-standalone-inspect-survives-transaction-timeout',o.get('standalone')=='standalone',o)
    # Both component waits are under the same EX hold, not two separate budgets.
    reset()
    with (s/'workflow.lock').open('r+') as wl,(live/'shutdown.lock').open('r+') as sl:
        fcntl.flock(wl,fcntl.LOCK_EX);fcntl.flock(sl,fcntl.LOCK_EX)
        begin=time.monotonic();p=start();until=time.monotonic()+2
        while not (h/'entered').exists() and p.poll() is None and time.monotonic()<until:time.sleep(.01)
        reached=(h/'entered').exists();time.sleep(1.4);fcntl.flock(wl,fcntl.LOCK_UN);o=finish(p);dt=time.monotonic()-begin
    check('B5-component-waits-share-one-budget',reached and 'admission-budget-exhausted' in o.get('error','') and 2.7<dt<3.7 and not (h/'callback').exists() and unlocked(),(o,dt))
    plans=c/'plans';ps=s/'plans';plans.mkdir();ps.mkdir()
    for i in range(4):
        name='p'+str(i)
        (plans/(name+'.md')).write_text('plan_id: '+name+'\nautonomy: on\n## Phase 1\nphase_id: 1\ntitle: One\nimplementer: codex\nvalidator: claude-code\nacceptance: Review\nmax_revision_rounds: 1\n')
        (ps/(name+'.state.tsv')).write_text('_plan\tcomplete\t1\t'+name+'\t1\n1\tdone\t2\tvalidation\t0\tclaude-code\t\t0\t1\n')
    o,dt=call();check('B6-small-complete-history-still-valid',o.get('ok') and unlocked(),(o,dt))
    plan_delay=clone('plan-delay');plan=plan_delay/'bin/mercury-plan';plan.write_text('sleep .9\n'+plan.read_text())
    before=snapshot();o,dt=call(plan_delay)
    check('B7-many-plan-checks-cannot-reset-budget','admission-budget-exhausted' in o.get('error','') and 2.7<dt<3.7 and not (h/'callback').exists() and snapshot()==before,(o,dt))
    check('B8-all-acquired-plan-locks-released-on-budget',unlocked(),o)
    stalled=clone('stalled');plan=stalled/'bin/mercury-plan'
    plan.write_text('printf "%s\\n" "$BASHPID" >> "$HOME/inspect-pids"\nsleep 30 &\nprintf "%s\\n" "$!" >> "$HOME/inspect-pids"\nwait\n'+plan.read_text())
    o,dt=call(stalled);time.sleep(.1)
    def alive(pid):
        try:return (Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()[0]!='Z'
        except FileNotFoundError:return False
    pids=[int(v) for v in (h/'inspect-pids').read_text().split()] if (h/'inspect-pids').exists() else []
    check('B9-budget-kills-and-reaps-canonical-child-group','admission-budget-exhausted' in o.get('error','') and dt<3.7 and len(pids)==2 and not any(map(alive,pids)) and unlocked(),(o,dt,pids))
    # Delay ordinary evidence reads, not the external helper; the deadline must
    # also be checked between bounded file/record operations before callback.
    reads=clone('slow-reads');module=reads/'packaging/agent-admission.pl';code=module.read_text();anchor='    return $raw;';assert code.count(anchor)==1
    module.write_text(code.replace(anchor,'    sleep .28; # isolated observation delay\n'+anchor))
    o,dt=call(reads)
    check('B10-file-observation-loop-obeys-budget','admission-budget-exhausted' in o.get('error','') and dt<3.7 and not (h/'callback').exists() and unlocked(),(o,dt))
    # A controller's already-running, shorter budget must not reset at this API.
    scoped=DRIVER.replace('$out=MercuryAdmission::with_durable_state', 'local $MercuryAdmission::deadline=MercuryAdmission::monotonic()+.5;\n $out=MercuryAdmission::with_durable_state')
    o,dt=call(plan_delay,scoped)
    check('B12-inherited-shorter-budget-is-not-reset','admission-budget-exhausted' in o.get('error','') and .4<dt<1.3 and not (h/'callback').exists() and unlocked() and o.get('standalone')=='standalone',(o,dt))
    # The shared budget can expire immediately after fork, before setsid. A
    # private copied-source barrier enlarges that real scheduling window.
    early=clone('early-child');module=early/'packaging/agent-admission.pl';code=module.read_text();fork_anchor='if(!$pid){setsid();'
    assert code.count(fork_anchor)==1
    module.write_text(code.replace(fork_anchor,'if(!$pid){sleep 4;setsid();',1))
    # Do not delay the separate post-transaction standalone observation.
    early_driver=scoped.replace("$out->{standalone}=eval{MercuryAdmission::inspect($ARGV[2],$ARGV[1],'fixture','/bin/sh','-c','printf standalone')};",'')
    o,dt=call(early,early_driver)
    check('B13-budget-cleans-child-before-process-group-exists','admission-budget-exhausted' in o.get('error','') and dt<1.3 and not (h/'callback').exists() and unlocked(),(o,dt))
    # Disable only the aggregate deadline in an isolated copy. All canonical
    # state remains real and valid; the formerly refused slow helpers now finish.
    module=delayed/'packaging/agent-admission.pl';code=module.read_text();anchor='local $deadline=admission_deadline();'
    if code.count(anchor)==1:
        module.write_text(code.replace(anchor,'local $deadline=undef; # isolated negative control'))
        # Histories are unrelated to this helper-specific control.
        shutil.rmtree(plans);shutil.rmtree(ps)
        o,dt=call(delayed)
        check('B11-negative-control-no-aggregate-budget-reaches-callback',o.get('ok') and (h/'callback').exists() and dt>3.7,(o,dt))
    else:check('B11-negative-control-no-aggregate-budget-reaches-callback',False,'aggregate deadline not implemented')
print(f'agent-change admission budget: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
