"""Disconnected native startup/job composition. No production authority oracle."""
from pathlib import Path
import array,ast,ctypes,fcntl,hashlib,importlib.util,json,os,platform,signal,socket,struct,subprocess,sys,tempfile,time,types
R=Path(sys.argv[1]).resolve();N=R/'packaging/native';F=R/'tests/fixtures';E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
passed=failed=0;helpers=[];observations=[]
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[:1200],flush=True)
# Reuse only the accepted harness's pure process/ptrace utility definitions.
# Its entry, builds, cases and top-level environment code are never executed.
base=dict(__name__='startup_test_utilities',helpers=helpers)
module=ast.parse((F/'retention-startup.py').read_text());wanted={'pt','readmem','putbyte','fdset','free_lock','launch','eof','run'}
exec(compile(ast.Module(body=[n for n in module.body if isinstance(n,(ast.Import,ast.ImportFrom)) or isinstance(n,ast.FunctionDef) and n.name in wanted],type_ignores=[]),str(F/'retention-startup.py'),'exec'),base)
LIB=ctypes.CDLL(None,use_errno=True);LIB.ptrace.restype=ctypes.c_long;LIB.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p];base['LIB']=LIB
pt,readmem,putbyte,fdset,free_lock,launch,eof,run=[base[n] for n in ('pt','readmem','putbyte','fdset','free_lock','launch','eof','run')]
HEADER=['version','phase','jobs_started','overall','cleanup','directory_acquired','sigchld_ok','finished']
JOB=['start','end','sequence','phase','action','cleanup','resources_attempted','resources_ready','offered','handle_received','closed','scrubbed','attached','registered','proceeded','request_bytes','request_eof','reply_bytes','reply_eof','exit_observed','terminal','terminal_outcome','wait_status','child_pid','handle_close_attempted','handle_closed','final_now','close_attempts','closed_fds','input_fd','server_fd','lifetime_fd']
def observation(data):
 words=struct.unpack('<72Q',data);return dict(zip(HEADER,words[:8]))|{'jobs':[dict(zip(JOB,words[8+i*32:40+i*32])) for i in range(2)]}
def putword(pid,address,value):pt(5,pid,address,value&((1<<64)-1))
def putbytes(pid,address,data):
 for offset in range(0,len(data),8):pt(5,pid,address+offset,int.from_bytes(data[offset:offset+8].ljust(8,b'\0'),'little'))
