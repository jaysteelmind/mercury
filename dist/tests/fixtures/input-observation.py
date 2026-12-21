"""Read-only status must not wait for writers or turn observations into receipts."""
import copy, fcntl, hashlib, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve(); passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Cwd qw(getcwd);use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-observation.pl";
 my $b={collab=>$a->{collab},id=>'fixture',identity=>MercuryChange::identity($a->{collab}),
   app=>MercuryChange::identity("$a->{collab}/app"),launch_id=>$a->{launch}//'l-fixture'};
 if($a->{forbid_writes}) {
  no warnings 'redefine';
  *MercuryInputFileStore::with_file=sub {die 'writer boundary invoked'};
  *MercuryInputFileStore::sync_handle=sub {die 'fsync invoked'};
  *MercuryInputFileStore::exclusive=sub {die 'lock probe invoked'};
 }
 if($a->{outer_alarm}) { $SIG{ALRM}=sub {die 'outer-observation-deadline'};alarm($a->{outer_alarm}) }
 my $cwd=getcwd();
 $out=MercuryInputObservation::observe($b,clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//1),$a->{clock});
 $out->{fixture_cwd_restored}=getcwd() eq $cwd?JSON::PP::true:JSON::PP::false;
 1;
} or $out={status=>'fixture-error',reason=>"$@"};
print $j->encode($out);
'''
SETUP=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock);use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);
require "$ARGV[0]/packaging/input-queue-bridge.pl";
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $c=$a->{collab};
open(my $team,'+<',"$c/state/team.lock") or die $!;flock($team,LOCK_EX) or die $!;
my $outer={collab=>$c,id=>'fixture',identity=>MercuryChange::identity($c),mode=>'exclusive',lock=>$team};
my $end=clock_gettime(CLOCK_MONOTONIC)+3;
my $r=MercuryInputStore::with_store($outer,$end,sub {
 my($s)=@_;my %scopes;
 for my $name(qw(left right)) {$scopes{$name}={project_id=>'fixture',launch_id=>'l-fixture',seat=>$name,
  socket=>{path=>"$c/fixture.sock",device=>1,inode=>2},server=>{pid=>100,start=>'server'},session=>'$1',created=>123,window=>'@1',
  pane=>$name eq 'left'?'%1':'%2',process=>{pid=>$name eq 'left'?101:102,start=>'provider-'.$name}}}
 my $v=MercuryInputState::initialize({project_id=>'fixture',collaboration=>$outer->{identity},app=>MercuryChange::identity("$c/app")},\%scopes,'boot-fixture');
 MercuryInputStore::initialize($s,$v);
 for my $name(qw(left right)) {
  my $v=MercuryInputQueueStore::bootstrap($s,$outer,$name,$end,$name eq 'left'?'a'x32:'b'x32);die $v->{reason} unless $v->{status} eq 'ok';
 }
 return 1;
});die $r->{reason} unless $r->{status} eq 'ok';
my $i={id=>'1'x32,launch_id=>'l-fixture',token=>'token',tuple=>{participant=>'codex',kind=>'codex',incarnation=>1},dispatch=>{fingerprint=>'d'x64,cap=>'workflow:old',transport=>'peer'},prompt=>'queued instruction'};
$r=MercuryInputQueueStore::enqueue($outer,'left',$end,'a'x32,$i,JSON::PP::true);die $r->{reason} unless $r->{status} eq 'ok';
if($a->{active}) {
 my $v=MercuryInputState::decode(do{open my $f,'<',"$c/state/live/input-state.json" or die $!;local $/;<$f>});
 my $origin={kind=>'delivery',nonce=>'c'x32,token=>$i->{token},tuple=>$i->{tuple},dispatch=>$i->{dispatch},payload=>$i->{prompt},budget=>{clock_id=>'boot-fixture',started=>100,deadline=>110},limits=>{text=>2,submit=>3},inbox=>undef,row_id=>$i->{id}};
 $r=MercuryInputQueueBridge::start_queued($outer,'left',$end,{row_id=>$i->{id},row_sha256=>MercuryInputState::digest($i),predecessor=>MercuryInputState::handle($v,'left'),origin=>$origin,worker=>{pid=>201,start=>'worker'},clock=>{id=>'boot-fixture',now=>100}});die $r->{reason} unless $r->{status} eq 'ok';
}
for my $event(@{$a->{events}//[]}) {
 $r=MercuryInputStore::with_store($outer,$end,sub {my($s)=@_;my $l=MercuryInputStore::stabilize($s);return MercuryInputStore::apply_event($s,'left',MercuryInputState::handle($l->{value},'left'),$event)});die $r->{reason} unless $r->{status} eq 'ok';
}
'''

def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-600:],flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-input-observation-') as td:
 home=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 def fresh(name,ready=False,active=False,events=None):
  c=home/name/'fixture';c.mkdir(parents=True);(c/'app').mkdir()
  if ready:
   (c/'state').mkdir();(c/'state/team.lock').touch(mode=0o600)
   r=subprocess.run(['perl','-e',SETUP,str(ROOT)],input=json.dumps(dict(collab=str(c),active=active,events=events or [])),text=True,capture_output=True,env=env,timeout=6)
   assert r.returncode==0,r.stderr
  return c
 def run(c,root=ROOT,**kw):
  r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(collab=str(c),**kw)),text=True,capture_output=True,env=env,timeout=4)
  return json.loads(r.stdout) if r.returncode==0 else dict(status='process-error',reason=r.stderr,code=r.returncode)
 def snapshot(c):
  return {str(p.relative_to(c)):(p.lstat().st_mode,p.lstat().st_ino,os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None) for p in c.rglob('*')}
 def record(c,name='input-state.json'):return c/'state/live'/name
 def write(p,v):p.write_text(json.dumps(v,separators=(',',':')))
 def patch(name,marker,code):
  root=home/('patched-'+name);shutil.copytree(ROOT/'packaging',root/'packaging');p=root/'packaging/input-observation.pl';s=p.read_text();assert s.count(marker)==1;s=s.replace(marker,marker+'\n'+code);p.write_text(s);return root

 c=fresh('missing');before=snapshot(c);r=run(c)
 check('read-only-module-loads',r.get('status')!='fixture-error',r)
 if r.get('status')=='fixture-error':print(f'{passed} passed; {failed} failed');sys.exit(1)
 check('missing-state-never-creates-layout',r.get('reason')=='input-runtime-uninitialized' and snapshot(c)==before,r)
 check('missing-state-has-relaunch-message','full Mercury relaunch' in r.get('message',''),r)
 c=fresh('ready',ready=True);before=snapshot(c);r=run(c,forbid_writes=True)
 check('ready-observation-without-writer-lock-or-sync',r.get('status')=='observed' and r.get('initialization_complete') is True and snapshot(c)==before,r)
 check('explicitly-not-a-durable-receipt',r.get('observation_only') is True and r.get('durable') is False and 'ledger' not in r and 'queue' not in r,r)
 check('idle-queue-count-is-json-number',type(r.get('seats',{}).get('left',{}).get('queued')) is int and r['seats']['left']['queued']==1,r)
 locks=[]
 for p in [c/'state/team.lock']+list((c/'state/live').glob('*.lock')):
  h=p.open('rb');fcntl.flock(h,fcntl.LOCK_EX|fcntl.LOCK_NB);locks.append(h)
 started=time.monotonic();r=run(c,forbid_writes=True)
 check('held-team-input-and-queue-locks-do-not-block-status',r.get('status')=='observed' and time.monotonic()-started<.8 and snapshot(c)==before,r)
 for h in locks:h.close()
 c=fresh('capacity',ready=True);template=json.loads(record(c,'input-queue-left.json').read_text())['rows'][0]
 for seat in ['left','right']:
  path=record(c,'input-queue-'+seat+'.json');v=json.loads(path.read_text());v['rows']=[]
  for i in range(64):
   row=copy.deepcopy(template);row['item']['id']=f'{i+1:032x}';row['item']['prompt']='x'*6000;v['rows'].append(row)
  v['revision']+=64;write(path,v)
 before=snapshot(c);started=time.monotonic();r=run(c,forbid_writes=True)
 check('full-independent-queues-remain-observable',r.get('status')=='observed' and all(r.get('seats',{}).get(seat,{}).get('queued')==64 for seat in ['left','right']) and snapshot(c)==before,r)
 check('full-queue-observation-remains-bounded',time.monotonic()-started<1.5,r)
 c=fresh('active',ready=True,active=True);r=run(c,clock=dict(id='boot-fixture',now=125))
 s=r.get('seats',{}).get('left',{})
 check('active-row-and-age-observed',s.get('row_id')=='1'*32 and s.get('age_seconds')==25 and s.get('in_flight')==1 and s.get('queued')==0,r)
 check('age-preserves-numeric-type',type(s.get('age_seconds')) in [int,float],r)
 for label,clock in [('unknown',None),('foreign',dict(id='other',now=125)),('backwards',dict(id='boot-fixture',now=90))]:
  r=run(c,clock=clock);check('age-unavailable-'+label,r.get('seats',{}).get('left',{}).get('age_seconds') is None,r)
 events=[dict(type='reserve',nonce='e'*32,buffer_nonce='f'*32,clock=dict(id='boot-fixture',now=101)),dict(type='issue',clock=dict(id='boot-fixture',now=101))]
 c=fresh('issued',ready=True,active=True,events=events);r=run(c)
 check('issued-input-is-visible-as-unknown',r.get('seats',{}).get('left',{}).get('reason')=='input-outcome-unknown',r)
 events += [dict(type='observe',raw='1:revoked-completed:'+'e'*32),dict(type='retire'),dict(type='retired',raw='1:idle:-'),dict(type='expire',clock=dict(id='boot-fixture',now=110))]
 c=fresh('partial-draft',ready=True,active=True,events=events);r=run(c);s=r.get('seats',{}).get('left',{})
 check('fenced-partial-shows-manual-resolution',s.get('reason')=='input-partial-draft' and 'Submit it if intended' in s.get('message',''),r)
 for field,value,reason in [('launch','l-other','input-runtime-launch-mismatch')]:
  r=run(c,**{field:value});check(reason,reason in json.dumps(r),r)
 c=fresh('lost-queue',ready=True);record(c,'input-queue-left.json').unlink();before=snapshot(c);r=run(c)
 check('lost-initialized-queue-observable-without-recreation','initialized-queue-missing' in json.dumps(r) and snapshot(c)==before,r)
 c=fresh('lost-ledger',ready=True);record(c).unlink();before=snapshot(c);r=run(c)
 check('lost-ledger-is-not-fresh-runtime',r.get('reason')=='input-state-reconciliation-required' and snapshot(c)==before,r)

 for kind in ['symlink','hardlink','mode','fifo','oversize','duplicate','partial','wrong-project','wrong-seat']:
  c=fresh('unsafe-'+kind,ready=True);p=record(c,'input-queue-left.json')
  if kind=='symlink':target=c/'record';p.rename(target);p.symlink_to(target)
  elif kind=='hardlink':os.link(p,c/'other-link')
  elif kind=='mode':p.chmod(0o644)
  elif kind=='fifo':p.unlink();os.mkfifo(p,0o600)
  elif kind=='oversize':p.write_bytes(b' '*(524288+1))
  elif kind=='duplicate':p.write_text('{"schema":1,'+p.read_text()[1:])
  elif kind=='partial':p.write_text('{')
  else:
   v=json.loads(p.read_text());v['project_id' if kind=='wrong-project' else 'seat']='other' if kind=='wrong-project' else 'right';write(p,v)
  r=run(c);check('unsafe-record-unavailable-'+kind,r.get('status')=='unavailable' and r.get('reason')=='input-observation-unavailable',r)
 c=fresh('linked-live',ready=True);(c/'state/live').rename(c/'moved');(c/'state/live').symlink_to(c/'moved');r=run(c)
 check('linked-parent-refused',r.get('status')=='unavailable',r)
 c=fresh('expired',ready=True);before=snapshot(c);r=run(c,remaining=-1)
 check('expired-observation-never-writes',r.get('status')=='unavailable' and 'deadline' in r.get('detail','') and snapshot(c)==before,r)

 c=fresh('race',ready=True)
 mut=patch('race','# INPUT_OBSERVATION_FIRST_PASS',"MercuryInputFileStore::at($s->{live},sub {rename('input-queue-left.json','moved-queue') or die $!});")
 r=run(c,root=mut);check('changed-record-between-passes-refused',r.get('status')=='unavailable' and 'changed' in r.get('detail',''),r)
 c=fresh('slow',ready=True);before=snapshot(c)
 mut=patch('slow','# INPUT_OBSERVATION_FIRST_PASS',"Time::HiRes::sleep(2);")
 started=time.monotonic();r=run(c,root=mut,remaining=.08)
 check('one-deadline-interrupts-slow-observation',r.get('status')=='unavailable' and time.monotonic()-started<.7 and snapshot(c)==before and r.get('fixture_cwd_restored') is True,r)
 started=time.monotonic();r=run(c,root=mut,remaining=2,outer_alarm=.06)
 check('inherited-shorter-alarm-not-extended',time.monotonic()-started<.7 and r.get('status')!='observed',r)

 c=fresh('cli',ready=True)
 r=subprocess.run(['perl',str(ROOT/'packaging/input-observation.pl'),str(c),'fixture',str(c/'app'),'l-fixture'],env=env,text=True,capture_output=True,timeout=3)
 check('internal-cli-returns-observation-json',r.returncode==0 and json.loads(r.stdout).get('observation_only') is True,r.stderr)
 r=subprocess.run(['perl','packaging/input-observation.pl',str(c),'fixture',str(c/'app'),'l-fixture'],cwd=ROOT,env=env,text=True,capture_output=True,timeout=3)
 check('relative-cli-returns-observation-json',r.returncode==0 and json.loads(r.stdout).get('observation_only') is True,r.stderr)
 mut=patch('slow-binding','# INPUT_OBSERVATION_PATH_BINDING','Time::HiRes::sleep(2);')
 started=time.monotonic();r=subprocess.run(['perl',str(mut/'packaging/input-observation.pl'),str(c),'fixture',str(c/'app'),'l-fixture'],env=env,text=True,capture_output=True,timeout=3)
 check('cli-binding-inspection-is-inside-deadline',r.returncode==0 and json.loads(r.stdout).get('status')=='unavailable' and time.monotonic()-started<1.5,r.stderr)
 live=(ROOT/'bin/mercury-live').read_text();script=home/'live-functions.sh';script.write_text(live.split('case "${1:-run}"')[0])
 tools=home/'tools';tools.mkdir();(tools/'tmux').write_text('#!/bin/sh\nexit 1\n');(tools/'tmux').chmod(0o700)
 (tools/'perl').write_text('#!/bin/sh\ncase "$1" in */input-observation.pl) : > "$HOME/observer-called" ;; esac\nexec /usr/bin/perl "$@"\n');(tools/'perl').chmod(0o700)
 for label,ready in [('legacy-no-ledger',False),('ledger-without-worker-activation',True)]:
  c=fresh('status-'+label,ready=ready);(c/'state/live').mkdir(parents=True,exist_ok=True);marker=home/'observer-called';marker.unlink(missing_ok=True)
  (c/'HANDOFF.md').write_text('protocol_version: 1\nstatus: none\n');(c/'log').mkdir()
  for name in ['codex','claude-code']:(c/'log'/('handoff.'+name+'.md')).touch()
  r=subprocess.run(['bash','-c','. "$1"; LIVE_SELF_DIR="$2"; export PATH="$3:/usr/bin:/bin"; status','fixture',str(script),str(ROOT/'bin'),str(tools)],env={**env,'MERCURY_COLLAB':str(c),'MERCURY_HOME':str(c),'MERCURY_PROJECT_ID':'fixture','MERCURY_LAUNCH_ID':'l-fixture','MERCURY_AUTO_INPUT':'1','MERCURY_FORENSICS':'0','MERCURY_AUDIT':'0'},text=True,capture_output=True,timeout=6)
  check('status-defers-protocol-field-'+label,r.returncode==0 and 'auto_input=1\n' in r.stdout and 'input_observation=' not in r.stdout and 'full Mercury relaunch' not in r.stdout and not marker.exists(),(r.returncode,r.stdout,r.stderr))
 print(f'{passed} passed; {failed} failed')
 sys.exit(bool(failed))
