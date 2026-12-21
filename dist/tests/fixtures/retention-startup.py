"""Disconnected pristine native startup tests. Origin/funding are fixture oracles."""
from pathlib import Path
import array,ctypes,fcntl,hashlib,importlib.util,json,os,platform,resource,signal,socket,struct,subprocess,sys,tempfile,time,types
R=Path(sys.argv[1]).resolve();N=R/'packaging/native';F=R/'tests/fixtures';E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
passed=failed=0;helpers=[];observations=[];codec_records=[]
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[:1500],flush=True)
def run(args,env,cwd=None,data=None):
 p=subprocess.Popen([str(x) for x in args],env=env,cwd=cwd,stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True);timed=False
 try:out,err=p.communicate(data,timeout=30)
 except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
 row=dict(argv=[str(x) for x in args],pid=p.pid,rc=p.returncode,collected=True,timed_out=timed,stdout=out.decode(),stderr=err.decode());helpers.append(row);return row
LIB=ctypes.CDLL(None,use_errno=True);LIB.ptrace.restype=ctypes.c_long;LIB.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p]
def pt(op,pid,addr=0,data=0):
 ctypes.set_errno(0);n=LIB.ptrace(op,pid,ctypes.c_void_p(addr),ctypes.c_void_p(data))
 if n==-1 and ctypes.get_errno():raise OSError(ctypes.get_errno(),'ptrace')
 return n
def readmem(pid,addr,n):return b''.join((pt(2,pid,addr+i)&((1<<64)-1)).to_bytes(8,'little') for i in range(0,n,8))[:n]
def putbyte(pid,addr,value):
 base=addr&~7;b=bytearray(readmem(pid,base,8));b[addr-base]=value;pt(5,pid,base,int.from_bytes(b,'little'))
