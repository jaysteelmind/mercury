"""Owned native timing fixtures. Python identity/funding/service inputs are oracles."""
from pathlib import Path
import array,ctypes,fcntl,hashlib,importlib.util,json,os,platform,resource,select,signal,socket,struct,subprocess,sys,tempfile,time,types
R=Path(sys.argv[1]).resolve();N=R/'packaging/native';F=R/'tests/fixtures';E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
passed=failed=0;helpers=[];observations=[];codec_records=[];entry_records=[]
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[:1200],flush=True)
def run(argv,env,data=None):
 p=subprocess.Popen([str(x) for x in argv],env=env,stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True);timed=False
 try:out,err=p.communicate(data,timeout=30)
 except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
 row=dict(argv=[str(x) for x in argv],pid=p.pid,rc=p.returncode,collected=True,timed_out=timed,stdout=out.decode(),stderr=err.decode());helpers.append(row);return row
LIB=ctypes.CDLL(None,use_errno=True);LIB.ptrace.restype=ctypes.c_long;LIB.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p]
def pt(op,pid,addr=0,data=0):
 ctypes.set_errno(0);n=LIB.ptrace(op,pid,ctypes.c_void_p(addr),ctypes.c_void_p(data))
 if n==-1 and ctypes.get_errno():raise OSError(ctypes.get_errno(),'ptrace')
 return n
