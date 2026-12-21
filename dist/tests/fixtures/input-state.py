"""Input ledger decisions only. No disk durability or runtime ownership proof."""
import copy, hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
passed = failed = 0
DRIVER = r'''
use strict; use warnings; use JSON::PP;
my $j=JSON::PP->new->utf8->canonical;
my $a=$j->decode(do { local $/; <STDIN> }); my $out;
eval {
 require "$ARGV[0]/packaging/input-state.pl";
 my $before=$j->encode($a);
 if($a->{op} eq 'init') { $out=MercuryInputState::initialize($a->{binding},$a->{scopes},$a->{clock_id}) }
 elsif($a->{op} eq 'validate') {
  MercuryInputState::validate($a->{state}) for 1..3; $out=$a->{state};
 } elsif($a->{op} eq 'decode') { $out=MercuryInputState::decode($a->{raw}) }
 elsif($a->{op} eq 'handle') { $out=MercuryInputState::handle($a->{state},$a->{seat}) }
 elsif($a->{op} eq 'event') { $out=MercuryInputState::transition($a->{state},$a->{seat},$a->{handle},$a->{event}) }
 elsif($a->{op} eq 'intent') { $out=MercuryInputState::intent($a->{state},$a->{seat},$a->{handle}) }
 elsif($a->{op} eq 'wait') { $out=MercuryInputState::wait_budget($a->{state},$a->{seat},$a->{handle},$a->{clock},$a->{seconds}) }
 elsif($a->{op} eq 'bind') { $out=MercuryInputState::bind_runtime($a->{state},$a->{request}) }
 else { die 'unknown fixture operation' }
 die 'caller input mutated' unless $j->encode($a) eq $before;
 1;
} or $out={error=>"$@"};
print $j->encode($out);
'''


def check(name, ok, detail=''):
 global passed, failed
 if ok:
  passed += 1
  print('PASS ' + name, flush=True)
 else:
  failed += 1
  print('FAIL ' + name + ' ' + str(detail)[-600:], flush=True)


