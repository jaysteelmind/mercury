"""Native shared-transport controls. All servers and receivers are private."""
import concurrent.futures,fcntl,json,os,secrets,select,shlex,signal,subprocess,sys,tempfile,threading,time
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve()
DRIVER=r'''use JSON::PP;use Time::HiRes qw(clock_gettime CLOCK_MONOTONIC alarm);my $j=JSON::PP->new->utf8->canonical;my $a=$j->decode(do{local $/;<STDIN>});require "$ARGV[0]/packaging/input-transport.pl";my $out;
my $op=$a->{op};
if($op eq 'option'){$out=MercuryInput::option_name($a->{scope})}
elsif($op eq 'prepare'){$out=MercuryInput::prepare($a->{scope},$a->{intent})}
elsif($op eq 'consume'){$out=MercuryInput::consume($a->{scope},$a->{intent},$a->{buffer})}
elsif($op eq 'try-consume'){eval {$out=MercuryInput::consume($a->{scope},$a->{intent},$a->{buffer});1} or $out={error=>"$@"}}
elsif($op eq 'revoke'){$out=MercuryInput::revoke($a->{scope},$a->{intent})}
elsif($op eq 'retire'){$out=MercuryInput::retire($a->{scope},$a->{intent})}
elsif($op eq 'qualification'){eval {$out={qualified=>MercuryInput::qualification($a->{evidence})};1} or $out={error=>"$@"}}
elsif($op eq 'run'){
 my @locks;for(@{$a->{locks}}){open(my $h,'+<',$_) or die $!;flock($h,2) or die $!;push @locks,$h}
 my $called=0;local $SIG{ALRM}=sub {$called++};alarm($a->{outer}) if $a->{outer};
 $out=MercuryInput::run_client({stdin_bytes=>$a->{stdin_bytes},argv=>$a->{argv},locks=>\@locks,deadline=>clock_gettime(CLOCK_MONOTONIC)+$a->{remaining}});
 alarm(0);$out->{outer_called}=$called if $a->{outer};
}
else{die 'bad op'}print $j->encode($out);'''
RESULTS=[]
def check(name,ok,detail=None):
    RESULTS.append(dict(case=name,passed=bool(ok),detail=detail));print(('PASS ' if ok else 'FAIL ')+name,flush=True)
def wait(pred,timeout=2):
    end=time.monotonic()+timeout
    while not pred() and time.monotonic()<end:time.sleep(.005)
    return pred()
def command(args):return shlex.join([str(x) for x in args])
def sequence(*cmds):return ' ; '.join(command(c) for c in cmds)
def eq(key,value):return '#{==:#{'+key+'},'+value+'}'
def conjunction(*terms):
    result=terms[-1]
    for t in reversed(terms[:-1]):result='#{&&:'+t+','+result+'}'
    return result
