"""Actual delivery-state publications and crash repair; no tmux or live authority."""
import copy, hashlib, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Fcntl qw(:DEFAULT :flock O_NOFOLLOW O_NONBLOCK);
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC sleep);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-queue-bridge.pl";
 my $end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//2);
 my $outer={collab=>$a->{collab},id=>'fixture',identity=>MercuryChange::identity($a->{collab})};
 my $seat=$a->{seat}//'left';my $id=$seat eq 'left'?'a'x32:'b'x32;
 if($a->{bare_observation}) {no warnings 'redefine';*MercuryInputFileStore::stabilize=sub {MercuryInputFileStore::read_current($_[0])}}
 if($a->{bare_queue}) {
  my $original=\&MercuryInputFileStore::stabilize;no warnings 'redefine';
  *MercuryInputFileStore::stabilize=sub {$_[0]{layout} eq 'ledger'?$original->($_[0]):MercuryInputFileStore::read_current($_[0])};
 }
 if($a->{op} eq 'enqueue') {$out=MercuryInputQueueStore::enqueue($outer,$seat,$end,$id,$a->{item},JSON::PP::true)}
 else {
  sysopen(my $team,"$a->{collab}/state/team.lock",O_RDWR|O_NOFOLLOW|O_NONBLOCK) or die $!;
  until(flock($team,LOCK_EX|LOCK_NB)) {die 'fixture team deadline' if clock_gettime(CLOCK_MONOTONIC)>=$end;sleep .005}
  $outer->{lock}=$team;$outer->{mode}='exclusive';my $op=$a->{op};
  if($op eq 'initialize' || $op eq 'bootstrap' || $op eq 'event') {
   $out=MercuryInputStore::with_store($outer,$end,sub {
    my($s)=@_;
    if($op eq 'initialize') {
     my %scopes;
     for my $name(qw(left right)) {$scopes{$name}={project_id=>'fixture',launch_id=>'l-fixture',seat=>$name,
      socket=>{path=>"$a->{collab}/fixture.sock",device=>1,inode=>2},server=>{pid=>100,start=>'server'},session=>'$1',created=>123,window=>'@1',
      pane=>$name eq 'left'?'%1':'%2',process=>{pid=>$name eq 'left'?101:102,start=>'provider-'.$name}}}
     return MercuryInputStore::initialize($s,MercuryInputState::initialize({project_id=>'fixture',collaboration=>$outer->{identity},
      app=>MercuryChange::identity("$a->{collab}/app")},\%scopes,'boot-fixture'));
    }
    if($op eq 'bootstrap') {my $r=MercuryInputQueueStore::bootstrap($s,$outer,$seat,$end,$id);die $r->{reason} unless $r->{status} eq 'ok';return $r->{result}}
    my $l=MercuryInputStore::stabilize($s);return MercuryInputStore::apply_event($s,$seat,MercuryInputState::handle($l->{value},$seat),$a->{event});
   });
  }elsif($op eq 'start') {$out=MercuryInputQueueBridge::start_queued($outer,$seat,$end,$a->{request})}
  elsif($op eq 'direct') {$out=MercuryInputQueueBridge::start_direct($outer,$seat,$end,$a->{request})}
  elsif($op eq 'repair') {$out=MercuryInputQueueBridge::repair($outer,$seat,$end,$a->{request})}
  elsif($op eq 'finish') {$out=MercuryInputQueueBridge::finish($outer,$seat,$end,$a->{request})}
  elsif($op eq 'finish-retired') {$out=MercuryInputQueueBridge::finish_retired($outer,$seat,$end,$a->{request})}
  elsif($op eq 'drop-replay') {$out=MercuryInputQueueBridge::drop_replay($outer,$seat,$end,$a->{request})}
  elsif($op eq 'release') {$out=MercuryInputQueueBridge::release_claim($outer,$seat,$end,$a->{request})}
  elsif($op eq 'inspect') {$out=MercuryInputQueueBridge::inspect($outer,$end,$a->{clock})}
  else {die 'unknown fixture operation'}
  close($team);
 }
 1;
} or $out={status=>'fixture-error',reason=>"$@"};
print $j->encode($out);
'''

def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-600:],flush=True)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def item(n=1,cap='workflow:old'):return dict(id=f'{n:032x}',launch_id='l-fixture',token='token',tuple=dict(participant='codex',kind='codex',incarnation=1),dispatch=dict(fingerprint='d'*64,cap=cap,transport='peer'),prompt='queued instruction')
worker=dict(pid=201,start='worker-start');clock=dict(id='boot-fixture',now=100)

with tempfile.TemporaryDirectory(prefix='mercury-queue-bridge-') as td:
 home=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),AGY_CLI_DISABLE_AUTO_UPDATE='true')
 def fixture(name):
  c=home/name/'fixture';(c/'state/live').mkdir(parents=True,mode=0o700);(c/'state/team.lock').touch(mode=0o600);(c/'app').mkdir(mode=0o700);return c
 def run(c,op,root=ROOT,seat='left',**kw):
  r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(collab=str(c),op=op,seat=seat,**kw)),env=env,text=True,capture_output=True,timeout=6)
  return json.loads(r.stdout) if r.returncode==0 else dict(status='process-error',code=r.returncode,reason=r.stderr)
 def ledger(c):return c/'state/live/input-state.json'
 def queue(c,seat='left'):return c/'state/live'/f'input-queue-{seat}.json'
 def read(f):return json.loads(f.read_bytes())
 def snap(c):return (ledger(c).read_bytes(),queue(c).read_bytes() if queue(c).exists() else None)
 def handle(v,seat='left'):
  s=v['seats'][seat];a=s['active'];return dict(binding_digest=digest({k:v[k] for k in ['project_id','collaboration','app']}),seat=seat,scope_digest=digest(s['scope']),clock_id=s['clock_id'],revision=s['revision'],sequence=s['sequence'],nonce=a['origin']['nonce'] if a else None,generation=a['owner']['generation'] if a else 0)
 def origin(i,queued=True,nonce='c'*32):return dict(kind='delivery',nonce=nonce,token=i['token'],tuple=i['tuple'],dispatch=i['dispatch'],payload=i['prompt'],budget=dict(clock_id='boot-fixture',started=100,deadline=110),limits=dict(text=2,submit=3),inbox=None,row_id=i['id'] if queued else None)
 def start_request(c,i=None,queued=True,seat='left',nonce='c'*32):
  i=i or item();r=dict(predecessor=handle(read(ledger(c)),seat),origin=origin(i,queued,nonce),worker=worker,clock=clock)
  if queued:r.update(row_id=i['id'],row_sha256=digest(i))
  return r
 def continuation(i=None,nonce='c'*32,sequence=1,w=worker,absence=None):return dict(episode=dict(row_id=(i or item())['id'],sequence=sequence,nonce=nonce),worker=w,absence=absence)
 def prime(name):
  c=fixture(name);assert run(c,'initialize')['status']=='ok'
  for seat in ['left','right']:assert run(c,'bootstrap',seat=seat)['status']=='ok'
  assert run(c,'enqueue',item=item())['status']=='ok';return c
 def patch(name,filename,marker,code):
  root=home/('patched-'+name);p=root/'packaging';p.mkdir(parents=True)
  for f in ['input-queue-bridge.pl','input-queue-store.pl','input-queue-model.pl','input-file-store.pl','input-store.pl','input-state.pl','input-request-model.pl','input-transport.pl','lifecycle-model.pl','agent-change.pl','roster.pl','project-format.pl','project-record.pl']:shutil.copy2(ROOT/'packaging'/f,p/f)
  f=p/filename;s=f.read_text();assert s.count(marker)==1,(marker,s.count(marker));f.write_text(s.replace(marker,marker+'\n'+code));return root
 def expire(c):assert run(c,'event',event=dict(type='expire',clock=dict(id='boot-fixture',now=110)))['status']=='ok'

 standalone=subprocess.run(['perl','-e','require $ARGV[0];',str(ROOT/'packaging/input-queue-bridge.pl')],env=env,text=True,capture_output=True,timeout=6)
 check('standalone-module-loads-with-own-imports',standalone.returncode==0,standalone.stderr)
 c=fixture('initial');r=run(c,'initialize');check('bridge-module-loads',r.get('status')=='ok',r)
 if r.get('status')!='ok':print(f'{passed} passed; {failed} failed');sys.exit(1)
 for phase in ['neither','left-only']:
  if phase=='left-only':assert run(c,'bootstrap')['status']=='ok';assert run(c,'enqueue',item=item())['status']=='ok'
  before=snap(c);r=run(c,'direct',request=start_request(c,queued=False))
  check('direct-needs-both-queue-initializations-'+phase,r.get('status')=='refused' and 'input-unavailable-queue-bootstrap' in r.get('reason','') and snap(c)==before,r)
  if phase=='left-only':
   r=run(c,'start',request=start_request(c));check('queued-start-needs-partner-initialization',r.get('status')=='refused' and snap(c)==before,r)
   r=run(c,'inspect',clock=clock);view=r.get('result',{}).get('seats',{}).get('left',{})
   check('status-shows-left-unavailable-until-partner-initialized',r.get('status')=='ok' and r['result'].get('initialization_complete') is False and view.get('reason')=='input-unavailable-queue-bootstrap' and view.get('queued')==1,r)

 c=fixture('partner-pending');assert run(c,'initialize')['status']=='ok';assert run(c,'bootstrap')['status']=='ok';assert run(c,'enqueue',item=item())['status']=='ok'
 mut=patch('partner-pending','input-queue-store.pl','# QUEUE_BOOTSTRAP_INITIALIZED',"kill 'KILL',$$;")
 assert run(c,'bootstrap',seat='right',root=mut)['code']==-9
 before=snap(c);r=run(c,'direct',request=start_request(c,queued=False))
 check('initialized-partner-marker-is-not-ready-queue-proof',r.get('status')=='refused' and snap(c)==before,r)
 r=run(c,'inspect',clock=clock);view=r.get('result',{}).get('seats',{}).get('left',{})
 check('pending-partner-queue-is-visible-as-startup-unavailable',r.get('status')=='ok' and r['result'].get('initialization_complete') is False and view.get('reason')=='input-unavailable-queue-bootstrap',r)

 c=prime('complete');before_right=read(ledger(c))['seats']['right'];r=run(c,'start',request=start_request(c))
 check('four-stage-start-completes',r.get('status')=='ok' and read(queue(c))['rows'][0]['stage']=='associated' and read(ledger(c))['seats']['left']['active']['queue']['stage']=='associated',r)
 check('start-returns-durable-pair',r['result']['ledger']['durable'] is True and r['result']['queue']['durable'] is True)
 check('start-preserves-partner',read(ledger(c))['seats']['right']==before_right)
 proof=read(ledger(c))['seats']['left']['active']['queue']['receipt'];check('ledger-receipt-is-actual-queue-file-hash',proof['queue_sha256']==hashlib.sha256(queue(c).read_bytes()).hexdigest())
 expire(c);r=run(c,'finish',request=continuation());l=read(ledger(c));q=read(queue(c))
 check('terminal-row-ack-complete-in-order',r.get('status')=='ok' and not q['rows'] and q['terminal']['nonce']=='c'*32 and l['seats']['left']['active'] is None and l['seats']['left']['terminal_sequence']==1,r)
 before=snap(c);r=run(c,'finish',request=continuation());check('completed-finish-retry-is-read-only',r.get('status')=='ok' and snap(c)==before,r)
 assert run(c,'direct',request=start_request(c,queued=False,nonce='d'*32))['status']=='ok';before=snap(c);r=run(c,'finish',request=continuation())
 check('old-completed-finish-does-not-touch-new-active-episode',r.get('status')=='ok' and snap(c)==before,r)

 for cut in ['CLAIM','START','ASSOCIATION','RECEIPT']:
  c=prime('start-cut-'+cut);request=start_request(c);mut=patch(cut,'input-queue-bridge.pl','# QUEUE_BRIDGE_'+cut,"kill 'KILL',$$;")
  r=run(c,'start',request=request,root=mut);check('actual-start-writer-death-'+cut,r.get('code')==-9,r)
  assert run(c,'enqueue',item=item(2,cap='workflow:new'))['status']=='ok'
  before=snap(c);r=run(c,'direct',request=start_request(c,queued=False,nonce='d'*32));check('protected-row-gates-direct-'+cut,r.get('status')=='refused' and snap(c)==before,r)
  if cut=='CLAIM':
   r=run(c,'inspect',clock=dict(id='boot-fixture',now=150));s=r.get('result',{}).get('seats',{}).get('left',{})
   check('unstarted-claim-status-has-row-age-and-counts',r.get('status')=='ok' and s.get('reason')=='claimed-row-reconciliation-required' and s.get('row_id')==item()['id'] and s.get('age_seconds')==50 and s.get('in_flight')==1 and s.get('queued')==1 and item()['id'] in s.get('message',''),r)
   req=dict(episode=continuation()['episode'],proof=dict(kind='absent',process=worker))
   r=run(c,'release',request=req);check('exact-unstarted-claim-release-preserves-both-rows',r.get('status')=='ok' and len(read(queue(c))['rows'])==2 and read(ledger(c))['seats']['left']['sequence']==0,r)
   r=run(c,'start',request=start_request(c));check('selected-old-row-starts-below-new-priority',r.get('status')=='ok' and read(ledger(c))['seats']['left']['active']['origin']['row_id']==item()['id'],r)
  else:
   r=run(c,'repair',request=continuation());check('repairs-same-episode-'+cut,r.get('status')=='ok' and read(ledger(c))['seats']['left']['active']['origin']==request['origin'] and read(ledger(c))['seats']['left']['sequence']==1,r)
  expire(c);r=run(c,'finish',request=continuation());check('retirement-preserves-new-priority-'+cut,r.get('status')=='ok' and [x['item']['id'] for x in read(queue(c))['rows']]==[item(2)['id']],r)

 for cut in ['ROW_RETIRED','ACK','COMPLETE']:
  c=prime('finish-cut-'+cut);assert run(c,'start',request=start_request(c))['status']=='ok';expire(c)
  mut=patch(cut,'input-queue-bridge.pl','# QUEUE_BRIDGE_'+cut,"kill 'KILL',$$;")
  r=run(c,'finish',request=continuation(),root=mut);check('actual-terminal-writer-death-'+cut,r.get('code')==-9,r)
  r=run(c,'finish',request=continuation());check('terminal-repair-finishes-exact-episode-'+cut,r.get('status')=='ok' and read(ledger(c))['seats']['left']['terminal_sequence']==1 and not read(queue(c))['rows'],r)

 c=prime('adoption');mut=patch('adoption','input-queue-bridge.pl','# QUEUE_BRIDGE_START',"kill 'KILL',$$;");assert run(c,'start',request=start_request(c),root=mut)['code']==-9
 replacement=dict(pid=202,start='replacement');before=snap(c);r=run(c,'repair',request=continuation(w=replacement))
 check('new-worker-cannot-repair-without-exact-absence',r.get('status')=='refused' and snap(c)==before,r)
 r=run(c,'repair',request=continuation(w=replacement,absence=dict(process=worker,state='absent')))
 check('proved-adoption-preserves-original-episode',r.get('status')=='ok' and read(ledger(c))['seats']['left']['active']['owner']==dict(process=replacement,generation=2),r)
 before=snap(c);r=run(c,'repair',request=continuation());check('old-worker-cannot-continue-after-adoption',r.get('status')=='refused' and snap(c)==before,r)

 c=prime('expired-repair');mut=patch('expired-repair','input-queue-bridge.pl','# QUEUE_BRIDGE_START',"kill 'KILL',$$;")
 assert run(c,'start',request=start_request(c),root=mut)['code']==-9
 r=run(c,'repair',request=continuation());expire(c);r=run(c,'finish',request=continuation())
 check('association-repair-does-not-renew-original-deadline',r.get('status')=='ok' and read(ledger(c))['seats']['left']['last_outcome']['status']=='unissued',r)
 c=prime('retired');assert run(c,'start',request=start_request(c))['status']=='ok';s=read(ledger(c))['seats']['left'];a=s['active']
 proof=dict(owner='launcher-boot',stage='before-begin-launch',scope_sha256=digest(s['scope']),target_state='gone',process=dict(state='absent',identity=s['scope']['process']),worker=dict(state='absent',identity=a['owner']['process'],generation=a['owner']['generation']),evidence_sha256='e'*64)
 assert run(c,'event',event=dict(type='retire-runtime',clock=dict(id='new-boot',now=5),proof=proof))['status']=='ok'
 before=snap(c);r=run(c,'finish',request=continuation());check('ordinary-worker-cannot-finish-retired-runtime',r.get('status')=='refused' and snap(c)==before,r)
 retired_request=dict(episode=continuation()['episode'],retirement_sha256=digest(read(ledger(c))['seats']['left']['retirement']))
 r=run(c,'finish-retired',request={**retired_request,'retirement_sha256':'f'*64});check('retired-finish-needs-exact-durable-retirement',r.get('status')=='refused' and snap(c)==before,r)
 r=run(c,'finish-retired',request=retired_request);check('launcher-retirement-finishes-without-new-worker-lease',r.get('status')=='ok' and read(ledger(c))['seats']['left']['last_outcome']['retirement_sha256']==retired_request['retirement_sha256'],r)
 before=snap(c);r=run(c,'finish-retired',request=retired_request);check('retired-finish-retry-is-read-only',r.get('status')=='ok' and snap(c)==before,r)

 c=prime('rolled-history');mut=patch('rolled-history','input-queue-bridge.pl','# QUEUE_BRIDGE_CLAIM',"kill 'KILL',$$;")
 assert run(c,'start',request=start_request(c),root=mut)['code']==-9
 for n in ['d','e']:
  # Deliberately bypass the new bridge gate to retain the review's failure model.
  assert run(c,'event',event=dict(type='start',origin=origin(item(),queued=False,nonce=n*32),worker=worker,clock=clock))['status']=='ok'
  expire(c);assert run(c,'event',event=dict(type='complete'))['status']=='ok'
 assert run(c,'enqueue',item=item(2,cap='workflow:new'))['status']=='ok';before=snap(c)
 for label,current in [('old',dict(id='boot-fixture',now=999999)),('different-clock',dict(id='new-boot',now=5))]:
  r=run(c,'inspect',clock=current);view=r.get('result',{}).get('seats',{}).get('left',{})
  check('unresolved-claim-visible-'+label,r.get('status')=='ok' and view.get('reason')=='claimed-row-reconciliation-required' and view.get('row_id')==item()['id'] and (view.get('age_seconds')==999899 if label=='old' else view.get('age_seconds') is None) and snap(c)==before,r)
 r=run(c,'release',request=dict(episode=continuation()['episode'],proof=dict(kind='absent',process=worker)))
 check('old-claim-age-cannot-replace-lost-outcome-proof',r.get('status')=='refused' and snap(c)==before,r)
 r=run(c,'drop-replay',request=dict(episode=continuation()['episode']));check('bridge-cannot-drop-unstarted-claim-as-replay',r.get('status')=='refused' and snap(c)==before,r)

 c=prime('replay');assert run(c,'start',request=start_request(c))['status']=='ok';saved=read(queue(c))['rows'][0];expire(c);assert run(c,'finish',request=continuation())['status']=='ok'
 q=read(queue(c));q['rows'].append(saved);queue(c).write_text(json.dumps(q));before=ledger(c).read_bytes();r=run(c,'drop-replay',request=dict(episode=continuation()['episode']))
 check('bridge-drops-only-proved-associated-replay',r.get('status')=='ok' and not read(queue(c))['rows'] and ledger(c).read_bytes()==before,r)

 c=prime('partner');assert run(c,'start',request=start_request(c))['status']=='ok';assert run(c,'enqueue',seat='right',item=item())['status']=='ok';left=read(ledger(c))['seats']['left']
 r=run(c,'start',seat='right',request=start_request(c,seat='right',nonce='d'*32))
 check('partner-delivery-preserves-existing-left-episode',r.get('status')=='ok' and read(ledger(c))['seats']['left']==left,r)

 c=prime('queue-only-effect');mut=patch('queue-only-effect','input-queue-bridge.pl','# QUEUE_BRIDGE_CLAIM',"die 'lost claim acknowledgement';")
 before=ledger(c).read_bytes();r=run(c,'start',request=start_request(c),root=mut)
 check('queue-only-claim-effect-makes-outer-ledger-uncertain',r.get('status')=='uncertain' and ledger(c).read_bytes()==before and read(queue(c))['rows'][0]['stage']=='claimed',r)

 cuts=[
  ('claim','start',"$s->{layout} eq 'queue-left' && @{$v->{rows}} && $v->{rows}[0]{stage} eq 'claimed'"),
  ('start','start',"$s->{layout} eq 'ledger' && $v->{seats}{left}{active} && $v->{seats}{left}{active}{queue}{stage} eq 'awaiting-association'"),
  ('association','start',"$s->{layout} eq 'queue-left' && @{$v->{rows}} && $v->{rows}[0]{stage} eq 'associated'"),
  ('receipt','start',"$s->{layout} eq 'ledger' && $v->{seats}{left}{active} && $v->{seats}{left}{active}{queue}{stage} eq 'associated'"),
  ('row','finish',"$s->{layout} eq 'queue-left' && defined($v->{terminal})"),
  ('ack','finish',"$s->{layout} eq 'ledger' && $v->{seats}{left}{active} && $v->{seats}{left}{active}{queue}{stage} eq 'acked'"),
  ('complete','finish',"$s->{layout} eq 'ledger' && !$v->{seats}{left}{active} && $v->{seats}{left}{terminal_sequence}==1")]
 for label,action,condition in cuts:
  c=prime('rename-'+label)
  if action=='finish':assert run(c,'start',request=start_request(c))['status']=='ok';expire(c)
  mut=patch('rename-'+label,'input-file-store.pl','# INPUT_STORE_AFTER_RENAME',"if("+condition+") {die 'lost publication reply before directory sync'}")
  r=run(c,action,request=start_request(c) if action=='start' else continuation(),root=mut)
  check('actual-post-rename-failure-is-uncertain-'+label,r.get('status')=='uncertain',r)
  if label=='claim':
   assert run(c,'release',request=dict(episode=continuation()['episode'],proof=dict(kind='absent',process=worker)))['status']=='ok'
   r=run(c,'start',request=start_request(c))
  else:r=run(c,'repair' if action=='start' else 'finish',request=continuation())
  check('post-rename-state-recovers-without-new-sequence-'+label,r.get('status')=='ok' and read(ledger(c))['seats']['left']['sequence']==1,r)

 c=prime('deadline');before=snap(c);r=run(c,'start',request=start_request(c),remaining=-.01)
 check('expired-boundary-cannot-publish-claim',r.get('status')=='refused' and snap(c)==before,r)
 mut=patch('claim-timeout','input-queue-bridge.pl','# QUEUE_BRIDGE_CLAIM','Time::HiRes::sleep 20;')
 began=time.monotonic();r=run(c,'start',request=start_request(c),root=mut,remaining=.15);elapsed=time.monotonic()-began
 check('deadline-after-claim-retains-uncertain-gate',r.get('status')=='uncertain' and elapsed<.8 and read(queue(c))['rows'][0]['stage']=='claimed' and read(ledger(c))['seats']['left']['sequence']==0,(r,elapsed))

 c=prime('lost-row');assert run(c,'start',request=start_request(c))['status']=='ok';expire(c);q=read(queue(c));q['rows']=[];queue(c).write_text(json.dumps(q))
 before=snap(c);r=run(c,'finish',request=continuation());check('row-absence-without-tombstone-cannot-ack',r.get('status')=='refused' and snap(c)==before,r)
 c=prime('missing');queue(c).unlink();r=run(c,'inspect',clock=clock);s=r.get('result',{}).get('seats',{}).get('left',{})
 check('missing-queue-has-visible-unavailable-diagnostic',r.get('status')=='refused' and 'uninitialized' in r.get('reason',''),r)
 before=snap(c);r=run(c,'direct',request=start_request(c,queued=False));check('missing-target-queue-blocks-direct-input',r.get('status')=='refused' and snap(c)==before,r)
 for action in ['start','direct','repair','finish','inspect']:
  for missing in ['ledger','queue','peer','live']:
   c=prime('existing-'+action+'-'+missing)
   if action in ['repair','finish']:
    assert run(c,'start',request=start_request(c))['status']=='ok'
    if action=='finish':expire(c)
   request=continuation() if action in ['repair','finish'] else start_request(c,queued=action!='direct')
   names={'ledger':['input-state.json','input-state.lock'],'queue':['input-queue-left.json','input-queue-left.lock'],
    'peer':['input-queue-right.json','input-queue-right.lock'],'live':['live']}[missing]
   # Peer queues matter to new input and inspection, not retained-seat work.
   if missing=='peer' and action in ['repair','finish']:continue
   for name in names:
    p=c/'state/live' if name=='live' else c/'state/live'/name;p.rename(c/('removed-'+name))
   before={str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file()}
   r=run(c,action,request=request,clock=clock)
   after={str(p.relative_to(c)):p.read_bytes() for p in c.rglob('*') if p.is_file()}
   check('initialized-bridge-never-recreates-'+action+'-'+missing,r.get('status')=='refused' and before==after and (c/'state/live').exists()==(missing!='live'),r)
 c=prime('bare');before=snap(c);r=run(c,'start',request=start_request(c),bare_observation=True)
 check('bare-ledger-observation-cannot-start-delivery',r.get('status')=='refused' and snap(c)==before,r)
 r=run(c,'start',request=start_request(c),bare_queue=True)
 check('bare-queue-observation-cannot-start-delivery',r.get('status')=='refused' and snap(c)==before,r)
 print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
