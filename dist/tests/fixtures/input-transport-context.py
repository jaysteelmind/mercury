"""Actual compiler mode guards and byte carrier on private native tmux only."""
from pathlib import Path
import json,os,shlex,subprocess,tempfile,time,sys,secrets
ROOT=Path(sys.argv[1]).resolve()
DRIVER=r'''use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC);my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});require "$ARGV[0]/packaging/input-transport.pl";
my $op=$a->{op};my $out;
if($a->{omit}){no warnings 'redefine';*MercuryInput::eligible=sub {MercuryInput::runtime_guard($_[0])}}
if($op eq 'option'){$out=MercuryInput::option_name($a->{scope})}
elsif($op eq 'run'){$out=MercuryInput::run_client({argv=>['/usr/bin/tmux','-N','-S',$a->{socket},@{$a->{request}{argv}}],stdin_bytes=>$a->{request}{stdin_bytes},locks=>[],deadline=>clock_gettime(CLOCK_MONOTONIC)+.9})}
elsif($op eq 'consume'){$out=MercuryInput::consume($a->{scope},$a->{intent},'b'x32)}
else{no strict 'refs';$out=&{"MercuryInput::$op"}($a->{scope},$a->{intent})}print $j->encode($out);'''
rows=[]
def check(name,ok,detail=None):
 rows.append(dict(case=name,passed=bool(ok),detail=detail));print(('PASS ' if ok else 'FAIL ')+name,flush=True)
def q(value):return '"'+''.join('\\%03o'%b for b in value.encode('utf-8'))+'"'
def eq(k,v):return '#{==:#{'+k+'},'+v+'}'
def both(*terms):
 value=terms[-1]
 for term in reversed(terms[:-1]):value='#{&&:'+term+','+value+'}'
 return value
