"""Behavior tests for project admission and team/queue ownership. Disposable projects only."""
import ast,fcntl,json,os,signal,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
ns={'__name__':'fixture_definitions'};f=ROOT/'tests/fixtures/project-producers.py'
exec(compile(f.read_text().split('\nvariants=')[0],str(f),'exec'),ns);Fixture=ns['Fixture']
tree=ast.parse((ROOT/'tests/fixtures/input-observation.py').read_text())
SETUP=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SETUP' for t in n.targets))
DRIVER=r'''
use strict;use warnings;use JSON::PP ();use Fcntl qw(:DEFAULT :flock);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});
my ($out,$team,$workflow);my $headers=0;my $body_count=0;my $app=$ARGV[0];
eval {
 require "$app/packaging/input-queue-store.pl";
 my $gate=sub {
  return unless $a->{arrived};
  open(my $h,'>',$a->{arrived}) or die $!;close($h) or die $!;
  while(!-e $a->{release}) {Time::HiRes::sleep(.002)}
 };
 my $original_guard=\&MercuryProjectFormat::assert_project;my $guards=0;
 no warnings 'redefine';local *MercuryProjectFormat::assert_project=sub {
  my $v=$original_guard->(@_);$guards++;
  $gate->() if ($a->{barrier}//'') eq 'precheck' && $guards==1;
  return $v;
 };
 my $reader=\&MercuryProjectRecord::read_header;
 no warnings 'redefine';local *MercuryProjectRecord::read_header=sub {$headers++;Time::HiRes::sleep(2) if $a->{slow_header};$reader->(@_)};
 my $c=$a->{collab};my $route=$a->{route};my $seat=$a->{seat}//'left';my $id=$a->{id}//'fixture';
 my $outer={collab=>$c,id=>$id,identity=>MercuryChange::identity($c)};
 my $kind=$a->{team}//($route=~/ledger|nested/?'exclusive':'none');
 if($kind ne 'none' && $kind ne 'missing') {
  my $path=$kind eq 'foreign'?"$c/state/workflow.lock":"$c/state/team.lock";
  sysopen($team,$path,O_RDWR|O_NOFOLLOW|O_NONBLOCK) or die "fixture team open: $!";
  flock($team,($kind eq 'shared'?LOCK_SH:LOCK_EX)|LOCK_NB) or die "fixture team busy: $!"
    unless $kind eq 'unlocked';
 }
 if($kind ne 'none') {$outer->{mode}=$kind eq 'shared'?'shared':'exclusive';$outer->{lock}=$team}
 if($a->{guarded}) {$outer=MercuryChange::held_store($c,$id,{},$team,'exclusive')}
 if($a->{inherited}) {$ENV{MERCURY_TEAM_LOCK_FD}=$a->{inherited} eq 'same'?fileno($team):$a->{inherited}}
 if($a->{workflow}) {
  open($workflow,'+<',"$c/state/workflow.lock") or die $!;flock($workflow,LOCK_EX|LOCK_NB) or die $!;
  open(my $h,'>',$a->{before}) or die $!;close($h);
 }
 my $end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//.5);
 my $enter=sub {my($s)=@_;$gate->() if ($a->{barrier}//'') eq 'body';
  if($a->{tamper}) {
   $s->{deadline}+=1 if $a->{tamper} eq 'deadline';
   $s->{project_id}='other' if $a->{tamper} eq 'binding';
   MercuryInputFileStore::context($s);
  }
  return {callback=>1,project_id=>$s->{project_id},layout=>$s->{layout},exposed_team=>defined($s->{team})?JSON::PP::true:JSON::PP::false};
 };
 my $transition=\&MercuryInputQueueModel::transition;
 local *MercuryInputQueueModel::transition=sub {$gate->() if ($a->{barrier}//'') eq 'body';return $transition->(@_)};
 if($a->{outer_alarm}) {$SIG{ALRM}=sub {die "fixture inherited deadline\n"};Time::HiRes::alarm($a->{outer_alarm})}
 my $directory=\&MercuryInputFileStore::directory;my $reentered=0;
 local *MercuryInputFileStore::directory=sub {
  if($a->{opening_reentry} && !$reentered++) {
   MercuryInputFileStore::with_file('queue-right',$outer,$end,sub {1},sub {die 'recursive callback entered'});
  }
  return $directory->(@_);
 };

 if($route eq 'retained-read') {
  require "$app/packaging/input-boundary.pl";
  $out=MercuryInputBoundary::run('fixture',{project_id=>$id,collaboration=>$outer->{identity}},'left',$end,5,sub {
   my($s)=@_;$body_count++;
   return MercuryInputBoundary::locked($s,sub {MercuryInputStore::read_current($_[0]);return {status=>'observed'}});
  },undef);
 }elsif($route eq 'raw-open') {
  local $SIG{ALRM}=sub {die 'fixture alarm'};
  my $s={owned=>[],deadline=>$end,layout=>'queue-left',paths=>{record=>'input-queue-left.json',lock=>'input-queue-left.lock',stage=>'.input-queue-left.stage'}};
  MercuryInputFileStore::open_locked($s,$outer,0);$out={status=>'ok'};
 }elsif($route eq 'queue-create') {$out=MercuryInputFileStore::with_file('queue-'.$seat,$outer,$end,sub {1},$enter)}
 elsif($route eq 'ledger-create') {$out=MercuryInputStore::with_store($outer,$end,$enter)}
 elsif($route eq 'queue-read') {
  $out=MercuryInputQueueStore::with_existing_queue($outer,$seat,$end,sub {
   my $r=MercuryInputQueueStore::read_current($_[0]);return {callback=>1,revision=>$r->{value}{revision}};
  });
 }elsif($route eq 'enqueue') {
  $out=MercuryInputQueueStore::enqueue($outer,$seat,$end,$a->{queue_id},$a->{item},JSON::PP::false);
 }elsif($route eq 'ledger-publish') {
  $out=MercuryInputStore::with_existing_store($outer,$end,sub {
   my($s)=@_;my $r=MercuryInputStore::read_current($s);my $v=MercuryInputState::copy($r->{value});$v->{revision}++;
   return MercuryInputStore::publish($s,$r->{identity},$v);
  });
 }elsif($route eq 'nested-enqueue') {
  $out=MercuryInputStore::with_existing_store($outer,$end,sub {
   my($s)=@_;my $child={%$outer};
   if(($a->{child}//'') eq 'missing') {delete $child->{lock};delete $child->{mode}}
   if(($a->{child}//'') eq 'foreign') {
    open(my $other,'+<',"$c/state/workflow.lock") or die $!;flock($other,LOCK_EX|LOCK_NB) or die $!;$child->{lock}=$other;
   }
   if(($a->{child}//'') eq 'shared-label') {$child->{mode}='shared'}
   if(($a->{child}//'') eq 'duplicate') {open(my $duplicate,'+<&',$team) or die $!;$child->{lock}=$duplicate}
   my $r=MercuryInputQueueStore::enqueue($child,$seat,$end,$a->{queue_id},$a->{item},JSON::PP::false);
   die $r->{reason} unless $r->{status} eq 'ok';return $r->{result};
  });
 }elsif($route eq 'fork-nested-enqueue') {
  $out=MercuryInputStore::with_existing_store($outer,$end,sub {
   pipe(my $read,my $write) or die $!;my $pid=fork();defined($pid) or die $!;
   if(!$pid) {
    close($read);my $r=MercuryInputQueueStore::enqueue($outer,$seat,$end,$a->{queue_id},$a->{item},JSON::PP::false);
    print {$write} $j->encode($r);close($write);require POSIX;POSIX::_exit(0);
   }
   close($write);my $raw=do {local $/;<$read>};close($read);waitpid($pid,0)==$pid && $?==0 or die 'fixture child failed';
   my $r=$j->decode($raw);die $r->{reason} unless $r->{status} eq 'ok';return $r->{result};
  });
 }else {die 'unknown research route'}
 Time::HiRes::alarm(0);close($team) if $team;close($workflow) if $workflow;1;
} or $out={status=>'fixture-error',reason=>"$@"};
Time::HiRes::alarm(0);print $j->encode({result=>$out,header_reads=>$headers,body_count=>$body_count}),"\n";
'''

