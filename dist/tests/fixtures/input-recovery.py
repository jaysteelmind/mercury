"""Retained-operation recovery against actual stores, processes and private tmux."""
import copy, fcntl, hashlib, json, os, shlex, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
PROBE=r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);
require "$ARGV[0]/packaging/input-server-image.pl";my $j=JSON::PP->new->canonical;my $a=$j->decode(do{local $/;<STDIN>});
my $r=MercuryInputProcess::sample($a->{pid},clock_gettime(CLOCK_MONOTONIC)+1);
$r=MercuryInputServerImage::capture($r->{process},clock_gettime(CLOCK_MONOTONIC)+1) if $a->{image};
print $j->encode($r);
'''
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock);use POSIX ();
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-recovery.pl";
 require "$ARGV[0]/packaging/input-runtime.pl";
 my $now=sub {clock_gettime(CLOCK_MONOTONIC)};my $c=$a->{collab};my $case=$a->{case}//'good';
 my $self=MercuryInputProcess::sample_self($now->()+1);die $j->encode($self) unless $self->{status} eq 'observed';
 my $binding={project_id=>'fixture',collaboration=>MercuryChange::identity($c)};
 my $outer=sub {MercuryChange::open_store($c,'fixture',{},'exclusive')};
 my $unwrap=sub {my ($r)=@_;die $j->encode($r) unless $r->{status} eq 'ok';return $r->{result}};
 my $value;my $read=sub {
  open(my $f,'<',"$c/state/live/input-state.json") or die $!;my $v=$j->decode(do{local $/;<$f>});close($f);return $v;
 };
 my $edit=sub {
  my ($code)=@_;my $o=$outer->();
  my $r=MercuryInputStore::with_existing_store($o,$now->()+.4,sub {
   my ($s)=@_;my $l=MercuryInputStore::read_current($s);my $v=$code->($l->{value});return MercuryInputStore::publish($s,$l->{identity},$v);
  });close($o->{lock});return $unwrap->($r);
 };
 if(($a->{op}//'cycle') !~ /\A(?:recover|continue)\z/) {
  my $o=$outer->();
  $value=$unwrap->(MercuryInputStore::with_store($o,$now->()+3,sub {
   my ($s)=@_;my $v=MercuryInputState::initialize({%$binding,app=>MercuryChange::identity($ARGV[0])},$a->{scopes},$self->{clock}{id});
   MercuryInputStore::initialize($s,$v);
   my $t=int($now->())-($a->{expired}?20:0);my $clock={id=>$self->{clock}{id},now=>$t};
   my $owner=$a->{owner}//$self->{process};
   my $origin={kind=>'delivery',nonce=>'a'x32,token=>'expired-original-token',
    tuple=>{participant=>'codex',kind=>'codex',incarnation=>1},dispatch=>{fingerprint=>'b'x64,cap=>'fixture',transport=>'direct'},
    payload=>'retained text',budget=>{clock_id=>$clock->{id},started=>$t,deadline=>$t+10},limits=>{text=>2,submit=>3},
    inbox=>undef,row_id=>$a->{queued}?'e'x32:undef};
   my $event=sub {my ($e)=@_;$v=MercuryInputState::transition($v,'right',MercuryInputState::handle($v,'right'),$e)};
   $event->({type=>'start',origin=>$origin,worker=>$owner,clock=>$clock});
   $event->({type=>'associate',receipt=>{row_id=>'e'x32,sequence=>1,nonce=>'a'x32,queue_sha256=>'f'x64}}) if $a->{queued};
   unless($a->{stage} && $a->{stage} eq 'started') {
    $event->({type=>'reserve',nonce=>'c'x32,buffer_nonce=>'d'x32,clock=>$clock});
    $event->({type=>'issue',clock=>$clock}) unless ($a->{stage}//'') eq 'reserved';
    $event->({type=>'observe',raw=>'1:revoked-admitted:'.('c'x32)}) if ($a->{stage}//'') eq 'unknown';
    if(($a->{stage}//'')=~/\A(?:fenced|retiring|terminal)\z/) {
     $event->({type=>'observe',raw=>'1:revoked-'.($a->{fence}//'completed').':'.('c'x32)});
     $event->({type=>'retire'}) if ($a->{stage}//'') ne 'fenced';
     if($a->{stage} eq 'terminal') {$event->({type=>'retired',raw=>'1:idle:-'});$event->({type=>'expire',clock=>{id=>$clock->{id},now=>$t+10}})}
    }
   }
   my $l=MercuryInputStore::read_current($s);return MercuryInputStore::publish($s,$l->{identity},$v)->{value};
  }));close($o->{lock});
 }
 $value//=$read->();
 my $send=sub {
  my ($v)=@_;my $seat=$v->{seats}{right};my $intent=MercuryInputState::intent($v,'right',MercuryInputState::handle($v,'right'));
  my $r=MercuryInputServerImage::with_pin($a->{pin},$now->()+1,sub {
   my ($image)=@_;my @returns;
   for my $request(MercuryInput::prepare($seat->{scope},$intent),MercuryInput::consume($seat->{scope},$intent,$seat->{active}{operation}{buffer_nonce})) {
    my $r=MercuryInputServerImage::client($image,$seat->{scope}{socket}{path},$request->{argv},[],$request->{stdin_bytes});
    die $j->encode($r) unless $r->{status} eq 'ok';push @returns,$r->{output};
   }
   return \@returns;
  });return $unwrap->($r);
 };
 if(($a->{op}//'') eq 'continue') {
  my $submitted=0;
  my $r=$edit->(sub {
   my ($v)=@_;my $seat=$v->{seats}{right};my $owner=$seat->{active}{owner}{process};
   my $proof=MercuryInputProcess::prove_absence($owner,$now->()+1);
   die 'fixture handback owner not absent' unless $proof->{status} eq 'absent' && $proof->{clock}{id} eq $seat->{clock_id};
   my $event=sub {$v=MercuryInputState::transition($v,'right',MercuryInputState::handle($v,'right'),$_[0])};
   $event->({type=>'adopt',absence=>$proof->{proof},worker=>$self->{process}});
   my $clock={id=>$self->{clock}{id},now=>$now->()};
   if($clock->{now}>=$seat->{active}{origin}{budget}{deadline}) {$event->({type=>'expire',clock=>$clock})}
   else {
    die 'fixture must continue at submit' unless $seat->{active}{step} eq 'submit';
    $event->({type=>'reserve',nonce=>'1'x32,buffer_nonce=>'2'x32,clock=>$clock});
    $event->({type=>'issue',clock=>$clock});$submitted=1;
   }
   return $v;
  });
  my $returns=$submitted?$send->($r->{value}):[];
  print $j->encode({value=>$r->{value},submitted=>$submitted,returns=>$returns});exit 0;
 }
 $send->($value) if $a->{deliver};
 if(($a->{op}//'') eq 'init') {$out={value=>$value,handle=>MercuryInputState::handle($value,'right')};print $j->encode($out);exit 0}
 my $handle=$a->{handle}//MercuryInputState::handle($value,'right');
 $handle->{revision}-- if $case eq 'stale';$handle->{generation}++ if $case eq 'generation';
 $handle->{sequence}='1' if $case eq 'string-handle';
 $binding->{extra}='forged' if $case eq 'binding-extra';$binding->{collaboration}{inode}++ if $case eq 'binding-identity';
 if($case=~/\A(?:app|clock)\z/) {
  $edit->(sub {my ($v)=@_;if($case eq 'app') {$v->{app}=MercuryChange::identity($c)}
   else {my $s=$v->{seats}{right};$s->{clock_id}='foreign-clock';$s->{active}{origin}{budget}{clock_id}='foreign-clock';$s->{active}{origin_digest}=MercuryInputState::digest($s->{active}{origin})}
   return $v;
  });$value=$read->();$handle=MercuryInputState::handle($value,'right');
 }
 my $before=$read->();my $count=0;my @commands;my @lock_checks;my @passed_locks;my $fired=0;my $meta=0;
 my $native=\&MercuryInput::run_client;
 {no warnings 'redefine';*MercuryInput::run_client=sub {
  my ($r)=@_;$count++;push @commands,$r->{argv};
  push @passed_locks,[map {readlink('/proc/'.$$.'/fd/'.fileno($_))//''} @{$r->{locks}}];
  if($count==1) {
   # A separate process obtains all ordered locks while recovery is in its native phase.
   my $pid=fork();defined($pid) or die $!;
   if(!$pid) {
    my $ok=eval {for my $file('team.lock','live/input-state.lock','live/input-queue-left.lock','live/input-queue-right.lock') {
     next unless -e "$c/state/$file";sysopen(my $f,"$c/state/$file",O_RDWR) or die $!;
     flock($f,LOCK_EX|LOCK_NB) or die 'lock held during native query';close($f);
    }1};POSIX::_exit($ok?0:1);
   }
   waitpid($pid,0);push @lock_checks,$?==0?JSON::PP::true:JSON::PP::false;
   if($case eq 'same-seat' || $case eq 'other-seat' || $case eq 'changed-owner') {
    $edit->(sub {my ($v)=@_;my $s=$v->{seats}{$case eq 'other-seat'?'left':'right'};$s->{revision}++;$v->{revision}++;
     $s->{active}{owner}{generation}++ if $case eq 'changed-owner';return $v});
   }
   if($case eq 'changed-app' || $case eq 'changed-clock' || $case eq 'changed-payload') {
    $edit->(sub {my ($v)=@_;
     if($case eq 'changed-app') {$v->{app}=MercuryChange::identity($c)}
     else {my $seat=$v->{seats}{right};my $origin=$seat->{active}{origin};
      if($case eq 'changed-clock') {$seat->{clock_id}='other-clock';$origin->{budget}{clock_id}='other-clock'}
      else {$origin->{payload}='changed while unlocked'}
      $seat->{active}{origin_digest}=MercuryInputState::digest($origin);
     }return $v;
    });
   }
   if($case eq 'other-directory') {mkdir("$c/notes",0700) or die $!}
   if($case eq 'removed-record') {unlink "$c/state/live/input-state.json" or die $!}
   if($case eq 'removed-lock') {unlink "$c/state/live/input-state.lock" or die $!}
   if($case eq 'replaced-lock') {rename("$c/state/live/input-state.lock","$c/state/live/old.lock") or die $!;sysopen(my $f,"$c/state/live/input-state.lock",O_CREAT|O_EXCL|O_RDWR,0600) or die $!;close($f)}
   if($case eq 'lost-reservation') {die 'fixture lost return before native'}
  }
  sleep .12 if $case eq 'slow-native';
  my $result=$native->($r);
  if(grep {$_ eq 'display-message'} @{$r->{argv}}) {$meta++;$result->{output}="malformed\n" if $case eq 'metadata'}
  if(grep {$_ eq 'show-hooks'} @{$r->{argv}}) {
   $result->{output}="future-hook[0] unknown\n" if $case eq 'unknown-hook';
   $result->{output}="malformed hook bytes\n" if $case eq 'malformed-hook';
  }
  my $action=grep {$_ eq 'if-shell'} @{$r->{argv}};
  if($action && $case eq 'lost-action') {die 'fixture lost action return'}
  if($action && $case eq 'rc0-expiry') {sleep 2}
  return $result;
 }}
 if($a->{missing}) {
  my $p=$a->{missing} eq 'state'?"$c/state":"$c/state/".$a->{missing};rename($p,"$c/removed") or die $!;
 }
 my $fds=sub {my @f=glob('/proc/'.$$.'/fd/*');scalar @f};my $before_fds=$fds->();my $cwd=Cwd::getcwd();
 my ($r,$error);my $started=$now->();
 local $SIG{ALRM}=$a->{handler} && $a->{handler} eq 'ignore'?'IGNORE':$a->{handler} && $a->{handler} eq 'default'?'DEFAULT':sub {$fired++;die 'fixture outer alarm'};
 local $ENV{MERCURY_AGENT}='codex' if $case eq 'bound';
 alarm($a->{outer}) if $a->{outer};
 if($a->{stop}) {kill 'STOP',$a->{pin}{server}{pid}}
 eval {
  my $recover=sub {MercuryInputRecovery::recover_once($binding,'right',$handle,$a->{pin},$now->()+($a->{remaining}//3))};
  if($case eq 'nested') {
   my $o=$outer->();$r=MercuryInputStore::with_existing_store($o,$now->()+3,sub {$recover->()});close($o->{lock});
  }else {$r=$recover->()}
  1;
 } or $error=$@;
 kill 'CONT',$a->{pin}{server}{pid} if $a->{stop};my $left=alarm(0);
 $out={result=>$r,error=>$error,elapsed=>$now->()-$started,fd_delta=>$fds->()-$before_fds,
  cwd_same=>Cwd::getcwd() eq $cwd?JSON::PP::true:JSON::PP::false,alarm_left=>$left,fired=>$fired,clients=>$count,
  commands=>\@commands,lock_checks=>\@lock_checks,passed_locks=>\@passed_locks,before=>$before,
  value=>-f "$c/state/live/input-state.json"?$read->():undef};
 1;
} or $out={fixture_error=>"$@"};print $j->encode($out);
'''
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:
  failed+=1
  if isinstance(detail,dict):
   brief={k:v for k,v in detail.items() if k not in ['before','value','commands','passed_locks','result']}
   if isinstance(detail.get('result'),dict):brief['result']={k:v for k,v in detail['result'].items() if k!='receipt'}
   detail=brief
  print('FAIL '+name+' '+str(detail)[-1400:],flush=True)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
