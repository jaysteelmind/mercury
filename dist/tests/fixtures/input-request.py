"""Actual request observations in existing stores. No native client or provider."""
import base64, copy, hashlib, json, os, shutil, stat, subprocess, sys, tempfile, time
from pathlib import Path

ROOT=Path(sys.argv[1]).resolve();passed=failed=0
DRIVER=r'''
use strict;use warnings;use JSON::PP;use Digest::SHA qw(sha256_hex);use File::Find ();
use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm sleep);
use Fcntl qw(:flock);use POSIX ();
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
eval {
 require "$ARGV[0]/packaging/input-request.pl";
 require "$ARGV[0]/packaging/input-queue-bridge.pl";
 my $c=$a->{collab};my ($k,$err)=MercuryRoster::kinds($ARGV[0]);die $err unless $k;
 my $outer=MercuryChange::open_store($c,'fixture',$k,'exclusive');
 my $unwrap=sub {my($r)=@_;die $j->encode($r) unless $r->{status} eq 'ok';$r->{result}};
 my $end=clock_gettime(CLOCK_MONOTONIC)+3;my $self=MercuryInputProcess::sample_self($end);
 die $j->encode($self) unless $self->{status} eq 'observed';my $clock=$self->{clock}{id};
 my %scopes;
 for my $name(qw(left right)) {$scopes{$name}={project_id=>'fixture',launch_id=>'l-fixture',seat=>$name,
  socket=>{path=>"$c/unused.sock",device=>1,inode=>2},server=>{pid=>100,start=>'fixture-server'},
  session=>'$1',created=>123,window=>'@1',pane=>$name eq 'left'?'%1':'%2',process=>{pid=>$name eq 'left'?101:102,start=>'fixture-provider'}}}
 my $app_id=MercuryChange::identity($a->{wrong_app}?$c:$ARGV[0]);
 my $l=$unwrap->(MercuryInputStore::with_store($outer,$end,sub {
  my ($ctx)=@_;my $v=MercuryInputState::initialize({project_id=>'fixture',collaboration=>$outer->{identity},app=>$app_id},\%scopes,$a->{foreign_clock}?'foreign':$clock);
  MercuryInputStore::initialize($ctx,$v);
  for my $name(qw(left right)) {$unwrap->(MercuryInputQueueStore::bootstrap($ctx,$outer,$name,$end,$name eq 'left'?'1'x32:'2'x32))}
  return MercuryInputStore::read_current($ctx);
 }));
 my $tuple=$a->{tuple}//{participant=>'codex',kind=>'codex',incarnation=>1};
 my $b={schema=>1,project_id=>'fixture',collaboration=>$outer->{identity},mode=>'strict',launch=>'l-fixture',seat=>'right',%$tuple};
 my $d=$a->{dispatch};my $render=MercuryInputRequestModel::render($d,$b);
 my $in='state/inbox/'.$tuple->{participant}.'/unique.md';my $path="$c/$in";
 mkdir("$c/state/inbox",0700) unless -d "$c/state/inbox";mkdir("$c/state/inbox/$tuple->{participant}",0700) unless -d "$c/state/inbox/$tuple->{participant}";
 my $bytes=MercuryInputRequestModel::inbox_bytes($d,$b);
 $bytes.="unrelated instruction\n" if ($a->{inbox_case}//'') eq 'changed';
 $bytes='x'x65537 if ($a->{inbox_case}//'') eq 'oversized';
 open(my $f,'>:raw',$path) or die $!;print $f $bytes;close($f);chmod(0600,$path) or die $!;
 my $token=MercuryDelivery::encode_token($b);$token=$a->{token} if exists $a->{token};
 my $t=clock_gettime(CLOCK_MONOTONIC);my $o={kind=>'delivery',nonce=>'3'x32,token=>$token,tuple=>$tuple,dispatch=>$d,
  payload=>MercuryInputRequestModel::wake_payload($b,$in),inbox=>{path=>$in,sha256=>sha256_hex($bytes)},row_id=>$a->{queued}?'4'x32:undef,
  budget=>{clock_id=>$clock,started=>$t,deadline=>$t+($a->{episode_remaining}//10)},limits=>{text=>2,submit=>2}};
 $o->{payload}='unrelated inline input' if $a->{bad_payload};
 $o->{inbox}{sha256}='f'x64 if $a->{bad_inbox_hash};
 if($a->{legacy}) {$o->{dispatch}={fingerprint=>'a'x64,cap=>'workflow:legacy',transport=>'workflow'}}
 if($a->{goal}) {delete @{$o}{qw(inbox row_id)};$o->{kind}='goal-resume';$o->{payload}='/goal resume';$o->{dispatch}={fingerprint=>'a'x64,cap=>'goal',transport=>'goal'};$o->{policy}={enabled=>JSON::PP::true,cooldown=>1,screen_sha256=>'a'x64}}
 if($a->{expired}) {$o->{budget}{started}-=20;$o->{budget}{deadline}-=20}
 my $row={id=>'4'x32,launch_id=>'l-fixture',token=>$token,tuple=>$tuple,dispatch=>$o->{dispatch},prompt=>$a->{bad_prompt}?'unrelated prompt':$render->{instruction}};
 if($a->{queued}) {$unwrap->(MercuryInputQueueStore::enqueue($outer,'right',$end,'2'x32,$row,JSON::PP::false))}
 if($a->{active}) {
  my $req={predecessor=>MercuryInputState::handle($l->{value},'right'),origin=>$o,worker=>$self->{process},clock=>{id=>$clock,now=>$o->{budget}{started}}};
  if($a->{queued}) {$req->{row_id}=$row->{id};$req->{row_sha256}=MercuryInputState::digest($row);$unwrap->(MercuryInputQueueBridge::start_queued($outer,'right',$end,$req))}
  else {$unwrap->(MercuryInputQueueBridge::start_direct($outer,'right',$end,$req))}
  if($a->{active} ne 'ready') {$unwrap->(MercuryInputStore::with_existing_store($outer,$end,sub {
   my($ctx)=@_;my $l=MercuryInputStore::read_current($ctx);$l=MercuryInputStore::apply_event($ctx,'right',MercuryInputState::handle($l->{value},'right'),{type=>'reserve',nonce=>'5'x32,buffer_nonce=>'6'x32,clock=>{id=>$clock,now=>clock_gettime(CLOCK_MONOTONIC)}});
   $l=MercuryInputStore::apply_event($ctx,'right',MercuryInputState::handle($l->{value},'right'),{type=>'issue',clock=>{id=>$clock,now=>clock_gettime(CLOCK_MONOTONIC)}}) if $a->{active} eq 'issued';return $l;
  }))}
 }
 if(($a->{inbox_case}//'') eq 'mode') {chmod(0644,$path) or die $!}
 if(($a->{inbox_case}//'') eq 'hardlink') {link($path,"$c/inbox-link") or die $!}
 if(($a->{inbox_case}//'') eq 'symlink') {rename($path,"$c/inbox-original") or die $!;symlink("$c/inbox-original",$path) or die $!}
 if(($a->{inbox_case}//'') eq 'missing') {unlink($path) or die $!}
 if(($a->{inbox_case}//'') eq 'parent-link') {rename("$c/state/inbox/$tuple->{participant}","$c/moved-inbox") or die $!;symlink("$c/moved-inbox","$c/state/inbox/$tuple->{participant}") or die $!}
 if($a->{remove_queue}) {unlink "$c/state/live/input-queue-right.$a->{remove_queue}" or die $!}
 my $snapshot=sub {my %s;File::Find::find({no_chdir=>1,wanted=>sub {
  my $p=$File::Find::name;my @s=lstat($p);my $x=[0+$s[1],0+$s[2],0+$s[3]];
  if(-l _) {push @$x,readlink($p)}elsif(-f _) {open(my $f,'<:raw',$p) or die $!;push @$x,sha256_hex(do{local $/;<$f>});close($f)}
  $s{$p}=$x;
 }},$c);return \%s};
 my $before=$snapshot->();my $observed;my @checks;my $escaped;my $fd_before;my $fd_after;my $writes=0;my $poisoned;
 my $fd_count=sub {my @f=glob('/proc/'.$$.'/fd/*');scalar(@f)};
 my $replace=sub {my($p)=@_;open(my $f,'<:raw',$p) or die $!;my $raw=do{local $/;<$f>};close($f);my $mode=(stat($p))[2]&07777;open($f,'>:raw',"$p.replacement") or die $!;print $f $raw;close($f);chmod($mode,"$p.replacement") or die $!;rename("$p.replacement",$p) or die $!};
 my $verify=\&MercuryInputRequest::verify;my $mutated=0;
 if($a->{mutation}) {no warnings 'redefine';*MercuryInputRequest::verify=sub {
  if(!$mutated++) {
   my $m=$a->{mutation};
   if($m eq 'replace-handoff') {$replace->("$c/HANDOFF.md")}
   elsif($m eq 'replace-inbox') {$replace->($path)}
   elsif($m eq 'replace-ledger') {$replace->("$c/state/live/input-state.json")}
   elsif($m eq 'inplace') {open(my $f,'>>',"$c/HANDOFF.md") or die $!;print $f "next: changed\n";close($f)}
   elsif($m eq 'new-lifecycle') {open(my $f,'>',"$c/state/live/shutdown.json") or die $!;print $f '{}';close($f)}
   elsif($m eq 'replace-directory') {rename("$c/state/inbox/$tuple->{participant}","$c/moved-recipient") or die $!;mkdir("$c/state/inbox/$tuple->{participant}") or die $!}
   else {die 'unknown mutation'}
  }
  return $verify->(@_);
 }}
 my $queue_lock;
 if($a->{queue_lock}) {open($queue_lock,'<',"$c/state/live/input-queue-right.lock") or die $!;flock($queue_lock,LOCK_EX|LOCK_NB) or die $!}
 my $enqueue=\&MercuryInputQueueStore::publish;
 my $check_end=clock_gettime(CLOCK_MONOTONIC)+($a->{remaining}//2.9);
 my $read=sub {my ($ctx,$q)=@_;my $l=MercuryInputStore::read_current($ctx);my $h=MercuryInputState::handle($l->{value},'right');
  $h->{revision}++ if $a->{stale_handle};
  my $which=$a->{fake_context}?{%$ctx}:$ctx;my $qq=$a->{fake_queue} && $q?{%$q}:$q;
  if($a->{fork_context}) {
   pipe(my $rx,my $tx) or die $!;my $pid=fork();defined($pid) or die $!;
   if(!$pid) {close($rx);my $v=MercuryInputRequest::candidate($which,'right',$h,$o,$qq);print $tx $j->encode($v);close($tx);POSIX::_exit(0)}
   close($tx);my $v=do{local $/;<$rx>};close($rx);waitpid($pid,0);return $j->decode($v);
  }
  return $a->{active}?MercuryInputRequest::active($which,'right',$h,$a->{expected_stage}//$a->{active}):MercuryInputRequest::candidate($which,'right',$h,$o,$qq);
 };
 my $scope_fd_before=$fd_count->();my $cwd_before=Cwd::getcwd();my $alarm_remaining;
 my $r=MercuryInputStore::with_existing_store($outer,$check_end,sub {
  my ($ctx)=@_;$escaped=$ctx;$fd_before=$fd_count->();alarm($a->{outer_alarm}) if $a->{outer_alarm};
  {no warnings 'redefine';local *MercuryInputStore::publish=sub {$writes++;die 'unexpected input write'};local *MercuryInputQueueStore::publish=sub {$writes++;die 'unexpected queue write'};
   my $call=sub {
    if($a->{paired}) {return $unwrap->(MercuryInputQueueStore::with_existing_queue($outer,$a->{wrong_queue}?'left':'right',$check_end,sub {$read->($ctx,$_[0])}))}
    return $read->($ctx,undef);
   };
   for(1..($a->{repeat}//1)) {
    $observed=$call->();push @checks,$observed;last if $observed->{status} eq 'unavailable';
    if($_<($a->{repeat}//1) && ($a->{between}//'') eq 'replace-handoff') {$replace->("$c/HANDOFF.md")}
    if($_<($a->{repeat}//1) && ($a->{between}//'') eq 'unrelated-arrival') {
     local *MercuryInputQueueStore::publish=$enqueue;
     my $extra={%$row,id=>'7'x32};$extra->{dispatch}=MercuryInputState::copy($row->{dispatch});$extra->{dispatch}{identity}{request_sha256}='e'x64;
     $unwrap->(MercuryInputQueueStore::enqueue($outer,'right',$check_end,'2'x32,$extra,JSON::PP::false));
    }
   }
  }
  $alarm_remaining=alarm(0);alarm($alarm_remaining) if $alarm_remaining>0;
  $fd_after=$fd_count->();$poisoned=eval {MercuryInputFileStore::context($ctx);1}?JSON::PP::false:JSON::PP::true;
  return $observed;
 });
 my $scope_fd_after=$fd_count->();my $cwd_after=Cwd::getcwd();
 close($queue_lock) if $queue_lock;
 if($a->{closed}) {$observed=MercuryInputRequest::candidate($escaped,'right',{},$o,undef)}
 my $after=$snapshot->();close($outer->{lock});
 $out={result=>$observed,checks=>\@checks,boundary=>$r,unchanged=>$j->encode($before) eq $j->encode($after)?JSON::PP::true:JSON::PP::false,writes=>$writes,fd_before=>$fd_before,fd_after=>$fd_after,poisoned=>$poisoned,scope_fd_before=>$scope_fd_before,scope_fd_after=>$scope_fd_after,cwd_restored=>$cwd_before eq $cwd_after?JSON::PP::true:JSON::PP::false,alarm_remaining=>$alarm_remaining};1;
} or $out={error=>"$@"};
print $j->encode($out);
'''