# These probes demonstrate trusted-caller misuse, not automatic fork cleanup.
# The parent reaps the child; an external process-group timeout bounds failures.
CALLER_DRIVER=r'''
use strict;use warnings;use JSON::PP ();use Fcntl qw(:DEFAULT :flock);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep);use POSIX ();
my $j=JSON::PP->new->canonical;my $a=$j->decode(do{local $/;<STDIN>});
require "$ARGV[0]/packaging/input-queue-store.pl";
my $c=$a->{collab};my $outer={collab=>$c,id=>'fixture',identity=>MercuryChange::identity($c)};
my ($team,$child);my $headers=0;my $reader=\&MercuryProjectRecord::read_header;
no warnings 'redefine';local *MercuryProjectRecord::read_header=sub {$headers++;$reader->(@_)};
if($a->{mode} eq 'self-ex') {
 sysopen($team,"$c/state/team.lock",O_RDWR|O_NOFOLLOW) or die $!;
 flock($team,LOCK_EX|LOCK_NB) or die $!;
}
my $end=clock_gettime(CLOCK_MONOTONIC)+.4;
my $r=MercuryInputQueueStore::with_existing_queue($outer,'left',$end,sub {
 MercuryInputQueueStore::read_current($_[0]);
 if($a->{mode} ne 'self-ex') {
  $child=fork();defined($child) or die $!;
  if(!$child) {
   close(STDIN);close(STDOUT);close(STDERR);
   if($a->{mode} eq 'exec') {
    exec $^X,'-e',q{
     use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep);use POSIX ();
     open(my $h,'>',$ARGV[0]) or POSIX::_exit(90);close($h) or POSIX::_exit(91);
     my $end=clock_gettime(CLOCK_MONOTONIC)+5;
     sleep(.002) while !-e $ARGV[1] && clock_gettime(CLOCK_MONOTONIC)<$end;
     POSIX::_exit(-e $ARGV[1]?0:92);
    },$a->{started},$a->{release} or POSIX::_exit(93);
   }
   open(my $h,'>',$a->{started}) or POSIX::_exit(90);close($h) or POSIX::_exit(91);
   my $end=clock_gettime(CLOCK_MONOTONIC)+5;
   sleep(.002) while !-e $a->{release} && clock_gettime(CLOCK_MONOTONIC)<$end;
   POSIX::_exit(-e $a->{release}?0:92);
  }
  sleep(.002) while !-e $a->{started};
 }
 return {callback=>1};
});
close($team) or die $! if defined($team);
my $out={result=>$r,header_reads=>$headers,deadline=>$end,child_pid=>$child};
if($a->{returned}) {
 open(my $h,'>',$a->{returned}) or die $!;print {$h} $j->encode($out);close($h) or die $!;
}
if(defined($child) && $child>0) {waitpid($child,0)==$child && $?==0 or die 'fixture child failed'}
print $j->encode($out),"\n";
'''