def fdset(pid):return sorted(int(x) for x in os.listdir(f'/proc/{pid}/fd'))
OWNER_FIELDS=['consumed','pair_attempted','pair_created','fork_attempted','fork_created','close_attempted','closed','ready','report','child_collected','reentry_refused','cleanup_forced','action_outcome','cleanup_outcome','owner_inventory','broker_inventory','child_pid','wait_status','owner_ctl','broker_ctl','start','end','cleanup_end','final_now','broker_effects','broker_stage','broker_outcome','phase']
def owner_record(data):return dict(zip(OWNER_FIELDS,struct.unpack('<20I4Q4I',data)))
def broker_record(data):return dict(zip(['stage','outcome','inventory','effects','ready_sent','stop_received','report_sent','reserved','start','end','cleanup_end','final_now'],struct.unpack('<8I4Q',data)))
class Trace:
 def __init__(self,p,case,symbols,role):
  self.p=p;self.case=case;self.symbols=symbols;self.roles={p.pid:role};self.pids={p.pid};self.children=[];self.handles={};self.events=[];self.held={};self.deferred_kills={};self.inject={};self.last={};self.changed=False;self.scans=0;self.done=False;self.owner=None;self.broker=[]
  got,status=os.waitpid(p.pid,0);assert got==p.pid and os.WIFSTOPPED(status),(got,status)
  self.entry=fdset(p.pid);pt(0x4200,p.pid,0,1|2|0x10|0x100000);pt(24,p.pid)
 def hold(self,pid,cut):self.held[pid]=time.monotonic()+(10.05 if cut=='report-send' else 1.05);self.changed=True;self.events.append(dict(event='delay',pid=pid,cut=cut,at=time.monotonic_ns()))
 def pump(self):
  exited={x['pid'] for x in self.events if x['event']=='exit'}
  for pid,child in list(self.deferred_kills.items()):
   if child in exited:
    try:pt(24,pid)
    except ProcessLookupError:pass
    del self.deferred_kills[pid];self.events.append(dict(event='cleanup-kill-resumed',pid=pid,child=child,at=time.monotonic_ns()))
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
   try:self.stop(pid,status)
   except ProcessLookupError:self.events.append(dict(event='trace-exit-race',pid=pid))
 def stop(self,pid,status):
  event=status>>16;role=self.roles[pid]
  if event==1:
   child=ctypes.c_ulonglong();pt(0x4201,pid,0,ctypes.addressof(child));child=child.value;self.pids.add(child);self.roles[child]='stub';self.children.append(child);self.handles[child]=os.pidfd_open(child)
   self.events.append(dict(event='fork',pid=pid,child=child,at=time.monotonic_ns()));pt(24,pid);return
  if event==4:
   self.roles[pid]='broker';self.events.append(dict(event='exec',pid=pid,fds=fdset(pid),at=time.monotonic_ns()))
   if not self.changed and self.case=='stop-exec-exit':self.hold(pid,'exec-exit');return
   pt(24,pid);return
  sig=os.WSTOPSIG(status)
  if sig==signal.SIGSTOP and role=='stub':
   self.events.append(dict(event='prescrub',pid=pid,fds=fdset(pid),at=time.monotonic_ns()))
   if not self.changed and self.case=='stop-prescrub':self.hold(pid,'prescrub');return
   pt(24,pid);return
  if sig!=signal.SIGTRAP|0x80:pt(24,pid,0,0 if sig==signal.SIGTRAP else sig);return
  info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,pid,88,ctypes.addressof(info));pt(12,pid,0,ctypes.addressof(regs));nr=regs[15];enter=info[0]==1;kind=None;address=None
  if nr==46:
   msg=readmem(pid,regs[13],56);iov=struct.unpack_from('<Q',msg,16)[0];address=struct.unpack_from('<Q',readmem(pid,iov,16))[0];kind=struct.unpack_from('<I',readmem(pid,address+256,4))[0]
  if enter:
   row=dict(event='call',pid=pid,role=role,nr=nr,args=[regs[i] for i in (14,13,12,7,9,8)],at=time.monotonic_ns())
   if nr in (57,322):row.update(fds=fdset(pid),previous=self.last.get(pid))
   if nr==47 and role=='owner':row.update(fds=fdset(pid),ready_already=struct.unpack('<I',readmem(pid,self.symbols['owner']+28,4))[0])
   if kind is not None:row.update(kind=kind,packet=readmem(pid,address,320).hex())
   self.events.append(row);self.last[pid]=nr
   if nr==62 and role=='owner' and self.case in ('stop-fork-entry','stop-prescrub','stop-exec-entry','stop-exec-exit','stop-broker-scan','stop-ready'):
    child=int(regs[14]);exited={x['pid'] for x in self.events if x['event']=='exit'}
    if child not in exited:
     # Observation only: let the suspended native child self-timeout before
     # cleanup kills it. The original action/cleanup/watchdog ends stay fixed.
     self.deferred_kills[pid]=child;self.events.append(dict(event='cleanup-kill-deferred',pid=pid,child=child,at=time.monotonic_ns()));return
   if nr==257 and role=='owner' and readmem(pid,regs[13],14).startswith(b'/proc/self/fd'):self.scans+=1
   if nr==231:
    row['fds']=fdset(pid)
    if role=='owner':self.owner=owner_record(readmem(pid,self.symbols['owner'],128));row['record']=self.owner
    if role=='broker':record=broker_record(readmem(pid,self.symbols['broker'],64));self.broker.append(record);row['record']=record
   if not self.changed:
    cut=None
    if self.case=='direct-queued-rights' and role=='broker' and nr==47:cut='queued-control-receiver'
    elif self.case=='stop-initial-scan' and role=='owner' and nr==257 and self.scans==1:cut='initial-scan'
    elif self.case=='stop-final-close' and role=='owner' and nr==3 and self.scans==2 and not self.children:cut='final-inventory-close'
    elif self.case=='stop-fork-entry' and role=='owner' and nr==57:cut='fork-entry'
    elif self.case=='stop-parent-close' and role=='owner' and nr==3 and self.children:cut='parent-close'
    elif self.case=='stop-exec-entry' and role=='stub' and nr==322:cut='exec-entry'
    elif self.case=='stop-broker-scan' and role=='broker' and nr==257:cut='broker-scan'
    elif self.case=='stop-ready' and role=='broker' and nr==46 and kind==1:cut='ready-send'
    elif self.case=='stop-report' and role=='broker' and nr==46 and kind==3:cut='report-send'
    elif self.case=='stop-owner-ready' and role=='owner' and nr==47:cut='owner-ready-receive'
    if cut:self.hold(pid,cut);return
    fault=None
    if self.case=='owner-final-close-uncertain' and role=='owner' and nr==3 and regs[14]==0 and struct.unpack('<I',readmem(pid,self.symbols['owner']+28,4))[0]:fault=-4
    elif self.case=='fork-denied' and role=='owner' and nr==57:fault=-11
    elif self.case=='exec-denied' and role=='stub' and nr==322:fault=-13
    elif self.case=='parent-close-uncertain' and role=='owner' and nr==3 and self.children:fault=-4
    elif self.case=='owner-view-denied' and role=='owner' and nr==257:fault=-13
    elif self.case=='broker-view-denied' and role=='broker' and nr==257:fault=-13
    elif self.case=='broker-close-uncertain' and role=='broker' and nr==3:fault=-4
    elif self.case=='collect-denied' and role=='owner' and nr==61:fault=-5
    elif self.case=='drop-ready' and role=='broker' and nr==46 and kind==1:fault=320
    elif self.case=='drop-report' and role=='broker' and nr==46 and kind==3:fault=320
    if fault is not None:
     self.changed=True;self.inject[pid]=fault;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.events.append(dict(event='fault',pid=pid,nr=nr,value=fault))
    if self.case=='broker-dies-after-ready' and role=='owner' and nr==73:
     os.kill(self.children[0],signal.SIGKILL);self.changed=True;self.events.append(dict(event='owned-broker-killed',child=self.children[0]))
    if self.case=='owner-dies-after-fork' and role=='owner' and nr==3 and self.children:
     os.kill(pid,signal.SIGKILL);self.changed=True;self.events.append(dict(event='owned-owner-killed',pid=pid));return
    if self.case in ('bad-ready','wrong-ready-context') and role=='broker' and kind==1:
     putbyte(pid,address+(288 if self.case=='bad-ready' else 16),1);self.changed=True;self.events.append(dict(event='packet-fault',pid=pid,kind=kind))
    if self.case=='bad-stop' and role=='owner' and kind==2:putbyte(pid,address+288,1);self.changed=True
    if self.case=='wrong-report-context' and role=='broker' and kind==3:putbyte(pid,address+16,1);self.changed=True
  else:
   value=ctypes.c_longlong(regs[10]).value
   if pid in self.inject:value=self.inject.pop(pid);regs[10]=value&((1<<64)-1);pt(13,pid,0,ctypes.addressof(regs))
   row=dict(event='return',pid=pid,role=role,nr=nr,value=value,at=time.monotonic_ns())
   if role=='owner' and nr==73 and value==0:row['keeper_held']=not free_lock(self.keeper_path)
   if nr==47 and value>=0:
    msg=readmem(pid,regs[13],56);ptr,size=struct.unpack_from('<QQ',msg,32);row['flags']=struct.unpack_from('<I',msg,48)[0];rights=[]
    if 0<size<=80:
     data=readmem(pid,ptr,size);off=0
     while off+16<=len(data):
      length,level,typ=struct.unpack_from('<Qii',data,off)
      if length<16 or length>len(data)-off:break
      if level==1 and typ==1:rights.extend(struct.unpack_from('<'+'i'*((length-16)//4),data,off+16))
      off+=(length+7)&~7
    row['rights']=rights
    if self.case=='partial-control' and role=='broker' and rights and not self.changed:pt(5,pid,regs[13]+40,4);self.changed=True;row['injected_control_size']=4
   if self.case=='short-ready' and role=='broker' and nr==46 and kind==1 and value==320 and not self.changed:regs[10]=319;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['injected_short']=319
   if self.case in ('duplicate-ready','duplicate-report') and role=='broker' and nr==46 and kind==(1 if self.case=='duplicate-ready' else 3) and value==320 and not self.changed:
    # Re-execute this completed sendmsg once with the same still-live buffers.
    regs[16]-=2;regs[10]=46;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['repeat_send']=True
   self.events.append(row)
  pt(24,pid)
 def close(self):
  for fd in self.handles.values():os.close(fd)
def record(start):
 return b'MRSB0001'+struct.pack('<II',256,1)+b'G'*32+b'O'*32+b'B'*32+b'I'*32+struct.pack('<QQQ',start,start+1_000_000_000,start+10_000_000_000)+bytes(88)
def packet(ctx,kind):return ctx+struct.pack('<IIIIQQ',kind,0,0,0xffffffff,0,time.monotonic_ns())+bytes(32)
def recv(s):
 try:data,anc,flags,_=s.recvmsg(321,socket.CMSG_SPACE(64),socket.MSG_DONTWAIT|socket.MSG_CMSG_CLOEXEC)
 except BlockingIOError:return None
 except ConnectionResetError:return dict(eof=True)
 installed=[]
 for level,kind,body in anc:
  if level==1 and kind==1:
   a=array.array('i');a.frombytes(body[:len(body)//4*4]);installed.extend(a)
 for fd in installed:os.close(fd)
 if not data:return dict(eof=True)
 assert len(data)==320 and not installed and not flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC),(len(data),installed,flags)
 kind,stage,out,inventory,effects,observed=struct.unpack_from('<IIIIQQ',data,256)
 return dict(kind=kind,stage=stage,outcome=out,inventory=inventory,effects=effects,observed=observed,context=data[:256])
def eof(fd):
 try:return os.read(fd,1)==b''
 except BlockingIOError:return False
def free_lock(path):
 fd=os.open(path,os.O_RDONLY|os.O_CLOEXEC)
 try:
  try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);return True
  except BlockingIOError:return False
 finally:os.close(fd)
def launch(binary,args,roles,env,cwd,extra=None,lower=False):
 pid=os.fork()
 if pid==0:
  try:
   os.setsid();os.chdir(cwd);targets=list(roles);sources=list(roles.values());scratch=[fcntl.fcntl(fd,fcntl.F_DUPFD_CLOEXEC,128) for fd in sources]
   for fd in [int(x) for x in os.listdir('/proc/self/fd')]:
    if fd not in scratch:
     try:os.close(fd)
     except OSError:pass
   for fd,target in zip(scratch,targets):os.dup2(fd,target,inheritable=True)
   for fd in scratch:os.close(fd)
   if lower:resource.setrlimit(resource.RLIMIT_NOFILE,(32,resource.getrlimit(resource.RLIMIT_NOFILE)[1]))
   pt(0,0);os.execve(binary,args,env)
  finally:os._exit(99)
 return types.SimpleNamespace(pid=pid,returncode=None)
def execute_cases(work,binaries,symbols):
 cases=['ordinary','owner-extra0','owner-extra1','owner-extra2','owner-extra100','owner-extra100-limit','owner-view-denied','fork-denied','exec-denied','parent-close-uncertain','broker-view-denied','broker-close-uncertain','collect-denied','drop-ready','bad-ready','wrong-ready-context','short-ready','bad-stop','stop-initial-scan','stop-final-close','stop-fork-entry','stop-prescrub','stop-parent-close','stop-exec-entry','stop-exec-exit','stop-broker-scan','stop-ready','direct-ordinary','direct-extra7','direct-expired','direct-future','direct-short-argv','direct-long-argv','direct-nonhex','direct-extra-argv','direct-env','direct-reserved','direct-zero-id','direct-wrong-end','direct-rights','direct-truncated-rights','direct-duplicate-stop','partial-control','owner-final-close-uncertain','broker-dies-after-ready','owner-extra-argv','owner-env','direct-credentials','direct-wrong-stop','direct-short-stop','direct-long-stop','direct-queued-rights','owner-dies-after-fork','duplicate-ready','duplicate-report','drop-report','wrong-report-context','stop-report','stop-owner-ready']
 if len(sys.argv)>3:
  selected=set(sys.argv[3].split(','));assert selected<=set(cases);cases=[x for x in cases if x in selected]
 previous=ctypes.c_int();assert LIB.prctl(37,ctypes.byref(previous),0,0,0)==0 and LIB.prctl(36,1,0,0,0)==0
 try:
  for case in cases:
   initial=set(os.listdir('/proc/self/fd'));owned=[];sockets=[];tr=None;p=None;row=dict(name=case,runtime_qualified=False);whole=time.monotonic()+12
   def own(fd):owned.append(fd);return fd
   def drop(fd):os.close(fd);owned.remove(fd)
   def image(path):
    fd=own(os.memfd_create('startup-fixture-image',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10));b=path.read_bytes();assert os.write(fd,b)==len(b);os.fchmod(fd,0o700);fcntl.fcntl(fd,fcntl.F_ADD_SEALS,0x2f);return fd
   try:
    direct=case.startswith('direct-') or case=='partial-control';d=work/case;d.mkdir();client_image=image(binaries['client']);broker_image=image(binaries['broker']);straypath=d/'stray.lock';stray=own(os.open(straypath,os.O_RDONLY|os.O_CREAT|os.O_CLOEXEC,0o600));fcntl.flock(stray,fcntl.LOCK_SH)
    roles={3:broker_image,4:client_image};args=['mercury-pristine-owner'];env={};peer=None;sent=False;messages=[];rights_reader=None
    if direct:
     peer,ctl=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);sockets.extend((peer,ctl));peer.setblocking(False);ctl.setblocking(False);roles={3:ctl.fileno(),4:client_image}
     if case=='direct-credentials':ctl.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
     start=time.monotonic_ns()+(-2_000_000_000 if case=='direct-expired' else 2_000_000_000 if case=='direct-future' else 0);ctx=bytearray(record(start))
     if case=='direct-reserved':ctx[168]=1
     if case=='direct-zero-id':ctx[16:48]=bytes(32)
     if case=='direct-wrong-end':struct.pack_into('<Q',ctx,152,start+2_000_000_000)
     context=ctx.hex()
     if case=='direct-short-argv':context=context[:-1]
     if case=='direct-long-argv':context+='0'
     if case=='direct-nonhex':context='X'+context[1:]
     args=['mercury-startup-fixture',context]
     if case=='direct-extra-argv':args+=['extra']
     if case=='direct-env':env={'FIXTURE_UNEXPECTED':'1'}
     if case=='direct-extra7':roles[7]=stray
    elif case=='owner-extra-argv':args+=['extra']
    elif case=='owner-env':env={'FIXTURE_UNEXPECTED':'1'}
    elif case.startswith('owner-extra'):roles[100 if '100' in case else int(case[-1])]=stray
    p=launch(binaries['broker' if direct else 'owner'],args,roles,env,d,lower=case.endswith('-limit'));drop(stray);drop(client_image);drop(broker_image)
    if direct:ctl.close()
    tr=Trace(p,case,symbols,'broker' if direct else 'owner');tr.keeper_path=d/'startup-keeper';row['initial_fds']=tr.entry;check(case+'/initial-set',tr.entry==sorted(roles),tr.entry)
    if any(k not in (3,4) for k in roles):check(case+'/extra-lock-held',not free_lock(straypath))
    while (not tr.done or case=='owner-dies-after-fork' and tr.pids) and time.monotonic()<whole:
     if direct:
      msg=recv(peer)
      if msg and not msg.get('eof'):
       messages.append({k:v for k,v in msg.items() if k!='context'})
       if msg['kind']==1 and not sent:
        stop=packet(bytes(ctx),2);fds=[]
        if case in ('direct-rights','direct-truncated-rights','partial-control','direct-queued-rights'):
         rr,ww=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK);own(rr);own(ww);rights_reader=rr;fds=[ww]*(32 if case=='direct-truncated-rights' else 1)
         if case=='direct-queued-rights':
          queued=own(os.open(straypath,os.O_RDONLY|os.O_CLOEXEC));fcntl.flock(queued,fcntl.LOCK_SH);fds.append(queued)
        if case=='direct-wrong-stop':stop=bytearray(stop);stop[16]=1
        if case=='direct-short-stop':stop=stop[:-1]
        if case=='direct-long-stop':stop+=b'X'
        assert peer.sendmsg([stop],[(1,1,array.array('i',fds))] if fds else [],socket.MSG_DONTWAIT|socket.MSG_NOSIGNAL)==len(stop)
        if case=='direct-duplicate-stop':assert peer.send(stop)==320
        if fds:drop(ww)
        if case=='direct-queued-rights':drop(queued)
        sent=True
     if case=='direct-queued-rights' and sent and tr.held and not row.get('queued_hold_observed'):
      row['queued_hold_observed']=True;check(case+'/queue-holds-uninstalled-rights',not eof(rights_reader) and not free_lock(straypath))
     tr.pump();time.sleep(.0002)
    check(case+'/native-completed',tr.done,p.returncode)
    calls=[x for x in tr.events if x['event']=='call'];forks=[x for x in calls if x['nr']==57];execs=[x for x in calls if x['nr']==322]
    if case=='owner-dies-after-fork':
     check(case+'/owner-death-observed',p.returncode==-9 and tr.owner is None and tr.changed)
     check(case+'/child-effects-observed',len(forks)==1 and len(tr.children)==1 and not tr.pids)
    elif not direct:
     o=tr.owner;check(case+'/owner-record-present',o is not None);row['owner']=o
     if o:
      check(case+'/one-use-latches',(o['consumed']==o['reentry_refused']==(0 if case in ('owner-extra-argv','owner-env') else 1)) and o['fork_attempted']<=1 and len(forks)<=1,o)
      if case not in ('owner-extra-argv','owner-env'):check(case+'/same-original-ends',o['end']==o['start']+1_000_000_000 and o['cleanup_end']==o['start']+10_000_000_000)
      if case=='ordinary':check(case+'/ordinary-ready-collected',o['ready']==o['report']==o['child_collected']==1 and o['action_outcome']==o['cleanup_outcome']==o['wait_status']==0,o)
      elif case in ('bad-stop','owner-final-close-uncertain','broker-dies-after-ready','duplicate-ready','duplicate-report','drop-report','wrong-report-context','stop-report'):check(case+'/cleanup-rejection-preserved',o['ready']==1 and o['cleanup_outcome']!=0,o)
      elif case=='collect-denied':check(case+'/unresolved-collection',o['cleanup_outcome']==10 and o['child_collected']==0,o)
      elif case=='short-ready':check(case+'/short-send-preserves-earlier-effects',o['fork_created']==1 and o['child_collected']==1,o)
      else:check(case+'/startup-refused',o['action_outcome']!=0 and o['ready']==0,o)
      if case.startswith('owner-extra') or case in ('owner-env','owner-view-denied','stop-initial-scan','stop-final-close'):check(case+'/no-fork',not forks and o['fork_created']==0)
      if case=='exec-denied':check(case+'/denied-exec-child-known',o['fork_created']==o['child_collected']==1 and o['wait_status']==126*256 and o['ready']==o['report']==0,o)
      if case=='parent-close-uncertain':check(case+'/parent-close-uncertainty',o['close_attempted']==7 and o['closed']!=7 and o['action_outcome']==7,o)
      if case in ('broker-view-denied','broker-close-uncertain'):check(case+'/detailed-inventory',o['report']==1 and o['broker_inventory']==(2 if case=='broker-view-denied' else 8),o)
      if o['ready']:check(case+'/parent-copy-barrier',o['closed']==o['close_attempted']==7)
      if o['fork_created'] and case!='collect-denied':check(case+'/native-child-collected',o['child_collected']==1,o)
     check(case+'/actual-fork-set',all(len(x['fds'])==4 and x['previous']==228 for x in forks),forks)
     check(case+'/actual-preexec-set',all(x['fds']==[0,3,4] for x in execs),execs)
     check(case+'/actual-owner-steady-set',all(len(x['fds'])==1 for x in calls if x['role']=='owner' and x['nr']==47 and not x['ready_already']))
     check(case+'/one-pair-attempt',sum(x['nr']==53 for x in calls)<=1)
     if case in ('stop-fork-entry','stop-prescrub','stop-exec-entry','stop-exec-exit','stop-broker-scan','stop-ready'):
      check(case+'/child-self-timeout',o is not None and o['wait_status']==124*256,o)
      check(case+'/timeout-cleanup-settled',o is not None and o['child_collected']==1 and o['cleanup_outcome']==0,o)
      exits={x['pid']:x['at'] for x in tr.events if x['event']=='exit'}
      check(case+'/self-exit-before-deferred-kill',all(exits.get(x['child'],2**64)<=x['at'] for x in tr.events if x['event']=='cleanup-kill-resumed'))
     if case in ('stop-exec-entry','stop-exec-exit'):check(case+'/actual-late-exec',any(x['event']=='exec' for x in tr.events))
     if case=='owner-final-close-uncertain':
      terminal=next(x for x in calls if x['nr']==231 and x['role']=='owner');check(case+'/remaining-known-keeper-closed',terminal['fds']==[0],terminal['fds'])
     if case in ('ordinary','owner-final-close-uncertain','broker-dies-after-ready'):
      check(case+'/actual-keeper-held',any(x.get('keeper_held') for x in tr.events));check(case+'/actual-keeper-released',free_lock(d/'startup-keeper'))
     if case=='ordinary':check(case+'/nonvacuous-native-path',len(forks)==len(execs)==1 and any(x['event']=='exec' for x in tr.events))
    else:
     b=tr.broker[-1] if tr.broker else None;row['broker']=b;check(case+'/broker-record-present',b is not None)
     if b:
      if case=='direct-ordinary':check(case+'/ordinary-control-exchange',b['ready_sent']==b['stop_received']==b['report_sent']==1 and b['outcome']==0,b)
      else:check(case+'/direct-refusal',b['outcome']!=0,b)
      if case in ('direct-rights','direct-truncated-rights','partial-control','direct-queued-rights'):
       check(case+'/received-rights-release',rights_reader is not None and eof(rights_reader));received=[x for x in tr.events if x['event']=='return' and x.get('rights')]
       check(case+'/actual-installed-rights',len(received)==1 and len(received[0]['rights'])==(16 if case=='direct-truncated-rights' else 2 if case=='direct-queued-rights' else 1),received)
       if received and case!='partial-control':
        check(case+'/known-rights-closed-once',all(sum(x['event']=='call' and x['pid']==received[0]['pid'] and x['nr']==3 and x['args'][0]==fd and x['at']>received[0]['at'] for x in tr.events)==1 for fd in received[0]['rights']))
       if case=='direct-truncated-rights':check(case+'/actual-control-truncation',len(received)==1 and bool(received[0]['flags']&socket.MSG_CTRUNC))
      if case=='direct-queued-rights':check(case+'/bounded-lifetime-hold-observed',row.get('queued_hold_observed'))
      if case=='partial-control':check(case+'/unparseable-control-unresolved',b['outcome']==10 and tr.changed,b)
      if case=='partial-control' and received:
       check(case+'/unknown-rights-no-new-work',not any(x['event']=='call' and x['at']>received[0]['at'] and x['nr'] in (46,47,53,57,72,257) for x in tr.events))
     check(case+'/direct-no-children',not forks and not execs)
    if case.startswith('stop-') or case in ('owner-view-denied','fork-denied','exec-denied','parent-close-uncertain','broker-view-denied','broker-close-uncertain','collect-denied','drop-ready','bad-ready','wrong-ready-context','short-ready','bad-stop','partial-control','owner-final-close-uncertain','broker-dies-after-ready','direct-queued-rights','duplicate-ready','duplicate-report','drop-report','wrong-report-context','owner-dies-after-fork'):check(case+'/fault-exercised',tr.changed)
    check(case+'/broker-entry-exact-two',all(x['fds']==[3,4] for x in tr.events if x['event']=='exec'))
    check(case+'/no-stdio-writes',not any(x['nr'] in (1,20) for x in calls))
    domains={'owner':{3,5,46,47,53,57,61,62,72,73,138,217,228,231,257,271},'stub':{3,72,228,231,292,322},'broker':{3,5,46,47,55,72,138,217,228,231,257,271}}
    check(case+'/role-syscall-domains',all(x['nr'] in domains[x['role']] for x in calls),[x for x in calls if x['nr'] not in domains[x['role']]])
    check(case+'/extra-lock-released',free_lock(straypath));row.update(messages=messages,trace=tr.events,rc=p.returncode)
   except Exception as exc:
    check(case+'/completed',False,repr(exc));row['error']=repr(exc);import traceback;row['traceback']=traceback.format_exc()
   finally:
    if tr:
     for pid in list(tr.pids):
      try:os.kill(pid,signal.SIGKILL)
      except ProcessLookupError:pass
     until=time.monotonic()+2
     while tr.pids and time.monotonic()<until:tr.pump();time.sleep(.0002)
     row['trace']=tr.events;tr.close()
    elif p is not None and p.returncode is None:
     try:os.kill(p.pid,signal.SIGKILL);_,st=os.waitpid(p.pid,0);p.returncode=os.waitstatus_to_exitcode(st)
     except (ProcessLookupError,ChildProcessError):pass
    for s in sockets:s.close()
    for fd in reversed(owned):os.close(fd)
    reaped=0;clean=False
    for _ in range(1000):
     try:pid,status=os.waitpid(-1,os.WNOHANG)
     except ChildProcessError:clean=True;break
     if pid:reaped+=1
     else:time.sleep(.001)
    check(case+'/owned-processes-collected',p is not None and p.returncode is not None and clean)
    check(case+'/parent-fds-restored',set(os.listdir('/proc/self/fd'))==initial)
    row.update(collected=p is not None and p.returncode is not None,children_collected=clean,orphan_reaps=reaped);observations.append(row)
 finally:assert LIB.prctl(36,previous.value,0,0,0)==0
def codec_cases(work,profile,flags,env):
 # Independent table-driven Python expectation versus the compiled C parser.
 probe=work/'codec.c';binary=work/'codec'
 probe.write_text('#include "retention-startup-profile.h"\nint startup_entry(const mr_u64 *s) { unsigned char p[320]; unsigned n=0; (void)s; while(n<320) { long r=st_raw(0,0,(long)(p+n),320-n,0,0,0); if(r<=0)return 2; n+=(unsigned)r; } return st_packet_valid(p) ? 0 : 1; }\n')
 built=run(['/usr/bin/gcc',*flags,'-I',N,'-I',F,'-I',work,F/'retention-startup-entry.S',N/'retention-client-core.c',probe,'-o',binary],env);check('codec/build',built['rc']==0,built)
 if E:(E/'codec-probe.c').write_bytes(probe.read_bytes())
 if built['rc']:return
 def valid(data):
  if len(data)!=profile['packet_size']:return False
  start,action,cleanup=struct.unpack_from('<QQQ',data,144);maximum=2**64-1
  if data[:8]!=profile['record_magic'].encode() or struct.unpack_from('<II',data,8)!=(profile['record_size'],profile['record_version']):return False
  if any(not any(data[o:o+32]) for o in (16,48,80,112)) or not start or action!=min(maximum,start+profile['startup_cap_ns']) or cleanup!=min(maximum,start+profile['cleanup_cap_ns']) or any(data[168:256]) or any(data[288:]):return False
  kind,stage,outcome,inventory,effects,observed=struct.unpack_from('<IIIIQQ',data,256)
  rule=next((x for x in profile['kinds'] if x['value']==kind),None)
  if rule is None or outcome>=len(profile['outcomes']) or effects&~rule['permitted_effect_mask']:return False
  if any(effects&(1<<a) and not effects&(1<<b) for a,b in profile['effect_implications']):return False
  if kind!=3:
   return stage==rule['stage'] and outcome==rule['outcome'] and inventory==rule['inventory_outcome'] and effects==rule['exact_effects'] and (kind!=1 or start<=observed<action)
  sr=next((x for x in rule['stage_rules'] if x['stage']==stage),None)
  if sr is None or inventory not in sr['inventory'] or effects&~sr['effect_mask'] or effects&sr['required_effects']!=sr['required_effects']:return False
  if sr['exact_effects'] is not None and effects!=sr['exact_effects']:return False
  if (inventory==0)!=bool(effects&(1<<rule['inventory_success_iff_effect_bit'])):return False
  close=rule['inventory_close_outcome']
  if inventory==close['value'] and (any(not effects&(1<<b) for b in close['required_bits']) or any(effects&(1<<b) for b in close['forbidden_bits'])):return False
  if not outcome and (stage!=rule['success']['stage'] or inventory!=rule['success']['inventory_outcome'] or effects!=rule['success']['effects']):return False
  return bool(observed or outcome==3)
 def message(kind,stage,outcome,inventory,effects,observed=2_000_000_001):return record(2_000_000_000)+struct.pack('<IIIIQQ',kind,stage,outcome,inventory,effects,observed)+bytes(32)
 seeds={'ready':message(1,4,0,0,127),'stop':message(2,0,0,0xffffffff,0),'success':message(3,5,0,0,127),'entry-failure':message(3,1,1,0xffffffff,0),'scan-failure':message(3,2,5,2,1),'close-failure':message(3,2,7,8,7),'flag-failure':message(3,3,6,0,31),'ready-failure':message(3,4,2,0,127),'stop-failure':message(3,5,8,0,127)}
 cases=dict(seeds)
 for name,base in seeds.items():
  for offset in (0,8,12,168,288):
   p=bytearray(base);p[offset]^=1;cases[name+'-field-'+str(offset)]=bytes(p)
  for offset in (16,48,80,112):
   p=bytearray(base);p[offset:offset+32]=bytes(32);cases[name+'-zero-'+str(offset)]=bytes(p)
 for bits in range(128):cases['effects-'+str(bits)]=message(3,2,5,0 if bits&16 else 2,bits)
 for stage in range(7):
  for inventory in (0,8,9,10,0xffffffff):cases[f'stage-{stage}-inventory-{inventory}']=message(3,stage,5,inventory,0 if stage==1 else 7 if inventory==8 else 31 if stage==2 else 127)
 for outcome in range(12):cases['outcome-'+str(outcome)]=message(3,5,outcome,0,127)
 for kind in (0,4,0xffffffff):cases['kind-'+str(kind)]=message(kind,4,0,0,127)
 for offset in (144,152,160):
  p=bytearray(seeds['ready']);struct.pack_into('<Q',p,offset,0);cases['zero-time-'+str(offset)]=bytes(p)
 for now in (0,1_999_999_999,2_000_000_000,2_999_999_999,3_000_000_000):cases['ready-time-'+str(now)]=message(1,4,0,0,127,now)
 for outcome in (0,2,3):cases['report-zero-clock-'+str(outcome)]=message(3,5,outcome,0,127,0)
 p=bytearray(seeds['stop']);struct.pack_into('<QQQ',p,144,2**64-2,2**64-1,2**64-1);cases['saturated-ends']=bytes(p)
 for name,data in cases.items():
  expected=valid(data);row=run([binary],env,data=data);check('codec/'+name,row['rc']==(0 if expected else 1) and not row['stdout'] and not row['stderr'],row)
  codec_records.append(dict(name=name,packet=data.hex(),expected_valid=expected,pid=row['pid'],rc=row['rc'],collected=row['collected']))
 if E:(E/'codec-records.json').write_text(json.dumps(codec_records,indent=2)+'\n')
names=['retention-startup-entry.S','retention-startup-profile.h','retention-startup-profile.json','retention-startup-owner.c','retention-startup-broker.c']
missing=[n for n in names if not (F/n).is_file()];check('native-startup-fixture-sources-present',not missing,missing)
if not missing and platform.system()=='Linux' and platform.machine()=='x86_64':
 with tempfile.TemporaryDirectory(prefix='mercury-startup-fixture-') as td:
  W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir();env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
  row=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'normal-build'],env);check('normal-build',row['rc']==0,row)
  if row['rc']==0:
   manifest=json.loads((W/'normal-build/manifest.json').read_text());check('normal-unavailable-unchanged',manifest['production_entry']=='unavailable' and manifest['builds'][0]['bytes']==9280 and manifest['builds'][0]['sha256']=='3df966ae7aee2e7a4bd941b7e54029c6d24cf34f3ba14b7902bcfc5756eca628')
   profile=json.loads((F/'retention-startup-profile.json').read_text());table=W/'startup-table.h';rules=profile['kinds'][2]['stage_rules'];table.write_text('static const unsigned st_stage_masks[6]={0,'+','.join(str(x['effect_mask']) for x in rules)+'};\nstatic const unsigned st_stage_required[6]={0,'+','.join(str(x['required_effects']) for x in rules)+'};\n')
   normal=next((W/'normal-build').rglob('retention-client'))
   binaries={'client':normal};symbols={};builds=[]
   for role in ('broker','owner'):
    if role=='owner':
     identity=b'G'*32+b'O'*32+hashlib.sha256(binaries['broker'].read_bytes()).digest()+hashlib.sha256(normal.read_bytes()).digest();(W/'startup-owner-context.h').write_text('static const unsigned char startup_identity[128]={'+','.join(str(b) for b in identity)+'};\n')
    binary=W/role;row=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',W,F/'retention-startup-entry.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',F/('retention-startup-'+role+'.c'),'-o',binary],env);check(role+'/build',row['rc']==0,row)
    if row['rc']!=0:break
    binaries[role]=binary;nm=run(['/usr/bin/nm','-g',binary],env);symbol='startup_'+role+'_observation';symbols[role]=int(next(x.split()[0] for x in nm['stdout'].splitlines() if x.split()[-1]==symbol),16)
    spec=importlib.util.spec_from_file_location('builder',N/'build-retention-client.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);elf=module.inspect_elf(binary);undefined=run(['/usr/bin/nm','-u',binary],env);check(role+'/closed-static-image',undefined['rc']==0 and not undefined['stdout'] and not undefined['stderr'] and not elf['runtime_dependencies'])
    builds.append(dict(role=role,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),bytes=binary.stat().st_size,profile=elf))
   if E:
    (E/'normal-build.json').write_text(json.dumps(manifest,indent=2)+'\n');(E/'fixture-builds.json').write_text(json.dumps(builds,indent=2)+'\n');(E/'generated-table.h').write_bytes(table.read_bytes())
    if (W/'startup-owner-context.h').exists():(E/'owner-context.h').write_bytes((W/'startup-owner-context.h').read_bytes())
   if len(binaries)==3:
    codec_cases(W,profile,manifest['flags'],env)
    execute_cases(W,binaries,symbols)
 temp_root=td
else:temp_root=None
result=dict(passed=passed,failed=failed,cases=len(observations),codec_cases=len(codec_records),helpers=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=temp_root,temporary_root_removed=temp_root is None or not Path(temp_root).exists(),runtime_qualified=False)
if E:
 (E/'observations.json').write_text(json.dumps(observations,indent=2)+'\n');(E/'helpers.json').write_text(json.dumps(helpers,indent=2)+'\n');(E/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
