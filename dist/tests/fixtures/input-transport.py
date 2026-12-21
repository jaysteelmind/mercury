"""Typed transport and finite supervision; no Mercury runtime or real providers."""
import copy, fcntl, hashlib, json, os, signal, subprocess, sys, tempfile, time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve(); passed=failed=0
DRIVER=r'''
use JSON::PP; use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);use POSIX qw(WNOHANG);use Cwd qw(getcwd);
my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});my $out;
if(defined($a->{bytes_hex})){$a->{intent}{values}[0]=pack('H*',$a->{bytes_hex})}
eval {
 require "$ARGV[0]/packaging/input-transport.pl";
 my $before=$j->encode($a);my $op=$a->{op};my %stdin=exists($a->{stdin_bytes})?(stdin_bytes=>$a->{stdin_bytes}):();
 $stdin{output_limit}=$a->{output_limit} if exists($a->{output_limit});
 if($op eq 'compile'){
  $out={option=>MercuryInput::option_name($a->{scope})};
  for(1..2){
   $out->{prepare}=MercuryInput::prepare($a->{scope},$a->{intent});
   $out->{consume}=MercuryInput::consume($a->{scope},$a->{intent},'b'x32);
   $out->{revoke}=MercuryInput::revoke($a->{scope},$a->{intent});
   $out->{retire}=MercuryInput::retire($a->{scope},$a->{intent});
  }
  die 'input changed' unless $before eq $j->encode($a);
 }elsif($op eq 'state'){$out=MercuryInput::parse_state($a->{raw})}
 elsif($op eq 'budget-chain'){
  my $deadline=clock_gettime(CLOCK_MONOTONIC)+.15;
  my @results;
  push @results,MercuryInput::run_client({%stdin,argv=>['/usr/bin/sleep','.08'],locks=>[],deadline=>$deadline}) for 1..2;
  push @results,MercuryInput::run_client({%stdin,argv=>['/usr/bin/touch',$a->{marker}],locks=>[],deadline=>$deadline});
  $out=\@results;
 }
 elsif($op eq 'outcome'){$out=MercuryInput::outcome($a->{intent},$a->{raw})}
 elsif($op eq 'qualification'){$out={qualified=>MercuryInput::qualification($a->{evidence})}}
 elsif($op eq 'alarm-run' || $op eq 'store-run'){
  my @locks;for(@{$a->{locks}//[]}){open(my $h,'+<',$_) or die $!;flock($h,2) or die $!;push @locks,$h}
  my $notice=sub {
   return undef unless -f $a->{notice};open(my $h,'<',$a->{notice}) or die $!;
   return $j->decode(do{local $/;<$h>});
  };
  my $fd_count=sub {my @f=glob('/proc/'.$$.'/fd/*');return scalar @f};
  my $fds=$fd_count->();my ($called,$during,$during_fds)=(0,undef,undef);
  my $handler=sub {
   $called++;my $n=$notice->();$during=$n?waitpid($n->{pid},WNOHANG):undef;
   $during_fds=$fd_count->();die "outer-alarm-test\n" if ($a->{handler}//'throw') eq 'throw';
  };
  my $selected=($a->{handler}//'throw') eq 'ignore'?'IGNORE':($a->{handler}//'throw') eq 'default'?'DEFAULT':$handler;
  local $SIG{ALRM}=$selected;
  my ($result,$error);my $started=clock_gettime(CLOCK_MONOTONIC);my $cwd=getcwd();
  if($op eq 'store-run'){
   require "$ARGV[0]/packaging/input-file-store.pl";
   my @st=stat($a->{collab});my $outer={collab=>$a->{collab},id=>'fixture',identity=>{path=>$a->{collab},device=>0+$st[0],inode=>0+$st[1]}};
   $result=MercuryInputFileStore::with_file('queue-left',$outer,$started+$a->{outer},sub {1},sub {
    my ($s)=@_;return MercuryInputFileStore::at($s->{live},sub {
     MercuryInput::run_client({%stdin,argv=>$a->{argv},locks=>[$s->{lock}],deadline=>$started+$a->{remaining}})
    });
   });
  }else{
   alarm($a->{outer}) if $a->{outer}>0;
   eval {$result=MercuryInput::run_client({%stdin,argv=>$a->{argv},locks=>\@locks,deadline=>$started+$a->{remaining}});1} or $error=$@;
  }
  my $left=alarm(0);my $after_fds=$fd_count->();my $n=$notice->();my $reaped=$n?waitpid($n->{pid},WNOHANG):undef;
  # A failing control must still clean up its own unreaped child. Observe first;
  # never signal an identifier after waitpid has reaped it.
  if(defined($reaped) && $reaped==0){kill 'KILL',-$n->{pid};kill 'KILL',$n->{pid};waitpid($n->{pid},0)}
  $out={result=>$result,error=>$error,called=>$called,during_wait=>$during,after_wait=>$reaped,
   fds_before=>$fds,fds_during=>$during_fds,fds_after=>$after_fds,alarm_left=>$left,
   elapsed=>clock_gettime(CLOCK_MONOTONIC)-$started,cwd_restored=>(getcwd() eq $cwd?1:0),handler_restored=>($SIG{ALRM} eq $selected?1:0)};
 }
 elsif($op eq 'run'){
  my @locks;for(@{$a->{locks}//[]}){open(my $h,'+<',$_) or die $!;flock($h,2) or die $!;push @locks,$h}
  $out=MercuryInput::run_client({%stdin,argv=>$a->{argv},locks=>\@locks,deadline=>clock_gettime(CLOCK_MONOTONIC)+$a->{remaining}});
 }else{die 'unknown fixture op'}
 1;
} or $out={error=>"$@"};print $j->encode($out);
'''
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[-700:],flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-input-transport-') as td:
 h=Path(td);env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
 def command(a,root=ROOT):return ['perl','-e',DRIVER,str(root)]
 def call(op,**kw):
  r=subprocess.run(command(kw),input=json.dumps(dict(op=op,**kw)),env=env,capture_output=True,text=True,timeout=5)
  return json.loads(r.stdout) if r.returncode==0 else dict(error=r.stderr)
 scope=dict(project_id='fixture',launch_id='l-one',seat='right',socket=dict(path=str(h/'private.sock'),device=1,inode=2),server=dict(pid=100,start='start-100'),session='$1',created=123,window='@1',pane='%2',process=dict(pid=101,start='start-101'))
 intent=dict(epoch=0,nonce='a'*32,action='text',values=['literal $() `x` ; " \' #{pane_id} café'])
 r=call('compile',scope=scope,intent=intent)
 check('canonical-repeated-compile-preserves-numeric-types','consume' in r,r)
 def script(request):return request.get('stdin_bytes') or '' if isinstance(request,dict) else ''
 def octal(value):return '"'+''.join('\\%03o'%b for b in value.encode())+'"'
 c=r.get('consume');text=script(c)
 check('payload-only-encoded-stdin',isinstance(c,dict) and c.get('argv')==['source-file','-t','$1:@1.%2','-'] and octal(intent['values'][0]) in text and intent['values'][0] not in text,c)
 check('receipt-before-action',octal('0:admitted:'+'a'*32) in text and text.index(octal('0:admitted:'+'a'*32))<text.index('send-keys'),text)
 check('no-buffer-commands',bool(text) and not any(x in text for x in ['set-buffer','paste-buffer','delete-buffer']),text)
 for op in ['prepare','consume','revoke','retire']:
  req=r.get(op);check('compiler-request-shape-'+op,isinstance(req,dict) and set(req)=={'argv','stdin_bytes'} and isinstance(req['argv'],list),req)
 for payload in ['\\'*65536,'"'*65536,"'"*65536,'é'*32768,'🙂'*16384]:
  biggest=copy.deepcopy(scope);biggest.update(project_id='x'*40,launch_id='l-'+'x'*126,created=10**16,session='$9999999999',window='@9999999999',pane='%9999999999')
  biggest['socket'].update(path='/'+'x'*4095,device=10**16,inode=10**16)
  biggest['server']=dict(pid=2147483647,start='x'*400);biggest['process']=dict(pid=2147483646,start='y'*400)
  out=call('compile',scope=biggest,intent={**intent,'epoch':2147483646,'values':[payload]});compiled=script(out.get('consume'))
  check('full64k-maximum-scope-'+repr(payload[:1]),0<len(compiled.encode('ascii'))<=384*1024 and octal(payload) in compiled,dict(size=len(compiled),error=out.get('error')))
 for change in [('seat','left'),('session','$2'),('launch_id','l-two'),('project_id','other')]:
  s=copy.deepcopy(scope);s[change[0]]=change[1];other=call('compile',scope=s,intent=intent)
  check('slot-isolated-'+change[0],bool(r.get('option')) and r.get('option')!=other.get('option'),other)
 for field,value in [('created','123'),('created',True),('created',-1),('pane','%2;send-keys'),('window','@1,1'),('session','$1}'),('seat','else'),('extra',1)]:
  s=copy.deepcopy(scope);s[field]=value;out=call('compile',scope=s,intent=intent)
  check('strict-scope-'+field+'-'+str(value),'input-transport:' in out.get('error',''),out)
 for name,mut in [('server-pid-string',lambda s:s['server'].__setitem__('pid','100')),('socket-inode-bool',lambda s:s['socket'].__setitem__('inode',True)),('relative-socket',lambda s:s['socket'].__setitem__('path','private.sock')),('duplicate-process',lambda s:s['process'].__setitem__('pid',100))]:
  s=copy.deepcopy(scope);mut(s);out=call('compile',scope=s,intent=intent);check(name,'input-transport:' in out.get('error',''),out)
 for action,values in [('keys',['C-m']),('keys',['C-u']),('keys',['C-e','C-u']),('escape',[])]:
  i={**intent,'action':action,'values':values};out=call('compile',scope=scope,intent=i);check('finite-key-'+str(values),'consume' in out,out)
 for action,values in [('keys',['C-c']),('keys',['-X','cancel']),('keys',['C-e','C-m']),('escape',['Escape']),('text',['a\nb']),('text',['a\rb']),('text',['a\0b']),('text',['']),('text',['é'*40000]),('shell',['true'])]:
  out=call('compile',scope=scope,intent={**intent,'action':action,'values':values});check('refuse-action-'+action+'-'+str(values)[:30],'input-transport:' in out.get('error',''),out)
 # PTY input must not smuggle keys through a text intent. Check the full C0/DEL/
 # C1 ranges as Unicode characters, not a blacklist of UTF-8 byte values.
 for codepoint in [*range(0x20),0x7f,*range(0x80,0xa0)]:
  i={**intent,'values':['before'+chr(codepoint)+'after']};out=call('compile',scope=scope,intent=i)
  check('refuse-text-control-U+'+format(codepoint,'04X'),'invalid-literal-text' in out.get('error',''),out)
 for text in ['\x1b[201~','\x1b[200~','\x9b201~']:
  out=call('compile',scope=scope,intent={**intent,'values':[text]})
  check('refuse-paste-control-sequence-'+repr(text),'invalid-literal-text' in out.get('error',''),out)
 for raw in [b'x\x03y',b'\x1b[201~',b'\x7f',b'\xc2\x85',b'\xc2\x9b']:
  out=call('compile',scope=scope,intent=intent,bytes_hex=raw.hex())
  check('refuse-utf8-byte-control-'+raw.hex(),'invalid-literal-text' in out.get('error',''),out)
 for raw in [b'\xff',b'\xe9',b'\xc0\x80',b'\xed\xa0\x80',b'\xf4\x90\x80\x80']:
  out=call('compile',scope=scope,intent=intent,bytes_hex=raw.hex())
  check('refuse-malformed-utf8-'+raw.hex(),'invalid-literal-encoding' in out.get('error',''),out)
 for text in ['café — €','中文','𝄞']:
  for raw in [False,True]:
   out=call('compile',scope=scope,intent={**intent,'values':[text]},**({'bytes_hex':text.encode().hex()} if raw else {}))
   check('printable-unicode-preserved-'+text+'-'+str(raw),'consume' in out,out)
 for field,value in [('epoch','0'),('epoch',True),('epoch',-1),('epoch',2147483647),('nonce','z'*32),('nonce','a'*31),('extra',1)]:
  out=call('compile',scope=scope,intent={**intent,field:value});check('strict-intent-'+field+'-'+str(value),'input-transport:' in out.get('error',''),out)
 for raw in ['0:idle:-','0:prepared:'+'a'*32,'1:revoked-none:'+'a'*32,'2147483647:idle:-']:
  out=call('state',raw=raw);check('canonical-state-'+raw[:24],'error' not in out,out)
 for raw in ['', '00:idle:-','-1:idle:-','1:idle:'+'a'*32,'1:completed:-','1:idle:-\n','2147483648:idle:-','1:other:'+'a'*32]:
  out=call('state',raw=raw);check('refuse-state-'+raw[:24],'input-transport:' in out.get('error',''),out)
 for raw,want in [('1:revoked-none:'+'a'*32,'no-effect'),('1:revoked-completed:'+'a'*32,'completed'),('1:revoked-admitted:'+'a'*32,'unknown'),('0:completed:'+'a'*32,'unknown'),('1:revoked-none:'+'b'*32,'unknown'),('2:revoked-none:'+'a'*32,'unknown'),('garbled','unknown'),('', 'unknown')]:
  out=call('outcome',intent=intent,raw=raw);check('honest-outcome-'+raw[:25],out.get('status')==want,out)
 evidence=dict(version='3.5a',hooks=['after-paste-buffer\nafter-set-option\n','pane-mode-changed\n','','',''],shadows=['','','',''])
 out=call('qualification',evidence=evidence);check('qualified-empty-hooks',out.get('qualified')==1,out)
 for version in ['3.4','3.5','3.5b','next-3.5a','3.5a\n']:
  out=call('qualification',evidence={**evidence,'version':version});check('unqualified-version-'+version,'unqualified-tmux-version' in out.get('error',''),out)
 for scope_index in range(5):
  e=copy.deepcopy(evidence);e['hooks'][scope_index]='after-paste-buffer[0] wait-for hold\n';out=call('qualification',evidence=e);check('hook-refuses-scope-'+str(scope_index),'input-hook-unqualified' in out.get('error',''),out)
 for shadow_index in range(4):
  e=copy.deepcopy(evidence);e['shadows'][shadow_index]='0:idle:-\n';out=call('qualification',evidence=e);check('shadow-refuses-'+str(shadow_index),'input-slot-shadowed' in out.get('error',''),out)
 for e in [{**evidence,'hooks':['','','']},{**evidence,'hooks':['garbled output??\n','','','']},{**evidence,'shadows':['',None,'']}]:
  out=call('qualification',evidence=e);check('malformed-qualification','input-transport:' in out.get('error',''),out)
 # Read-only helpers can fail after other work: every issued failure is uncertain.
 out=call('run',argv=['/usr/bin/printf','hello'],remaining=.5);check('finite-success',out.get('status')=='ok' and out.get('output')=='hello',out)
 for size,options in [(65536,{}),(65537,{}),(65536,dict(output_limit=65536)),(2097152,dict(output_limit=2097152)),(2097153,dict(output_limit=2097152))]:
  out=call('run',argv=['/usr/bin/python3','-c','import sys;sys.stdout.write("x"*int(sys.argv[1]))',str(size)],remaining=.8,**options)
  allowed=size<=options.get('output_limit',65536)
  check('finite-output-bound-'+str(size)+'-'+str(options),out.get('status')==('ok' if allowed else 'uncertain') and (out.get('output')=='x'*size if allowed else out.get('reason')=='input-output-limit'),dict(status=out.get('status'),reason=out.get('reason'),error=out.get('error'),bytes=len(out.get('output',''))))
 for bad in [0,65535,65537,2097153,'2097152',True,None,{},[]]:
  marker=h/'invalid-output-limit';marker.unlink(missing_ok=True)
  out=call('run',argv=['/usr/bin/touch',str(marker)],remaining=.8,output_limit=bad)
  check('invalid-output-limit-before-spawn-'+repr(bad),'invalid-client-request' in out.get('error','') and not marker.exists(),out)
 out=call('run',argv=['/usr/bin/true'],remaining=.8,output_limit=2097152,stdin_bytes='')
 check('large-output-and-stdin-shape-refused','invalid-client-request' in out.get('error',''),out)
 marker=h/'should-not-start';out=call('run',argv=['/usr/bin/touch',str(marker)],remaining=-.01);check('expired-never-spawns',out.get('status')=='not-issued' and not marker.exists(),out)
 began=time.monotonic();out=call('budget-chain',marker=str(marker));elapsed=time.monotonic()-began
 check('nested-clients-share-original-deadline',isinstance(out,list) and [x.get('status') for x in out]==['ok','uncertain','not-issued'] and not marker.exists() and elapsed<.5,out)
 out=call('run',argv=['/usr/bin/false'],remaining=.5);check('issued-error-is-uncertain',out.get('status')=='uncertain',out)
 out=call('run',argv=['/missing/mercury-fixture'],remaining=.5);check('exec-error-is-uncertain',out.get('status')=='uncertain',out)
 out=call('run',argv=['/usr/bin/python3','-c','print("x"*70000)'],remaining=.5);check('output-cap-is-uncertain',out.get('status')=='uncertain' and len(out.get('output',''))<=65536,out)
 # Concurrent draining must prevent a full child stdout pipe from blocking upload.
 for payload in ['', 'x'*8192, 'x'*(384*1024)]:
  argv=['/usr/bin/python3','-c','import hashlib,sys; d=sys.stdin.buffer.read(); print(hashlib.sha256(d).hexdigest())']
  out=call('run',argv=argv,stdin_bytes=payload,remaining=.8)
  check('finite-stdin-eof-'+str(len(payload)),out.get('status')=='ok' and out.get('output','').strip()==hashlib.sha256(payload.encode()).hexdigest(),out)
 payload='y'*(384*1024)
 argv=['/usr/bin/python3','-c','import hashlib,os,sys; os.write(1,b"z"*60000); d=sys.stdin.buffer.read(); print(hashlib.sha256(d).hexdigest())']
 out=call('run',argv=argv,stdin_bytes=payload,remaining=.8)
 check('stdin-and-output-backpressure-drain-together',out.get('status')=='ok' and out.get('output')=='z'*60000+hashlib.sha256(payload.encode()).hexdigest()+'\n',dict(status=out.get('status'),size=len(out.get('output',''))))
 for bad in [123,True,[],{},'x'*(384*1024+1),'က']:
  marker.unlink(missing_ok=True);out=call('run',argv=['/usr/bin/touch',str(marker)],stdin_bytes=bad,remaining=.8)
  check('invalid-stdin-never-spawns-'+str(type(bad))+'-'+str(len(bad) if isinstance(bad,str) else ''),'invalid-client-stdin' in out.get('error','') and not marker.exists(),out)
 out=call('run',argv=['/usr/bin/true'],stdin_bytes='x'*(384*1024),remaining=.8)
 check('early-success-with-incomplete-upload-is-uncertain',out.get('status')=='uncertain',out)
 out=call('run',argv=['/usr/bin/python3','-c','import os,time;os.close(0);time.sleep(.1)'],stdin_bytes='x'*(384*1024),remaining=.8)
 check('closed-stdin-is-uncertain-without-sigpipe',out.get('status')=='uncertain',out)
 out=call('run',argv=['/usr/bin/sleep','2'],stdin_bytes='x'*(384*1024),remaining=.06)
 check('blocked-stdin-shares-original-deadline',out.get('status')=='uncertain',out)
 marker.unlink(missing_ok=True);out=call('run',argv=['/usr/bin/touch',str(marker)],stdin_bytes='x',remaining=-.01)
 check('expired-upload-never-spawns',out.get('status')=='not-issued' and not marker.exists(),out)
 locks=[h/'team.lock',h/'lifecycle.lock'];[p.touch(mode=0o600) for p in locks]
 helper=h/'client.py';helper.write_text('''import fcntl,json,os,sys,time
from pathlib import Path
h=Path(sys.argv[1]); held=[]
for name in ['team.lock','lifecycle.lock']:
 with (h/name).open('r+') as f:
  try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);held.append(False)
  except BlockingIOError:held.append(True)
(h/'started').write_text(json.dumps(dict(pid=os.getpid(),held=held)))
time.sleep(30)
''')
 start=time.monotonic();out=call('run',argv=['/usr/bin/python3',str(helper),td],locks=list(map(str,locks)),remaining=.2);elapsed=time.monotonic()-start
 held=json.loads((h/'started').read_text()) if (h/'started').exists() else {}
 check('aggregate-short-deadline-and-multiple-locks',out.get('status')=='uncertain' and .15<elapsed<.8 and held.get('held')==[True,True],(out,elapsed,held))
 free=[]
 for p in locks:
  with p.open('r+') as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free.append(True)
   except BlockingIOError:free.append(False)
 check('timeout-releases-all-locks',free==[True,True],free)
 # TERM and uncatchable parent death must not pin either inherited lock.
 for sig in [signal.SIGTERM,signal.SIGKILL]:
  (h/'started').unlink(missing_ok=True)
  a=dict(op='run',stdin_bytes='x'*(384*1024),argv=['/usr/bin/python3',str(helper),td],locks=list(map(str,locks)),remaining=.4)
  p=subprocess.Popen(command(a),env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);p.stdin.write(json.dumps(a));p.stdin.close();p.stdin=None
  end=time.monotonic()+2
  while not (h/'started').exists() and p.poll() is None and time.monotonic()<end:time.sleep(.005)
  started=(h/'started').exists()
  if p.poll() is None:p.send_signal(sig)
  out,err=p.communicate(timeout=2);time.sleep(.45)
  free=[]
  for lock in locks:
   with lock.open('r+') as f:
    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free.append(True)
    except BlockingIOError:free.append(False)
  check('parent-signal-cleans-client-'+str(sig),started and free==[True,True],(out,err,free))
 # A child stopped before setsid still needs direct-PID cleanup. The copied
 # source widens this fork window; no testing branch exists in product code.
 isolated=h/'before-setsid';(isolated/'packaging').mkdir(parents=True)
 code=(ROOT/'packaging/input-transport.pl').read_text();anchor='        setsid()>=0 or POSIX::_exit(127);'
 assert code.count(anchor)==1
 marker=h/'child-before-setsid'
 code=code.replace(anchor,'        open(my $notice,">'+str(marker)+'") or POSIX::_exit(126);print $notice $$;close $notice;sleep 30;\n'+anchor)
 (isolated/'packaging/input-transport.pl').write_text(code)
 a=dict(op='run',argv=['/usr/bin/touch',str(h/'late-exec')],locks=list(map(str,locks)),remaining=.5)
 p=subprocess.Popen(command(a,isolated),env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);p.stdin.write(json.dumps(a));p.stdin.close();p.stdin=None
 end=time.monotonic()+2
 while not marker.exists() and p.poll() is None and time.monotonic()<end:time.sleep(.005)
 started=marker.exists()
 if p.poll() is None:p.terminate()
 out,err=p.communicate(timeout=2)
 child=int(marker.read_text()) if started else None
 alive=bool(child and Path('/proc',str(child)).exists())
 check('termination-before-setsid-cleans-direct-child',started and not alive and not (h/'late-exec').exists(),(out,err,child,alive))
 # Force successful short writes on real pipes; offsets must reconstruct bytes.
 short_root=h/'short-writes';(short_root/'packaging').mkdir(parents=True)
 code=(ROOT/'packaging/input-transport.pl').read_text();needle='$length-$offset>8192?8192:$length-$offset'
 assert code.count(needle)==1
 (short_root/'packaging/input-transport.pl').write_text(code.replace(needle,'$length-$offset>17?17:$length-$offset'))
 payload='short-write-control-'*20
 a=dict(op='run',argv=['/usr/bin/python3','-c','import hashlib,sys;print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())'],stdin_bytes=payload,remaining=.8)
 r=subprocess.run(command(a,short_root),input=json.dumps(a),env=env,capture_output=True,text=True,timeout=3);out=json.loads(r.stdout) if r.returncode==0 else dict(error=r.stderr)
 check('short-write-offsets-preserve-every-byte',out.get('status')=='ok' and out.get('output','').strip()==hashlib.sha256(payload.encode()).hexdigest(),out)
 out=call('run',argv=['/usr/bin/python3','-c','import sys,time; data=b""\nwhile True:\n b=sys.stdin.buffer.read(100)\n if not b:break\n data+=b;time.sleep(.001)\nprint(len(data))'],stdin_bytes='s'*2000,remaining=.8)
 check('slow-stdin-reader-receives-complete-eof',out.get('status')=='ok' and out.get('output')=='2000\n',out)
 # An enclosing storage/observation alarm may throw. It must run only after
 # the supervisor has closed its pipe and reaped its owned client.
 notice=h/'alarm-started';alarm_helper=h/'alarm-client.py'
 alarm_helper.write_text('import json,os,signal,sys,time\nfrom pathlib import Path\nPath(sys.argv[1]).write_text(json.dumps(dict(pid=os.getpid())))\nif sys.argv[2]=="signal":os.kill(os.getppid(),signal.SIGALRM)\ntime.sleep(10)\n')
 alarm_argv=['/usr/bin/python3',str(alarm_helper),str(notice),'timer']
 for handler in ['throw','count','ignore']:
  notice.unlink(missing_ok=True)
  out=call('alarm-run',stdin_bytes='x'*(384*1024),argv=alarm_argv,notice=str(notice),locks=list(map(str,locks)),outer=.15,remaining=.8,handler=handler)
  check('outer-alarm-cleans-before-handler-'+handler,out.get('after_wait')==-1 and out.get('elapsed',10)<.45 and out.get('fds_before')==out.get('fds_after') and out.get('handler_restored')==1,out)
  if handler!='ignore':check('outer-alarm-delivered-once-after-reap-'+handler,out.get('called')==1 and out.get('during_wait')==-1 and out.get('fds_before')==out.get('fds_during'),out)
  if handler=='throw':check('outer-alarm-exception-preserved','outer-alarm-test' in (out.get('error') or ''),out)
  else:check('outer-alarm-issued-result-stays-uncertain-'+handler,(out.get('result') or {}).get('status')=='uncertain',out)
 # External ALRM with no armed timer must also defer the original handler.
 notice.unlink(missing_ok=True)
 out=call('alarm-run',argv=alarm_argv,notice=str(notice),locks=list(map(str,locks)),output_limit=2097152,outer=.15,remaining=.8,handler='throw')
 check('large-helper-output-budget-preserves-early-alarm',out.get('called')==1 and out.get('during_wait')==-1 and out.get('after_wait')==-1 and out.get('fds_before')==out.get('fds_after') and out.get('elapsed',10)<.45,out)
 notice.unlink(missing_ok=True)
 flood=['/usr/bin/python3','-c','import json,os,sys,time;open(sys.argv[1],"w").write(json.dumps(dict(pid=os.getpid())));os.write(1,b"x"*2097153);time.sleep(10)',str(notice)]
 out=call('alarm-run',argv=flood,notice=str(notice),locks=list(map(str,locks)),output_limit=2097152,outer=.7,remaining=.8,handler='count')
 check('large-output-overflow-reaps-before-return',(out.get('result') or {}).get('reason')=='input-output-limit' and out.get('after_wait')==-1 and out.get('fds_before')==out.get('fds_after') and out.get('called')==0,out)
 notice.unlink(missing_ok=True)
 out=call('alarm-run',argv=alarm_argv[:-1]+['signal'],notice=str(notice),locks=list(map(str,locks)),outer=0,remaining=.8,handler='throw')
 check('external-alarm-cleanup-precedes-throw',out.get('called')==1 and out.get('during_wait')==-1 and out.get('after_wait')==-1 and out.get('alarm_left')==0,out)
 for argv,remaining,label in [(['/usr/bin/printf','ok'],.3,'success'),(alarm_argv,.08,'own-deadline')]:
  notice.unlink(missing_ok=True)
  out=call('alarm-run',argv=argv,notice=str(notice),locks=list(map(str,locks)),outer=.7,remaining=remaining,handler='count')
  check('future-alarm-retains-original-expiry-'+label,out.get('called')==0 and out.get('handler_restored')==1 and .3<out.get('alarm_left',0)<.7 and abs(out.get('alarm_left',0)+out.get('elapsed',0)-.7)<.05,out)
 # Default signal disposition may terminate the owner only after child cleanup.
 notice.unlink(missing_ok=True)
 a=dict(op='alarm-run',stdin_bytes='x'*(384*1024),argv=alarm_argv,notice=str(notice),locks=list(map(str,locks)),outer=.15,remaining=.8,handler='default')
 began=time.monotonic();r=subprocess.run(command(a),input=json.dumps(a),env=env,capture_output=True,text=True,timeout=3);elapsed=time.monotonic()-began
 child=json.loads(notice.read_text())['pid'] if notice.exists() else None
 free=[]
 for lock in locks:
  with lock.open('r+') as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free.append(True)
   except BlockingIOError:free.append(False)
 check('default-alarm-terminates-after-child-cleanup',r.returncode==-signal.SIGALRM and elapsed<.45 and child and not Path('/proc',str(child)).exists() and all(free),(r.returncode,child,free,elapsed))
 # An unexpected parent exception after fork has the same cleanup obligation.
 notice.unlink(missing_ok=True)
 parent_anchor='    my $select=IO::Select->new($read);'
 code=(ROOT/'packaging/input-transport.pl').read_text();assert code.count(parent_anchor)==1
 injected='    open(my $notice,">'+str(notice)+'") or die $!;print $notice "{\\"pid\\":".$pid."}";close $notice;die "parent-client-test\\n";\n'
 (isolated/'packaging/input-transport.pl').write_text(code.replace(parent_anchor,injected+parent_anchor))
 a=dict(op='alarm-run',argv=['/usr/bin/sleep','10'],notice=str(notice),locks=list(map(str,locks)),outer=.7,remaining=.8,handler='count')
 r=subprocess.run(command(a,isolated),input=json.dumps(a),env=env,capture_output=True,text=True,timeout=3);out=json.loads(r.stdout) if r.returncode==0 else dict(error=r.stderr)
 check('parent-exception-cleans-child-and-preserves-future-alarm','parent-client-test' in (out.get('error') or '') and out.get('after_wait')==-1 and out.get('fds_before')==out.get('fds_after') and out.get('called')==0 and out.get('handler_restored')==1 and .3<out.get('alarm_left',0)<.7 and abs(out.get('alarm_left',0)+out.get('elapsed',0)-.7)<.05,out)
 # Widen the same pre-setsid window used above, with a throwing outer alarm.
 marker.unlink(missing_ok=True);notice.unlink(missing_ok=True)
 pre_code=(ROOT/'packaging/input-transport.pl').read_text().replace(anchor,'        open(my $notice,">'+str(notice)+'") or POSIX::_exit(126);print $notice "{\\"pid\\":".$$ ."}";close $notice;sleep 30;\n'+anchor)
 (isolated/'packaging/input-transport.pl').write_text(pre_code)
 a=dict(op='alarm-run',argv=['/usr/bin/touch',str(h/'late-alarm-exec')],notice=str(notice),locks=list(map(str,locks)),outer=.15,remaining=.8,handler='throw')
 r=subprocess.run(command(a,isolated),input=json.dumps(a),env=env,capture_output=True,text=True,timeout=3);out=json.loads(r.stdout) if r.returncode==0 else dict(error=r.stderr)
 check('outer-alarm-before-setsid-cleans-direct-child',out.get('during_wait')==-1 and out.get('after_wait')==-1 and not (h/'late-alarm-exec').exists(),out)
 # Compose with the real file-store timer and its persistent queue lock.
 collab=h/'alarm-collab'/'fixture';(collab/'state/live').mkdir(parents=True,mode=0o700)
 (collab/'state/team.lock').touch(mode=0o600)
 notice.unlink(missing_ok=True)
 out=call('store-run',stdin_bytes='x'*(384*1024),argv=alarm_argv,notice=str(notice),collab=str(collab),outer=.15,remaining=.8)
 lock=collab/'state/live/input-queue-left.lock';free=False
 if lock.exists():
  with lock.open('r+') as f:
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free=True
   except BlockingIOError:pass
 check('real-storage-alarm-cleans-client-before-unwind',(out.get('result') or {}).get('status')=='refused' and 'storage-deadline' in (out.get('result') or {}).get('reason','') and out.get('after_wait')==-1 and free and out.get('fds_before')==out.get('fds_after') and out.get('cwd_restored')==1,out)
print(f'{passed} passed, {failed} failed');raise SystemExit(bool(failed))