with tempfile.TemporaryDirectory(prefix='mercury-recovery-') as td:
 h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',TERM='xterm-256color',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 load=subprocess.run(['perl','-e','require $ARGV[0];',str(ROOT/'packaging/input-recovery.pl')],env=env,capture_output=True,text=True)
 check('standalone-recovery-module-loads',load.returncode==0,load.stderr)
 if load.returncode or sys.platform!='linux':print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
 sock=h/'private.sock'
 def tm(*args):return subprocess.run(['/usr/bin/tmux','-N','-S',str(sock),*args],env=env,capture_output=True,text=True,timeout=3)
 def probe(pid,image=False):return json.loads(subprocess.run(['perl','-e',PROBE,str(ROOT)],input=json.dumps(dict(pid=pid,image=image)),env=env,capture_output=True,text=True,timeout=3).stdout)
 def meta(p,seat):
  r=tm('display-message','-p','-t',p,'#{pid}|#{session_id}|#{session_created}|#{window_id}|#{pane_id}|#{pane_pid}');assert r.returncode==0,r.stderr
  server,session,created,window,pane,pid=r.stdout.strip().split('|');st=sock.stat()
  return dict(project_id='fixture',launch_id='l-fixture',seat=seat,socket=dict(path=str(sock),device=st.st_dev,inode=st.st_ino),server=probe(int(server))['process'],session=session,created=int(created),window=window,pane=pane,process=probe(int(pid))['process'])
 def wait(pred):
  end=time.monotonic()+2
  while not pred() and time.monotonic()<end:time.sleep(.005)
  assert pred()
 binary=h/'tmux';shutil.copy2('/usr/bin/tmux',binary);binary.chmod(0o700)
 receiver=h/'receiver.py';receiver.write_text('''import os,sys,tty
from pathlib import Path
root=Path(sys.argv[1]);tty.setraw(0);(root/'ready').touch()
while True:
 data=os.read(0,8192)
 if not data:break
 with (root/'bytes').open('ab') as f:f.write(data)
''')
 r=subprocess.run([str(binary),'-f','/dev/null','-S',str(sock),'new-session','-d','-s','fixture','-P','-F','#{pane_id}','exec /usr/bin/sleep 600'],env=env,capture_output=True,text=True,timeout=3);assert r.returncode==0,r.stderr
 left=r.stdout.strip();right=tm('split-window','-d','-t',left,'-P','-F','#{pane_id}','exec '+shlex.join(['/usr/bin/python3','-u',str(receiver),td])).stdout.strip();wait((h/'ready').exists)
 scopes=dict(left=meta(left,'left'),right=meta(right,'right'));scope=scopes['right'];pin=probe(scope['server']['pid'],True)['pin'];option='@mercury-input-'+digest(scope)[:32]
 target=scope['session']+':'+scope['window']+'.'+scope['pane'];nonce='c'*32;serial=0
 def slot(value='0:idle:-'):
  r=tm('set-option','-t',scope['session'],option,value);assert r.returncode==0,r.stderr
 def rawslot():return tm('show-options','-qv','-t',scope['session'],option).stdout.rstrip('\n')
 def fixture():
  global serial
  serial+=1;c=h/('case-'+str(serial))/'fixture';(c/'state/live').mkdir(parents=True,mode=0o700);(c/'state/team.lock').touch(mode=0o600)
  for seat in ['left','right']:
   (c/f'state/live/input-queue-{seat}.lock').touch(mode=0o600)
   (c/f'state/live/input-queue-{seat}.json').write_bytes(b'fixture queue bytes left untouched')
  return c
 def run(case='good',c=None,root=ROOT,**kw):
  c=c or fixture();payload=dict(collab=str(c),case=case,scopes=scopes,pin=pin);payload.update(kw)
  r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(payload),env=env,text=True,capture_output=True,timeout=7)
  result=json.loads(r.stdout) if r.returncode==0 else dict(fixture_error=r.stderr,exit=r.returncode)
  result['stderr']=r.stderr;result['collab']=str(c)
  locks_free=True
  for file in ['team.lock','live/input-state.lock','live/input-queue-left.lock','live/input-queue-right.lock']:
   p=c/'state'/file
   if p.is_file():
    with p.open('r+') as f:
     try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
     except BlockingIOError:locks_free=False
  result['locks_free']=locks_free;return result
 def status(r):return (r.get('result') or {}).get('status')
 def active(r):return (r.get('value') or {}).get('seats',{}).get('right',{}).get('active') or {}
 def stage(r):return (active(r).get('operation') or {}).get('stage')
 def retained(r):return stage(r) in ['issued','unknown','fenced','retiring']
 def clean(r):return r.get('fd_delta')==0 and r.get('cwd_same') and r.get('locks_free') and not r.get('stderr')
 try:
  slot();r=run();check('actual-current-owner-fences-idle',status(r)=='fenced' and rawslot()=='1:revoked-none:'+nonce,r)
  if status(r)!='fenced':print(f'{passed} passed; {failed} failed');raise SystemExit(1)
  check('fence-record-durable-and-no-authority',r['result'].get('authority')=='none' and r['result'].get('receipt',{}).get('durable') is True and stage(r)=='fenced',r)
  check('native-runs-with-all-ordered-locks-free',r['lock_checks']==[True] and all(not any('team.lock' in Path(p).name or 'input-' in Path(p).name for p in group) for group in r['passed_locks']),r)
  check('same-owner-generation-retained',active(r)['owner']['generation']==1,r)
  check('success-restores-fds-cwd-and-locks',clean(r),r)
  check('no-new-input-client',all(not any(x in cmd for x in ['send-keys','paste-buffer','set-buffer','delete-buffer']) for cmd in r['commands']),r)
  check('queue-bytes-preserved',all((Path(r['collab'])/f'state/live/input-queue-{seat}.json').read_bytes()==b'fixture queue bytes left untouched' for seat in ['left','right']))
  c=Path(r['collab']);r=run(c=c,op='recover');check('dead-helper-adopted-and-fence-retired',status(r)=='retiring-acknowledged' and rawslot()=='1:idle:-' and active(r)['owner']['generation']==2 and active(r)['operation'] is None,r)
  for old,expect in [('idle:-','no-effect'),('prepared:'+nonce,'no-effect'),('admitted:'+nonce,'unknown'),('completed:'+nonce,'completed')]:
   slot('0:'+old);r=run(expired=True,queued=True)
   check('retained-expired-'+old.split(':')[0],status(r)==('unknown' if expect=='unknown' else 'fenced') and (stage(r)=='unknown' if expect=='unknown' else active(r)['operation']['fence']['status']==expect),r)
   check('retained-queue-association-'+old.split(':')[0],active(r)['queue']==r['before']['seats']['right']['active']['queue'] and active(r)['origin']==r['before']['seats']['right']['active']['origin'],r)
  for phase in ['none','admitted','completed']:
   slot('1:revoked-'+phase+':'+nonce);r=run(stage='unknown',expired=True)
   check('existing-tombstone-'+phase,status(r)==('unknown' if phase=='admitted' else 'fenced'),r)
  slot('1:revoked-admitted:'+nonce);c=fixture();r=run(c=c,stage='unknown',expired=True)
  for tick in range(3):
   r=run(c=c,op='recover');check('permanent-unknown-bounded-quiet-'+str(tick),status(r)=='unknown' and r['elapsed']<1.5 and not r['stderr'] and stage(r)=='unknown' and rawslot()=='1:revoked-admitted:'+nonce,r)
  slot('1:revoked-completed:'+nonce);r=run(c=c,op='recover');check('late-completion-can-resolve-unknown',status(r)=='fenced' and active(r)['operation']['fence']['status']=='completed',r)
  r=run(c=c,op='recover');check('completed-text-retirement-needs-submit',status(r)=='retiring-acknowledged' and active(r)['step']=='submit' and active(r)['operation'] is None,r)
  for st in ['fenced','retiring']:
   for raw in ['1:revoked-none:'+nonce,'1:idle:-']:
    slot(raw);r=run(stage=st,fence='none');check('retire-replay-'+st+'-'+raw.split(':')[1],status(r)=='retiring-acknowledged' and rawslot()=='1:idle:-' and active(r)['step']=='text',r)
  for case in ['stale','generation','string-handle','binding-extra','binding-identity','bound','app','clock']:
   slot();r=run(case);check('preflight-refusal-'+case,status(r)=='refused' and r.get('clients')==0 and rawslot()=='0:idle:-' and clean(r),r)
  for st in ['started','reserved','terminal']:
   slot();r=run(stage=st);check('ineligible-stage-'+st,status(r)=='refused' and r.get('clients')==0,r)
  slot();r=run('nested');check('reject-nested-recovery-before-native',(r.get('result') or {}).get('result',{}).get('status')=='refused' and r.get('clients')==0,r)
  owner=probe(os.getpid())['process'];slot();r=run(owner=owner,expired=True)
  check('live-owner-never-stolen',status(r)=='refused' and active(r)['owner']['generation']==1 and r.get('clients')==0,r)
  foreign=copy.deepcopy(owner);foreign['start']='foreign-start';slot();r=run(owner=foreign)
  check('unqualified-owner-never-stolen',status(r)=='refused' and r.get('clients')==0,r)
  slot();r=run('same-seat');check('same-seat-mutation-refuses-publication',status(r)=='uncertain' and stage(r)=='issued' and rawslot()=='1:revoked-none:'+nonce and clean(r),r)
  slot();r=run('changed-owner');check('owner-generation-mutation-refuses-publication',status(r)=='uncertain' and stage(r)=='issued' and clean(r),r)
  slot();r=run('other-seat');check('other-seat-mutation-preserved',status(r)=='fenced' and r['value']['seats']['left']['revision']==r['before']['seats']['left']['revision']+1 and clean(r),r)
  slot();r=run('other-directory');check('unrelated-collaboration-directory-preserved',status(r)=='fenced' and (Path(r['collab'])/'notes').is_dir() and clean(r),r)
  for case in ['removed-record','removed-lock','replaced-lock','lost-reservation','lost-action','metadata','unknown-hook','malformed-hook','changed-app','changed-clock','changed-payload']:
   slot();r=run(case);check('retained-uncertainty-'+case,status(r)=='uncertain' and clean(r),r)
   if case.startswith('removed-'):
    file='input-state.json' if case=='removed-record' else 'input-state.lock'
    check('no-recreation-'+case,not (Path(r['collab'])/'state/live'/file).exists(),r)
  for missing in ['team.lock','live/input-state.lock','live/input-state.json','live','state']:
   slot();r=run(missing=missing)
   check('existing-only-initial-'+missing,status(r)=='refused' and r.get('clients')==0 and not (Path(r['collab'])/'state'/missing if missing!='state' else Path(r['collab'])/'state').exists(),r)
  for raw in ['', 'bogus','0:prepared:'+'e'*32,'1:revoked-none:'+'e'*32,'2:idle:-','1:idle:-']:
   slot(raw);r=run();check('foreign-slot-not-reset-'+raw[:35],status(r)=='uncertain' and rawslot()==raw and stage(r)=='issued',r)
  for ns,args in [('gs',['-g']),('gw',['-gw']),('w',['-w','-t',scope['session']+':'+scope['window']]),('p',['-p','-t',target])]:
   slot();tm('set-option',*args,option,'shadow');r=run();tm('set-option','-u',*args,option)
   check('shadow-refuses-'+ns,status(r)=='uncertain' and rawslot()=='0:idle:-',r)
  for ns,args in [('gs',['-g']),('gw',['-gw']),('s',['-t',scope['session']]),('w',['-w','-t',scope['session']+':'+scope['window']]),('p',['-p','-t',target])]:
   slot();tm('set-hook',*args,'after-show-options','display-message never');r=run();tm('set-hook','-u',*args,'after-show-options')
   check('relevant-hook-refuses-'+ns,status(r)=='uncertain' and rawslot()=='0:idle:-' and 'input-hook-unqualified' in (r.get('result') or {}).get('detail',''),r)
  tm('copy-mode','-t',target);slot();r=run();mode=tm('display-message','-p','-t',target,'#{pane_in_mode}').stdout.strip()
  check('recovery-preserves-modal-pane',status(r)=='fenced' and mode=='1',r)
  tm('send-keys','-X','-t',target,'cancel')
  viewer=tm('new-session','-d','-t',scope['session'],'-s','viewer','-P','-F','#{session_id}').stdout.strip()
  tm('set-hook','-t',viewer,'after-show-options','display-message viewer-only');slot();r=run()
  check('grouped-viewer-hook-excluded',status(r)=='fenced',r);tm('kill-session','-t',viewer)
  other=tm('new-session','-d','-s','linked','-P','-F','#{session_id}','exec /usr/bin/sleep 600').stdout.strip()
  tm('link-window','-s',scope['session']+':'+scope['window'],'-t',other+':1');slot();r=run()
  check('linked-window-recovery',status(r)=='fenced',r);tm('kill-session','-t',other)
  for case,kw in [('stopped',dict(stop=True)),('slow-native',{}),('rc0-expiry',{}),('outer-throw',dict(outer=.07)),('outer-ignore',dict(outer=.07,handler='ignore'))]:
   slot();r=run('good' if case=='stopped' else 'slow-native' if case.startswith('outer-') else case,**kw)
   check('deadline-cleanup-'+case,(status(r)=='uncertain' or r.get('error')) and r.get('elapsed',9)<1.6 and retained(r) and clean(r),r)
  slot();r=run('slow-native',outer=.06,handler='default')
  check('outer-default-delivered-after-cleanup',r.get('exit')==-signal.SIGALRM and r['locks_free'],r)
  slot();r=run(outer=2);check('outer-later-deadline-restored',status(r)=='fenced' and 0<r['alarm_left']<2 and r['fired']==0 and clean(r),r)
  slot();r=run(remaining=0);check('already-expired-request-no-effect',status(r)=='refused' and r.get('clients')==0 and r['value']==r['before'],r)
  for lockname in ['team.lock','live/input-state.lock']:
   slot();c=fixture();run(c=c,op='init')
   with (c/'state'/lockname).open('r+') as f:
    fcntl.flock(f,fcntl.LOCK_EX);r=run(c=c,op='recover',remaining=.12)
   check('initial-lock-budget-'+lockname,status(r)=='refused' and r['elapsed']<.6 and r.get('clients')==0,r)
  replaced=copy.deepcopy(owner);prefix,ticks=replaced['start'].rsplit(':',1);replaced['start']=prefix+':'+str(int(ticks)+1)
  slot();r=run(owner=replaced);check('same-domain-replaced-owner-adopted',status(r)=='fenced' and active(r)['owner']['generation']==2,r)
  foreign=copy.deepcopy(owner);parts=foreign['start'].split(':');parts[1]='00000000-0000-0000-0000-000000000000';foreign['start']=':'.join(parts)
  slot();r=run(owner=foreign);check('foreign-domain-owner-not-absence',status(r)=='refused' and r['clients']==0,r)
  rd,wr=os.pipe();zombie=os.fork()
  if zombie==0:
   os.close(wr);os.read(rd,1);os._exit(0)
  os.close(rd)
  try:
   dead=probe(zombie)['process'];os.write(wr,b'x');os.close(wr)
   wait(lambda:Path(f'/proc/{zombie}/stat').read_text().rsplit(') ',1)[1].startswith('Z '));slot();r=run(owner=dead,expired=True)
   check('zombie-owner-not-absence',status(r)=='refused' and r['clients']==0,r)
  finally:os.waitpid(zombie,0)
  bad=copy.deepcopy(pin);bad['image']['inode']+=1;slot();r=run(pin=bad)
  check('changed-image-not-recaptured',status(r)=='uncertain' and r['clients']==0 and rawslot()=='0:idle:-',r)
  bad=copy.deepcopy(pin);bad['server']['start']+='1';slot();r=run(pin=bad)
  check('pin-bound-to-retained-server',status(r)=='refused' and r['clients']==0,r)
  for label,mut in [('socket',lambda v:[q['socket'].__setitem__('inode',q['socket']['inode']+1) for q in v.values()]),('process-start',lambda v:v['right']['process'].__setitem__('start',v['right']['process']['start']+'1'))]:
   bad=copy.deepcopy(scopes);mut(bad);slot();r=run(scopes=bad)
   check('runtime-identity-refusal-'+label,status(r)=='uncertain' and rawslot()=='0:idle:-',r)
  slot();c=fixture();run(c=c,op='init',expired=True,queued=True)
  for seat in ['left','right']:
   (c/f'state/live/input-queue-{seat}.json').unlink();(c/f'state/live/input-queue-{seat}.lock').unlink()
  r=run(c=c,op='recover');check('missing-queues-still-fence-without-repair',status(r)=='fenced' and len(list((c/'state/live').glob('input-queue-*')))==0 and active(r)['queue']['stage']=='associated',r)
  r=run(c=c,op='recover');check('missing-queues-not-completed-by-retirement',status(r)=='retiring-acknowledged' and active(r)['queue']['stage']=='associated',r)

  # SIGKILL at durable/native boundaries leaves enough evidence for another helper.
  cuts=[('reservation','# RECOVERY_RESERVED','issued','0:idle:-'),
        ('revoke','# RECOVERY_ACTION_RETURNED','issued','1:revoked-none:'+nonce),
        ('fence-publication','# RECOVERY_OBSERVATION_DURABLE','issued','1:revoked-none:'+nonce),
        ('retiring-publication','# RECOVERY_RETIRING_DURABLE','fenced','1:revoked-none:'+nonce),
        ('retire','# RECOVERY_ACTION_RETURNED','retiring','1:idle:-'),
        ('retired-publication','# RECOVERY_OBSERVATION_DURABLE','retiring','1:idle:-')]
  for label,marker,initial,want_slot in cuts:
   root=h/('cut-'+label);shutil.copytree(ROOT/'packaging',root/'packaging');f=root/'packaging/input-recovery.pl';original=f.read_text();assert original.count(marker)==1
   f.write_text(original.replace(marker,marker+"\n        kill 'KILL',$$;"))
   slot('0:idle:-' if initial=='issued' else '1:revoked-none:'+nonce)
   c=fixture();r=run(c=c,root=root,stage=initial,fence='none')
   check('crash-cut-'+label,r.get('exit')==-signal.SIGKILL and r['locks_free'] and rawslot()==want_slot,r)
   f.write_text(original);r=run(c=c,root=root,op='recover')
   want='refused' if label=='retired-publication' else 'retiring-acknowledged' if initial!='issued' or label=='fence-publication' else 'fenced'
   check('crash-cut-recovery-'+label,status(r)==want and clean(r),r)
  root=h/'aggregate-budget';shutil.copytree(ROOT/'packaging',root/'packaging');f=root/'packaging/input-recovery.pl';src=f.read_text()
  shared=root/'packaging/input-boundary.pl';shared.write_text(shared.read_text().replace('# INPUT_BOUNDARY_TEAM_WAIT',"# INPUT_BOUNDARY_TEAM_WAIT\n    sleep 1.6 unless $s->{fixture_wait}++;"))
  src=src.replace('# RECOVERY_BEFORE_PUBLICATION',"# RECOVERY_BEFORE_PUBLICATION\n        sleep 2;");f.write_text(src)
  slot();r=run(root=root);check('first-lock-and-publication-share-three-seconds',status(r)=='uncertain' and 2.8<r['elapsed']<3.5 and stage(r)=='issued' and clean(r),r)

  for label,marker in [('pre-rename','# INPUT_STORE_BEFORE_COMMIT_CHECK'),('post-rename','# INPUT_STORE_AFTER_RENAME')]:
   root=h/('fault-'+label);shutil.copytree(ROOT/'packaging',root/'packaging');f=root/'packaging/input-file-store.pl';src=f.read_text()
   assert src.count(marker)==1
   fault="\n        die 'fixture final publication fault' if $s->{layout} eq 'ledger' && $v->{seats}{right}{active} && ($v->{seats}{right}{active}{operation}{stage}//'') eq 'fenced';"
   f.write_text(src.replace(marker,marker+fault));slot();r=run(root=root)
   check('publication-failure-'+label,status(r)=='uncertain' and stage(r)==('issued' if label=='pre-rename' else 'fenced') and clean(r),r)
  # A missing reservation durability barrier prohibits all clients.
  root=h/'fault-reservation';shutil.copytree(ROOT/'packaging',root/'packaging');f=root/'packaging/input-file-store.pl';src=f.read_text()
  slot();c=fixture();run(c=c,root=root,op='init')
  f.write_text(src.replace('# INPUT_STORE_AFTER_RENAME',"# INPUT_STORE_AFTER_RENAME\n        die 'fixture reservation sync fault';"))
  r=run(c=c,root=root,op='recover')
  check('uncertain-reservation-never-starts-client',status(r)=='uncertain' and r['clients']==0 and stage(r)=='issued' and clean(r),r)
  check('recovery-sends-no-provider-bytes',not (h/'bytes').exists() or (h/'bytes').read_bytes()==b'')
  compiler=r"""use JSON::PP;require "$ARGV[0]/packaging/input-transport.pl";my $j=JSON::PP->new->utf8;my $a=$j->decode(do{local $/;<STDIN>});my $r;eval {$r=$a->{op} eq 'prepare'?MercuryInput::prepare($a->{scope},$a->{intent}):MercuryInput::consume($a->{scope},$a->{intent},'d'x32);1} or $r={error=>"$@"};print $j->encode($r);"""
  def compile_request(op,intent):
   q=subprocess.run(['perl','-e',compiler,str(ROOT)],input=json.dumps(dict(op=op,intent=intent,scope=scope)),env=env,text=True,capture_output=True,timeout=3)
   assert q.returncode==0,q.stderr
   return json.loads(q.stdout)
  slot();tm('copy-mode','-t',target);before=rawslot();req=compile_request('consume',dict(epoch=0,nonce=nonce,action='keys',values=['-X','cancel']))
  check('option-looking-key-cannot-alter-mode-slot-or-bytes','invalid-keys' in req.get('error','') and rawslot()==before and tm('display-message','-p','-t',target,'#{pane_in_mode}').stdout.strip()=='1' and not (h/'bytes').exists(),req)
  tm('send-keys','-X','-t',target,'cancel')
  slot();r=run();before=rawslot();intent=dict(epoch=0,nonce=nonce,action='text',values=['must never appear'])
  for op in ['prepare','consume']:
   req=compile_request(op,intent)
   q=subprocess.run(['/usr/bin/tmux','-N','-S',str(sock),*req['argv']],input=req['stdin_bytes'],env=env,text=True,capture_output=True,timeout=3)
   check('late-'+op+'-cannot-follow-revocation',q.returncode==0 and rawslot()==before and not (h/'bytes').exists(),q)
  # The next live worker adopts the exited recovery helper before Enter; it
  # cannot retype completed text or give the original episode a new deadline.
  for expired in [False,True]:
   slot();before=(h/'bytes').read_bytes() if (h/'bytes').exists() else b''
   c=fixture();r=run(c=c,deliver=True);check('real-text-before-recovery-'+str(expired),status(r)=='fenced' and active(r)['operation']['fence']['status']=='completed',r)
   wait(lambda:(h/'bytes').exists() and (h/'bytes').read_bytes()==before+b'retained text')
   r=run(c=c,op='recover');check('adopting-helper-retires-completed-text-'+str(expired),status(r)=='retiring-acknowledged' and active(r)['step']=='submit',r)
   if expired:
    end=active(r)['origin']['budget']['deadline']
    while time.monotonic()<end:time.sleep(min(.1,end-time.monotonic()))
   r=run(c=c,op='continue');expected=before+b'retained text'+(b'' if expired else b'\r')
   wait(lambda:(h/'bytes').read_bytes()==expected)
   check('worker-handback-enter-or-partial-'+str(expired),active(r)['owner']['generation']==3 and (active(r)['terminal']['status']=='partial' if expired else r.get('submitted')==1 and active(r)['operation']['step']=='submit') and (h/'bytes').read_bytes()==expected,r)
  (h/'bytes').unlink(missing_ok=True)
  tm('set-option','-w','-t',scope['session']+':'+scope['window'],'remain-on-exit','on');os.kill(scope['process']['pid'],signal.SIGTERM)
  wait(lambda:tm('display-message','-p','-t',target,'#{pane_dead}').stdout.strip()=='1')
  slot('0:completed:'+nonce);r=run();check('retained-dead-pane-fenced',status(r)=='fenced',r)
  r=run(c=Path(r['collab']),op='recover');check('retained-dead-pane-retired',status(r)=='retiring-acknowledged',r)
  tm('respawn-pane','-k','-t',target,'exec /usr/bin/sleep 600');slot();r=run()
  check('respawned-pane-not-retained-target',status(r)=='uncertain' and rawslot()=='0:idle:-' and stage(r)=='issued',r)
  tm('kill-pane','-t',target);slot();r=run()
  check('missing-pane-not-past-no-effect',status(r)=='uncertain' and rawslot()=='0:idle:-' and stage(r)=='issued',r)
 finally:
  os.kill(scope['server']['pid'],signal.SIGCONT)
  tm('kill-server')
 print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
