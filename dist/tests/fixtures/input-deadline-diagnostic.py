"""Owned timer diagnostics across real codecs, cleanup, and late signal delivery."""
from pathlib import Path
import json,os,shutil,subprocess,sys,tempfile
ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock);use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
require "$ARGV[0]/packaging/input-execution.pl";require "$ARGV[0]/packaging/input-boundary.pl";
my $j=JSON::PP->new->utf8->canonical;my $binding={project_id=>'fixture',collaboration=>MercuryChange::identity($ARGV[1])};
my %scopes;for my $seat(qw(left right)) {$scopes{$seat}={project_id=>'fixture',launch_id=>'l-fixture',seat=>$seat,socket=>{path=>"$ARGV[1]/private.sock",device=>1,inode=>2},server=>{pid=>100,start=>'fixture'},session=>'$1',created=>123,window=>'@1',pane=>$seat eq 'left'?'%1':'%2',process=>{pid=>$seat eq 'left'?101:102,start=>'fixture'}}}
my $ledger=MercuryInputState::initialize({%$binding,app=>MercuryChange::identity($ARGV[0])},\%scopes,'fixture-clock');
my $queue=MercuryInputQueueModel::initial_value($binding,'right','1'x32);
my %v=(shared=>{value=>'x'},ledger=>$ledger,queue=>$queue);
my %decode=(shared=>\&MercuryChange::decode,ledger=>\&MercuryInputState::decode,queue=>\&MercuryInputQueueModel::decode);
my $json_decode=\&JSON::PP::decode;

