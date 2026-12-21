"""Physical project binding at live/history boundaries; disposable authorities only."""
import fcntl, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
def check(label, ok, detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+label,flush=True)
    else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-1200:],flush=True)

class Fixture:
    def __init__(self, td, app=ROOT):
        self.root=Path(td);self.app=app;self.home=self.root/'mercury';self.c=self.home/'projects/fixture';self.s=self.c/'state'
        for p in (self.s/'live',self.s/'plans',self.c/'plans'):p.mkdir(parents=True,exist_ok=True)
        (self.home/'.mercury-home').write_text('protocol_version: 1\nlayout: 2\n')
        (self.c/'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nproject_name: Fixture\nstate: ready\nrepo_dir: '+td+'\ncreated: 2026-12-12T00:00:00Z\ncreated_by: add-project\nfinalized: 2026-12-12T00:00:00Z\n\n')
        roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
        team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
        workflow=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
        (self.s/'team.json').write_text(json.dumps(team));(self.s/'workflow.json').write_text(json.dumps(workflow))
        (self.c/'HANDOFF.md').write_text('protocol_version: 1\ntask_id: none\nfrom: none\nto: none\nstatus: done\n')
        for p in (self.s/'team.lock',self.s/'workflow.lock',self.s/'live/shutdown.lock'):p.touch(mode=0o600)
        (self.c/'plans/p.md').write_text('plan_id: p\ntitle: Fixture\nautonomy: on\n## Phase 1\nphase_id: 1\ntitle: One\nimplementer: codex\nvalidator: claude-code\nacceptance: Review\nmax_revision_rounds: 1\n')
        (self.s/'plans/p.state.tsv').write_text('_plan\tcomplete\t1\tp\t1\n1\tdone\t2\tvalidation\t0\tclaude-code\t\t0\t1\n')
        (self.root/'stub').mkdir();stub=self.root/'stub/tmux'
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$HOME/sent"\nexit 0\n');stub.chmod(0o700)
        self.env=dict(PATH=str(self.root/'stub')+':/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',MERCURY_HOME=str(self.home),MERCURY_COLLAB=str(self.c),MERCURY_PROJECT_ID='fixture',MERCURY_LAUNCH_ID='l-one',MERCURY_WORKFLOW='0',MERCURY_FORENSICS='0',MERCURY_AUDIT='0',MERCURY_TELEMETRY='0',MERCURY_LEFT_PANE='%1',MERCURY_RIGHT_PANE='%2',MERCURY_AUTO_HANDOFF='1',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true',MERCURY_PLAN_CTL_WAIT_MIN='0',MERCURY_PLAN_LOCK_WAIT_SECONDS='0')
    def run(self,argv,extra=None,**kw):
        return subprocess.run(list(map(str,argv)),env=self.env|(extra or {}),cwd=self.app,text=True,capture_output=True,timeout=12,**kw)
    def capture(self):
        p=self.run(['perl',self.app/'packaging/live-admission.pl',self.c,'fixture','capture','codex'])
        assert p.returncode==0,p.stderr
        return p.stdout.strip()
    def snapshot(self):
        return {str(p.relative_to(self.c)):['link',os.readlink(p)] if p.is_symlink() else ['file',p.read_bytes()] if p.is_file() else ['dir'] for p in self.c.rglob('*')}
    def sent(self):return (self.root/'sent').read_text() if (self.root/'sent').exists() else ''
    def shell(self,body,extra=None,**kw):
        path=self.root/'functions.sh';path.write_text((self.app/'bin/mercury-live').read_text().split('case "${1:-run}"')[0])
        return self.run(['bash','-c','. "$1"; MERCURY_LIB_DIR="$2/bin"; . "$2/bin/mercury-resolve.sh"; mercury_resolve; LIVE_SELF_DIR="$2/bin"; '+body,'_',path,self.app],extra,**kw)
    def argv(self,route,ident='fixture',c=None,token=''):
        c=c or self.c
        if route in ('capture','check'):return ['perl',self.app/'packaging/live-admission.pl',c,ident,route,'codex' if route=='capture' else token]
        if route=='input':return ['perl',self.app/'packaging/live-input.pl',c,ident,token,'codex','%2','keys','C-m']
        if route in ('history','assert-start'):return ['perl',self.app/'packaging/plan-history.pl',c,ident,route,'p']
        return ['perl',self.app/'packaging/plan-archive.pl',c,ident,'--finished']

variants=('ordinary','empty-argument','empty-env','stale-env','argument-conflict','record-conflict','modern-missing-id','duplicate','malformed','oversized','format-file','format-directory','record-format','alias')
for route in ('capture','check','input','history','assert-start','archive-empty'):
    for variant in variants:
        with tempfile.TemporaryDirectory(prefix='mercury-project-producers-') as td:
            f=Fixture(td);token=f.capture() if route in ('check','input') else '';ident='fixture';c=f.c;extra={}
            if variant=='empty-argument':ident=''
            if variant=='empty-env':extra['MERCURY_PROJECT_ID']=''
            if variant=='stale-env':extra['MERCURY_PROJECT_ID']='old'
            if variant=='argument-conflict':ident='other'
            record=f.c/'project.md';raw=record.read_text()
            if variant=='record-conflict':record.write_text(raw.replace('project_id: fixture','project_id: other'))
            if variant=='modern-missing-id':record.write_text(raw.replace('project_id: fixture\n',''))
            if variant=='duplicate':record.write_text('project_id: fixture\n'+raw)
            if variant=='malformed':record.write_text('not a header\n\n')
            if variant=='oversized':record.write_text('project_id: fixture\nlong: '+'x'*66000+'\n\n')
            if variant=='format-file':(f.s/'authority-format.json').write_text('{}')
            if variant=='format-directory':(f.s/'authority').mkdir()
            if variant=='record-format':record.write_text(raw.replace('record: project\n','record: project\nauthority_format: 2\n'))
            if variant=='alias':c=f.root/'alias';c.symlink_to(f.c,target_is_directory=True)
            if route=='archive-empty':(f.s/'plans/p.state.tsv').unlink()
            before=f.snapshot();p=f.run(f.argv(route,ident,c,token),extra);ok=variant in ('ordinary','empty-argument','empty-env');wanted=0 if ok else 5 if route=='input' else 2
            label=route+'/'+variant
            check(label+'/exit',p.returncode==wanted,(p.returncode,p.stdout,p.stderr))
            check(label+'/no-project-effects',f.snapshot()==before)
            check(label+'/delivery-class',f.sent()==('send-keys -t %2 C-m\n' if ok and route=='input' else ''),f.sent())
            if not ok:check(label+'/named',bool(re.search('mercury project (identity|format):',p.stderr)),p.stderr)
            if variant=='stale-env':check(label+'/restart',"'old'" in p.stderr and 'restart Mercury' in p.stderr,p.stderr)

for route in ('input','archive'):
    with tempfile.TemporaryDirectory(prefix='mercury-producer-no-defaults-') as td:
        f=Fixture(td);token=f.capture() if route=='input' else ''
        if route=='input':shutil.rmtree(f.s)
        else:(f.s/'team.lock').unlink();(f.s/'live/shutdown.lock').unlink()
        rec=f.c/'project.md';rec.write_text(rec.read_text().replace('project_id: fixture','project_id: other'))
        before=f.snapshot();p=f.run(f.argv(route,token=token))
        check(route+'/early-refusal',p.returncode==(5 if route=='input' else 2),p.stderr)
        check(route+'/no-defaults',f.snapshot()==before,list(f.snapshot().keys()-before.keys()))

for mode in ('shared','exclusive'):
    for route in ('capture','check','input','archive','history'):
        with tempfile.TemporaryDirectory(prefix='mercury-producer-inherited-') as td:
            f=Fixture(td);token=f.capture() if route in ('input','check') else ''
            if route=='history':(f.s/'plans/p.lock').mkdir()
            before=f.snapshot()
            with (f.s/'team.lock').open('r+') as lock:
                fcntl.flock(lock,fcntl.LOCK_SH if mode=='shared' else fcntl.LOCK_EX)
                p=f.run(f.argv(route,token=token),{'MERCURY_TEAM_LOCK_FD':str(lock.fileno())},pass_fds=(lock.fileno(),))
                check('inherited/'+mode+'/'+route,p.returncode==(2 if route in ('input','archive') else 0),p.stderr)
                with (f.s/'team.lock').open('r') as probe:
                    try:fcntl.flock(probe,fcntl.LOCK_SH|fcntl.LOCK_NB);ex=False
                    except BlockingIOError:ex=True
                check('inherited/'+mode+'/'+route+'/strength',ex==(mode=='exclusive'))
                check('inherited/'+mode+'/'+route+'/no-effects',before==f.snapshot())

for route in ('capture','input','archive'):
    with tempfile.TemporaryDirectory(prefix='mercury-producer-before-lock-') as td:
        f=Fixture(td);token=f.capture() if route=='input' else '';before=f.snapshot()
        with (f.s/'team.lock').open('r+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            start=time.monotonic();p=f.run(f.argv(route,token=token),{'MERCURY_PROJECT_ID':'old'});elapsed=time.monotonic()-start
        check('pre-lock/'+route+'/named',p.returncode==(5 if route=='input' else 2) and 'restart Mercury' in p.stderr,p.stderr)
        check('pre-lock/'+route+'/no-wait',elapsed<1,elapsed)
        check('pre-lock/'+route+'/no-effects',before==f.snapshot())

with tempfile.TemporaryDirectory(prefix='mercury-producer-relative-') as td:
    f=Fixture(td)
    for script in (ROOT/'packaging/project-format.pl','packaging/project-format.pl'):
        p=f.run(['perl',script,'project-id',f.c,'fixture'])
        check('module/'+str(script),p.returncode==0 and p.stdout=='fixture\n',p.stderr)
    caller=f.root/'caller.pl';caller.write_text('require "'+str(ROOT/'packaging/project-format.pl')+'"; print MercuryProjectFormat::assert_project({collab=>$ARGV[0],project_id=>"fixture"});')
    p=f.run(['perl',caller,f.c]);check('module/foreign-caller',p.returncode==0 and p.stdout=='fixture',p.stderr)

needle='${MERCURY_PROJECT_ID:-${COLLAB##*/}}'
def precedence_hits(root):
    return [str(p.relative_to(root)) for p in (root/'bin').glob('*') if p.is_file() and needle in p.read_text()]
hits=precedence_hits(ROOT)
check('lint/no-environment-precedence',not hits,hits)
# No file-level exemptions: an added occurrence in any bin file must trip the scan.
with tempfile.TemporaryDirectory(prefix='mercury-producer-lint-') as td:
    root=Path(td);(root/'bin').mkdir();(root/'bin/mercury-doctor').write_text('# neutral diagnostic\n'+needle+'\n')
    check('lint/reintroduced-occurrence',precedence_hits(root)==['bin/mercury-doctor'])

# A private loaded barrier stops after the first check (second for archive's
# per-plan entry). The real helper then must see changed authority under its lock.
for route in ('capture','check','input','archive'):
    for change in ('record','format'):
        with tempfile.TemporaryDirectory(prefix='mercury-producer-race-') as td:
            f=Fixture(td);token=f.capture() if route in ('check','input') else ''
            app=f.root/'app';shutil.copytree(ROOT/'packaging',app/'packaging');shutil.copytree(ROOT/'bin',app/'bin');f.app=app
            fmt=app/'packaging/project-format.pl';code=fmt.read_text()
            anchor='    return MercuryProjectRecord::selected_id($c->{collab},$c->{project_id},$env,$record);'
            assert code.count(anchor)==1
            barrier=r'''    my $result=MercuryProjectRecord::selected_id($c->{collab},$c->{project_id},$env,$record);
    our $fixture_calls; ++$fixture_calls;
    if($ENV{PRODUCER_BARRIER} && $fixture_calls==$ENV{PRODUCER_PAUSE_AT}) {
        open(my $f,'>',$ENV{PRODUCER_BARRIER}.'.ready') or die $!;close $f;
        my $end=time()+8;while(!-e $ENV{PRODUCER_BARRIER}.'.go'){time()<$end or die "fixture barrier timeout";select undef,undef,undef,.005}
    }
    return $result;'''
            fmt.write_text(code.replace(anchor,barrier))
            # If a missing locked guard delegates the refusal to a later child,
            # record that fact. The test requires rejection before that child.
            team=app/'packaging/team.pl';team.write_text('BEGIN {open(my $h,">",'+json.dumps(str(f.root/'unexpected-inspection'))+');print $h "called";close $h;}\n'+team.read_text())
            barrier_path=str(f.root/'barrier');env=f.env|dict(PRODUCER_BARRIER=barrier_path,PRODUCER_PAUSE_AT='2' if route=='archive' else '1')
            before=f.snapshot();argv=f.argv(route,token=token)
            p=subprocess.Popen(list(map(str,argv)),env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            end=time.monotonic()+8
            while not Path(barrier_path+'.ready').exists() and p.poll() is None and time.monotonic()<end:time.sleep(.005)
            reached=Path(barrier_path+'.ready').exists();check('race/'+route+'/'+change+'/barrier',reached)
            if change=='record':
                rec=f.c/'project.md';rec.write_text(rec.read_text().replace('project_id: fixture','project_id: other'))
            else:(f.s/'authority-format.json').write_text('{}')
            after_change=f.snapshot();Path(barrier_path+'.go').touch()
            try:out,err=p.communicate(timeout=10)
            except subprocess.TimeoutExpired:p.kill();out,err=p.communicate()
            check('race/'+route+'/'+change+'/fresh-refusal',p.returncode==(5 if route=='input' else 2) and 'mercury project ' in err,(p.returncode,out,err))
            check('race/'+route+'/'+change+'/no-effects',after_change==f.snapshot() and not f.sent())
            check('race/'+route+'/'+change+'/no-late-inspection',not (f.root/'unexpected-inspection').exists())
            with (f.s/'team.lock').open('r+') as lock:
                try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);released=True
                except BlockingIOError:released=False
            check('race/'+route+'/'+change+'/released',released)

for entry in ('start','walker'):
    with tempfile.TemporaryDirectory(prefix='mercury-producer-history-entry-') as td:
        f=Fixture(td);app=f.root/'app';shutil.copytree(ROOT/'packaging',app/'packaging');shutil.copytree(ROOT/'bin',app/'bin');f.app=app
        history=app/'packaging/plan-history.pl';code=history.read_text();anchor='        MercuryChange::identity($c);my $s={collab=>$c,id=>$id};'
        assert code.count(anchor)==1
        probe='''        open(my $probe,'<',"$c/state/team.lock") or die $!;
        my $held=!flock($probe,6);close $probe;
        open(my $trace,'>>',$ENV{PRODUCER_TRACE}) or die $!;print $trace "$cmd:$pid:team=$held:plan=".(-d "$c/state/plans/$pid.lock"?1:0)."\\n";close $trace;
'''
        history.write_text(code.replace(anchor,anchor+'\n'+probe))
        trace=f.root/'history.trace';extra={'PRODUCER_TRACE':str(trace)}
        if entry=='start':p=f.run(['bash',app/'bin/mercury-live','plan-ctl','start','p'],extra)
        else:
            (f.s/'plans/p.state.tsv').unlink();(f.s/'active-plan').write_text('p\n')
            with (f.s/'team.lock').open('r+') as lock:
                fcntl.flock(lock,fcntl.LOCK_SH)
                extra['MERCURY_TEAM_LOCK_FD']=str(lock.fileno())
                p=f.shell('phase_actors_active() { return 1; }; phase_walker_tick_held p "" "" "" "" "" "" "" ""',extra,pass_fds=(lock.fileno(),))
        text=trace.read_text() if trace.exists() else ''
        check('history-entry/'+entry+'/real-helper',p.returncode==0 and 'assert-start:p:team=1:plan=1' in text,(p.returncode,text,p.stderr))
        check('history-entry/'+entry+'/no-input',not f.sent())

with tempfile.TemporaryDirectory(prefix='mercury-producer-locked-notice-') as td:
    f=Fixture(td)
    with (f.s/'team.lock').open('r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH)
        p=f.shell('project_refusal_notice "mercury project identity: conflict; restart Mercury"',{'MERCURY_TEAM_LOCK_FD':str(lock.fileno())},pass_fds=(lock.fileno(),))
        check('notice/defer-while-team-held',p.returncode==0 and not (f.root/'.cache/mercury/project-notices').exists(),p.stderr)

for route in ('capture','check','input','history','archive','doctor'):
    for variant in ('ordinary','alias','stale-env','format'):
        with tempfile.TemporaryDirectory(prefix='mercury-producer-shell-') as td:
            f=Fixture(td);token=f.capture() if route in ('check','input') else '';extra={'TOKEN':token}
            if variant=='alias':
                alias=f.root/'alias';alias.symlink_to(f.c,target_is_directory=True);extra['MERCURY_COLLAB']=str(alias)
            elif variant=='stale-env':extra['MERCURY_PROJECT_ID']='old'
            elif variant=='format':(f.s/'authority-format.json').write_text('{}')
            before=f.snapshot()
            if route in ('capture','check','input'):
                body={'capture':'live_delivery_capture codex','check':'live_delivery_check "$TOKEN"','input':'live_input_key codex %2 "$TOKEN" keys C-m'}[route]
                p=f.shell(body,extra)
            elif route in ('history','archive'):
                p=f.run(['bash',ROOT/'bin/mercury-plan',route,'p'],extra)
            else:p=f.run(['bash',ROOT/'bin/mercury-doctor'],extra|{'MERCURY_DOCTOR_MODE':'local'})
            good=variant in ('ordinary','alias');label='shell/'+route+'/'+variant
            if route=='doctor':check(label+'/status',good or 'WARN plans.history' in p.stdout,p.stdout+p.stderr)
            else:check(label+'/status',p.returncode==(0 if good else 6 if route=='input' else 2),(p.returncode,p.stdout,p.stderr))
            if not(good and route=='archive'):check(label+'/no-project-effects',before==f.snapshot())
            check(label+'/keys',f.sent()==('send-keys -t %2 C-m\n' if good and route=='input' else ''),f.sent())
            if variant=='stale-env':check(label+'/restart','restart Mercury' in p.stdout+p.stderr,p.stdout+p.stderr)

with tempfile.TemporaryDirectory(prefix='mercury-producer-budget-') as td:
    f=Fixture(td);before=f.snapshot()
    driver=r'''
require "$ARGV[0]/packaging/plan-archive.pl";
my ($k,$err)=MercuryRoster::kinds($ARGV[0]);die $err unless $k;
my $guard=\&MercuryProjectFormat::assert_project;my $calls=0;my $archive_calls=0;
{no warnings 'redefine';*MercuryProjectFormat::assert_project=sub {my $id=$guard->(@_);++$calls;Time::HiRes::sleep(.25) if caller eq 'MercuryPlanArchive' && ++$archive_calls==2;return $id};
 *MercuryAdmission::component_lock=sub {open(my $h,'>',$ARGV[3]);print $h 'late component';close $h;die "component reached after guard budget\n"};}
local $MercuryAdmission::deadline=MercuryAdmission::monotonic()+.15;
my $original=$MercuryAdmission::deadline;
eval {MercuryPlanArchive::archive_one($ARGV[1],'fixture',$ARGV[0],$ARGV[2],$k,'p',0,undef);1} or print $@;
die 'deadline reset' unless $original==$MercuryAdmission::deadline;
print "calls=$calls archive_calls=$archive_calls\n";
'''
    p=f.run(['perl','-e',driver,ROOT,f.c,f.home,f.root/'late-component'])
    check('budget/guard-charged-to-original-scope',p.returncode==0 and 'admission-budget-exhausted' in p.stdout and 'archive_calls=2' in p.stdout,p.stdout+p.stderr)
    check('budget/no-next-component',not (f.root/'late-component').exists())
    check('budget/no-project-effects',before==f.snapshot())

with tempfile.TemporaryDirectory(prefix='mercury-producer-notice-path-') as td:
    f=Fixture(td);foreign=f.root/'foreign';foreign.mkdir();(f.root/'.cache').symlink_to(foreign,target_is_directory=True)
    before=f.snapshot();token=f.capture()
    p=f.shell('live_input_key codex %2 "$TOKEN" keys C-m',{'MERCURY_PROJECT_ID':'old','TOKEN':token})
    check('notice/unsafe-cache-still-refuses',p.returncode==6 and not f.sent(),p.stderr)
    check('notice/unsafe-cache-not-followed',not list(foreign.iterdir()) and before==f.snapshot())

with tempfile.TemporaryDirectory(prefix='mercury-producer-notice-bounds-') as td:
    f=Fixture(td);helper=ROOT/'packaging/project-notice.pl'
    # A maximum-length context remains representable in the bounded status: the
    # key is a digest, not a second unbounded copy of the collaboration path.
    collab='/'+('a/'*1900)+'fixture';reason='mercury project format: '+('x'*5000)+'\n\x1b[31m'
    argv=['perl',helper,collab,'record',reason]
    jobs=[subprocess.Popen(list(map(str,argv)),env=f.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(4)]
    for job in jobs:job.communicate(timeout=5)
    notices=list((f.root/'.cache/mercury/project-notices').glob('*.json'))
    check('notice/concurrent-one-record',len(notices)==1 and all(j.returncode==0 for j in jobs))
    if notices:
        raw=notices[0].read_bytes();v=json.loads(raw)
        check('notice/bounded-and-literal',len(raw)<=4096 and len(v['reason'])<=500 and all(32<=ord(c)<127 for c in v['reason']))
        check('notice/format-remedy','restart Mercury' in v['reason'])
        before=(raw,notices[0].stat().st_mtime_ns);f.run(argv)
        check('notice/unchanged-record-not-rewritten',before==(notices[0].read_bytes(),notices[0].stat().st_mtime_ns))
        p=f.run(['perl',helper,collab,'show'],{'MERCURY_LAUNCH_ID':'l-next'})
        check('notice/new-launch-hides-old',p.returncode==0 and not p.stdout)
        notices[0].write_text('{broken')
        p=f.run(['perl',helper,collab,'show'])
        check('notice/damaged-diagnostic-is-not-authority',p.returncode==0 and not p.stdout and notices[0].read_text()=='{broken')

with tempfile.TemporaryDirectory(prefix='mercury-producer-notice-') as td:
    f=Fixture(td);token=f.capture();before=f.snapshot()
    p=f.shell('for i in 1 2 3 4 5; do phase_walker_tick; done',{'MERCURY_PROJECT_ID':'old'})
    periodic=list((f.root/'.cache/mercury/project-notices').glob('*.json'))
    check('notice/periodic-only-one-record',p.returncode==0 and len(periodic)==1,(p.returncode,periodic,p.stderr))
    check('notice/periodic-only-no-effects',before==f.snapshot() and not f.sent())
    body='for i in 1 2 3 4 5; do phase_walker_tick; done; live_input_key codex %2 "$TOKEN" keys C-m;'
    p=f.shell(body,{'MERCURY_PROJECT_ID':'old','TOKEN':token})
    check('notice/input-refusal-retryable',p.returncode==6,(p.returncode,p.stderr))
    check('notice/no-input-effects',not f.sent())
    check('notice/no-project-effects',before==f.snapshot())
    notices=list((f.root/'.cache/mercury/project-notices').glob('*.json'))
    check('notice/one-durable-record',len(notices)==1,notices)
    before_notice={str(n):(n.read_bytes(),n.stat().st_mtime_ns) for n in notices}
    p=f.shell(body,{'MERCURY_PROJECT_ID':'old','TOKEN':token})
    after_notice={str(n):(n.read_bytes(),n.stat().st_mtime_ns) for n in (f.root/'.cache/mercury/project-notices').glob('*.json')}
    check('notice/repeats-deduplicated',len(after_notice)==1 and before_notice==after_notice)
    p=f.run(['perl',ROOT/'packaging/project-notice.pl',f.c,'show'])
    check('notice/read-only-restart-status',p.returncode==0 and 'restart Mercury' in p.stdout and 'old' in p.stdout,p.stdout+p.stderr)
    p=f.run(['perl',ROOT/'packaging/panel-state.pl',f.c,'fixture'])
    check('notice/panel-visible','PROJECT IDENTITY/FORMAT REFUSAL' in p.stdout and 'restart Mercury' in p.stdout,p.stdout+p.stderr)
    p=f.run(['bash',ROOT/'bin/mercury-doctor'],{'MERCURY_DOCTOR_MODE':'local'})
    check('notice/doctor-visible','project.binding' in p.stdout and 'restart Mercury' in p.stdout,p.stdout+p.stderr)
    check('notice/readers-no-project-effects',before==f.snapshot())

print('project producers: '+str(passed)+' passed, '+str(failed)+' failed',flush=True)
sys.exit(1 if failed else 0)
