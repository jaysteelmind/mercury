"""Bounded disconnected concurrent native jobs. Registration is a fixture oracle."""
from pathlib import Path
import ast,ctypes,fcntl,hashlib,importlib.util,json,os,platform,signal,struct,subprocess,sys,tempfile,time
R=Path(sys.argv[1]).resolve();N=R/'packaging/native';F=R/'tests/fixtures';E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
passed=failed=0;helpers=[];observations=[]
def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[:1000],flush=True)
base=dict(__name__='startup_test_utilities',helpers=helpers);module=ast.parse((F/'retention-startup.py').read_text());wanted={'pt','readmem','putbyte','fdset','free_lock','launch','run'}
exec(compile(ast.Module(body=[n for n in module.body if isinstance(n,(ast.Import,ast.ImportFrom)) or isinstance(n,ast.FunctionDef) and n.name in wanted],type_ignores=[]),str(F/'retention-startup.py'),'exec'),base)
LIB=ctypes.CDLL(None,use_errno=True);LIB.ptrace.restype=ctypes.c_long;LIB.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p];base['LIB']=LIB
pt,readmem,putbyte,fdset,free_lock,launch,run=[base[n] for n in ('pt','readmem','putbyte','fdset','free_lock','launch','run')]
H=['version','phase','jobs_started','overall','cleanup','directory_acquired','sigchld_ok','finished','turns','no_action_turns','poll_calls','peak_poll_roles','poison','stop_new','consumed_records','capacity_refusals']
J=['start','end','sequence','phase','action','cleanup','resources_attempted','resources_ready','offered','handle_received','closed','scrubbed','attached','registered','proceeded','request_bytes','request_eof','reply_bytes','reply_eof','exit_observed','terminal','terminal_outcome','wait_status','child_pid','handle_close_attempted','handle_closed','final_now','close_attempts','closed_fds','input_fd','server_fd','lifetime_fd','state','collect_sent','lifetime_eof','preparation_steps','peer_calls','bootstrap_calls','control_calls','oracle']
def observation(data):
 words=struct.unpack('<136Q',data);return dict(zip(H,words[:16]))|{'jobs':[dict(zip(J,words[16+i*40:56+i*40])) for i in range(3)]}
def putword(pid,address,value):pt(5,pid,address,value&((1<<64)-1))
def putbytes(pid,address,data):
 for off in range(0,len(data),8):putword(pid,address+off,int.from_bytes(data[off:off+8].ljust(8,b'\0'),'little'))
