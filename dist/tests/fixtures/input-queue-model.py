"""Pure queue transitions and adversarial records. No runtime or disk-store proof."""
import copy, hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
my $before=exists($a->{state})?$j->encode($a->{state}):undef;
eval {
 require "$ARGV[0]/packaging/input-queue-model.pl";
 my $v;
 if($a->{op} eq 'initialize') {$v=MercuryInputQueueModel::initialize($a->{binding},$a->{seat},$a->{queue_id})}
 elsif($a->{op} eq 'validate') {MercuryInputQueueModel::validate($a->{state});MercuryInputQueueModel::validate($a->{state});$v=$a->{state}}
 elsif($a->{op} eq 'decode') {$v=MercuryInputQueueModel::decode($a->{raw})}
 elsif($a->{op} eq 'event') {$v=MercuryInputQueueModel::transition($a->{state},$a->{handle},$a->{event})}
 elsif($a->{op} eq 'ledger-initialize') {$v=MercuryInputState::initialize($a->{binding},$a->{scopes},$a->{clock_id}//'boot-fixture')}
 elsif($a->{op} eq 'ledger-event') {$v=MercuryInputState::transition($a->{state},$a->{seat},MercuryInputState::handle($a->{state},$a->{seat}),$a->{event})}
 else {die 'unknown fixture op'}
 $out={ok=>JSON::PP::true,value=>$v,old_unchanged=>!defined($before)||$before eq $j->encode($a->{state})?JSON::PP::true:JSON::PP::false};1;
} or $out={ok=>JSON::PP::false,error=>"$@",old_unchanged=>!defined($before)||$before eq $j->encode($a->{state})?JSON::PP::true:JSON::PP::false};
print $j->encode($out);
'''


def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-600:],flush=True)


def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def qhandle(v):return dict(binding_sha256=digest({k:v[k] for k in ['project_id','collaboration','seat','queue_id']}),revision=v['revision'])
def lhandle(v,seat='left'):
 s=v['seats'][seat];a=s['active']
 return dict(binding_digest=digest({k:v[k] for k in ['project_id','collaboration','app']}),seat=seat,scope_digest=digest(s['scope']),clock_id=s['clock_id'],revision=s['revision'],sequence=s['sequence'],nonce=a['origin']['nonce'] if a else None,generation=a['owner']['generation'] if a else 0)


with tempfile.TemporaryDirectory(prefix='mercury-queue-model-') as td:
 env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
 def call(op,**kw):
  r=subprocess.run(['perl','-e',DRIVER,str(ROOT)],input=json.dumps(dict(op=op,**kw)),text=True,capture_output=True,env=env,timeout=6)
  return json.loads(r.stdout) if r.returncode==0 else dict(ok=False,error=r.stderr)
 def value(op,**kw):
  r=call(op,**kw);assert r.get('ok'),r
  assert r.get('old_unchanged'),r
  return r['value']
 def event(v,kind,**kw):return value('event',state=v,handle=qhandle(v),event=dict(type=kind,**kw))
 def refuse(name,v,kind,**kw):
  r=call('event',state=v,handle=qhandle(v),event=dict(type=kind,**kw));check(name,not r.get('ok') and r.get('old_unchanged'),r);return r
 def levent(v,kind,seat='left',**kw):return value('ledger-event',state=v,seat=seat,event=dict(type=kind,**kw))
 binding=dict(project_id='fixture',collaboration=dict(path='/fixture/collab',device=1,inode=2))
 r=call('initialize',binding=binding,seat='left',queue_id='a'*32)
 check('queue-model-initialization',r.get('ok') and r.get('value',{}).get('phase')=='pending',r)
 if not r.get('ok'):print(f'{passed} passed; {failed} failed');sys.exit(1)
 pending=r['value']
 def ready(v):return event(v,'ready',proof=dict(queue_id=v['queue_id'],pending_sha256=digest(v),ledger_sha256='b'*64))
 idle=ready(pending)
 check('ready-retains-bootstrap-evidence',idle['phase']=='ready' and idle['bootstrap']['pending_sha256']==digest(pending))
 def row(n=1,cap='ordinary',transport='peer',fp='d'*64,prompt='original instruction'):
  return dict(id=f'{n:032x}',launch_id='l-fixture',token='original-token',tuple=dict(participant='codex',kind='codex',incarnation=1),dispatch=dict(fingerprint=fp,cap=cap,transport=transport),prompt=prompt)
 def enqueue(v,item,coalesce=True):return event(v,'enqueue',item=item,handoff_coalesce=coalesce)
 refuse('pending-queue-cannot-enqueue',pending,'enqueue',item=row(),handoff_coalesce=True)
 for key,replacement in [('queue_id','f'*32),('pending_sha256','f'*64)]:
  proof=dict(queue_id=pending['queue_id'],pending_sha256=digest(pending),ledger_sha256='b'*64);proof[key]=replacement
  refuse('bootstrap-proof-binds-'+key,pending,'ready',proof=proof)
 refuse('ready-queue-cannot-reset',idle,'ready',proof=dict(queue_id=idle['queue_id'],pending_sha256=digest(pending),ledger_sha256='b'*64))
 q=enqueue(idle,row());check('enqueue-preserves-original-row',q['rows'][0]['item']==row() and q['rows'][0]['stage']=='unclaimed')
 refuse('row-id-cannot-be-enqueued-twice',q,'enqueue',item=row(),handoff_coalesce=True)
 r=call('event',state=q,handle=qhandle(idle),event=dict(type='enqueue',item=row(2),handoff_coalesce=True));check('stale-queue-handle-refuses',not r.get('ok'),r)
 wrong=qhandle(q);wrong['binding_sha256']='f'*64
 r=call('event',state=q,handle=wrong,event=dict(type='enqueue',item=row(2),handoff_coalesce=True));check('foreign-queue-handle-refuses',not r.get('ok'),r)
 for mode in ['workflow','team']:
  a=enqueue(idle,row(1,cap=mode+':old'));a=enqueue(a,row(2));a=enqueue(a,row(3,cap=mode+':new'))
  check('unclaimed-priority-coalescing-'+mode,[x['item']['id'] for x in a['rows']]==[row(3)['id'],row(2)['id']])
 a=enqueue(idle,row(1,transport='handoff'));a=enqueue(a,row(2,transport='handoff'))
 check('managed-handoff-fingerprint-coalesces',[x['item']['id'] for x in a['rows']]==[row(2)['id']])
 a=enqueue(idle,row(1,transport='handoff'));a=enqueue(a,row(2,transport='handoff'),coalesce=False)
 check('legacy-handoff-policy-preserves-both',len(a['rows'])==2)

 scopes={seat:dict(project_id='fixture',launch_id='l-fixture',seat=seat,socket=dict(path='/fixture/tmux.sock',device=1,inode=4),server=dict(pid=100,start='server-start'),session='$1',created=123,window='@1',pane='%1' if seat=='left' else '%2',process=dict(pid=101 if seat=='left' else 102,start='provider-'+seat)) for seat in ['left','right']}
 ledger=value('ledger-initialize',binding={**binding,'app':dict(path='/fixture/app',device=1,inode=3)},scopes=scopes)
 worker=dict(pid=201,start='worker-start');clock=dict(id='boot-fixture',now=100)
 def origin(item,nonce='c'*32):
  return dict(kind='delivery',nonce=nonce,token=item['token'],tuple=item['tuple'],dispatch=item['dispatch'],payload=item['prompt'],budget=dict(clock_id='boot-fixture',started=100,deadline=110),limits=dict(text=2,submit=3),inbox=None,row_id=item['id'])
 def claim(v,item,l=ledger,o=None):return event(v,'claim',row_id=item['id'],ledger=l,ledger_handle=lhandle(l),origin=o or origin(item),worker=worker)
 def bound(v,kind,l,**kw):return event(v,kind,ledger=l,ledger_handle=lhandle(l),worker=l['seats']['left']['active']['owner']['process'],**kw)
 item=row(1,cap='workflow:old');q=enqueue(idle,item);claimed=claim(q,item)
 check('claim-binds-row-origin-and-predecessor',claimed['rows'][0]['stage']=='claimed' and claimed['rows'][0]['claim']['row_sha256']==digest(item) and claimed['rows'][0]['claim']['sequence']==1)
 check('claim-retains-display-clock',claimed['rows'][0]['claim'].get('created')==dict(clock_id='boot-fixture',monotonic=100))
 newest=enqueue(claimed,row(2,cap='workflow:new'));check('claimed-old-workflow-row-survives-coalescing',[x['item']['id'] for x in newest['rows']]==[row(2)['id'],item['id']])
 refuse('claimed-row-cannot-be-dropped',claimed,'drop',row_id=item['id'],row_sha256=digest(item),reason='stale-handoff')
 refuse('claimed-row-cannot-be-reclaimed',claimed,'claim',row_id=item['id'],ledger=ledger,ledger_handle=lhandle(ledger),origin=origin(item),worker=worker)
 refuse('other-claim-cannot-bypass-current-claim',newest,'claim',row_id=row(2)['id'],ledger=ledger,ledger_handle=lhandle(ledger),origin=origin(row(2)),worker=worker)
 for field,new in [('token','wrong'),('row_id',row(3)['id']),('payload','changed instruction')]:
  o=origin(item);o[field]=new
  refuse('claim-rejects-changed-'+field,q,'claim',row_id=item['id'],ledger=ledger,ledger_handle=lhandle(ledger),origin=o,worker=worker)
 o=origin(item);o['tuple']={**o['tuple'],'incarnation':2}
 refuse('claim-rejects-changed-recipient',q,'claim',row_id=item['id'],ledger=ledger,ledger_handle=lhandle(ledger),origin=o,worker=worker)
 proof=dict(kind='absent',process=worker)
 abandoned=event(claimed,'abandon',row_id=item['id'],ledger=ledger,ledger_handle=lhandle(ledger),proof=proof)
 check('exact-unstarted-claim-can-be-abandoned',abandoned['rows'][0]['stage']=='unclaimed' and abandoned['rows'][0]['claim'] is None)
 right_origin=origin(row(20),nonce='e'*32);right_origin['row_id']=None;right_origin['tuple']=dict(participant='claude-code',kind='claude',incarnation=1)
 right_live=levent(ledger,'start',seat='right',origin=right_origin,worker=dict(pid=301,start='partner-worker'),clock=clock)
 after_partner=event(claimed,'abandon',row_id=item['id'],ledger=right_live,ledger_handle=lhandle(right_live),proof=proof)
 check('partner-episode-does-not-invalidate-claim-predecessor',after_partner['rows'][0]['stage']=='unclaimed')
 refuse('age-is-not-owner-absence',claimed,'abandon',row_id=item['id'],ledger=ledger,ledger_handle=lhandle(ledger),proof=dict(kind='old',process=worker))
 refuse('wrong-owner-cannot-abandon',claimed,'abandon',row_id=item['id'],ledger=ledger,ledger_handle=lhandle(ledger),proof=dict(kind='absent',process=dict(pid=999,start='other')))
 l=levent(ledger,'start',origin=origin(item),worker=worker,clock=clock)
 refuse('started-claim-cannot-be-abandoned',claimed,'abandon',row_id=item['id'],ledger=l,ledger_handle=lhandle(l),proof=proof)
 associated=bound(claimed,'associate',l,row_id=item['id'])
 check('queue-association-binds-exact-active-episode',associated['rows'][0]['stage']=='associated')
 check('association-repair-is-idempotent',bound(associated,'associate',l,row_id=item['id'])==associated)
 wrong_l=levent(ledger,'start',origin=origin(item,nonce='f'*32),worker=worker,clock=clock)
 refuse('association-rejects-different-episode',claimed,'associate',row_id=item['id'],ledger=wrong_l,ledger_handle=lhandle(wrong_l),worker=worker)
 adopted=levent(l,'adopt',absence=dict(process=worker,state='absent'),worker=dict(pid=202,start='new-worker'))
 refuse('stale-ledger-handle-cannot-associate',claimed,'associate',row_id=item['id'],ledger=adopted,ledger_handle=lhandle(l),worker=adopted['seats']['left']['active']['owner']['process'])
 refuse('old-worker-cannot-publish-after-adoption',claimed,'associate',row_id=item['id'],ledger=adopted,ledger_handle=lhandle(adopted),worker=worker)
 repaired=bound(claimed,'associate',adopted,row_id=item['id']);check('adopted-worker-repairs-same-association',repaired['rows'][0]['claim']==claimed['rows'][0]['claim'])
 receipt=dict(row_id=item['id'],sequence=1,nonce='c'*32,queue_sha256=digest(associated))
 l=levent(l,'associate',receipt=receipt)
 refuse('nonterminal-ledger-cannot-retire-row',associated,'retire',row_id=item['id'],ledger=l,ledger_handle=lhandle(l),worker=worker)
 l=levent(l,'expire',clock=dict(id='boot-fixture',now=110))
 with_priority=enqueue(associated,row(2,cap='workflow:new'));retired=bound(with_priority,'retire',l,row_id=item['id'])
 check('retirement-preserves-new-priority-row',[x['item']['id'] for x in retired['rows']]==[row(2)['id']])
 check('retirement-keeps-exact-tombstone',retired['terminal']['row_id']==item['id'] and retired['terminal']['nonce']=='c'*32 and retired['terminal']['terminal_sha256']==digest(l['seats']['left']['active']['terminal']))
 check('retirement-repair-is-idempotent',bound(retired,'retire',l,row_id=item['id'])==retired)
 wrong=copy.deepcopy(retired);wrong['terminal']['nonce']='f'*32
 refuse('missing-row-wrong-tombstone-is-not-receipt',wrong,'retire',row_id=item['id'],ledger=l,ledger_handle=lhandle(l),worker=worker)
 empty=copy.deepcopy(retired);empty['terminal']=None
 refuse('row-absence-is-not-retirement',empty,'retire',row_id=item['id'],ledger=l,ledger_handle=lhandle(l),worker=worker)
 refuse('retired-id-cannot-be-reenqueued',retired,'enqueue',item=item,handoff_coalesce=True)
 later=enqueue(retired,row(3,cap='workflow:latest'));check('enqueue-preserves-terminal-proof',later['terminal']==retired['terminal'])
 l=levent(l,'queue-ack',receipt={**receipt,'queue_sha256':digest(retired)});l=levent(l,'complete')
 replay=copy.deepcopy(retired);replay['rows'].append(copy.deepcopy(associated['rows'][0]))
 cleaned=event(replay,'drop-replay',row_id=item['id'],ledger=l,ledger_handle=lhandle(l))
 check('replayed-associated-row-drops-against-highwater',len(cleaned['rows'])==1 and cleaned['terminal']==retired['terminal'])
 refuse('future-associated-row-is-not-stale',associated,'drop-replay',row_id=item['id'],ledger=ledger,ledger_handle=lhandle(ledger))
 direct=origin(item);direct['row_id']=None;direct_l=levent(ledger,'start',origin=direct,worker=worker,clock=clock)
 refuse('direct-episode-cannot-acquire-queue-row',claimed,'associate',row_id=item['id'],ledger=direct_l,ledger_handle=lhandle(direct_l),worker=worker)

 # A missed claim gate must not turn an unrelated completed sequence into proof
 # that this row was delivered. Build the reviewer's counterexample with real
 # input-model transitions; OS worker-absence proof still belongs to the bridge.
 lost_item=row(7,cap='workflow:x');lost_claim=claim(enqueue(idle,lost_item),lost_item)
 other_origin=origin(lost_item,nonce='9'*32);other_origin['row_id']=None
 other=levent(ledger,'start',origin=other_origin,worker=worker,clock=clock)
 other=levent(other,'expire',clock=dict(id='boot-fixture',now=110));other=levent(other,'complete')
 r=refuse('never-started-claim-is-not-replay',lost_claim,'drop-replay',row_id=lost_item['id'],ledger=other,ledger_handle=lhandle(other))
 check('consumed-claim-has-reconciliation-diagnostic','claimed-row-sequence-consumed-by-other-episode' in r.get('error',''),r)
 r=refuse('claimed-row-with-matching-outcome-still-needs-association',claimed,'drop-replay',row_id=item['id'],ledger=l,ledger_handle=lhandle(l))
 check('unassociated-matching-outcome-has-reconciliation-diagnostic','claimed-row-reconciliation-required' in r.get('error',''),r)
 refuse('associated-replay-checks-retained-outcome-nonce',associated,'drop-replay',row_id=item['id'],ledger=other,ledger_handle=lhandle(other))
 wrong_row=copy.deepcopy(l);wrong_row['seats']['left']['last_outcome']['row_id']=row(99)['id']
 refuse('associated-replay-checks-retained-outcome-row',associated,'drop-replay',row_id=item['id'],ledger=wrong_row,ledger_handle=lhandle(wrong_row))
 invalid_ledger=copy.deepcopy(l);invalid_ledger['seats']['left']['last_outcome']['sequence']=2
 refuse('replay-requires-valid-whole-ledger',associated,'drop-replay',row_id=item['id'],ledger=invalid_ledger,ledger_handle=lhandle(invalid_ledger))
 unclaimed_replay=enqueue(idle,lost_item)
 refuse('unclaimed-row-is-not-replay',unclaimed_replay,'drop-replay',row_id=lost_item['id'],ledger=other,ledger_handle=lhandle(other))

 recovery=dict(type='abandon',row_id=lost_item['id'],ledger=other,ledger_handle=lhandle(other),proof=dict(kind='absent',process=worker))
 r=call('event',state=lost_claim,handle=qhandle(lost_claim),event=recovery)
 check('consumed-unstarted-claim-recovers-exact-row',r.get('ok') and r.get('old_unchanged') and r['value']['rows']==[dict(item=lost_item,stage='unclaimed',claim=None)] and r['value']['revision']==lost_claim['revision']+1,r)
 if r.get('ok'):
  recovered=claim(r['value'],lost_item,l=other,o=origin(lost_item,nonce='a'*32))
  check('recovered-row-can-claim-next-sequence',recovered['rows'][0]['claim']['sequence']==2 and recovered['rows'][0]['claim']['predecessor']==lhandle(other))
 else:check('recovered-row-can-claim-next-sequence',False,'recovery refused')
 for label,p in [('same-worker',dict(kind='same-worker',process=worker)),('wrong-worker',dict(kind='absent',process=dict(pid=201,start='another-start'))),('age',dict(kind='old',process=worker))]:
  refuse('consumed-claim-recovery-requires-absence-'+label,lost_claim,'abandon',row_id=lost_item['id'],ledger=other,ledger_handle=lhandle(other),proof=p)
 refuse('same-episode-outcome-cannot-abandon-claim',claimed,'abandon',row_id=item['id'],ledger=l,ledger_handle=lhandle(l),proof=proof)
 refuse('associated-row-cannot-be-abandoned-after-completion',associated,'abandon',row_id=item['id'],ledger=l,ledger_handle=lhandle(l),proof=proof)
 same_row=copy.deepcopy(other);same_row['seats']['left']['last_outcome']['row_id']=lost_item['id']
 refuse('different-nonce-same-row-cannot-abandon-claim',lost_claim,'abandon',row_id=lost_item['id'],ledger=same_row,ledger_handle=lhandle(same_row),proof=proof)
 for label,mutate in [('scope',lambda v:v['seats']['left']['scope'].__setitem__('launch_id','l-other')),('clock',lambda v:v['seats']['left'].__setitem__('clock_id','boot-other')),('binding',lambda v:v['app'].__setitem__('inode',33))]:
  changed=copy.deepcopy(other);mutate(changed)
  refuse('consumed-claim-recovery-binds-'+label,lost_claim,'abandon',row_id=lost_item['id'],ledger=changed,ledger_handle=lhandle(changed),proof=proof)
 newer_origin=origin(lost_item,nonce='8'*32);newer_origin['row_id']=None
 newer=levent(other,'start',origin=newer_origin,worker=dict(pid=202,start='new-owner'),clock=clock)
 refuse('active-seat-cannot-abandon-consumed-claim',lost_claim,'abandon',row_id=lost_item['id'],ledger=newer,ledger_handle=lhandle(newer),proof=proof)
 newer=levent(newer,'expire',clock=dict(id='boot-fixture',now=110));newer=levent(newer,'complete')
 refuse('lost-outcome-history-cannot-abandon-claim',lost_claim,'abandon',row_id=lost_item['id'],ledger=newer,ledger_handle=lhandle(newer),proof=proof)
 older=event(associated,'drop-replay',row_id=item['id'],ledger=newer,ledger_handle=lhandle(newer))
 check('associated-replay-below-retained-outcome-still-drops',not older['rows'])
 document=row(4,prompt='original multiline\ninbox instruction');document_q=enqueue(idle,document)
 document_o=origin(row(4));document_o['inbox']=dict(path='state/inbox/codex/queued.md',sha256='e'*64)
 document_o['payload']='Mercury wake: read /fixture/collab/state/inbox/codex/queued.md and follow it only if still applicable. This was auto-submitted by mercury-live; Operator should not forward or resend it.'
 document_claim=claim(document_q,document,o=document_o)
 check('inbox-origin-retains-original-document',document_claim['rows'][0]['item']['prompt']==document['prompt'])
 document_o['payload']='different wake'
 refuse('claim-cannot-bind-unstartable-inbox-wake',document_q,'claim',row_id=document['id'],ledger=ledger,ledger_handle=lhandle(ledger),origin=document_o,worker=worker)

 full=copy.deepcopy(idle);full['rows']=[dict(item=row(n),stage='unclaimed',claim=None) for n in range(1,65)];full['revision']=65
 r=refuse('row-capacity-refuses-without-eviction',full,'enqueue',item=row(100),handoff_coalesce=True);check('row-full-has-named-diagnostic','input-queue-full' in r.get('error',''))
 partner=value('initialize',binding=binding,seat='right',queue_id='f'*32);partner=ready(partner)
 partner=enqueue(partner,row(100));check('full-left-does-not-consume-right-capacity',len(partner['rows'])==1 and len(full['rows'])==64)
 replaceable=copy.deepcopy(full);replaceable['rows'][0]['item']['dispatch']['cap']='workflow:old'
 replaced=enqueue(replaceable,row(100,cap='workflow:new'));check('full-queue-can-coalesce-unclaimed-row',len(replaced['rows'])==64 and replaced['rows'][0]['item']['id']==row(100)['id'])
 protected_full=claim(replaceable,replaceable['rows'][0]['item'])
 refuse('full-queue-cannot-evict-protected-workflow',protected_full,'enqueue',item=row(100,cap='workflow:new'),handoff_coalesce=True)
 large=copy.deepcopy(idle);large['rows']=[dict(item=row(n,prompt='x'*65000),stage='unclaimed',claim=None) for n in range(1,9)];large['revision']=9
 r=refuse('byte-capacity-refuses-without-eviction',large,'enqueue',item=row(9,prompt='x'*65000),handoff_coalesce=True);check('byte-full-has-named-diagnostic','input-queue-full' in r.get('error',''))
 near=copy.deepcopy(idle)
 for n in range(1,8):near=enqueue(near,row(n,prompt='x'*65000))
 last=row(8,prompt='x');preview=copy.deepcopy(near);preview['revision']+=1;preview['rows'].append(dict(item=last,stage='unclaimed',claim=None))
 room=524288-8192-len(json.dumps(preview,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode())-256
 assert 0<room<65536,room
 last=row(8,prompt='x'*room);near=enqueue(near,last)
 long_clock='🌐'*200;long_worker=dict(pid=303,start='🌐'*400)
 near_l=value('ledger-initialize',binding={**binding,'app':dict(path='/fixture/app',device=1,inode=3)},scopes=scopes,clock_id=long_clock)
 near_o=origin(last);near_o['budget']['clock_id']=long_clock
 near_claim=event(near,'claim',row_id=last['id'],ledger=near_l,ledger_handle=lhandle(near_l),origin=near_o,worker=long_worker)
 check('byte-headroom-allows-max-metadata-claim',len(json.dumps(near_claim,ensure_ascii=False,separators=(',',':')).encode())<=524288)
 near_l=levent(near_l,'start',origin=near_o,worker=long_worker,clock=dict(id=long_clock,now=100))
 near_associated=bound(near_claim,'associate',near_l,row_id=last['id'])
 near_l=levent(near_l,'associate',receipt=dict(row_id=last['id'],sequence=1,nonce='c'*32,queue_sha256=digest(near_associated)))
 near_l=levent(near_l,'expire',clock=dict(id=long_clock,now=110))
 near_retired=bound(near_associated,'retire',near_l,row_id=last['id'])
 check('byte-headroom-allows-terminal-retirement',len(near_retired['rows'])==7 and len(json.dumps(near_retired,ensure_ascii=False,separators=(',',':')).encode())<=524288)
 unclaimed=enqueue(idle,row(30));dropped=event(unclaimed,'drop',row_id=row(30)['id'],row_sha256=digest(row(30)),reason='stale-handoff')
 check('unclaimed-drop-removes-only-exact-row',not dropped['rows'])
 refuse('unclaimed-drop-rejects-changed-content',unclaimed,'drop',row_id=row(30)['id'],row_sha256='f'*64,reason='stale-handoff')
 for text in ['line one\nline two\tdata','café 雲']:
  a=enqueue(idle,row(1,prompt=text));check('original-inbox-text-preserved-'+str(len(text)),a['rows'][0]['item']['prompt']==text)
 for text in ['','bad\x00text','bad\x1btext','bad\x85text','x'*65537]:
  refuse('invalid-original-text-'+str(len(text)),idle,'enqueue',item=row(1,prompt=text),handoff_coalesce=True)

 for label,mutate in [
  ('unknown-field',lambda v:v.__setitem__('extra',1)),
  ('numeric-string',lambda v:v.__setitem__('revision',str(v['revision']))),
  ('boolean-revision',lambda v:v.__setitem__('revision',True)),
  ('numeric-record',lambda v:v.__setitem__('record',1)),
  ('numeric-phase',lambda v:v.__setitem__('phase',1)),
  ('numeric-seat',lambda v:v.__setitem__('seat',1)),
  ('numeric-stage',lambda v:v['rows'][0].__setitem__('stage',1)),
  ('numeric-launch',lambda v:v['rows'][0]['item'].__setitem__('launch_id',1)),
  ('numeric-predecessor-seat',lambda v:v['rows'][0]['claim']['predecessor'].__setitem__('seat',1)),
  ('numeric-claim-clock',lambda v:v['rows'][0]['claim']['created'].__setitem__('clock_id',1)),
  ('string-claim-time',lambda v:v['rows'][0]['claim']['created'].__setitem__('monotonic','100')),
  ('different-claim-clock',lambda v:v['rows'][0]['claim']['created'].__setitem__('clock_id','other-boot')),
  ('wrong-seat',lambda v:v.__setitem__('seat','codex')),
  ('bad-bootstrap',lambda v:v['bootstrap'].__setitem__('pending_sha256','f'*64)),
  ('wrong-row-digest',lambda v:v['rows'][0]['claim'].__setitem__('row_sha256','f'*64)),
  ('changed-original',lambda v:v['rows'][0]['item'].__setitem__('prompt','changed')),
  ('missing-claim',lambda v:v['rows'][0].__setitem__('claim',None)),
  ('bad-predecessor',lambda v:v['rows'][0]['claim']['predecessor'].__setitem__('generation',1)),
  ('duplicate-row',lambda v:v['rows'].append(copy.deepcopy(v['rows'][0])))]:
  damaged=copy.deepcopy(associated);mutate(damaged);r=call('validate',state=damaged);check('strict-record-'+label,not r.get('ok') and r.get('old_unchanged'),r)
 exhausted=copy.deepcopy(idle);exhausted['revision']=9007199254740991
 refuse('queue-revision-never-wraps',exhausted,'enqueue',item=row(),handoff_coalesce=True)
 surrogate=copy.deepcopy(q);surrogate['rows'][0]['item']['prompt']='\ud800'
 for raw in ['{"schema":1,"schema":1}','['+('0,'*100)+']',' '*524289,json.dumps(surrogate)]:
  r=call('decode',raw=raw);check('strict-decoder-'+str(len(raw)),not r.get('ok'),r)
 for label,state in [('pending',pending),('ready',idle),('queued',q),('claimed',claimed),('associated',associated),('retired',retired)]:
  r=call('validate',state=state);check('same-object-validation-'+label,r.get('ok') and r.get('old_unchanged'),r)
  r=call('decode',raw=json.dumps(state));check('roundtrip-'+label,r.get('ok') and r.get('value')==state,r)
 print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
