"""Real queue bootstrap publications in disposable state; no runtime authority."""
import copy, fcntl, hashlib, json, os, shutil, stat, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock O_NOFOLLOW O_NONBLOCK);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-queue-store.pl";
 my $end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//2);
 my $outer={collab=>$a->{collab},id=>'fixture',identity=>MercuryChange::identity($a->{collab})};
 my $seat=$a->{seat}//'left';my $id=$a->{queue_id}//($seat eq 'left'?'a'x32:'b'x32);
 if($a->{bare_observation}) {
  no warnings 'redefine';
  *MercuryInputFileStore::stabilize=sub {MercuryInputFileStore::read_current($_[0])};
 }
 if($a->{op} eq 'enqueue') {
  $out=MercuryInputQueueStore::enqueue($outer,$seat,$end,$id,$a->{item},JSON::PP::true);
 }else {
  sysopen(my $team,"$a->{collab}/state/team.lock",O_RDWR|O_NOFOLLOW|O_NONBLOCK) or die $!;
  until(flock($team,LOCK_EX|LOCK_NB)) {die 'fixture team deadline' if clock_gettime(CLOCK_MONOTONIC)>=$end;sleep .005}
  $outer->{lock}=$team;$outer->{mode}='exclusive';
  $out=MercuryInputStore::with_store($outer,$end,sub {
   my($s)=@_;
   if($a->{op} eq 'initialize') {
    my %scopes;
    for my $name(qw(left right)) {
     $scopes{$name}={project_id=>'fixture',launch_id=>'l-fixture',seat=>$name,
      socket=>{path=>"$a->{collab}/fixture.sock",device=>1,inode=>2},server=>{pid=>100,start=>'server'},
      session=>'$1',created=>123,window=>'@1',pane=>$name eq 'left'?'%1':'%2',
      process=>{pid=>$name eq 'left'?101:102,start=>'provider-'.$name}};
    }
    return MercuryInputStore::initialize($s,MercuryInputState::initialize({project_id=>'fixture',
     collaboration=>$outer->{identity},app=>MercuryChange::identity("$a->{collab}/app")},\%scopes,'boot-fixture'));
   }
   if($a->{op} eq 'event') {
    my $r=MercuryInputStore::stabilize($s);
    return MercuryInputStore::apply_event($s,$seat,MercuryInputState::handle($r->{value},$seat),$a->{event});
   }
   if($a->{op} eq 'bootstrap') {
    my $r=MercuryInputQueueStore::bootstrap($s,$outer,$seat,$end,$id);
    die $r->{reason} unless $r->{status} eq 'ok';return $r->{result};
   }
   die 'unknown fixture operation';
  });close($team);
 }
 1;
} or $out={status=>'fixture-error',reason=>"$@"};
print $j->encode($out);
'''

def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-550:],flush=True)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def item(n=1):return dict(id=f'{n:032x}',launch_id='l-fixture',token='token',tuple=dict(participant='codex',kind='codex',incarnation=1),dispatch=dict(fingerprint='d'*64,cap='ordinary',transport='peer'),prompt='queued instruction')

with tempfile.TemporaryDirectory(prefix='mercury-queue-bootstrap-') as td:
 home=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 def fixture(name):
  c=home/name/'fixture';(c/'state/live').mkdir(parents=True,mode=0o700);(c/'state/team.lock').touch(mode=0o600);(c/'app').mkdir(mode=0o700);return c
 def run(c,op,root=ROOT,**kw):
  r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(collab=str(c),op=op,**kw)),env=env,text=True,capture_output=True,timeout=6)
  return json.loads(r.stdout) if r.returncode==0 else dict(status='process-error',code=r.returncode,reason=r.stderr)
 def ledger(c):return c/'state/live/input-state.json'
 def queue(c,seat='left'):return c/'state/live'/f'input-queue-{seat}.json'
 def read(f):return json.loads(f.read_bytes())
 def write(f,v):f.write_text(json.dumps(v,sort_keys=True,separators=(',',':')));f.chmod(0o600)
 def fresh(name):
  c=fixture(name);r=run(c,'initialize');assert r.get('status')=='ok',r;return c
 def patch(name,filename,marker,code):
  root=home/('patched-'+name);p=root/'packaging';p.mkdir(parents=True)
  for f in ['input-queue-store.pl','input-queue-model.pl','input-file-store.pl','input-store.pl','input-state.pl','input-request-model.pl','input-transport.pl','lifecycle-model.pl','agent-change.pl','roster.pl','project-format.pl','project-record.pl']:shutil.copy2(ROOT/'packaging'/f,p/f)
  f=p/filename;s=f.read_text();assert s.count(marker)==1,(marker,s.count(marker));f.write_text(s.replace(marker,marker+'\n'+code));return root

 c=fixture('initial');r=run(c,'initialize');check('bootstrap-module-loads',r.get('status')=='ok',r)
 if r.get('status')!='ok':print(f'{passed} passed; {failed} failed');sys.exit(1)
 v=read(ledger(c));check('fresh-ledger-distinguishes-unreserved-queues',all(v['seats'][s]['queue_bootstrap'] is None for s in ['left','right']))
 r=run(c,'bootstrap');check('durable-bootstrap-completes',r.get('status')=='ok',r)
 if r.get('status')!='ok':print(f'{passed} passed; {failed} failed');sys.exit(1)
 l=read(ledger(c));q=read(queue(c));m=l['seats']['left']['queue_bootstrap']
 check('initialized-before-first-delivery',l['seats']['left']['sequence']==0 and m['phase']=='initialized' and q['phase']=='ready')
 check('ready-queue-binds-retained-ledger-receipt',q['bootstrap']==dict(pending_sha256=m['pending_sha256'],ledger_sha256=m['ledger_sha256']) and q['queue_id']==m['queue_id'])
 check('bootstrap-preserves-partner',l['seats']['right']==v['seats']['right'] and not queue(c,'right').exists())
 check('bootstrap-returns-durable-receipts',r['result']['ledger']['durable'] is True and r['result']['queue']['durable'] is True)
 before=(ledger(c).read_bytes(),queue(c).read_bytes());r=run(c,'bootstrap')
 check('completed-bootstrap-retry-is-read-only',r.get('status')=='ok' and before==(ledger(c).read_bytes(),queue(c).read_bytes()),r)
 check('persistent-files-owner-only',all(stat.S_IMODE(p.stat().st_mode)==0o600 for p in [ledger(c),queue(c),c/'state/live/input-queue-left.lock']))
 r=run(c,'bootstrap',queue_id='f'*32);check('bootstrap-cannot-replace-queue-identity',r.get('status')=='refused' and before==(ledger(c).read_bytes(),queue(c).read_bytes()),r)
 queue(c).unlink();r=run(c,'bootstrap')
 check('missing-initialized-queue-never-resets-at-sequence-zero',r.get('status')=='refused' and 'initialized-queue-missing' in r.get('reason','') and not queue(c).exists(),r)
 r=run(c,'enqueue',item=item());check('enqueue-never-lazily-creates-missing-queue',r.get('status')=='refused' and not queue(c).exists(),r)

 for missing in ['input-queue-left.lock','input-queue-left.json','both','live']:
  c=fresh('existing-enqueue-'+missing);assert run(c,'bootstrap')['status']=='ok'
  paths=['input-queue-left.lock','input-queue-left.json'] if missing=='both' else [missing]
  for name in paths:
   p=c/'state/live' if name=='live' else c/'state/live'/name
   p.rename(c/('removed-'+name))
  before={str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file()}
  r=run(c,'enqueue',item=item())
  after={str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file()}
  check('initialized-enqueue-never-recreates-'+missing,r.get('status')=='refused' and before==after and (c/'state/live').exists()==(missing!='live'),r)

 for stage in ['RESERVED','PENDING','INITIALIZED','READY']:
  c=fresh('cut-'+stage);mut=patch(stage,'input-queue-store.pl','# QUEUE_BOOTSTRAP_'+stage,"kill 'KILL',$$;")
  r=run(c,'bootstrap',root=mut);check('actual-writer-death-'+stage,r.get('code')==-9,r)
  m=read(ledger(c))['seats']['left']['queue_bootstrap'];expected='reserved' if stage in ['RESERVED','PENDING'] else 'initialized'
  check('retained-marker-after-death-'+stage,m['phase']==expected)
  if stage=='RESERVED':check('reservation-precedes-queue-creation',not queue(c).exists())
  else:check('queue-phase-after-death-'+stage,read(queue(c))['phase']==('ready' if stage=='READY' else 'pending'))
  if stage=='READY':assert run(c,'enqueue',item=item())['status']=='ok'
  r=run(c,'bootstrap');check('same-identity-recovers-after-death-'+stage,r.get('status')=='ok' and read(queue(c))['phase']=='ready' and read(queue(c))['queue_id']=='a'*32,r)
  if stage=='READY':check('bootstrap-recovery-preserves-new-arrivals',read(queue(c))['rows'][0]['item']==item())
  for name in ['input-state.lock','input-queue-left.lock']:
   with (c/'state/live'/name).open('r+') as f:
    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free=True
    except BlockingIOError:free=False
   check('death-releases-'+stage+'-'+name,free)

 for layout,phase in [('ledger','reserved'),('queue-left','pending'),('ledger','initialized'),('queue-left','ready')]:
  label=layout+'-'+phase;c=fresh('rename-'+label)
  field="$v->{seats}{left}{queue_bootstrap}{phase}" if layout=='ledger' else "$v->{phase}"
  code="if($s->{layout} eq '"+layout+"' && "+field+" eq '"+phase+"') {die 'publication acknowledgement lost before directory sync'}"
  mut=patch('rename-'+label,'input-file-store.pl','# INPUT_STORE_AFTER_RENAME',code)
  r=run(c,'bootstrap',root=mut);check('post-rename-uncertain-'+label,r.get('status')=='uncertain',r)
  r=run(c,'bootstrap');check('post-rename-recovery-stabilizes-'+label,r.get('status')=='ok' and read(queue(c))['phase']=='ready',r)

 c=fresh('lost-reply');mut=patch('lost-reply','input-queue-store.pl','# QUEUE_BOOTSTRAP_PENDING',"die 'lost pending reply';")
 r=run(c,'bootstrap',root=mut);check('inner-queue-publication-makes-outer-uncertain',r.get('status')=='uncertain',r)
 r=run(c,'enqueue',item=item());check('pending-queue-cannot-accept-work',r.get('status')=='refused' and read(queue(c))['rows']==[],r)
 r=run(c,'bootstrap');check('lost-reply-recovers-same-bootstrap',r.get('status')=='ok',r)
 c=fresh('bare-ledger');before=ledger(c).read_bytes();r=run(c,'bootstrap',bare_observation=True)
 check('bootstrap-requires-durable-ledger-before-reservation',r.get('status')=='refused' and 'durable-observation-required' in r.get('reason','') and ledger(c).read_bytes()==before and not queue(c).exists(),r)
 c=fresh('bare-queue');assert run(c,'bootstrap')['status']=='ok';before=queue(c).read_bytes();r=run(c,'enqueue',item=item(),bare_observation=True)
 check('enqueue-requires-stabilized-queue',r.get('status')=='refused' and queue(c).read_bytes()==before,r)
 c=fresh('orphan');assert run(c,'bootstrap')['status']=='ok';v=read(ledger(c));v['seats']['left']['queue_bootstrap']=None;write(ledger(c),v);before=queue(c).read_bytes();r=run(c,'bootstrap')
 check('orphan-ready-queue-cannot-mint-initialization-proof',r.get('status')=='refused' and 'orphan-queue' in r.get('reason','') and queue(c).read_bytes()==before,r)
 c=fresh('wrong-receipt');assert run(c,'bootstrap')['status']=='ok';q=read(queue(c));q['bootstrap']['ledger_sha256']='f'*64;write(queue(c),q);before=queue(c).read_bytes();r=run(c,'bootstrap')
 check('ready-queue-must-match-retained-ledger-receipt',r.get('status')=='refused' and 'receipt-mismatch' in r.get('reason','') and queue(c).read_bytes()==before,r)
 c=fresh('wrong-seat');assert run(c,'bootstrap')['status']=='ok';q=read(queue(c));q['seat']='right'
 # Compute a valid other-seat genesis digest; the typed path must still refuse it.
 genesis={**copy.deepcopy(q),'revision':1,'phase':'pending','bootstrap':None,'rows':[],'terminal':None}
 q['bootstrap']['pending_sha256']=digest(genesis);write(queue(c),q);before=queue(c).read_bytes();r=run(c,'bootstrap')
 check('typed-left-store-rejects-valid-right-seat-record',r.get('status')=='refused' and 'queue-seat-mismatch' in r.get('reason','') and queue(c).read_bytes()==before,r)
 c=fresh('queue-lock-deadline');(c/'state/live/input-queue-left.lock').touch(mode=0o600);before=ledger(c).read_bytes()
 with (c/'state/live/input-queue-left.lock').open('r+') as f:
  fcntl.flock(f,fcntl.LOCK_EX);began=time.monotonic();r=run(c,'bootstrap',remaining=.12);elapsed=time.monotonic()-began
 check('bootstrap-inherits-deadline-while-queue-locked',r.get('status')=='refused' and elapsed<.8 and ledger(c).read_bytes()==before and not queue(c).exists(),(r,elapsed))
 r=run(c,'bootstrap');check('persistent-lock-alone-is-not-initialization',r.get('status')=='ok',r)
 c=fresh('reservation-timeout');mut=patch('reservation-timeout','input-queue-store.pl','# QUEUE_BOOTSTRAP_RESERVED','Time::HiRes::sleep 20;')
 began=time.monotonic();r=run(c,'bootstrap',root=mut,remaining=.15);elapsed=time.monotonic()-began
 check('post-reservation-timeout-is-uncertain-and-bounded',r.get('status')=='uncertain' and elapsed<.8 and not queue(c).exists(),(r,elapsed))
 r=run(c,'bootstrap');check('post-reservation-timeout-recovers-same-identity',r.get('status')=='ok' and read(queue(c))['queue_id']=='a'*32,r)

 c=fresh('independent');assert run(c,'bootstrap')['status']=='ok';assert run(c,'bootstrap',seat='right')['status']=='ok'
 q=read(queue(c));q['rows']=[dict(item=item(n),stage='unclaimed',claim=None) for n in range(1,65)];q['revision']+=64;write(queue(c),q);before=queue(c).read_bytes()
 r=run(c,'enqueue',item=item(65));check('actual-full-queue-named-refusal-preserves-rows',r.get('status')=='refused' and 'input-queue-full' in r.get('reason','') and queue(c).read_bytes()==before,r)
 with (c/'state/team.lock').open('r+') as team,(c/'state/live/input-queue-left.lock').open('r+') as left:
  fcntl.flock(team,fcntl.LOCK_SH);fcntl.flock(left,fcntl.LOCK_EX);r=run(c,'enqueue',seat='right',item=item(65))
 check('full-locked-left-does-not-block-partner-enqueue',r.get('status')=='ok' and len(read(queue(c,'right'))['rows'])==1 and queue(c).read_bytes()==before,r)
 before=queue(c,'right').read_bytes();r=run(c,'enqueue',seat='right',queue_id='f'*32,item=item(66))
 check('enqueue-binds-persisted-queue-identity',r.get('status')=='refused' and queue(c,'right').read_bytes()==before,r)

 for label,mutate in [('missing-marker',lambda v:v['seats']['left'].pop('queue_bootstrap')),('numeric-phase',lambda v:v['seats']['left']['queue_bootstrap'].__setitem__('phase',1)),('missing-ledger-receipt',lambda v:v['seats']['left']['queue_bootstrap'].__setitem__('ledger_sha256',None))]:
  c=fresh('invalid-'+label);assert run(c,'bootstrap')['status']=='ok';v=read(ledger(c));mutate(v);write(ledger(c),v);before=queue(c).read_bytes();r=run(c,'bootstrap')
  check('corrupt-bootstrap-evidence-refuses-'+label,r.get('status')=='refused' and queue(c).read_bytes()==before,r)
 c=fresh('deadline');before=ledger(c).read_bytes();r=run(c,'bootstrap',remaining=-.01)
 check('expired-bootstrap-does-not-publish',r.get('status')=='refused' and ledger(c).read_bytes()==before and not queue(c).exists(),r)
 print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