with tempfile.TemporaryDirectory(prefix='mercury-mode-keyboard-') as td:
 h=Path(td);sock=h/'s';env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,TERM='xterm-256color',LANG='C.UTF-8',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'));children=[]
 receiver=h/'receiver.py';receiver.write_text('''import json,os,select,sys,tty
from pathlib import Path
h=Path(sys.argv[1]);tty.setraw(0);os.write(1,b'history line\\r\\n'*100);(h/'ready').touch();last=None
while True:
 if (h/'control').exists():
  request=json.loads((h/'control').read_text())
  if request['id']!=last:
   os.write(1,bytes.fromhex(request['hex']));last=request['id'];(h/'ack').write_text(str(last))
 if select.select([0],[],[],.01)[0]:
  data=os.read(0,8192)
  if not data:break
  with (h/'received').open('ab') as f:f.write(data)
''')
 def tm(*args,script=None):return subprocess.run(['/usr/bin/tmux','-N','-S',str(sock),*args],input=script,env=env,capture_output=True,text=True,timeout=3)
 def product(op,**kw):
  r=subprocess.run(['perl','-e',DRIVER,str(ROOT)],input=json.dumps(dict(op=op,**kw)),env=env,text=True,capture_output=True,timeout=3)
  assert r.returncode==0,r.stderr
  return json.loads(r.stdout)
 def wait(pred):
  end=time.monotonic()+2
  while not pred() and time.monotonic()<end:time.sleep(.005)
  return pred()
 def data():return (h/'received').read_bytes() if (h/'received').exists() else b''
 r=subprocess.run(['/usr/bin/tmux','-f','/dev/null','-S',str(sock),'new-session','-d','-s','owner','-P','-F','#{pane_id}',shlex.join(['/usr/bin/python3','-u',str(receiver),td])],env=env,text=True,capture_output=True,timeout=3);assert r.returncode==0,r.stderr
 pane=r.stdout.strip();assert wait((h/'ready').exists)
 sid,wid=tm('display-message','-p','-t',pane,'#{session_id}|#{window_id}').stdout.strip().split('|');target=sid+':'+wid+'.'+pane 
 pid,process,created=tm('display-message','-p','-t',target,'#{pid}|#{pane_pid}|#{session_created}').stdout.strip().split('|')
 start=lambda p:Path('/proc',str(p),'stat').read_text().rsplit(')',1)[1].split()[19]
 scope=dict(project_id='fixture',launch_id='l-private',seat='right',socket=dict(path=str(sock),device=sock.stat().st_dev,inode=sock.stat().st_ino),server=dict(pid=int(pid),start=start(pid)),session=sid,created=int(created),window=wid,pane=pane,process=dict(pid=int(process),start=start(process)))
 state=product('option',scope=scope)
 nonce='a'*32
 def intent(payload='qhello',action='text',values=None):return dict(epoch=0,nonce=nonce,action=action,values=values if values is not None else [payload])
 def compile_op(op,i=None,omit=False):return product(op,scope=scope,intent=i or intent(),omit=omit)
 def dispatch(req):
  assert isinstance(req,dict) and set(req)=={'argv','stdin_bytes'},req
  return product('run',socket=str(sock),request=req)

 def mode():
  raw=tm('display-message','-p','-t',target,'#{pane_in_mode}|#{pane_mode}').stdout.strip().split('|')
  return dict(in_mode=int(raw[0]),mode=raw[1])
 def sample():
  value=mode();return dict(status='unavailable',reason='input-pane-in-mode',observation=value) if value['in_mode']!=0 or value['mode'] else dict(status='sampled',observation=value)
 def clear_mode():
  assert tm('copy-mode','-q','-t',target).returncode==0
  assert mode()==dict(in_mode=0,mode='')
 def slot():return tm('show-options','-qv','-t',sid,state).stdout.strip()
 def put(value):assert tm('set-option','-t',sid,state,value).returncode==0
 def prepare(i=None):return dispatch(compile_op('prepare',i))
 def consume(payload,no_mode_guard=False,i=None):return dispatch(compile_op('consume',i or intent(payload),no_mode_guard))
 def recover(old):
  r=dispatch(compile_op('revoke'));assert r['status']=='ok',r
  assert slot()=='1:revoked-none:'+nonce
  r=dispatch(compile_op('retire'));assert r['status']=='ok',r
  return slot()=='1:idle:-'
 def enter(command):
  r=tm(command[0],'-t',target,*command[1:]);assert r.returncode==0,r.stderr
  assert wait(lambda:mode()['in_mode']!=0),command
  return mode()
 revision=0
 def application(sequence):
  global revision
  revision+=1;temp=h/'control.stage';temp.write_text(json.dumps(dict(id=revision,hex=sequence.hex())));temp.replace(h/'control')
  assert wait(lambda:(h/'ack').exists() and (h/'ack').read_text()==str(revision))
  time.sleep(.03)
 try:
  for _ in range(2):children.append(subprocess.Popen(['/usr/bin/tmux','-C','-N','-S',str(sock),'attach-session','-f','ignore-size','-t',sid],env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL))
  assert wait(lambda:len(tm('list-clients','-F','#{client_name}').stdout.splitlines())==2)
  tm('new-session','-d','-s','other','exec /usr/bin/sleep 60');tm('set-buffer','-b','one','ONE');tm('set-buffer','-b','two','TWO')
  clear_mode();put('0:prepared:'+nonce);enter(['copy-mode']);before=data();r=consume('qhello',no_mode_guard=True);time.sleep(.03)
  check('unguarded-literal-carrier-regression',r['status']=='ok' and slot()=='0:completed:'+nonce and (data()[len(before):]!=b'qhello' or mode()['in_mode']==0),dict(received=data()[len(before):].hex(),mode=mode(),ticket=slot()))
  clear_mode();enter(['copy-mode']);before=data();tm('set-buffer','-b','old-carrier','PASTE-CONTROL');tm('paste-buffer','-b','old-carrier','-t',target);assert wait(lambda:len(data())>=len(before)+13)
  check('paste-control-bypasses-copy-mode',data()[len(before):]==b'PASTE-CONTROL' and mode()['in_mode']==1,mode())
  modes=[('copy',['copy-mode'],'copy-mode'),('scroll',['copy-mode','-u'],'copy-mode'),('clock',['clock-mode'],'clock-mode'),('tree',['choose-tree'],'tree-mode'),('buffer',['choose-buffer'],'buffer-mode'),('client',['choose-client'],'client-mode'),('view',['run-shell','printf "VIEW\\n"'],'view-mode')]
  for label,command,expected in modes:
   for stage in ['before-qualification','before-prepare','before-consume']:
    clear_mode();put('0:idle:-');assert sample()['status']=='sampled'
    if stage=='before-consume':assert prepare()['status']=='ok' and slot()=='0:prepared:'+nonce
    observed=enter(command);before=data();initial=slot();mode_before=mode()
    sampled=sample();pr=prepare() if stage!='before-consume' else None
    r=consume('qhello');time.sleep(.01)
    check('mode-guard-'+label+'-'+stage,observed['mode']==expected and sampled['reason']=='input-pane-in-mode' and (pr is None or pr['status']=='ok') and r['status']=='ok' and data()==before and mode()==mode_before and slot()==initial,dict(mode=mode(),ticket=slot(),received=len(data())-len(before)))
    recovered=recover(initial)
    check('mode-recovery-'+label+'-'+stage,recovered and mode()==mode_before and data()==before,dict(mode=mode(),ticket=slot()))
  for action,values in [('keys',['C-m']),('keys',['C-u']),('keys',['C-e','C-u']),('escape',[])]:
   for stage in ['prepare','consume']:
    clear_mode();put('0:idle:-');i=intent(action=action,values=values)
    if stage=='consume':assert prepare(i)['status']=='ok'
    enter(['copy-mode']);before=data();old=slot();old_mode=mode()
    r=prepare(i) if stage=='prepare' else consume('',i=i)
    check('fixed-key-mode-'+action+'-'+str(values)+'-'+stage,r['status']=='ok' and data()==before and slot()==old and mode()==old_mode,r)
    assert recover(old)
  clear_mode();check('operator-mode-exit-restores-sample',sample()['status']=='sampled')
  # Activation is verified separately from printable-byte equality.
  payloads=['qhello','literal $HOME $(x) `x` ; " \' #{pane_id}','café — 中文 🙂','\\'*4096,'é'*32768,'\\'*65536,'"'*65536,"'"*65536,'x'*65536,'🙂'*16384]
  for fmt in ['xterm','csi-u']:
   assert tm('set-option','-s','extended-keys','on').returncode==0
   assert tm('set-option','-s','extended-keys-format',fmt).returncode==0
   for bracket in [False,True]:
    application(b'\x1b[>4;2m'+(b'\x1b[?2004h' if bracket else b'\x1b[?2004l'))
    # Use an explicit uppercase A: send-keys preserves the supplied base character.
    before=data();tm('send-keys','-t',target,'C-S-A');assert wait(lambda:len(data())>len(before));modified=data()[len(before):]
    wanted=b'\x1b[27;6;65~' if fmt=='xterm' else b'\x1b[65;6u'
    key_mode=tm('display-message','-p','-t',target,'#{pane_key_mode}').stdout.strip()
    check('extended-keys-activation-'+fmt+'-'+str(bracket),key_mode=='Ext 2' and modified==wanted,dict(mode=key_mode,received=modified.hex(),wanted=wanted.hex()))
    before=data();tm('set-buffer','-b','paste-mode','BRACKET');tm('paste-buffer','-p','-b','paste-mode','-t',target);assert wait(lambda:len(data())>len(before))
    wanted=b'\x1b[200~BRACKET\x1b[201~' if bracket else b'BRACKET'
    check('bracketed-paste-activation-'+fmt+'-'+str(bracket),data()[len(before):]==wanted,dict(received=data()[len(before):].hex(),wanted=wanted.hex()))
    for index,payload in enumerate(payloads):
     put('0:idle:-');assert prepare()['status']=='ok' and slot()=='0:prepared:'+nonce;before=data();r=consume(payload);assert wait(lambda:len(data())>=len(before)+len(payload.encode()))
     check('literal-bytes-'+fmt+'-'+str(bracket)+'-'+str(index),r['status']=='ok' and data()[len(before):]==payload.encode() and slot()=='0:completed:'+nonce,dict(received=len(data())-len(before),expected=len(payload.encode()),ticket=slot()))
  # Actual compiled scripts retain context if a viewer appears after a clean sample.
  application(b'\x1b[>4;0m\x1b[?2004l')
  for stage in ['before-prepare','before-consume']:
   clear_mode();put('0:idle:-')
   if stage=='before-consume':assert prepare()['status']=='ok'
   initial=slot();before=data()
   r=tm('new-session','-d','-t',sid,'-s','viewer','-P','-F','#{session_id}');assert r.returncode==0,r.stderr
   viewer=r.stdout.strip()
   try:
    for hook in ['after-set-buffer','after-send-keys','after-display-message']:
     assert tm('set-hook','-t',viewer,hook,'set-option -g @viewer-hook fired').returncode==0
    tm('set-option','-g','@viewer-hook','untouched')
    pr=prepare() if stage=='before-prepare' else None
    r=consume('GROUPED');time.sleep(.02)
    check('actual-grouped-'+stage,r['status']=='ok' and slot()==initial and data()==before and (pr is None or pr['status']=='ok'),r)
    check('viewer-hooks-never-entered-'+stage,tm('show-options','-qv','-g','@viewer-hook').stdout=='untouched\n')
    assert recover(initial)
    check('grouped-ticket-recovery-'+stage,slot()=='1:idle:-' and data()==before)
    # Fault injection bypasses eligibility to isolate target selection from the guard.
    put('0:prepared:'+nonce);before=data();r=consume('QUALIFIED',no_mode_guard=True)
    assert wait(lambda:len(data())>=len(before)+9)
    check('qualified-action-with-late-viewer-'+stage,r['status']=='ok' and data()[len(before):]==b'QUALIFIED' and slot()=='0:completed:'+nonce and tm('show-options','-qv','-g','@viewer-hook').stdout=='untouched\n',r)
   finally:tm('kill-session','-t',viewer)
  put('0:idle:-');before=data();r=prepare();r=consume('ONE-MEMBER');assert wait(lambda:len(data())>=len(before)+10)
  check('one-member-group-still-eligible',r['status']=='ok' and data()[len(before):]==b'ONE-MEMBER' and slot()=='0:completed:'+nonce,r)
  for stage in ['before-prepare','before-consume']:
   put('0:idle:-')
   if stage=='before-consume':assert prepare()['status']=='ok'
   initial=slot();before=data();assert tm('link-window','-s',sid+':'+wid,'-t','other:9').returncode==0
   try:
    if stage=='before-prepare':assert prepare()['status']=='ok'
    r=consume('LINKED');check('linked-window-'+stage,r['status']=='ok' and slot()==initial and data()==before,r)
    assert recover(initial)
    check('linked-window-recovery-'+stage,slot()=='1:idle:-' and data()==before)
   finally:tm('unlink-window','-t','other:9')
  # A valid truncated source prefix can execute. Neither EOF nor upload is a receipt.
  req=compile_op('consume',intent('TRUNCATION'));text=req['stdin_bytes'];close_true=text.index('\n} {\n')+2
  for index,cut in enumerate([1,text.index('send-keys')+12,close_true-1]):
   put('0:prepared:'+nonce);before=data();truncated=dict(req,stdin_bytes=text[:cut]);r=dispatch(truncated);time.sleep(.02)
   check('incomplete-source-stays-issued-'+str(index),r['status']=='uncertain' and data()==before and slot()=='0:prepared:'+nonce,r)
   assert recover(slot())
  put('0:prepared:'+nonce);before=data();r=dispatch(dict(req,stdin_bytes=text[:close_true]));assert wait(lambda:len(data())>=len(before)+10)
  check('valid-prefix-can-complete-action',r['status']=='ok' and data()[len(before):]==b'TRUNCATION' and slot()=='0:completed:'+nonce,r)
  check('literal-carrier-created-no-server-buffers',set(tm('list-buffers','-F','#{buffer_name}').stdout.splitlines())=={'one','two','old-carrier','paste-mode'})
 finally:
  tm('kill-server')
  for child in children:
   if child.poll() is None:child.kill()
   child.wait(timeout=2)
   if child.stdin is not None and not child.stdin.closed:child.stdin.close()
if len(sys.argv)>2:Path(sys.argv[2]).write_text(json.dumps(rows,indent=2)+'\n')
print(json.dumps(dict(passed=sum(r['passed'] for r in rows),failed=sum(not r['passed'] for r in rows))))
raise SystemExit(any(not r['passed'] for r in rows))