def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-1000:],flush=True)
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def sha(v):return hashlib.sha256(v.encode() if isinstance(v,str) else v).hexdigest()
def assignment(t):return sha('|'.join(str(t[k]) for k in ['work_mode','active_agent','lead','reviewer','mode_revision','assignment_revision']))
def state(route='handoff',who='codex'):
 roster=dict(schema=1,roster_revision=1,seats=dict(left=dict(participant='claude-code',kind='claude',incarnation=1),right=dict(participant=who,kind='codex',incarnation=1)),known=[dict(participant='claude-code',kind='claude'),dict(participant=who,kind='codex')],next_incarnation=dict(left=2,right=2),receipts=[],launch_id='l-fixture',launches=['l-fixture'],binding=dict(mode='strict',since_launch='l-fixture',since_roster_revision=1))
 team=dict(protocol_version=1,project_id='fixture',revision=2,phase='formed',lead=who,reviewer='claude-code',work_mode='dual',active_agent='unassigned',mode_revision=0,assignment_revision=2,first_job='',submissions={},scores={},history=[],roster=roster)
 if who!='codex':team['protocol_version']=2
 if route=='workflow-ownership':team.update(work_mode='single',active_agent=who,mode_revision=2)
 if route=='competition':team.update(phase='submissions',lead='unassigned',reviewer='unassigned')
 epoch=assignment(team);kind='transfer' if route=='workflow-ownership' else 'review'
 status='in-progress' if route=='workflow-continue' else 'ready'
 body=f'protocol_version: 1\ntask_id: task-1\nfrom: claude-code\nto: {who}\nstatus: {status}\nhandoff_kind: {kind}\nhandoff_sequence: 1\n'
 workflow=dict(protocol_version=1,project_id='fixture',revision=5,sequence=1,launch='l-fixture',ready={'claude-code':epoch,who:epoch},receipts={},receipt_assignments={},asked=1,continued=1,standing_lead=who,task=dict(id='task-1',author=who,request='fixture task',launch='l-fixture',status='active',resume_policy='ask'))
 if route in ['handoff','workflow-ownership']:
  workflow['delivery']=dict(id=sha(body),kind=kind,stage='pending',to=who,**{'from':'claude-code'},assignment=epoch,progress_at=int(time.time()))
  if kind=='review':workflow['delivery'].update(implementer='claude-code',return_to='claude-code')
 if route=='assignment':workflow['ready'].pop(who);workflow['task']=None
 if route=='workflow-ask':workflow.update(task=None,asked=0)
 if route=='workflow-continue':workflow['continued']=0
 ids={'handoff':dict(task_id='task-1',request_sha256=sha(body),delivery_kind='review',sequence=1),'workflow-ownership':dict(revision=5,request_sha256=sha(body)),'workflow-ask':dict(revision=5),'workflow-continue':dict(revision=5),'assignment':{},'competition':dict(revision=2,phase='submissions')}
 return team,workflow,body,dict(schema=2,route=route,assignment=epoch,identity=ids[route])

