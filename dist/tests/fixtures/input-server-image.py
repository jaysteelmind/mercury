"""Native server executable lifetime; private servers and inert receivers only."""
import copy,fcntl,json,os,shutil,signal,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do {local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-process.pl";
 my $end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//1);
 if($a->{op} eq 'process') {$out=MercuryInputProcess::sample($a->{pid},$end)}
 else {
  require "$ARGV[0]/packaging/input-server-image.pl";
  my @locks;for(@{$a->{locks}//[]}){open(my $f,'+<',$_) or die $!;flock($f,2) or die $!;push @locks,$f}
  my $count=sub {my @fds=glob('/proc/'.$$.'/fd/*');return scalar @fds};my $before=$count->();my $fired=0;
  local $SIG{ALRM}=sub {$fired++;die "outer-image-deadline\n" if $a->{throw_alarm}};
  alarm($a->{outer}) if $a->{outer};my $escaped;my $callback=0;my ($error,$client);
  eval {
   if($a->{op} eq 'capture') {$out=MercuryInputServerImage::capture($a->{server},$end)}
   elsif($a->{op} eq 'with') {
    $out=MercuryInputServerImage::with_pin($a->{pin},$end,sub {
     my ($s)=@_;$callback++;$escaped=$s if $a->{escape};
     if($a->{fork}) {
      pipe(my $r,my $w) or die $!;my $pid=fork();defined($pid) or die $!;
      if(!$pid) {close($r);my $error;eval {MercuryInputServerImage::client($s,$a->{socket},$a->{command},[]);1} or $error=$@;
       print $w $error//'unexpected-success';close($w);POSIX::_exit(0)}
      close($w);my $error=do{local $/;<$r>};close($r);waitpid($pid,0);return {child_error=>$error};
     }
     sleep($a->{delay}) if $a->{delay};die "image-callback-test\n" if $a->{die};
     $client=MercuryInputServerImage::client($s,$a->{socket},$a->{command},\@locks,$a->{stdin_bytes});return $client;
    });
   }else {die 'unknown fixture operation'}
   1;
  } or $error=$@;
  my $escaped_error;
  if($escaped) {eval {MercuryInputServerImage::client($escaped,$a->{socket},$a->{command},[]);1} or $escaped_error=$@}
  my $left=alarm(0);
  $out={value=>$out,error=>$error,client=>$client,callback=>$callback,escaped_error=>$escaped_error,
   fired=>$fired,alarm_left=>$left,fd_delta=>$count->()-$before};
 }
 1;
} or $out={fixture_error=>"$@"};print $j->encode($out);
'''
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-800:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-server-image-') as td:
 h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',TERM='xterm-256color',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 def run(op,root=ROOT,**kw):
  r=subprocess.run(['/usr/bin/perl','-e',DRIVER,str(root)],input=json.dumps(dict(op=op,**kw)),env=env,text=True,capture_output=True,timeout=4)
  return json.loads(r.stdout) if r.returncode==0 else dict(fixture_error=r.stderr,exit=r.returncode)
 def value(r):return r.get('value') or {}
 if sys.platform!='linux':
  r=run('capture',server=dict(pid=1,start='unqualified'))
  check('unsupported-platform-refuses',value(r).get('status')=='unavailable' and 'platform-unqualified' in value(r).get('detail',''),r)
  print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
 sock=h/'private.sock';binary=h/'tmux-copy';shutil.copy2('/usr/bin/tmux',binary);binary.chmod(0o700)
 def tm(*args):return subprocess.run(['/usr/bin/tmux','-N','-S',str(sock),*args],env=env,text=True,capture_output=True,timeout=3)
 r=subprocess.run([str(binary),'-f','/dev/null','-S',str(sock),'new-session','-d','-s','fixture','-P','-F','#{pane_id}','exec /usr/bin/sleep 60'],env=env,text=True,capture_output=True,timeout=3)
 assert r.returncode==0,r.stderr
 pane=r.stdout.strip();server=int(tm('display-message','-p','-t',pane,'#{pid}').stdout.strip());stopped=False
 try:
  identity=run('process',pid=server)['process'];r=run('capture',server=identity)
  check('image-module-captures-actual-server',value(r).get('status')=='observed',r)
  if value(r).get('status')!='observed':print(f'{passed} passed; {failed} failed');raise SystemExit(1)
  pin=r['value']['pin'];command=['display-message','-p','-t',pane,'#{pid}']
  def with_pin(p=pin,**kw):return run('with',pin=p,socket=str(sock),command=command,**kw)
  check('image-pin-has-exact-process-and-version',pin['server']==identity and pin['version']=='3.5a' and pin['image']['inode']==os.stat('/proc/'+str(server)+'/exe').st_ino,pin)
  check('image-capture-is-nonauthoritative-and-closes-descriptors',value(r).get('observation_only') is True and value(r).get('durable') is False and r.get('fd_delta')==0 and 'input_ready' not in json.dumps(r),r)
  r=with_pin();check('pinned-client-queries-private-server',value(r).get('status')=='ok' and value(r).get('result',{}).get('output','').strip()==str(server) and r.get('fd_delta')==0,r)
  check('client-wrapper-does-not-claim-readonly-or-authority',value(r).get('authority')=='none' and value(r).get('durable') is False and 'observation_only' not in value(r) and 'input_ready' not in json.dumps(r),r)
  r=run('with',pin=pin,socket=str(sock),command=['source-file','-t',pane,'-'],stdin_bytes='display-message -p -t '+pane+' IMAGE_STDIN\n')
  check('pinned-image-client-forwards-bounded-stdin',value(r).get('status')=='ok' and value(r).get('result',{}).get('output')=='IMAGE_STDIN\n' and r.get('fd_delta')==0,r)
  for payload in ['x'*(384*1024+1),123]:
   r=run('with',pin=pin,socket=str(sock),command=['source-file','-t',pane,'-'],stdin_bytes=payload)
   check('pinned-image-rejects-invalid-stdin',value(r).get('status')=='unavailable' and 'invalid-client-stdin' in value(r).get('detail','') and r.get('fd_delta')==0,r)
  r=with_pin(fork=True);check('forked-helper-cannot-use-parent-image-context','closed-or-foreign-image-context' in value(r).get('result',{}).get('child_error','') and r.get('fd_delta')==0,r)
  r=with_pin(escape=True);check('escaped-image-context-cannot-start-client','closed-or-foreign-image-context' in (r.get('escaped_error') or '') and r.get('fd_delta')==0,r)
  r=with_pin(die=True);check('callback-exception-closes-image',value(r).get('status')=='unavailable' and 'image-callback-test' in value(r).get('detail','') and r.get('fd_delta')==0,r)
  other=subprocess.Popen(['/usr/bin/sleep','60'],env=env)
  try:
   foreign=run('process',pid=other.pid)['process'];r=run('capture',server=foreign)
   check('actual-unqualified-image-version-refuses',value(r).get('status')=='unavailable' and 'unqualified-server-image-version' in value(r).get('detail','') and r.get('fd_delta')==0,r)
  finally:other.terminate();other.wait(timeout=2)
  for label,mutate in [
   ('server-start',lambda p:p['server'].update(start=p['server']['start']+'1')),
   ('image-inode',lambda p:p['image'].update(inode=p['image']['inode']+1)),
   ('image-size',lambda p:p['image'].update(size=p['image']['size']+1)),
   ('image-mode',lambda p:p['image'].update(mode=p['image']['mode']^1)),
   ('clock',lambda p:p.update(clock_id='foreign-clock')),
   ('version',lambda p:p.update(version='3.4')),
   ('string-inode',lambda p:p['image'].update(inode=str(p['image']['inode']))),
   ('boolean-pid',lambda p:p['server'].update(pid=True)),
   ('extra-field',lambda p:p.update(ready=True))]:
   wrong=copy.deepcopy(pin);mutate(wrong);r=with_pin(wrong)
   check('bad-pin-refuses-before-callback-'+label,value(r).get('status')=='unavailable' and r.get('callback')==0 and r.get('fd_delta')==0,r)
  for pid in [0,-1,'1',True]:
   wrong=dict(pid=pid,start=identity['start']);r=run('capture',server=wrong)
   check('invalid-server-identity-refuses-'+repr(pid),value(r).get('status')=='unavailable' and r.get('fd_delta')==0,r)
  r=with_pin(remaining=-1);check('expired-boundary-starts-no-client',value(r).get('status')=='unavailable' and r.get('callback')==0 and r.get('fd_delta')==0,r)
  r=with_pin(outer=.7);check('future-outer-timer-preserved',value(r).get('status')=='ok' and r.get('fired')==0 and .3<r.get('alarm_left',0)<.7,r)
  started=time.monotonic();r=with_pin(delay=2,remaining=.08)
  check('callback-does-not-extend-image-deadline',value(r).get('status')=='unavailable' and time.monotonic()-started<.5 and r.get('fd_delta')==0,r)
  started=time.monotonic();r=with_pin(delay=2,remaining=.8,outer=.06,throw_alarm=True)
  check('inherited-throw-runs-after-image-cleanup','outer-image-deadline' in (r.get('error') or '') and time.monotonic()-started<.5 and r.get('fd_delta')==0 and r.get('fired')==1,r)
  # Deletion changes link count/ctime, not the running executable image.
  old_inode=binary.stat().st_ino;replacement=h/'replacement';shutil.copy2('/usr/bin/tmux',replacement);replacement.chmod(0o700);os.replace(replacement,binary)
  r=with_pin();check('disk-upgrade-keeps-original-server-image',binary.stat().st_ino!=old_inode and value(r).get('status')=='ok' and value(r)['result']['output'].strip()==str(server),r)
  fresh=run('capture',server=identity);check('recapture-after-upgrade-keeps-same-pin',value(fresh).get('pin')==pin and fresh.get('fd_delta')==0,fresh)
  binary.unlink();r=with_pin();check('deleted-path-keeps-pinned-client-working',not binary.exists() and value(r).get('status')=='ok' and r.get('fd_delta')==0,r)
  marker=h/'wrong-image-ran';binary.write_text('#!/bin/sh\n/usr/bin/touch '+str(marker)+'\n');binary.chmod(0o700)
  r=with_pin();check('replacement-path-is-never-executed',value(r).get('status')=='ok' and not marker.exists(),r)
  locks=[h/'team.lock',h/'input.lock']
  for p in locks:p.touch(mode=0o600)
  assert run('process',pid=server)['process']==identity;os.kill(server,signal.SIGSTOP);stopped=True
  started=time.monotonic();r=with_pin(remaining=.8,outer=.06,throw_alarm=True,locks=list(map(str,locks)));elapsed=time.monotonic()-started;free=[]
  for p in locks:
   with p.open('r+') as f:
    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free.append(True)
    except BlockingIOError:free.append(False)
  check('outer-alarm-reaps-native-client-before-image-unwind','outer-image-deadline' in (r.get('error') or '') and r.get('fired')==1 and elapsed<.5 and free==[True,True] and r.get('fd_delta')==0,dict(result=r,elapsed=elapsed,locks=free))
  started=time.monotonic();r=with_pin(remaining=.1,locks=list(map(str,locks)));elapsed=time.monotonic()-started;free=[]
  for p in locks:
   with p.open('r+') as f:
    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free.append(True)
    except BlockingIOError:free.append(False)
  os.kill(server,signal.SIGCONT);stopped=False
  check('stopped-server-client-cleans-locks-and-image',value(r).get('status')=='unavailable' and elapsed<.5 and free==[True,True] and r.get('fd_delta')==0,dict(result=r,elapsed=elapsed,locks=free))
  patched=h/'patched';shutil.copytree(ROOT/'packaging',patched/'packaging');f=patched/'packaging/input-server-image.pl';code=f.read_text();anchor='# SERVER_IMAGE_OPEN';assert code.count(anchor)==1;f.write_text(code.replace(anchor,anchor+'\n        Time::HiRes::sleep(2);'))
  started=time.monotonic();r=run('with',root=patched,pin=pin,socket=str(sock),command=command,remaining=.08)
  check('slow-image-inspection-is-bounded-and-closes-descriptor',value(r).get('status')=='unavailable' and time.monotonic()-started<.5 and r.get('callback')==0 and r.get('fd_delta')==0,r)
  tm('kill-server');r=with_pin();check('dead-server-pin-is-not-reused',value(r).get('status')=='unavailable' and r.get('callback')==0 and r.get('fd_delta')==0,r)
 finally:
  if stopped:os.kill(server,signal.SIGCONT)
  tm('kill-server')
print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