with tempfile.TemporaryDirectory(prefix='mercury-input-state-') as td:
 env = dict(PATH='/usr/bin:/bin', HOME=td, TMPDIR=td, LANG='C.UTF-8',
            PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B', '0'))

 def call(op, **kw):
  r = subprocess.run(['perl', '-e', DRIVER, str(ROOT)], input=json.dumps(dict(op=op, **kw)),
                     env=env, text=True, capture_output=True, timeout=5)
  return json.loads(r.stdout) if r.returncode == 0 else {'error': r.stderr}

 def scope(seat, pane, pid):
  return dict(project_id='fixture', launch_id='l-fixture', seat=seat,
              socket=dict(path=td+'/private.sock', device=1, inode=2),
              server=dict(pid=100, start='server-start'), session='$1', created=123,
              window='@1', pane=pane, process=dict(pid=pid, start='start-'+str(pid)))

 binding = dict(project_id='fixture', collaboration=dict(path=td+'/collab', device=1, inode=10),
                app=dict(path=td+'/app', device=1, inode=11))
 scopes = dict(left=scope('left', '%1', 101), right=scope('right', '%2', 102))
 idle = call('init', binding=binding, scopes=scopes, clock_id='boot-fixture')
 check('module-initializes-two-seat-ledger', 'seats' in idle, idle)
 if 'seats' not in idle:
  print(f'{passed} passed; {failed} failed'); sys.exit(1)

 def handle(s, seat='left'):
  return call('handle', state=s, seat=seat)

 def event(s, kind, seat='left', h=None, **kw):
  return call('event', state=s, seat=seat, handle=handle(s, seat) if h is None else h,
              event=dict(type=kind, **kw))

 def expect_refuse(name, s, kind, **kw):
  r=event(s, kind, **kw);check(name, any(p in r.get('error', '') for p in ['input-state:', 'input-transport:', 'lifecycle:']), r);return r

 clock = dict(id='boot-fixture', now=100)
 worker = dict(pid=201, start='worker-start')

 def origin(kind='delivery', queued=False, nonce='a'*32):
  o=dict(kind=kind, nonce=nonce, token='original-token',
         tuple=dict(participant='codex', kind='codex', incarnation=1),
         dispatch=dict(fingerprint='d'*64, cap='fixture-cap', transport='direct'),
         payload='original wake', budget=dict(clock_id='boot-fixture', started=100, deadline=110),
         limits=dict(text=2, submit=3))
  if kind == 'delivery':o.update(inbox=None, row_id='b'*32 if queued else None)
  elif kind == 'goal-resume':
   o.update(payload='/goal resume', policy=dict(enabled=True, cooldown=60, screen_sha256='e'*64))
  return o

 def start(s=idle, o=None, seat='left', **kw):
  return event(s, 'start', seat=seat, origin=o or origin(), worker=worker, clock=clock, **kw)

 def reserve(s, nonce='c'*32, now=101):
  buffer={'c':'f','d':'e','e':'9'}.get(nonce[0],'8')*32
  return event(s, 'reserve', nonce=nonce, buffer_nonce=buffer, clock=dict(id='boot-fixture', now=now))

 def issue(s, now=101):
  return event(s, 'issue', clock=dict(id='boot-fixture', now=now))

 def settle(s, outcome='completed'):
  op=s['seats']['left']['active']['operation']
  r=event(s,'observe',raw=f"{op['epoch']+1}:revoked-{'none' if outcome=='no-effect' else 'completed'}:{op['nonce']}")
  r=event(r,'retire')
  return event(r,'retired',raw=f"{op['epoch']+1}:idle:-")

 def completed(s):
  for nonce in ['c'*32,'d'*32]:s=settle(issue(reserve(s,nonce)))
  return s

 s=start();check('original-episode-persisted',s.get('seats',{}).get('left',{}).get('active',{}).get('origin')==origin(),s)
 r=call('validate',state=s);check('same-decoded-validation-idempotent',r==s,r)
 check('idle-other-seat-unchanged',s['seats']['right']==idle['seats']['right'])
 expect_refuse('second-delivery-blocked',s,'start',origin=origin(),worker=worker,clock=clock)
 expect_refuse('feedback-kind-disabled',idle,'start',origin=origin('feedback-dismiss'),worker=worker,clock=clock)
 expect_refuse('clear-kind-disabled',idle,'start',origin=origin('owned-draft-clear'),worker=worker,clock=clock)
 o=origin('goal-resume');o['row_id']='b'*32
 expect_refuse('goal-cannot-own-queue-row',idle,'start',origin=o,worker=worker,clock=clock)
 o=origin('goal-resume');o['payload']='something else'
 expect_refuse('goal-payload-is-fixed',idle,'start',origin=o,worker=worker,clock=clock)
 o=origin();o['payload']='before\x03after'
 expect_refuse('text-control-rejected',idle,'start',origin=o,worker=worker,clock=clock)
 o=origin();o['budget']['deadline']=111
 expect_refuse('episode-cannot-exceed-ten-seconds',idle,'start',origin=o,worker=worker,clock=clock)
 for field,value in [('started','100'),('deadline',True)]:
  o=origin();o['budget'][field]=value
  expect_refuse('numeric-type-'+field,idle,'start',origin=o,worker=worker,clock=clock)
 expect_refuse('stale-seat-handle',s,'reserve',h=handle(idle),nonce='c'*32,buffer_nonce='f'*32,clock=clock)
 other=start(s,seat='right');r=event(other,'reserve',h=handle(s),nonce='c'*32,buffer_nonce='f'*32,clock=clock)
 check('other-seat-update-does-not-invalidate-handle','error' not in r and r['seats']['right']==other['seats']['right'],r)

 reserved=reserve(s);issued=issue(reserved)
 check('issued-before-client-intent',call('intent',state=issued,seat='left',handle=handle(issued))==dict(epoch=0,nonce='c'*32,action='text',values=['original wake']))
 r=call('intent',state=reserved,seat='left',handle=handle(reserved));check('reserved-is-not-dispatchable','error' in r,r)
 expect_refuse('cannot-replace-issued-step',issued,'reserve',nonce='d'*32,buffer_nonce='e'*32,clock=clock)
 expect_refuse('cannot-withdraw-issued-step',issued,'withdraw')
 withdrawn=event(reserved,'withdraw');check('reserved-withdrawal-only-proves-unissued',withdrawn['seats']['left']['active']['operation'] is None)
 for raw in ['', '0:completed:'+'c'*32,'1:revoked-admitted:'+'c'*32,'1:revoked-none:'+'d'*32,'REFUSED','ADMITTED']:
  r=event(issued,'observe',raw=raw)
  check('ambiguous-observation-stays-blocked-'+raw[:28],r.get('seats',{}).get('left',{}).get('active',{}).get('operation',{}).get('stage')=='unknown',r)
  expect_refuse('unknown-cannot-complete-'+raw[:20],r,'complete')
 expect_refuse('retire-needs-fence',issued,'retire')
 fenced=event(issued,'observe',raw='1:revoked-completed:'+'c'*32)
 expect_refuse('idle-without-durable-retiring-refused',fenced,'retired',raw='1:idle:-')
 retiring=event(fenced,'retire')
 for raw in ['0:idle:-','2:idle:-','', '1:prepared:'+'c'*32]:
  expect_refuse('wrong-retirement-proof-'+raw[:20],retiring,'retired',raw=raw)
 need_submit=event(retiring,'retired',raw='1:idle:-')
 check('recovery-advances-to-submit',need_submit['seats']['left']['active']['step']=='submit')
 submit=issue(reserve(need_submit,'d'*32))
 check('submit-derived-only-enter',call('intent',state=submit,seat='left',handle=handle(submit))==dict(epoch=1,nonce='d'*32,action='keys',values=['C-m']))
 r=settle(submit);check('submit-records-transport-only-completion',r['seats']['left']['active']['terminal']['status']=='transport-completed')
 done=event(r,'complete');check('direct-completion-retains-highwater',done['seats']['left']['terminal_sequence']==1 and done['seats']['left']['active'] is None)
 expect_refuse('old-handle-cannot-replay',done,'start',h=handle(s),origin=origin(),worker=worker,clock=clock)
 next_s=start(done,o=origin(nonce='e'*32));check('new-episode-gets-new-sequence',next_s['seats']['left']['active']['sequence']==2)

 retry=settle(issued,'no-effect');retry=issue(reserve(retry,'d'*32));retry=settle(retry,'no-effect')
 expect_refuse('bounded-text-retries',retry,'reserve',nonce='e'*32,buffer_nonce='f'*32,clock=clock)
 expect_refuse('deadline-never-renewed',need_submit,'reserve',nonce='d'*32,buffer_nonce='f'*32,clock=dict(id='boot-fixture',now=110))
 expect_refuse('issue-rechecks-deadline',reserved,'issue',clock=dict(id='boot-fixture',now=110))
 expect_refuse('clock-restart-refuses-input',reserved,'issue',clock=dict(id='other-boot',now=101))
 expect_refuse('backwards-clock-refuses',reserved,'issue',clock=dict(id='boot-fixture',now=99))
 for label,seconds in [('settle',200),('retry',300)]:
  r=call('wait',state=need_submit,seat='left',handle=handle(need_submit),clock=dict(id='boot-fixture',now=108),seconds=seconds)
  check('oversized-'+label+'-clipped',r==dict(seconds=2,deadline=110),r)
 partial=event(need_submit,'expire',clock=dict(id='boot-fixture',now=110))
 check('expired-text-is-partial-no-clear',partial['seats']['left']['active']['terminal']['status']=='partial')
 expect_refuse('unknown-expiry-never-releases',issued,'expire',clock=dict(id='boot-fixture',now=111))
 r=event(s,'expire',clock=dict(id='boot-fixture',now=110));check('unissued-expiry-distinct',r['seats']['left']['active']['terminal']['status']=='unissued')
 r=event(settle(issued,'no-effect'),'expire',clock=dict(id='boot-fixture',now=110))
 check('issued-no-effect-is-not-never-issued',r['seats']['left']['active']['terminal']['status']=='no-effect',r)
 r=event(withdrawn,'expire',clock=dict(id='boot-fixture',now=110))
 check('reserved-withdrawal-still-never-issued',r['seats']['left']['active']['terminal']['status']=='unissued',r)

 q=start(o=origin(queued=True))
 expect_refuse('unassociated-row-cannot-input',q,'reserve',nonce='c'*32,buffer_nonce='f'*32,clock=clock)
 receipt=dict(row_id='b'*32,sequence=1,nonce='a'*32,queue_sha256='9'*64)
 q=event(q,'associate',receipt=receipt);q=completed(q)
 expect_refuse('queue-not-yet-durable-blocks-completion',q,'complete')
 bad={**receipt,'row_id':'f'*32};expect_refuse('cannot-retire-other-row',q,'queue-ack',receipt=bad)
 q=event(q,'queue-ack',receipt=receipt);q=event(q,'complete')
 check('exact-queue-ack-releases-ledger',q['seats']['left']['active'] is None and q['seats']['left']['terminal_sequence']==1)
 expect_refuse('direct-cannot-acquire-late-queue-row',s,'associate',receipt=receipt)
 expect_refuse('ack-before-terminal-refused',start(o=origin(queued=True)),'queue-ack',receipt=receipt)

 goal=start(o=origin('goal-resume'));goal=completed(goal);goal=event(goal,'complete')
 check('goal-completion-has-no-queue-row',goal['seats']['left']['last_outcome']['kind']=='goal-resume' and goal['seats']['left']['goal_cooldown']['eligible_at']==160)
 delivery=completed(start(goal));delivery=event(delivery,'complete')
 check('cooldown-survives-delivery-and-roundtrip',call('decode',raw=json.dumps(delivery))['seats']['left']['goal_cooldown']==goal['seats']['left']['goal_cooldown'])
 expect_refuse('goal-cooldown-cannot-reset',delivery,'start',origin=origin('goal-resume'),worker=worker,clock=clock)
 fresh=origin('goal-resume');fresh['budget']=dict(clock_id='boot-fixture',started=160,deadline=170)
 r=event(delivery,'start',origin=fresh,worker=worker,clock=dict(id='boot-fixture',now=160))
 check('fresh-goal-after-cooldown-new-sequence',r.get('seats',{}).get('left',{}).get('active',{}).get('sequence')==3,r)

 absence=dict(process=worker,state='absent')
 new_worker=dict(pid=202,start='new-worker')
 expect_refuse('live-worker-not-stolen',issued,'adopt',absence=dict(process=worker,state='alive'),worker=new_worker)
 expect_refuse('wrong-worker-death-not-proof',issued,'adopt',absence=dict(process=new_worker,state='absent'),worker=new_worker)
 adopted=event(issued,'adopt',absence=absence,worker=new_worker)
 check('adoption-preserves-issued-operation-and-origin',adopted['seats']['left']['active']['origin']==issued['seats']['left']['active']['origin'] and adopted['seats']['left']['active']['operation']==issued['seats']['left']['active']['operation'])
 expect_refuse('old-owner-generation-refused',adopted,'observe',h=handle(issued),raw='1:revoked-completed:'+'c'*32)
 check('adopted-generation-survives-roundtrip',call('decode',raw=json.dumps(adopted))['seats']['left']['active']['owner']['generation']==2)

 for name,changes in [('operation-nonce',dict(nonce='c'*32,buffer_nonce='9'*32)),
                      ('buffer-nonce',dict(nonce='d'*32,buffer_nonce='f'*32))]:
  expect_refuse('cannot-reuse-'+name,settle(issued,'no-effect'),'reserve',clock=clock,**changes)
 expect_refuse('admitted-is-not-fenced',event(issued,'observe',raw='1:revoked-admitted:'+'c'*32),'retire')
 expect_refuse('reserved-observation-cannot-invent-client',reserved,'observe',raw='1:revoked-completed:'+'c'*32)
 expect_refuse('goal-cannot-capture-delivery',start(o=origin('goal-resume')),'associate',receipt=receipt)
 o=origin();o['inbox']=dict(path='state/inbox/codex/fixture.md',sha256='a'*64)
 expect_refuse('wake-and-inbox-must-match',idle,'start',origin=o,worker=worker,clock=clock)
 o['payload']='Mercury wake: read '+binding['collaboration']['path']+'/'+o['inbox']['path']+' and follow it only if still applicable. This was auto-submitted by mercury-live; Operator should not forward or resend it.'
 inbox_state=start(o=o);check('wake-retains-original-inbox',inbox_state.get('seats',{}).get('left',{}).get('active',{}).get('origin',{}).get('inbox')==o['inbox'],inbox_state)

 # Runtime and impossible phase changes are rejected even if JSON types are valid.
 for name,mut in [('runtime-scope-changed',lambda b:b['seats']['left']['scope'].__setitem__('pane','%9')),
                  ('text-after-submit-attempt',lambda b:b['seats']['left']['active'].__setitem__('step','text')),
                  ('duplicate-seat-process',lambda b:b['seats']['right']['scope'].__setitem__('process',copy.deepcopy(b['seats']['left']['scope']['process']))),
                  ('seat-revision-above-global',lambda b:b['seats']['left'].__setitem__('revision',999)),
                  ('completed-with-zero-text-attempts',lambda b:b['seats']['left']['active']['attempts'].__setitem__('text',0))]:
  bad=copy.deepcopy(settle(submit,'no-effect') if name=='text-after-submit-attempt' else issued)
  mut(bad);r=call('validate',state=bad);check(name,'error' in r,r)
 expect_refuse('handle-bound-to-seat',idle,'start',seat='right',h=handle(idle),origin=origin(),worker=worker,clock=clock)
 rebound=copy.deepcopy(idle);rebound['app']['inode']=12
 expect_refuse('handle-bound-to-app',rebound,'start',h=handle(idle),origin=origin(),worker=worker,clock=clock)

 # Bounds fail closed without wrapping or silently dropping retained outcomes.
 for name,mut,kind,kwargs in [
  ('epoch-exhaustion',lambda b:b['seats']['left'].__setitem__('epoch',2147483647),'start',dict(origin=origin(),worker=worker,clock=clock)),
  ('global-revision-exhaustion',lambda b:b.__setitem__('revision',9007199254740991),'start',dict(origin=origin(),worker=worker,clock=clock))]:
  bad=copy.deepcopy(idle);mut(bad);expect_refuse(name,bad,kind,**kwargs)

 # Each JSON boundary retains exactly the same active origin, stage and handle.
 for name,boundary in [('reserved',reserved),('issued',issued),('unknown',event(issued,'observe',raw='')),
                       ('fenced',fenced),('retiring',retiring),('submit',need_submit),('partial',partial)]:
  recovered=call('decode',raw=json.dumps(boundary))
  check('restart-boundary-'+name,recovered==boundary,recovered)
  expect_refuse('restart-blocks-replacement-'+name,recovered,'start',origin=origin(),worker=worker,clock=clock)

 # Corrupt persisted views must not be interpreted as idle or repaired by default.
 for path,value in [(['revision'],'1'),(['seats','left','sequence'],True),
                    (['seats','left','epoch'],-1),(['seats','left','extra'],1),
                    (['seats','left','active','step'],'clear'),
                    (['seats','left','active','origin','payload'],'changed wake'),
                    (['seats','left','active','owner','generation'],'1')]:
  bad=copy.deepcopy(issued);v=bad
  for k in path[:-1]:v=v[k]
  v[path[-1]]=value
  r=call('validate',state=bad);check('damaged-record-'+'.'.join(path),'error' in r,r)
 raw=json.dumps(s)
 for damaged in ['{"schema":1,"schema":1}',raw.replace('"revision": 2','"revision": 2, "revi\\u0073ion": 2',1),raw[:-1],raw+'x',' '*524289]:
  r=call('decode',raw=damaged);check('invalid-or-duplicate-json-refused','error' in r,r)
 for mut in [lambda b:b['seats']['right']['scope'].__setitem__('pane','%1'),
             lambda b:b['seats']['left'].__setitem__('sequence',9007199254740992),
             lambda b:b['seats']['left'].__setitem__('terminal_sequence',2)]:
  bad=copy.deepcopy(idle);mut(bad);r=call('validate',state=bad);check('cross-field-corruption','error' in r,r)

 # C1: a host reboot changes the monotonic clock identity. Clock strings alone
 # never grant a reset: the boot caller must prove exact old target/owner death.
 def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
 reboot_clock=dict(id='boot-AFTER-REBOOT',now=5)

 def death_proof(state,seat='left'):
  record=state['seats'][seat];a=record['active']
  return dict(owner='launcher-boot',stage='before-begin-launch',scope_sha256=digest(record['scope']),
              target_state='gone',process=dict(state='absent',identity=copy.deepcopy(record['scope']['process'])),
              worker=dict(state='absent',identity=copy.deepcopy(a['owner']['process']),generation=a['owner']['generation']) if a else None,
              evidence_sha256='7'*64)

 def retire_runtime(state,seat='left',c=reboot_clock,proof=None):
  return event(state,'retire-runtime',seat=seat,clock=c,proof=proof or death_proof(state,seat))

 def bind_request(state,c=reboot_clock):
  fresh_scopes=copy.deepcopy(scopes)
  for seat in ['left','right']:
   fresh_scopes[seat]['launch_id']='l-next';fresh_scopes[seat]['pane']='%11' if seat=='left' else '%12'
   fresh_scopes[seat]['process']['pid']+=10;fresh_scopes[seat]['process']['start']='fresh-'+seat
   fresh_scopes[seat]['created']=200
  return dict(revision=state['revision'],binding=copy.deepcopy(binding),scopes=fresh_scopes,clock=c,
              proofs={seat:dict(retirement_sha256=digest(state['seats'][seat]['retirement']),scope_sha256=digest(fresh_scopes[seat]),clock_id=c['id'],
                                slot='0:idle:-',ownership='fresh-owned',evidence_sha256='8'*64) for seat in ['left','right']})

 def boot_pair(state,c=reboot_clock):
  for seat in ['left','right']:
   state=retire_runtime(state,seat,c)
   if 'error' in state:return state
   if state['seats'][seat]['active']:state=event(state,'complete',seat=seat)
   if 'error' in state:return state
  return state

 cases=[('settled-none',settle(issued,'no-effect'),'no-effect'),
        ('never-issued',s,'unissued'),('reserved',reserved,'unissued'),
        ('issued',issued,'prior-effect-unknown'),('unknown',event(issued,'observe',raw=''),'prior-effect-unknown'),
        ('admitted',event(issued,'observe',raw='1:revoked-admitted:'+'c'*32),'prior-effect-unknown'),
        ('fenced-none',event(issued,'observe',raw='1:revoked-none:'+'c'*32),'no-effect'),
        ('fenced-text',fenced,'partial'),('retiring-text',retiring,'partial'),
        ('needs-submit',need_submit,'partial'),('submit-issued',submit,'prior-effect-unknown'),
        ('submit-fenced',event(submit,'observe',raw='2:revoked-completed:'+'d'*32),'transport-completed'),
        ('already-terminal',partial,'partial')]
 for name,before,want in cases:
  retired=retire_runtime(before)
  check('reboot-terminal-'+name,retired.get('seats',{}).get('left',{}).get('active',{}).get('terminal',{}).get('status')==want,retired)
  if 'error' in retired:continue
  check('reboot-keeps-origin-'+name,retired['seats']['left']['active']['origin']==before['seats']['left']['active']['origin'])
  check('retirement-roundtrip-'+name,call('decode',raw=json.dumps(retired))==retired)
  expect_refuse('retired-runtime-cannot-observe-'+name,retired,'observe',raw='')

 # The explicit proof is independently checked in every dimension.
 for field,value in [('owner','coordinator'),('stage','after-begin-launch'),('scope_sha256','0'*64),
                     ('target_state','alive'),('evidence_sha256','bad')]:
  proof=death_proof(issued);proof[field]=value
  expect_refuse('retirement-proof-'+field,issued,'retire-runtime',clock=reboot_clock,proof=proof)
 for label,mut in [('wrong-provider',lambda p:p['process']['identity'].__setitem__('start','wrong')),
                   ('live-provider',lambda p:p['process'].__setitem__('state','alive')),
                   ('live-worker',lambda p:p['worker'].__setitem__('state','alive')),
                   ('wrong-worker',lambda p:p['worker']['identity'].__setitem__('pid',999)),
                   ('wrong-worker-generation',lambda p:p['worker'].__setitem__('generation',2))]:
  proof=death_proof(issued);mut(proof)
  expect_refuse('retirement-'+label,issued,'retire-runtime',clock=reboot_clock,proof=proof)
 expect_refuse('ordinary-foreign-start-cannot-reset',idle,'start',origin={**origin(),'budget':dict(clock_id=reboot_clock['id'],started=5,deadline=15)},worker=worker,clock=reboot_clock)

 base=boot_pair(issued)
 if 'error' not in base:
  check('boot-complete-keeps-unknown',base['seats']['left']['last_outcome']['status']=='prior-effect-unknown')
  expect_refuse('retired-idle-still-cannot-send',base,'start',origin=origin(),worker=worker,clock=clock)
  request=bind_request(base);fresh_state=call('bind',state=base,request=request)
  check('fresh-runtime-binding-after-retirement','error' not in fresh_state,fresh_state)
  if 'error' not in fresh_state:
   check('boot-preserves-highwater-and-outcome',fresh_state['seats']['left']['terminal_sequence']==1 and fresh_state['seats']['left']['last_outcome']==base['seats']['left']['last_outcome'])
   check('fresh-epoch-only-after-retirement',fresh_state['seats']['left']['epoch']==0 and fresh_state['seats']['left']['clock_id']==reboot_clock['id'])
   fresh_origin=origin(nonce='9'*32);fresh_origin['budget']=dict(clock_id=reboot_clock['id'],started=5,deadline=15)
   r=event(fresh_state,'start',origin=fresh_origin,worker=new_worker,clock=reboot_clock)
   check('fresh-dispatch-does-not-replay-old-sequence',r.get('seats',{}).get('left',{}).get('active',{}).get('sequence')==2,r)
   if 'error' not in r:
    for op_nonce,buffer in [('1'*32,'3'*32),('2'*32,'4'*32)]:
     r=event(r,'reserve',nonce=op_nonce,buffer_nonce=buffer,clock=reboot_clock)
     r=event(r,'issue',clock=reboot_clock);r=settle(r)
    r=event(r,'complete')
    check('new-runtime-delivery-completes-under-new-clock',r.get('seats',{}).get('left',{}).get('terminal_sequence')==2 and r['seats']['left']['last_outcome']['status']=='transport-completed',r)
   expect_refuse('old-worker-handle-blocked-after-boot',fresh_state,'start',h=handle(issued),origin=fresh_origin,worker=new_worker,clock=reboot_clock)
   again=boot_pair(fresh_state,c=dict(id='third-boot',now=1))
   check('idle-next-reboot-retains-prior-unknown','error' not in again and again['seats']['left']['last_outcome']==fresh_state['seats']['left']['last_outcome'],again)
  for label,mut in [('stale-revision',lambda q:q.__setitem__('revision',q['revision']-1)),
                    ('wrong-old-proof',lambda q:q['proofs']['left'].__setitem__('retirement_sha256','0'*64)),
                    ('wrong-new-proof',lambda q:q['proofs']['left'].__setitem__('scope_sha256','0'*64)),
                    ('nonempty-slot',lambda q:q['proofs']['left'].__setitem__('slot','1:idle:-')),
                    ('unproved-ownership',lambda q:q['proofs']['left'].__setitem__('ownership','untracked')),
                    ('proof-from-another-boot',lambda q:q['proofs']['left'].__setitem__('clock_id','stale-boot')),
                    ('same-clock-backwards',lambda q:q['clock'].__setitem__('now',4)),
                    ('changed-project',lambda q:q['binding'].__setitem__('project_id','other'))]:
   bad=copy.deepcopy(request);mut(bad);r=call('bind',state=base,request=bad);check('bind-refuses-'+label,'error' in r,r)
  bad=copy.deepcopy(request);bad['scopes']=copy.deepcopy(scopes)
  for seat in ['left','right']:
   bad['scopes'][seat]['launch_id']='l-rename-only';bad['proofs'][seat]['scope_sha256']=digest(bad['scopes'][seat])
  r=call('bind',state=base,request=bad);check('cannot-reset-same-target-with-new-launch-id','error' in r,r)
  active_retired=retire_runtime(issued);r=call('bind',state=active_retired,request=bind_request(active_retired))
  check('cannot-rebind-before-terminal-retirement','error' in r,r)
  later_request=bind_request(base,c=dict(id='second-reboot-before-bind',now=2))
  r=call('bind',state=base,request=later_request)
  check('second-reboot-during-retirement-can-bind','error' not in r,r)
  changed_app=copy.deepcopy(request);changed_app['binding']['app']=dict(path=td+'/updated-app',device=1,inode=44)
  r=call('bind',state=base,request=changed_app)
  check('proved-boot-may-bind-updated-app','error' not in r and r['app']==changed_app['binding']['app'] and r['seats']['left']['last_outcome']==base['seats']['left']['last_outcome'],r)
  for label,mut in [('retired-proof-scope',lambda v:v['seats']['left']['retirement']['proof'].__setitem__('scope_sha256','0'*64)),
                    ('retired-worker-proof',lambda v:v['seats']['left']['retirement']['proof']['worker'].__setitem__('state','alive')),
                    ('retired-clock-binding',lambda v:v['seats']['left'].__setitem__('clock_id','wrong-clock'))]:
   bad=copy.deepcopy(base);mut(bad);r=call('validate',state=bad);check(label,'error' in r,r)

 for c,label in [(reboot_clock,'foreign-clock'),(dict(id='boot-fixture',now=120),'same-clock')]:
  base=boot_pair(goal,c=c)
  if 'error' in base:check('cooldown-boot-'+label,False,base);continue
  r=call('bind',state=base,request=bind_request(base,c=c))
  expected=dict(clock_id=c['id'],eligible_at=c['now'],sequence=1) if label=='foreign-clock' else goal['seats']['left']['goal_cooldown']
  check('cooldown-policy-'+label,r.get('seats',{}).get('left',{}).get('goal_cooldown')==expected,r)
  if 'error' not in r:
   o=origin('goal-resume',nonce='9'*32);o['budget']=dict(clock_id=c['id'],started=c['now'],deadline=c['now']+10)
   new=event(r,'start',origin=o,worker=new_worker,clock=c)
   check('cooldown-admission-'+label,('error' not in new) if label=='foreign-clock' else 'goal-cooldown-pending' in new.get('error',''),new)
   if label=='same-clock':
    next_clock=dict(id='boot-fixture',now=130);again=boot_pair(r,c=next_clock);req=bind_request(again,c=next_clock)
    for seat in ['left','right']:
     req['scopes'][seat]['pane']='%21' if seat=='left' else '%22'
     req['proofs'][seat]['scope_sha256']=digest(req['scopes'][seat])
    second=call('bind',state=again,request=req)
    check('repeated-same-clock-relaunch-does-not-postpone-cooldown',second.get('seats',{}).get('left',{}).get('goal_cooldown')==expected,second)

 q0=start(o=origin(queued=True));expect_refuse('boot-cannot-invent-queue-association',q0,'retire-runtime',clock=reboot_clock,proof=death_proof(q0))
 q0=event(q0,'associate',receipt=receipt);q0=issue(reserve(q0));qr=retire_runtime(q0)
 if 'error' not in qr:
  expect_refuse('reboot-unknown-retains-queue-gate',qr,'complete')
  qr=event(qr,'queue-ack',receipt=receipt);qr=event(qr,'complete')
  check('reboot-exact-queue-ack-before-highwater',qr['seats']['left']['last_outcome']['status']=='prior-effect-unknown' and qr['seats']['left']['terminal_sequence']==1)
 for clock_id in [None,True,1,'']:
  r=call('init',binding=binding,scopes=scopes,clock_id=clock_id)
  check('fresh-initialization-needs-clock-'+str(clock_id),'error' in r,r)

 # Recovery reserves only an observation generation, never a fabricated outcome.
 for label,before in [('issued',issued),('unknown',event(issued,'observe',raw='1:revoked-admitted:'+'c'*32)),('fenced',fenced),('retiring',retiring)]:
  r=event(before,'recovery-reserve');expected=copy.deepcopy(before)
  expected['revision']+=1;expected['seats']['left']['revision']+=1
  check('recovery-reservation-only-revisions-'+label,r==expected,r)
  if 'error' not in r:
   expect_refuse('recovery-reservation-invalidates-same-seat-'+label,r,'recovery-reserve',h=handle(before))
   second=event(r,'recovery-reserve');check('recovery-reservation-repeat-monotonic-'+label,second.get('revision')==r['revision']+1,second)
  expect_refuse('recovery-reservation-rejects-raw-'+label,before,'recovery-reserve',raw='made-up')
 for label,before in [('idle',idle),('started',s),('reserved',reserved),('settled',need_submit),('terminal',partial),('retired',retire_runtime(issued))]:
  expect_refuse('recovery-reservation-stage-'+label,before,'recovery-reserve')
 for label,mut in [('global',lambda b:b.__setitem__('revision',9007199254740991)),('seat',lambda b:(b.__setitem__('revision',9007199254740991),b['seats']['left'].__setitem__('revision',9007199254740991)))]:
  bad=copy.deepcopy(issued);mut(bad);expect_refuse('recovery-reservation-exhaustion-'+label,bad,'recovery-reserve')
 other=start(issued,seat='right');r=event(other,'recovery-reserve',h=handle(issued))
 check('recovery-reservation-preserves-other-seat',r.get('seats',{}).get('right')==other['seats']['right'],r)

 # Queue bootstrap evidence is retained independently of delivery sequence.
 reserved_queue=event(idle,'queue-reserve',queue_id='4'*32,pending_sha256='5'*64)
 check('queue-reservation-does-not-mint-delivery',reserved_queue.get('seats',{}).get('left',{}).get('sequence')==0 and reserved_queue['seats']['right']==idle['seats']['right'],reserved_queue)
 expect_refuse('reserved-queue-blocks-input',reserved_queue,'start',origin=origin(),worker=worker,clock=clock)
 expect_refuse('queue-reservation-cannot-reset',reserved_queue,'queue-reserve',queue_id='6'*32,pending_sha256='7'*64)
 expect_refuse('queue-reservation-needs-unused-seat',done,'queue-reserve',queue_id='4'*32,pending_sha256='5'*64)
 for key,value in [('queue_id','6'*32),('pending_sha256','7'*64),('ledger_sha256','8'*64)]:
  args=dict(queue_id='4'*32,pending_sha256='5'*64,ledger_sha256=digest(reserved_queue));args[key]=value
  expect_refuse('queue-confirm-binds-'+key,reserved_queue,'queue-confirm',**args)
 initialized_queue=event(reserved_queue,'queue-confirm',queue_id='4'*32,pending_sha256='5'*64,ledger_sha256=digest(reserved_queue))
 marker=initialized_queue.get('seats',{}).get('left',{}).get('queue_bootstrap')
 check('queue-confirm-retains-exact-reserved-ledger-digest',marker==dict(phase='initialized',queue_id='4'*32,pending_sha256='5'*64,ledger_sha256=digest(reserved_queue)),initialized_queue)
 expect_refuse('queue-confirm-cannot-repeat',initialized_queue,'queue-confirm',queue_id='4'*32,pending_sha256='5'*64,ledger_sha256=digest(initialized_queue))
 expect_refuse('queue-identity-not-shared-by-seats',initialized_queue,'queue-reserve',seat='right',queue_id='4'*32,pending_sha256='5'*64)
 base=boot_pair(initialized_queue);fresh_state=call('bind',state=base,request=bind_request(base))
 check('queue-marker-survives-runtime-rebind-at-sequence-zero',fresh_state.get('seats',{}).get('left',{}).get('queue_bootstrap')==marker and fresh_state['seats']['left']['sequence']==0,fresh_state)
 for label,state in [('reserved',reserved_queue),('initialized',initialized_queue)]:
  r=call('validate',state=state);check('same-object-queue-bootstrap-'+label,r==state,r)
  r=call('decode',raw=json.dumps(state));check('roundtrip-queue-bootstrap-'+label,r==state,r)
 print(f'{passed} passed; {failed} failed')
 sys.exit(bool(failed))