with tempfile.TemporaryDirectory(prefix='mercury-request-fixture-') as td:
 home=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'));serial=0
 def prepare(route='handoff',who='codex'):
  global serial
  serial+=1;c=home/f'case-{serial}'/'fixture';(c/'state/live').mkdir(parents=True);(c/'state/team.lock').touch(mode=0o600)
  t,w,h,d=state(route,who)
  (c/'project.md').write_text('protocol_version: 1\nrecord: project\nproject_id: fixture\nstate: ready\nrepo_dir: '+str(c)+'\n\n# Fixture\n')
  save(c,t,w,h);return c,t,w,h,d
 def save(c,t,w,h):
  (c/'state/team.json').write_text(json.dumps(t));(c/'state/workflow.json').write_text(json.dumps(w));(c/'HANDOFF.md').write_text(h)
 def run(c,d,root=ROOT,**kw):
  started=time.monotonic();r=subprocess.run(['perl','-e',DRIVER,str(root)],input=json.dumps(dict(collab=str(c),dispatch=d,**kw)),env=env,text=True,capture_output=True,timeout=8)
  out=json.loads(r.stdout) if r.returncode==0 else dict(error=r.stderr,code=r.returncode)
  out['elapsed']=time.monotonic()-started;return out
 def status(r):return r.get('result',{}).get('status')
 def expect(name,r,wanted):
  check(name,status(r)==wanted and r.get('unchanged') is True and r.get('writes')==0,r)
  if status(r)==wanted:check(name+'-no-authority',r['result'].get('authority')=='none',r)
 c,t,w,h,d=prepare();first=run(c,d)
 expect('actual-candidate-reads-current-records',first,'current')
 if status(first)!='current':print(f'{passed} passed; {failed} failed');sys.exit(1)
 for route in ['handoff','workflow-ask','workflow-continue','workflow-ownership','assignment','competition']:
  for queued,paired in [(False,False),(False,True),(True,False),(True,True)]:
   c,t,w,h,d=prepare(route);expect(f'route-{route}-queued-{queued}-paired-{paired}',run(c,d,queued=queued,paired=paired),'current')
 for stage in ['ready','reserved','issued']:
  for queued in [False,True]:
   c,t,w,h,d=prepare();expect(f'actual-active-{stage}-{queued}',run(c,d,active=stage,queued=queued),'current')
 for key,kw in [('legacy',dict(legacy=True)),('goal',dict(goal=True))]:
  c,t,w,h,d=prepare();expect('unsupported-'+key,run(c,d,**kw),'unsupported')
 for kw in [dict(fake_context=True),dict(stale_handle=True),dict(wrong_app=True),dict(foreign_clock=True),dict(closed=True),dict(paired=True,wrong_queue=True),dict(paired=True,fake_queue=True),dict(active='reserved',expected_stage='issued')]:
  c,t,w,h,d=prepare();expect('context-refusal-'+str(kw),run(c,d,**kw),'unavailable')
 for opts in [dict(bad_prompt=True,queued=True),dict(bad_payload=True),dict(bad_inbox_hash=True)]+[dict(inbox_case=x) for x in ['changed','mode','hardlink','symlink','parent-link','missing','oversized']]:
  c,t,w,h,d=prepare();expect('inbox-or-row-refusal-'+str(opts),run(c,d,**opts),'unavailable')
 for missing in ['json','lock']:
  c,t,w,h,d=prepare();expect('missing-queue-'+missing,run(c,d,queued=True,remove_queue=missing),'unavailable')
 for field in ['project.md','HANDOFF.md','state/team.json','state/workflow.json']:
  for case in ['missing','symlink','hardlink','oversized','directory']:
   c,t,w,h,d=prepare();f=c/field
   if case=='missing':f.unlink()
   if case=='symlink':f.rename(c/'original');f.symlink_to(c/'original')
   if case=='hardlink':os.link(f,c/'hardlink')
   if case=='oversized':
    # Keep a valid bounded project header to exercise the request reader's
    # separate whole-record limit rather than the earlier header predicate.
    prefix=f.read_bytes() if field=='project.md' else b''
    f.write_bytes(prefix+b'x'*(2097153-len(prefix)))
   if case=='directory':f.unlink();f.mkdir()
   observed=run(c,d)
   if field=='project.md' and case in ('symlink','directory'):
    check('canonical-'+field+'-'+case,observed.get('error','').startswith('mercury project format:') and 'record is not a regular file' in observed['error'] and not (c/'state/live/input-state.json').exists(),observed)
   else:expect('canonical-'+field+'-'+case,observed,'unavailable')
   if case=='oversized':
    found=(observed.get('checks') or [{}])[0]
    check('named-size-limit-'+field,found.get('reason')=='request-record-too-large' and found.get('record')==field and found.get('bytes')==2097153 and found.get('limit')==2097152,observed)
 for route in ['handoff','workflow-ask','workflow-continue','assignment']:
  c,t,w,h,d=prepare(route);(c/'HANDOFF.md').write_text(h+'to: codex\n');expect('duplicate-handoff-'+route,run(c,d),'unavailable')
 for path in ['state/team.json','state/workflow.json']:
  c,t,w,h,d=prepare();f=c/path;f.write_text(f.read_text().replace('"project_id": "fixture"','"project_id": "fixture", "project_id": "fixture"'));expect('duplicate-json-'+path,run(c,d),'unavailable')
 c,t,w,h,d=prepare();(c/'project.md').write_text((c/'project.md').read_text().replace('state: ready','state: ready\nstate: ready'));observed=run(c,d)
 check('duplicate-project-header',observed.get('error','').startswith('mercury project format:') and 'duplicate header key: state' in observed['error'] and not (c/'state/live/input-state.json').exists(),observed)
 for change,wanted in [('assignment','obsolete'),('receipt','obsolete'),('task-paused','waiting'),('task-complete','obsolete'),('task-missing','waiting'),('launch','obsolete'),('handoff-change','obsolete'),('provisional','waiting'),('implicit-roster','unavailable'),('unoriented','waiting'),('blocked','waiting')]:
  c,t,w,h,d=prepare()
  if change=='assignment':t.update(revision=3,assignment_revision=3)
  if change=='receipt':w['receipts']['codex']=sha(h);w['receipt_assignments']['codex']=assignment(t)
  if change=='task-paused':w['task']['status']='paused'
  if change=='task-complete':w['task']['status']='complete'
  if change=='task-missing':w['task']=None
  if change=='launch':w['launch']='l-other'
  if change=='handoff-change':h+='next: changed outside workflow\n'
  if change=='provisional':(c/'state/roster.provisional.json').write_text('{}')
  if change=='implicit-roster':del t['roster']
  if change=='unoriented':w['ready'].pop('codex')
  if change=='blocked':h=h.replace('status: ready','status: blocked');w['delivery']['id']=sha(h);d['identity']['request_sha256']=sha(h)
  save(c,t,w,h);expect('policy-'+change,run(c,d),wanted)
 for change in ['old-receipt','old-assignment-receipt','same-role-reaffirmation']:
  c,t,w,h,d=prepare()
  if change=='old-receipt':w['receipts']['codex']='f'*64;w['receipt_assignments']['codex']=assignment(t)
  if change=='old-assignment-receipt':w['receipts']['codex']=sha(h);w['receipt_assignments']['codex']='f'*64
  if change=='same-role-reaffirmation':t['revision']+=1
  save(c,t,w,h);expect('policy-allows-'+change,run(c,d),'current')
 for route in ['handoff','workflow-continue','workflow-ownership','competition']:
  c,t,w,h,d=prepare(route);(c/'state/active-plan').write_text('task-1\n');expect('active-plan-'+route,run(c,d),'unsupported')
 c,t,w,h,d=prepare();(c/'state/plans').mkdir();os.mkfifo(c/'state/plans/completed.state.tsv');(c/'state/active-plan').write_text('unrelated\n');expect('unrelated-plan-history-never-scanned',run(c,d),'current')
 for phase in ['complete','incomplete','cancelled','saving','failed']:
  c,t,w,h,d=prepare();shutdown=dict(protocol_version=1,project_id='fixture',collab=str(c),launch_id='l-old',request_id='shutdown-1',purpose='shutdown',phase=phase,claude_pane='%1',codex_pane='%2')
  (c/'state/live/shutdown.json').write_text(json.dumps(shutdown));expect('legacy-lifecycle-'+phase,run(c,d),'current' if phase in ['complete','incomplete','cancelled'] else 'waiting')
 for field in ['worker_pid','worker_token','paused']:
  c,t,w,h,d=prepare();shutdown=dict(protocol_version=1,project_id='fixture',collab=str(c),launch_id='l-old',request_id='shutdown-1',purpose='shutdown',phase='complete',claude_pane='%1',codex_pane='%2',**{field:None});(c/'state/live/shutdown.json').write_text(json.dumps(shutdown));expect('terminal-lifecycle-owned-'+field,run(c,d),'waiting')
 for file in ['shutdown.json','exit-preemption.json']:
  c,t,w,h,d=prepare();(c/'state/live'/file).write_text('{broken');expect('damaged-exclusion-'+file,run(c,d),'unavailable')
 c,t,w,h,d=prepare();latch=dict(schema=1,record='exit-preemption',request_id='exit-fixture',origin_digest='a'*64,reason='team-lock-unavailable',owner=dict(request_id='exit-fixture',generation=1,process=dict(pid=101,start='retained')));(c/'state/live/exit-preemption.json').write_text(json.dumps(latch));(c/'state/live/exit-preemption.json').chmod(0o600);expect('exit-intent-blocks-without-age-proof',run(c,d),'waiting')
 for route in ['workflow-ask','workflow-continue','workflow-ownership']:
  c,t,w,h,d=prepare(route);w['revision']+=1;save(c,t,w,h);expect('revision-notice-obsolete-'+route,run(c,d),'obsolete')
 c,t,w,h,d=prepare(who='custom-codex');expect('actual-nondefault-participant',run(c,d,tuple=dict(participant='custom-codex',kind='codex',incarnation=1)),'current')
 c,t,w,h,d=prepare();r=run(c,d,repeat=4);expect('four-fresh-checks-one-budget',r,'current');check('four-checks-each-have-observations',len(r.get('checks',[]))==4 and all(x.get('observations') for x in r['checks']),r)
 check('ordinary-inspection-closes-owned-descriptors',r.get('fd_before')==r.get('fd_after') and not r.get('poisoned'),r)
 check('parent-timer-restored-without-renewal',0<r.get('alarm_remaining',0)<2.9,r)
 relative=subprocess.run(['perl','-e',"require './packaging/input-request.pl'; print 'loaded'"],cwd=ROOT,env=env,text=True,capture_output=True)
 check('direct-relative-module-load',relative.returncode==0 and relative.stdout=='loaded',relative.stderr)
 for kind in ['legacy','transfer','result']:
  c,t,w,h,d=prepare();h=h.replace('handoff_kind: review','handoff_kind: '+kind)
  if kind=='legacy':h=h.split('handoff_kind:')[0];w.pop('delivery');seq=None
  else:
   seq=1;w['delivery']['kind']=kind
   if kind=='result':h+='review_outcome: accepted\n';w['delivery'].update(return_to='codex',implementer='codex',outcome='accepted')
   else:w['delivery'].pop('implementer');w['delivery'].pop('return_to')
   w['delivery']['id']=sha(h)
  d['identity'].update(delivery_kind=kind,sequence=seq,request_sha256=sha(h));save(c,t,w,h)
  expect('managed-or-legacy-positive-'+kind,run(c,d),'current')
 for change,wanted in [('sequence','obsolete'),('owner','obsolete'),('downgrade','obsolete'),('review-owner','unavailable'),('receipt-epoch-aba','obsolete'),('roster-incarnation','obsolete'),('roster-launch','obsolete'),('loose-binding','unavailable'),('grant-old-launch','waiting')]:
  c,t,w,h,d=prepare()
  if change=='sequence':w['sequence']+=1
  if change=='owner':w['delivery']['from']='codex'
  if change=='review-owner':w['delivery']['implementer']='codex'
  if change=='downgrade':h=h.split('handoff_kind:')[0];d['identity'].update(delivery_kind='legacy',sequence=None,request_sha256=sha(h));w['delivery']['id']=sha(h)
  if change=='receipt-epoch-aba':t.update(revision=4,assignment_revision=4)
  if change=='roster-incarnation':t['roster']['seats']['right']['incarnation']=2;t['roster']['next_incarnation']['right']=3;t['roster']['roster_revision']=2
  if change=='roster-launch':t['roster']['launch_id']='l-next';t['roster']['launches'].append('l-next')
  if change=='loose-binding':t['roster'].pop('binding')
  if change=='grant-old-launch':w['task']['launch']='l-old'
  save(c,t,w,h);expect('typed-authority-'+change,run(c,d),wanted)
 def journal(c,t,phase='requested'):
  identity=lambda p:dict(path=str(p),device=p.stat().st_dev,inode=p.stat().st_ino)
  original=dict(schema=1,revision=1,change_id='change-fixture',project_id='fixture',collaboration=identity(c),source_app=identity(ROOT),launch_id='l-fixture',seat='left',original_tuple=t['roster']['seats']['left'],staying_tuple=t['roster']['seats']['right'],target=dict(participant='antigravity',kind='antigravity'),operator_request='fixture change',authority=dict(roster_revision=1,team_revision=2,assignment_revision=2,mode_revision=0,work_mode='dual',active_agent='unassigned',lead='codex',reviewer='claude-code',workflow_revision=5),admission={k:'a'*64 for k in ['team','workflow','handoff','claims','plan','lifecycle','runtime']},phase='requested',attempts=[],current_attempt=None,conflict=None)
  current=copy.deepcopy(original)
  if phase!='requested':current.update(revision=2,phase=phase)
  if phase in ['refused','cancelled']:current['outcome']=dict(reason='fixture terminal',reservation_state='none')
  origin=c/'state/agent-changes/change-fixture/origin.json';origin.parent.mkdir(parents=True);origin.write_text(json.dumps(original));(c/'state/agent-change.json').write_text(json.dumps(current));return origin
 for phase in ['requested','preflighted','refused','cancelled']:
  c,t,w,h,d=prepare();journal(c,t,phase);expect('actual-journal-'+phase,run(c,d),'current' if phase in ['refused','cancelled'] else 'waiting')
 for change in ['missing-origin','changed-origin','symlink-origin','symlink-parent','corrupt-current','duplicate-origin']:
  c,t,w,h,d=prepare();origin=journal(c,t,'refused')
  if change=='missing-origin':origin.unlink()
  if change=='changed-origin':v=json.loads(origin.read_text());v['operator_request']='different immutable request';origin.write_text(json.dumps(v))
  if change=='symlink-origin':origin.rename(c/'old-origin');origin.symlink_to(c/'old-origin')
  if change=='symlink-parent':origin.parent.rename(c/'old-parent');origin.parent.symlink_to(c/'old-parent')
  if change=='corrupt-current':(c/'state/agent-change.json').write_text('{broken')
  if change=='duplicate-origin':origin.write_text(origin.read_text().replace('"revision": 1','"revision": 1, "revision": 1'))
  expect('journal-proof-'+change,run(c,d),'unavailable')
 for mutation in ['replace-handoff','replace-inbox','replace-ledger','inplace','new-lifecycle','replace-directory']:
  c,t,w,h,d=prepare();r=run(c,d,mutation=mutation)
  check('unlocked-writer-detected-'+mutation,status(r)=='unavailable' and r.get('writes')==0 and r.get('poisoned') and r.get('boundary',{}).get('status')=='refused',r)
  check('unlocked-writer-no-descriptor-leak-'+mutation,r.get('fd_before')==r.get('fd_after'),r)
 for between in ['replace-handoff','unrelated-arrival']:
  c,t,w,h,d=prepare();r=run(c,d,queued=True,repeat=2,between=between);checks=r.get('checks',[])
  check('fresh-repeated-observation-'+between,len(checks)==2 and all(x.get('status')=='current' for x in checks),r)
  if len(checks)==2:check('readset-comparison-'+between,(checks[0]['observations']==checks[1]['observations'])==(between=='unrelated-arrival'),r)
 c,t,w,h,d=prepare();expect('inherited-fork-context-refused',run(c,d,fork_context=True),'unavailable')
 c,t,w,h,d=prepare();expect('expired-original-budget-obsolete',run(c,d,expired=True),'obsolete')
 c,t,w,h,d=prepare();r=run(c,d,queue_lock=True,remaining=0.15)
 check('selected-queue-lock-wait-clipped',r.get('boundary',{}).get('status')=='refused' and r['elapsed']<1 and r.get('unchanged') is True and r.get('writes')==0,r)
 check('queue-timeout-closes-handles-restores-cwd',r.get('scope_fd_before')==r.get('scope_fd_after') and r.get('cwd_restored'),r)
 # Delay inside the actual open/read path, in a disposable source copy only.
 slow=home/'slow-source';shutil.copytree(ROOT/'packaging',slow/'packaging');shutil.copytree(ROOT/'bin',slow/'bin')
 f=slow/'packaging/input-request.pl';raw=f.read_text();assert raw.count('# INPUT_REQUEST_READ')==1
 f.write_text(raw.replace('# INPUT_REQUEST_READ',"Time::HiRes::sleep(0.3); # delayed read fixture"))
 for opts in [dict(remaining=0.12),dict(remaining=2.9,outer_alarm=0.1)]:
  c,t,w,h,d=prepare();r=run(c,d,root=slow,**opts)
  check('read-deadline-and-outer-alarm-'+str(opts),r.get('boundary',{}).get('status')=='refused' and r['elapsed']<1 and r.get('unchanged') is True and r.get('writes')==0,r)
  check('read-timeout-closes-handles-restores-cwd-'+str(opts),r.get('scope_fd_before')==r.get('scope_fd_after') and r.get('cwd_restored'),r)
 c,t,w,h,d=prepare();r=run(c,d,root=slow,episode_remaining=.15)
 check('episode-deadline-identifies-observed-component',(r.get('result') or {}).get('reason')=='request-deadline' and (r.get('result') or {}).get('component')=='app/bin/mercury-live',r)
 growth=home/'growing-source';shutil.copytree(ROOT/'packaging',growth/'packaging');shutil.copytree(ROOT/'bin',growth/'bin')
 f=growth/'packaging/input-request.pl';raw=f.read_text();assert raw.count('# INPUT_REQUEST_READ')==1
 f.write_text(raw.replace('# INPUT_REQUEST_READ',"if($key eq 'state/team.json') {open(my $append,'>>:raw',$name) or die $!;print $append ' 'x2097153;close($append)} # fixture growth after stat"))
 c,t,w,h,d=prepare();r=run(c,d,root=growth);observed=r.get('result',{})
 check('growth-during-read-names-size-limit',observed.get('reason')=='request-record-too-large' and observed.get('record')=='state/team.json' and type(observed.get('bytes')) is int and observed['bytes']>2097152 and type(observed.get('limit')) is int and observed['limit']==2097152,r)
 check('growth-refusal-closes-poisons-without-input-write',r.get('scope_fd_before')==r.get('scope_fd_after') and r.get('cwd_restored') and r.get('poisoned') and r.get('writes')==0,r)

print(f'{passed} passed; {failed} failed');sys.exit(bool(failed))