class Trace:
 def __init__(self,p,case,symbols,d):
  self.p=p;self.case=case;self.symbols=symbols;self.d=d;self.pids={p.pid};self.roles={p.pid:'owner'};self.pidfds={};self.events=[];self.last={};self.inject={};self.held={};self.deferred={};self.restore={};self.peer_injection={};self.envelope=None;self.changed=False;self.owner=None;self.startup=None;self.broker=None;self.worker=None;self.calls={};self.execs={};self.keep_seen=False
  got,status=os.waitpid(p.pid,0);assert got==p.pid and os.WIFSTOPPED(status);self.initial=fdset(p.pid);pt(0x4200,p.pid,0,1|2|0x10|0x100000);pt(24,p.pid)
 def hold(self,pid,cut,seconds=1.05):self.held[pid]=time.monotonic()+seconds;self.changed=True;self.events.append(dict(event='delay',pid=pid,cut=cut,at=time.monotonic_ns()))
 def pump(self):
  exited={x['pid'] for x in self.events if x['event']=='exit'}
  for pid,child in list(self.deferred.items()):
   if child in exited:
    try:pt(24,pid)
    except ProcessLookupError:pass
    del self.deferred[pid];self.events.append(dict(event='cleanup-kill-resumed',pid=pid,child=child,at=time.monotonic_ns()))
  for pid,until in list(self.held.items()):
   if time.monotonic()>=until:
    try:pt(24,pid)
    except ProcessLookupError:pass
    del self.held[pid]
  for pid in list(self.pids):
   try:got,status=os.waitpid(pid,os.WNOHANG|0x40000000)
   except ChildProcessError:continue
   if not got:continue
   if os.WIFEXITED(status) or os.WIFSIGNALED(status):
    self.events.append(dict(event='exit',pid=pid,role=self.roles[pid],status=status,at=time.monotonic_ns()));self.pids.remove(pid);self.held.pop(pid,None)
    if pid==self.p.pid:self.p.returncode=os.waitstatus_to_exitcode(status)
    continue
   try:self.stop(pid,status)
   except ProcessLookupError:self.events.append(dict(event='trace-exit-race',pid=pid))
 def stop(self,pid,status):
  role=self.roles[pid];event=status>>16
  if event==1:
   child=ctypes.c_ulonglong();pt(0x4201,pid,0,ctypes.addressof(child));child=child.value;self.pids.add(child);self.roles[child]='startup-stub' if role=='owner' else 'job-stub';self.pidfds[child]=os.pidfd_open(child)
   if role=='owner':self.broker=child
   else:self.worker=child
   self.events.append(dict(event='fork',pid=pid,child=child,role=role,at=time.monotonic_ns()));pt(24,pid);return
  if event==4:
   self.roles[pid]='broker' if role=='startup-stub' else 'client';self.events.append(dict(event='exec',pid=pid,role=self.roles[pid],fds=fdset(pid),at=time.monotonic_ns()));self.execs[pid]=self.roles[pid]
   if self.case=='late-client-entry' and self.roles[pid]=='client' and not self.changed:self.hold(pid,'client-exec');return
   pt(24,pid);return
  sig=os.WSTOPSIG(status)
  if sig==signal.SIGSTOP and role in ('startup-stub','job-stub'):
   self.events.append(dict(event='prescrub',pid=pid,role=role,fds=fdset(pid),at=time.monotonic_ns()))
   if self.case=='late-job-scrub' and role=='job-stub' and not self.changed:self.hold(pid,'job-scrub');return
   pt(24,pid);return
  if sig!=signal.SIGTRAP|0x80:pt(24,pid,0,0 if sig==signal.SIGTRAP else sig);return
  info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,pid,88,ctypes.addressof(info));pt(12,pid,0,ctypes.addressof(regs));nr=regs[15];enter=info[0]==1;args=[regs[i] for i in (14,13,12,7,9,8)];kind=None;length=None;address=None
  if nr==46:
   msg=readmem(pid,args[1],56);iov=struct.unpack_from('<Q',msg,16)[0];address,length=struct.unpack('<QQ',readmem(pid,iov,16));kind=struct.unpack('<I',readmem(pid,address+(256 if length==320 else 384),4))[0] if length in (320,448) else None
  if enter:
   row=dict(event='call',pid=pid,role=role,nr=nr,args=args,at=time.monotonic_ns());self.calls[pid]=row
   if nr in (57,322,434):row.update(fds=fdset(pid),previous=self.last.get(pid))
   if role=='broker' and nr==57:
    targets=[os.readlink(f'/proc/{self.p.pid}/fd/{fd}') for fd in fdset(self.p.pid)]
    row['owner_locks']={Path(t).name:dict(copies=targets.count(t),held=not free_lock(Path(t))) for t in targets if Path(t).name in ('job-1.lock','job-2.lock')}
   if role=='broker' and nr==46 and kind==3 and length==448:row['fds']=fdset(pid)
   if nr==257:
    try:row['path']=readmem(pid,args[1],24).split(b'\0')[0].decode()
    except UnicodeDecodeError:row['path']='nontext'
   if nr in (0,1,3,44,46,47,72,73,138,424):
    try:row['fd_target']=os.readlink(f'/proc/{pid}/fd/{args[0]}')
    except OSError:row['fd_target']='absent'
   if kind is not None:
    row.update(kind=kind,length=length,packet=readmem(pid,address,length).hex())
    if role=='owner' and kind==1 and length==448:self.envelope=bytes.fromhex(row['packet'])[:384]
   if nr==231:
    row['fds']=fdset(pid)
    if role=='owner':
     self.owner=observation(readmem(pid,self.symbols['owner'],576));row['record']=self.owner
     words=struct.unpack('<20I4Q4I',readmem(pid,self.symbols['startup'],128));row['startup']=dict(child_collected=words[9],cleanup=words[13],child_pid=words[16],wait_status=words[17],start=words[20],cleanup_end=words[22],final_now=words[23])
   self.events.append(row);self.last[pid]=nr
   if role=='broker' and nr==62 and self.case in ('late-job-exec','late-client-entry','late-job-scrub','prequeued-reply','late-reply-client') and not any(x['event']=='exit' and x['pid']==args[0] for x in self.events):
    self.deferred[pid]=args[0];self.events.append(dict(event='cleanup-kill-deferred',pid=pid,child=args[0],at=time.monotonic_ns()));return
   if not self.changed:
    cut=None
    if self.case in ('idle-second','expired-between-jobs') and role=='owner' and nr==228:
     o=observation(readmem(pid,self.symbols['owner'],576))
     if o['jobs'][0]['final_now'] and not o['jobs'][1]['start']:cut='between-jobs'
    if self.case=='late-keeper' and role=='owner' and nr==73:cut='keeper-lock'
    if self.case=='late-reply-client' and role=='client' and nr==47:cut='client-before-reply-read'
    if self.case=='late-handle-close' and role=='broker' and nr==3 and row.get('fd_target')=='anon_inode:[pidfd]':cut='handle-close'
    if self.case=='late-handle-send' and role=='broker' and nr==46 and kind==11:cut='handle-send'
    if self.case=='late-job-exec' and role=='job-stub' and nr==322:cut='job-exec'
    if self.case=='late-attachment' and role=='owner' and nr==46 and kind==5:cut='attachment'
    if self.case=='late-owner-terminal' and role=='broker' and nr==46 and kind==9:cut='terminal'
    if cut:self.hold(pid,cut,10.05 if self.case=='expired-between-jobs' else 1.05);return
    fault=None
    if self.case=='pidfd-denied' and role=='broker' and nr==434:fault=-13
    if self.case=='broker-sigchld-denied' and role=='broker' and nr==13:fault=-13
    if self.case=='pidfs-denied' and role=='owner' and nr==138 and row.get('fd_target')=='anon_inode:[pidfd]':fault=-13
    if self.case=='pidfd-shape-denied' and role=='owner' and nr==424:fault=-9
    if self.case=='job-exec-denied' and role=='job-stub' and nr==322:fault=-13
    if self.case=='job-collect-denied' and role=='broker' and nr==61:fault=-5
    if self.case in ('handle-close-uncertain','handle-close-retained') and role=='broker' and nr==3:
     try:target=os.readlink(f'/proc/{pid}/fd/{args[0]}')
     except OSError:target=''
     if target=='anon_inode:[pidfd]':fault=-4 if self.case=='handle-close-uncertain' else 0
    if self.case=='owner-handle-close-uncertain' and role=='owner' and nr==3:
     try:target=os.readlink(f'/proc/{pid}/fd/{args[0]}')
     except OSError:target=''
     if target=='anon_inode:[pidfd]':fault=-4
    if self.case=='empty-request' and role=='client' and nr==44:fault=256
    dropped={'drop-offer':2,'drop-handle':11,'drop-closed':3,'drop-scrub':4}
    if self.case in dropped and nr==46 and length==448 and kind==dropped[self.case] and role in ('broker','job-stub'):fault=448
    if fault is not None:
     self.inject[pid]=fault;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;self.events.append(dict(event='fault',pid=pid,nr=nr,value=fault))
    if self.case in ('short-control','long-control') and role=='broker' and kind==11:
     putword(pid,iov+8,447 if self.case=='short-control' else 449);self.changed=True
    if self.case in ('wrong-generation','wrong-digest','wrong-sequence') and role=='owner' and kind==1 and length==448:
     offset={'wrong-generation':16,'wrong-digest':80,'wrong-sequence':120}[self.case];putbyte(pid,address+offset,255);self.changed=True
    if self.case=='wrong-handle-pid' and role=='broker' and kind==11:putbyte(pid,address+392,(readmem(pid,address+392,1)[0]+1)&255);self.changed=True
    if self.case=='wrong-control-family' and role=='broker' and kind==11:putbyte(pid,address+3,ord('S'));self.changed=True
    if self.case=='reserved-control' and role=='broker' and kind==11:putbyte(pid,address+416,1);self.changed=True
    if self.case=='wrong-handle-type' and role=='broker' and kind==11:
     control=struct.unpack_from('<Q',readmem(pid,args[1],56),32)[0];putword(pid,control+16,4);self.changed=True
    if self.case in ('truncated-handle-rights','extra-handle-rights','zero-handle-rights') and role=='broker' and kind==11:
     msg=readmem(pid,args[1],56);control=struct.unpack_from('<Q',msg,32)[0];right=struct.unpack('<i',readmem(pid,control+16,4))[0];scratch=regs[19]-512
     number=32 if self.case=='truncated-handle-rights' else 2 if self.case=='extra-handle-rights' else 0
     payload=struct.pack('<Qii',16+4*number,1,1)+struct.pack('<'+str(number)+'i',*([right]*number));putbytes(pid,scratch,payload);putword(pid,args[1]+32,scratch);putword(pid,args[1]+40,len(payload) if number else 0);self.changed=True
    if self.case=='foreign-pidfd' and role=='broker' and nr==434:
     regs[14]=pid;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['injected_pidfd_target']=pid
    if self.case=='wrong-request' and role=='client' and nr==44:putbyte(pid,args[1]+16,255);self.changed=True
    if self.case in ('short-request','long-request') and role=='client' and nr==44:
     regs[12]=128 if self.case=='short-request' else 257;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['injected_request_length']=regs[12]
     if self.case=='short-request':self.inject[pid]=256
    if self.case=='stream-rights' and role=='client' and nr==44:
     scratch=regs[19]-512;putbytes(pid,scratch,struct.pack('<QQ',args[1],256));putbytes(pid,scratch+32,struct.pack('<Qiii4x',20,1,1,5));putbytes(pid,scratch+64,struct.pack('<QI4xQQQQI4x',0,0,scratch,1,scratch+32,24,0))
     regs[15]=46;regs[13]=scratch+64;regs[12]=64|16384;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['injected_stream_sendmsg']=True
    if self.case=='prequeued-reply' and role=='owner' and nr==47:
     o=observation(readmem(pid,self.symbols['owner'],576));j=o['jobs'][0]
     if j['registered'] and args[0]==j['server_fd']:
      # Send a matching reply and EOF before the native peer reads the request,
      # then resume that original read. This is an explicit peer-oracle fault.
      reply=bytearray(self.envelope[128:]);reply[:8]=b'MRCR0001';struct.pack_into('<I',reply,12,0);scratch=regs[19]-512;putbytes(pid,scratch,reply)
      self.peer_injection[pid]=('send',list(regs),args[0]);regs[15]=44;regs[13]=scratch;regs[12]=256;regs[7]=64|16384;regs[9]=regs[8]=0;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['injected_prequeued_reply']=True
    if self.case=='registration-refused' and role=='owner' and nr==46 and kind==5:putword(pid,self.symbols['registration'],0);self.changed=True
    if self.case=='broker-death-active' and role=='owner' and nr==46 and kind==5:os.kill(self.broker,signal.SIGKILL);self.changed=True
    if self.case=='owner-death-active' and role=='owner' and nr==46 and kind==5:os.kill(pid,signal.SIGKILL);self.changed=True;return
    if self.case=='worker-death' and role=='owner' and nr==46 and kind==5:os.kill(self.worker,signal.SIGKILL);self.changed=True
  else:
   value=ctypes.c_longlong(regs[10]).value
   if pid in self.peer_injection:
    stage,original,fd=self.peer_injection[pid];self.events.append(dict(event='injected-peer-'+stage,pid=pid,value=value,at=time.monotonic_ns()))
    for i,v in enumerate(original):regs[i]=v
    regs[16]-=2
    if stage=='send':
     regs[10]=48;regs[14]=fd;regs[13]=1;regs[12]=regs[7]=regs[9]=regs[8]=0;self.peer_injection[pid]=('shutdown',original,fd)
    else:regs[10]=47;del self.peer_injection[pid]
    pt(13,pid,0,ctypes.addressof(regs));pt(24,pid);return
   if pid in self.restore:
    original=self.restore.pop(pid)
    for i,v in enumerate(original):regs[i]=v
    pt(13,pid,0,ctypes.addressof(regs));self.events.append(dict(event='cwd-injection-return',pid=pid,value=value));pt(24,pid);return
   if pid in self.inject:value=self.inject.pop(pid);regs[10]=value&((1<<64)-1);pt(13,pid,0,ctypes.addressof(regs))
   row=dict(event='return',pid=pid,role=role,nr=nr,value=value,at=time.monotonic_ns())
   if nr==47 and value>=0:
    msg=readmem(pid,args[1],56);ptr,size=struct.unpack_from('<QQ',msg,32)
    if value in (320,448):
     iovptr=struct.unpack_from('<Q',msg,16)[0];dataptr=struct.unpack('<Q',readmem(pid,iovptr,8))[0];packet=readmem(pid,dataptr,value);row.update(length=value,kind=struct.unpack_from('<I',packet,256 if value==320 else 384)[0],packet=packet.hex())
     if self.case=='late-handle-receipt' and role=='owner' and value==448 and row['kind']==11 and not self.changed:
      self.events.append(row);self.hold(pid,'handle-receipt');return
    row['flags']=struct.unpack_from('<I',msg,48)[0];rights=[]
    if 0<size<=80:
     data=readmem(pid,ptr,size);off=0
     while off+16<=len(data):
      length2,level,typ=struct.unpack_from('<Qii',data,off)
      if length2<16 or length2>len(data)-off:break
      if level==1 and typ==1:rights.extend(struct.unpack_from('<'+'i'*((length2-16)//4),data,off+16))
      off+=(length2+7)&~7
    row['rights']=rights;row['targets']=[os.readlink(f'/proc/{pid}/fd/{fd}') for fd in rights]
    if self.case=='partial-control' and role=='owner' and rights and not self.changed:putword(pid,args[1]+40,4);row['injected_control_size']=4;self.changed=True
   if nr==61 and value>0:row['wait_status']=struct.unpack('<I',readmem(pid,args[1],4))[0]
   if nr==271 and role=='owner' and args[1] and value>0:
    row['poll']=[dict(zip(('fd','events','revents'),struct.unpack('<ihh',readmem(pid,args[0]+i*8,8)))) for i in range(min(args[1],3))]
   if nr==13 and role in ('owner','broker') and value==0 and not self.changed:
    if self.case==('owner-sigchld-ignore' if role=='owner' else 'broker-sigchld-ignore'):putword(pid,args[2],1);self.changed=True
    if self.case=='broker-nocldwait' and role=='broker':putword(pid,args[2]+8,2);self.changed=True
   if nr==73 and role=='owner' and value==0:
    row['lock_held']=not free_lock(Path(os.readlink(f'/proc/{pid}/fd/{args[0]}')))
   if self.case in ('directory-renamed','directory-cwd-change') and role=='owner' and nr==257 and value>=0 and self.calls[pid].get('path')=='.' and not self.changed:
    self.d.rename(self.d.with_name(self.d.name+'-moved'));self.d.mkdir();self.changed=True;row['directory_renamed']=True
    if self.case=='directory-cwd-change':
     self.restore[pid]=list(regs);scratch=regs[19]-512;putbytes(pid,scratch,str(self.d).encode()+b'\0');regs[16]-=2;regs[10]=80;regs[14]=scratch;pt(13,pid,0,ctypes.addressof(regs));row['injected_chdir']=True
   duplicates={'duplicate-handle':11,'duplicate-terminal':9,'duplicate-stop':2,'duplicate-report':3,'duplicate-proceed':7}
   expected_len=320 if self.case in ('duplicate-stop','duplicate-report') else 448
   if self.case in duplicates and nr==46 and kind==duplicates[self.case] and length==expected_len and value==length and not self.changed:
    regs[16]-=2;regs[10]=46;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['repeat_send']=True
   self.events.append(row)
  pt(24,pid)
 def close(self):
  for fd in self.pidfds.values():os.close(fd)
def exercise(work,binaries,symbols):
 cases=['ordinary','idle-second','directory-renamed','pidfd-denied','pidfs-denied','pidfd-shape-denied','job-exec-denied','job-collect-denied','handle-close-uncertain','drop-offer','drop-handle','drop-closed','drop-scrub','wrong-handle-pid','wrong-control-family','reserved-control','registration-refused','broker-death-active','owner-death-active','worker-death','partial-control','owner-sigchld-ignore','broker-sigchld-ignore','late-handle-send','late-job-exec','late-client-entry','late-job-scrub','late-attachment','late-owner-terminal','duplicate-handle','duplicate-terminal','duplicate-stop','duplicate-report','duplicate-proceed','directory-cwd-change','broker-nocldwait','broker-sigchld-denied','blocked-sigchld','wrong-handle-type','truncated-handle-rights','foreign-pidfd','handle-close-retained','owner-handle-close-uncertain','empty-request','short-request','long-request','wrong-request','stream-rights','expired-between-jobs','prequeued-reply','late-keeper','late-reply-client','late-handle-close','short-control','long-control','wrong-generation','wrong-digest','wrong-sequence','late-handle-receipt','extra-handle-rights','zero-handle-rights']
 if len(sys.argv)>3:
  selected=set(sys.argv[3].split(','));assert selected<=set(cases);cases=[c for c in cases if c in selected]
 previous=ctypes.c_int();assert LIB.prctl(37,ctypes.byref(previous),0,0,0)==0 and LIB.prctl(36,1,0,0,0)==0
 try:
  for case in cases:
   initial=set(os.listdir('/proc/self/fd'));d=work/case;d.mkdir();owned=[];tr=None;p=None;row=dict(name=case,runtime_qualified=False);deadline=time.monotonic()+12
   try:
    roles={}
    for slot,role in ((3,'broker'),(4,'client')):
     fd=os.memfd_create('joined-'+role,os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10);owned.append(fd);body=binaries[role].read_bytes();assert os.write(fd,body)==len(body);os.fchmod(fd,0o700);fcntl.fcntl(fd,fcntl.F_ADD_SEALS,47);roles[slot]=fd
    mask=signal.pthread_sigmask(signal.SIG_BLOCK,{signal.SIGCHLD}) if case=='blocked-sigchld' else None
    try:p=launch(binaries['owner'],['mercury-pristine-owner'],roles,{},d)
    finally:
     if mask is not None:signal.pthread_sigmask(signal.SIG_SETMASK,mask)
    for fd in owned:os.close(fd)
    owned=[];tr=Trace(p,case,symbols,d);check(case+'/initial-exact-two',tr.initial==[3,4])
    while tr.pids and time.monotonic()<deadline:tr.pump();time.sleep(.00015)
    check(case+'/native-completed',not tr.pids,p.returncode);o=tr.owner;row['owner']=o;row['rc']=p.returncode
    if case=='owner-death-active':check(case+'/owner-death-no-invented-record',p.returncode==-9 and o is None)
    else:
     check(case+'/owner-record',o is not None)
     if o:
      good=case in ('ordinary','idle-second','directory-renamed','directory-cwd-change','blocked-sigchld')
      check(case+'/result',p.returncode==0 and o['overall']==o['cleanup']==0 and o['jobs_started']==2 if good else p.returncode!=0 and (o['overall']!=0 or o['cleanup']!=0),o)
      if good:
       for i,j in enumerate(o['jobs']):
        check(case+f'/job-{i+1}-complete',j['action']==j['cleanup']==j['terminal_outcome']==j['wait_status']==0 and all(j[k]==1 for k in ('offered','handle_received','closed','scrubbed','attached','registered','proceeded','request_eof','reply_eof','exit_observed','terminal','handle_close_attempted','handle_closed')) and j['request_bytes']==j['reply_bytes']==256 and j['start']<j['final_now']<j['end'],j)
       check(case+'/separate-original-starts',o['jobs'][1]['start']>o['jobs'][0]['final_now'])
      elif case not in ('duplicate-stop','duplicate-report','expired-between-jobs'):check(case+'/no-second-job-after-failure',o['jobs_started']<=1,o)
      if case=='expired-between-jobs':check(case+'/expired-second-no-resources',o['overall']==2 and o['jobs'][1]['resources_attempted']==0,o)
      if case in ('empty-request','short-request','long-request','wrong-request','stream-rights'):check(case+'/no-reply-to-invalid-request',o['jobs'][0]['reply_bytes']==0,o)
      if case=='foreign-pidfd':check(case+'/shape-is-not-job-identity',o['jobs'][0]['handle_received']==1 and o['jobs'][0]['proceeded']==1 and o['overall']==2,o)
      if case=='owner-handle-close-uncertain':check(case+'/owner-handle-uncertainty',o['jobs'][0]['handle_close_attempted']==1 and o['jobs'][0]['handle_closed']==0 and o['jobs'][0]['cleanup']==7,o)
      if case=='prequeued-reply':check(case+'/matching-reply-is-not-peer-decision',o['jobs'][0]['wait_status']==0 and o['jobs'][0]['reply_bytes']==0 and o['overall']!=0 and any(x['event']=='injected-peer-send' and x['value']==256 for x in tr.events),o)
      if case=='late-owner-terminal':check(case+'/late-zero-status-preserved',o['overall']==2 and o['jobs'][0]['terminal']==1 and o['jobs'][0]['wait_status']==0,o)
      if case.startswith('late-'):check(case+'/late-overall-timeout',o['overall']==2,o)
      if case=='late-reply-client':check(case+'/timely-reply-still-times-out',o['jobs'][0]['reply_bytes']==256 and o['jobs'][0]['reply_eof']==1 and o['jobs'][0]['wait_status']==124*256,o)
      if case in ('late-job-exec','late-client-entry','late-job-scrub'):
       check(case+'/native-worker-self-timeout',o['jobs'][0]['wait_status']==124*256,o)
       if case!='late-job-scrub':check(case+'/actual-late-client-exec',any(x['event']=='exec' and x['role']=='client' for x in tr.events))
    calls=[x for x in tr.events if x['event']=='call'];forks=[x for x in calls if x['nr']==57];execs=[x for x in calls if x['nr']==322]
    good=case in ('ordinary','idle-second','directory-renamed','directory-cwd-change','blocked-sigchld')
    allowed={'owner':{0,1,3,5,13,44,46,47,48,53,57,61,62,72,73,138,217,228,231,257,271,293,319,424},'startup-stub':{3,72,228,231,292,322},'broker':{3,5,13,46,47,53,55,57,61,62,72,138,217,228,231,257,271,434},'job-stub':{3,5,17,46,47,55,72,228,231,271,292,322},'client':{3,5,17,44,47,48,55,72,138,217,228,231,257,271}}
    injected=lambda x:case=='directory-cwd-change' and x['role']=='owner' and x['nr']==80
    check(case+'/per-role-call-domains',all(x['nr'] in allowed[x['role']] or injected(x) for x in calls))
    closed=[x for x in calls if x['role']=='broker' and x.get('kind')==3 and x.get('length')==448]
    check(case+'/closed-exact-two',all(x['fds']==[3,4] for x in closed),closed)
    received=[x for x in tr.events if x['event']=='return' and x['role']=='owner' and x['nr']==47 and x.get('length')==448]
    attaches=[x for x in calls if x['role']=='owner' and x.get('kind')==5]
    check(case+'/attachment-after-four-receipts',all(all(any(r['at']<a['at'] and r.get('kind')==k and r['packet'][:768]==a['packet'][:768] for r in received) for k in (2,11,3,4)) for a in attaches))
    if case in ('drop-offer','drop-handle','drop-closed','drop-scrub','pidfd-denied','pidfs-denied','pidfd-shape-denied','wrong-handle-pid','wrong-handle-type','truncated-handle-rights','handle-close-retained','short-control','long-control','wrong-generation','wrong-digest','wrong-sequence','extra-handle-rights','zero-handle-rights'):
     check(case+'/no-attachments',not attaches)
    if good:
     check(case+'/native-startup-child-collected',any(x['role']=='owner' and x['nr']==231 and x['startup']['child_collected']==1 and x['startup']['cleanup']==x['startup']['wait_status']==0 for x in calls))
     check(case+'/owner-final-no-fds',any(x['role']=='owner' and x['nr']==231 and x['fds']==[] for x in calls))
     startup_ready=[x for x in tr.events if x['event']=='return' and x['role']=='owner' and x.get('length')==320 and x.get('kind')==1]
     directory=[x for x in calls if x['role']=='owner' and x['nr']==257 and x.get('path')=='.']
     check(case+'/directory-after-ready',len(directory)==len(startup_ready)==1 and directory[0]['at']>startup_ready[0]['at'])
     bf=[x for x in forks if x['role']=='broker']
     check(case+'/keepers-through-second-fork',len(bf)==2 and bf[1]['owner_locks']=={'job-1.lock':{'copies':1,'held':True},'job-2.lock':{'copies':2,'held':True}},bf)
     for i,j in enumerate(o['jobs']):
      collects=[x for x in calls if x['role']=='owner' and x.get('kind')==8 and struct.unpack_from('<Q',bytes.fromhex(x['packet']),120)[0]==i+1]
      handles=[x for x in received if x.get('kind')==11 and struct.unpack_from('<Q',bytes.fromhex(x['packet']),120)[0]==i+1]
      observed=bool(collects and handles) and any(x['event']=='return' and x['role']=='owner' and x['nr']==271 and handles[0]['at']<x['at']<collects[0]['at'] and any(p['fd']==handles[0]['rights'][0] and p['revents']&1 for p in x.get('poll',[])) for x in tr.events)
      check(case+f'/job-{i+1}-pidfd-readiness-before-collect',observed)
      check(case+f'/job-{i+1}-actual-worker-wait',any(x['event']=='return' and x['role']=='broker' and x['nr']==61 and x['value']==j['child_pid'] and x['wait_status']==j['wait_status'] for x in tr.events))
    if case=='truncated-handle-rights':
     truncated=[x for x in tr.events if x['event']=='return' and x['role']=='owner' and x['nr']==47 and x.get('flags',0)&8]
     check(case+'/actual-truncated-rights',len(truncated)==1 and len(truncated[0]['rights'])==16)
     check(case+'/parsed-rights-close-once',bool(truncated) and all(sum(c['role']=='owner' and c['nr']==3 and c['args'][0]==fd and c['at']>truncated[0]['at'] for c in calls)==1 for fd in truncated[0]['rights']))
    if case in ('owner-sigchld-ignore','broker-sigchld-ignore','broker-nocldwait','broker-sigchld-denied'):
     check(case+'/no-jobs-with-unsafe-reaper',not any(x['role']=='broker' for x in forks))
    if case=='partial-control':
     bad=[x for x in tr.events if x.get('injected_control_size')==4]
     check(case+'/unknown-rights-stop-dispatch',len(bad)==1 and not any(x['role']=='owner' and x['at']>bad[0]['at'] and x['nr'] in (0,1,44,46,47,48,53,57,257,293,319,424) for x in calls))
    check(case+'/owner-one-fork',sum(x['role']=='owner' for x in forks)<=1)
    check(case+'/exact-fork-sets',all(x['fds']==[0,1,3,4] and x['previous']==228 for x in forks),forks)
    check(case+'/exact-preexec-sets',all(x['fds']==([0,3,4] if x['role']=='startup-stub' else [0,3,4,5,6]) for x in execs),execs)
    check(case+'/exact-entry-sets',all(x['fds']==([3,4] if x['role']=='broker' else [3,4,5,6]) for x in tr.events if x['event']=='exec'))
    check(case+'/owner-no-worker-pid-lookup',not any(x['role']=='owner' and x['nr']==434 for x in calls))
    check(case+'/owner-signal-zero-only',all(x['args'][1]==0 for x in calls if x['role']=='owner' and x['nr']==424))
    check(case+'/write-only-owned-input',all('memfd:joined-input' in x.get('fd_target','') for x in calls if x['nr']==1))
    leaf=[x for x in calls if x['role']=='owner' and x['nr']==257 and x.get('path','').startswith('job-')]
    check(case+'/owned-directory-leaf-opens',all(x['args'][0] not in (0xffffffffffffff9c,2**64-100) and '/' not in x['path'] for x in leaf))
    if case=='ordinary':
     reads=[x for x in calls if x['role']=='owner' and x['nr']==0 and x.get('fd_target','').startswith('pipe:')]
     check(case+'/actual-lifetime-eof',len(reads)==2 and sum(x['event']=='return' and x['role']=='owner' and x['nr']==0 and x['value']==0 for x in tr.events)==2,reads)
    if case=='late-keeper':check(case+'/no-allocation-after-expiry',len(leaf)==1,leaf)
    if case in ('ordinary','idle-second','directory-renamed','directory-cwd-change','blocked-sigchld'):check(case+'/nonvacuous-composition',len(forks)==len(execs)==3 and len(leaf)==4 and sum(x['nr']==434 and x['role']=='broker' for x in calls)==2)
    if case in ('directory-renamed','directory-cwd-change'):check(case+'/renamed-directory-retained',not list(d.iterdir()) and len(list(d.with_name(d.name+'-moved').glob('job-*.lock')))==2)
    if case=='directory-cwd-change':check(case+'/actual-changed-cwd',any(x['event']=='cwd-injection-return' and x['value']==0 for x in tr.events))
    if case not in ('ordinary','blocked-sigchld'):check(case+'/fault-exercised',tr.changed)
    roots=[d,d.with_name(d.name+'-moved')]
    for root in roots:
     if root.exists():
      for f in root.glob('job-*.lock'):check(case+'/keeper-release/'+f.name,free_lock(f))
    row['trace']=tr.events
   except Exception as exc:
    import traceback
    check(case+'/completed',False,repr(exc));row.update(error=repr(exc),traceback=traceback.format_exc())
   finally:
    if tr:
     for pid in list(tr.pids):
      try:os.kill(pid,signal.SIGKILL)
      except ProcessLookupError:pass
     until=time.monotonic()+2
     while tr.pids and time.monotonic()<until:tr.pump();time.sleep(.0002)
     tr.close();row['trace']=tr.events
    elif p is not None:
     try:os.kill(p.pid,signal.SIGKILL);_,status=os.waitpid(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
     except (ProcessLookupError,ChildProcessError):pass
    for fd in owned:os.close(fd)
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
def codec(work,manifest,env):
 source=work/'joined-codec.c';binary=work/'joined-codec'
 source.write_text(r'''#include "retention-integration-profile.h"
int retention_entry(void) {
 unsigned char frame[456];unsigned family=0,wanted=99;mr_size off=0;long n;
 while(off<sizeof frame) {n=lt_raw(0,0,(long)(frame+off),sizeof frame-off,0,0,0);if(n<=0)return 64;off+=(mr_size)n;}
 if(lt_u32(frame)>448 || ji_packet_check(frame+8,lt_u32(frame),lt_u32(frame+4),&family,&wanted))return 65;
 return (int)wanted;
}
''')
 row=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',source,'-o',binary],env);check('joined-codec/build',row['rc']==0,row)
 if row['rc']:return
 records=[];start=100;end=1000000100
 startup=bytearray(320);startup[:8]=b'MRSB0001';struct.pack_into('<II',startup,8,256,1);startup[16:144]=b's'*128;struct.pack_into('<QQQ',startup,144,start,end,10000000100)
 job=bytearray(448);job[:8]=b'MRTL0001';struct.pack_into('<II',job,8,384,1);job[16:112]=b'j'*96;struct.pack_into('<QQ',job,112,start,1);job[128:136]=b'MRCV0001';struct.pack_into('<II',job,136,256,1);job[144:368]=b'r'*224;struct.pack_into('<QQ',job,368,10000000100,end)
 seeds=[]
 for kind in (1,2,3):
  p=bytearray(startup);struct.pack_into('<IIIIQQ',p,256,kind,4 if kind==1 else 5 if kind==3 else 0,0,0xffffffff if kind==2 else 0,0 if kind==2 else 127,101);seeds.append(('startup-'+str(kind),p,{2:{1},3:{5}}.get(kind,set()),0))
 rights={2:1,5:4,11:1};effects={2:15,3:63,9:127,11:31}
 phases={1:{1},2:{3,4},3:{3,4},8:{2},9:{4},10:{3,4},11:{3,4}}
 for kind in range(1,12):
  p=bytearray(job);struct.pack_into('<IIIIQQ',p,384,kind,8 if kind==10 else 0,123 if kind in (2,9,11) else 0,0,101,effects.get(kind,0));seeds.append(('job-'+str(kind),p,phases.get(kind,set()),rights.get(kind,0)))
 def case(name,p,phase,expected):
  frame=struct.pack('<II',len(p),phase)+bytes(p).ljust(448,b'\0');row=run([binary],env,data=frame);check('joined-codec/'+name,row['rc']==expected,row);records.append(dict(name=name,phase=phase,bytes=len(p),expected=expected,actual=row['rc']))
 for name,p,allowed,wanted in seeds:
  for phase in range(7):case(name+'/phase-'+str(phase),p,phase,wanted if phase in allowed else 65)
  if allowed:
   phase=min(allowed)
   for length in (0,1,len(p)-1,len(p)+1):
    if length<=448:case(name+'/length-'+str(length),(p+b'x')[:length],phase,65)
   for offset in (0,7,8,12,len(p)-1):
    q=bytearray(p);q[offset]^=255;case(name+'/mutate-'+str(offset),q,phase,65)
 handle=seeds[-1][1]
 for offset,values,width in [(384,[0,12,0xffffffff],4),(388,[1,10,11],4),(392,[0,0x80000000,0xffffffff],4),(396,[1,256],4),(400,[0,99,end,end+1],8),(408,[0,15,63,127],8)]:
  for value in values:
   q=bytearray(handle);struct.pack_into('<I' if width==4 else '<Q',q,offset,value);case('handle-field-'+str(offset)+'-'+str(value),q,3,65)
 for offset in range(416,448):
  q=bytearray(handle);q[offset]=1;case('handle-reserved-'+str(offset),q,3,65)
 if E:(E/'codec.json').write_text(json.dumps(records,indent=2)+'\n')
names=['retention-startup-body.h','retention-job-body.h','retention-integration-profile.h','retention-integration-profile.json','retention-integration-owner.c','retention-integration-broker.c']
missing=[n for n in names if not (F/n).is_file()];check('joined-native-sources-present',not missing,missing);td=None
if not missing and platform.system()=='Linux' and platform.machine()=='x86_64':
 with tempfile.TemporaryDirectory(prefix='mercury-joined-fixture-') as td:
  W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir();env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
  row=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'normal'],env);check('normal-build',row['rc']==0,row)
  if row['rc']==0:
   m=json.loads((W/'normal/manifest.json').read_text());check('normal-unavailable-unchanged',m['production_entry']=='unavailable' and m['builds'][0]['bytes']==9280 and m['builds'][0]['sha256']=='3df966ae7aee2e7a4bd941b7e54029c6d24cf34f3ba14b7902bcfc5756eca628')
   s=json.loads((F/'retention-startup-profile.json').read_text());rules=s['kinds'][2]['stage_rules'];(W/'startup-table.h').write_text('static const unsigned st_stage_masks[6]={0,'+','.join(str(x['effect_mask']) for x in rules)+'};\nstatic const unsigned st_stage_required[6]={0,'+','.join(str(x['required_effects']) for x in rules)+'};\n')
   l=json.loads((F/'retention-launch-profile.json').read_text());(W/'retention-launch-table.h').write_text('static const unsigned lt_rights[11]={0,'+','.join(str(x['rights']) for x in l['kinds'])+'};\nstatic const unsigned lt_masks[11]={0,'+','.join(str(x['allowed_effect_mask']) for x in l['kinds'])+'};\nstatic const int lt_exact[11]={0,'+','.join(str(x['exact_effects'] if x['exact_effects'] is not None else -1) for x in l['kinds'])+'};\n')
   binaries={};symbols={};builds=[]
   spec=importlib.util.spec_from_file_location('native_builder',N/'build-retention-client.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
   for role in ('client','broker','owner'):
    if role=='owner':
     identity=b'G'*32+b'O'*32+hashlib.sha256(binaries['broker'].read_bytes()).digest()+hashlib.sha256(binaries['client'].read_bytes()).digest();(W/'startup-owner-context.h').write_text('static const unsigned char startup_identity[128]={'+','.join(str(b) for b in identity)+'};\n')
    entry=N/'start-linux-x86_64.S' if role=='client' else F/'retention-startup-entry.S';source=F/('retention-launch-client.c' if role=='client' else 'retention-integration-'+role+'.c');binary=W/role
    row=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',W,entry,N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env);check(role+'/build',row['rc']==0,row)
    if row['rc']:break
    binaries[role]=binary;undefined=run(['/usr/bin/nm','-u',binary],env);elf=builder.inspect_elf(binary);check(role+'/closed-static-image',not undefined['stdout'] and undefined['rc']==0 and not elf['runtime_dependencies']);symbols_row=run(['/usr/bin/nm','-g',binary],env)
    if role=='owner':
     for key,name in [('owner','integration_observation'),('registration','integration_registration'),('startup','startup_owner_observation')]:symbols[key]=int(next(x.split()[0] for x in symbols_row['stdout'].splitlines() if x.split()[-1]==name),16)
    builds.append(dict(role=role,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),bytes=binary.stat().st_size,profile=elf))
   if E:
    (E/'normal-build.json').write_text(json.dumps(m,indent=2)+'\n');(E/'fixture-builds.json').write_text(json.dumps(builds,indent=2)+'\n')
    for n in ('startup-table.h','retention-launch-table.h','startup-owner-context.h'):
     if (W/n).exists():(E/n).write_bytes((W/n).read_bytes())
   if len(binaries)==3:
    codec(W,m,env);exercise(W,binaries,symbols)
result=dict(passed=passed,failed=failed,cases=len(observations),helpers=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=td,temporary_root_removed=td is None or not Path(td).exists(),runtime_qualified=False)
if E:
 for n,value in [('result',result),('helpers',helpers),('observations',observations)]:(E/(n+'.json')).write_text(json.dumps(value,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