my $a=$j->decode(do{local $/;<STDIN>});my $codec=$a->{codec};my $boundary=$a->{boundary};my $op=$a->{op};my $read=$decode{$codec};
my $raw=$j->encode($v{$codec});$raw.=' 'x(262144-length($raw));$read->($raw); # actual valid model before the timed case
my $payload=$op=~/malformed/?'{broken':$op=~/duplicate/?'{"a":1,"a":2}':$raw;
my ($r,$error);my ($fired,$delay)=(0,0);my $before=Cwd::getcwd();my @fd_before=glob('/proc/'.$$.'/fd/*');my $start=clock_gettime(CLOCK_MONOTONIC);my $left;
{
 no warnings 'redefine';local *JSON::PP::decode=sub {sleep(.15) if ($op eq 'timed' || $op eq 'nested') && defined($_[1]) && $_[1] eq $raw && !$delay++;return $json_decode->(@_)};
 local $SIG{ALRM}=sub {$fired++};alarm($op eq 'timed'?.04:.6);
 my $body=sub {
  my ($ctx)=@_;
  if($op eq 'nested') {
   my $inner=$boundary eq 'image'?MercuryInputRuntime::boundary(sub {MercuryInputRuntime::clip($_[0],clock_gettime(CLOCK_MONOTONIC)+.015);$read->($raw)}):MercuryInputServerImage::boundary(clock_gettime(CLOCK_MONOTONIC)+.015,sub {$read->($raw)});
   die $inner->{detail}//$inner->{reason}//'inner unexpectedly succeeded';
  }
  die ('fixture-error-'x100) if $op eq 'long-late';
  if($op eq 'publish-late') {MercuryInputStore::initialize($ctx,$ledger)}
  else {$read->($payload)}
  return {status=>'ok'};
 };
 eval {
  if($boundary eq 'runtime') {$r=MercuryInputRuntime::boundary($body)}
  elsif($boundary eq 'image') {$r=MercuryInputServerImage::boundary(clock_gettime(CLOCK_MONOTONIC)+1,$body)}
  elsif($boundary eq 'retained') {$r=MercuryInputBoundary::run('probe',$binding,'right',clock_gettime(CLOCK_MONOTONIC)+1,5,$body,undef)}
  else {
   open(my $held,'+<',"$ARGV[1]/state/team.lock") or die $!;flock($held,LOCK_EX|LOCK_NB) or die $!;
   my $outer={collab=>$ARGV[1],id=>'fixture',identity=>$binding->{collaboration},lock=>$held,mode=>'exclusive'};
   $r=MercuryInputStore::with_store($outer,clock_gettime(CLOCK_MONOTONIC)+1,$body);close($held);
  }
  1;
 } or $error="$@";$left=alarm(0);
}
my @fd_after=glob('/proc/'.$$.'/fd/*');my $published;
if(-f "$ARGV[1]/state/live/input-state.json") {open(my $f,'<:raw',"$ARGV[1]/state/live/input-state.json") or die $!;local $/;my $bytes=<$f>;close($f);$published=$j->encode(MercuryInputState::decode($bytes)) eq $j->encode($ledger)?JSON::PP::true:JSON::PP::false}
print $j->encode({result=>$r,error=>$error,fired=>$fired,delayed=>$delay,remaining=>$left,elapsed=>clock_gettime(CLOCK_MONOTONIC)-$start,fd_delta=>scalar(@fd_after)-scalar(@fd_before),cwd_same=>Cwd::getcwd() eq $before?JSON::PP::true:JSON::PP::false,published=>$published});
'''
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-1000:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-deadline-diagnostic-') as td:
 h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 files=dict(runtime='input-runtime.pl',image='input-server-image.pl',retained='input-boundary.pl',storage='input-file-store.pl')
 owners=dict(runtime='input-runtime: runtime-sample-deadline',image='input-server-image: server-image-deadline',retained='input-boundary: retained-input-deadline',storage='input-store: storage-deadline')
 late={}
 for name,file in files.items():
  root=h/('late-'+name);shutil.copytree(ROOT/'packaging',root/'packaging');shutil.copytree(ROOT/'bin',root/'bin')
  f=root/'packaging'/file;s=f.read_text();needle='} or $error=$@;\n        alarm(0);';assert s.count(needle)==1,(file,s.count(needle))
  f.write_text(s.replace(needle,'} or $error=$@;\n        $SIG{ALRM}->(q(ALRM)); # fixture: signal after in_body unwinds\n        alarm(0);'));late[name]=root
 serial=0
 def run(boundary,codec,op):
  global serial
  serial+=1;c=h/('case-'+str(serial))/'fixture';(c/'state/live').mkdir(parents=True);(c/'state/team.lock').touch(mode=0o600)
  root=late[boundary] if op.endswith('-late') or op=='nested' else ROOT
  r=subprocess.run(['perl','-e',DRIVER,str(root),str(c)],input=json.dumps(dict(boundary=boundary,codec=codec,op=op)),env=env,text=True,capture_output=True,timeout=4)
  return json.loads(r.stdout) if r.returncode==0 and not r.stderr else dict(harness_error=r.stderr,exit=r.returncode)
 for boundary in files:
  for codec in ['shared','ledger','queue']:
   for op in ['valid','malformed','duplicate','timed','malformed-late','duplicate-late','success-late']:
    r=run(boundary,codec,op);v=r.get('result') or {};message=v.get('detail') or v.get('reason','');label=f'{boundary}-{codec}-{op}'
    wanted='ok' if op=='valid' else 'unavailable' if boundary in ['runtime','image'] else 'refused'
    good=v.get('status')==wanted
    if op=='timed' or op.endswith('-late'):good=good and message.startswith(owners[boundary])
    if 'malformed' in op:good=good and 'invalid' in message
    if 'duplicate' in op:good=good and ('invalid' in message or 'duplicate' in message)
    if op.endswith('-late') and op!='success-late':good=good and '; caught: ' in message
    if op in ['malformed','duplicate']:good=good and 'deadline' not in message
    if op=='timed':good=good and r.get('delayed')==1 and r.get('fired')==1
    check('diagnosis-'+label,good,r)
    check('cleanup-'+label,not r.get('error') and not r.get('harness_error') and r.get('fd_delta')==0 and r.get('cwd_same') and not r.get('published') and r.get('elapsed',9)<.5 and (r.get('fired')==1 if op=='timed' else r.get('fired')==0 and 0<r.get('remaining',0)<.6),r)
  r=run(boundary,'shared','nested');v=r.get('result') or {};message=v.get('detail') or v.get('reason','');inner=owners['runtime' if boundary=='image' else 'image']
  check('nested-caught-owner-'+boundary,message.startswith(owners[boundary]) and '; caught: ' in message and inner in message,r)
  check('nested-cleanup-'+boundary,not r.get('error') and not r.get('harness_error') and r.get('fd_delta')==0 and r.get('cwd_same') and r.get('fired')==0 and 0<r.get('remaining',0)<.6,r)
  r=run(boundary,'shared','long-late');v=r.get('result') or {};message=v.get('detail') or v.get('reason','')
  check('bounded-owner-before-caught-'+boundary,message.startswith(owners[boundary]+'; caught: fixture-error-') and len(message)==240,r)
  check('bounded-error-cleanup-'+boundary,not r.get('error') and not r.get('harness_error') and r.get('fd_delta')==0 and r.get('cwd_same') and r.get('fired')==0,r)
 r=run('storage','ledger','publish-late');v=r.get('result') or {}
 check('late-expiry-after-publication-is-uncertain',v.get('status')=='uncertain' and v.get('reason','').startswith(owners['storage']),r)
 check('late-expiry-retains-published-ledger',r.get('published') is True,r)
 check('late-expiry-publication-cleanup',not r.get('error') and r.get('fd_delta')==0 and r.get('cwd_same') and r.get('fired')==0 and 0<r.get('remaining',0)<.6,r)
print(f'{passed} passed; {failed} failed');raise SystemExit(bool(failed))
