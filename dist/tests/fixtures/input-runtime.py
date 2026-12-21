"""Issued runtime qualification with actual stores and private inert tmux panes."""
import copy, fcntl, hashlib, json, os, shlex, shutil, signal, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-runtime.pl";
 my $app=$ARGV[0];my ($k,$error)=MercuryRoster::kinds($app);die $error unless $k;
 my $outer=MercuryChange::open_store($a->{collab},'fixture',$k,'exclusive');
 my $end=clock_gettime(CLOCK_MONOTONIC)+3;
 my $self=MercuryInputProcess::sample_self($end);die $j->encode($self) unless $self->{status} eq 'observed';
 my $clock=$self->{clock}{id};my $worker=$self->{process};
 $worker->{start}.='1' if $a->{case} eq 'worker';$clock='foreign-clock' if $a->{case} eq 'clock';
 my $app_id=MercuryChange::identity($a->{case} eq 'app'?$a->{collab}:$app);
 my $unwrap=sub {my ($r)=@_;die $j->encode($r) unless $r->{status} eq 'ok';return $r->{result}};
 my $l=$unwrap->(MercuryInputStore::with_store($outer,$end,sub {
  my ($s)=@_;my $v=MercuryInputState::initialize({project_id=>'fixture',collaboration=>$outer->{identity},app=>$app_id},$a->{scopes},$clock);
  MercuryInputStore::initialize($s,$v);
  for my $name(qw(left right)) {$unwrap->(MercuryInputQueueStore::bootstrap($s,$outer,$name,$end,$name eq 'left'?'a'x32:'b'x32))}
  return MercuryInputStore::stabilize($s);
 }));
 my $token=MercuryDelivery::capture($outer,$app,'codex','l-one');
 if($a->{case} eq 'token') {my $t=MercuryDelivery::decode_token($token);$t->{incarnation}++;$token=MercuryDelivery::encode_token($t)}
 my $now=clock_gettime(CLOCK_MONOTONIC);my $tuple={participant=>'codex',kind=>'codex',incarnation=>1};
 my $dispatch={fingerprint=>'d'x64,cap=>'workflow:fixture',transport=>'handoff'};
 my $item={id=>'e'x32,launch_id=>'l-one',token=>$token,tuple=>$tuple,dispatch=>$dispatch,prompt=>'fixture'};
 my $origin={kind=>'delivery',nonce=>'c'x32,token=>$token,tuple=>$tuple,dispatch=>$dispatch,payload=>'fixture',
  budget=>{clock_id=>$clock,started=>$now,deadline=>$now+10},limits=>{text=>2,submit=>3},inbox=>undef,row_id=>$a->{queued}?'e'x32:undef};
 my $request={predecessor=>MercuryInputState::handle($l->{value},'right'),origin=>$origin,worker=>$worker,clock=>{id=>$clock,now=>$now}};
 if($a->{queued}) {
  $unwrap->(MercuryInputQueueStore::enqueue($outer,'right',$end,'b'x32,$item,JSON::PP::false));
  $request->{row_id}=$item->{id};$request->{row_sha256}=MercuryInputState::digest($item);
  $unwrap->(MercuryInputQueueBridge::start_queued($outer,'right',$end,$request));
 }else {$unwrap->(MercuryInputQueueBridge::start_direct($outer,'right',$end,$request))}
 if($a->{case} eq 'arrivals') {
  $item=MercuryInputState::copy($item);$item->{id}='f'x32;
  $unwrap->(MercuryInputQueueStore::enqueue($outer,'right',$end,'b'x32,$item,JSON::PP::false));
 }
 my $fd_count=sub {my @f=glob('/proc/'.$$.'/fd/*');scalar @f};my $count=0;my @commands;my $fired=0;my $before;my $metadata=0;
 my $original=\&MercuryInput::run_client;
 {no warnings 'redefine';*MercuryInput::run_client=sub {
  my ($r)=@_;if($r->{argv}[-1] eq '--compact' && $r->{argv}[-2] eq 'roster-peek') {
   die 'canonical helper output budget changed' unless ($r->{output_limit}//0)==2097152;

  }else {die 'native client output limit widened' if exists($r->{output_limit});$count++;push @commands,$r->{argv}}
  sleep .12 if $a->{case} eq 'slow-queries';
  my $result=$original->($r);
  if(grep {$_ eq 'display-message'} @{$r->{argv}}) {
   $metadata++;
   $result->{output}="malformed\n" if $a->{case} eq 'metadata';
   $result->{output}=~s/3\.5a/3.4/ if $a->{case} eq 'version';
   my %groups=('group-inconsistent'=>['0','2'],'group-missing-size'=>['1',''],'group-zero-size'=>['1','0'],'group-flag'=>['2','1']);
   if(my $g=$groups{$a->{case}}) {my @f=split /\|/,$result->{output};@f[8,9]=@$g;$result->{output}=join('|',@f)}
   my %modes=('mode-inconsistent'=>['0','copy-mode'],'mode-missing-name'=>['1',''],'mode-flag'=>['2','copy-mode'],'mode-empty-flag'=>['',''],'mode-future'=>['1','future-mode']);
   if(my $m=$modes{$a->{case}}) {my @f=split /\|/,$result->{output};@f[10,11]=@$m;$result->{output}=join('|',@f)}
   if($a->{case} eq 'late-mode' && $metadata==1) {
    system('/usr/bin/tmux','-N','-S',$a->{scopes}{right}{socket}{path},'copy-mode','-t',$a->{scopes}{right}{pane})==0 or die 'late mode failed';
   }
   if($a->{case} eq 'late-group' && $metadata==1) {
    system('/usr/bin/tmux','-N','-S',$a->{scopes}{right}{socket}{path},'new-session','-d','-t',$a->{scopes}{right}{session},'-s','late-viewer')==0 or die 'late fixture group failed';
   }
   if($a->{case} eq 'changed-ledger' && $metadata==2) {
    my $path="$a->{collab}/state/live/input-state.json";
    open(my $f,'<',$path) or die $!;my $v=$j->decode(do{local $/;<$f>});close($f);
    $v->{revision}++;$v->{seats}{right}{revision}++;$v->{seats}{right}{active}{owner}{generation}++;
    open($f,'>',$path) or die $!;print $f $j->encode($v);close($f);
   }
  }
  if((grep {$_ eq 'show-hooks'} @{$r->{argv}}) && $a->{case}=~/\A(?:unknown-hook|malformed-hook)\z/) {
   $result->{output}=$a->{case} eq 'unknown-hook'?"future-hook[0] secret-command\n":"not a hook\n";
  }
  return $result;
 }}
 my $runtime_store=$a->{case} eq 'creating'?\&MercuryInputStore::with_store:\&MercuryInputStore::with_existing_store;
 my ($escaped,$observed);my $r=$runtime_store->($outer,$end,sub {
  my ($s)=@_;$escaped=$s;my $l=MercuryInputStore::read_current($s);
  my $event=sub {my ($e)=@_;$l=MercuryInputStore::apply_event($s,'right',MercuryInputState::handle($l->{value},'right'),$e)};
  $event->({type=>'reserve',nonce=>'1'x32,buffer_nonce=>'2'x32,clock=>{id=>$clock,now=>clock_gettime(CLOCK_MONOTONIC)}}) unless $a->{case} eq 'unreserved';
  $event->({type=>'issue',clock=>{id=>$clock,now=>clock_gettime(CLOCK_MONOTONIC)}}) unless $a->{case}=~/\A(?:unreserved|unissued)\z/;
  if($a->{case} eq 'bare') {no warnings 'redefine';*MercuryInputStore::stabilize=sub {MercuryInputStore::read_current($_[0])}}
  if($a->{case}=~/\Amissing-peer(?:-lock)?\z/) {unlink "$a->{collab}/state/live/input-queue-left.json" or die $!}
  if($a->{case} eq 'missing-peer-lock') {unlink "$a->{collab}/state/live/input-queue-left.lock" or die $!}
  if($a->{case} eq 'claimed') {
   $unwrap->(MercuryInputQueueStore::with_queue($outer,'right',$end,sub {
    my ($q)=@_;my $r=MercuryInputQueueStore::read_current($q);$r->{value}{rows}[0]{stage}='claimed';
    return MercuryInputQueueStore::publish($q,$r->{identity},$r->{value});
   }));
  }
  if($a->{case} eq 'episode-budget') {
   my $v=MercuryInputState::copy($l->{value});my $o=$v->{seats}{right}{active}{origin};
   $o->{budget}{deadline}=clock_gettime(CLOCK_MONOTONIC)+.015;$o->{budget}{started}=$o->{budget}{deadline}-10;
   $v->{seats}{right}{active}{origin_digest}=MercuryInputState::digest($o);
   $l=MercuryInputStore::publish($s,$l->{identity},$v);
  }
  my $handle=MercuryInputState::handle($l->{value},'right');
  $handle->{generation}++ if $a->{case} eq 'generation';$handle->{revision}-- if $a->{case} eq 'handle';
  $handle->{sequence}="$handle->{sequence}" if $a->{case} eq 'string-sequence';
  $handle->{generation}=JSON::PP::true if $a->{case} eq 'boolean-generation';
  $before=$l->{identity}{sha256};my $fds=$fd_count->();my $started=clock_gettime(CLOCK_MONOTONIC);my ($sample,$error);
  local $SIG{ALRM}=sub {$fired++;die "fixture-outer-deadline\n"};
  local $ENV{MERCURY_AGENT}='codex' if $a->{case} eq 'bound';
  # Replacing the storage timer here is a fixture only; the product inherits its caller's timer.
  alarm($a->{outer}) if $a->{outer};
  if($a->{case} eq 'slow-roster') {
   require "$app/packaging/input-request.pl";my $read=\&MercuryInputRequest::observe;no warnings 'redefine';
   *MercuryInputRequest::observe=sub {sleep 2 if $_[2] eq 'team.json';$read->(@_)};
  }
  if($a->{case} eq 'slow-process') {
   my $real=\&MercuryInputProcess::sample_self;no warnings 'redefine';
   *MercuryInputProcess::sample_self=sub {sleep 2;$real->(@_)};
  }
  if($a->{case} eq 'slow-storage') {
   my $real=\&MercuryInputStore::read_current;no warnings 'redefine';
   *MercuryInputStore::read_current=sub {sleep 2;$real->(@_)};
  }
  if($a->{stop}) {kill 'STOP',$a->{pin}{server}{pid}}
  eval {
   if($a->{case} eq 'fork') {
    pipe(my $rd,my $wr) or die $!;my $pid=fork();defined($pid) or die $!;
    if(!$pid) {close($rd);print $wr $j->encode(MercuryInputRuntime::qualify_issue($s,'right',$handle,$a->{pin}));close($wr);POSIX::_exit(0)}
    close($wr);$sample=$j->decode(do{local $/;<$rd>});close($rd);waitpid($pid,0);
   }else {$sample=MercuryInputRuntime::qualify_issue($a->{case} eq 'forged'?{%$s}:$s,'right',$handle,$a->{pin})}
   1;
  } or $error=$@;
  kill 'CONT',$a->{pin}{server}{pid} if $a->{stop};
  my $left=alarm(0);
  open(my $f,'<',"$a->{collab}/state/live/input-state.json") or die $!;my $raw=do{local $/;<$f>};close($f);
  $observed={sample=>$sample,error=>$error,fired=>$fired,alarm_left=>$left,elapsed=>clock_gettime(CLOCK_MONOTONIC)-$started,
   fd_delta=>$fd_count->()-$fds,unchanged=>Digest::SHA::sha256_hex($raw) eq $before?JSON::PP::true:JSON::PP::false};
  return $observed;
 });
 if($a->{case} eq 'closed') {$r={status=>'ok',result=>{sample=>MercuryInputRuntime::qualify_issue($escaped,'right',{},$a->{pin})}}}
 close($outer->{lock});$out={store=>$r,observed=>$observed,clients=>$count,commands=>\@commands,
  peer_lock_exists=>-e "$a->{collab}/state/live/input-queue-left.lock"?JSON::PP::true:JSON::PP::false};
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
with tempfile.TemporaryDirectory(prefix='mercury-runtime-') as td:
 h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',TERM='xterm-256color',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 load=subprocess.run(['perl','-e','require $ARGV[0];',str(ROOT/'packaging/input-runtime.pl')],env=env,capture_output=True,text=True)
 check('standalone-runtime-module-loads',load.returncode==0,load.stderr)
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
 receiver=h/'receiver.py';receiver.write_text('''import os,signal,sys,time,tty
from pathlib import Path
root=Path(sys.argv[1]);tty.setraw(0);(root/'ready').touch()
while not (root/'fork').exists():time.sleep(.005)
r,w=os.pipe();pid=os.fork()
if pid==0:
 os.close(r);os.setpgid(0,0);os.write(w,b'R');os.close(w)
 while os.tcgetpgrp(0)!=os.getpgrp():time.sleep(.001)
 while True:
  data=os.read(0,8192)
  if not data:break
  with (root/'received').open('ab') as f:f.write(data)
else:
 os.close(w);os.read(r,1);os.close(r);signal.signal(signal.SIGTTOU,signal.SIG_IGN)
 os.tcsetpgrp(0,pid);(root/'foreground').write_text(str(pid));os.waitpid(pid,0)
''')
 def wait(pred):
  end=time.monotonic()+2
  while not pred() and time.monotonic()<end:time.sleep(.005)
  assert pred()
 r=subprocess.run([str(binary),'-f','/dev/null','-S',str(sock),'new-session','-d','-s','fixture','-P','-F','#{pane_id}','exec /usr/bin/sleep 240'],env=env,capture_output=True,text=True,timeout=3);assert r.returncode==0,r.stderr
 p1=r.stdout.strip();p2=tm('split-window','-d','-t',p1,'-P','-F','#{pane_id}','exec '+shlex.join(['/usr/bin/python3','-u',str(receiver),td])).stdout.strip();wait((h/'ready').exists)
 scope=meta(p2);other=meta(p1);other['seat']='left';scopes=dict(left=other,right=scope);pin=probe(scope['server']['pid'],True)['pin']
 option='@mercury-input-'+digest(scope)[:32]
 def slot(value='0:idle:-'):
  r=tm('set-option','-t',scope['session'],option,value);assert r.returncode==0,r.stderr
 slot();serial=0
 def run(case='good',queued=False,scope_map=None,image_pin=None,**kw):
  global serial
  serial+=1;c=h/('case-'+str(serial))/'fixture';(c/'state/live').mkdir(parents=True,mode=0o700);(c/'state/team.lock').touch(mode=0o600)
  roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant='codex',kind='codex',incarnation=1)),known=[dict(participant='claude-code',kind='claude'),dict(participant='codex',kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-one',launches=['l-one'],binding=dict(mode='strict',since_launch='l-one',since_roster_revision=1))
  team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead='codex',reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
  workflow=dict(protocol_version=1,project_id='fixture',revision=0,launch='l-one',ready={},receipts={},asked=0,continued=0,standing_lead='unassigned',task=None)
  for name,value in [('team',team),('workflow',workflow)]: (c/'state'/f'{name}.json').write_text(json.dumps(value))
  (c/'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nstate: ready\n\n')
  r=subprocess.run(['perl','-e',DRIVER,str(ROOT)],input=json.dumps(dict(collab=str(c),case=case,scopes=scope_map or scopes,pin=image_pin or pin,queued=queued,**kw)),env=env,text=True,capture_output=True,timeout=6)
  result=json.loads(r.stdout) if r.returncode==0 else dict(fixture_error=r.stderr,exit=r.returncode)
  locks_free=True
  for name in ['team.lock','live/input-state.lock','live/input-queue-left.lock','live/input-queue-right.lock']:
   path=c/'state'/name
   if path.exists():
    with path.open('r+') as f:
     try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
     except BlockingIOError:locks_free=False
  result['locks_free']=locks_free
  return result
 def body(r):return r.get('store',{}).get('result') or r.get('observed') or {}
 def sample(r):return body(r).get('sample') or {}
 def refused(r):return sample(r).get('status')=='unavailable'
 try:
  r=run();check('actual-issued-runtime-sampled',sample(r).get('status')=='sampled',r)
  if sample(r).get('status')!='sampled':print(f'{passed} passed; {failed} failed');raise SystemExit(1)
  check('sample-does-not-authorize-input',sample(r).get('authority')=='none' and sample(r).get('durable') is False and 'input_ready' not in json.dumps(r) and 'observation_only' not in sample(r),r)
  check('sample-preserves-issued-ledger-and-slot',body(r).get('unchanged') and tm('show-options','-qv','-t',scope['session'],option).stdout=='0:idle:-\n',r)
  check('sample-closes-descriptors-and-locks',body(r).get('fd_delta')==0 and r['locks_free'],r)
  check('sample-only-runs-finite-queries',all(any(x in cmd for x in ['-V','show-hooks','show-options','display-message']) and not any(x in cmd for x in ['send-keys','set-option','paste-buffer']) for cmd in r['commands']),r)
  for case in ['forged','fork','bound','worker','clock','app','token','unreserved','unissued','bare','missing-peer','generation','handle','string-sequence','boolean-generation']:
   r=run(case);check('prequery-refusal-'+case,refused(r) and r.get('clients')==0 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  r=run('closed');check('closed-context-refuses',refused(r),r)
  r=run('missing-peer-lock');check('missing-initialized-queue-never-recreates-lock',refused(r) and r.get('clients')==0 and r.get('peer_lock_exists') is False,r)
  for case in ['good','arrivals','claimed']:
   r=run(case,queued=True);check('associated-queue-'+case,(refused(r) and r.get('clients')==0) if case=='claimed' else sample(r).get('status')=='sampled',r)
   if case=='claimed':check('nested-queue-failure-poisons-outer-store',r.get('store',{}).get('status')=='uncertain' and body(r).get('unchanged') and r['locks_free'],r)
  for case in ['metadata','version','unknown-hook','malformed-hook','group-inconsistent','group-missing-size','group-zero-size','group-flag','mode-inconsistent','mode-missing-name','mode-flag','mode-empty-flag']:
   r=run(case);check('invalid-native-observation-refuses-'+case,refused(r) and body(r).get('unchanged') and body(r).get('fd_delta')==0,r)
  target=scope['session']+':'+scope['window']+'.'+scope['pane']
  controls=[subprocess.Popen(['/usr/bin/tmux','-C','-N','-S',str(sock),'attach-session','-f','ignore-size','-t',scope['session']],env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) for _ in range(2)]
  try:
   wait(lambda:len(tm('list-clients','-F','#{client_name}').stdout.splitlines())==2)
   tm('new-window','-d','-t',scope['session'],'exec /usr/bin/sleep 60');tm('set-buffer','-b','one','ONE');tm('set-buffer','-b','two','TWO')
   for label,args in [('copy',['copy-mode']),('scroll',['copy-mode','-u']),('clock',['clock-mode']),('tree',['choose-tree']),('buffer',['choose-buffer']),('client',['choose-client']),('view',['run-shell','printf "VIEW\\n"'])]:
    assert tm(args[0],'-t',target,*args[1:]).returncode==0
    mode_before=tm('display-message','-p','-t',target,'#{pane_in_mode}|#{pane_mode}').stdout
    assert mode_before.startswith('1|'),mode_before
    try:
     r=run();check('actual-sampler-named-modal-refusal-'+label,refused(r) and sample(r).get('reason')=='input-pane-in-mode' and body(r).get('unchanged') and body(r).get('fd_delta')==0 and r['locks_free'] and tm('display-message','-p','-t',target,'#{pane_in_mode}|#{pane_mode}').stdout==mode_before,r)
    finally:tm('copy-mode','-q','-t',target)
  finally:
   for child in controls:
    if child.poll() is None:child.terminate()
    child.wait(timeout=2);child.stdin.close()
  r=run('mode-future');check('unknown-mode-name-is-not-allowlisted',refused(r) and sample(r).get('reason')=='input-pane-in-mode',r)
  try:
   r=run('late-mode');check('actual-sampler-second-read-mode-refuses',refused(r) and sample(r).get('reason')=='input-pane-in-mode' and body(r).get('unchanged'),r)
  finally:tm('copy-mode','-q','-t',target)
  r=run('changed-ledger');check('final-ledger-change-refuses-sample',refused(r) and 'issued-ledger-changed' in sample(r).get('detail','') and body(r).get('unchanged') is False,r)
  for name,args in [('global-session',['-g']),('global-window',['-gw']),('session',['-t',scope['session']]),('window',['-w','-t',scope['window']]),('pane',['-p','-t',scope['pane']])]:
   hook='after-display-message' if name in ['global-session','session'] else 'pane-died'
   assert tm('set-hook',*args,hook,'set-option -g @fixture-hook secret-command').returncode==0
   try:
    r=run();detail=sample(r).get('detail','')
    check('hook-refuses-before-affected-query-'+name,refused(r) and name in detail and hook in detail and 'secret-command' not in detail and not any('display-message' in c or 'show-options' in c for c in r.get('commands',[])),r)
   finally:tm('set-hook','-u',*args,hook)
  for name,args in [('global-session',['-g']),('global-window',['-gw']),('window',['-w','-t',scope['window']]),('pane',['-p','-t',scope['pane']])]:
   assert tm('set-option',*args,option,'shadow').returncode==0
   try:r=run();check('slot-shadow-refuses-'+name,refused(r) and name in sample(r).get('detail',''),r)
   finally:tm('set-option','-u',*args,option)
  for raw in [None,'bad','1:idle:-','0:prepared:'+'1'*32,'0:completed:'+'3'*32]:
   if raw is None:tm('set-option','-u','-t',scope['session'],option)
   else:slot(raw)
   r=run();check('own-slot-never-reset-'+str(raw),refused(r) and tm('show-options','-qv','-t',scope['session'],option).stdout==('' if raw is None else raw+'\n'),r)
  slot()
  alias=h/'alias.sock';alias.symlink_to(sock)
  for name,mutate in [('socket-alias',lambda s:s['socket'].update(path=str(alias))),('socket-inode',lambda s:s['socket'].update(inode=s['socket']['inode']+1)),('pane-start',lambda s:s['process'].update(start=s['process']['start']+'1')),('launch',lambda s:s.update(launch_id='l-old'))]:
   wrong=copy.deepcopy(scopes);mutate(wrong['right']);r=run(scope_map=wrong)
   check('physical-binding-refuses-'+name,refused(r) and body(r).get('unchanged') and r['locks_free'],r)
  wrong=copy.deepcopy(pin);wrong['image']['inode']+=1;r=run(image_pin=wrong);check('wrong-server-image-refuses',refused(r),r)
  replacement=h/'replacement';shutil.copy2('/bin/true',replacement);os.replace(replacement,binary)
  r=run();check('running-image-survives-path-replacement',sample(r).get('status')=='sampled',r)
  binary.unlink();r=run();check('running-image-survives-path-deletion',sample(r).get('status')=='sampled',r)
  h.chmod(0o755)
  try:r=run();check('nonprivate-socket-parent-refuses',refused(r) and r.get('clients')==0,r)
  finally:h.chmod(0o700)
  r=tm('new-session','-d','-s','linked','exec /usr/bin/sleep 240');assert r.returncode==0,r.stderr
  assert tm('link-window','-s',scope['window'],'-t','linked:9').returncode==0
  try:
   check('native-linked-window-control',tm('display-message','-p','-t',scope['pane'],'#{window_linked}').stdout=='1\n')
   r=run();check('linked-window-refuses',refused(r) and 'linked' in sample(r).get('detail',''),r)
  finally:tm('unlink-window','-t','linked:9');tm('kill-session','-t','linked')
  r=tm('new-session','-d','-t',scope['session'],'-s','grouped-viewer','-P','-F','#{session_id}');assert r.returncode==0,r.stderr
  viewer=r.stdout.strip();assert viewer.startswith('$'),viewer
  try:
   grouped=tm('display-message','-p','-t',scope['pane'],'#{window_linked}|#{session_grouped}|#{session_group_size}|#{session_id}').stdout.strip().split('|')
   check('native-grouped-view-is-not-window-linked',grouped[:3]==['0','1','2'] and grouped[3]!=scope['session'],grouped)
   assert tm('set-hook','-t',viewer,'after-display-message','set-option -g @fixture-group-effect viewer').returncode==0
   tm('set-option','-g','@fixture-group-effect','before')
   r=run();detail=sample(r).get('detail','')
   check('grouped-view-has-actionable-diagnostic',refused(r) and 'input-session-grouped' in detail and 'plain tmux attach-session' in detail and 'Remove the grouped viewer session' in detail,r)
   check('group-check-does-not-run-viewer-session-hook',tm('show-options','-qv','-g','@fixture-group-effect').stdout=='before\n',r)
   check('group-refusal-preserves-issued-state-and-slot',body(r).get('unchanged') and body(r).get('fd_delta')==0 and r['locks_free'] and tm('show-options','-qv','-t',scope['session'],option).stdout=='0:idle:-\n',r)
  finally:tm('kill-session','-t',viewer)
  check('native-one-member-group-persists',tm('display-message','-p','-t',scope['pane'],'#{session_grouped}|#{session_group_size}|#{session_id}').stdout=='1|1|'+scope['session']+'\n')
  r=run();check('removing-fixture-group-restores-sampling',sample(r).get('status')=='sampled',r)
  try:
   r=run('late-group');check('group-appearing-during-sample-refuses',refused(r) and 'input-session-grouped' in sample(r).get('detail','') and body(r).get('unchanged') and body(r).get('fd_delta')==0,r)
  finally:tm('kill-session','-t','late-viewer')
  command_before=tm('display-message','-p','-t',scope['pane'],'#{pane_current_command}').stdout
  (h/'fork').touch();wait((h/'foreground').exists);child=int((h/'foreground').read_text())
  fields=Path('/proc',str(scope['process']['pid']),'stat').read_text().rsplit(')',1)[1].split()
  check('native-foreground-diversion-preserves-pane-identity',int(fields[5])==child and child!=scope['process']['pid'] and meta(scope['pane'])==scope and command_before==tm('display-message','-p','-t',scope['pane'],'#{pane_current_command}').stdout)
  tm('send-keys','-t',scope['pane'],'-l','--','native-control');wait(lambda:(h/'received').exists() and b'native-control' in (h/'received').read_bytes())
  check('native-foreground-child-receives-control',b'native-control' in (h/'received').read_bytes())
  received=(h/'received').read_bytes();r=run()
  check('foreground-sample-never-means-input-readiness',sample(r).get('status')=='sampled' and sample(r).get('authority')=='none' and 'input_ready' not in json.dumps(r) and (h/'received').read_bytes()==received,r)
  for case in ['slow-process','slow-storage','slow-roster']:
   r=run(case,outer=.06);check('earlier-alarm-cleans-'+case,body(r).get('fired')==1 and body(r).get('elapsed',9)<.6 and body(r).get('fd_delta')==0 and r['locks_free'] and r.get('clients')==0,r)
  r=run(stop=True,outer=.08);check('stopped-server-shares-outer-deadline',body(r).get('fired')==1 and body(r).get('elapsed',9)<.7 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  r=run(stop=True);check('stopped-server-one-second-cap',refused(r) and body(r).get('elapsed',9)<1.5 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  r=run('slow-queries');check('sequential-queries-cannot-renew-sample-budget',refused(r) and body(r).get('elapsed',9)<1.4 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  r=run('episode-budget');check('original-episode-expiry-bounds-sample',refused(r) and body(r).get('elapsed',9)<.5 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  r=run(outer=.8);check('future-outer-expiry-preserved',sample(r).get('status')=='sampled' and 0<body(r).get('alarm_left',0)<.8 and body(r).get('fired')==0,r)
  assert tm('set-option','-w','-t',scope['window'],'remain-on-exit','on').returncode==0
  os.kill(child,signal.SIGTERM);time.sleep(.05);r=run();check('retained-dead-pane-refuses',refused(r),r)
  assert tm('respawn-pane','-k','-t',scope['pane'],'exec /usr/bin/sleep 240').returncode==0
  r=run();check('same-pane-respawn-refuses-old-process',refused(r),r)
 finally:
  os.kill(pin['server']['pid'],signal.SIGCONT)
  tm('kill-server')
print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