def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' '+str(detail)[-700:],flush=True)
def prepared(td,route):
    f=Fixture(td);f.env['PERL_JSON_PP_USE_B']=os.environ.get('PERL_JSON_PP_USE_B','0')
    a={'collab':str(f.c),'id':'fixture','route':route,'remaining':.3}
    if route not in ('queue-create','ledger-create','raw-open'):
        (f.c/'app').mkdir();p=f.run(['perl','-e',SETUP,ROOT],input=json.dumps({'collab':str(f.c)}));assert p.returncode==0,p.stderr
        q=json.loads((f.s/'live/input-queue-left.json').read_text());item=q['rows'][0]['item'];item['id']='2'*32
        a.update(queue_id=q['queue_id'],item=item)
    return f,a
def run(f,a):
    p=f.run(['perl','-e',DRIVER,ROOT],input=json.dumps(a));check('driver/'+a['route'],p.returncode==0,(p.stdout,p.stderr))
    return json.loads(p.stdout) if p.returncode==0 else {'result':{'status':'process-error','reason':p.stderr}}
def free(path,kind=fcntl.LOCK_EX):
    if not path.exists():return True
    with path.open('r+') as h:
        try:fcntl.flock(h,kind|fcntl.LOCK_NB);return True
        except BlockingIOError:return False

