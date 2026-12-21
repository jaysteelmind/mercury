"""Inherited shell refusal routing; all helper instrumentation and homes are disposable.

The injected result qualifies caller return handling only. It does not implement
persistent admission denial, retained credentials or a whole-command time bound.
"""
from pathlib import Path
import fcntl,json,os,shutil,signal,subprocess,sys,tempfile,time
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
# Reuse the existing ready-project fixture without running its test matrix.
fixture=ROOT/'tests/fixtures/project-producers.py';prefix,marker,_=fixture.read_text().partition('\nvariants=');assert marker
ns={'__name__':'fixture_definitions'};exec(compile(prefix,str(fixture),'exec'),ns);Fixture=ns['Fixture']
def check(name,good,detail=None):
    global passed,failed
    if good:passed+=1
    else:failed+=1
    print(('PASS ' if good else 'FAIL ')+name+(' -- '+str(detail)[-1600:] if not good else ''),flush=True)
def run(f,args,extra=None,pass_fds=(),timeout=8):
    env=f.env|dict(MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',SHELL_REFUSAL_TRACE=str(f.root/'trace.jsonl'))|(extra or {})
    if env.get('MERCURY_TRANSACTION_FD'):
        args=['bash','-c','export MERCURY_TRANSACTION_OWNER=$$; exec "$@"','fixture-transaction',*args]
    p=subprocess.Popen(list(map(str,args)),cwd=f.app,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,pass_fds=pass_fds,start_new_session=True)
    timed_out=False
    try:out,err=p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
    return dict(rc=p.returncode,stdout=out,stderr=err,timed_out=timed_out)
def strength(path):
    result={}
    for name,flag in [('shared',fcntl.LOCK_SH),('exclusive',fcntl.LOCK_EX)]:
        with path.open('r') as f:
            try:fcntl.flock(f,flag|fcntl.LOCK_NB);result[name]=True
            except BlockingIOError:result[name]=False
    return result
def trace(f):
    path=f.root/'trace.jsonl';return [json.loads(s) for s in path.read_text().splitlines()] if path.exists() else []
def changed(a,b):return sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k))
HOOK=r'''
# Test-only hook in the disposable copy, before the real helper dispatch.
my $test_trace=$ENV{SHELL_REFUSAL_TRACE};
if($test_trace) {
    my $ordinal=0;
    if(open(my $h,'<',$test_trace)){while(my $line=<$h>){my $v=JSON::PP->new->decode($line);++$ordinal if $v->{event} eq 'enter'}close $h}
    my $event=(($ARGV[0]//'') eq '--enter')?'enter':'outer';++$ordinal if $event eq 'enter';
    open(my $h,'>>',$test_trace) or die $!;print $h JSON::PP->new->canonical->encode({event=>$event,ordinal=>$ordinal,helper=>'HELPER'})."\n";close $h;
    if($event eq 'enter' && $ordinal==($ENV{SHELL_REFUSAL_AT}//0)) {
        print STDERR "mercury: fixture inherited admission refused\n";exit($ENV{SHELL_REFUSAL_RC}//2);
    }
}
'''
def copy_app(root):
    app=root/'app'
    for directory in ('bin','packaging','templates'):shutil.copytree(ROOT/directory,app/directory)
    for name in ('README.md','STARTUP.md','PROTOCOL.md','PROTOCOL_VERSION','install.sh'):
        if (ROOT/name).is_file():shutil.copy2(ROOT/name,app/name)
    for name in ('bound-exec.pl','team-lock-exec.pl'):
        f=app/'packaging'/name;s=f.read_text();anchor="if (($ARGV[0] // '') eq '--enter') {";assert s.count(anchor)==1
        f.write_text('use JSON::PP ();\n'+s.replace(anchor,HOOK.replace('HELPER',name)+'\n'+anchor))
    return app
def setup(td,app,mode,final=False):
    f=Fixture(td,app);f.env['PERL_JSON_PP_USE_B']=mode;(f.c/'memory/facts').mkdir(parents=True)
    if final:
        shutil.rmtree(f.home);f.home=f.root/'.mercury';f.c=f.home/'projects/fixture';f.s=f.c/'state'
        f.env.update(MERCURY_HOME=str(f.home),MERCURY_COLLAB=str(f.c))
        p=run(f,['bash',app/'bin/mercury-init',f.home,'--layout','v2'],timeout=30);assert p['rc']==0,p
        p=run(f,['bash',app/'bin/mercury','add-project','--provisional','fixture'],timeout=30);assert p['rc']==0,p
        p=run(f,['perl',app/'packaging/team.pl',f.c,'fixture','begin-launch','--launch','l-one','--expect-roster-revision','0']);assert p['rc']==0,p
        (f.root/'repo').mkdir();f.env.update(MERCURY_AGENT='codex',MERCURY_SEAT='right',MERCURY_INCARNATION='1',MERCURY_FIRST_CONTACT='1')
        (f.root/'trace.jsonl').unlink(missing_ok=True)
    return f
