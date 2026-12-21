"""Pure lifecycle decisions and strict observations; no input, signals or live state."""
import copy, hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve(); passed=failed=0
DRIVER=r'''
use JSON::PP; my $j=JSON::PP->new->canonical; my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/lifecycle-model.pl";
 my($k,$e)=MercuryRoster::kinds($ARGV[0]);die $e unless $k;
 my $op=$a->{op};
 if($op eq 'origin'){MercuryLifecycle::validate_origin($a->{origin},$k);$out={ok=>1,digest=>MercuryLifecycle::digest($a->{origin})}}
 elsif($op eq 'reuse-origin'){
  my $before=$j->encode($a);my $digest=MercuryLifecycle::digest($a->{origin});
  MercuryLifecycle::validate_origin($a->{origin},$k) for 1..2;
  die 'origin digest changed' unless MercuryLifecycle::digest($a->{origin}) eq $digest;
  MercuryLifecycle::validate_origin($a->{origin},$k);
  die 'origin validation mutated input' unless $j->encode($a) eq $before;
  $out={ok=>1,digest=>$digest};
 }
 elsif($op eq 'reuse-token'){
  my $before=$j->encode($a);
  my $t=MercuryLifecycle::capture(@{$a}{qw(origin state observed)},$k);
  my $scope=MercuryLifecycle::check($t,@{$a}{qw(origin state observed)},$k);
  die 'token roundtrip mutated input' unless $j->encode($a) eq $before;
  die 'token changed on reuse' unless MercuryLifecycle::capture(@{$a}{qw(origin state observed)},$k) eq $t;
  $out=$scope;
 }
 elsif($op eq 'reuse-boot'){
  my $before=$j->encode($a);
  $out=MercuryLifecycle::boot_reconcile(@{$a}{qw(origin latch proof)},$k);
  my $again=MercuryLifecycle::boot_reconcile(@{$a}{qw(origin latch proof)},$k);
  die 'boot reconciliation mutated input or decision' unless $j->encode($a) eq $before && MercuryChange::same($out,$again);
 }
 elsif($op eq 'input'){$out=MercuryLifecycle::input_scope(@{$a}{qw(origin state observed)},$k)}
 elsif($op eq 'token'){my $t=MercuryLifecycle::capture(@{$a}{qw(origin state observed)},$k);$out={token=>$t}}
 elsif($op eq 'check'){$out=MercuryLifecycle::check($a->{token},@{$a}{qw(origin state observed)},$k)}
 elsif($op eq 'receipt'){$out=MercuryLifecycle::receipt_scope(@{$a}{qw(origin state observed binding verb)},$k)}
 elsif($op eq 'resume'){$out=MercuryLifecycle::resume_change(@{$a}{qw(origin state release observed)},$k)}
 elsif($op eq 'boot'){$out=MercuryLifecycle::boot_reconcile(@{$a}{qw(origin latch proof)},$k)}
 elsif($op eq 'read-origin'){$out=MercuryLifecycle::read_origin($a->{collab},$a->{path},$k)}
 elsif($op eq 'read-exit'){$out=MercuryLifecycle::read_exit($a->{collab})}
 else {die 'bad fixture op'}
 1;
} or $out={error=>"$@"};print $j->encode($out);
'''
def check(label,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+label,flush=True)
 else:failed+=1;print('FAIL '+label+' -- '+str(detail)[-650:],flush=True)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def clone(v):return copy.deepcopy(v)