def caller_contract():
    for mode in ('fork','exec'):
        with tempfile.TemporaryDirectory(prefix='mitl-caller-') as td:
            f,a=prepared(td,'enqueue');before=f.snapshot()
            started=f.root/'child-started';returned=f.root/'boundary-returned';release=f.root/'child-release'
            a.update(mode=mode,started=str(started),returned=str(returned),release=str(release))
            proc=subprocess.Popen(['perl','-e',CALLER_DRIVER,str(ROOT)],env=f.env,cwd=ROOT,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
            label='caller/'+mode
            try:
                proc.stdin.write(json.dumps(a));proc.stdin.close();proc.stdin=None
                end=time.monotonic()+2
                while not returned.exists() and proc.poll() is None and time.monotonic()<end:time.sleep(.002)
                # A closed marker carries a complete JSON payload; tolerate the
                # short interval between creation and close without guessing.
                value=None
                while returned.exists() and value is None and time.monotonic()<end:
                    try:value=json.loads(returned.read_text())
                    except json.JSONDecodeError:time.sleep(.002)
                check(label+'/boundary-returned',value is not None)
                if value is not None:
                    check(label+'/callback-ok',value['result'].get('status')=='ok',value)
                    check(label+'/child-waiting',started.exists() and proc.poll() is None)
                    time.sleep(max(0,value['deadline']-time.monotonic()+.03))
                    check(label+'/past-storage-deadline',time.monotonic()>value['deadline'])
                    check(label+'/team-lifetime',free(f.s/'team.lock')==(mode=='exec'))
                    check(label+'/team-remains-sh',free(f.s/'team.lock',fcntl.LOCK_SH))
                    check(label+'/component-lifetime',free(f.s/'live/input-queue-left.lock')==(mode=='exec'))
                    check(label+'/no-project-effects',f.snapshot()==before)
            finally:
                release.touch()
                try:out,err=proc.communicate(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL);out,err=proc.communicate()
            check(label+'/child-reaped',proc.returncode==0,(out,err))
            check(label+'/all-released',free(f.s/'team.lock') and free(f.s/'live/input-queue-left.lock'))
            check(label+'/unchanged-after-child',f.snapshot()==before)
            check(label+'/no-native-input',not f.sent())
    with tempfile.TemporaryDirectory(prefix='mitl-caller-') as td:
        f,a=prepared(td,'enqueue');before=f.snapshot();a['mode']='self-ex';start=time.monotonic()
        p=f.run(['perl','-e',CALLER_DRIVER,ROOT],input=json.dumps(a));elapsed=time.monotonic()-start
        check('caller/self-ex/driver',p.returncode==0,(p.stdout,p.stderr))
        value=json.loads(p.stdout) if p.returncode==0 else {};r=value.get('result',{})
        check('caller/self-ex/refused',r.get('status')=='refused',r)
        check('caller/self-ex/generic-deadline','storage-deadline' in r.get('reason',''),r)
        check('caller/self-ex/precheck-only',value.get('header_reads')==1,value)
        check('caller/self-ex/bounded',.35<elapsed<1.5,elapsed)
        check('caller/self-ex/unchanged',f.snapshot()==before)
        check('caller/self-ex/released',free(f.s/'team.lock') and free(f.s/'live/input-queue-left.lock'))
        check('caller/self-ex/no-native-input',not f.sent())

if sys.argv[2:]==['--caller-contract-only']:
    caller_contract();print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))

def change(f,a,variant):
    record=f.c/'project.md';s=record.read_text()
    if variant=='stale-env':f.env['MERCURY_PROJECT_ID']='old'
    elif variant=='argument':a['id']='other'
    elif variant=='record':record.write_text(s.replace('project_id: fixture','project_id: other'))
    elif variant=='missing-id':record.write_text(s.replace('project_id: fixture\n',''))
    elif variant=='duplicate':record.write_text('project_id: fixture\n'+s)
    elif variant=='format-file':(f.s/'authority-format.json').write_text('{}')
    elif variant=='format-directory':(f.s/'authority').mkdir()
    elif variant=='format-header':record.write_text(s.replace('record: project\n','record: project\nauthority_format: 2\n'))
    elif variant=='alias':
        alias=f.root/'alias';alias.symlink_to(f.c,target_is_directory=True);a['collab']=str(alias)

for route in ('queue-create','ledger-create','queue-read','enqueue','ledger-publish'):
    for variant in ('ordinary','stale-env','argument','record','missing-id','duplicate','format-file','format-directory','format-header','alias'):
        with tempfile.TemporaryDirectory(prefix='mitl-') as td:
            f,a=prepared(td,route);change(f,a,variant);before=f.snapshot();v=run(f,a);r=v['result'];label=route+'/'+variant
            if variant=='ordinary':
                check(label+'/success',r['status']=='ok',r)
                check(label+'/headers',v.get('header_reads')==(1 if 'ledger' in route else 2),v)
                if route=='queue-create':check(label+'/private-team',r.get('result',{}).get('exposed_team') is False,r)
            else:
                check(label+'/refused',r['status']=='refused' or variant=='alias' and r['status']=='fixture-error',r)
                check(label+'/unchanged',f.snapshot()==before,r)
                check(label+'/named',any(x in r.get('reason','') for x in ('mercury project','physical directory required','invalid-collaboration')),r)
            check(label+'/released',free(f.s/'team.lock') and free(f.s/'live/input-queue-left.lock'))
            check(label+'/no-native-input',not f.sent())