with tempfile.TemporaryDirectory(prefix='mercury-shell-refusal-app-') as app_td:
    app=copy_app(Path(app_td))
    for mode in ('0','1'):
        for site in ('memory','plan','live-ctl','live-tick'):
            for lock_kind in ('shared','exclusive'):
                for denied in (False,True):
                    label=f'{mode}/{site}/{lock_kind}/'+('refused' if denied else 'allowed')
                    with tempfile.TemporaryDirectory(prefix='mercury-shell-refusal-case-') as td:
                        f=setup(td,app,mode);before=f.snapshot();argv={'memory':['bash',app/'bin/mercury-memory','index'],'plan':['bash',app/'bin/mercury-plan','init','new'],'live-ctl':['bash',app/'bin/mercury-live','plan-ctl','start','p'],'live-tick':['bash',app/'bin/mercury-live','plan-tick','p',*(['']*8)]}[site]
                        with (f.s/'team.lock').open('r+') as lock:
                            fcntl.flock(lock,fcntl.LOCK_SH if lock_kind=='shared' else fcntl.LOCK_EX);prior=strength(f.s/'team.lock')
                            r=run(f,argv,dict(MERCURY_TEAM_LOCK_FD=str(lock.fileno()),SHELL_REFUSAL_AT='1' if denied else '0'),pass_fds=(lock.fileno(),))
                            check(label+'/retained-lock',strength(f.s/'team.lock')==prior)
                        tr=trace(f);after=f.snapshot();check(label+'/collected',not r['timed_out'],r);check(label+'/exit',r['rc']==(2 if denied else 0),r)
                        check(label+'/no-fallback',len(tr)==1 and tr[0]['event']=='enter',tr)
                        check(label+'/released',strength(f.s/'team.lock')==dict(shared=True,exclusive=True))
                        check(label+'/no-native-input',not f.sent(),f.sent())
                        if denied:
                            check(label+'/named','fixture inherited admission refused' in r['stderr'],r)
                            check(label+'/no-effects',after==before,changed(before,after))
                        else:
                            expected={'memory':'memory/ACTIVE.md','plan':'plans/new.md','live-ctl':'state/active-plan'}.get(site)
                            check(label+'/positive-effect',expected in after if expected else after==before,changed(before,after))
                        print('OBS '+json.dumps(dict(scenario=label,rc=r['rc'],trace=tr,changed=changed(before,after),timed_out=r['timed_out'])),flush=True)
        # Both finalization sites execute under real inherited home EX then team EX.
        for ordinal,forced in ((0,2),(1,2),(2,2),(1,1)):
            denied=bool(ordinal and forced==2)
            label=f'{mode}/finalize/'+('allowed' if not ordinal else 'descriptor-unavailable' if forced==1 else 'refuse-'+str(ordinal))
            with tempfile.TemporaryDirectory(prefix='mercury-shell-refusal-final-') as td:
                f=setup(td,app,mode,True);before=f.snapshot()
                with (f.home/'.mercury-home.lock').open('r+') as home_lock,(f.s/'team.lock').open('r+') as team_lock:
                    fcntl.flock(home_lock,fcntl.LOCK_EX);fcntl.flock(team_lock,fcntl.LOCK_EX)
                    r=run(f,['bash',app/'bin/mercury','add-project','--finalize','fixture','Fixture',f.root/'repo'],dict(MERCURY_TRANSACTION_FD=str(home_lock.fileno()),MERCURY_TEAM_LOCK_FD=str(team_lock.fileno()),SHELL_REFUSAL_AT=str(ordinal),SHELL_REFUSAL_RC=str(forced)),pass_fds=(home_lock.fileno(),team_lock.fileno()))
                    check(label+'/team-ex-retained',strength(f.s/'team.lock')==dict(shared=False,exclusive=False))
                    check(label+'/home-ex-retained',strength(f.home/'.mercury-home.lock')==dict(shared=False,exclusive=False))
                tr=trace(f);after=f.snapshot();check(label+'/collected',not r['timed_out'],r);check(label+'/exit',r['rc']==(2 if denied else 0),r)
                check(label+'/no-fallback',len(tr)==(ordinal if denied else 2) and all(x['event']=='enter' for x in tr),tr)
                check(label+'/released',strength(f.s/'team.lock')==dict(shared=True,exclusive=True) and strength(f.home/'.mercury-home.lock')==dict(shared=True,exclusive=True))
                check(label+'/no-native-input',not f.sent(),f.sent())
                if denied:
                    check(label+'/named','fixture inherited admission refused' in r['stderr'],r)
                    check(label+'/no-effects',after==before,changed(before,after))
                else:
                    check(label+'/adopted','state: ready\n' in (f.c/'project.md').read_text() and (f.s/'workflow.json').exists() and not (f.s/'roster.provisional.json').exists(),r)
                print('OBS '+json.dumps(dict(scenario=label,rc=r['rc'],trace=tr,changed=changed(before,after),timed_out=r['timed_out'])),flush=True)
print(f'Result: {passed} passed, {failed} failed',flush=True)
raise SystemExit(bool(failed))