with tempfile.TemporaryDirectory(prefix='mercury-lifecycle-model-') as td:
 h=Path(td);c=h/'collab';c.mkdir();s=c/'state';(s/'live').mkdir(parents=True)
 def identity(p):return dict(path=str(p),device=p.stat().st_dev,inode=p.stat().st_ino)
 proc=lambda n:dict(pid=n,start='fixture-start-'+str(n))
 seats=dict(left=dict(tuple=dict(participant='claude-code',kind='claude',incarnation=1),pane='%1',process=proc(101),availability='usable'),right=dict(tuple=dict(participant='codex',kind='codex',incarnation=1),pane='%2',process=proc(102),availability='usable'))
 assignment=dict(mode='dual',team_revision=2,assignment_revision=2,mode_revision=0,lead='codex',active_agent='unassigned')
 runtime=dict(status='verified',socket=dict(path=str(h/'tmux.sock'),device=1,inode=2),server=proc(100),session=dict(id='$1',created=1,name='fixture'),seats=seats)
 origin=dict(schema=1,record='lifecycle-origin',project_id='fixture',request_id='docs-one',purpose='documents',collaboration=identity(c),app=identity(ROOT),launch_id='l-one',budget=dict(clock_id='fixture-boot',started=100,save_until=160,deadline=180),runtime=runtime,assignment=assignment,prior_escape=dict(left=None,right=None),preemption=None,owned_processes=[proc(101),proc(102)])
 def state(o=origin):return dict(schema=1,record='lifecycle-view',request_id=o['request_id'],origin_digest=digest(o),revision=1,phase='starting',saving_disabled=None,began=False,acknowledged=False,worker=dict(request_id=o['request_id'],generation=1,process=proc(103)),delivery=dict(id='a'*32,seat='right',path='state/inbox/codex/lifecycle-'+o['request_id']+'.md',sha256='b'*64,bytes=120),input=dict(id='c'*32,seat='right',operation='save-text',stage='prepared'),last_escape=dict(left=None,right=None))
 def observed(o=origin):return dict(collaboration=clone(o['collaboration']),app=clone(o['app']),launch_id=o['launch_id'],clock_id=o['budget']['clock_id'],now=110,runtime=clone(o['runtime']),assignment=clone(o['assignment']),exit_gate='absent',change=None)
 def call(op,root=ROOT,**kw):
  p=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(op=op,**kw)),capture_output=True,text=True,timeout=5,env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),HOME=td,TMPDIR=td,PATH='/usr/bin:/bin',LANG='C.UTF-8'))
  return json.loads(p.stdout) if p.returncode==0 else dict(error=p.stderr,exit=p.returncode)
 def invoke(op='input',o=None,v=None,x=None,**kw):
  o=o or origin;return call(op,origin=o,state=v or state(o),observed=x or observed(o),**kw)
 def refuses(label,reason,**kw):
  out=invoke(**kw);check(label,reason in out.get('error',''),out)
 out=call('origin',origin=origin);check('L1-valid-origin',out.get('digest')==digest(origin),out)
 out=call('reuse-origin',origin=origin);check('L46-reuse-decoded-origin-stable-types-and-digest',out.get('digest')==digest(origin),out)
 out=invoke('reuse-token');check('L47-capture-check-same-decoded-objects',out.get('participant')=='codex',out)
 out=invoke();check('L2-exact-save-scope',out.get('participant')=='codex' and out.get('pane')=='%2' and out.get('text','').startswith('Mercury wake: read '+str(c)+'/state/inbox/codex/'),out)
 # Independently mutate every binding dimension; require named refusal, not any error.
 for field,value in [('launch_id','l-old'),('clock_id','other-boot'),('now',160),('exit_gate','latched'),('exit_gate','damaged')]:
  x=observed();x[field]=value;refuses('L3-context-'+field+'-'+str(value),'lifecycle:',x=x)
 for name,mut in [('collab',lambda x:x['collaboration'].__setitem__('inode',99)),('app',lambda x:x['app'].__setitem__('inode',99)),('assignment',lambda x:x['assignment'].__setitem__('team_revision',3)),('incarnation',lambda x:x['runtime']['seats']['right']['tuple'].__setitem__('incarnation',2)),('pane',lambda x:x['runtime']['seats']['right'].__setitem__('pane','%9')),('pid',lambda x:x['runtime']['seats']['right']['process'].__setitem__('pid',999)),('start',lambda x:x['runtime']['seats']['right']['process'].__setitem__('start','reused-pid')),('session',lambda x:x['runtime']['session'].__setitem__('created',99)),('server',lambda x:x['runtime']['server'].__setitem__('start','reused-server')),('socket',lambda x:x['runtime']['socket'].__setitem__('inode',99)),('stopping',lambda x:x['runtime']['seats']['right'].__setitem__('availability','stopping'))]:
  x=observed();mut(x);refuses('L4-binding-'+name,'lifecycle:',x=x)
 for phase in ('preempting','saving','finishing','closing','complete','incomplete','cancelled','failed'):
  v=state();v['phase']=phase;v['began']=phase=='saving';refuses('L5-no-save-'+phase,'lifecycle:',v=v)
 for name,mut in [('disabled',lambda v:v.__setitem__('saving_disabled','team-lock-unavailable')),('began',lambda v:v.__setitem__('began',True)),('acked',lambda v:v.__setitem__('acknowledged',True)),('issued',lambda v:v['input'].__setitem__('stage','issued')),('unknown-op',lambda v:v['input'].__setitem__('operation','clear-draft')),('wrong-seat',lambda v:v['input'].__setitem__('seat','left')),('wrong-payload-path',lambda v:v['delivery'].__setitem__('path','state/inbox/codex/other.md')),('wrong-request',lambda v:v.__setitem__('request_id','docs-other')),('origin-mismatch',lambda v:v.__setitem__('origin_digest','0'*64))]:
  v=state();mut(v);refuses('L6-state-'+name,'lifecycle:',v=v)
 for name,mut in [('extra',lambda o:o.__setitem__('extra',True)),('string-schema',lambda o:o.__setitem__('schema','1')),('string-time',lambda o:o['budget'].__setitem__('save_until','160')),('bad-order',lambda o:o['budget'].__setitem__('deadline',150)),('same-pane',lambda o:o['runtime']['seats']['left'].__setitem__('pane','%2')),('duplicate-owned',lambda o:o['owned_processes'].append(proc(101))),('bad-purpose',lambda o:o.__setitem__('purpose','change')),('bad-path',lambda o:o['collaboration'].__setitem__('path','/tmp/../collab'))]:
  o=clone(origin);mut(o);out=call('origin',origin=o);check('L7-strict-origin-'+name,'lifecycle:' in out.get('error',''),out)
 o=clone(origin);o['assignment']=None;refuses('L8-no-substitute-lead','save-assignee-unavailable',o=o)
 o=clone(origin);o['runtime']['seats']['right']['tuple']=dict(participant='antigravity',kind='antigravity',incarnation=2);o['assignment']['lead']='antigravity';v=state(o);v['delivery']['path']='state/inbox/antigravity/lifecycle-docs-one.md';refuses('L9-unqualified-kind','unqualified-screen-set',o=o,v=v)
 o=clone(origin);o['assignment'].update(mode='single',mode_revision=1,active_agent='claude-code');v=state(o);v['input']['seat']=v['delivery']['seat']='left';v['delivery']['path']='state/inbox/claude-code/lifecycle-docs-one.md';out=invoke(o=o,v=v);check('L10-single-active-assignee',out.get('participant')=='claude-code',out)
 # JSON strings must not become numeric authority through Perl coercion.
 for name,mut in [('incarnation',lambda o:o['runtime']['seats']['right']['tuple'].__setitem__('incarnation','1')),('server-pid',lambda o:o['runtime']['server'].__setitem__('pid','100')),('clock-number',lambda o:o['budget'].__setitem__('clock_id',123))]:
  o=clone(origin);mut(o);out=call('origin',origin=o);check('L41-numeric-type-'+name,'lifecycle:' in out.get('error',''),out)
 o=clone(origin);o['runtime']['seats']['left']['process']=proc(102);out=call('origin',origin=o);check('L43-duplicate-pane-process-refuses','duplicate-runtime-process' in out.get('error',''),out)
 # Exact token survives no identity change and is never refreshed on check.
 out=invoke('token');token=out.get('token','missing');out=invoke('check',token=token);check('L11-token-roundtrip',out.get('participant')=='codex',out)
 v=state();v['revision']=2;refuses('L12-token-revision-stale','stale-token',op='check',v=v,token=token)
 for bad in ('',token+'=', 'e30', 'x'*8193):refuses('L13-invalid-token-'+str(len(bad)),'token',op='check',token=bad)
 # Interrupted operations are consumed; Escape cooldown follows process identity.
 for op,phase in [('submit','starting'),('interrupt','starting'),('finish-interrupt','finishing'),('copy-cancel','starting')]:
  v=state();v['input']['operation']=op;v['phase']=phase;out=invoke(v=v);check('L14-typed-operation-'+op,out.get('operation')==op,out)
 v=state();v['input']['operation']='interrupt';v['last_escape']['right']=dict(process=proc(102),at=109,intent_id='d'*32);refuses('L15-no-double-escape','escape-settling',v=v)
 x=observed();x['now']=111;out=invoke(v=v,x=x);check('L16-settled-new-intent',out.get('operation')=='interrupt',out)
 o=clone(origin);o['prior_escape']['right']=dict(process=proc(102),at=99,intent_id='d'*32);v=state(o);v['input']['operation']='interrupt';x=observed(o);x['now']=100;refuses('L17-supersession-carries-settle','escape-settling',o=o,v=v,x=x)
 binding=dict(participant='codex',seat='right',incarnation=1,launch_id='l-one')
 out=invoke('receipt',binding=binding,verb='begin');check('L18-bound-begin',out.get('operation')=='begin',out)
 v=state();v.update(phase='saving',began=True);out=invoke('receipt',v=v,binding=binding,verb='acknowledge');check('L19-bound-ack',out.get('operation')=='acknowledge',out)
 b=clone(binding);b['incarnation']=2;refuses('L20-stale-bound-receipt','binding',op='receipt',v=v,binding=b,verb='acknowledge')
 x=observed();x['now']=160;refuses('L21-no-late-ack','save-deadline',op='receipt',v=v,x=x,binding=binding,verb='acknowledge')
 # Exact preemption and release are model decisions; no filesystem mutation.
 o=clone(origin);o['preemption']=dict(change_id='change-one',revision=4,phase='reserved',attempt='change-one/right/2',clock_id='fixture-boot',deadline=150,snapshot_sha256='e'*64,evidence_sha256='f'*64)
 x=observed(o);x['change']=dict(change_id='change-one',attempt='change-one/right/2',request_id='docs-one',evidence_sha256='f'*64,stage='preempted');out=invoke(o=o,x=x);check('L22-exact-preemption-exception',out.get('participant')=='codex',out)
 for name,value in [('request_id','docs-old'),('attempt','change-one/right/3'),('evidence_sha256','0'*64),('stage','working')]:
  xx=clone(x);xx['change'][name]=value;refuses('L23-no-general-gate-bypass-'+name,'preemption',o=o,x=xx)
 release=dict(schema=1,record='lifecycle-release',request_id='docs-one',origin_digest=digest(o),change_id='change-one',attempt='change-one/right/2',clock_id='fixture-boot',deadline=150,evidence_sha256='f'*64,decision='resume')
 v=state(o);v['phase']='complete';out=invoke('resume',o=o,v=v,x=x,release=release);check('L24-exact-documents-release',out.get('decision')=='resume',out)
 vv=clone(v);vv['phase']='finishing';refuses('L25-journal-release-alone-blocks','lifecycle-not-terminal',op='resume',o=o,v=vv,x=x,release=release)
 rr=clone(release);rr['request_id']='docs-old';refuses('L26-old-release-cannot-release-new-request','release',op='resume',o=o,v=v,x=x,release=rr)
 xx=clone(x);xx['now']=150;refuses('L27-release-never-extends-attempt','preemption-budget-exhausted',op='resume',o=o,v=v,x=xx,release=release)
 rr=clone(release);rr['deadline']=200;refuses('L28-release-cannot-refresh-deadline','release',op='resume',o=o,v=v,x=x,release=rr)
 # A1 names the launcher boot owner and requires exact retained proof.
 exit_o=clone(origin);exit_o.update(purpose='shutdown',request_id='exit-one')
 latch_value=dict(schema=1,record='exit-preemption',request_id='exit-one',origin_digest=digest(exit_o),reason='lifecycle-lock-unavailable',owner=dict(request_id='exit-one',generation=1,process=proc(103)))
 latch=dict(status='latched',value=latch_value,identity=dict(device=1,inode=12,mode=384,size=len(json.dumps(latch_value)),sha256=hashlib.sha256(json.dumps(latch_value).encode()).hexdigest()))
 proof=dict(owner='launcher-boot',stage='before-begin-launch',origin_digest=digest(exit_o),latch_digest=digest(latch_value),latch_identity=clone(latch['identity']),session=dict(server=proc(100),session=clone(runtime['session']),state='gone'),processes=[dict(process=proc(n),state='gone') for n in (101,102,103)],outcome=dict(path='state/shutdown/exit-one/outcome.json',sha256='9'*64,request_id='exit-one',origin_digest=digest(exit_o),owned_processes=[proc(101),proc(102),proc(103)]))
 out=call('boot',origin=exit_o,latch=latch,proof=proof);check('L29-launcher-reconciliation-decision',out.get('decision')=='clear-exact-latch' and out.get('latch_digest')==digest(latch_value) and out.get('expected_identity')==latch['identity'],out)
 out=call('reuse-boot',origin=exit_o,latch=latch,proof=proof);check('L48-repeat-boot-on-same-decoded-objects',out.get('decision')=='clear-exact-latch',out)
 for name,mut in [('wrong-owner',lambda p:p.__setitem__('owner','change-worker')),('late-boot',lambda p:p.__setitem__('stage','after-input')),('session-alive',lambda p:p['session'].__setitem__('state','alive')),('session-unknown',lambda p:p['session'].__setitem__('state','unknown')),('wrong-session',lambda p:p['session']['session'].__setitem__('created',2)),('owner-alive',lambda p:p['processes'][-1].__setitem__('state','alive')),('missing-process',lambda p:p['processes'].pop(0)),('changed-latch',lambda p:p.__setitem__('latch_digest','0'*64)),('replaced-identical-latch',lambda p:p['latch_identity'].__setitem__('inode',13)),('missing-outcome',lambda p:p.__setitem__('outcome',None))]:
  pp=clone(proof);mut(pp);out=call('boot',origin=exit_o,latch=latch,proof=pp);check('L30-unresolved-exit-'+name,'exit-preemption-unresolved' in out.get('error',''),out)
 v=state();v['input']['operation']='interrupt';v['last_escape']['right']=dict(process=proc(102),at=100,intent_id=v['input']['id']);refuses('L42-consumed-escape-does-not-renew-after-settle','escape-intent-consumed',v=v)
 # The type/identity decisions above do not execute, clear, signal, or mint a lease.
 # Strict readers are independent of state locks and do not create missing state.
 def snap():return {str(p.relative_to(c)):(p.read_bytes(),p.stat().st_mode&0o777) for p in c.rglob('*') if p.is_file() and not p.is_symlink()}
 before=snap();out=call('read-exit',collab=str(c));check('L31-absent-exit-no-files',out.get('status')=='absent' and before==snap(),out)
 path=c/'state/documents/docs-one/origin.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(origin));path.chmod(0o600)
 before=snap();out=call('read-origin',collab=str(c),path=str(path.relative_to(c)));check('L32-read-origin-identity',out.get('value')==origin and out.get('identity',{}).get('sha256')==hashlib.sha256(path.read_bytes()).hexdigest() and before==snap(),out)
 lp=s/'live/exit-preemption.json';lp.write_text(json.dumps(latch_value));lp.chmod(0o600);out=call('read-exit',collab=str(c));check('L33-read-latched',out.get('status')=='latched' and out.get('value')==latch_value,out)
 pp=clone(proof);pp['latch_identity']=clone(out.get('identity',{}));before=snap();decision=call('boot',origin=exit_o,latch=out,proof=pp);check('L44-reader-to-boot-decision-no-clear',decision.get('decision')=='clear-exact-latch' and decision.get('expected_identity')==out.get('identity') and before==snap(),decision)
 for name,content in [('empty',''),('duplicate','{"schema":1,"schema":1}'),('oversized','x'*2097153),('array','[]')]:
  lp.write_text(content);out=call('read-exit',collab=str(c));check('L34-damaged-exit-blocks-'+name,out.get('status')=='damaged' and out.get('reason'),out)
 lp.unlink();lp.symlink_to(path);out=call('read-exit',collab=str(c));check('L35-linked-latch-is-damaged',out.get('status')=='damaged',out);lp.unlink()
 os.mkfifo(lp,0o600);out=call('read-exit',collab=str(c));check('L36-fifo-does-not-block',out.get('status')=='damaged',out);lp.unlink()
 lp.write_text(json.dumps(latch_value));lp.chmod(0o644);out=call('read-exit',collab=str(c));check('L37-public-readable-authority-refuses',out.get('status')=='damaged',out)
 lp.unlink();(s/'live').rmdir();(s/'live').write_text('not a directory');out=call('read-exit',collab=str(c));check('L38-bad-parent-not-absence',out.get('status')=='damaged',out)
 out=call('read-origin',collab=str(c),path='../escape');check('L39-reader-path-refuses','path' in out.get('error',''),out)
 installed=h/'installed';env=dict(PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'),HOME=td,TMPDIR=td,PATH='/usr/bin:/bin',LANG='C.UTF-8',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true')
 installed_run=subprocess.run(['bash',str(ROOT/'bin/mercury-init'),str(installed)],env=env,capture_output=True,text=True,timeout=30)
 installed_model=installed/'packaging/lifecycle-model.pl';out=call('origin',root=installed,origin=origin) if installed_model.exists() else dict(error='module missing')
 check('L45-disposable-install-module-and-dependencies',installed_run.returncode==0 and installed_model.exists() and installed_model.read_bytes()==(ROOT/'packaging/lifecycle-model.pl').read_bytes() and out.get('ok')==1,(installed_run.stderr,out))
 # Narrow source mutant proves that the completed-phase refusal matters.
 source=ROOT/'packaging/lifecycle-model.pl'
 if source.exists():
  mutant=h/'mutant';shutil.copytree(ROOT/'packaging',mutant/'packaging');shutil.copytree(ROOT/'bin',mutant/'bin')
  f=mutant/'packaging/lifecycle-model.pl';code=f.read_text();anchor="$s->{phase} eq 'starting' or fail('save-phase');"
  if code.count(anchor)==1:
   f.write_text(code.replace(anchor,'# fixture mutant: omitted save-phase check'));vv=state();vv['phase']='complete';out=invoke(v=vv,root=mutant);check('L40-negative-control-completed-request-would-authorize',out.get('participant')=='codex',out)
  else:check('L40-negative-control-completed-request-would-authorize',False,'phase anchor missing')
 else:check('L40-negative-control-completed-request-would-authorize',False,'model missing')
print(f'lifecycle model: {passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