class Trace:
 def __init__(self,p,case,symbols,d):
  self.schedule_mode='capacity_full' if case in ('capacity-full','capacity-replay') else 'ordinary'
  self.p=p;self.case=case;self.symbols=symbols;self.d=d;self.pids={p.pid};self.roles={p.pid:'owner'};self.seq={p.pid:0};self.pidfds={};self.events=[];self.held={};self.deferred={};self.inject={};self.calls={};self.last={};self.changed=False;self.owner=None;self.next_child=0;self.handles={};self.peaks={};self.startup_peak=0;self.overlap_peak=0;self.got_collect_a=False;self.broker=None;self.envelopes={};self.faulted=False;self.restore={};self.kill_deferred={};self.poll_faults=0;self.terminal_a=False;self.eof_a=False;self.delayed_b=False;self.held_a=False;self.held_b=False
  got,status=os.waitpid(p.pid,0);assert got==p.pid and os.WIFSTOPPED(status);self.initial=fdset(p.pid);pt(0x4200,p.pid,0,1|2|0x10|0x100000)
  putword(p.pid,symbols['schedule'],1 if case in ('capacity-full','capacity-replay') else 0)
  if case=='registration-refused':putword(p.pid,symbols['registration'],0)
  pt(24,p.pid)
 def hold(self,pid,cut,seconds):
  self.held[pid]=time.monotonic()+seconds;self.changed=True;self.events.append(dict(event='delay',pid=pid,cut=cut,at=time.monotonic_ns()))
 def pump(self):
  for pid,until in list(self.held.items()):
   if time.monotonic()>=until:
    try:pt(24,pid)
    except ProcessLookupError:pass
    del self.held[pid];self.events.append(dict(event='resumed',pid=pid,at=time.monotonic_ns()))
  for pid,condition in list(self.deferred.items()):
   if condition=='collect-a' and self.got_collect_a or condition=='eof-a' and self.eof_a:
    pt(24,pid);del self.deferred[pid];self.events.append(dict(event='deferred-resumed',pid=pid,condition=condition,at=time.monotonic_ns()))
  for pid,child in list(self.kill_deferred.items()):
   if any(x['event']=='exit' and x['pid']==child for x in self.events):
    pt(24,pid);del self.kill_deferred[pid]
  for pid in list(self.pids):
   try:got,status=os.waitpid(pid,os.WNOHANG|0x40000000)
   except ChildProcessError:continue
   if not got:continue
   if os.WIFEXITED(status) or os.WIFSIGNALED(status):
    self.events.append(dict(event='exit',pid=pid,role=self.roles[pid],sequence=self.seq[pid],status=status,at=time.monotonic_ns()));self.pids.remove(pid);self.held.pop(pid,None)
    if pid==self.p.pid:self.p.returncode=os.waitstatus_to_exitcode(status)
    continue
   try:self.stop(pid,status)
   except ProcessLookupError:self.events.append(dict(event='trace-exit-race',pid=pid))
 def stop(self,pid,status):
  role=self.roles[pid];event=status>>16
  if event==1:
   child=ctypes.c_ulonglong();pt(0x4201,pid,0,ctypes.addressof(child));child=child.value;self.pids.add(child);self.roles[child]='startup-stub' if role=='owner' else 'job-stub';self.seq[child]=0 if role=='owner' else self.next_child;self.pidfds[child]=os.pidfd_open(child)
   if role=='owner':self.broker=child
   self.events.append(dict(event='fork',pid=pid,child=child,role=role,sequence=self.seq[child],at=time.monotonic_ns()));pt(24,pid);return
  if event==4:
   self.roles[pid]='broker' if role=='startup-stub' else 'client';role=self.roles[pid];self.events.append(dict(event='exec',pid=pid,role=role,sequence=self.seq[pid],fds=fdset(pid),at=time.monotonic_ns()))
   held=(self.case in ('ordinary','stalled-b') and self.seq[pid]==2) or (self.case=='collect-b-first' and self.seq[pid]==1) or (self.case in ('capacity-full','capacity-replay') and self.seq[pid] in (1,2))
   if role=='client' and self.case=='late-A-fresh-B' and self.seq[pid]==2:
    self.held_b=True;end=struct.unpack_from('<Q',self.envelopes[1],112)[0]+1000000000;self.hold(pid,'B-still-live-at-A-expiry',max(0,(end+120000000-time.monotonic_ns())/1e9));return
   if role=='client' and held:self.hold(pid,'client-overlap',.25);return
   pt(24,pid);return
  sig=os.WSTOPSIG(status)
  if sig==signal.SIGSTOP and role in ('startup-stub','job-stub'):
   self.events.append(dict(event='prescrub',pid=pid,role=role,sequence=self.seq[pid],fds=fdset(pid),at=time.monotonic_ns()))
   if self.case=='queued-A-stopped-B' and role=='job-stub' and self.seq[pid]==2:self.deferred[pid]='eof-a';return
   pt(24,pid);return
  if sig!=signal.SIGTRAP|0x80:pt(24,pid,0,0 if sig==signal.SIGTRAP else sig);return
  info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,pid,88,ctypes.addressof(info));pt(12,pid,0,ctypes.addressof(regs));nr=regs[15];enter=info[0]==1;args=[regs[i] for i in (14,13,12,7,9,8)];fds=fdset(pid);self.peaks[role]=max(self.peaks.get(role,0),len(fds));kind=None;length=None;address=None;seq=self.seq[pid]
  if role=='owner' and not self.owner:
   o=observation(readmem(pid,self.symbols['owner'],1088))
   if not o['directory_acquired']:self.startup_peak=max(self.startup_peak,len(fds))
   if o['jobs'][0]['collect_sent'] and not o['jobs'][0]['terminal'] and 0<o['jobs'][1]['preparation_steps']<20:self.overlap_peak=max(self.overlap_peak,len(fds))
  if nr==46:
   msg=readmem(pid,args[1],56);iov=struct.unpack_from('<Q',msg,16)[0];address,length=struct.unpack('<QQ',readmem(pid,iov,16))
   if length in (320,448):kind=struct.unpack('<I',readmem(pid,address+(256 if length==320 else 384),4))[0];seq=struct.unpack('<Q',readmem(pid,address+120,8))[0] if length==448 else 0
  if enter:
   row=dict(event='call',pid=pid,role=role,nr=nr,args=args,sequence=seq,fds=fds,at=time.monotonic_ns(),registration_authority='fixture_oracle',schedule_authority='fixture_oracle',schedule_mode=self.schedule_mode);self.calls[pid]=row
   if role=='broker' and nr in (57,434):row['sequence']=self.next_child
   if nr==57:
    row['previous']=self.last.get(pid)
    if role=='broker':
     targets=[os.readlink(f'/proc/{self.p.pid}/fd/{fd}') for fd in fdset(self.p.pid)]
     row['keeper_copies']={Path(t).name:dict(copies=targets.count(t),held=not free_lock(Path(t))) for t in targets if Path(t).name.startswith('job-')}
   if role=='owner' and kind==1 and length==448:self.envelopes[seq]=readmem(pid,address,448)
   if kind is not None:row.update(kind=kind,length=length,packet=readmem(pid,address,length).hex())
   if nr in (0,1,3,44,46,47,72,73,138,424):
    try:row['fd_target']=os.readlink(f'/proc/{pid}/fd/{args[0]}')
    except OSError:row['fd_target']='absent'
   if nr==257:
    try:row['path']=readmem(pid,args[1],24).split(b'\0')[0].decode()
    except UnicodeDecodeError:row['path']='nontext'
   if nr==271 and role=='owner':
    row['poll']=[dict(zip(('fd','events','revents'),struct.unpack('<ihh',readmem(pid,args[0]+i*8,8)))) for i in range(min(args[1],8))];row['owner']=o
   if nr==231:
    if role=='owner':self.owner=observation(readmem(pid,self.symbols['owner'],1088));row['record']=self.owner
    if role=='broker':row['record']=list(struct.unpack('<32Q',readmem(pid,self.symbols['broker'],256)))
   self.events.append(row);self.last[pid]=nr
   if role=='owner' and kind==8 and seq==1:self.got_collect_a=True
   if self.case=='delayed-terminal' and role=='job-stub' and kind==4 and seq==2 and not self.got_collect_a:self.deferred[pid]='collect-a';return
   if self.case=='delayed-terminal' and role=='broker' and kind==9 and seq==1 and not self.changed:self.hold(pid,'terminal-A',.2);return
   fault=None
   if self.case=='pidfd-denied-b' and role=='broker' and nr==434 and self.next_child==2:fault=-13
   if self.case=='collect-denied-a' and role=='broker' and nr==61 and not self.changed:fault=-5
   if self.case=='drop-closed-a' and role=='broker' and kind==3 and seq==1:fault=448
   if self.case=='retained-handle-b' and role=='broker' and nr==3 and row.get('fd_target')=='anon_inode:[pidfd]' and self.next_child==2:fault=0
   if fault is not None and not self.changed:self.inject[pid]=fault;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.changed=True;row['fault']=fault
   if self.case=='wrong-request-b' and role=='client' and seq==2 and nr==44 and not self.changed:putbyte(pid,args[1]+16,255);self.changed=True
   if self.case=='crossed-handle-b' and role=='broker' and kind==11 and seq==2 and not self.changed:putbyte(pid,address+48,1);self.changed=True
   if self.case=='owner-death' and role=='owner' and kind==5 and seq==2 and not self.changed:os.kill(pid,signal.SIGKILL);self.changed=True;return
   if self.case=='broker-death' and role=='owner' and kind==5 and seq==2 and not self.changed:os.kill(self.broker,signal.SIGKILL);self.changed=True
   if self.case=='queued-A-stopped-B' and role=='job-stub' and seq==1 and nr==47 and not self.faulted:
    self.deferred[pid]='never';return
   if self.case in ('late-client-reply','late-A-fresh-B') and role=='broker' and nr==62 and not any(x['event']=='exit' and x['pid']==args[0] for x in self.events):self.kill_deferred[pid]=args[0];return
   if self.case=='late-A-fresh-B':
    if role=='owner' and nr==228 and o['jobs_started']==1 and o['jobs'][0]['closed'] and not self.delayed_b:self.delayed_b=True;self.hold(pid,'later-original-B-start',.25);return
    if role=='client' and seq==1 and nr==47 and not self.held_a:
     self.held_a=True;self.faulted=True;end=struct.unpack_from('<Q',self.envelopes[1],112)[0]+1000000000;self.hold(pid,'A-reply-after-own-end',max(0,(end+30000000-time.monotonic_ns())/1e9));return
   if not self.faulted:
    if self.case=='crossed-scrub-B' and role=='job-stub' and seq==2 and kind==4:putbyte(pid,address+48,255);self.faulted=True;row['crossed_scrub']=True
    if self.case=='foreign-handle-B' and role=='broker' and nr==434 and self.next_child==2:regs[14]=pid;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;row['foreign_pidfd_target']=pid
    if self.case=='attachment-close-uncertain' and role=='owner' and nr==3 and o['jobs'][0]['attached'] and args[0]==o['jobs'][0]['input_fd']:
     self.inject[pid]=-4;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;row['uncertain_attachment_close']=True
    if self.case=='late-client-reply' and role=='client' and seq==1 and nr==47:self.faulted=True;self.hold(pid,'reply-after-end',1.05);return
    if self.case=='late-terminal-A' and role=='broker' and kind==9 and seq==1:self.faulted=True;self.hold(pid,'terminal-after-end',1.05);return
    if self.case=='worker-death-B' and role=='job-stub' and seq==2 and nr==47:os.kill(pid,signal.SIGKILL);self.faulted=True;return
    if self.case in ('wrong-generation-B','wrong-digest-B','sequence-four','duplicate-job-id') and role=='owner' and kind==1 and seq==2:
     offset={'wrong-generation-B':16,'wrong-digest-B':80,'sequence-four':120,'duplicate-job-id':48}[self.case]
     if self.case=='duplicate-job-id':putbytes(pid,address+48,self.envelopes[1][48:80])
     else:putbyte(pid,address+offset,4 if self.case=='sequence-four' else 255)
     self.faulted=True;row['mutated_envelope']=True
    if self.case in ('short-handle','long-handle','wrong-handle-pid','reserved-handle','wrong-handle-type','extra-handle-rights','truncated-handle-rights','zero-handle-rights') and role=='broker' and kind==11 and seq==2:
     if self.case in ('short-handle','long-handle'):putword(pid,iov+8,447 if self.case=='short-handle' else 449)
     elif self.case=='wrong-handle-pid':putbyte(pid,address+392,(readmem(pid,address+392,1)[0]+1)&255)
     elif self.case=='reserved-handle':putbyte(pid,address+416,1)
     else:
      control=struct.unpack_from('<Q',readmem(pid,args[1],56),32)[0]
      if self.case=='wrong-handle-type':putword(pid,control+16,4)
      else:
       right=struct.unpack('<i',readmem(pid,control+16,4))[0];number=32 if self.case=='truncated-handle-rights' else 2 if self.case=='extra-handle-rights' else 0;scratch=regs[19]-512
       payload=struct.pack('<Qii',16+4*number,1,1)+struct.pack('<'+str(number)+'i',*([right]*number));putbytes(pid,scratch,payload);putword(pid,args[1]+32,scratch);putword(pid,args[1]+40,len(payload) if number else 0)
     self.faulted=True;row['mutated_handle']=True
    if self.case=='capacity-replay' and role=='owner' and length==320 and kind==2:
     scratch=regs[19]-1024;putbytes(pid,scratch,self.envelopes[3]);putword(pid,iov,scratch);putword(pid,iov+8,448);self.faulted=True;row['replayed_capacity_record']=True
    if self.case=='duplicate-collect-after-reuse' and role=='owner' and kind==8 and seq==3:
     packet=bytearray(self.envelopes[1]);struct.pack_into('<I',packet,384,8);struct.pack_into('<Q',packet,400,struct.unpack('<Q',readmem(pid,address+400,8))[0]);putbytes(pid,address,packet);self.faulted=True;row['replayed_old_collect']=True
    if self.case=='retained-writer' and role=='owner' and nr==3 and o['jobs'][0]['attached'] and row.get('fd_target','').startswith('pipe:'):
     self.restore[pid]=list(regs);regs[15]=72;regs[13]=1030;regs[12]=100;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;row['injected_writer_dup']=True
    if self.case in ('short-request-B','long-request-B','partial-reply') and nr==44 and ((role=='client' and seq==2) if self.case!='partial-reply' else role=='owner'):
     regs[12]=257 if self.case=='long-request-B' else 128;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;row['injected_io_length']=regs[12]
     if self.case=='short-request-B':self.inject[pid]=256
    if self.case=='peer-interruptions' and role=='owner' and nr==47 and o['jobs'][0]['registered'] and args[0]==o['jobs'][0]['server_fd']:
     self.inject[pid]=-4;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.poll_faults+=1;row['injected_eintr']=True
    if self.case=='spurious-poll' and role=='owner' and nr==271 and o['phase']==2 and self.poll_faults<4:
     self.inject[pid]=1;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.poll_faults+=1;row['injected_spurious_poll']=True

  else:
   value=ctypes.c_longlong(regs[10]).value
   if pid in self.restore:
    original=self.restore.pop(pid);self.events.append(dict(event='writer-duplicate-result',pid=pid,fd=value))
    for idx,val in enumerate(original):regs[idx]=val
    regs[16]-=2;regs[10]=3;pt(13,pid,0,ctypes.addressof(regs));pt(24,pid);return
   if self.case=='queued-A-stopped-B' and role=='owner' and kind==5 and seq==1 and value==448 and not self.faulted:self.faulted=True;self.inject[pid]=-5
   if pid in self.inject:value=self.inject.pop(pid);regs[10]=value&((1<<64)-1);pt(13,pid,0,ctypes.addressof(regs))
   row=dict(event='return',pid=pid,role=role,nr=nr,value=value,sequence=seq,at=time.monotonic_ns())
   if nr==47 and value>=0:
    msg=readmem(pid,args[1],56);ptr,size=struct.unpack_from('<QQ',msg,32);row['flags']=struct.unpack_from('<I',msg,48)[0];rights=[]
    if 0<size<=80:
     data=readmem(pid,ptr,size);off=0
     while off+16<=len(data):
      n,level,typ=struct.unpack_from('<Qii',data,off)
      if n<16 or n>len(data)-off:break
      if level==typ==1:rights.extend(struct.unpack_from('<'+'i'*((n-16)//4),data,off+16))
      off+=(n+7)&~7
    row['rights']=rights
    if value in (320,448):
     iov=struct.unpack_from('<Q',msg,16)[0];address=struct.unpack('<Q',readmem(pid,iov,8))[0];packet=readmem(pid,address,value);k=struct.unpack_from('<I',packet,256 if value==320 else 384)[0];s=struct.unpack_from('<Q',packet,120)[0] if value==448 else 0;row.update(packet=packet.hex(),kind=k,length=value,sequence=s)
     if role=='broker' and k==1 and value==448:self.next_child=s
     if role=='owner' and k==11 and rights:self.handles[s]=rights[0]
   if nr==61 and value>0:row['wait_status']=struct.unpack('<I',readmem(pid,args[1],4))[0]
   if role=='owner' and nr==0 and value==0 and self.calls[pid].get('fd_target','').startswith('pipe:'):self.eof_a=True
   if self.case=='partial-control' and role=='owner' and nr==47 and row.get('rights') and row.get('sequence')==2 and not self.faulted:putword(pid,args[1]+40,4);row['injected_unknown_control_size']=4;self.faulted=True
   duplicates={'duplicate-handle-B':11,'duplicate-terminal-A':9,'duplicate-stop':2,'duplicate-report':3,'duplicate-proceed-B':7}
   expected_len=320 if self.case in ('duplicate-stop','duplicate-report') else 448
   if self.case in duplicates and nr==46 and kind==duplicates[self.case] and length==expected_len and value==length and not self.faulted and (length==320 or seq==(1 if self.case=='duplicate-terminal-A' else 2)):
    regs[16]-=2;regs[10]=46;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;row['repeat_send']=True
   self.events.append(row)
  pt(24,pid)
 def close(self):
  for fd in self.pidfds.values():os.close(fd)
def exercise(work,binaries,symbols):
 cases=['ordinary','collect-b-first','capacity-full','delayed-terminal','stalled-b','registration-refused','pidfd-denied-b','drop-closed-a','retained-handle-b','crossed-handle-b','wrong-request-b','collect-denied-a','owner-death','broker-death','capacity-replay','duplicate-collect-after-reuse','wrong-generation-B','wrong-digest-B','sequence-four','duplicate-job-id','short-handle','long-handle','wrong-handle-pid','reserved-handle','wrong-handle-type','extra-handle-rights','truncated-handle-rights','zero-handle-rights','partial-control','duplicate-handle-B','duplicate-terminal-A','duplicate-stop','duplicate-report','duplicate-proceed-B','short-request-B','long-request-B','partial-reply','peer-interruptions','spurious-poll','late-client-reply','late-terminal-A','retained-writer','queued-A-stopped-B','worker-death-B','late-A-fresh-B','foreign-handle-B','attachment-close-uncertain','crossed-scrub-B']
 if len(sys.argv)>3:
  selected=set(sys.argv[3].split(','));assert selected<=set(cases);cases=[c for c in cases if c in selected]
 previous=ctypes.c_int();assert LIB.prctl(37,ctypes.byref(previous),0,0,0)==0 and LIB.prctl(36,1,0,0,0)==0
 try:
  for case in cases:
   initial=set(os.listdir('/proc/self/fd'));d=work/case;d.mkdir();owned=[];tr=None;p=None;row=dict(name=case,runtime_qualified=False,registration_authority='fixture_oracle',schedule_authority='fixture_oracle',schedule_mode='capacity_full' if case in ('capacity-full','capacity-replay') else 'ordinary');deadline=time.monotonic()+12
   try:
    roles={}
    for slot,role in ((3,'broker'),(4,'client')):
     fd=os.memfd_create('concurrent-'+role,os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10);owned.append(fd);body=binaries[role].read_bytes();assert os.write(fd,body)==len(body);os.fchmod(fd,0o700);fcntl.fcntl(fd,fcntl.F_ADD_SEALS,47);roles[slot]=fd
    p=launch(binaries['owner'],['mercury-pristine-owner'],roles,{},d)
    for fd in owned:os.close(fd)
    owned=[];tr=Trace(p,case,symbols,d);check(case+'/initial-exact-two',tr.initial==[3,4])
    while tr.pids and time.monotonic()<deadline:tr.pump();time.sleep(.00005)
    check(case+'/native-completed',not tr.pids,p.returncode);o=tr.owner;row.update(owner=o,rc=p.returncode,peaks=tr.peaks,startup_peak=tr.startup_peak,overlap_peak=tr.overlap_peak,injection_reached=tr.faulted,poll_faults=tr.poll_faults)
    good=case in ('ordinary','collect-b-first','delayed-terminal','stalled-b','partial-reply','spurious-poll')
    if case=='owner-death':check(case+'/no-invented-owner-record',o is None and p.returncode==-9)
    else:
     check(case+'/owner-record',o is not None)
     if o:
      check(case+'/result',p.returncode==0 and o['overall']==o['cleanup']==0 if good else p.returncode!=0 and (o['overall'] or o['cleanup']),o)
      check(case+'/bounded-turns',o['turns']<=1024 and o['no_action_turns']<=o['turns'] and o['peak_poll_roles']<=7,o)
      if good:
       check(case+'/three-consumed-records',o['consumed_records']==o['jobs_started']==3)
       for i,j in enumerate(o['jobs']):check(case+f'/job-{i+1}-complete',j['action']==j['cleanup']==j['terminal_outcome']==j['wait_status']==0 and all(j[k]==1 for k in ('offered','handle_received','closed','scrubbed','attached','registered','proceeded','request_eof','reply_eof','exit_observed','terminal','handle_closed','lifetime_eof')) and j['request_bytes']==j['reply_bytes']==256 and j['start']<j['final_now']<j['end'],j)
      if case in ('capacity-full','capacity-replay'):
       j=o['jobs'][2];check(case+'/consumed-no-child-no-resources',o['capacity_refusals']==1 and o['consumed_records']==3 and j['resources_attempted']==j['child_pid']==j['offered']==0 and j['terminal']==1 and j['terminal_outcome']==6,j)
      if case=='delayed-terminal':check(case+'/does-not-spin-on-observed-levels',o['turns']<256 and o['no_action_turns']<32 and tr.overlap_peak>0,o)
      if case in ('short-request-B','long-request-B','wrong-request-b'):check(case+'/no-reply-to-invalid-B',o['jobs'][1]['reply_bytes']==0)
      if case=='retained-writer':check(case+'/actual-EAGAIN-unresolved',o['jobs'][0]['cleanup']==4 and not o['jobs'][0]['lifetime_eof'] and any(x['event']=='return' and x.get('role')=='owner' and x['nr']==0 and x['value']==-11 for x in tr.events),o)
      if case=='late-client-reply':check(case+'/valid-reply-native-self-timeout',o['jobs'][0]['reply_eof']==1 and o['jobs'][0]['reply_bytes']==256 and o['jobs'][0]['wait_status']==124*256 and o['overall']==2,o)
      if case=='late-terminal-A':check(case+'/actual-zero-status-late-observation',o['jobs'][0]['terminal']==1 and o['jobs'][0]['wait_status']==0 and o['overall']==2,o)
      if case=='queued-A-stopped-B':check(case+'/queued-A-disposed-independent-B',o['jobs'][0]['attached']==0 and o['jobs'][0]['lifetime_eof']==1 and o['jobs'][1]['terminal']==1 and o['jobs'][1]['wait_status']==0 and o['jobs'][1]['reply_eof']==1,o)
      if case=='peer-interruptions':check(case+'/phase-counter-survives-interruption',tr.poll_faults==32 and o['jobs'][0]['action']==4 and o['no_action_turns']>0,o)
      if case=='spurious-poll':check(case+'/spurious-calls-recorded',tr.poll_faults==4 and o['no_action_turns']>0)
      if case=='late-A-fresh-B':
       a,b=o['jobs'][:2];check(case+'/independent-original-deadlines',tr.delayed_b and tr.held_b and a['wait_status']==124*256 and a['action']==2 and b['terminal_outcome']==b['wait_status']==b['action']==b['cleanup']==0 and a['end']<b['final_now']<b['end'] and b['start']>a['start'],o)
      if case=='foreign-handle-B':check(case+'/pidfd-shape-not-identity',o['jobs'][1]['reply_eof']==1 and o['jobs'][1]['exit_observed']==0 and o['jobs'][1]['wait_status']==0 and o['jobs'][1]['action']==2,o)
      if case=='crossed-scrub-B':check(case+'/crossed-bootstrap-poisons-generation',o['poison']==1,o)
      if case=='attachment-close-uncertain':check(case+'/independent-batch-closes',o['poison']==1 and o['jobs'][0]['close_attempts']&15==15 and o['jobs'][0]['closed_fds']&15==14,o)

    calls=[x for x in tr.events if x['event']=='call'];forks=[x for x in calls if x['nr']==57]
    allowed={'owner':{0,1,3,5,13,44,46,47,48,53,57,61,62,72,73,138,217,228,231,257,271,293,319,424},'startup-stub':{3,72,228,231,292,322},'broker':{3,5,13,46,47,53,55,57,61,62,72,138,217,228,231,257,271,434},'job-stub':{3,5,17,46,47,55,72,228,231,271,292,322},'client':{3,5,17,44,47,48,55,72,138,217,228,231,257,271}}
    check(case+'/known-role-syscalls',all(x['nr'] in allowed[x['role']] for x in calls))
    expected_schedule='capacity_full' if case in ('capacity-full','capacity-replay') else 'ordinary'
    check(case+'/explicit-schedule-provenance',row.get('schedule_authority')=='fixture_oracle' and row.get('schedule_mode')==expected_schedule and bool(calls) and all(x.get('schedule_authority')=='fixture_oracle' and x.get('schedule_mode')==expected_schedule for x in calls))
    check(case+'/preexec-five-job-roles',all(x['fds']==[0,3,4,5,6] for x in calls if x['nr']==322 and x['role']=='job-stub'))
    check(case+'/one-owner-fork',sum(x['role']=='owner' for x in forks)<=1)
    check(case+'/every-fork-exact-four',all(x['fds']==[0,1,3,4] and x['previous']==228 for x in forks))
    check(case+'/every-entry-exact',all(x['fds']==([3,4] if x['role']=='broker' else [3,4,5,6]) for x in tr.events if x['event']=='exec'))
    check(case+'/descriptor-ceilings',all(n<={'owner':37,'broker':18,'startup-stub':6,'job-stub':18,'client':20}[role] for role,n in tr.peaks.items()),tr.peaks)
    check(case+'/startup-scanner-peak',tr.startup_peak<=5,tr.startup_peak)
    check(case+'/owner-no-pid-lookup',not any(x['role']=='owner' and x['nr']==434 for x in calls))
    polls=[x for x in calls if x['role']=='owner' and x['nr']==271 and x.get('poll')]
    check(case+'/observed-pidfds-removed',all(not any(v['fd']==tr.handles.get(j['sequence']) for v in x['poll']) for x in polls for j in x['owner']['jobs'] if j['exit_observed'] and not j['final_now']))
    check(case+'/replied-server-roles-removed',all(not any(v['fd']==j['server_fd'] for v in x['poll']) for x in polls for j in x['owner']['jobs'] if j['reply_eof'] and not j['final_now']))
    received=[x for x in tr.events if x['event']=='return' and x['role']=='owner' and x.get('length')==448]
    attaches=[x for x in calls if x['role']=='owner' and x.get('kind')==5]
    check(case+'/per-job-attachment-barriers',all(all(any(x['at']<a['at'] and x.get('kind')==k and x['sequence']==a['sequence'] for x in received) for k in (2,11,3,4)) for a in attaches))
    if case=='queued-A-stopped-B':
     a_eof=next(x['at'] for x in tr.events if x['event']=='return' and x.get('role')=='owner' and x['nr']==0 and x['value']==0);released=[x['at'] for x in tr.events if x['event']=='deferred-resumed' and x['condition']=='eof-a'];check(case+'/EOF-before-B-prescrub-resume',len(released)==1 and a_eof<released[0])
    if case in ('capacity-full','capacity-replay'):
     packets=[bytes.fromhex(x['packet']) for x in calls if x['role']=='broker' and x.get('sequence')==3 and x.get('kind') in (9,10)]
     check(case+'/exact-no-child-wire-results',len(packets)==2 and all(struct.unpack_from('<III',q,388)==(6,0,0) and struct.unpack_from('<Q',q,408)[0]==0 for q in packets))
     check(case+'/exactly-two-job-forks',sum(x['role']=='broker' for x in forks)==2)
    if case in ('wrong-generation-B','wrong-digest-B','sequence-four','duplicate-job-id'):check(case+'/no-second-fork',sum(x['role']=='broker' for x in forks)==1)
    if case=='retained-handle-b':check(case+'/no-fork-after-retained-handle',sum(x['role']=='broker' for x in forks)==2 and not any(x.get('kind')==5 and x.get('sequence')==2 for x in calls if x['role']=='owner'))
    if case=='collect-denied-a':
     created={x['child'] for x in tr.events if x['event']=='fork' and x['role']=='broker'};collected={x['value'] for x in tr.events if x['event']=='return' and x['role']=='broker' and x['nr']==61 and x['value']>0};check(case+'/every-known-child-collected',bool(created) and created<=collected,(created,collected))
    if case=='duplicate-collect-after-reuse':
     a=next(x['child'] for x in tr.events if x['event']=='fork' and x['role']=='broker' and x['sequence']==1);cut=next(x['at'] for x in calls if x.get('replayed_old_collect'));check(case+'/old-pid-never-signalled-again',not any(x['at']>cut and x['role']=='broker' and x['nr'] in (61,62) and x['args'][0]==a for x in calls))
    if good:
     check(case+'/keeper-A-retained-at-C-fork',any(x['role']=='broker' and x['nr']==57 and x['sequence']==3 and x.get('keeper_copies',{}).get('job-1.lock')==dict(copies=1,held=True) for x in calls))
     fs={x['sequence']:x for x in tr.events if x['event']=='fork' and x['role']=='broker'};ex={x['sequence']:x for x in tr.events if x['event']=='exit' and x['sequence']}
     check(case+'/actual-A-B-overlap',1 in fs and 2 in fs and fs[2]['at']<ex[1]['at'])
     if case in ('ordinary','stalled-b'):check(case+'/C-reuses-before-B-exits',3 in fs and 1 in ex and 2 in ex and fs[3]['at']>ex[1]['at'] and fs[3]['at']<ex[2]['at'])
     if case=='collect-b-first':check(case+'/actual-B-before-A',ex[2]['at']<ex[1]['at'])
    if case in ['capacity-replay', 'duplicate-collect-after-reuse', 'wrong-generation-B', 'wrong-digest-B', 'sequence-four', 'duplicate-job-id', 'short-handle', 'long-handle', 'wrong-handle-pid', 'reserved-handle', 'wrong-handle-type', 'extra-handle-rights', 'truncated-handle-rights', 'zero-handle-rights', 'partial-control', 'duplicate-handle-B', 'duplicate-terminal-A', 'duplicate-stop', 'duplicate-report', 'duplicate-proceed-B', 'short-request-B', 'long-request-B', 'partial-reply', 'peer-interruptions', 'spurious-poll', 'late-client-reply', 'late-terminal-A', 'retained-writer', 'queued-A-stopped-B', 'worker-death-B'] and case not in ('peer-interruptions','spurious-poll'):check(case+'/injection-reached',tr.faulted)
    for f in d.glob('job-*.lock'):check(case+'/keeper-final-release/'+f.name,free_lock(f))
   except Exception as exc:
    import traceback
    check(case+'/completed',False,repr(exc));row.update(error=repr(exc),traceback=traceback.format_exc())
   finally:
    if tr:
     for pid in list(tr.pids):
      try:os.kill(pid,signal.SIGKILL)
      except ProcessLookupError:pass
     tr.deferred.clear();until=time.monotonic()+2
     while tr.pids and time.monotonic()<until:tr.pump();time.sleep(.0001)
     tr.close();row['trace']=tr.events
    elif p is not None:
     try:os.kill(p.pid,signal.SIGKILL);_,status=os.waitpid(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
     except (ProcessLookupError,ChildProcessError):pass
    for fd in owned:os.close(fd)
    clean=False;reaped=0
    for _ in range(1000):
     try:pid,status=os.waitpid(-1,os.WNOHANG)
     except ChildProcessError:clean=True;break
     if pid:reaped+=1
     else:time.sleep(.001)
    check(case+'/owned-processes-collected',p is not None and p.returncode is not None and clean);check(case+'/parent-fds-restored',set(os.listdir('/proc/self/fd'))==initial)
    row.update(collected=p is not None and p.returncode is not None,children_collected=clean,orphan_reaps=reaped);observations.append(row)
 finally:assert LIB.prctl(36,previous.value,0,0,0)==0
def codec(work,manifest,env):
 source=work/'concurrent-codec.c';binary=work/'concurrent-codec'
 source.write_text(r'''#include "retention-concurrency-profile.h"
int retention_entry(void) {
 unsigned char frame[456];unsigned family=0,wanted=99;mr_size off=0;long n;
 while(off<sizeof frame) {n=lt_raw(0,0,(long)(frame+off),sizeof frame-off,0,0,0);if(n<=0)return 64;off+=(mr_size)n;}
 if(lt_u32(frame)>448 || ji_packet_check(frame+8,lt_u32(frame),lt_u32(frame+4),&family,&wanted))return 65;
 return (int)wanted;
}
''')
 row=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',source,'-o',binary],env);check('concurrent-codec/build',row['rc']==0,row)
 if row['rc']:return
 records=[];start=100;end=1000000100
 startup=bytearray(320);startup[:8]=b'MRSB0001';struct.pack_into('<II',startup,8,256,1);startup[16:144]=b's'*128;struct.pack_into('<QQQ',startup,144,start,end,10000000100)
 job=bytearray(448);job[:8]=b'MRTL0001';struct.pack_into('<II',job,8,384,1);job[16:112]=b'j'*96;struct.pack_into('<QQ',job,112,start,1);job[128:136]=b'MRCV0001';struct.pack_into('<II',job,136,256,1);job[144:368]=b'r'*224;struct.pack_into('<QQ',job,368,10000000100,end)
 seeds=[]
 for kind in (1,2,3):
  p=bytearray(startup);struct.pack_into('<IIIIQQ',p,256,kind,4 if kind==1 else 5 if kind==3 else 0,0,0xffffffff if kind==2 else 0,0 if kind==2 else 127,101);seeds.append(('startup-'+str(kind),p,{2:{1,6},3:{5}}.get(kind,set()),0))
 rights={2:1,5:4,11:1};effects={2:15,3:63,9:127,11:31}
 phases={1:{1,6},2:{3,4},3:{3,4},4:{7},6:{7},8:{2,6},9:{4},10:{3,4},11:{3,4}}
 for kind in range(1,12):
  p=bytearray(job);struct.pack_into('<IIIIQQ',p,384,kind,8 if kind==10 else 0,123 if kind in (2,9,11) else 0,0,101,effects.get(kind,0));seeds.append(('job-'+str(kind),p,phases.get(kind,set()),rights.get(kind,0)))
 def case(name,p,phase,expected):
  frame=struct.pack('<II',len(p),phase)+bytes(p).ljust(448,b'\0');row=run([binary],env,data=frame);check('concurrent-codec/'+name,row['rc']==expected,row);records.append(dict(name=name,phase=phase,bytes=len(p),expected=expected,actual=row['rc']))
 for name,p,allowed,wanted in seeds:
  for phase in range(9):case(name+'/phase-'+str(phase),p,phase,wanted if phase in allowed else 65)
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
names=['retention-concurrency-profile.h','retention-concurrency-profile.json','retention-concurrency-owner.c','retention-concurrency-broker.c','retention-owner-job.h','retention-job-launch.h']
missing=[n for n in names if not (F/n).is_file()];check('concurrent-native-sources-present',not missing,missing);td=None
if not missing and platform.system()=='Linux' and platform.machine()=='x86_64':
 with tempfile.TemporaryDirectory(prefix='mercury-concurrent-fixture-') as td:
  W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir();env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
  row=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'normal'],env);check('normal-build',row['rc']==0,row)
  if row['rc']==0:
   m=json.loads((W/'normal/manifest.json').read_text());check('normal-unavailable-unchanged',m['production_entry']=='unavailable' and m['builds'][0]['bytes']==9280 and m['builds'][0]['sha256']=='3df966ae7aee2e7a4bd941b7e54029c6d24cf34f3ba14b7902bcfc5756eca628')
   s=json.loads((F/'retention-startup-profile.json').read_text());rules=s['kinds'][2]['stage_rules'];(W/'startup-table.h').write_text('static const unsigned st_stage_masks[6]={0,'+','.join(str(x['effect_mask']) for x in rules)+'};\nstatic const unsigned st_stage_required[6]={0,'+','.join(str(x['required_effects']) for x in rules)+'};\n')
   l=json.loads((F/'retention-launch-profile.json').read_text());(W/'retention-launch-table.h').write_text('static const unsigned lt_rights[11]={0,'+','.join(str(x['rights']) for x in l['kinds'])+'};\nstatic const unsigned lt_masks[11]={0,'+','.join(str(x['allowed_effect_mask']) for x in l['kinds'])+'};\nstatic const int lt_exact[11]={0,'+','.join(str(x['exact_effects'] if x['exact_effects'] is not None else -1) for x in l['kinds'])+'};\n')
   binaries={};symbols={};builds=[];spec=importlib.util.spec_from_file_location('native_builder',N/'build-retention-client.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
   for role in ('client','broker','owner'):
    if role=='owner':
     identity=b'G'*32+b'O'*32+hashlib.sha256(binaries['broker'].read_bytes()).digest()+hashlib.sha256(binaries['client'].read_bytes()).digest();(W/'startup-owner-context.h').write_text('static const unsigned char startup_identity[128]={'+','.join(str(b) for b in identity)+'};\n')
    entry=N/'start-linux-x86_64.S' if role=='client' else F/'retention-startup-entry.S';source=F/('retention-launch-client.c' if role=='client' else 'retention-concurrency-'+role+'.c');binary=W/role
    row=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',W,entry,N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env);check(role+'/build',row['rc']==0,row)
    if row['rc']:break
    binaries[role]=binary;undefined=run(['/usr/bin/nm','-u',binary],env);elf=builder.inspect_elf(binary);check(role+'/closed-static-image',not undefined['stdout'] and undefined['rc']==0 and not elf['runtime_dependencies']);nm=run(['/usr/bin/nm','-g',binary],env)
    for key,name in ([('owner','concurrency_observation'),('registration','concurrency_registration_oracle'),('schedule','concurrency_schedule_oracle')] if role=='owner' else [('broker','concurrency_broker_observation')] if role=='broker' else []):symbols[key]=int(next(x.split()[0] for x in nm['stdout'].splitlines() if x.split()[-1]==name),16)
    builds.append(dict(role=role,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),bytes=binary.stat().st_size,profile=elf))
   if E:
    (E/'normal-build.json').write_text(json.dumps(m,indent=2)+'\n');(E/'fixture-builds.json').write_text(json.dumps(builds,indent=2)+'\n')
    for n in ('startup-table.h','retention-launch-table.h','startup-owner-context.h'):
     if (W/n).exists():(E/n).write_bytes((W/n).read_bytes())
   if len(binaries)==3:codec(W,m,env);exercise(W,binaries,symbols)
result=dict(passed=passed,failed=failed,cases=len(observations),helpers=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=td,temporary_root_removed=td is None or not Path(td).exists(),runtime_qualified=False,registration_authority='fixture_oracle',schedule_authority='fixture_oracle')
if E:
 for name,value in [('result',result),('helpers',helpers),('observations',observations)]:(E/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
