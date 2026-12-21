"""Reserved-operation execution with actual storage, locks and private inert tmux."""
import copy, fcntl, hashlib, json, os, shlex, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
sys.dont_write_bytecode=True
from input_authority import authority_fixture
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock);use POSIX ();
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-execution.pl";require "$ARGV[0]/packaging/input-recovery.pl";require "$ARGV[0]/packaging/input-request.pl";
 my $app=$ARGV[0];my $c=$a->{collab};my $case=$a->{case}//'good';my $now=sub {clock_gettime(CLOCK_MONOTONIC)};
 my ($k,$kerror)=MercuryRoster::kinds($app);die $kerror unless $k;
 my $open=sub {MercuryChange::open_store($c,'fixture',$k,'exclusive')};my $outer=$open->();
 my $unwrap=sub {my ($r)=@_;die $j->encode($r) unless $r->{status} eq 'ok';return $r->{result}};
 my $self=MercuryInputProcess::sample_self($now->()+1);die $j->encode($self) unless $self->{status} eq 'observed';
 my $clock=$self->{clock}{id};my $worker=MercuryInputState::copy($self->{process});
 $worker->{start}.='1' if $case eq 'worker';$clock='foreign-clock' if $case eq 'clock';
 my $binding={project_id=>'fixture',collaboration=>$outer->{identity}};
 my $l=$unwrap->(MercuryInputStore::with_store($outer,$now->()+3,sub {
  my ($s)=@_;my $v=MercuryInputState::initialize({%$binding,app=>MercuryChange::identity($case eq 'app'?$c:$app)},$a->{scopes},$clock);
  MercuryInputStore::initialize($s,$v);
  for my $n(qw(left right)) {$unwrap->(MercuryInputQueueStore::bootstrap($s,$outer,$n,$now->()+2,$n eq 'left'?'a'x32:'b'x32))}
  return MercuryInputStore::stabilize($s);
 }));
 my $token=MercuryDelivery::capture($outer,$app,'codex','l-one');
 my $provenance=MercuryDelivery::decode_token($token);
 if($case eq 'token') {my $t=MercuryDelivery::decode_token($token);$t->{incarnation}++;$token=MercuryDelivery::encode_token($t)}
 my $t=$now->();my $tuple={participant=>'codex',kind=>'codex',incarnation=>1};
 my $dispatch=$a->{dispatch};my $render=MercuryInputRequestModel::render($dispatch,$provenance);
 my $in='state/inbox/codex/unique.md';mkdir("$c/state/inbox",0700) or die $!;mkdir("$c/state/inbox/codex",0700) or die $!;
 my $bytes=MercuryInputRequestModel::inbox_bytes($dispatch,$provenance);
 open(my $infile,'>:raw',"$c/$in") or die $!;print $infile $bytes;close($infile);chmod(0600,"$c/$in") or die $!;
 my $origin={kind=>'delivery',nonce=>'c'x32,token=>$token,tuple=>$tuple,dispatch=>$dispatch,payload=>MercuryInputRequestModel::wake_payload($provenance,$in),
  budget=>{clock_id=>$clock,started=>$t,deadline=>$t+10},limits=>{text=>2,submit=>3},inbox=>{path=>$in,sha256=>Digest::SHA::sha256_hex($bytes)},row_id=>$a->{queued}?'e'x32:undef};
 if($a->{legacy} || $a->{goal}) {$dispatch={fingerprint=>'d'x64,cap=>'workflow:fixture',transport=>'handoff'};$origin->{dispatch}=$dispatch;$origin->{inbox}=undef;$origin->{payload}=$a->{payload}//'legacy input'}
 if($a->{goal}) {delete @$origin{qw(inbox row_id)};$origin->{kind}='goal-resume';$origin->{payload}='/goal resume';
  $origin->{policy}={enabled=>JSON::PP::true,cooldown=>1,screen_sha256=>'f'x64}}
 my $request={predecessor=>MercuryInputState::handle($l->{value},'right'),origin=>$origin,worker=>$worker,clock=>{id=>$clock,now=>$t}};
 if($a->{queued}) {
  my $item={id=>'e'x32,launch_id=>'l-one',token=>$token,tuple=>$tuple,dispatch=>$dispatch,prompt=>$a->{legacy}?$origin->{payload}:$render->{instruction}};
  $unwrap->(MercuryInputQueueStore::enqueue($outer,'right',$now->()+2,'b'x32,$item,JSON::PP::false));
  $request->{row_id}=$item->{id};$request->{row_sha256}=MercuryInputState::digest($item);
  $unwrap->(MercuryInputQueueBridge::start_queued($outer,'right',$now->()+2,$request));
 }else {$unwrap->(MercuryInputQueueBridge::start_direct($outer,'right',$now->()+2,$request))}
 my $read=sub {open(my $f,'<',"$c/state/live/input-state.json") or die $!;my $v=$j->decode(do{local $/;<$f>});close($f);return $v};
 $l=$unwrap->(MercuryInputStore::with_store($outer,$now->()+2,sub {
  my ($s)=@_;my $l=MercuryInputStore::read_current($s);
  my $event=sub {$l=MercuryInputStore::apply_event($s,'right',MercuryInputState::handle($l->{value},'right'),$_[0])};
  unless($case eq 'unreserved') {$event->({type=>'reserve',nonce=>'1'x32,buffer_nonce=>'2'x32,clock=>{id=>$clock,now=>$now->()}})}
  if($case=~/\A(?:issued|unknown|fenced|retiring)\z/) {
   $event->({type=>'issue',clock=>{id=>$clock,now=>$now->()}});
   $event->({type=>'observe',raw=>'1:revoked-'.($case eq 'unknown'?'admitted':'completed').':'.('1'x32)}) if $case ne 'issued';
   $event->({type=>'retire'}) if $case eq 'retiring';
  }
  if($case eq 'claimed') {$unwrap->(MercuryInputQueueStore::with_queue($outer,'right',$now->()+1,sub {
   my ($q)=@_;my $r=MercuryInputQueueStore::read_current($q);$r->{value}{rows}[0]{stage}='claimed';return MercuryInputQueueStore::publish($q,$r->{identity},$r->{value});
  }))}
  if($case eq 'expired') {
   my $v=$l->{value};my $o=$v->{seats}{right}{active}{origin};$o->{budget}{started}=$t-20;$o->{budget}{deadline}=$t-10;
   $v->{seats}{right}{active}{origin_digest}=MercuryInputState::digest($o);$l=MercuryInputStore::publish($s,$l->{identity},$v);
  }
  return $l;
 }));close($outer->{lock});
 my $handle=MercuryInputState::handle($l->{value},'right');$handle->{revision}-- if $case eq 'handle';$handle->{generation}++ if $case eq 'generation';
 if($case=~/\Amissing-peer(?:-lock)?\z/) {unlink "$c/state/live/input-queue-left.json" or die $!}
 if($case eq 'corrupt-peer') {open(my $f,'>',"$c/state/live/input-queue-left.json") or die $!;print $f 'invalid';close($f)}
 if($case eq 'missing-peer-lock') {unlink "$c/state/live/input-queue-left.lock" or die $!}
 if($a->{cost_queue_bytes}) {
  for my $name(qw(left right)) {
   my $path="$c/state/live/input-queue-$name.json";open(my $f,'<:raw',$path) or die $!;my $q=$j->decode(do{local $/;<$f>});close($f);
   for my $n(scalar(@{$q->{rows}})..63) {
    my $item={id=>sprintf('%032x',$n+1),launch_id=>'l-one',token=>$token,tuple=>$tuple,dispatch=>$dispatch,prompt=>$render->{instruction}};
    push @{$q->{rows}},{item=>$item,stage=>'unclaimed',claim=>undef};
   }
   my @free=grep {$_->{stage} eq 'unclaimed'} @{$q->{rows}};
   my $padding=int(($a->{cost_queue_bytes}-length($j->encode($q)))/@free);die 'queue fixture target too small' if $padding<0;
   $_->{item}{prompt}.=('x'x$padding) for @free;
   MercuryInputQueueModel::validate($q);open($f,'>:raw',$path) or die $!;print $f $j->encode($q);close($f);
  }
 }
 my %decoded_types;
 if($a->{cost_audit}) {
  my $decode=\&MercuryChange::decode;
  no warnings 'redefine';*MercuryChange::decode=sub {
   my $v=$decode->(@_);my $plain=MercuryChange::_decode($_[0]);
   die 'cached record JSON types differ' unless $j->encode($v) eq $j->encode($plain);
   my $kind=$v->{record}//(exists($v->{history})?'team':exists($v->{ready})?'workflow':exists($v->{launches})?'roster-helper':exists($v->{change_id})?($v->{phase} eq 'requested'?'change-origin':'agent-change'):exists($v->{purpose})?'lifecycle':'other');
   $decoded_types{$kind}++;return $v;
  };
 }
 if($case eq 'duplicate-ledger') {
  my $path="$c/state/live/input-state.json";open(my $f,'<:raw',$path) or die $!;my $raw=do{local $/;<$f>};close($f);
  $raw=~s/\A\{/{"schema":1,/ or die 'ledger fixture object';open($f,'>:raw',$path) or die $!;print $f $raw;close($f);
 }
 my $before=$read->();my (@commands,@stages,@lock_checks,@passed_locks,@recovery,@results,@request_checks);my $mutations=0;my $executing=0;my $fired=0;my $request_mutated=0;my ($diagnostic_qualified,$decode_delayed)=(0,0);
 if($a->{decode_timeout}) {
  my $json_decode=\&JSON::PP::decode;no warnings 'redefine';*JSON::PP::decode=sub {
   if($executing && !$decode_delayed && (($a->{decode_timeout} eq 'before') || $diagnostic_qualified)
      && defined($_[1]) && !ref($_[1]) && $_[1]=~/\A\s*\{/) {$decode_delayed=1;sleep 1}
   return $json_decode->(@_);
  };
 }

 my $request_change=sub {
  return if $request_mutated++;my $change=$a->{request_change};my $read_file=sub {open(my $f,'<:raw',$_[0]) or die $!;local $/;my $b=<$f>;close($f);return $b};
  my $write=sub {my($p,$b)=@_;open(my $f,'>:raw',$p) or die $!;print $f $b;close($f)};
  if($change=~/\Asame-(handoff|workflow|project|inbox)\z/) {
   my %paths=(handoff=>"$c/HANDOFF.md",workflow=>"$c/state/workflow.json",project=>"$c/project.md",inbox=>"$c/$in");my $p=$paths{$1};
   $write->("$p.new",$read_file->($p));chmod((stat($p))[2]&07777,"$p.new");rename("$p.new",$p) or die $!;
  }elsif($change eq 'oversize-workflow') {
   $write->("$c/state/workflow.json",'{}'.(' 'x2097151));
  }elsif($change eq 'handoff' || $change eq 'inbox') {
   my $p=$change eq 'handoff'?"$c/HANDOFF.md":"$c/$in";$write->($p,$read_file->($p)."changed\n");
  }elsif($change eq 'receipt' || $change eq 'paused' || $change eq 'complete' || $change eq 'assignment') {
   my $p="$c/state/workflow.json";my $w=$j->decode($read_file->($p));
   if($change eq 'receipt') {$w->{receipts}{codex}=$w->{delivery}{id};$w->{receipt_assignments}{codex}=$dispatch->{assignment}}
   elsif($change eq 'assignment') {my $p="$c/state/team.json";my $v=$j->decode($read_file->($p));$v->{revision}++;$v->{assignment_revision}++;$write->($p,$j->encode($v))}
   else {$w->{task}{status}=$change}
   $w->{revision}++;$write->($p,$j->encode($w));
  }elsif($change eq 'lifecycle') {
   $write->("$c/state/live/shutdown.json",$j->encode({protocol_version=>1,project_id=>'fixture',collab=>$c,launch_id=>'l-old',request_id=>'shutdown-1',purpose=>'shutdown',phase=>'saving',claude_pane=>'%1',codex_pane=>'%2'}));
  }elsif($change eq 'exit') {
   my $p="$c/state/live/exit-preemption.json";$write->($p,$j->encode({schema=>1,record=>'exit-preemption',request_id=>'exit-fixture',origin_digest=>'a'x64,reason=>'team-lock-unavailable',owner=>{request_id=>'exit-fixture',generation=>1,process=>{pid=>101,start=>'retained'}}}));chmod(0600,$p);
  }elsif($change eq 'selected-row') {
   my $p="$c/state/live/input-queue-right.json";my $v=$j->decode($read_file->($p));$v->{rows}[0]{item}{prompt}.=' changed';$write->($p,$j->encode($v));
  }elsif($change eq 'arrival') {
   my $item={id=>'f'x32,launch_id=>'l-one',token=>$token,tuple=>$tuple,dispatch=>$dispatch,prompt=>$render->{instruction}};
   $unwrap->(MercuryInputQueueStore::enqueue($outer,'right',$now->()+1,'b'x32,$item,JSON::PP::false));
  }else {die 'unknown request mutation'}
 };
 my $inspect=\&MercuryInputRequest::active;
 {no warnings 'redefine';*MercuryInputRequest::active=sub {
  my $v=$inspect->(@_);push @request_checks,{stage=>$_[3],commands=>scalar(@commands),mutations=>$mutations,status=>$v->{status}};return $v;
 }}
 my $qualify=\&MercuryInputRuntime::qualify_issue;
 {no warnings 'redefine';*MercuryInputRuntime::qualify_issue=sub {
  my $v=$qualify->(@_);$diagnostic_qualified=1 if $v->{status} eq 'sampled';$request_change->() if ($a->{request_when}//'') eq 'qualified' && $v->{status} eq 'sampled';return $v;
 }}
 my $with_pin=\&MercuryInputServerImage::with_pin;my $pin_calls=0;
 {no warnings 'redefine';*MercuryInputServerImage::with_pin=sub {
  my($p,$end,$cb)=@_;$pin_calls++;return $with_pin->($p,$end,sub {my($image)=@_;$request_change->() if $pin_calls==2 && ($a->{request_when}//'') eq 'prepare';return $cb->($image)});
 }}
 my $real=\&MercuryInput::run_client;
 {no warnings 'redefine';*MercuryInput::run_client=sub {
  my ($r)=@_;if($executing) {
   push @commands,$r->{argv};push @stages,$read->()->{seats}{right}{active}{operation}{stage};
   push @passed_locks,[map {readlink('/proc/'.$$.'/fd/'.fileno($_))//''} @{$r->{locks}}];
   my $pid=fork();defined($pid) or die $!;
   if(!$pid) {
    my $ok=eval {for my $file('team.lock','live/input-state.lock','live/input-queue-left.lock','live/input-queue-right.lock') {
     sysopen(my $f,"$c/state/$file",O_RDWR) or die $!;my $free=flock($f,LOCK_EX|LOCK_NB)?1:0;
     die 'wrong lock lifetime' if $free!=($file=~/queue/?1:0);close($f);
    }1};POSIX::_exit($ok?0:1);
   }
   waitpid($pid,0);push @lock_checks,$?==0?JSON::PP::true:JSON::PP::false;
   my $mutation=grep {$_ eq 'if-shell'||$_ eq 'source-file'} @{$r->{argv}};
   if($mutation) {
    $mutations++;
    die 'fixture prepare threw' if $case eq 'prepare-failure' && $mutations==1;
    if(($case eq 'late-mode' && $mutations==2)||($case eq 'prepare-mode' && $mutations==1)) {system('/usr/bin/tmux','-N','-S',$a->{scopes}{right}{socket}{path},'copy-mode','-t',$a->{scopes}{right}{pane})==0 or die 'mode fixture'}
    sleep($a->{consume_delay}) if $a->{consume_delay} && $mutations==2;
    if($case eq 'slow-consume' && $mutations==2) {sleep 2}
    if($case eq 'slow-every') {sleep .12}
   }

   my $v=$real->($r);
   $request_change->() if $mutation && $mutations==1 && ($a->{request_when}//'') eq 'consume';
   if($mutation && $mutations==2) {
    $v->{output}="ADMITTED\nextra\n" if $case eq 'unexpected-output';
    die 'fixture consume lost return' if $case eq 'lost-return';
    sleep 2 if $case eq 'rc0-expiry';
   }
   return $v;
  }
  return $real->($r);
 }}
 if($case eq 'slow-roster') {my $read=\&MercuryInputRequest::observe;no warnings 'redefine';
  *MercuryInputRequest::observe=sub {my $v=$read->(@_);sleep 2 if $_[2] eq 'team.json' && (caller)[0] eq 'MercuryInputRuntime';return $v};
 }
 my $stable=\&MercuryInputStore::stabilize;
 if($case=~/\A(?:bare|changed-stable)\z/) {no warnings 'redefine';*MercuryInputStore::stabilize=sub {
  my $r=$stable->(@_);delete $r->{durable} if $case eq 'bare';$r->{identity}{sha256}='0'x64 if $case eq 'changed-stable';return $r;
 }}
 if($case eq 'faulted-queue') {my $q=\&MercuryInputRuntime::qualify_issue;no warnings 'redefine';*MercuryInputRuntime::qualify_issue=sub {
  my $r=$q->(@_);MercuryInputQueueStore::with_queue($outer,'left',$now->()+1,sub {die 'faulted queue callback'});return $r;
 }}
 if($case eq 'leaked-queue') {my $image=\&MercuryInputServerImage::with_pin;my $calls=0;no warnings 'redefine';*MercuryInputServerImage::with_pin=sub {
  my ($p,$end,$cb)=@_;$calls++;return $image->($p,$end,sub {my ($i)=@_;return $cb->($i) unless $calls==2;
   return $unwrap->(MercuryInputQueueStore::with_queue($outer,'left',$end,sub {$cb->($i)}));
  });
 }}
 if($case eq 'slow-process') {my $p=\&MercuryInputProcess::sample_self;no warnings 'redefine';*MercuryInputProcess::sample_self=sub {sleep 2;$p->(@_)}}
 my @initial=glob('/proc/'.$$.'/fd/*');my $cwd=Cwd::getcwd();my $start=$now->();
 my ($store,$error,$borrowed,$escaped);my $end=$start+($a->{remaining}//3);my $holder;
 if($case eq 'slow-team') {
  pipe(my $rd,my $wr) or die $!;$holder=fork();defined($holder) or die $!;
  if(!$holder) {close($rd);my $o=$open->();print $wr 'R';close($wr);sleep($a->{lock_delay}//.23);close($o->{lock});POSIX::_exit(0)}
  close($wr);sysread($rd,my $ready,1);close($rd);
 }
 local $SIG{ALRM}=($a->{handler}//'') eq 'default'?'DEFAULT':($a->{handler}//'') eq 'ignore'?'IGNORE':sub {$fired++;die 'outer alarm'};
 alarm($a->{outer}) if $a->{outer};
 eval {
  $outer=$open->();
  my $method=$case eq 'creating'?\&MercuryInputStore::with_store:\&MercuryInputStore::with_existing_store;
  $store=$method->($outer,$end,sub {
   my ($s)=@_;$escaped=$s;
   my $invoke=sub {
    local $ENV{MERCURY_AGENT}='codex' if $case eq 'bound';$executing=1;
    $request_change->() if ($a->{request_when}//'') eq 'before';
    my $r=MercuryInputExecution::execute_reserved($case eq 'forged'?{%$s}:$s,'right',$handle,$a->{pin});
    $executing=0;push @results,$r;return $r;
   };
   flock($s->{team},LOCK_SH) if $case eq 'shared-team';flock($s->{lock},LOCK_SH) if $case eq 'shared-input';
   flock($s->{lock},LOCK_UN) if $case eq 'unheld-input';$s->{deadline}+=50 if $case eq 'renewed-deadline';
   if($case eq 'replaced-input') {rename("$c/state/live/input-state.lock","$c/state/live/old.lock") or die $!;sysopen(my $f,"$c/state/live/input-state.lock",O_CREAT|O_EXCL|O_RDWR,0600) or die $!;close($f)}
   if($case eq 'nested-queue') {MercuryInputQueueStore::with_queue($outer,'left',$end,sub {$invoke->()})}
   elsif($case eq 'fork') {
    pipe(my $rd,my $wr) or die $!;my $pid=fork();defined($pid) or die $!;
    if(!$pid) {close($rd);my $v=$invoke->();print $wr $j->encode($v);close($wr);POSIX::_exit(0)}
    close($wr);push @results,$j->decode(do{local $/;<$rd>});close($rd);waitpid($pid,0);
   }else {$invoke->()}
   if($case eq 'reentry') {$handle=MercuryInputState::handle($read->(),'right');$invoke->()}
   $borrowed=defined(fileno($s->{team})) && defined(fileno($s->{lock}))?JSON::PP::true:JSON::PP::false;
   return 1;
  });1;
 } or $error=$@;
 close($outer->{lock}) if $outer && defined(fileno($outer->{lock}));alarm(0);waitpid($holder,0) if $holder;
 if($case eq 'closed') {push @results,MercuryInputExecution::execute_reserved($escaped,'right',$handle,$a->{pin})}
 my $cycle_boundary;
 if($a->{cycle} && @results && $results[0]{status} eq 'pending-reconciliation') {
  for(1..2) {my $v=$read->();push @recovery,MercuryInputRecovery::recover_once($binding,'right',MercuryInputState::handle($v,'right'),$a->{pin},$now->()+3)}
  $outer=$open->();
  $cycle_boundary=MercuryInputStore::with_existing_store($outer,$now->()+3,sub {
   my ($s)=@_;my $v=$read->();
   $l=MercuryInputStore::apply_event($s,'right',MercuryInputState::handle($v,'right'),{type=>'reserve',nonce=>'3'x32,buffer_nonce=>'4'x32,clock=>{id=>$clock,now=>$now->()}});
   if($a->{submit_change}) {$a->{request_change}=$a->{submit_change};$request_change->()}
   $executing=1;push @results,MercuryInputExecution::execute_reserved($s,'right',MercuryInputState::handle($l->{value},'right'),$a->{pin});$executing=0;return 1;
  });close($outer->{lock});
  $unwrap->($cycle_boundary) unless $a->{submit_change};
  if($results[-1]{status} eq 'pending-reconciliation') {for(1..2) {my $v=$read->();push @recovery,MercuryInputRecovery::recover_once($binding,'right',MercuryInputState::handle($v,'right'),$a->{pin},$now->()+3)}}
 }
 my @final=glob('/proc/'.$$.'/fd/*');
 $out={store=>$store,error=>$error,results=>\@results,recovery=>\@recovery,before=>$before,value=>$read->(),commands=>\@commands,
  stages=>\@stages,lock_checks=>\@lock_checks,passed_locks=>\@passed_locks,mutations=>$mutations,borrowed_valid=>$borrowed,
  fd_delta=>@final-@initial,cwd_same=>Cwd::getcwd() eq $cwd?JSON::PP::true:JSON::PP::false,elapsed=>$now->()-$start,fired=>$fired,request_checks=>\@request_checks,request_mutated=>$request_mutated,cycle_boundary=>$cycle_boundary,pin_calls=>$pin_calls,decode_delayed=>$decode_delayed,decoded_types=>\%decoded_types};
 1;
} or $out={fixture_error=>"$@"};print $j->encode($out);
'''
PROBE=r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);
require "$ARGV[0]/packaging/input-server-image.pl";my $j=JSON::PP->new->canonical;my $a=$j->decode(do{local $/;<STDIN>});
my $r=MercuryInputProcess::sample($a->{pid},clock_gettime(CLOCK_MONOTONIC)+1);
if($a->{image}) {$r=MercuryInputServerImage::capture($r->{process},clock_gettime(CLOCK_MONOTONIC)+1)}
print $j->encode($r);
'''
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-1000:],flush=True)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
with tempfile.TemporaryDirectory(prefix='mercury-execution-') as td:
 h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',TERM='xterm-256color',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 load=subprocess.run(['perl','-e','require $ARGV[0];',str(ROOT/'packaging/input-execution.pl')],env=env,capture_output=True,text=True)
 check('standalone-execution-module-loads',load.returncode==0,load.stderr)
 if load.returncode:print(f'{passed} passed; {failed} failed');raise SystemExit(1)
 if sys.platform!='linux':print(f'{passed} passed; {failed} failed');raise SystemExit(0)
 sock=h/'private.sock'
 def tm(*args):return subprocess.run(['/usr/bin/tmux','-N','-S',str(sock),*args],env=env,capture_output=True,text=True,timeout=3)
 def probe(pid,image=False):return json.loads(subprocess.run(['perl','-e',PROBE,str(ROOT)],input=json.dumps(dict(pid=pid,image=image)),env=env,capture_output=True,text=True,timeout=3).stdout)
 def meta(p):
  r=tm('display-message','-p','-t',p,'#{pid}|#{session_id}|#{session_created}|#{window_id}|#{pane_id}|#{pane_pid}')
  assert r.returncode==0,r.stderr
  server,session,created,window,pane,pid=r.stdout.strip().split('|');st=sock.stat()
  return dict(project_id='fixture',launch_id='l-one',seat='right',socket=dict(path=str(sock),device=st.st_dev,inode=st.st_ino),server=probe(int(server))['process'],session=session,created=int(created),window=window,pane=pane,process=probe(int(pid))['process'])
 binary=h/'tmux-copy';shutil.copy2('/usr/bin/tmux',binary);binary.chmod(0o700)
 receiver=h/'receiver.py';receiver.write_text('''import os,sys,tty
from pathlib import Path
root=Path(sys.argv[1]);tty.setraw(0);(root/'ready').touch()
while True:
 data=os.read(0,8192)
 if not data:break
 with (root/'bytes').open('ab') as f:f.write(data)
''')
 def wait(pred):
  end=time.monotonic()+2
  while not pred() and time.monotonic()<end:time.sleep(.005)
  assert pred()
 r=subprocess.run([str(binary),'-f','/dev/null','-S',str(sock),'new-session','-d','-s','fixture','-P','-F','#{pane_id}','exec /usr/bin/sleep 600'],env=env,capture_output=True,text=True,timeout=3);assert r.returncode==0,r.stderr
 p1=r.stdout.strip();p2=tm('split-window','-d','-t',p1,'-P','-F','#{pane_id}','exec '+shlex.join(['/usr/bin/python3','-u',str(receiver),td])).stdout.strip();wait((h/'ready').exists)
 scope=meta(p2);other=meta(p1);other['seat']='left';scopes=dict(left=other,right=scope);pin=probe(scope['server']['pid'],True)['pin']
 option='@mercury-input-'+digest(scope)[:32];target=scope['session']+':'+scope['window']+'.'+scope['pane'];serial=0
 def slot(value='0:idle:-'):
  r=tm('set-option','-t',scope['session'],option,value);assert r.returncode==0,r.stderr
 def rawslot():return tm('show-options','-qv','-t',scope['session'],option).stdout.rstrip('\n')
 def bytes_received():return (h/'bytes').read_bytes() if (h/'bytes').exists() else b''
 def run(case='good',queued=False,root=ROOT,scope_map=None,image_pin=None,**kw):
  global serial
  serial+=1;c=h/('case-'+str(serial))/'fixture';(c/'state/live').mkdir(parents=True,mode=0o700);(c/'state/team.lock').touch(mode=0o600)
  dispatch=authority_fixture(c,route=kw.pop('route','handoff'))
  history=kw.pop('cost_history_bytes',0);launches=kw.pop('cost_launches',0);terminal=kw.pop('cost_terminal',False)
  if history or launches:
   path=c/'state/team.json';v=json.loads(path.read_text())
   if history:
    entry=dict(revision=2,author='operator',action='set',phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned')
    n=max(0,(history-len(json.dumps(v).encode())-64)//(len(json.dumps(entry,separators=(',',':')).encode())+4))
    v['history']=[dict(entry,revision=i+2) for i in range(n)];v['revision']=n+2
    while len(json.dumps(v,separators=(',',':')).encode())>history:v['history'].pop()
   if launches:v['roster']['launches']=[f'l-prior-{i:08}' for i in range(launches)]+['l-one']
   path.write_text(json.dumps(v,separators=(',',':')))
  if terminal:
   t=json.loads((c/'state/team.json').read_text());identity=lambda p:dict(path=str(p),device=p.stat().st_dev,inode=p.stat().st_ino)
   original=dict(schema=1,revision=1,change_id='change-fixture',project_id='fixture',collaboration=identity(c),source_app=identity(root),launch_id='l-fixture',seat='left',original_tuple=t['roster']['seats']['left'],staying_tuple=t['roster']['seats']['right'],target=dict(participant='antigravity',kind='antigravity'),operator_request='fixture change',authority=dict(roster_revision=1,team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=5),admission={k:'a'*64 for k in ['team','workflow','handoff','claims','plan','lifecycle','runtime']},phase='requested',attempts=[],current_attempt=None,conflict=None)
   origin=c/'state/agent-changes/change-fixture/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(original))
   current=copy.deepcopy(original);current.update(revision=2,phase='refused',outcome=dict(reason='fixture terminal',reservation_state='none'));(c/'state/agent-change.json').write_text(json.dumps(current))
   (c/'state/live/shutdown.json').write_text(json.dumps(dict(protocol_version=1,project_id='fixture',collab=str(c),launch_id='l-old',request_id='shutdown-1',purpose='shutdown',phase='complete',claude_pane='%1',codex_pane='%2')))
  before=bytes_received()
  r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(collab=str(c),dispatch=dispatch,case=case,scopes=scope_map or scopes,pin=image_pin or pin,queued=queued,**kw)),env=env,text=True,capture_output=True,timeout=20 if history else 8)
  result=json.loads(r.stdout) if r.returncode==0 else dict(fixture_error=r.stderr,exit=r.returncode)
  result['stderr']=r.stderr;result['collab']=str(c);result['bytes']=bytes_received()[len(before):]
  if 'value' not in result and (c/'state/live/input-state.json').exists():result['value']=json.loads((c/'state/live/input-state.json').read_text())
  locks_free=True
  for file in ['team.lock','live/input-state.lock','live/input-queue-left.lock','live/input-queue-right.lock']:
   path=c/'state'/file
   if path.exists():
    with path.open('r+') as f:
     try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
     except BlockingIOError:locks_free=False
  result['locks_free']=locks_free;return result
 def result(r):return (r.get('results') or [{}])[0]
 def status(r):return result(r).get('status') or r.get('store',{}).get('status')
 def active(r):return r.get('value',{}).get('seats',{}).get('right',{}).get('active') or {}
 def stage(r):return (active(r).get('operation') or {}).get('stage')
 def wake(r):return r.get('before',{}).get('seats',{}).get('right',{}).get('active',{}).get('origin',{}).get('payload','').encode()
 def clean(r):return r.get('fd_delta')==0 and r.get('cwd_same') and r.get('locks_free') and not r.get('stderr')
 def detail(r):
  d={k:v for k,v in r.items() if k not in ['before','value','commands','stages','passed_locks','bytes']}
  d['results']=[{k:v for k,v in z.items() if k!='receipt'} for z in d.get('results',[])]
  return d
 try:
  slot();r=run();check('reserved-operation-executes-once',status(r)=='pending-reconciliation' and r['bytes']==wake(r) and r.get('mutations')==2,detail(r))
  if status(r)!='pending-reconciliation':print(f'{passed} passed; {failed} failed');raise SystemExit(1)
  check('client-success-remains-issued',stage(r)=='issued' and result(r).get('admission')=='admitted' and result(r).get('authority')=='none',detail(r))
  check('issued-receipt-durable',result(r).get('receipt',{}).get('durable') is True,detail(r))
  check('issued-before-every-native-client',bool(r['stages']) and set(r['stages'])=={'issued'},detail(r))
  check('all-clients-have-team-input-held-and-queues-free',bool(r['lock_checks']) and all(r['lock_checks']),detail(r))
  check('mutating-clients-inherit-ordered-descriptions',all(any('team.lock' in p for p in group) and any('input-state.lock' in p for p in group) for cmd,group in zip(r['commands'],r['passed_locks']) if 'if-shell' in cmd or 'source-file' in cmd),detail(r))
  check('borrowed-locks-valid-then-closed-by-caller',r.get('borrowed_valid') is True and clean(r),detail(r))
  check('no-buffer-or-clear-route',all(not any(v in cmd for v in ['set-buffer','paste-buffer','delete-buffer','C-u','Escape']) for cmd in r['commands']))
  checks=r.get('request_checks',[]);check('four-fresh-internal-request-checks',len(checks)==4 and [x['stage'] for x in checks]==['reserved','issued','issued','issued'] and [x['mutations'] for x in checks]==[0,0,0,1] and all(x['status']=='current' for x in checks),detail(r))
  for point,remaining in [('before',.2),('after',.6)]:
   slot();r=run(decode_timeout=point,remaining=remaining);reason=result(r).get('reason') or r.get('store',{}).get('reason','')
   check('valid-decode-timeout-classification-'+point,status(r)==('refused' if point=='before' else 'uncertain') and stage(r)==('reserved' if point=='before' else 'issued') and r.get('decode_delayed')==1 and 'deadline' in reason,detail(r))
   check('valid-decode-timeout-cleanup-'+point,r['bytes']==b'' and r.get('mutations')==0 and clean(r) and r.get('elapsed',9)<1,detail(r))
  late=h/'late-diagnostic-app'
  for directory in ['packaging','bin']:shutil.copytree(ROOT/directory,late/directory)
  f=late/'packaging/input-execution.pl';v=f.read_text();needle='} or $error=$@;\n        alarm(0);';assert v.count(needle)==1
  f.write_text(v.replace(needle,'} or $error=$@;\n        $SIG{ALRM}->(q(ALRM)); # fixture: signal after body exit\n        alarm(0);'))
  for case,wanted in [('duplicate-ledger','refused'),('corrupt-peer','uncertain')]:
   slot();r=run(case,root=late);reason=result(r).get('reason','')
   check('late-decode-error-owner-first-'+case,status(r)==wanted and reason.startswith('input-execution: execution-deadline; caught: ') and ('duplicate' if case=='duplicate-ledger' else 'invalid') in reason,detail(r))
   check('late-decode-error-retains-stage-'+case,stage(r)==('reserved' if wanted=='refused' else 'issued') and r['bytes']==b'' and r.get('mutations')==0 and clean(r),detail(r))
  slot();r=run(root=late)
  check('late-success-remains-uncertain-after-native-effect',status(r)=='uncertain' and stage(r)=='issued' and r.get('mutations')==2 and r['bytes']==wake(r) and result(r).get('reason','').startswith('input-execution: execution-deadline'),detail(r))
  check('late-success-cleanup-keeps-receipt',result(r).get('receipt',{}).get('durable') is True and clean(r),detail(r))
  slot();r=run(root=late,request_when='before',request_change='oversize-workflow');reason=result(r).get('reason','')
  check('late-execution-keeps-request-detail',status(r)=='refused' and reason.startswith('input-execution: execution-deadline; caught: ') and all(x in reason for x in ['request-record-too-large','record=state/workflow.json','bytes=2097153','limit=2097152']) and r['bytes']==b'' and clean(r),detail(r))
  for opts in [dict(cost_queue_bytes=524000),dict(cost_queue_bytes=524000,cost_history_bytes=262144),dict(cost_launches=6000)]:
   slot();r=run(queued=True,**opts)
   check('large-current-state-'+str(opts),status(r)=='pending-reconciliation' and r['bytes']==wake(r) and len(r.get('request_checks',[]))==4 and clean(r),detail(r))
  slot();r=run(queued=True,cost_terminal=True,cost_audit=True)
  kinds={'input-state','input-queue','team','workflow','agent-change','change-origin','lifecycle'}
  check('actual-record-types-on-cached-and-fresh-decodes',status(r)=='pending-reconciliation' and r['bytes']==wake(r) and kinds.issubset(r.get('decoded_types',{})) and clean(r),detail(r))
  for when in ['before','qualified']:
   slot();r=run(request_when=when,request_change='oversize-workflow');reason=result(r).get('reason','')
   check('execution-preserves-named-size-error-'+when,status(r)==('refused' if when=='before' else 'uncertain') and all(s in reason for s in ['request-record-too-large','record=state/workflow.json','bytes=2097153','limit=2097152']) and r['bytes']==b'' and r.get('mutations')==0 and clean(r),detail(r))
  slot();r=run('reentry');check('fresh-issued-handle-cannot-resend',r.get('mutations')==2 and r['bytes']==wake(r) and len(r.get('results',[]))==2 and r['results'][1]['status']=='refused',detail(r))
  for case in ['forged','creating','fork','nested-queue','shared-team','shared-input','unheld-input','replaced-input','renewed-deadline','worker','clock','app','handle','generation','bound','expired','unreserved','issued','unknown','fenced','retiring','token']:
   slot();r=run(case);check('pre-client-refusal-'+case,status(r)=='refused' and not r.get('commands') and r['bytes']==b'',detail(r))
   check('cleanup-'+case,clean(r),detail(r))
  slot();r=run('closed');check('closed-context-refuses',len(r.get('results',[]))==2 and r['results'][1]['status']=='refused',detail(r))
  wrong=copy.deepcopy(pin);wrong['image']['inode']+=1
  slot();r=run(image_pin=wrong);check('changed-image-never-prepares',stage(r)=='issued' and r.get('mutations')==0 and r['bytes']==b'',detail(r))
  wrong=copy.deepcopy(pin);wrong['server']['start']+='1'
  slot();r=run(image_pin=wrong);check('pin-scope-refuses-before-issue',status(r)=='refused' and stage(r)=='reserved' and not r.get('commands'),detail(r))
  for case in ['bare','changed-stable','missing-peer','missing-peer-lock','corrupt-peer','faulted-queue','leaked-queue','prepare-failure','slow-roster']:
   slot();r=run(case);check('post-issue-failure-'+case,stage(r)=='issued' and status(r)=='uncertain' and r.get('mutations',0)<2 and r['bytes']==b'',detail(r))
   check('post-issue-cleanup-'+case,clean(r),detail(r))
  for case in ['bare','changed-stable']:
   slot();r=run(case);check('unstable-issue-starts-no-subprocess-'+case,not r.get('commands'),detail(r))
  for case in ['late-mode','prepare-mode']:
   slot();r=run(case);check('mode-after-qualify-'+case,status(r)=='pending-reconciliation' and result(r).get('admission')=='refused' and stage(r)=='issued' and r['bytes']==b'',detail(r));tm('send-keys','-t',target,'-X','cancel')
  for case in ['unexpected-output','lost-return','rc0-expiry']:
   slot();r=run(case,remaining=.7);check('uncertain-native-return-'+case,status(r)=='uncertain' and stage(r)=='issued' and r['bytes']==wake(r),detail(r))
   check('uncertain-native-cleanup-'+case,clean(r),detail(r))
  for handler in ['ignore','throw']:
   slot();r=run('slow-consume',remaining=.5,outer=.18,handler=handler)
   check('inherited-alarm-'+handler,stage(r)=='issued' and r['elapsed']<.65 and r['bytes']==b'' and r['locks_free'],detail(r))
  slot();r=run('slow-process',remaining=.15);check('pre-issue-deadline',stage(r)=='reserved' and r['elapsed']<.5 and not r.get('commands') and clean(r),detail(r))
  slot();r=run('slow-team',remaining=.28);check('outer-lock-wait-consumes-original-budget',r['elapsed']<.55 and r['locks_free'] and stage(r) in ['reserved','issued'],detail(r))
  slot();r=run('slow-team',lock_delay=1.8,consume_delay=2);check('first-lock-and-last-client-share-three-seconds',2.8<r['elapsed']<3.6 and stage(r)=='issued' and r.get('mutations')==2 and r['bytes']==b'' and clean(r),detail(r))
  for queued in [False,True]:
   slot();r=run(queued=queued,cycle=True);expected=wake(r)+b'\r'
   check('text-recover-enter-recover-'+str(queued),r['bytes']==expected and active(r).get('terminal',{}).get('status')=='transport-completed' and len(r.get('recovery',[]))==4,detail(r))
   if queued:
    q=json.loads((Path(r['collab'])/'state/live/input-queue-right.json').read_text());check('native-result-does-not-finish-queue',len(q['rows'])==1 and q['rows'][0]['stage']=='associated',q)
  for opts in [dict(goal=True),dict(legacy=True),dict(legacy=True,queued=True)]:
   slot();r=run(**opts);check('legacy-or-goal-cannot-issue-'+str(opts),status(r)=='refused' and stage(r)=='reserved' and r['value']==r['before'] and not r.get('commands') and r['bytes']==b'',detail(r))

  slot();r=run('claimed',queued=True);check('claimed-row-refuses-before-issue',status(r)=='refused' and stage(r)=='reserved' and r.get('mutations')==0 and r['bytes']==b'',detail(r))
  for label,setup,undo in [
   ('mode',lambda:tm('copy-mode','-t',target),lambda:tm('send-keys','-X','-t',target,'cancel')),
   ('group',lambda:tm('new-session','-d','-t',scope['session'],'-s','viewer'),lambda:tm('kill-session','-t','viewer')),
   ('hook',lambda:tm('set-hook','-t',scope['session'],'after-display-message','display-message side-effect'),lambda:tm('set-hook','-u','-t',scope['session'],'after-display-message')),
   ('shadow',lambda:tm('set-option','-p','-t',target,option,'shadow'),lambda:tm('set-option','-pu','-t',target,option))]:
   slot();setup()
   try:r=run();check('qualifier-gate-'+label,status(r)=='uncertain' and stage(r)=='issued' and r.get('mutations')==0 and r['bytes']==b'',detail(r))
   finally:undo()
  for label,marker,want in [('before-rename','# INPUT_STORE_BEFORE_COMMIT_CHECK','reserved'),('after-rename','# INPUT_STORE_AFTER_RENAME','issued'),('directory-sync','# INPUT_STORE_DIR_SYNC','issued')]:
   root=h/('fault-'+label);shutil.copytree(ROOT/'packaging',root/'packaging');shutil.copytree(ROOT/'bin',root/'bin');f=root/'packaging/input-file-store.pl';code=f.read_text();assert code.count(marker)==1
   f.write_text(code.replace(marker,marker+"\n        die 'fixture issued storage fault' if $s->{layout} eq 'ledger' && $v->{seats}{right}{active} && ($v->{seats}{right}{active}{operation}{stage}//'') eq 'issued';"))
   slot();r=run(root=root);check('publication-fault-'+label,stage(r)==want and status(r)=='uncertain' and not r.get('commands') and r['bytes']==b'' and clean(r),detail(r))

  existing=r"""use strict;use warnings;use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);
require "$ARGV[0]/packaging/input-execution.pl";require "$ARGV[0]/packaging/input-recovery.pl";
my $j=JSON::PP->new->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $now=sub{clock_gettime(CLOCK_MONOTONIC)};
my $c=$a->{collab};my $read=sub{open(my $f,'<',"$c/state/live/input-state.json") or die $!;my $v=$j->decode(do{local $/;<$f>});close($f);return $v};
my $calls=0;my $real=\&MercuryInput::run_client;{no warnings 'redefine';*MercuryInput::run_client=sub{$calls++;$real->(@_)}}
my $r;if($a->{op} eq 'execute') {
my $o=MercuryChange::open_store($c,'fixture',{},'exclusive');$r=MercuryInputStore::with_existing_store($o,$now->()+3,sub{my ($s)=@_;MercuryInputExecution::execute_reserved($s,'right',MercuryInputState::handle($read->(),'right'),$a->{pin})});close($o->{lock});
}else {$r=MercuryInputRecovery::recover_once({project_id=>'fixture',collaboration=>MercuryChange::identity($c)},'right',MercuryInputState::handle($read->(),'right'),$a->{pin},$now->()+3)}
print $j->encode({result=>$r,value=>$read->(),clients=>$calls});"""
  def resume(c,root,op='recover'):
   q=subprocess.run(['perl','-e',existing,str(root)],input=json.dumps(dict(collab=str(c),pin=pin,op=op)),env=env,text=True,capture_output=True,timeout=4)
   assert q.returncode==0,q.stderr
   return json.loads(q.stdout)
  # REQUEST_EXECUTION_CONTROLS
  for route in ['handoff','workflow-ask','workflow-continue','workflow-ownership','assignment','competition']:
   for queued in [False,True]:
    slot();r=run(route=route,queued=queued)
    check('actual-route-executes-'+route+'-'+str(queued),status(r)=='pending-reconciliation' and r['bytes']==wake(r) and len(r.get('request_checks',[]))==4 and clean(r),detail(r))
  for change in ['receipt','assignment','paused','complete','handoff','inbox','lifecycle','exit']:
   slot();r=run(request_when='before',request_change=change)
   check('actual-request-pre-issue-refusal-'+change,status(r)=='refused' and r['value']==r['before'] and not r.get('commands') and r['bytes']==b'' and r.get('request_mutated')==1 and clean(r),detail(r))
  for when,want_mutations,want_checks in [('qualified',0,2),('prepare',0,3),('consume',1,4)]:
   for change in ['receipt','handoff','inbox','lifecycle','exit','selected-row','same-handoff','same-workflow','same-project','same-inbox']:
    slot();r=run(queued=True,request_when=when,request_change=change)
    check('fresh-request-refusal-'+when+'-'+change,status(r)=='uncertain' and stage(r)=='issued' and r.get('mutations')==want_mutations and len(r.get('request_checks',[]))==want_checks and r.get('request_mutated')==1 and r.get('pin_calls')==(1 if when=='qualified' else 2) and r['bytes']==b'' and clean(r),detail(r))
    if change.startswith('same-'):check('same-byte-comparison-'+when+'-'+change,(result(r).get('reason') or '').find('request-observations-changed')>=0 and r['request_checks'][-1]['status']=='current',detail(r))
    if when=='consume' and change=='receipt':
     c=Path(r['collab']);re=resume(c,ROOT);check('request-refusal-separate-recovery-fences',re['result']['status']=='fenced',re['result'])
     re=resume(c,ROOT);check('request-refusal-separate-recovery-retires-without-refund',re['result']['status']=='retiring-acknowledged' and re['value']['seats']['right']['active']['issued']==active(r)['issued'] and re['value']['seats']['right']['active']['attempts']==active(r)['attempts'],re['result'])
   slot();r=run(queued=True,request_when=when,request_change='arrival')
   q=json.loads((Path(r['collab'])/'state/live/input-queue-right.json').read_text())
   check('unrelated-arrival-preserves-execution-'+when,status(r)=='pending-reconciliation' and r['bytes']==wake(r) and len(r.get('request_checks',[]))==4 and len(q['rows'])==2 and clean(r),detail(r))
  for queued in [False,True]:
   for change in ['receipt','inbox','lifecycle']:
    slot();r=run(queued=queued,cycle=True,submit_change=change)
    check('changed-request-blocks-enter-'+str(queued)+'-'+change,len(r.get('results',[]))==2 and r['results'][1]['status']=='refused' and r.get('cycle_boundary',{}).get('status')=='uncertain' and stage(r)=='reserved' and active(r)['step']=='submit' and active(r)['issued']['submit']==0 and r.get('mutations')==2 and r['bytes']==wake(r) and clean(r),detail(r))
  # REQUEST_EXECUTION_CONTROLS_END
  cuts=[('issued',"            my $sample=MercuryInputRuntime::qualify_issue",False),
        ('prepared',"                my $raw=$send->(MercuryInput::consume",False),
        ('consumed','                $raw eq "ADMITTED\\n"',True)]
  for label,marker,delivered in cuts:
   root=h/('cut-'+label);shutil.copytree(ROOT/'packaging',root/'packaging');shutil.copytree(ROOT/'bin',root/'bin');f=root/'packaging/input-execution.pl';code=f.read_text();assert code.count(marker)==1
   f.write_text(code.replace(marker,"            kill 'KILL',$$;\n"+marker));slot();r=run(root=root)
   expected_payload=active(r).get('origin',{}).get('payload','').encode()
   check('crash-cut-'+label,r.get('exit')==-signal.SIGKILL and stage(r)=='issued' and r['locks_free'] and r['bytes']==(expected_payload if delivered else b''),detail(r))
   f.write_text(code);c=Path(r['collab']);re=resume(c,root,'execute');check('new-helper-cannot-reissue-'+label,re['clients']==0 and re['result']['status']=='refused',re['result'])
   re=resume(c,root);check('crash-recovery-fence-'+label,re['result']['status']=='fenced',re['result'].get('reason'))
   re=resume(c,root);check('crash-recovery-retire-'+label,re['result']['status']=='retiring-acknowledged' and re['value']['seats']['right']['active']['step']==('submit' if delivered else 'text'),re['result'].get('reason'))

  # Widen a real supervised child's pre-setsid setup window in a scratch copy.
  # Outer timer delivery must happen only after that child has been reaped.
  for handler in ['throw','ignore','default']:
   root=h/('setup-'+handler);shutil.copytree(ROOT/'packaging',root/'packaging');shutil.copytree(ROOT/'bin',root/'bin')
   f=root/'packaging/input-transport.pl';code=f.read_text();anchor='        setsid()>=0 or POSIX::_exit(127);';assert code.count(anchor)==1
   marker=h/('child-'+handler)
   f.write_text(code.replace(anchor,'        open(my $notice,">'+str(marker)+'") or POSIX::_exit(126);print $notice $$;close $notice;sleep 30;\n'+anchor))
   slot();r=run(root=root,outer=.16,handler=handler)
   child=int(marker.read_text()) if marker.exists() else None
   check('outer-alarm-cleans-starting-child-'+handler,child is not None and not Path('/proc',str(child)).exists() and r['locks_free'] and stage(r)=='issued' and r['bytes']==b'' and (r.get('exit')==-signal.SIGALRM if handler=='default' else clean(r)),detail(r))
  for payload in ['quotes ; {} \\ - leading ☃','x'*65536]:
   slot();r=run(payload=payload,legacy=True);check('arbitrary-inline-input-refused-'+str(len(payload)),status(r)=='refused' and r['bytes']==b'' and stage(r)=='reserved' and not r.get('commands'),detail(r))
 finally:
  os.kill(scope['server']['pid'],signal.SIGCONT);tm('kill-server')
 print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
