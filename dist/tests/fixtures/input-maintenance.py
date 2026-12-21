"""Retained bookkeeping with real locks, actual owner proofs and private inert tmux."""
import copy, fcntl, hashlib, json, os, shlex, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
sys.dont_write_bytecode=True
from input_authority import authority_fixture
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
PROBE=r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);
require "$ARGV[0]/packaging/input-server-image.pl";my $j=JSON::PP->new->canonical;my $a=$j->decode(do{local $/;<STDIN>});
my $r=MercuryInputProcess::sample($a->{pid},clock_gettime(CLOCK_MONOTONIC)+1);
$r=MercuryInputServerImage::capture($r->{process},clock_gettime(CLOCK_MONOTONIC)+1) if $a->{image};print $j->encode($r);
'''
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock);use POSIX ();
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-maintenance.pl";require "$ARGV[0]/packaging/input-execution.pl";
 my $app=$ARGV[0];my $c=$a->{collab};my $now=sub {clock_gettime(CLOCK_MONOTONIC)};
 my $self=MercuryInputProcess::sample_self($now->()+1);die $j->encode($self) unless $self->{status} eq 'observed';
 my $binding={project_id=>'fixture',collaboration=>MercuryChange::identity($c)};
 my $open=sub {MercuryChange::open_store($c,'fixture',{},'exclusive')};
 my $unwrap=sub {my($r)=@_;die $j->encode($r) unless $r->{status} eq 'ok';return $r->{result}};
 my $read=sub {open(my $f,'<',"$c/state/live/input-state.json") or die $!;my $v=$j->decode(do{local $/;<$f>});close($f);return $v};
 my $edit=sub {
  my($code)=@_;my $o=$open->();my $r=MercuryInputStore::with_existing_store($o,$now->()+2,sub {
   my($s)=@_;my $l=MercuryInputStore::read_current($s);return MercuryInputStore::publish($s,$l->{identity},$code->($l->{value}));
  });close($o->{lock});return $unwrap->($r);
 };
 my $stage=$a->{stage}//'reserved';my $kind=$a->{kind}//'direct';my $case=$a->{case}//'good';
 if(($a->{op}//'cycle') ne 'maintain') {
  my $o=$open->();my $l=$unwrap->(MercuryInputStore::with_store($o,$now->()+3,sub {
   my($s)=@_;my $v=MercuryInputState::initialize({%$binding,app=>MercuryChange::identity($app)},$a->{scopes},$self->{clock}{id});
   MercuryInputStore::initialize($s,$v);
   for my $seat(qw(left right)) {$unwrap->(MercuryInputQueueStore::bootstrap($s,$o,$seat,$now->()+2,$seat eq 'left'?'a'x32:'b'x32))}
   return MercuryInputStore::stabilize($s);
  }));
  my $t=int($now->())-($a->{expired}?20:0);my $clock={id=>$self->{clock}{id},now=>$t};
  my $origin={kind=>'delivery',nonce=>'c'x32,token=>'original-token',tuple=>{participant=>'codex',kind=>'codex',incarnation=>1},
   dispatch=>{fingerprint=>'d'x64,cap=>'workflow:fixture',transport=>'handoff'},payload=>'retained instruction',
   budget=>{clock_id=>$clock->{id},started=>$t,deadline=>$t+10},limits=>{text=>2,submit=>3},inbox=>undef,row_id=>$kind eq 'queued'?'e'x32:undef};
  if($case eq 'execute-fault') {
   my $b={schema=>1,project_id=>'fixture',collaboration=>$binding->{collaboration},mode=>'strict',launch=>'l-fixture',seat=>'right',%{$origin->{tuple}}};
   my $d=$a->{dispatch};my $in='state/inbox/codex/unique.md';mkdir("$c/state/inbox",0700) or die $!;mkdir("$c/state/inbox/codex",0700) or die $!;
   my $bytes=MercuryInputRequestModel::inbox_bytes($d,$b);open(my $f,'>:raw',"$c/$in") or die $!;print $f $bytes;close($f);chmod(0600,"$c/$in") or die $!;
   $origin->{token}=MercuryDelivery::encode_token($b);$origin->{dispatch}=$d;$origin->{payload}=MercuryInputRequestModel::wake_payload($b,$in);$origin->{inbox}={path=>$in,sha256=>Digest::SHA::sha256_hex($bytes)};
  }
  my $item={id=>'e'x32,launch_id=>'l-fixture',token=>$origin->{token},tuple=>$origin->{tuple},dispatch=>$origin->{dispatch},prompt=>$origin->{payload}};
  if($kind eq 'goal') {delete @$origin{qw(inbox row_id)};$origin->{kind}='goal-resume';$origin->{payload}='/goal resume';
   $origin->{policy}={enabled=>JSON::PP::true,cooldown=>30,screen_sha256=>'f'x64}}
  if($kind eq 'queued' || $kind eq 'goal' || $a->{arrival}) {$unwrap->(MercuryInputQueueStore::enqueue($o,'right',$now->()+2,'b'x32,$item,JSON::PP::false))}
  my $owner=$a->{owner}//$self->{process};
  if($stage ne 'idle') {
   my $request={predecessor=>MercuryInputState::handle($l->{value},'right'),origin=>$origin,worker=>$owner,clock=>$clock};
   if($kind eq 'queued') {$request->{row_id}=$item->{id};$request->{row_sha256}=MercuryInputState::digest($item);
    if($stage eq 'claim' || $stage eq 'awaiting') {
     my $name=$stage eq 'claim'?'MercuryInputQueueBridge::ledger_event':'MercuryInputQueueBridge::associate';
     no strict 'refs';no warnings 'redefine';my $real=\&{$name};local *{$name}=sub {die 'fixture lost start reply'};
     my $r=MercuryInputQueueBridge::start_queued($o,'right',$now->()+2,$request);die 'expected partial start' unless $r->{status} eq 'uncertain';
    }else {$unwrap->(MercuryInputQueueBridge::start_queued($o,'right',$now->()+2,$request))}
   }else {$unwrap->(MercuryInputQueueBridge::start_direct($o,'right',$now->()+2,$request))}
  }
  close($o->{lock});
  if($stage !~ /\A(?:idle|claim|awaiting)\z/) {$edit->(sub {
   my($v)=@_;my $event=sub {$v=MercuryInputState::transition($v,'right',MercuryInputState::handle($v,'right'),$_[0])};
   if($stage !~ /\A(?:started|terminal|retired)\z/) {
    $event->({type=>'reserve',nonce=>'1'x32,buffer_nonce=>'2'x32,clock=>$clock});
    $event->({type=>'issue',clock=>$clock}) if $stage ne 'reserved';
    $event->({type=>'observe',raw=>'1:revoked-'.($stage eq 'unknown'?'admitted':'completed').':'.('1'x32)}) if $stage=~/\A(?:unknown|fenced|retiring|settled)\z/;
    $event->({type=>'retire'}) if $stage=~/\A(?:retiring|settled)\z/;
    $event->({type=>'retired',raw=>'1:idle:-'}) if $stage eq 'settled';
   }
   $event->({type=>'expire',clock=>{id=>$clock->{id},now=>$t+10}}) if $stage eq 'terminal';
   if($stage eq 'retired') {
    my $s=$v->{seats}{right};$event->({type=>'retire-runtime',clock=>$clock,proof=>{owner=>'launcher-boot',stage=>'before-begin-launch',
     scope_sha256=>MercuryInputState::digest($s->{scope}),target_state=>'gone',process=>{state=>'absent',identity=>$s->{scope}{process}},
     worker=>{state=>'absent',identity=>$owner,generation=>1},evidence_sha256=>'f'x64}});
   }
   return $v;
  })}
  if($a->{history}) {$edit->(sub {
   my($v)=@_;for my $n(1..$a->{history}) {
    my $other=MercuryInputState::copy($origin);$other->{row_id}=undef;$other->{nonce}=($n==1?'a':'b')x32;
    my $event=sub {$v=MercuryInputState::transition($v,'right',MercuryInputState::handle($v,'right'),$_[0])};
    $event->({type=>'start',origin=>$other,worker=>$self->{process},clock=>$clock});
    $event->({type=>'expire',clock=>{id=>$clock->{id},now=>$t+10}});$event->({type=>'complete'});
   }return $v;
  })}
 }
 if(($a->{op}//'') eq 'init') {print $j->encode({value=>$read->()});exit 0}
 my ($execution,$poison,$nested);
 if($case=~/\Aexecute-/) {
  my $o=$open->();my $boundary=MercuryInputStore::with_existing_store($o,$now->()+3,sub {
   my($ctx)=@_;my $v=$read->();my $h=MercuryInputState::handle($v,'right');$h->{revision}-- if $case eq 'execute-refused';
   $execution=MercuryInputExecution::execute_reserved($ctx,'right',$h,$a->{pin});
   $nested=MercuryInputMaintenance::maintain_once($binding,'right',MercuryInputState::handle($read->(),'right'),$a->{pin},$now->()+2);
   eval {MercuryInputStore::apply_event($ctx,'right',MercuryInputState::handle($read->(),'right'),{type=>'withdraw'});1} or $poison="$@";
   return 1;
  });close($o->{lock});
 }
 if($case eq 'foreign-clock' || $case eq 'backward-clock') {$edit->(sub {
  my($v)=@_;my $s=$v->{seats}{right};my $b=$s->{active}{origin}{budget};
  if($case eq 'foreign-clock') {$s->{clock_id}='foreign-clock';$b->{clock_id}='foreign-clock'}else {$b->{started}+=50;$b->{deadline}+=50}
  $s->{active}{origin_digest}=MercuryInputState::digest($s->{active}{origin});return $v;
 })}
 if($case eq 'arrival') {
  my $original=\&MercuryInputQueueBridge::boundary;no warnings 'redefine';
  *MercuryInputQueueBridge::boundary=sub {
   my($o)=@_;MercuryInputFileStore::assert_unlocked();
   my $item={id=>'f'x32,launch_id=>'l-fixture',token=>'new-token',tuple=>{participant=>'codex',kind=>'codex',incarnation=>1},
    dispatch=>{fingerprint=>'f'x64,cap=>'workflow:priority',transport=>'handoff'},prompt=>'new priority arrival'};
   $unwrap->(MercuryInputQueueStore::enqueue($o,'right',$now->()+1,'b'x32,$item,JSON::PP::true));return $original->(@_);
  };
 }
 my $before=$read->();my $handle=MercuryInputState::handle($before,'right');$handle->{revision}-- if $case eq 'stale';
 if($a->{missing}) {my $p=$a->{missing} eq 'live'?"$c/state/live":"$c/state/".$a->{missing};rename($p,"$c/removed") or die $!}
 my (@commands,@free);my $real=\&MercuryInput::run_client;
 {no warnings 'redefine';*MercuryInput::run_client=sub {
  my($r)=@_;push @commands,$r->{argv};my $pid=fork();defined($pid) or die $!;
  if(!$pid) {my $ok=eval {for my $f('team.lock','live/input-state.lock','live/input-queue-left.lock','live/input-queue-right.lock') {
   next unless -e "$c/state/$f";sysopen(my $h,"$c/state/$f",O_RDWR) or die $!;flock($h,LOCK_EX|LOCK_NB) or die 'ordered lock during native';close($h);
  }1};POSIX::_exit($ok?0:1)}
  waitpid($pid,0);push @free,$?==0?JSON::PP::true:JSON::PP::false;
  sleep($a->{client_delay}) if $a->{client_delay};return $real->($r);
 }}
 my @fds=glob('/proc/'.$$.'/fd/*');my $cwd=Cwd::getcwd();my $fired=0;my $holder;
 if($a->{lock_delay}) {pipe(my $rd,my $wr) or die $!;$holder=fork();defined($holder) or die $!;
  if(!$holder) {close($rd);my $o=$open->();print $wr 'R';close($wr);sleep($a->{lock_delay});close($o->{lock});POSIX::_exit(0)}
  close($wr);sysread($rd,my $r,1);close($rd);
 }
 local $SIG{ALRM}=($a->{handler}//'') eq 'default'?'DEFAULT':($a->{handler}//'') eq 'ignore'?'IGNORE':sub {$fired++;die 'fixture outer alarm'};
 local $ENV{MERCURY_AGENT}='codex' if $case eq 'bound';
 alarm($a->{outer}) if $a->{outer};my $began=$now->();my ($r,$error);
 eval {$r=MercuryInputMaintenance::maintain_once($binding,'right',$handle,$a->{pin},$began+($a->{remaining}//3));1} or $error="$@";
 my $left=alarm(0);waitpid($holder,0) if $holder;my @after=glob('/proc/'.$$.'/fd/*');
 $out={result=>$r,error=>$error,before=>$before,value=>-f "$c/state/live/input-state.json"?$read->():undef,execution=>$execution,
  poisoned_publication=>$poison,nested=>$nested,commands=>\@commands,unlocked=>\@free,fd_delta=>scalar(@after)-scalar(@fds),
  cwd_same=>Cwd::getcwd() eq $cwd?JSON::PP::true:JSON::PP::false,elapsed=>$now->()-$began,fired=>$fired,alarm_left=>$left};
 1;
} or $out={fixture_error=>"$@"};print $j->encode($out);
'''
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:
  failed+=1
  if isinstance(detail,dict):
   detail={k:({x:y for x,y in v.items() if x not in ['receipt','ledger','queue']} if k=='result' and isinstance(v,dict) else v) for k,v in detail.items() if k not in ['before','value','commands']}
  print('FAIL '+name+' '+str(detail)[-1400:],flush=True)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
