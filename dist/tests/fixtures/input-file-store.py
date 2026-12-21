"""Actual fixed-layout storage tests. The tiny codec is not a product queue model."""
import fcntl, json, os, shutil, stat, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock O_NOFOLLOW O_NONBLOCK);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-file-store.pl";
 require "$ARGV[0]/packaging/input-store.pl";
 my $end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//2);
 my $outer={collab=>$a->{collab},id=>'fixture',identity=>MercuryChange::identity($a->{collab})};
 my $layout=$a->{layout}//'queue-left';my $team;
 if($layout eq 'ledger') {
  sysopen($team,"$a->{collab}/state/team.lock",O_RDWR|O_NOFOLLOW|O_NONBLOCK) or die $!;
  flock($team,LOCK_EX|LOCK_NB) or die 'fixture team busy';$outer->{mode}='exclusive';$outer->{lock}=$team;
 }
 my $codec=sub {
  my ($v)=@_;
  MercuryInputState::exact($v,'project_id collaboration revision text')
   && MercuryInputState::integer($v->{revision},1)
   && MercuryInputState::plain($v->{text},100) or die 'fixture codec refused';
  MercuryInputState::physical($v->{collaboration});return $v;
 };
 my $codec_for=sub {$_[0] eq 'ledger'?\&MercuryInputState::validate:$codec};
 my $value=sub {
  my($kind,$n)=@_;
  return {project_id=>'fixture',collaboration=>$outer->{identity},revision=>$n,text=>'retained-data'} if $kind ne 'ledger';
  my %scopes;
  for my $seat(qw(left right)) {
   $scopes{$seat}={project_id=>'fixture',launch_id=>'l-fixture',seat=>$seat,
    socket=>{path=>"$a->{collab}/fixture.sock",device=>1,inode=>2},server=>{pid=>100,start=>'server-start'},
    session=>'$1',created=>123,window=>'@1',pane=>$seat eq 'left'?'%1':'%2',
    process=>{pid=>$seat eq 'left'?101:102,start=>'provider-'.$seat}};
  }
  my $v=MercuryInputState::initialize({project_id=>'fixture',collaboration=>$outer->{identity},
    app=>MercuryChange::identity("$a->{collab}/app")},\%scopes,'boot-fixture');
  $v->{revision}=$n;return $v;
 };
 my $cwd=Cwd::getcwd();my $escaped;
 my $boundary=$a->{existing}?sub {MercuryInputStore::with_existing_store($outer,$end,$_[0])}:sub {MercuryInputFileStore::with_file($layout,$outer,$end,$a->{bad_codec}?sub {1}:$codec_for->($layout),$_[0])};
 $out=$boundary->(sub {
  my($s)=@_;my $op=$a->{op};
  if($op eq 'unlocked') {MercuryInputFileStore::assert_unlocked();return 1}
  if($op eq 'read') {return MercuryInputFileStore::read_current($s)}
  if($op eq 'stabilize') {return MercuryInputFileStore::stabilize($s)}
  if($op eq 'write') {
   my $r=MercuryInputFileStore::read_current($s);
   return MercuryInputFileStore::publish($s,exists($a->{expected})?$a->{expected}:$r?$r->{identity}:undef,
     $a->{value}//$value->($a->{bad_codec}?'queue-left':$layout,$r?$r->{value}{revision}+1:1));
  }
  if($op eq 'hold') {sleep 20;return 'late'}
  if($op eq 'escape') {$escaped=$s;return undef}
  if($op eq 'tamper-layout') {$s->{layout}='queue-right';return MercuryInputFileStore::read_current($s)}
  if($op eq 'wrong-wrapper') {return MercuryInputStore::read_current($s)}
  if($op eq 'fork-context') {
   my $pid=fork();defined($pid) or die $!;
   if(!$pid) {eval {MercuryInputFileStore::read_current($s)};require POSIX;POSIX::_exit($@?0:1)}
   waitpid($pid,0);return {refused=>($?==0?JSON::PP::true:JSON::PP::false)};
  }
  if($op eq 'nested') {
   my $target=$a->{inner}//'queue-left';
   my $inner=MercuryInputFileStore::with_file($target,$outer,clock_gettime(CLOCK_MONOTONIC)+2,$codec_for->($target),sub {
    my($child)=@_;my $r=MercuryInputFileStore::read_current($child);
    my $v=MercuryInputFileStore::publish($child,$r?$r->{identity}:undef,$value->($target,$r?$r->{value}{revision}+1:1));
    if($a->{write_parent_inside}) {
     my $prior=MercuryInputFileStore::read_current($s);
     MercuryInputFileStore::publish($s,$prior?$prior->{identity}:undef,$value->($layout,$prior?$prior->{value}{revision}+1:1));
    }
    die 'child after publication' if $a->{child_error};return $v;
   });
   die 'parent after child' if $a->{parent_error};
   if($a->{parent_write}) {
    my $r=MercuryInputFileStore::read_current($s);
    MercuryInputFileStore::publish($s,$r?$r->{identity}:undef,$value->($layout,$r?$r->{value}{revision}+1:1));
   }
   return $inner;
  }
  die 'unknown fixture operation';
 });
 die 'cwd changed' if Cwd::getcwd() ne $cwd;
 if($escaped) {eval {MercuryInputFileStore::read_current($escaped)};$out->{escaped_error}="$@"}
 close($team) if $team;
 1;
} or $out={status=>'fixture-error',reason=>"$@"};
print $j->encode($out);
'''


def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-500:],flush=True)


with tempfile.TemporaryDirectory(prefix='mercury-input-file-store-') as td:
 home=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
 def fixture(name):
  c=home/name/'fixture';(c/'state/live').mkdir(parents=True,mode=0o700);(c/'state/team.lock').touch(mode=0o600);(c/'app').mkdir(mode=0o700);return c
 def run(c,op,root=ROOT,**kw):
  p=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(collab=str(c),op=op,**kw)),env=env,text=True,capture_output=True,timeout=6)
  return json.loads(p.stdout) if p.returncode==0 else dict(status='process-error',reason=p.stderr)
 def record(c,seat='left'):return c/'state/live'/('input-queue-'+seat+'.json')
 def lock(c,seat='left'):return c/'state/live'/('input-queue-'+seat+'.lock')
 def patch(name,marker,code):
  root=home/('source-'+name);d=root/'packaging';d.mkdir(parents=True)
  for f in ['input-file-store.pl','input-store.pl','input-state.pl','input-request-model.pl','input-transport.pl','lifecycle-model.pl','agent-change.pl','roster.pl','project-format.pl','project-record.pl']:shutil.copy2(ROOT/'packaging'/f,d/f)
  f=d/'input-file-store.pl';s=f.read_text();assert s.count(marker)==1
  f.write_text(s.replace(marker,marker+'\n'+code));return root

 c=fixture('first');r=run(c,'write')
 check('common-module-and-fixed-queue-layout',r.get('status')=='ok' and record(c).exists(),r)
 if r.get('status')!='ok':print(f'{passed} passed; {failed} failed');sys.exit(1)
 check('queue-files-private',all(stat.S_IMODE(f.stat().st_mode)==0o600 for f in [record(c),lock(c)]))
 check('queue-only-does-not-create-ledger-lock',not (c/'state/live/input-state.lock').exists())
 q=fixture('ledger-codec');r=run(q,'write',layout='ledger',bad_codec=True)
 check('common-ledger-cannot-bypass-model-codec',r.get('status')=='refused' and not (q/'state/live/input-state.json').exists(),r)
 r=run(c,'read');check('plain-read-has-no-durability-receipt','durable' not in r.get('result',{}),r)
 r=run(c,'stabilize');check('stabilize-has-durability-receipt',r.get('result',{}).get('durable') is True,r)
 old=record(c).read_bytes();r=run(c,'write',expected=None)
 check('queue-cas-does-not-overwrite-existing',r.get('status')=='refused' and record(c).read_bytes()==old,r)
 r=run(c,'tamper-layout');check('context-layout-is-immutable',r.get('status')=='refused' and not record(c,'right').exists(),r)
 r=run(c,'wrong-wrapper');check('ledger-wrapper-rejects-queue-context',r.get('status')=='refused',r)
 r=run(c,'escape');check('expired-context-rejected','context' in r.get('escaped_error',''),r)
 r=run(c,'fork-context');check('fork-cannot-use-parent-context',r.get('result',{}).get('refused') is True,r)

 for layout in ['queue-agent','../input-state.json','/tmp/mercury-invalid-layout','queue-left/extra']:
  q=fixture('layout-'+str(len(layout)));before=list((q/'state/live').iterdir());r=run(q,'write',layout=layout)
  check('layout-rejects-'+layout,r.get('status')=='refused' and list((q/'state/live').iterdir())==before,r)
 q=fixture('without-live');(q/'state/live').rmdir();r=run(q,'write')
 check('queue-only-cannot-bootstrap-live-directory',r.get('status')=='refused' and not (q/'state/live').exists(),r)
 q=fixture('team-busy')
 with (q/'state/team.lock').open('r+') as f:
  fcntl.flock(f,fcntl.LOCK_EX);r=run(q,'write',remaining=.12)
  check('queue-waits-for-team-before-component-effects',r.get('status')=='refused' and not lock(q).exists() and not record(q).exists(),r)
 for target in ['ledger','queue-right']:
  q=fixture('order-'+target);r=run(q,'nested',inner=target)
  check('queue-cannot-acquire-'+target,r.get('status')=='refused' and 'lock-order' in r.get('reason',''),r)
  check('queue-order-refusal-creates-no-target-'+target,not ((q/'state/live/input-state.lock') if target=='ledger' else lock(q,'right')).exists())
 q=fixture('ledger-self-nesting');began=time.monotonic();r=run(q,'nested',layout='ledger',inner='ledger',remaining=1.2);elapsed=time.monotonic()-began
 check('ledger-self-nesting-refuses-before-lock-wait',r.get('status')=='refused' and 'storage-lock-order' in r.get('reason','') and elapsed<.6,(r,elapsed))
 q=fixture('partner');lock(q).touch(mode=0o600)
 with lock(q).open('r+') as f:
  fcntl.flock(f,fcntl.LOCK_EX);r=run(q,'write',layout='queue-right')
  check('blocked-seat-does-not-block-partner',r.get('status')=='ok' and record(q,'right').exists(),r)
  began=time.monotonic();r=run(q,'nested',layout='ledger',remaining=.14);elapsed=time.monotonic()-began
  check('nested-queue-wait-inherits-original-deadline',r.get('status')=='refused' and elapsed<.8,(r,elapsed))
 r=run(q,'nested',layout='ledger',parent_write=True)
 check('ledger-then-queue-and-parent-write',r.get('status')=='ok' and record(q).exists() and (q/'state/live/input-state.json').exists(),r)
 q=fixture('held-parent');r=run(q,'nested',layout='ledger',write_parent_inside=True)
 ledger=q/'state/live/input-state.json'
 check('held-ledger-context-publishes-under-queue-lock',r.get('status')=='ok' and ledger.exists() and record(q).exists(),r)
 check('nested-layouts-do-not-redirect-each-other','seats' in json.loads(ledger.read_text()) and 'text' in json.loads(record(q).read_text()))

 for child_error,parent_error,parent_write in [(True,True,False),(False,True,False),(True,False,False),(True,False,True)]:
  label=str(child_error)+'-'+str(parent_error)+'-'+str(parent_write)
  q=fixture('nested-effect-'+label);r=run(q,'nested',layout='ledger',child_error=child_error,parent_error=parent_error,parent_write=parent_write)
  check('child-publication-makes-parent-uncertain-'+label,r.get('status')=='uncertain' and record(q).exists() and not (q/'state/live/input-state.json').exists(),r)
 for label,marker in [('precommit','# INPUT_STORE_BEFORE_COMMIT_CHECK'),('postcommit','# INPUT_STORE_AFTER_RENAME')]:
  q=fixture('nested-fault-'+label);root=patch(label,marker,"die 'queue fault';")
  r=run(q,'nested',layout='ledger',parent_error=True,root=root)
  check('nested-publication-cut-'+label,r.get('status')==('refused' if label=='precommit' else 'uncertain') and record(q).exists()==(label=='postcommit'),r)
 q=fixture('nested-refusal');root=patch('nested-refusal','# INPUT_STORE_BEFORE_COMMIT_CHECK',"die 'queue precommit fault';")
 r=run(q,'nested',layout='ledger',root=root)
 check('child-refusal-cannot-be-swallowed',r.get('status')=='refused' and not record(q).exists(),r)
 q=fixture('nested-timeout');root=patch('post-timeout','# INPUT_STORE_AFTER_RENAME','Time::HiRes::sleep(.5);')
 began=time.monotonic();r=run(q,'nested',layout='ledger',remaining=.15,root=root);elapsed=time.monotonic()-began
 check('postqueue-timeout-keeps-parent-uncertain',r.get('status')=='uncertain' and record(q).exists() and elapsed<.8,(r,elapsed))
 r=run(q,'write',layout='ledger');check('nested-timeout-releases-ledger-lock',r.get('status')=='ok',r)
 r=run(q,'stabilize');check('nested-timeout-releases-queue-lock',r.get('status')=='ok',r)
 for label,marker,published in [('before','# INPUT_STORE_BEFORE_COMMIT_CHECK',False),('after','# INPUT_STORE_AFTER_RENAME',True)]:
  q=fixture('nested-kill-'+label);root=patch('nested-kill-'+label,marker,"kill 'KILL',$$;")
  r=run(q,'nested',layout='ledger',parent_write=True,root=root)
  check('nested-sigkill-publication-'+label,r.get('status')=='process-error' and record(q).exists()==published and not (q/'state/live/input-state.json').exists(),r)
  a=run(q,'write',layout='ledger');b=run(q,'write')
  check('nested-sigkill-releases-both-locks-'+label,a.get('status')==b.get('status')=='ok',(a,b))

 q=fixture('codec-refusal');r=run(q,'write',value={'invalid':'record'})
 check('codec-validates-before-publication',r.get('status')=='refused' and not record(q).exists(),r)
 q=fixture('duplicates');r=run(q,'write');record(q).write_text('{"project_id":"fixture","project_id":"fixture"}');record(q).chmod(0o600)
 r=run(q,'read');check('common-reader-rejects-duplicate-json',r.get('status')=='refused',r)
 q=fixture('oversize');r=run(q,'write');record(q).write_bytes(b' '*524289);record(q).chmod(0o600)
 r=run(q,'read');check('queue-record-size-bounded',r.get('status')=='refused',r)
 # Existing-only ledger access never initializes missing runtime components.
 for target in ['live','lock','record']:
  q=fixture('existing-missing-'+target);run(q,'write',layout='ledger')
  f=q/'state/live'/('input-state.lock' if target=='lock' else 'input-state.json')
  if target=='live':shutil.rmtree(q/'state/live')
  else:f.unlink()
  before=sorted(str(p.relative_to(q)) for p in q.rglob('*'));r=run(q,'read',layout='ledger',existing=True)
  check('existing-missing-'+target,r.get('status')=='refused' and sorted(str(p.relative_to(q)) for p in q.rglob('*'))==before,r)
 q=fixture('existing-valid');run(q,'write',layout='ledger')
 for op in ['read','stabilize','write']:
  r=run(q,op,layout='ledger',existing=True);check('existing-valid-'+op,r.get('status')=='ok',r)
 r=run(q,'unlocked',layout='ledger',existing=True)
 check('active-context-cannot-claim-unlocked',r.get('status')=='refused' and 'active-storage-context' in r.get('reason',''),r)
 for target in ['live','lock','record']:
  for kind in ['symlink','wrong-type','shared-mode','hardlink']:
   if target=='live' and kind in ['shared-mode','hardlink']:continue
   q=fixture('existing-unsafe-'+target+'-'+kind);run(q,'write',layout='ledger')
   f=q/'state/live' if target=='live' else q/'state/live'/('input-state.lock' if target=='lock' else 'input-state.json')
   saved=q/('saved-'+target);f.rename(saved)
   if kind=='symlink':f.symlink_to(saved)
   elif kind=='wrong-type':f.touch(mode=0o600) if target=='live' else f.mkdir(mode=0o700)
   elif kind=='shared-mode':saved.rename(f);f.chmod(0o644)
   else:os.link(saved,f)
   before=sorted(str(p.relative_to(q)) for p in q.rglob('*'));r=run(q,'read',layout='ledger',existing=True)
   check('existing-unsafe-'+target+'-'+kind,r.get('status')=='refused' and sorted(str(p.relative_to(q)) for p in q.rglob('*'))==before,r)
 # The missing-object checks must be inside the noncreating opener, not a preflight.
 for target in ['live','lock','record']:
  q=fixture('existing-race-'+target);run(q,'write',layout='ledger')
  victim=q/'state/live' if target=='live' else q/'state/live'/('input-state.lock' if target=='lock' else 'input-state.json')
  replacement=q/('moved-'+target)
  root=home/('source-existing-race-'+target)
  shutil.copytree(ROOT/'packaging',root/'packaging')
  f=root/'packaging/input-file-store.pl';src=f.read_text();marker='    my ($s,$outer)=@_;'
  if marker not in src:marker='    my ($s,$outer,$existing)=@_;'
  assert src.count(marker)==1
  src=src.replace(marker,marker+"\n    rename("+json.dumps(str(victim))+","+json.dumps(str(replacement))+") or die 'fixture remove';",1);f.write_text(src)
  r=run(q,'read',layout='ledger',existing=True,root=root)
  check('existing-removal-inside-open-'+target,r.get('status')=='refused' and not victim.exists(),r)
 print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