for team in ('none','missing','unlocked','foreign','shared'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'enqueue');a['team']=team;before=f.snapshot();start=time.monotonic()
        if team=='none':
            with (f.s/'team.lock').open('r+') as held:
                fcntl.flock(held,fcntl.LOCK_EX);v=run(f,a)
        else:v=run(f,a)
        r=v['result'];check('team/'+team+'/pre-effect-refusal',r['status']=='refused' and before==f.snapshot(),r)
        check('team/'+team+'/bounded',time.monotonic()-start<1.2)
        check('team/'+team+'/released',free(f.s/'team.lock') and free(f.s/'live/input-queue-left.lock'))

for route in ('queue-create','queue-read','enqueue'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,route);(f.s/'team.lock').unlink();before=f.snapshot();r=run(f,a)['result']
        check('missing-team/'+route,r['status']=='refused' and before==f.snapshot(),r)
for inherited,team,good in [('same','exclusive',True),('9999','exclusive',False),('9999','none',False),('invalid','none',False)]:
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'enqueue');a.update(team=team,inherited=inherited);before=f.snapshot();v=run(f,a);r=v['result']
        check('inherited/'+inherited+'/'+team,r['status']==('ok' if good else 'refused') and (good or before==f.snapshot()),r)
        if good:check('inherited/exact-one-borrowed-header',v.get('header_reads')==1,v)

for child in ('ordinary','missing','foreign','shared-label','duplicate'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'nested-enqueue');a['child']=child;before=f.snapshot();v=run(f,a);r=v['result'];good=child=='ordinary'
        check('nested/'+child,r['status']==('ok' if good else 'refused') and (good or before==f.snapshot()),r)
        if good:check('nested/one-header-per-borrowed-boundary',v.get('header_reads')==2,v)
        check('nested/'+child+'/released',free(f.s/'team.lock') and free(f.s/'live/input-state.lock') and free(f.s/'live/input-queue-left.lock'))
for variant in ('stale-env','format-file'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'enqueue');change(f,a,variant);before=f.snapshot()
        with (f.s/'team.lock').open('r+') as held:
            fcntl.flock(held,fcntl.LOCK_EX);r=run(f,a)['result']
        check('precheck-before-team-wait/'+variant,r['status']=='refused' and 'mercury project' in r.get('reason','') and before==f.snapshot(),r)
for route in ('fork-nested-enqueue','raw-open'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,route);before=f.snapshot();r=run(f,a)['result']
        check('entry/'+route,r['status'] in ('refused','fixture-error') and before==f.snapshot(),r)
        check('entry/'+route+'/named',any(x in r.get('reason','') for x in ('foreign','opening')),r)

for outer_alarm in (None,.08):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'queue-create');a.update(slow_header=True,remaining=.15)
        if outer_alarm:a['outer_alarm']=outer_alarm
        before=f.snapshot();start=time.monotonic();r=run(f,a)['result'];elapsed=time.monotonic()-start
        check('slow-header/'+str(outer_alarm),r['status'] in ('refused','fixture-error') and before==f.snapshot() and elapsed<.65,(r,elapsed))

for tamper in ('deadline','binding'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'queue-create');a['tamper']=tamper;r=run(f,a)['result']
        check('immutable/'+tamper,r['status']=='refused' and not (f.s/'live/input-queue-left.json').exists(),r)
with tempfile.TemporaryDirectory(prefix='mitl-') as td:
    f,a=prepared(td,'queue-create');a['opening_reentry']=True;before=f.snapshot();r=run(f,a)['result']
    check('opening/swallowed-recursion-poisons-parent',r['status']=='refused' and before==f.snapshot(),r)
for variant in ('ordinary','record','stale-env','format-file','inherited'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'retained-read');change(f,a,variant)
        if variant=='inherited':a['inherited']='9999'
        before=f.snapshot();v=run(f,a);r=v['result'];good=variant=='ordinary'
        check('retained/'+variant,r['status']==('observed' if good else 'refused') and before==f.snapshot(),r)
        check('retained/'+variant+'/pre-body',v.get('body_count')==(1 if good else 0),v)
        if good:check('retained/complete-header-count',v.get('header_reads')==3,v)