with tempfile.TemporaryDirectory(prefix='mercury-ticket-proof-') as td:
    h=Path(td);sock=h/'private.sock';env=dict(PATH='/usr/bin:/bin',HOME=td,TMPDIR=td,LANG='C.UTF-8',TERM='xterm-256color',PERL_JSON_PP_USE_B=os.environ.get('PERL_JSON_PP_USE_B','0'))
    receiver=h/'receiver.py';receiver.write_text('import os,sys,tty\nfrom pathlib import Path\nif sys.argv[3]=="signal":tty.setcbreak(0)\nelse:tty.setraw(0)\nPath(sys.argv[2]).touch()\nwhile True:\n b=os.read(0,8192)\n if not b:break\n with open(sys.argv[1],"ab") as f:f.write(b)\n')
    children=[];writers=[];nodes=[];server=None;server_start=None
    def request(parts):
        argv=[];stdin=None
        for part in parts:
            if isinstance(part,dict):
                assert set(part)=={'argv','stdin_bytes'},part
                argv.extend(part['argv'])
                if part['stdin_bytes'] is not None:
                    assert stdin is None;stdin=part['stdin_bytes']
            else:argv.append(str(part))
        return dict(argv=['/usr/bin/tmux','-S',str(sock),*argv],stdin_bytes=stdin)
    def args(*a):return request(a)['argv']
    def tm(*a,timeout=3):
        r=request(a);return subprocess.run(r['argv'],input=r['stdin_bytes'],env=env,capture_output=True,text=True,timeout=timeout)
    def start(a,**kw):
        r=request(a);p=subprocess.Popen(r['argv'],env=env,stdin=subprocess.PIPE if r['stdin_bytes'] is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,**kw);children.append(p)
        if r['stdin_bytes'] is not None:
            pipe=p.stdin;p.stdin=None
            def upload():
                try:pipe.write(r['stdin_bytes']);pipe.close()
                except (BrokenPipeError,OSError):pipe.close()
            t=threading.Thread(target=upload);t.start();writers.append(t)
        return p
    def process_start(pid):return Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[19]
    def sig(s):
        assert process_start(server)==server_start;os.kill(server,s)
    def product(op,**kw):
        r=subprocess.run(['perl','-e',DRIVER,str(ROOT)],input=json.dumps(dict(op=op,**kw)),env=env,capture_output=True,text=True,timeout=3)
        assert r.returncode==0,r.stderr
        return json.loads(r.stdout)
    class Node:
        def __init__(self,name,seat,split=None,signal_mode=False):
            self.data=h/(name+'-'+seat+'-bytes');self.ready=h/(name+'-'+seat+'-ready')
            tail=['-P','-F','#{pane_id}',command(['/usr/bin/python3','-u',receiver,self.data,self.ready,'signal' if signal_mode else 'raw'])]
            r=tm(*(['split-window','-h','-t',split]+tail if split else ['-f','/dev/null','new-session','-d','-s',name]+tail));assert r.returncode==0,r.stderr
            self.pane=r.stdout.strip();assert wait(self.ready.exists)
            fields=tm('display-message','-p','-t',self.pane,'#{pid}|#{pane_pid}|#{session_id}|#{session_created}|#{window_id}').stdout.strip().split('|')
            self.session=fields[2];self.window=fields[4]
            self.scope=dict(project_id='fixture',launch_id='l-private',seat=seat,socket=dict(path=str(sock),device=sock.stat().st_dev,inode=sock.stat().st_ino),server=dict(pid=int(fields[0]),start=process_start(int(fields[0]))),session=self.session,created=int(fields[3]),window=self.window,pane=self.pane,process=dict(pid=int(fields[1]),start=process_start(int(fields[1]))))
            self.option=product('option',scope=self.scope)
            self.runtime=conjunction(*(eq(k,v) for k,v in [('pane_id',self.pane),('pid',fields[0]),('pane_pid',fields[1]),('session_id',fields[2]),('session_created',fields[3])]))
            nodes.append(self)
        def bytes(self):return self.data.read_bytes() if self.data.exists() else b''
        def state(self):return tm('show-options','-qv','-t',self.session,self.option).stdout.strip()
        def put(self,value):
            r=tm('set-option','-t',self.session,self.option,value);assert r.returncode==0,r.stderr
        def setcmd(self,value):return ['set-option','-t',self.session,self.option,value]
        def conditional(self,value,commands):return ['if-shell','-F','-t',self.pane,eq(self.option,value),sequence(*commands),'']
        def intent(self,e,n,text='fixture'):return dict(epoch=e,nonce=n,action='text',values=[text])
        def prepare(self,e,n):return product('prepare',scope=self.scope,intent=self.intent(e,n))
        def revoke(self,e,n):
            return product('revoke',scope=self.scope,intent=self.intent(e,n))
        def consume(self,e,n,text,mutant=False):
            if not mutant:return product('consume',scope=self.scope,intent=self.intent(e,n,text),buffer=secrets.token_hex(16))
            # Keep the actual compiled action but deliberately remove its prior
            # receipt; the hook race must expose a false no-effect conclusion.
            req=product('consume',scope=self.scope,intent=self.intent(e,n,text),buffer=secrets.token_hex(16))
            q=lambda v:'"'+''.join('\\%03o'%b for b in v.encode())+'"'
            old=q(f'{e}:admitted:{n}');assert req['stdin_bytes'].count(old)==1
            req['stdin_bytes']=req['stdin_bytes'].replace(old,q(f'{e}:idle:-'),1)
            return req
        def qualified(self):
            hooks=[]
            for scope in [('-g',),('-gw',),('-t',self.session),('-w','-t',self.window),('-p','-t',self.pane)]:
                r=tm('show-hooks',*scope)
                if r.returncode:return False,[r.stderr]
                hooks.append(r.stdout)
            shadows=[]
            for scope in [('-g',),('-gw',),('-w','-t',self.window),('-p','-t',self.pane)]:
                r=tm('show-options','-qv',*scope,self.option)
                if r.returncode:return False,[r.stderr]
                shadows.append(r.stdout)
            r=tm('display-message','-p','-t',self.pane,'#{version}')
            if r.returncode:return False,[r.stderr]
            result=product('qualification',evidence=dict(version=r.stdout.strip(),hooks=hooks,shadows=shadows))
            return result.get('qualified')==1,[x for raw in hooks for x in raw.splitlines() if ' ' in x]
    try:
        right=Node('first','right');left=Node('first','left',right.pane);other=Node('second','right')
        server=int(tm('display-message','-p','-t',right.pane,'#{pid}').stdout.strip());server_start=process_start(server)
        check('empty-hook-configuration-qualified',all(n.qualified()[0] for n in nodes))
        right.put('0:idle:-');tm(right.prepare(0,'a'*32));before=right.bytes();payload='literal $() `x` ; " \' #{pane_id} café'
        r=tm(right.consume(0,'a'*32,payload));wait(lambda:len(right.bytes())>=len(before)+len(payload.encode()))
        check('literal-admission-receipt-before-completion',r.returncode==0 and right.bytes()[len(before):]==payload.encode() and right.state()=='0:completed:'+'a'*32,[r.stdout,r.stderr,right.state()])
        before=right.bytes();r=tm(right.consume(0,'a'*32,'DUPLICATE'));time.sleep(.03)
        check('double-consume-refused',r.returncode==0 and 'REFUSED' in r.stdout and right.bytes()==before)
        r=tm(right.revoke(0,'a'*32));check('consume-before-revoke-retains-completion',r.stdout.strip()=='1:revoked-completed:'+'a'*32,r.stdout)
        right.put('2:idle:-');tm(right.prepare(2,'b'*32));before=right.bytes()
        p=start(['display-message','-p','-F','READY',';','wait-for','consume-release',';',right.consume(2,'b'*32,'NO-LATE')]);assert select.select([p.stdout],[],[],2)[0] and p.stdout.readline().strip()=='READY'
        r=tm(right.revoke(2,'b'*32));tm('wait-for','-S','consume-release');out,err=p.communicate(timeout=3);time.sleep(.03)
        check('revoke-before-queued-consume-refuses',r.stdout.strip()=='3:revoked-none:'+'b'*32 and 'REFUSED' in out and right.bytes()==before,[r.stdout,out,err])
        right.put('4:idle:-');p=start(['display-message','-p','-F','READY',';','wait-for','prepare-release',';',right.prepare(4,'c'*32)]);assert select.select([p.stdout],[],[],2)[0] and p.stdout.readline().strip()=='READY'
        r=tm(right.revoke(4,'c'*32));right.put('5:idle:-');tm('wait-for','-S','prepare-release');p.communicate(timeout=3)
        check('late-prepare-cannot-rearm-next-epoch',r.stdout.strip()=='5:revoked-none:'+'c'*32 and right.state()=='5:idle:-',right.state())
        for value in ('garbled','5:prepared:'+'d'*32,None):
            if value is None:tm('set-option','-u','-t',right.session,right.option)
            else:right.put(value)
            before=right.bytes();r=tm(right.consume(5,'c'*32,'WRONG-TICKET'));time.sleep(.02)
            check('missing-or-overwritten-ticket-'+str(value),r.returncode==0 and 'REFUSED' in r.stdout and right.bytes()==before)
        for node in nodes:node.put('0:idle:-');tm(node.prepare(0,'e'*32))
        before=[n.bytes() for n in nodes]
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:runs=list(pool.map(lambda pair:tm(pair[1].consume(0,'e'*32,str(pair[0]))),enumerate(nodes)))
        wait(lambda:all(len(n.bytes())>len(b) for n,b in zip(nodes,before)))
        check('two-seats-and-two-sessions-isolated',all(r.returncode==0 for r in runs) and all(n.bytes()[len(b):]==str(i).encode() for i,(n,b) in enumerate(zip(nodes,before))))
        # Two concurrent stdin scripts retain their own payload without a shared buffer.
        pending=[];before=[n.bytes() for n in (left,right)]
        for i,node in enumerate((left,right)):
            node.put('6:idle:-');tm(node.prepare(6,'9'*32));a=node.consume(6,'9'*32,'SCRIPT-'+str(i))
            p=start(['display-message','-p','-t',node.pane,'SCRIPT_READY',';','wait-for','script-release-'+str(i),';',a]);assert select.select([p.stdout],[],[],2)[0] and p.stdout.readline().strip()=='SCRIPT_READY';pending.append(p)
        held_buffers=tm('list-buffers','-F','#{buffer_name}').stdout.splitlines()
        for i in range(2):tm('wait-for','-S','script-release-'+str(i))
        for p in pending:p.communicate(timeout=3)
        wait(lambda:all(len(n.bytes())>len(b) for n,b in zip((left,right),before)))
        check('concurrent-scripts-cannot-exchange-payloads',not held_buffers and all(n.bytes()[len(b):]==('SCRIPT-'+str(i)).encode() for i,(n,b) in enumerate(zip((left,right),before))))
        for name,scope in [('global',('-g',)),('session',('-t',right.session)),('window',('-w','-t',right.window)),('pane',('-p','-t',right.pane))]:
            r=tm('set-hook',*scope,'after-send-keys','wait-for unused-scope-hook');assert r.returncode==0,r.stderr
            check('relevant-hook-detected-'+name,not right.qualified()[0]);tm('set-hook','-u',*scope,'after-send-keys')
        tm('set-hook','-gw','pane-mode-changed','wait-for unused-pane-hook')
        check('relevant-global-window-hook-detected',not right.qualified()[0])
        tm('set-hook','-guw','pane-mode-changed')
        # Native timeout with a real held lock, followed by exact server reconciliation.
        for cause in ('stopped','busy'):
            e=30 if cause=='stopped' else 32;nonce=('3' if cause=='stopped' else '4')*32;payload='LATE-'+cause
            right.put(f'{e}:idle:-');tm(right.prepare(e,nonce));before=right.bytes();busy=None
            lock=(h/'operation.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX)
            if cause=='stopped':sig(signal.SIGSTOP)
            else:
                config=h/'busy.conf';config.write_text('set-option -q -g @probe-load value\n'*50000)
                busy=start(['source-file',str(config)])
                blocked=False;end=time.monotonic()+2
                while busy.poll() is None and time.monotonic()<end:
                    try:tm('display-message','-p','PING',timeout=.02)
                    except subprocess.TimeoutExpired:blocked=True;break
                check('native-busy-server-confirmed-without-stop',blocked and Path('/proc',str(server),'stat').read_text().rsplit(')',1)[1].split()[0]!='T')
            began=time.monotonic();p=start([right.consume(e,nonce,payload)],pass_fds=(lock.fileno(),));time.sleep(.05)
            timed_out=p.poll() is None
            if timed_out:p.kill()
            p.wait(timeout=2);p.stdout.close();p.stderr.close();lock.close()
            with (h/'operation.lock').open('r+') as observer:
                try:fcntl.flock(observer,fcntl.LOCK_EX|fcntl.LOCK_NB);lock_free=True
                except BlockingIOError:lock_free=False
            if cause=='stopped':sig(signal.SIGCONT)
            rev=tm(right.revoke(e,nonce));state=right.state()
            if busy:busy.communicate(timeout=3)
            if 'revoked-completed' in state:wait(lambda:len(right.bytes())>len(before))
            received=right.bytes()[len(before):]
            consistent=state==f'{e+1}:revoked-none:{nonce}' and received==b'' or state==f'{e+1}:revoked-completed:{nonce}' and received==payload.encode()
            check('native-'+cause+'-timeout-is-uncertain-until-fence',timed_out and lock_free and rev.returncode==0 and consistent,dict(state=state,received=received.decode(),elapsed=time.monotonic()-began,client_exit=p.returncode,lock_free=lock_free))
        # Configured action hook: qualification refuses; forced controls compare receipt order.
        for mutant in (False,True):
            e=10+2*int(mutant);nonce=('f' if mutant else '1')*32;channel='action-hook-'+str(int(mutant))
            right.put(f'{e}:idle:-');tm(right.prepare(e,nonce));r=tm('set-hook','-g','after-send-keys',command(['wait-for',channel]));assert r.returncode==0,r.stderr
            qualified,found=right.qualified();check('waiting-hook-refused-'+str(mutant),not qualified and any('after-send-keys' in x for x in found),found)
            before=right.bytes();p=start([right.consume(e,nonce,'HOOK-ACTION',mutant=mutant)]);assert wait(lambda:len(right.bytes())>len(before))
            rev=tm(right.revoke(e,nonce));pending_state=right.state();tm('set-hook','-gu','after-send-keys');tm('wait-for','-S',channel);out,err=p.communicate(timeout=3)
            if mutant:check('receipt-after-action-mutant-falsely-says-no-effect','revoked-none' in pending_state and right.bytes()[len(before):]==b'HOOK-ACTION',[rev.stdout,out,err,right.state()])
            else:check('receipt-before-action-keeps-unknown-then-settles',pending_state==f'{e+1}:revoked-admitted:{nonce}' and right.state()==f'{e+1}:revoked-completed:{nonce}',[rev.stdout,out,err,right.state()])
        # after-set-option may yield, but the admission marker is already atomic/visible.
        e=20;nonce='2'*32;right.put(f'{e}:idle:-');tm(right.prepare(e,nonce))
        hook=command(['if-shell','-F','-t',right.pane,eq(right.option,f'{e}:admitted:{nonce}'),command(['wait-for','admission-hook']),''])
        r=tm('set-hook','-g','after-set-option',hook);assert r.returncode==0,r.stderr
        check('prefix-hook-refused',not right.qualified()[0])
        before=right.bytes();p=start([right.consume(e,nonce,'AFTER-ADMISSION')]);assert wait(lambda:right.state()==f'{e}:admitted:{nonce}')
        duplicate=tm(right.consume(e,nonce,'DUPLICATE-INFLIGHT'));check('double-consume-during-admission-refused','REFUSED' in duplicate.stdout and right.bytes()==before)
        rev=tm(right.revoke(e,nonce));check('atomic-consume-has-no-receipt-gap',right.bytes()==before and rev.stdout.strip()==f'{e+1}:revoked-admitted:{nonce}',rev.stdout)
        tm('set-hook','-gu','after-set-option');tm('wait-for','-S','admission-hook');out,err=p.communicate(timeout=3);wait(lambda:len(right.bytes())>len(before))
        check('admitted-is-not-terminal-cancellation',right.bytes()[len(before):]==b'AFTER-ADMISSION' and right.state()==f'{e+1}:revoked-completed:{nonce}',[out,err,right.state()])
        check('no-operation-buffers-left',tm('list-buffers','-F','#{buffer_name}').stdout.strip()=='')
        # Run the product supervisor itself, not just Python client termination.
        for cause in ('stopped','busy','outer-alarm'):
            e=40 if cause=='stopped' else 42;nonce=('6' if cause=='stopped' else '7')*32;payload='SUPERVISED-'+cause
            right.put(f'{e}:idle:-');tm(right.prepare(e,nonce));before=right.bytes()
            transport=request([right.consume(e,nonce,payload)])
            lockpaths=[h/'team.lock',h/'lifecycle.lock']
            for lock in lockpaths:lock.touch(mode=0o600)
            busy=None
            if cause!='busy':sig(signal.SIGSTOP)
            else:
                config=h/'busy.conf';config.write_text('set-option -q -g @probe-load value\n'*50000)
                busy=start(['source-file',str(config)])
                blocked=False;end=time.monotonic()+2
                while busy.poll() is None and time.monotonic()<end:
                    try:tm('display-message','-p','PING',timeout=.02)
                    except subprocess.TimeoutExpired:blocked=True;break
                check('supervisor-busy-server-confirmed',blocked)
            options=dict(remaining=.8,outer=.05) if cause=='outer-alarm' else dict(remaining=.05)
            began=time.monotonic();result=product('run',**transport,locks=list(map(str,lockpaths)),**options);elapsed=time.monotonic()-began
            free=[]
            for lock in lockpaths:
                with lock.open('r+') as f:
                    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);free.append(True)
                    except BlockingIOError:free.append(False)
            if cause!='busy':sig(signal.SIGCONT)
            rev=tm(right.revoke(e,nonce));state=right.state()
            if busy:busy.communicate(timeout=3)
            if 'revoked-completed' in state:wait(lambda:len(right.bytes())>len(before))
            received=right.bytes()[len(before):]
            consistent=state==f'{e+1}:revoked-none:{nonce}' and received==b'' or state==f'{e+1}:revoked-completed:{nonce}' and received==payload.encode()
            check('product-supervisor-'+cause+'-is-uncertain-until-reconciled',result.get('status')=='uncertain' and elapsed<.4 and free==[True,True] and rev.returncode==0 and consistent and (cause!='outer-alarm' or result.get('outer_called')==1),dict(result=result,elapsed=elapsed,locks_free=free,state=state,received=received.decode()))
        # A settled tombstone retires once; neither repeat retirement nor a late
        # prepare can reactivate its old epoch. Admitted operations cannot retire.
        right.put('51:revoked-admitted:'+'8'*32)
        retire=product('retire',scope=right.scope,intent=right.intent(50,'8'*32))
        tm(retire);check('retirement-refuses-admitted',right.state()=='51:revoked-admitted:'+'8'*32)
        right.put('51:revoked-completed:'+'8'*32);tm(retire);tm(retire);tm(right.prepare(50,'8'*32))
        check('retirement-and-late-prepare-preserve-new-idle',right.state()=='51:idle:-')
        for index,(action,values,want) in enumerate([('keys',['C-m'],b'\r'),('keys',['C-u'],b'\x15'),('keys',['C-e','C-u'],b'\x05\x15'),('escape',[],b'\x1b'),('text',['--literal-leading-dash'],b'--literal-leading-dash')]):
            e=60+index;n='9'*32;i=dict(epoch=e,nonce=n,action=action,values=values)
            right.put(f'{e}:idle:-');tm(product('prepare',scope=right.scope,intent=i));before=right.bytes()
            r=tm(product('consume',scope=right.scope,intent=i,buffer=secrets.token_hex(16)))
            wait(lambda:len(right.bytes())>=len(before)+len(want))
            check('native-fixed-operation-'+str(index),r.returncode==0 and right.bytes()[len(before):]==want and right.state()==f'{e}:completed:{n}',[r.stdout,r.stderr,right.bytes()[len(before):].hex()])
        # A retained dead pane must refuse new admission but still allow the
        # old ticket to be fenced and retired. Killing only our inert receiver.
        dead=Node('dead-target','right');dead.put('0:idle:-');tm(dead.prepare(0,'a'*32))
        tm('set-option','-p','-t',dead.pane,'remain-on-exit','on')
        p=start(['display-message','-p','READY',';','wait-for','dead-release',';',dead.consume(0,'a'*32,'DEAD-TARGET')])
        assert select.select([p.stdout],[],[],2)[0] and p.stdout.readline().strip()=='READY'
        assert process_start(dead.scope['process']['pid'])==dead.scope['process']['start']
        os.kill(dead.scope['process']['pid'],signal.SIGTERM)
        assert wait(lambda:tm('display-message','-p','-t',dead.pane,'#{pane_dead}').stdout.strip()=='1')
        tm('wait-for','-S','dead-release');out,err=p.communicate(timeout=3)
        check('dead-target-refuses-queued-admission','REFUSED' in out and dead.state()=='0:prepared:'+'a'*32 and dead.bytes()==b'',[out,err,dead.state()])
        tm(dead.revoke(0,'a'*32));check('dead-target-still-fences-ticket',dead.state()=='1:revoked-none:'+'a'*32,dead.state())
        tm(product('retire',scope=dead.scope,intent=dead.intent(0,'a'*32)))
        tm(dead.prepare(1,'b'*32));check('dead-target-cannot-prepare',dead.state()=='1:idle:-',dead.state())
        for name,scope in [('global',('-g',)),('global-window',('-gw',)),('session',('-t',right.session)),('window',('-w','-t',right.window)),('pane',('-p','-t',right.pane))]:
            for hook in ('pane-died','pane-exited'):
                r=tm('set-hook',*scope,hook,'display-message provider-exit-hook');assert r.returncode==0,r.stderr
                check('provider-exit-hook-refused-'+name+'-'+hook,not right.qualified()[0])
                r=tm('set-hook','-u',*scope,hook);assert r.returncode==0,r.stderr
        # Qualification sees shadow options at every non-owning scope.
        for label,scope in [('global',('-g',)),('global-window',('-gw',)),('window',('-w','-t',right.window)),('pane',('-p','-t',right.pane))]:
            tm('set-option',*scope,right.option,'51:idle:-')
            check('native-shadow-refuses-'+label,not right.qualified()[0])
            tm('set-option','-u',*scope,right.option)
        # cbreak retains ISIG: unlike the raw receivers above, Ctrl-C really can
        # interrupt this process. The old text grammar accepts and kills it.
        sensitive=Node('literal-control','right',signal_mode=True)
        sensitive.put('0:idle:-');tm(sensitive.prepare(0,'a'*32))
        candidate=product('try-consume',scope=sensitive.scope,intent=sensitive.intent(0,'a'*32,'x\x03y'),buffer=secrets.token_hex(16))
        if isinstance(candidate,dict) and 'argv' in candidate:tm(candidate)
        time.sleep(.05)
        alive=tm('display-message','-p','-t',sensitive.pane,'#{pane_dead}').stdout.strip()=='0'
        check('native-control-text-refused-without-signalling-receiver',isinstance(candidate,dict) and 'invalid-literal-text' in candidate.get('error','') and alive and sensitive.bytes()==b'',dict(accepted=isinstance(candidate,dict) and 'argv' in candidate,alive=alive,received=sensitive.bytes().hex()))
        literal=Node('literal-valid','right',signal_mode=True)
        literal.put('0:idle:-');tm(literal.prepare(0,'b'*32));payload='--safe literal $() `x` ; café — € 中文 𝄞'
        before=literal.bytes();r=product('run',**request([literal.consume(0,'b'*32,payload)]),locks=[],remaining=.5)
        wait(lambda:len(literal.bytes())>=len(before)+len(payload.encode()))
        alive=tm('display-message','-p','-t',literal.pane,'#{pane_dead}').stdout.strip()=='0'
        check('native-accepted-text-preserves-signal-sensitive-receiver',r.get('status')=='ok' and alive and literal.bytes()[len(before):]==payload.encode() and literal.state()=='0:completed:'+'b'*32,dict(result=r,alive=alive,received=literal.bytes()[len(before):].hex()))
    finally:
        if server:
            try:
                if process_start(server)==server_start:os.kill(server,signal.SIGCONT)
            except (FileNotFoundError,ProcessLookupError):pass
        tm('kill-server')
        for t in writers:t.join(timeout=2)
        for p in children:
            if p.poll() is None:p.kill()
            try:p.communicate(timeout=2)
            except ValueError:pass
if len(sys.argv)>2:Path(sys.argv[2]).write_text(json.dumps(RESULTS,indent=2)+'\n')
print(json.dumps({'passed':sum(x['passed'] for x in RESULTS),'failed':sum(not x['passed'] for x in RESULTS)}))
raise SystemExit(any(not x['passed'] for x in RESULTS))