with tempfile.TemporaryDirectory(prefix='mercury-maintenance-') as td:
 h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',TERM='xterm-256color',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 load=subprocess.run(['perl','-e','require $ARGV[0];',str(ROOT/'packaging/input-maintenance.pl')],env=env,text=True,capture_output=True)
 check('standalone-maintenance-loads',load.returncode==0,load.stderr)
 if load.returncode or sys.platform!='linux':print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
 sock=h/'private.sock'
 def tm(*args):return subprocess.run(['/usr/bin/tmux','-N','-S',str(sock),*args],env=env,capture_output=True,text=True,timeout=3)
 def probe(pid,image=False):return json.loads(subprocess.run(['perl','-e',PROBE,str(ROOT)],input=json.dumps(dict(pid=pid,image=image)),env=env,capture_output=True,text=True,timeout=3).stdout)
 def meta(p,seat):
  r=tm('display-message','-p','-t',p,'#{pid}|#{session_id}|#{session_created}|#{window_id}|#{pane_id}|#{pane_pid}');assert r.returncode==0,r.stderr
  server,session,created,window,pane,pid=r.stdout.strip().split('|');st=sock.stat()
  return dict(project_id='fixture',launch_id='l-fixture',seat=seat,socket=dict(path=str(sock),device=st.st_dev,inode=st.st_ino),server=probe(int(server))['process'],session=session,created=int(created),window=window,pane=pane,process=probe(int(pid))['process'])
 binary=h/'tmux';shutil.copy2('/usr/bin/tmux',binary);binary.chmod(0o700)
 receiver=h/'receiver.py';receiver.write_text("import os,sys,tty\nfrom pathlib import Path\nr=Path(sys.argv[1]);tty.setraw(0);(r/'ready').touch()\nwhile True:\n d=os.read(0,8192)\n if not d:break\n with (r/'bytes').open('ab') as f:f.write(d)\n")
 r=subprocess.run([str(binary),'-f','/dev/null','-S',str(sock),'new-session','-d','-s','fixture','-P','-F','#{pane_id}','exec /usr/bin/sleep 600'],env=env,text=True,capture_output=True,timeout=3);assert r.returncode==0,r.stderr
 left=r.stdout.strip();right=tm('split-window','-d','-t',left,'-P','-F','#{pane_id}','exec '+shlex.join(['/usr/bin/python3','-u',str(receiver),td])).stdout.strip()
 end=time.monotonic()+2
 while not (h/'ready').exists() and time.monotonic()<end:time.sleep(.005)
 assert (h/'ready').exists()
 scopes=dict(left=meta(left,'left'),right=meta(right,'right'));scope=scopes['right'];pin=probe(scope['server']['pid'],True)['pin'];option='@mercury-input-'+digest(scope)[:32];serial=0
 def slot(v='0:idle:-'):assert tm('set-option','-t',scope['session'],option,v).returncode==0
 def rawslot():return tm('show-options','-qv','-t',scope['session'],option).stdout.rstrip('\n')
 def fixture():
  global serial
  serial+=1;c=h/('case-'+str(serial))/'fixture';(c/'state/live').mkdir(parents=True,mode=0o700);(c/'state/team.lock').touch(mode=0o600);return c
 def ledger(c):return c/'state/live/input-state.json'
 def queue(c):return c/'state/live/input-queue-right.json'
 def read(p):return json.loads(p.read_bytes())
 def write(p,v):p.write_text(json.dumps(v));p.chmod(0o600)
 def run(c=None,root=ROOT,**kw):
  c=c or fixture()
  if kw.get('case')=='execute-fault':kw['dispatch']=authority_fixture(c,launch='l-fixture')
  p=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(collab=str(c),scopes=scopes,pin=pin,**kw)),env=env,text=True,capture_output=True,timeout=7)
  r=json.loads(p.stdout) if p.returncode==0 else dict(exit=p.returncode,stderr=p.stderr)
  r['collab']=str(c);r['stderr']=p.stderr;r['locks_free']=True
  for n in ['team.lock','live/input-state.lock','live/input-queue-left.lock','live/input-queue-right.lock']:
   f=c/'state'/n
   if f.exists():
    with f.open('r+') as q:
     try:fcntl.flock(q,fcntl.LOCK_EX|fcntl.LOCK_NB)
     except BlockingIOError:r['locks_free']=False
  return r
 def status(r):return (r.get('result') or {}).get('status')
 def active(r):return r['value']['seats']['right']['active']
 def clean(r):return r.get('locks_free') and r.get('fd_delta')==0 and r.get('cwd_same') and not r.get('stderr')
 def counts(v):
  a=v['seats']['right']['active'];return {k:a[k] for k in ['attempts','issued','used_nonces','used_buffers','origin']}
 def patch(name,file,marker,code):
  root=h/name;shutil.copytree(ROOT/'packaging',root/'packaging');shutil.copytree(ROOT/'bin',root/'bin')
  p=root/'packaging'/file;s=p.read_text();assert s.count(marker)==1,(file,marker);p.write_text(s.replace(marker,marker+'\n'+code));return root,s
 try:
  dead=subprocess.Popen(['/usr/bin/sleep','20'],env=env);dead_owner=probe(dead.pid)['process'];dead.terminate();dead.wait()
  live=subprocess.Popen(['/usr/bin/sleep','60'],env=env);live_owner=probe(live.pid)['process']
  zombie=os.fork()
  if zombie==0:time.sleep(.3);os._exit(0)
  zombie_owner=probe(zombie)['process'];time.sleep(.35)
  for kind in ['direct','queued','goal']:
   for label,owner in [('self',None),('exited',dead_owner)]:
    for stage,want in [('reserved','withdrawn'),('started','expired'),('terminal','completed')]:
     r=run(kind=kind,stage=stage,owner=owner,expired=stage!='reserved')
     check(f'{label}-{kind}-{stage}',status(r)==want and clean(r) and not r['commands'],r)
     if r.get('value'):
      check(f'{label}-{kind}-{stage}-preserves-other-seat',r['value']['seats']['left']==r['before']['seats']['left'],r)
      if stage=='reserved':check(f'{label}-{kind}-withdraw-keeps-accounting',active(r)['operation'] is None and counts(r['value'])==counts(r['before']),r)
      if kind=='goal':check(f'{label}-goal-{stage}-keeps-cooldown-and-wake',r['value']['seats']['right']['goal_cooldown']==r['before']['seats']['right']['goal_cooldown'] and len(read(queue(Path(r['collab'])))['rows'])==1,r)
      if stage=='terminal':check(f'{label}-{kind}-completion-outcome',active(r) is None and r['value']['seats']['right']['last_outcome']['status']=='unissued',r)
  for label,owner in [('live',live_owner),('zombie',zombie_owner),('foreign',{**dead_owner,'start':dead_owner['start'].replace('linux:','linux:0',1)})]:
   r=run(owner=owner)
   check('cannot-adopt-'+label,status(r)=='owned-by-other' and r.get('value')==r.get('before') and clean(r),r)
  for case in ['stale','foreign-clock','backward-clock','bound']:
   r=run(case=case);check('refuses-'+case,status(r) in ['refused','launcher-reconciliation-required'] and r.get('value')==r.get('before') and clean(r),r)
  for owner in [None,dead_owner,live_owner]:
   r=run(stage='started',owner=owner);check('live-budget-needs-worker-without-adoption-'+str(owner is None),status(r)=='needs-worker' and r['value']==r['before'] and clean(r),r)
  r=run(stage='retired');check('retired-scope-needs-launcher',status(r)=='launcher-reconciliation-required' and r.get('value')==r.get('before') and clean(r),r)
  r=run(stage='idle',arrival=True);check('idle-does-not-consume-unclaimed',status(r)=='idle' and r['value']==r['before'] and len(read(queue(Path(r['collab'])))['rows'])==1 and clean(r),r)
  for kind in ['direct','queued','goal']:
   r=run(case='execute-refused',kind=kind)
   check('failed-execute-unwind-then-self-withdraw-'+kind,status(r)=='withdrawn' and r.get('execution',{}).get('status')=='refused' and r.get('poisoned_publication') and r.get('nested',{}).get('status')=='refused' and clean(r),r)
   check('refused-execute-no-refund-'+kind,counts(r['before'])==counts(r['value']) and r['value']['seats']['right']['goal_cooldown']==r['before']['seats']['right']['goal_cooldown'],r)
  for label,owner in [('self',None),('exited',dead_owner)]:
   for expired in [False,True]:
    r=run(stage='awaiting',kind='queued',owner=owner,expired=expired,case='arrival')
    check('association-only-'+label+'-'+str(expired),status(r)=='associated' and active(r)['queue']['stage']=='associated' and active(r)['terminal'] is None and clean(r),r)
    q=read(queue(Path(r['collab'])));check('association-preserves-arrival-'+label+'-'+str(expired),len(q['rows'])==2 and {x['item']['id'] for x in q['rows']}=={'e'*32,'f'*32},r)
   r=run(stage='claim',kind='queued',owner=owner,case='arrival')
   check('actual-claim-owner-release-'+label,status(r)=='claim-released' and all(x['stage']=='unclaimed' for x in read(queue(Path(r['collab'])))['rows']) and clean(r),r)
  for label,owner in [('live',live_owner),('zombie',zombie_owner)]:
   for stage in ['claim','awaiting','terminal','started']:
    r=run(stage=stage,kind='queued',owner=owner,expired=True);check('queued-'+stage+'-cannot-steal-'+label,status(r)=='owned-by-other' and r['value']==r['before'] and clean(r),r)
  for n,owner,want in [(1,dead_owner,'claim-released'),(2,dead_owner,'refused'),(1,None,'refused')]:
   r=run(stage='claim',kind='queued',owner=owner,history=n)
   check('claim-consumed-sequence-'+str(n)+'-'+str(owner is None),status(r)==want and clean(r),r)
   if want=='refused':check('ambiguous-claim-unchanged-'+str(n)+'-'+str(owner is None),r['value']==r['before'] and read(queue(Path(r['collab'])))['rows'][0]['stage']=='claimed',r)
  c=fixture();r=run(c=c,stage='terminal',kind='queued',op='init',expired=True);saved=read(queue(c))['rows'][0]
  r=run(c=c,op='maintain');assert status(r)=='completed',r
  q=read(queue(c));q['rows'].append(saved);write(queue(c),q);r=run(c=c,op='maintain',case='arrival')
  check('associated-replay-removal-preserves-arrival',status(r)=='replay-removed' and r['value']==r['before'] and [x['item']['id'] for x in read(queue(c))['rows']]==['f'*32] and clean(r),r)
  c=fixture();run(c=c,stage='claim',kind='queued',op='init');q=read(queue(c));extra=copy.deepcopy(q['rows'][0]);extra['item']['id']='f'*32;extra['claim']['row_sha256']=digest(extra['item']);q['rows'].append(extra);write(queue(c),q);before=queue(c).read_bytes();r=run(c=c,op='maintain')
  check('multiple-protected-rows-block',status(r)=='refused' and 'multiple-protected' in r['result'].get('detail','') and queue(c).read_bytes()==before and r['value']==r['before'],r)
  for stage,initial,want in [('issued','0:idle:-','fenced'),('unknown','1:revoked-admitted:'+('1'*32),'unknown'),('fenced','1:revoked-completed:'+('1'*32),'retiring-acknowledged'),('retiring','1:revoked-completed:'+('1'*32),'retiring-acknowledged')]:
   for missing in [None,'live/input-queue-right.json','live/input-queue-right.lock']:
    slot(initial);r=run(stage=stage,missing=missing,expired=True,kind='queued');commands=r.get('commands',[])
    check('native-before-queue-'+stage+'-'+str(missing),status(r)==want and clean(r) and commands and all(r['unlocked']),r)
    check('one-native-phase-no-new-input-'+stage+'-'+str(missing),sum('if-shell' in c for c in commands)==1 and not any('source-file' in c or 'send-keys' in c or 'load-buffer' in c for c in commands),r)
  for missing in ['team.lock','live','live/input-state.lock','live/input-state.json']:
   r=run(missing=missing);c=Path(r['collab']);p=c/'state'/missing
   check('maintenance-never-recreates-'+missing,status(r)=='refused' and not p.exists() and r['locks_free'],r)
  for missing in ['live/input-queue-right.json','live/input-queue-right.lock']:
   r=run(stage='idle',missing=missing);check('idle-existing-queue-'+missing,status(r)=='refused' and not (Path(r['collab'])/'state'/missing).exists() and clean(r),r)
  for label,marker,want in [('before','# INPUT_STORE_BEFORE_COMMIT_CHECK','withdrawn'),('after','# INPUT_STORE_AFTER_RENAME','fenced')]:
   root,_=patch('execute-'+label,'input-file-store.pl',marker,"our $fixture_fault;die 'lost issue reply' if $s->{layout} eq 'ledger' && $v->{seats}{right}{active} && $v->{seats}{right}{active}{operation} && $v->{seats}{right}{active}{operation}{stage} eq 'issued' && !$fixture_fault++;")
   slot();r=run(root=root,case='execute-fault')
   check('uncertain-execute-rereads-'+label,status(r)==want and r.get('execution',{}).get('status')=='uncertain' and clean(r),r)
  # Each cut kills the actual writer. A fresh helper derives its own absence proof.
  cuts=[('claim','QUEUE_BRIDGE_CLAIM','claim-released'),('start','QUEUE_BRIDGE_START','associated'),('association','QUEUE_BRIDGE_ASSOCIATION','associated'),('receipt','QUEUE_BRIDGE_RECEIPT','needs-worker')]
  for label,marker,want in cuts:
   root,original=patch('crash-'+label,'input-queue-bridge.pl','# '+marker,"kill 'KILL',$$;");slot();c=fixture();r=run(c=c,root=root,op='init',stage='started',kind='queued')
   check('actual-start-crash-'+label,r.get('exit')==-signal.SIGKILL and r['locks_free'],r)
   (root/'packaging/input-queue-bridge.pl').write_text(original);r=run(c=c,root=root,op='maintain')
   check('actual-start-crash-maintenance-'+label,status(r)==want and clean(r),r)
  for label,marker in [('row','QUEUE_BRIDGE_ROW_RETIRED'),('ack','QUEUE_BRIDGE_ACK'),('complete','QUEUE_BRIDGE_COMPLETE')]:
   root,original=patch('finish-'+label,'input-queue-bridge.pl','# '+marker,"kill 'KILL',$$;");c=fixture();r=run(c=c,root=root,stage='terminal',kind='queued',expired=True)
   check('actual-finish-crash-'+label,r.get('exit')==-signal.SIGKILL and r['locks_free'],r)
   (root/'packaging/input-queue-bridge.pl').write_text(original);r=run(c=c,root=root,op='maintain')
   check('actual-finish-crash-maintenance-'+label,status(r)==('idle' if label=='complete' else 'completed') and r.get('value',{}).get('seats',{}).get('right',{}).get('active') is None and clean(r),r)
  r=run(stage='settled',expired=True,kind='queued');check('expired-completed-text-is-partial-after-retirement',status(r)=='expired' and active(r)['terminal']['status']=='partial',r)
  c=Path(r['collab']);r=run(c=c,op='maintain');check('later-tick-acknowledges-partial',status(r)=='completed' and read(queue(c))['rows']==[] and r['value']['seats']['right']['last_outcome']['status']=='partial',r)
  r=run(remaining=-.01);check('expired-boundary-no-write',status(r)=='refused' and r['value']==r['before'] and clean(r),r)
  for handler in ['ignore','throw','default']:
   r=run(lock_delay=.25,outer=.08,handler=handler)
   check('outer-alarm-cleanup-'+handler,(r.get('exit')==-signal.SIGALRM and r['locks_free']) if handler=='default' else clean(r) and r.get('value')==r.get('before') and (r.get('fired')==1 if handler=='throw' else status(r)=='refused'),r)
   slot();r=run(stage='issued',client_delay=.1,outer=.15,handler=handler)
   check('nested-recovery-alarm-cleanup-'+handler,(r.get('exit')==-signal.SIGALRM and r['locks_free']) if handler=='default' else clean(r) and (r.get('fired')==1 if handler=='throw' else status(r)=='uncertain') and all(r['unlocked']),r)
  slot();r=run(stage='issued',lock_delay=2.3,client_delay=.12,remaining=20)
  check('inspection-and-native-recovery-share-three-seconds',status(r)=='uncertain' and 2.8<r['elapsed']<3.6 and active(r)['operation']['stage']=='issued' and clean(r),r)
  for label,marker in [('before','# INPUT_STORE_BEFORE_COMMIT_CHECK'),('after','# INPUT_STORE_AFTER_RENAME')]:
   root,original=patch('withdraw-'+label,'input-file-store.pl',marker,"die 'lost withdrawal reply' if $s->{layout} eq 'ledger' && $v->{seats}{right}{active} && $v->{seats}{right}{active}{attempts}{text} && !$v->{seats}{right}{active}{operation};")
   c=fixture();r=run(c=c,root=root)
   check('withdrawal-publication-uncertain-'+label,status(r)=='uncertain' and (active(r)['operation'] is None)==(label=='after') and clean(r),r)
   (root/'packaging/input-file-store.pl').write_text(original);r=run(c=c,root=root,op='maintain')
   check('withdrawal-retry-follows-retained-state-'+label,status(r)==('withdrawn' if label=='before' else 'needs-worker') and clean(r),r)
  root,_=patch('total-budget','input-boundary.pl','# INPUT_BOUNDARY_TEAM_WAIT','sleep 1.6 unless $s->{fixture_wait}++;')
  p=root/'packaging/input-file-store.pl';s=p.read_text();p.write_text(s.replace('# INPUT_STORE_BEFORE_COMMIT_CHECK',"# INPUT_STORE_BEFORE_COMMIT_CHECK\nTime::HiRes::sleep 2 if $s->{layout} eq 'ledger' && $v->{seats}{right}{active} && $v->{seats}{right}{active}{attempts}{text} && !$v->{seats}{right}{active}{operation};"))
  r=run(root=root,remaining=20);check('first-lock-and-final-publication-share-three-seconds',status(r)=='uncertain' and 2.8<r['elapsed']<3.6 and active(r)['operation']['stage']=='reserved' and clean(r),r)
  check('maintenance-never-sends-provider-bytes',not (h/'bytes').exists() or (h/'bytes').read_bytes()==b'')
 finally:
  tm('kill-server')
  if 'live' in locals():live.terminate();live.wait()
  if 'zombie' in locals():os.waitpid(zombie,0)
 print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