for kind in ('symlink','hardlink','fifo','directory'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'enqueue');team=f.s/'team.lock';team.unlink();target=f.root/'target';target.touch()
        if kind=='symlink':team.symlink_to(target)
        elif kind=='hardlink':os.link(target,team)
        elif kind=='fifo':os.mkfifo(team,0o600)
        else:team.mkdir()
        before=f.snapshot();r=run(f,a)['result']
        check('unsafe-team/'+kind,r['status']=='refused' and before==f.snapshot(),r)

def start(f,a):
    p=subprocess.Popen(['perl','-e',DRIVER,str(ROOT)],env=f.env,cwd=ROOT,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    p.stdin.write(json.dumps(a));p.stdin.close();p.stdin=None;return p
def arrived(path,proc):
    end=time.monotonic()+1
    while not path.exists() and proc.poll() is None and time.monotonic()<end:time.sleep(.002)
    return path.exists()
def finish(proc):
    try:out,err=proc.communicate(timeout=3)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid,signal.SIGKILL);out,err=proc.communicate();raise AssertionError(('probe timeout',out,err))
    check('barrier/driver',proc.returncode==0,(out,err));return json.loads(out)['result'] if proc.returncode==0 else {}

for route in ('enqueue','nested-enqueue'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,route);mark=f.root/'arrived';release=f.root/'release';a.update(barrier='body',arrived=str(mark),release=str(release),remaining=1)
        proc=start(f,a);ready=arrived(mark,proc);check('exclusion/'+route+'/arrived',ready)
        check('exclusion/'+route+'/team-ex-blocked',not free(f.s/'team.lock'))
        check('exclusion/'+route+'/team-strength',free(f.s/'team.lock',fcntl.LOCK_SH)==(route=='enqueue'))
        check('exclusion/'+route+'/queue-held',not free(f.s/'live/input-queue-left.lock'))
        release.touch();r=finish(proc);check('exclusion/'+route+'/published',r.get('status')=='ok',r)
        check('exclusion/'+route+'/released',free(f.s/'team.lock') and free(f.s/'live/input-queue-left.lock'))
for variant in ('record','format-file'):
    with tempfile.TemporaryDirectory(prefix='mitl-') as td:
        f,a=prepared(td,'enqueue');mark=f.root/'arrived';release=f.root/'release';a.update(barrier='precheck',arrived=str(mark),release=str(release),remaining=1)
        proc=start(f,a);ready=arrived(mark,proc);check('locked-recheck/'+variant+'/arrived',ready)
        if ready:
            with (f.s/'team.lock').open('r+') as held:
                fcntl.flock(held,fcntl.LOCK_EX);change(f,a,variant);before=f.snapshot();release.touch()
            r=finish(proc);check('locked-recheck/'+variant+'/refused',r.get('status')=='refused' and before==f.snapshot(),r)
        else:release.touch();finish(proc)

with tempfile.TemporaryDirectory(prefix='mitl-') as td:
    f,a=prepared(td,'enqueue');mark=f.root/'arrived';release=f.root/'release';a.update(barrier='body',arrived=str(mark),release=str(release),remaining=1)
    proc=start(f,a);ready=arrived(mark,proc);check('replaced-team/arrived',ready)
    if ready:
        (f.s/'team.lock').rename(f.root/'old-team.lock');(f.s/'team.lock').touch(mode=0o600);before=f.snapshot();release.touch();r=finish(proc)
        check('replaced-team/prepublication-refusal',r.get('status')=='refused' and before==f.snapshot(),r)
        check('replaced-team/old-and-new-released',free(f.s/'team.lock') and free(f.root/'old-team.lock'))
    else:release.touch();finish(proc)

# Deliberately violates the documented owned-caller precondition. The storage
# registry cannot detect arbitrary workflow/plan locks: prove the cycle is bounded
# and publishes nothing; the lexical caller audit must continue to exclude it.
with tempfile.TemporaryDirectory(prefix='mitl-') as td:
    f,a=prepared(td,'enqueue');mark=f.root/'before';a.update(workflow=True,before=str(mark),remaining=.2);before=f.snapshot()
    with (f.s/'team.lock').open('r+') as held:
        fcntl.flock(held,fcntl.LOCK_EX);proc=start(f,a);ready=arrived(mark,proc)
        check('workflow-cycle/reached',ready);check('workflow-cycle/workflow-blocked',not free(f.s/'workflow.lock'))
        r=finish(proc);check('workflow-cycle/pre-effect-refusal',r.get('status')=='refused' and before==f.snapshot(),r)
    check('workflow-cycle/releases',free(f.s/'workflow.lock') and free(f.s/'team.lock'))
caller_contract()
print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