def fdset(pid):return sorted(int(x) for x in os.listdir(f'/proc/{pid}/fd'))
def readmem(pid,addr,length):return b''.join((pt(2,pid,addr+i)&((1<<64)-1)).to_bytes(8,'little') for i in range(0,length,8))[:length]
class Trace:
 def __init__(self,p,case,state):
  self.p=p;self.case=case;self.state=state;self.pids={p.pid};self.held={};self.events=[];self.changed=False;self.inject={};self.last={};self.kinds={};self.children=[];self.handles={};self.execs=0;self.broker_ready=False;self.done=False;self.roles={p.pid:'broker'}
  got,status=os.waitpid(p.pid,0);assert got==p.pid and os.WIFSTOPPED(status)
  pt(0x4200,p.pid,0,1|2|0x10|0x100000);pt(24,p.pid)
 def hold(self,pid,cut):
  self.changed=True;self.held[pid]=time.monotonic()+1.05;self.events.append(dict(event='delay',pid=pid,cut=cut,at=time.monotonic_ns()));return True
 def pump(self):
  try:self._pump()
  except ProcessLookupError:
   # A concurrently killed tracee can exit between wait status and inspection.
   # Keep the partial trace explicit and wait for its terminal status.
   self.events.append(dict(event='trace-exit-race',at=time.monotonic_ns()))
 def _pump(self):
  for pid,end in list(self.held.items()):
   if time.monotonic()>=end:
    try:pt(24,pid)
    except ProcessLookupError:pass
    del self.held[pid]
  for pid in list(self.pids):
   try:got,status=os.waitpid(pid,os.WNOHANG|0x40000000)
   except ChildProcessError:continue
   if not got:continue
   if os.WIFEXITED(status) or os.WIFSIGNALED(status):
    self.events.append(dict(event='exit',pid=pid,status=status,at=time.monotonic_ns()));self.pids.remove(pid);self.held.pop(pid,None)
    if pid==self.p.pid:self.p.returncode=os.waitstatus_to_exitcode(status);self.done=True
    continue
   event=status>>16
   if event==1:
    child=ctypes.c_ulonglong();pt(0x4201,pid,0,ctypes.addressof(child));child=child.value;self.pids.add(child);self.children.append(child);self.handles[child]=os.pidfd_open(child)
    self.events.append(dict(event='fork',pid=pid,child=child,at=time.monotonic_ns()));pt(24,pid);continue
   if event==4:
    self.roles[pid]='client';self.execs+=1;self.events.append(dict(event='exec',pid=pid,fds=fdset(pid),at=time.monotonic_ns()))
    if not self.changed and self.case=='stop-exec-exit':self.hold(pid,'exec-event');continue
    pt(24,pid);continue
   sig=os.WSTOPSIG(status)
   if sig==signal.SIGSTOP and pid!=self.p.pid:
    self.events.append(dict(event='prescrub',pid=pid,fds=fdset(pid),at=time.monotonic_ns()))
    if not self.changed and self.case=='stop-prescrub':self.hold(pid,'prescrub');continue
    pt(24,pid);continue
   if sig!=signal.SIGTRAP|0x80:
    pt(24,pid,0,0 if sig==signal.SIGTRAP else sig);continue
   info=(ctypes.c_ubyte*88)();pt(0x420e,pid,88,ctypes.addressof(info));regs=(ctypes.c_ulonglong*27)();pt(12,pid,0,ctypes.addressof(regs));nr=regs[15];enter=info[0]==1;broker=pid==self.p.pid;kind=None
   if nr==46:
    try:
     msg=readmem(pid,regs[13],56);iov=struct.unpack_from('<Q',msg,16)[0];address=struct.unpack_from('<Q',readmem(pid,iov,16))[0];kind=struct.unpack_from('<I',readmem(pid,address+384,4))[0]
    except OSError:kind=None
    if enter:self.kinds[pid]=kind
   if enter:
    row=dict(event='call',pid=pid,role=self.roles.get(pid,'stub'),nr=nr,args=[regs[i] for i in (14,13,12,7)],at=time.monotonic_ns())
    if kind is not None:row['kind']=kind
    if nr==57:row.update(previous=self.last.get(pid),fds=fdset(pid))
    if nr==322:row['fds']=fdset(pid)
    self.events.append(row);self.last[pid]=nr
    if broker and nr==271 and not self.state.get('spawned'):self.broker_ready=True
    if not self.changed:
     cut=None
     if self.case=='entry-stop-before-scan' and nr==257:cut='entry-before-scan'
     elif self.case=='stop-before-fork-clock' and broker and nr==228 and self.state.get('spawned') and not self.children:cut='before-fork-clock'
     elif self.case=='stop-fork-entry' and broker and nr==57:cut='fork-entry'
     elif self.case=='stop-before-closed' and broker and nr==3 and self.state.get('offer'):cut='before-closed'
     elif self.case=='stop-attach-queued' and not broker and nr in (47,228,271) and self.state.get('attached'):cut='attach-queued'
     elif self.case=='stop-pre-exec-clock' and not broker and nr==228 and fdset(pid)==[0,3,4,5,6]:cut='pre-exec-clock'
     elif self.case=='stop-exec-entry' and nr==322:cut='exec-entry'
     elif self.case=='stop-terminal' and broker and nr==46 and kind==9:cut='terminal-send'
     if cut:self.hold(pid,cut);continue
     fault=None
     if self.case=='entry-view-failure' and nr==257:fault=-13
     elif self.case=='entry-close-failure' and nr==3:fault=-4
     elif self.case=='failed-exec' and nr==322:fault=-13
     elif self.case=='close-child-end-fault' and broker and nr==3 and self.children and not self.state.get('offer'):fault=-1
     elif self.case=='collect-fault' and broker and nr==61 and self.state.get('collect'):fault=-5
     elif self.case=='close-received-fault' and broker and nr==3 and self.state.get('received_rights'):fault=-4
     elif self.case=='drop-closed' and broker and nr==46 and kind==3:fault=448
     elif self.case=='drop-scrub' and not broker and nr==46 and kind==4:fault=448
     if fault is not None:
      regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.inject[pid]=fault;self.changed=True;self.events.append(dict(event='fault',pid=pid,nr=nr,value=fault,kind=kind))
   else:
    value=ctypes.c_longlong(regs[10]).value
    if pid in self.inject:
     value=self.inject.pop(pid);regs[10]=value&((1<<64)-1);pt(13,pid,0,ctypes.addressof(regs))
    if not self.changed and self.case=='short-send-fault' and broker and nr==46 and self.kinds.get(pid)==2 and value==448:
     regs[10]=447;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;self.events.append(dict(event='fault-only-short-send',pid=pid,real=448,injected=447));value=447
    returned=dict(event='return',pid=pid,nr=nr,value=value,at=time.monotonic_ns())
    if nr==47 and value>=0:
     msg=readmem(pid,regs[13],56);ptr,size=struct.unpack_from('<QQ',msg,32);returned['message_flags']=struct.unpack_from('<I',msg,48)[0];received=[]
     if 0<size<=80:
      c=readmem(pid,ptr,size);offset=0
      while offset+16<=len(c):
       length,level,typ=struct.unpack_from('<Qii',c,offset)
       if length<16 or length>len(c)-offset:break
       if level==socket.SOL_SOCKET and typ==socket.SCM_RIGHTS:
        received.extend(struct.unpack_from('<'+'i'*((length-16)//4),c,offset+16))
       offset+=(length+7)&~7
     returned['received_rights']=received
     if broker and received:self.state['received_rights']=received
     if not self.changed and self.case=='partial-control-fault' and broker and received:
      pt(5,pid,regs[13]+40,4);self.changed=True;returned['injected_control_size']=4
    self.events.append(returned)
    if not self.changed:
     cut=None
     if self.case=='entry-stop-after-close' and nr==3 and value==0:cut='entry-after-close'
     elif self.case=='stop-attach-installed' and not broker and nr==47 and value==448 and self.state.get('attached'):cut='attach-installed'
     elif self.case=='stop-after-send' and not broker and nr==44 and value>0:cut='request-sent'
     elif self.case=='reply-while-stopped' and not broker and nr==48 and value==0:cut='request-eof'
     if cut:self.hold(pid,cut);continue
   pt(24,pid)
 def close(self):
  for fd in self.handles.values():os.close(fd)
def receive(s):
 try:data,anc,flags,_=s.recvmsg(449,socket.CMSG_SPACE(64),socket.MSG_DONTWAIT|socket.MSG_CMSG_CLOEXEC)
 except BlockingIOError:return None
 except ConnectionResetError:return dict(eof=True,reset=True,fds=[])
 fds=[]
 for level,kind,body in anc:
  if level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS:
   a=array.array('i');a.frombytes(body[:len(body)//4*4]);fds.extend(a)
 if len(data)!=448 or flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC):
  for fd in fds:os.close(fd)
  return dict(eof=not data,malformed=True,data_len=len(data),fds=[])
 kind,outcome,pid,status,observed,effects=struct.unpack_from('<IIIIQQ',data,384)
 return dict(kind=kind,outcome=outcome,pid=pid,status=status,observed=observed,effects=effects,envelope=data[:384],fds=fds)
def packet(envelope,kind):return envelope+struct.pack('<IIIIQQ',kind,0,0,0,time.monotonic_ns(),0)+bytes(32)
def send(s,data,fds=()):return s.sendmsg([data],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',fds))] if fds else [],socket.MSG_NOSIGNAL|socket.MSG_DONTWAIT)
def envelope(gen,digest,seq,start,requested):
 request=bytearray(256);request[:8]=b'MRCV0001';struct.pack_into('<II',request,8,256,1)
 for i in range(7):request[16+i*32:48+i*32]=bytes([i+seq])*32
 struct.pack_into('<QQ',request,240,start+3_000_000_000,requested)
 return b'MRTL0001'+struct.pack('<II',384,1)+gen+bytes([seq])*32+digest+struct.pack('<QQ',start,seq)+request
def free_lock(path):
 fd=os.open(path,os.O_RDONLY|os.O_CLOEXEC)
 try:
  try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);return True
  except BlockingIOError:return False
 finally:os.close(fd)
def read_eof(fd):
 try:return os.read(fd,1)==b''
 except BlockingIOError:return False
def entry_cases(work,binary):
 """Direct exec controls challenge the client's own set check, without a stub."""
 cases=[('exact',None),('extra0',0),('extra1',1),('extra2',2),('extra7',7),('extra100',100),('extra100-limit',100),('expired',None),('view-failure',None),('close-failure',None),('stop-before-scan',None),('stop-after-close',None)]
 for suffix,extra in cases:
  name='entry-'+suffix;initial=set(os.listdir('/proc/self/fd'));owned=[];channels=[];tr=None;p=None;whole=time.monotonic()+5;row=dict(name=name,runtime_qualified=False);request=bytearray();reply_sent=False;eof=False
  def own(fd):owned.append(fd);return fd
  def drop(fd):os.close(fd);owned.remove(fd)
  try:
   lockpath=work/(name+'.worker');straypath=work/(name+'.stray')
   private=own(os.open(lockpath,os.O_RDONLY|os.O_CREAT|os.O_CLOEXEC,0o600));fcntl.flock(private,fcntl.LOCK_SH)
   start=time.monotonic_ns()-(2_000_000_000 if suffix=='expired' else 0);e=envelope(b'G'*32,b'I'*32,1,start,start+2_000_000_000);end=start+1_000_000_000
   inp=own(os.memfd_create('entry-fixture-input',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|8));assert os.write(inp,e)==384;fcntl.fcntl(inp,fcntl.F_ADD_SEALS,15)
   client,server=socket.socketpair();channels.extend((client,server));client.setblocking(False);server.setblocking(False)
   worker=own(os.open(lockpath,os.O_RDONLY|os.O_CLOEXEC));fcntl.flock(worker,fcntl.LOCK_SH)
   reader,writer=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK);own(reader);own(writer)
   stray=own(os.open(straypath,os.O_RDONLY|os.O_CREAT|os.O_CLOEXEC,0o600));fcntl.flock(stray,fcntl.LOCK_SH)
   src=[inp,client.fileno(),worker,writer]+([stray] if extra is not None else []);slots=[3,4,5,6]+([extra] if extra is not None else [])
   pid=os.fork()
   if pid==0:
    try:
     os.setsid();scratch=[fcntl.fcntl(fd,fcntl.F_DUPFD_CLOEXEC,128) for fd in src]
     for fd in [int(x) for x in os.listdir('/proc/self/fd')]:
      if fd not in scratch:
       try:os.close(fd)
       except OSError:pass
     for fd,target in zip(scratch,slots):os.dup2(fd,target,inheritable=True)
     for fd in scratch:os.close(fd)
     if suffix=='extra100-limit':resource.setrlimit(resource.RLIMIT_NOFILE,(32,resource.getrlimit(resource.RLIMIT_NOFILE)[1]))
     pt(0,0);os.execve(binary,['entry-fixture'],{})
    finally:os._exit(99)
   p=types.SimpleNamespace(pid=pid,returncode=None);drop(inp);client.close();drop(worker);drop(writer);drop(stray)
   tr=Trace(p,name,{});tr.roles[pid]='client';row['entry_fds']=fdset(pid)
   check(name+'/actual-entry-set',row['entry_fds']==sorted(slots),row['entry_fds'])
   if extra is not None:check(name+'/stray-lock-held-at-entry',not free_lock(straypath))
   while not tr.done and time.monotonic()<whole:
    if not eof:
     try:
      chunk=server.recv(257)
      if chunk:request.extend(chunk)
      else:eof=True
     except BlockingIOError:pass
     except ConnectionResetError:eof=True
    if eof and not reply_sent and bytes(request)==e[128:] and time.monotonic_ns()<end:
     reply=bytearray(e[128:]);reply[:8]=b'MRCR0001';struct.pack_into('<I',reply,12,0);server.sendall(reply);server.shutdown(socket.SHUT_WR);reply_sent=True
    tr.pump();time.sleep(.0002)
   # Drain a request queued immediately before observed exit, if any.
   if not eof:
    try:
     chunk=server.recv(257);request.extend(chunk);eof=not chunk
    except (BlockingIOError,ConnectionResetError):pass
   calls=[x for x in tr.events if x['event']=='call'];wanted=0 if suffix=='exact' else 124 if suffix=='expired' or suffix.startswith('stop-') else 65
   check(name+'/native-result',p.returncode==wanted,p.returncode)
   check(name+'/peer-exchange',bytes(request)==e[128:] and reply_sent if suffix=='exact' else not request and not reply_sent,dict(bytes=len(request),reply=reply_sent))
   if suffix!='expired':check(name+'/native-inventory-observed',any(x['nr']==257 for x in calls))
   if suffix in ('view-failure','close-failure','stop-before-scan','stop-after-close'):check(name+'/schedule-exercised',tr.changed)
   if suffix.startswith('stop-'):check(name+'/self-timeout-after-resume',p.returncode==124 and any(x['event']=='exit' and x['at']>=end for x in tr.events))
   check(name+'/no-stdio-or-process-creation',not any(x['nr'] in (1,20,56,57,58,59,322,435) for x in calls))
   domain={3,5,17,44,47,48,55,72,138,217,228,231,257,271}
   check(name+'/client-syscall-domain',all(x['nr'] in domain for x in calls),[x['nr'] for x in calls if x['nr'] not in domain])
   if suffix=='exact':
    scans=[i for i,x in enumerate(calls) if x['nr']==217];sends=[i for i,x in enumerate(calls) if x['nr']==44]
    check(name+'/inventory-before-exchange',bool(scans) and bool(sends) and scans[-1]<sends[0] and any(x['nr']==3 for x in calls[scans[-1]:sends[0]]))
    cloexec=[i for i,x in enumerate(calls) if x['nr']==72 and x['args'][1]==2]
    check(name+'/inventory-before-cloexec',bool(scans) and len(cloexec)==4 and scans[-1]<min(cloexec))
   if extra is not None:check(name+'/unexpected-fd-not-closed',not any(x['nr']==3 and x['args'][0]==extra for x in calls))
   if p.returncode is not None:
    check(name+'/worker-released-private-keeper-remains',not free_lock(lockpath));drop(private);check(name+'/keeper-release',free_lock(lockpath))
    check(name+'/stray-released',free_lock(straypath));check(name+'/writer-eof',read_eof(reader))
   row.update(rc=p.returncode,request_bytes=len(request),reply_sent=reply_sent,original_start=start,end=end,trace=tr.events)
  except Exception as exc:
   check(name+'/completed',False,repr(exc));row['error']=repr(exc)
  finally:
   if p is not None and p.returncode is None:
    try:os.kill(p.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    if tr:
     cleanup=time.monotonic()+2
     while not tr.done and time.monotonic()<cleanup:tr.pump();time.sleep(.0002)
    else:
     try:_,status=os.waitpid(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
     except ChildProcessError:pass
   if tr:tr.close();row['trace']=tr.events
   for channel in channels:channel.close()
   for fd in reversed(owned):os.close(fd)
   check(name+'/process-collected',p is not None and p.returncode is not None)
   check(name+'/parent-fds-restored',set(os.listdir('/proc/self/fd'))==initial)
   row['collected']=p is not None and p.returncode is not None;entry_records.append(row)
if platform.system()!='Linux' or platform.machine()!='x86_64':
 print('SKIP Linux x86-64 development fixture unavailable; runtime unqualified');print('PASS 0 FAIL 0 SKIP 1');raise SystemExit(0)
with tempfile.TemporaryDirectory(prefix='mercury-launch-timing-') as td:
 W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir();env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
 names=['retention-launch-profile.h','retention-launch-profile.json','retention-launch-timing.c','retention-launch-client.c']
 present=all((F/n).is_file() for n in names);check('native-launch-fixture-sources-present',present)
 if present:
  profile=json.loads((F/'retention-launch-profile.json').read_text());table=W/'retention-launch-table.h'
  table.write_text('static const unsigned lt_rights[11]={0,'+','.join(str(x['rights']) for x in profile['kinds'])+'};\nstatic const unsigned lt_masks[11]={0,'+','.join(str(x['allowed_effect_mask']) for x in profile['kinds'])+'};\nstatic const int lt_exact[11]={0,'+','.join(str(x['exact_effects'] if x['exact_effects'] is not None else -1) for x in profile['kinds'])+'};\n')
  built=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'normal-build'],env);check('normal-client-build',built['rc']==0,built)
  if built['rc']==0:
   manifest=json.loads((W/'normal-build/manifest.json').read_text());check('normal-unavailable-unchanged',manifest['production_entry']=='unavailable' and manifest['builds'][0]['bytes']==9280 and manifest['builds'][0]['sha256']=='3df966ae7aee2e7a4bd941b7e54029c6d24cf34f3ba14b7902bcfc5756eca628')
   binaries={};builds=[]
   for role,source in [('broker','retention-launch-timing.c'),('client','retention-launch-client.c')]:
    binary=W/role;row=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',W,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',F/source,'-o',binary],env);check(role+'/static-build',row['rc']==0,row)
    if row['rc']==0:binaries[role]=binary;builds.append(dict(role=role,bytes=binary.stat().st_size,sha256=hashlib.sha256(binary.read_bytes()).hexdigest()))
   if E:
    (E/'normal-build.json').write_text(json.dumps(manifest,indent=2)+'\n');(E/'fixture-builds.json').write_text(json.dumps(builds,indent=2)+'\n');(E/'generated-table.h').write_bytes(table.read_bytes())
   if len(binaries)==2:
    spec=importlib.util.spec_from_file_location('native_builder',N/'build-retention-client.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    for role,binary in binaries.items():
     report=module.inspect_elf(binary);symbols=run(['/usr/bin/nm','-u',binary],env)
     check(role+'/closed-static-image',report['runtime_dependencies']==[] and symbols['rc']==0 and not symbols['stdout'] and not symbols['stderr'])
    probe=W/'codec-probe.c';probe.write_text('#include "retention-launch-profile.h"\nint retention_entry(void){unsigned char p[448];mr_size at=0;while(at<448){long n=lt_raw(0,0,(long)(p+at),448-at,0,0,0);if(n<=0)return 2;at+=(mr_size)n;}return lt_packet_valid(p)?0:1;}\n')
    compiled=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',W,N/'start-linux-x86_64.S',N/'retention-client-core.c',probe,'-o',W/'codec-probe'],env);check('codec/separate-entry-build',compiled['rc']==0,compiled)
    if E:(E/'codec-probe.c').write_bytes(probe.read_bytes())
    if compiled['rc']==0:
     start=time.monotonic_ns();e=envelope(b'G'*32,b'I'*32,1,start,start+2_000_000_000)
     def codec(name,data,want):
      r=run([W/'codec-probe'],env,data);ok=r['rc']==(0 if want else 1) and not r['timed_out'] and not r['stdout'] and not r['stderr'];check('codec/'+name,ok,r);codec_records.append(dict(name=name,expected_valid=want,rc=r['rc'],collected=r['collected']))
     for kind in profile['kinds']:
      k=kind['value'];base=bytearray(packet(e,k));bits=kind['exact_effects'] if kind['exact_effects'] is not None else 127 if k==9 else 0
      struct.pack_into('<I',base,388,2 if k==10 else 0);struct.pack_into('<I',base,392,42 if k in (2,9) else 0);struct.pack_into('<Q',base,408,bits);codec(kind['name']+'/ordinary',base,True)
      for bit in range(8):
       candidate=bits^(1<<bit);changed=bytearray(base);struct.pack_into('<Q',changed,408,candidate)
       wanted=not candidate&~kind['allowed_effect_mask'] and (kind['exact_effects'] is None or candidate==kind['exact_effects']) and all(not candidate&(1<<a) or candidate&(1<<b) for a,b in profile['effect_implications']) and (k!=9 or candidate==127)
       codec(kind['name']+'/effect-bit-'+str(bit),changed,bool(wanted))
      changed=bytearray(base);changed[416]=1;codec(kind['name']+'/reserved',changed,False)
     b=bytearray(packet(e,2));struct.pack_into('<I',b,392,0x80000000);struct.pack_into('<Q',b,408,15);codec('pid-outside-signed-range',b,False)
     for index in range(7):
      b=bytearray(packet(e,1));b[144+32*index:176+32*index]=bytes(32);codec('zero-request-context-'+str(index),b,False)
     for offset,value in [(8,0),(12,2),(384,11),(388,11),(392,42),(396,1)]:
      b=bytearray(packet(e,1));struct.pack_into('<I',b,offset,value);codec('bad-word-'+str(offset),b,False)
    entry_cases(W,binaries['client'])
    previous=ctypes.c_int();assert LIB.prctl(37,ctypes.byref(previous),0,0,0)==0 and LIB.prctl(36,1,0,0,0)==0
    cases=['ordinary','idle-second','earlier-end','expired','future','bad-magic','bad-size','bad-version','zero-job','wrong-generation','wrong-image','wrong-sequence','short-packet','long-packet','reserved','wrong-kind','wrong-effects','broker-rights','broker-truncated-rights','bad-attach-count','bad-input','prequeued-reply','short-reply','unrelated-holder','ordinary-trace','stop-before-fork-clock','stop-fork-entry','stop-prescrub','stop-before-closed','stop-attach-queued','stop-attach-installed','stop-pre-exec-clock','stop-exec-entry','stop-exec-exit','stop-after-send','reply-while-stopped','stop-terminal','close-child-end-fault','failed-exec','short-send-fault','collect-fault','drop-closed','drop-scrub','duplicate-proceed','changed-attach-clock','changed-proceed-clock','replay-spawn','spawn-while-active','unexpected-credentials','close-received-fault','partial-control-fault']
    if len(sys.argv)>3:
     selected=set(sys.argv[3].split(','));assert selected<=set(cases);cases=[x for x in cases if x in selected]
    try:
     for case in cases:
      initial=set(os.listdir('/proc/self/fd'));fds=[];sockets=[];p=None;tr=None;state={};row=dict(name=case,runtime_qualified=False);jobs=[];whole=time.monotonic()+10
      def keep(fd):fds.append(fd);return fd
      def closefd(fd):os.close(fd);fds.remove(fd)
      def sock(s):s.setblocking(False);sockets.append(s);return s
      def pump():
       if tr:tr.pump()
       time.sleep(.0002)
      def until(predicate,end):
       while time.monotonic()<end:
        value=predicate()
        if value:return value
        pump()
       return None
      try:
       owner,control=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);sock(owner);sock(control)
       if case=='unexpected-credentials':control.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
       image=keep(os.memfd_create('launch-fixture-image',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10));body=binaries['client'].read_bytes();assert os.write(image,body)==len(body);os.fchmod(image,0o700);fcntl.fcntl(image,fcntl.F_ADD_SEALS,0x2f);digest=hashlib.sha256(body).digest();gen=b'G'*32
       traced=case.startswith('stop-') or case in ('ordinary-trace','reply-while-stopped','close-child-end-fault','failed-exec','short-send-fault','collect-fault','drop-closed','drop-scrub','duplicate-proceed','changed-attach-clock','changed-proceed-clock','replay-spawn','spawn-while-active','expired','future','bad-magic','bad-size','bad-version','zero-job','wrong-generation','wrong-image','wrong-sequence','short-packet','long-packet','reserved','wrong-kind','wrong-effects','broker-rights','broker-truncated-rights','unexpected-credentials','close-received-fault','partial-control-fault')
       p=subprocess.Popen([str(binaries['broker'])],env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,pass_fds=(control.fileno(),image),start_new_session=True,preexec_fn=(lambda:pt(0,0)) if traced else None)
       watchdog=time.monotonic_ns()+9_000_000_000;p.stdin.write(struct.pack('<II',control.fileno(),image)+gen+digest+struct.pack('<Q',watchdog));p.stdin.close();p.stdin=None;control.close()
       if traced:tr=Trace(p,case,state)
       def ready():
        if tr:return tr.broker_ready
        try:return Path(f'/proc/{p.pid}/syscall').read_text().split()[0]=='271'
        except (OSError,IndexError):return False
       assert until(ready,min(whole,time.monotonic()+1)), 'broker startup did not reach idle receive'
       check(case+'/steady-fds',len(fdset(p.pid))==2)
       if case=='idle-second':until(lambda:False,time.monotonic()+1.1)
       lockpath=W/(case+'.lock');private=keep(os.open(lockpath,os.O_RDONLY|os.O_CREAT|os.O_CLOEXEC,0o600));fcntl.flock(private,fcntl.LOCK_SH)
       extra=keep(os.open(lockpath,os.O_RDONLY|os.O_CLOEXEC)) if case=='unrelated-holder' else None
       if extra is not None:fcntl.flock(extra,fcntl.LOCK_SH)
       for seq in range(1,3 if case in ('idle-second','replay-spawn') else 2):
        state.clear();start=time.monotonic_ns();start+=(-2_000_000_000 if case=='expired' else 2_000_000_000 if case=='future' else 0);requested=start+(300_000_000 if case=='earlier-end' else 2_000_000_000);end=min(requested,start+1_000_000_000)
        envlp=envelope(gen,digest,1 if case=='replay-spawn' else seq,start,requested);data=bytearray(packet(envlp,1));job=dict(sequence=seq,original_start=start,end=end,packets=[],attachment_attempted=False,proceed_attempted=False,request_bytes=0,request_eof=False,reply_queued=False);jobs.append(job)
        modifications={'bad-magic':(0,0),'bad-size':(8,0),'bad-version':(12,2),'zero-job':(48,0),'wrong-generation':(16,0),'wrong-image':(80,0),'wrong-sequence':(120,4),'reserved':(416,1),'wrong-kind':(384,7),'wrong-effects':(408,2)}
        if case in modifications:
         off,val=modifications[case];data[off]=val
         if case=='zero-job':data[48:80]=bytes(32)
        if case=='short-packet':data=data[:-1]
        if case=='long-packet':data+=b'X'
        rights=[]
        if case in ('broker-rights','broker-truncated-rights','close-received-fault','partial-control-fault'):
         rr,ww=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK);keep(rr);keep(ww);rights=[ww]*(32 if case=='broker-truncated-rights' else 2)
        state['spawned']=True;assert send(owner,data,rights)==len(data)
        if rights:closefd(ww)
        bootstrap=None;offered=closed=scrubbed=attached_ack=False;server=client=None;reader=None;worker=None;inputfd=None;reply=None;request=bytearray();child_pid=None;dead=False;refusal=None
        def service_peer():
         if server is None:return
         if not job['request_eof'] and not job.get('peer_read_reset'):
          try:
           chunk=server.recv(257)
           if chunk:request.extend(chunk);job['request_bytes']=len(request)
           else:job['request_eof']=True
          except BlockingIOError:pass
          except ConnectionResetError:job['peer_read_reset']=True
         if job['request_eof'] and not job['reply_queued'] and not job.get('peer_terminal'):
          job['peer_terminal']=True
          if bytes(request)==envlp[128:] and time.monotonic_ns()<end:
           try:
            server.sendall(reply);server.shutdown(socket.SHUT_WR);job['reply_queued']=True;job['reply_at']=time.monotonic_ns()
           except (BrokenPipeError,ConnectionResetError) as exc:job['peer_send_error']=str(exc)
          else:job['peer_invalid_or_expired']=True
        while time.monotonic_ns()<end and time.monotonic()<whole:
         msg=receive(owner)
         if msg:
          if msg.get('eof'):dead=True;break
          assert not msg.get('malformed'),msg
          job['packets'].append({k:v for k,v in msg.items() if k not in ('envelope','fds')})
          if msg['kind']==2:
           assert len(msg['fds'])==1 and msg['effects']==15;bootstrap=sock(socket.socket(fileno=msg['fds'][0]));offered=True;state['offer']=True;child_pid=msg['pid']
           if case=='spawn-while-active':send(owner,packet(envelope(gen,digest,seq+1,time.monotonic_ns(),time.monotonic_ns()+1_000_000_000),1))
          else:
           for fd in msg['fds']:os.close(fd)
           if msg['kind']==3:closed=True;assert msg['effects']==63
           elif msg['kind']==10:refusal=msg;break
         if bootstrap:
          msg=receive(bootstrap)
          if msg:
           if msg.get('eof'):
            if not state.get('proceed'):break
            msg=None
           if msg is not None:
            assert not msg.get('malformed') and not msg['fds'];job['packets'].append({k:v for k,v in msg.items() if k not in ('envelope','fds')})
            if msg['kind']==4:scrubbed=True
            elif msg['kind']==6:attached_ack=True
          if offered and closed and scrubbed and not state.get('attached'):
           assert time.monotonic_ns()<end
           client,server=socket.socketpair();sock(client);sock(server);reader,writer=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK);keep(reader);keep(writer)
           worker=keep(os.open(lockpath,os.O_RDONLY|os.O_CLOEXEC));fcntl.flock(worker,fcntl.LOCK_SH)
           inputfd=keep(os.memfd_create('launch-fixture-input',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|8));ib=bytearray(envlp)
           if case=='bad-input':ib[49]^=1
           assert os.write(inputfd,ib)==384;os.fchmod(inputfd,0o600);fcntl.fcntl(inputfd,fcntl.F_ADD_SEALS,15)
           expected_reply=bytearray(envlp[128:]);expected_reply[:8]=b'MRCR0001';struct.pack_into('<I',expected_reply,12,0);reply=bytes(expected_reply)
           if case=='short-reply':reply=reply[:128]
           if case=='prequeued-reply':server.sendall(reply);server.shutdown(socket.SHUT_WR);job['reply_queued']=True;job['reply_before_request']=True
           job['attachment_attempted']=True;state['attached']=True;roles=[inputfd,client.fileno(),worker,writer];attach=bytearray(packet(envlp,5))
           if case=='changed-attach-clock':struct.pack_into('<Q',attach,112,time.monotonic_ns())
           assert send(bootstrap,attach,roles[:1] if case=='bad-attach-count' else roles)==448
           closefd(inputfd);client.close();closefd(worker);closefd(writer)
          if attached_ack and not state.get('proceed'):
           assert time.monotonic_ns()<end;job['proceed_attempted']=True;state['proceed']=True;proceed=bytearray(packet(envlp,7))
           if case=='changed-proceed-clock':struct.pack_into('<Q',proceed,112,time.monotonic_ns())
           assert send(bootstrap,proceed)==448
           if case=='duplicate-proceed':assert send(bootstrap,packet(envlp,7))==448
         service_peer()
         if tr and child_pid and any(x['event']=='exit' and x['pid']==child_pid for x in tr.events):break
         if not tr and child_pid:
          try:
           if Path(f'/proc/{child_pid}/stat').read_text().split(') ')[1][0]=='Z':break
          except FileNotFoundError:pass
         pump()
        service_peer();service_peer()
        self_timeout=(case.startswith('stop-') and case not in ('stop-before-fork-clock','stop-terminal')) or case in ('reply-while-stopped','drop-closed','drop-scrub')
        if tr and (self_timeout or case=='stop-before-fork-clock'):
         # Observe resumed native execution under the original experiment watchdog.
         # No action deadline, attachment, PROCEED or peer reply is renewed here.
         def resumed_terminal():
          if tr.held:return False
          if not self_timeout:return True
          exited={x['pid'] for x in tr.events if x['event']=='exit'}
          return bool(tr.children) and all(pid in exited for pid in tr.children)
         job['resumed_before_collect']=bool(until(resumed_terminal,whole))
         job['cleanup_started_at']=time.monotonic_ns()
        job.update(barriers=dict(offer=offered,closed=closed,scrubbed=scrubbed),refusal_outcome=refusal['outcome'] if refusal else None)
        invalid=case in modifications or case in ('short-packet','long-packet','broker-rights','broker-truncated-rights','unexpected-credentials','close-received-fault','partial-control-fault') or case=='replay-spawn' and seq==2
        if invalid:
         check(case+'/no-attachment',not job['attachment_attempted'])
         if rights:check(case+'/received-rights-disposed',until(lambda:read_eof(rr),min(whole,time.monotonic()+1)))
         break
        state['collect']=True
        try:send(owner,packet(envlp,8))
        except (BrokenPipeError,ConnectionResetError):dead=True
        terminal=None
        while not dead and time.monotonic()<whole:
         msg=receive(owner)
         if msg:
          if msg.get('eof'):dead=True;break
          assert not msg.get('malformed') and not msg['fds'];job['packets'].append({k:v for k,v in msg.items() if k not in ('envelope','fds')})
          if msg['kind']==10:refusal=msg;job['refusal_outcome']=msg['outcome']
          if msg['kind']==9:terminal=msg;break
         pump()
        service_peer();service_peer()
        final=time.monotonic_ns();job.update(overall_outcome='timeout' if final>=end else 'clock' if case=='future' else 'complete' if terminal and terminal['outcome']==0 else 'refused',final_observed=final,elapsed_ns=final-start,terminal={k:v for k,v in terminal.items() if k not in ('envelope','fds')} if terminal else None)
        ordinary=case in ('ordinary','idle-second','earlier-end','prequeued-reply','unrelated-holder','ordinary-trace') or case=='replay-spawn' and seq==1
        if ordinary:
         check(case+f'/{seq}/complete-before-original-end',terminal is not None and terminal['outcome']==0 and terminal['status']==0 and final<end,job)
         check(case+f'/{seq}/all-barriers-and-transfer',offered and closed and scrubbed and attached_ack and job['attachment_attempted'] and job['proceed_attempted'])
         check(case+f'/{seq}/actual-request-and-eof',bytes(request)==envlp[128:] and job['request_eof'])
        elif case.startswith('stop-') or case=='reply-while-stopped':
         check(case+'/original-end-expired',final>=end,job)
         check(case+'/timeout-preserves-outcome',terminal is not None and job['overall_outcome']=='timeout',job)
        elif case=='expired':check(case+'/expired-no-fork',refusal is not None and refusal['outcome']==2 and not offered and not job['attachment_attempted'],job)
        elif case=='future':check(case+'/future-clock-refused',refusal is not None and refusal['outcome']==3 and not offered,job)
        elif case=='collect-fault':
         check(case+'/unresolved-slot',terminal is not None and terminal['outcome']==10 and not terminal['effects']&64,job)
         try:send(owner,packet(envelope(gen,digest,seq+1,time.monotonic_ns(),time.monotonic_ns()+1_000_000_000),1))
         except (BrokenPipeError,ConnectionResetError):pass
        else:check(case+'/refused',terminal is not None and terminal['outcome']!=0 or refusal is not None,job)
        if case in ('drop-closed','drop-scrub','close-child-end-fault','short-send-fault'):check(case+'/missing-barrier-no-attachment',not job['attachment_attempted'],job)
        if reader is not None:check(case+'/writer-drained',until(lambda:read_eof(reader),min(whole,time.monotonic()+1)))
        if bootstrap:bootstrap.close()
        if server:server.close()
        if reader is not None:closefd(reader)
       owner.close()
       if tr:until(lambda:tr.done,whole)
       else:p.wait(timeout=max(.01,whole-time.monotonic()))
       check(case+'/broker-collected',p.returncode is not None,p.returncode)
       if case in ('ordinary','idle-second','earlier-end','prequeued-reply','unrelated-holder','ordinary-trace'):check(case+'/ordinary-broker-exit',p.returncode==0,p.returncode)
       closefd(private);check(case+'/keeper-and-worker-release',free_lock(lockpath)==(extra is None))
       if extra is not None:closefd(extra);check(case+'/unrelated-holder-reconciled',free_lock(lockpath))
       if case=='idle-second':check(case+'/two-distinct-job-clocks',len(jobs)==2 and jobs[1]['original_start']>jobs[0]['original_start'] and all(j['elapsed_ns']<1_000_000_000 for j in jobs))
       if tr:
        row['trace']=tr.events;calls=[x for x in tr.events if x['event']=='call'];forks=[x for x in calls if x['nr']==57]
        check(case+'/inventory-last-before-fork',all(x['previous']==228 and len(x['fds'])==4 for x in forks),forks)
        check(case+'/no-stdio-writes',not any(x['nr'] in (1,20) for x in calls))
        exec_entries=[x for x in calls if x['nr']==322];exec_events=[x for x in tr.events if x['event']=='exec']
        check(case+'/preexec-exact-five',all(x['fds']==[0,3,4,5,6] for x in exec_entries))
        check(case+'/entry-exact-four',all(x['fds']==[3,4,5,6] for x in exec_events))
        if case.startswith('stop-') or case in ('reply-while-stopped','close-child-end-fault','failed-exec','short-send-fault','collect-fault','drop-closed','drop-scrub','close-received-fault','partial-control-fault'):check(case+'/schedule-exercised',tr.changed)
        if case=='failed-exec':check(case+'/failed-exec-image-still-owned',len(exec_entries)==1 and not exec_events)
        if case=='collect-fault':check(case+'/no-later-fork',len(forks)==1)
        if case=='short-send-fault':check(case+'/offer-not-resent',sum(x['nr']==46 and x.get('kind')==2 for x in calls)==1)
        domains={'broker':{0,3,46,47,53,57,61,62,72,138,217,228,231,257,271},'stub':{3,5,17,46,47,55,72,228,231,271,292,322},'client':{3,5,17,44,47,48,55,72,138,217,228,231,257,271}}
        check(case+'/observed-role-syscall-domains',all(x['nr'] in domains[x['role']] for x in calls),[x for x in calls if x['nr'] not in domains[x['role']]])
        if case=='ordinary-trace':
         check(case+'/complete-ordinary-trace',len(forks)==len(exec_entries)==len(exec_events)==1 and sum(x['event']=='prescrub' for x in tr.events)==1 and not any(x['event']=='trace-exit-race' for x in tr.events))
        if case in ('expired','future','bad-magic','bad-size','bad-version','zero-job','wrong-generation','wrong-image','wrong-sequence','short-packet','long-packet','reserved','wrong-kind','wrong-effects','broker-rights','broker-truncated-rights','unexpected-credentials','close-received-fault','partial-control-fault','stop-before-fork-clock'):check(case+'/no-fork-observed',not forks)
        if case in ('changed-attach-clock','changed-proceed-clock','duplicate-proceed'):check(case+'/no-exec-after-invalid-phase',not exec_entries)
        if case in ('replay-spawn','spawn-while-active'):check(case+'/single-original-child',len(forks)==1)
        if case=='close-child-end-fault':check(case+'/close-failure-no-offer',not any(x['nr']==46 and x.get('kind')==2 for x in calls))
        if case=='collect-fault':
         terminal_index=next(i for i,x in enumerate(calls) if x['nr']==46 and x.get('kind')==9)
         check(case+'/unresolved-stops-control-receive',not any(x['nr']==47 for x in calls[terminal_index+1:]))
        if case in ('broker-rights','broker-truncated-rights','close-received-fault'):
         index=next(i for i,x in enumerate(tr.events) if x['event']=='return' and x['pid']==p.pid and x['nr']==47 and x.get('received_rights'))
         received=tr.events[index]['received_rights'];closed=[x['args'][0] for x in tr.events[index+1:] if x['event']=='call' and x['pid']==p.pid and x['nr']==3]
         check(case+'/all-installed-rights-close-once',len(received)==(16 if case=='broker-truncated-rights' else 2) and all(closed.count(fd)==1 for fd in received),(received,closed))
         if case=='broker-truncated-rights':check(case+'/actual-ctrunc',bool(tr.events[index]['message_flags']&socket.MSG_CTRUNC))
         if case=='close-received-fault':check(case+'/uncertain-close-terminates',p.returncode==97 and tr.changed)
        if case=='partial-control-fault':
         index=next(i for i,x in enumerate(tr.events) if x.get('injected_control_size')==4)
         check(case+'/unparseable-control-terminates',p.returncode==100)
         check(case+'/no-allocation-after-unknown-control',not any(x['event']=='call' and x['nr'] in (53,57,257,292) for x in tr.events[index+1:]))
        if (case.startswith('stop-') and case not in ('stop-before-fork-clock','stop-terminal')) or case in ('reply-while-stopped','drop-closed','drop-scrub'):
         check(case+'/self-timeout-after-resume',jobs[0]['terminal'] is not None and jobs[0]['terminal']['status']==124*256,jobs[0])
        if case in ('stop-exec-entry','stop-exec-exit'):check(case+'/actual-late-exec-observed',len(exec_events)==1)
        if case=='reply-while-stopped':check(case+'/valid-reply-arrived-before-end',jobs[0].get('reply_queued') and jobs[0].get('reply_at',end)>=start and jobs[0]['reply_at']<jobs[0]['end']<jobs[0]['final_observed'],jobs[0])
        if case=='stop-terminal':check(case+'/earlier-completion-preserved',jobs[0]['terminal']['status']==0 and jobs[0]['terminal']['outcome']==0 and jobs[0]['overall_outcome']=='timeout',jobs[0])
      except Exception as exc:check(case+'/completed',False,repr(exc));row['error']=repr(exc);import traceback;row['traceback']=traceback.format_exc()
      finally:
       for s in sockets:s.close()
       if p is not None and p.returncode is None:
        try:os.killpg(p.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        if tr:
         until(lambda:tr.done and not tr.pids,time.monotonic()+2)
        else:
         try:p.wait(timeout=2)
         except subprocess.TimeoutExpired:pass
       if tr:
        for pid in list(tr.pids):
         try:os.kill(pid,signal.SIGKILL)
         except ProcessLookupError:pass
        until(lambda:not tr.pids,time.monotonic()+2);tr.close();row['trace']=tr.events
       for fd in reversed(fds):os.close(fd)
       reaped=0;clean=False
       for _ in range(1000):
        try:pid,status=os.waitpid(-1,os.WNOHANG)
        except ChildProcessError:clean=True;break
        if pid:reaped+=1
        else:time.sleep(.001)
       check(case+'/all-owned-children-collected',clean)
       check(case+'/parent-fds-restored',set(os.listdir('/proc/self/fd'))==initial)
       row.update(jobs=jobs,collected=p is not None and p.returncode is not None,broker_rc=p.returncode if p is not None else None,orphan_reaps=reaped,children_collected=clean);observations.append(row)
    finally:assert LIB.prctl(36,previous.value,0,0,0)==0
 temp_root=td
result=dict(passed=passed,failed=failed,cases=len(observations),entry_cases=len(entry_records),codec_cases=len(codec_records),helpers=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=temp_root,temporary_root_removed=not Path(temp_root).exists(),runtime_qualified=False)
if E:
 (E/'entry-records.json').write_text(json.dumps(entry_records,indent=2)+'\n')
 (E/'codec-records.json').write_text(json.dumps(codec_records,indent=2)+'\n')
 (E/'observations.json').write_text(json.dumps(observations,indent=2)+'\n');(E/'helpers.json').write_text(json.dumps(helpers,indent=2)+'\n');(E/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
