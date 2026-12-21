"""Actual isolated ledger IO, locks and interrupted publication. No live runtime."""
import copy, fcntl, json, os, shutil, signal, stat, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve(); passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock O_NOFOLLOW O_NONBLOCK);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-store.pl";
 my $end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//2);
 sysopen(my $team,"$a->{collab}/state/team.lock",O_RDWR|O_CREAT|O_NOFOLLOW|O_NONBLOCK,0600) or die $!;
 my $mode=$a->{team_mode}//'exclusive';
 if($mode ne 'unlocked') {
  until(flock($team,($mode eq 'shared'?LOCK_SH:LOCK_EX)|LOCK_NB)) {
   die 'fixture team deadline' if clock_gettime(CLOCK_MONOTONIC)>=$end;sleep .005;
  }
 }
 my $outer={collab=>$a->{collab},id=>'fixture',identity=>MercuryChange::identity($a->{collab}),lock=>$team,mode=>'exclusive'};
 my $cwd=Cwd::getcwd();my $escaped;my $outer_fired=0;
 if(defined($a->{prior_alarm})) {$SIG{ALRM}=sub {$outer_fired++};Time::HiRes::alarm($a->{prior_alarm})}
 $out=MercuryInputStore::with_store($outer,$end,sub {
  my ($s)=@_;my $op=$a->{op};
  if($op eq 'initialize' || $op eq 'initialize-error') {
   my $binding={project_id=>'fixture',collaboration=>MercuryChange::identity($a->{collab}),app=>MercuryChange::identity($a->{app})};
   my %scopes;
   for my $seat(qw(left right)) {
    $scopes{$seat}={project_id=>'fixture',launch_id=>'l-fixture',seat=>$seat,
     socket=>{path=>"$a->{collab}/fixture.sock",device=>1,inode=>2},server=>{pid=>100,start=>'server-start'},
     session=>'$1',created=>123,window=>'@1',pane=>$seat eq 'left'?'%1':'%2',
     process=>{pid=>$seat eq 'left'?101:102,start=>'provider-'.$seat}};
   }
   my $v=$a->{value}//MercuryInputState::initialize($binding,\%scopes,'boot-fixture');
   my $result=MercuryInputStore::initialize($s,$v);
   die 'lost acknowledgement after commit' if $op eq 'initialize-error';return $result;
  }elsif($op eq 'read') {return MercuryInputStore::read_current($s)}
  elsif($op eq 'stabilize') {return MercuryInputStore::stabilize($s)}
  elsif($op eq 'event') {return MercuryInputStore::apply_event($s,$a->{seat},$a->{handle},$a->{event})}
  elsif($op eq 'bind') {return MercuryInputStore::bind_runtime($s,$a->{request})}
  elsif($op eq 'hold') {sleep 20;return 'late'}
  elsif($op eq 'nested') {
   sleep .05;return MercuryInputStore::with_store($outer,clock_gettime(CLOCK_MONOTONIC)+2,sub {return 'late'});
  }elsif($op eq 'escape-context') {$escaped=$s;return undef}
  else {die 'unknown fixture action'}
 });
 die 'cwd changed' if Cwd::getcwd() ne $cwd;
 if($escaped) {eval{MercuryInputStore::read_current($escaped)};$out->{escaped_error}="$@"}
 $out->{outer_fired}=$outer_fired if defined $a->{prior_alarm};
 close($team);
 1;
} or $out={status=>'fixture-error',reason=>"$@"};
print $j->encode($out);
'''


def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-550:],flush=True)


with tempfile.TemporaryDirectory(prefix='mercury-input-store-') as td:
 home=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',
                      PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
 app=home/'app';app.mkdir(mode=0o700)

 def fixture(name):
  c=home/name/'fixture';(c/'state/live').mkdir(mode=0o700,parents=True)
  (c/'state/team.lock').touch(mode=0o600)
  return c

 def args(c,op,**kw):return dict(collab=str(c),app=str(app),op=op,**kw)
 def run(c,op,root=ROOT,**kw):
  r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(args(c,op,**kw)),env=env,text=True,capture_output=True,timeout=6)
  return json.loads(r.stdout) if r.returncode==0 else dict(status='process-error',reason=r.stderr)
 def process(c,op,root=ROOT,**kw):
  p=subprocess.Popen(['perl','-e',DRIVER,str(root)],env=env,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  p.stdin.write(json.dumps(args(c,op,**kw)));p.stdin.close();p.stdin=None;return p
 def collect(p):
  out,err=p.communicate(timeout=6)
  return json.loads(out) if p.returncode==0 else dict(status='process-error',reason=err)
 def record(c):return c/'state/live/input-state.json'
 def stage(c):return c/'state/live/.input-state.stage'
 def lock(c):return c/'state/live/input-state.lock'
 def handle(v,seat='left'):
  def digest(x):
   import hashlib
   return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
  s=v['seats'][seat];a=s['active']
  return dict(binding_digest=digest({k:v[k] for k in ['project_id','collaboration','app']}),seat=seat,
              scope_digest=digest(s['scope']),clock_id=s['clock_id'],revision=s['revision'],sequence=s['sequence'],
              nonce=a['origin']['nonce'] if a else None,generation=a['owner']['generation'] if a else 0)
 def start_event(nonce='a'*32):
  return dict(type='start',worker=dict(pid=201,start='worker-start'),clock=dict(id='boot-fixture',now=100),
              origin=dict(kind='delivery',nonce=nonce,token='original-token',tuple=dict(participant='codex',kind='codex',incarnation=1),
                          dispatch=dict(fingerprint='d'*64,cap='fixture-cap',transport='direct'),payload='original wake',
                          budget=dict(clock_id='boot-fixture',started=100,deadline=110),limits=dict(text=2,submit=3),inbox=None,row_id=None))

 c=fixture('initial');r=run(c,'initialize')
 check('actual-ledger-initialization',r.get('status')=='ok' and record(c).exists(),r)
 if r.get('status')!='ok' or not record(c).exists():
  print(f'{passed} passed; {failed} failed');sys.exit(1)
 original=record(c).read_bytes();v=json.loads(original)
 check('canonical-record-owner-only',stat.S_IMODE(record(c).stat().st_mode)==0o600)
 check('persistent-lock-owner-only',stat.S_IMODE(lock(c).stat().st_mode)==0o600)
 inode=lock(c).stat().st_ino
 r=run(c,'read');check('strict-read-same-state',r.get('result',{}).get('value')==v,r)
 r=run(c,'stabilize');check('explicit-durability-receipt',r.get('result',{}).get('durable') is True and r['result']['value']==v,r)
 r=run(c,'initialize');check('cannot-reset-existing-ledger',r.get('status')=='refused' and record(c).read_bytes()==original,r)
 check('lock-is-never-unlinked-or-replaced',lock(c).stat().st_ino==inode)
 r=run(c,'escape-context');check('closed-context-cannot-read','context' in r.get('escaped_error',''),r)

 for mode in ['shared','unlocked']:
  q=fixture('team-'+mode);r=run(q,'initialize',team_mode=mode)
  check('exclusive-team-proof-required-'+mode,r.get('status')=='refused' and not record(q).exists(),r)
 q=fixture('missing');r=run(q,'read');check('missing-is-explicit-absence',r.get('status')=='ok' and r.get('result') is None,r)
 r=run(q,'event',seat='left',handle=handle(v),event=start_event())
 check('missing-ledger-never-lazily-initialized',r.get('status')=='refused' and not record(q).exists(),r)
 q=fixture('expired');r=run(q,'initialize',remaining=-.01)
 check('expired-boundary-creates-no-ledger',r.get('status')=='refused' and not record(q).exists(),r)
 q=fixture('lost-ack');r=run(q,'initialize-error')
 check('postcommit-error-is-never-clean-refusal',r.get('status')=='uncertain' and record(q).exists(),r)
 r=run(q,'stabilize');check('lost-ack-recovers-complete-record',r.get('status')=='ok' and r['result']['value']['revision']==1,r)
 q=fixture('wrong-binding');r=run(q,'initialize',value=v)
 check('cannot-initialize-another-collaboration-record',r.get('status')=='refused' and not record(q).exists(),r)

 for action in ['hold','nested']:
  q=fixture(action);began=time.monotonic();r=run(q,action,remaining=.16);elapsed=time.monotonic()-began
  check('shared-deadline-hold' if action=='hold' else 'same-layout-nesting-refuses',
        r.get('status')=='refused' and elapsed<.8 and (action=='hold' or 'storage-lock-order' in r.get('reason','')),(r,elapsed))
  with lock(q).open('r+') as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free=True
   except BlockingIOError:free=False
  check('refusal-releases-input-lock-'+action,free)
 q=fixture('slow-lock');lock(q).touch(mode=0o600)
 with lock(q).open('r+') as f:
  fcntl.flock(f,fcntl.LOCK_EX);os.utime(lock(q),(1,1));began=time.monotonic();r=run(q,'initialize',remaining=.13);elapsed=time.monotonic()-began
  check('old-live-lock-not-reclaimed',r.get('status')=='refused' and elapsed<.8 and not record(q).exists(),(r,elapsed))
 r=run(q,'initialize');check('same-lock-usable-after-owner-release',r.get('status')=='ok',r)
 q=fixture('nested-stress');nested=[run(q,'nested',remaining=.09) for _ in range(12)]
 check('nested-refusal-never-escapes-cleanup',all(r.get('status')=='refused' for r in nested),nested)
 q=fixture('outer-timer');began=time.monotonic();r=run(q,'hold',remaining=2,prior_alarm=.1);elapsed=time.monotonic()-began
 check('existing-shorter-timer-preserved',r.get('status')=='refused' and r.get('outer_fired')==1 and elapsed<.7,(r,elapsed))

 def initialized(name):
  q=fixture(name);r=run(q,'initialize');assert r.get('status')=='ok',r;return q,json.loads(record(q).read_bytes())

 for damage in ['malformed','duplicate','oversize','symlink','dangling','fifo','directory','hardlink','readable-by-group']:
  q,_=initialized('damaged-'+damage);target=record(q);target.unlink()
  if damage=='malformed':target.write_text('{')
  elif damage=='duplicate':target.write_text('{"schema":1,"schema":1}')
  elif damage=='oversize':target.write_bytes(b' '*524289)
  elif damage in ['symlink','dangling']:
   other=home/('other-'+damage)
   if damage=='symlink':other.write_bytes(original);other.chmod(0o600)
   target.symlink_to(other)
  elif damage=='fifo':os.mkfifo(target,0o600)
  elif damage=='directory':target.mkdir(mode=0o700)
  elif damage=='hardlink':
   other=home/'hardlink-target';other.write_bytes(original);other.chmod(0o600);os.link(other,target)
  else:target.write_bytes(original)
  if target.is_file() and not target.is_symlink():target.chmod(0o640 if damage=='readable-by-group' else 0o600)
  before=target.lstat();r=run(q,'read')
  check('damaged-read-refuses-'+damage,r.get('status')=='refused',r)
  r=run(q,'initialize');after=target.lstat()
  check('damaged-state-not-treated-as-missing-'+damage,r.get('status')=='refused' and before.st_ino==after.st_ino,r)
 for damage in ['symlink','hardlink','group-mode','missing-with-ledger']:
  q,_=initialized('lock-'+damage);old=lock(q);old.unlink()
  other=home/('lock-other-'+damage);other.touch(mode=0o600)
  if damage=='symlink':old.symlink_to(other)
  elif damage=='hardlink':os.link(other,old)
  elif damage=='group-mode':old.touch(mode=0o660);old.chmod(0o660)
  before=record(q).read_bytes();r=run(q,'read')
  check('unsafe-or-lost-lock-refuses-'+damage,r.get('status')=='refused' and record(q).read_bytes()==before,r)

 q,current=initialized('transitions');h=handle(current)
 r=run(q,'event',seat='left',handle=h,event=start_event());check('model-event-durably-published',r.get('status')=='ok' and json.loads(record(q).read_bytes())['seats']['left']['active'] is not None,r)
 before=record(q).read_bytes();r=run(q,'event',seat='left',handle=h,event=start_event())
 check('stale-callback-cannot-overwrite',r.get('status')=='refused' and record(q).read_bytes()==before,r)
 q,current=initialized('two-seats')
 ps=[process(q,'event',seat=seat,handle=handle(current,seat),event=start_event(nonce=n*32)) for seat,n in [('left','a'),('right','b')]]
 outs=[collect(p) for p in ps];v2=json.loads(record(q).read_bytes())
 check('concurrent-other-seat-writes-reload-and-preserve',all(r.get('status')=='ok' for r in outs) and v2['revision']==3 and all(v2['seats'][s]['active'] for s in ['left','right']),outs)
 q,current=initialized('same-seat');ps=[process(q,'event',seat='left',handle=handle(current),event=start_event(nonce=n*32)) for n in ['a','b']]
 outs=[collect(p) for p in ps];check('concurrent-same-seat-has-one-winner',sorted(r.get('status') for r in outs)==['ok','refused'],outs)

 # Inject faults only into private copies; product code contains no test hooks.
 def patched(name,marker,code,before=False):
  root=home/('source-'+name);d=root/'packaging';d.mkdir(parents=True)
  for name in ['input-file-store.pl','input-store.pl','input-state.pl','input-request-model.pl','input-transport.pl','lifecycle-model.pl','agent-change.pl','roster.pl','project-format.pl','project-record.pl']:
   shutil.copy2(ROOT/'packaging'/name,d/name)
  path=d/'input-file-store.pl';s=path.read_text();assert s.count(marker)==1,marker
  path.write_text(s.replace(marker,code+'\n'+marker if before else marker+'\n'+code));return root

 q=fixture('retained-live-parent-sync')
 root=patched('retained-live-parent-sync',"my ($s,$h)=@_;budget($s);", "if(defined($s->{state}) && identity_matches(info($h),info($s->{state}))) {die 'injected parent sync failure'}")
 r=run(q,'initialize',root=root)
 check('retained-live-directory-needs-parent-durability',r.get('status')=='refused' and not record(q).exists(),r)

 q,cur=initialized('cwd-cleanup-alarm')
 root=patched('cwd-cleanup-alarm',"chdir($saved) or fail('cwd-restore-failed');", "kill 'ALRM',$$;",before=True)
 before=record(q).read_bytes();r=run(q,'event',root=root,seat='left',handle=handle(cur),event=start_event())
 check('alarm-during-directory-cleanup-restores-cwd',r.get('status')=='refused' and record(q).read_bytes()==before,r)

 for label,marker,want,new in [
  ('file-sync','# INPUT_STORE_FILE_SYNC','refused',False),
  ('pre-rename','# INPUT_STORE_BEFORE_COMMIT_CHECK','refused',False),
  ('post-rename','# INPUT_STORE_AFTER_RENAME','uncertain',True),
  ('dir-sync','# INPUT_STORE_DIR_SYNC','uncertain',True)]:
  for fault in ['error','timeout']:
   root=patched(label+'-'+fault,marker,"die 'injected storage error';" if fault=='error' else 'Time::HiRes::sleep(.5);')
   q,cur=initialized(label+'-'+fault);before=record(q).read_bytes();began=time.monotonic()
   r=run(q,'event',root=root,remaining=.18,seat='left',handle=handle(cur),event=start_event());elapsed=time.monotonic()-began
   visible=json.loads(record(q).read_bytes())
   check('publication-class-'+label+'-'+fault,r.get('status')==want and elapsed<.9 and (visible['seats']['left']['active'] is not None)==new,(r,elapsed))
   if not new:check('precommit-original-bytes-'+label+'-'+fault,record(q).read_bytes()==before)
   r=run(q,'stabilize');check('recovery-stabilizes-'+label+'-'+fault,r.get('status')=='ok' and r.get('result',{}).get('durable') is True,r)

 for label,marker,new in [('before-rename','# INPUT_STORE_BEFORE_COMMIT_CHECK',False),('after-rename','# INPUT_STORE_AFTER_RENAME',True)]:
  q,cur=initialized('kill-'+label);ready=home/('kill-'+label+'.ready')
  code="open(my $mark,'>', '%s') or die $!;print {$mark} 'ready';close($mark);kill 'STOP',$$;"%ready
  root=patched('kill-'+label,marker,code);p=process(q,'event',root=root,seat='left',handle=handle(cur),event=start_event())
  end=time.monotonic()+3
  while not ready.exists() and p.poll() is None and time.monotonic()<end:time.sleep(.005)
  stopped=ready.exists()
  if p.poll() is None:p.kill()
  p.communicate(timeout=3)
  visible=json.loads(record(q).read_bytes());r=run(q,'stabilize')
  check('sigkill-atomic-state-'+label,stopped and r.get('status')=='ok' and (visible['seats']['left']['active'] is not None)==new,r)
  if not new:
   r=run(q,'event',seat='left',handle=handle(visible),event=start_event())
   check('orphan-stage-reclaimed-under-lock',r.get('status')=='ok' and not stage(q).exists(),r)

 q,cur=initialized('unsafe-stage');other=home/'stage-victim';other.write_text('retained');other.chmod(0o600);stage(q).symlink_to(other)
 r=run(q,'event',seat='left',handle=handle(cur),event=start_event())
 check('stage-link-not-followed-or-deleted',r.get('status')=='refused' and stage(q).is_symlink() and other.read_text()=='retained',r)
 q,cur=initialized('partial-stage');before=record(q).read_bytes()
 root=patched('partial-stage','# INPUT_STORE_STAGE_WRITE',"syswrite($out,'{');require POSIX;POSIX::_exit(88);")
 r=run(q,'event',root=root,seat='left',handle=handle(cur),event=start_event())
 check('partial-stage-never-becomes-canonical',r.get('status')=='process-error' and stage(q).read_bytes()==b'{' and record(q).read_bytes()==before,r)
 r=run(q,'event',seat='left',handle=handle(cur),event=start_event())
 check('partial-stage-recovery-needs-no-json-repair',r.get('status')=='ok' and not stage(q).exists(),r)

 # A renamed parent must never redirect the anchored write into its replacement.
 q,cur=initialized('directory-race');live=q/'state/live';parked=q/'state/parked';victim=live/'input-state.json'
 code="rename('%s','%s') or die $!;mkdir('%s',0700) or die $!;open(my $victim,'>','%s') or die $!;print {$victim} 'replacement';close($victim);"%(live,parked,live,victim)
 root=patched('directory-race','# INPUT_STORE_BEFORE_COMMIT_CHECK',code)
 r=run(q,'event',root=root,seat='left',handle=handle(cur),event=start_event())
 check('parent-replacement-cannot-redirect-write',r.get('status')=='refused' and victim.read_text()=='replacement' and json.loads((parked/'input-state.json').read_bytes())==cur,r)
 for label,marker in [('rename-window','# INPUT_STORE_RENAME'),('after-rename','# INPUT_STORE_AFTER_RENAME')]:
  q,cur=initialized('directory-'+label);live=q/'state/live';parked=q/'state/parked';victim=live/'input-state.json'
  code="rename('%s','%s') or die $!;mkdir('%s',0700) or die $!;open(my $victim,'>','%s') or die $!;print {$victim} 'replacement';close($victim);"%(live,parked,live,victim)
  root=patched('directory-'+label,marker,code)
  r=run(q,'event',root=root,seat='left',handle=handle(cur),event=start_event())
  check('anchored-publication-'+label,r.get('status')=='uncertain' and victim.read_text()=='replacement' and json.loads((parked/'input-state.json').read_bytes())['seats']['left']['active'] is not None,r)

 q,cur=initialized('lock-race');code="rename('input-state.lock','displaced.lock') or die $!;sysopen(my $replacement,'input-state.lock',O_WRONLY|O_CREAT|O_EXCL,0600) or die $!;close($replacement);"
 root=patched('lock-race','# INPUT_STORE_BEFORE_COMMIT_CHECK',code);before=record(q).read_bytes()
 r=run(q,'event',root=root,seat='left',handle=handle(cur),event=start_event())
 check('lock-identity-rechecked-before-publication',r.get('status')=='refused' and record(q).read_bytes()==before,r)
 print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
