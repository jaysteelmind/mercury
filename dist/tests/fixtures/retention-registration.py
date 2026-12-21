"""Disconnected registry mechanics; all origin/grant/controller inputs are fixture oracles."""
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
# Reuse the accepted owned-process tracer only, not its test runner or authority inputs.
module=ast.parse((F/'retention-concurrency.py').read_text());wanted={'observation','putword','putbytes','Trace'}
exec(compile(ast.Module(body=[n for n in module.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in wanted or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('H','J') for t in n.targets)],type_ignores=[]),str(F/'retention-concurrency.py'),'exec'),globals())
BaseTrace=Trace
RH=['closing','poison','count','high_water','overflow','in_transition','consumed_mask','registered_mask']
CH=['consumed','registered','retired','denied','start','end']
DH=['kind','attempt','sequence','before','after','now','end','result']
TH=['version','phase','start','end','horizon','listener','accepted','state','bytes','eof','sent','reply_eof','outcome','close_sequence','finished','keeper_closed_mask']
def registry(data):
 w=struct.unpack('<276Q',data);return dict(zip(RH,w[:8]))|{'cells':[dict(zip(CH,w[8+i*6:14+i*6])) for i in range(2)],'decisions':[dict(zip(DH,w[20+i*8:28+i*8])) for i in range(min(w[2],32))]}
def codec(work,manifest,env):
 source=work/'registration-codec.c';binary=work/'registration-codec'
 source.write_text(r'''#include "retention-registration-profile.h"
int retention_entry(void) {
 unsigned char b[656];mr_size off=0;long n;struct ri_registry r;unsigned i;
 while(off<sizeof b) {n=lt_raw(0,0,(long)(b+off),sizeof b-off,0,0,0);if(n<=0)return 64;off+=(mr_size)n;}
 if(lt_u32(b)==1)return ri_request(b+16,lt_u32(b+4),b+336,lt_u64(b+8));
 if(lt_u32(b)==2) {
  memset(&r,0,sizeof r);
  if(ri_decide(&r,RI_RESERVE,0,10,1000,11,1) || ri_decide(&r,RI_REGISTER,0,10,1000,12,1) || ri_decide(&r,RI_CLOSE,2,10,1000,13,1) || ri_decide(&r,RI_VALIDATE,0,10,1000,14,1))return 70;
  if(ri_decide(&r,RI_RESERVE,1,10,1000,15,1)!=8 || r.cells[1].consumed)return 71;
  if(ri_decide(&r,RI_RETIRE,0,10,1000,16,1) || ri_decide(&r,RI_VALIDATE,0,10,1000,17,1)!=8)return 72;
  for(i=7;i<32;++i)if(ri_decide(&r,RI_RESERVE,2,10,1000,20+i,1)!=8)return 73;
  if(r.count!=32 || r.high_water!=32 || ri_decide(&r,RI_RESERVE,2,10,1000,70,1)!=4 || !r.overflow || !r.poison || r.count!=32 || r.high_water!=32 || r.decisions[0].kind!=RI_RESERVE || r.decisions[31].sequence!=32)return 74;
  if(lt_raw(1,1,(long)"journal high_water=32 overflow=1\n",33,0,0,0)!=33)return 75;
  return 0;
 }
 if(lt_u32(b)==3) {
  memset(&r,0,sizeof r);if(ri_decide(&r,RI_RESERVE,0,10,100,11,1))return 76;
  if(ri_decide(&r,RI_CLOSE,2,10,100,12,1))return 77;
  if(ri_decide(&r,RI_REGISTER,0,10,100,13,1)!=8 || !r.cells[0].consumed || !r.cells[0].denied || r.cells[0].registered)return 78;
  if(ri_decide(&r,RI_RESERVE,1,10,100,100,1)!=2 || r.cells[1].consumed)return 79;
  return 0;
 }
 return 64;
}
''')
 row=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',source,'-o',binary],env);check('registry-codec/build',row['rc']==0,row)
 if row['rc']:return
 p=bytearray(320);p[:8]=b'MRTC0001';struct.pack_into('<IIIIQ',p,8,320,1,1,0,1);p[32:256]=b'c'*224;struct.pack_into('<QQQ',p,256,10,10000000100,1000000010)
 records=[]
 def case(name,q,now,expected):
  frame=struct.pack('<IIQ',1,len(q),now)+bytes(q).ljust(320,b'\0')[:320]+p
  row=run([binary],env,data=frame);check('registry-codec/'+name,row['rc']==expected,row);records.append(dict(name=name,length=len(q),now=now,expected=expected,actual=row['rc']))
 case('ordinary',p,11,0)
 for off in range(320):
  q=bytearray(p);q[off]^=255;case('mutate-'+str(off),q,11,8)
 for length in (0,1,319,321):case('length-'+str(length),(p+b'x')[:length],11,8)
 case('equal-end',p,1000000010,2);case('late',p,1000000011,2);case('before-start',p,9,3)
 for mode,name in [(2,'actual-journal32-exhaustion'),(3,'closing-first-and-expiry')]:
  row=run([binary],env,data=struct.pack('<IIQ',mode,0,0)+bytes(640));check('registry-state/'+name,row['rc']==0,row)
  if mode==2 and row['rc']==0:
   raw=row.get('stdout','');check('registry-state/journal-output',raw=='journal high_water=32 overflow=1\n')
 if E:(E/'codec.json').write_text(json.dumps(records,indent=2)+'\n')


class RegistrationTrace(BaseTrace):
 def __init__(self,p,case,symbols,d,env):
  self.p=p;self.case=case if case in ('retained-writer','wrong-request-b','collect-denied-a','late-client-reply','late-terminal-A','peer-interruptions','spurious-poll','partial-reply') else 'reg-'+case;self.mode=case;self.symbols=symbols;self.d=d;self.env=env;self.schedule_mode=case
  self.pids={p.pid};self.roles={p.pid:'owner'};self.seq={p.pid:0};self.pidfds={};self.events=[];self.held={};self.deferred={};self.inject={};self.calls={};self.last={};self.changed=False;self.owner=None;self.next_child=0;self.handles={};self.peaks={};self.startup_peak=0;self.overlap_peak=0;self.got_collect_a=False;self.broker=None;self.envelopes={};self.faulted=False;self.restore={};self.kill_deferred={};self.poll_faults=0;self.terminal_a=False;self.eof_a=False;self.delayed_b=False;self.held_a=False;self.held_b=False
  self.normalized=0;self.reg=None;self.ctrl=None;self.snapshots=[];self.controller=None;self.controller_events=[];self.controller_buffer=b'';self.controller_error=b'';self.accept_held=None;self.queue_held=False
  self.gates=0 if case=='ordinary' else 2|4|32 if (case in ('register-wins','wrong-request-b') or case.startswith('peer-context-')) else 8|4 if case=='close-before-reserve' else 16|4 if case=='reserved-no-spawn' else 2|4|128 if case=='peak-rights-16' else 2|4|64 if case=='partial-prepare' else 1|2|4
  got,status=os.waitpid(p.pid,0);assert got==p.pid and os.WIFSTOPPED(status);self.initial=fdset(p.pid);pt(0x4200,p.pid,0,1|2|0x10|0x100000)
  putword(p.pid,symbols['schedule'],self.gates)
  if case in ('bad-grant','wrong-grant-scope'):putword(p.pid,symbols['grants'],2 if case=='wrong-grant-scope' else 0)
  pt(24,p.pid)
 def pump(self):
  if self.controller and not self.controller.stdout.closed:
   while True:
    try:b=os.read(self.controller.stdout.fileno(),65536)
    except BlockingIOError:break
    if not b:break
    self.controller_buffer+=b
   while b'\n' in self.controller_buffer:
    line,self.controller_buffer=self.controller_buffer.split(b'\n',1);event=json.loads(line);event['owner_alive']=self.p.pid in self.pids;self.controller_events.append(event)
    if event['event']=='EX_refused':self.gates&=~(1|2|32|64)
    if event['event'] in ('complete','unavailable'):self.gates=0
   if self.accept_held and any(e['event']=='two_connected' for e in self.controller_events):
    pid,status=self.accept_held;self.accept_held=None;BaseTrace.stop(self,pid,status)
  super().pump()
  for event in self.events[self.normalized:]:
   if event['event']=='call':event.update(registration_authority='native_single_writer',authority='fixture_oracle',schedule_authority='fixture_oracle',schedule_mode=self.mode)
  self.normalized=len(self.events)
 def stop(self,pid,status):
  role=self.roles[pid];event=status>>16;sig=os.WSTOPSIG(status)
  if not event and sig==signal.SIGTRAP|0x80:
   info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,pid,88,ctypes.addressof(info));pt(12,pid,0,ctypes.addressof(regs));nr=regs[15];enter=info[0]==1
   if role=='owner':
    self.reg=registry(readmem(pid,self.symbols['registry'],2208));self.ctrl=dict(zip(TH,struct.unpack('<16Q',readmem(pid,self.symbols['control'],128))));o=observation(readmem(pid,self.symbols['owner'],1088));self.current=o
    key=(self.reg['count'],self.reg['overflow'],self.ctrl['state'],self.ctrl['outcome'],self.ctrl['keeper_closed_mask'])
    if not self.snapshots or self.snapshots[-1]['key']!=key:self.snapshots.append(dict(key=key,at=time.monotonic_ns(),registry=self.reg,control=self.ctrl,jobs=o['jobs']))
    if self.reg['in_transition'] and enter:self.events.append(dict(event='transition_call',nr=nr,at=time.monotonic_ns()))
    if self.controller is None and self.ctrl['state']==1:
     a,b=o['jobs'][:2]
     trigger=a['registered'] and b['state']==6 if self.mode!='ordinary' else bool(a['registered'] and b['registered'])
     if self.mode in ('register-wins','wrong-request-b') or self.mode.startswith('peer-context-'):trigger=bool(a['registered'] and b['registered'])
     if self.mode=='close-before-reserve':trigger=True
     if self.mode=='reserved-no-spawn':trigger=bool(self.reg['consumed_mask'])
     if self.mode=='partial-prepare':trigger=bool(a['registered'] and b['preparation_steps']>=2)
     if self.mode=='queued-B':trigger=bool(a['registered'] and b['attached'])
     if self.mode=='peak-rights-16':trigger=bool(a['registered'] and b['preparation_steps']>=9)
     if self.mode in ('bad-grant','wrong-grant-scope'):trigger=bool(o['jobs_started'])
     if trigger:
      request=readmem(pid,self.symbols['request'],320);wiremode=self.mode if self.mode in WIRE_MODES else 'rights-16' if self.mode=='peak-rights-16' else 'rights-1' if self.mode=='unknown-control-rights' else 'ordinary'
      self.controller=subprocess.Popen(['/usr/bin/python3','-B',str(F/'retention-registration-controller.py'),'registration.sock',request.hex(),wiremode],cwd=self.d,env=self.env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,close_fds=True)
      os.set_blocking(self.controller.stdout.fileno(),False);self.events.append(dict(event='fixture_controller_started',pid=self.controller.pid,at=time.monotonic_ns()))
    if self.mode=='retained-writer' and all(j['state']==12 for j in o['jobs'][:2]):self.gates=0
    putword(pid,self.symbols['schedule'],self.gates)
    args=[regs[i] for i in (14,13,12,7,9,8)]
    if not enter and nr==47 and self.ctrl['state']==2 and ctypes.c_longlong(regs[10]).value>0:self.events.append(dict(event='control_receive_cut',at=time.monotonic_ns(),fds=fdset(pid),jobs=o['jobs'],registry=self.reg))
    close_cut=self.reg['in_transition'] and self.ctrl['eof'] and not self.reg['closing']
    if not self.faulted:
     if self.mode=='pause-after-reserve' and enter and self.reg['consumed_mask']==1 and not o['consumed_records']:
      self.faulted=True;self.gates=0;self.hold(pid,'after-reserve-before-SPAWN',max(0,(o['jobs'][0]['end']+20000000-time.monotonic_ns())/1e9));return
     if self.mode=='control-close-uncertain' and enter and nr==3 and self.ctrl['state']==4 and self.reg['closing']:
      regs[14]=0x7fffffff;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;self.events.append(dict(event='uncertain_control_close',at=time.monotonic_ns()))
     if self.mode=='pause-before-close' and enter and nr==228 and close_cut:
      self.faulted=True;self.hold(pid,'before-close-clock',max(0,(self.ctrl['end']+20000000-time.monotonic_ns())/1e9));return
     if self.mode=='pause-after-close' and enter and self.reg['closing']:
      self.faulted=True;self.hold(pid,'after-close-commit',max(0,(self.ctrl['end']+20000000-time.monotonic_ns())/1e9));return
     if self.mode=='clock-fail-close' and enter and nr==228 and close_cut:
      regs[14]=99;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;self.events.append(dict(event='clock_failure_injected',at=time.monotonic_ns()))
     if self.mode=='clock-regress-close' and not enter and nr==228 and close_cut:
      putword(pid,args[1],0);putword(pid,args[1]+8,0);self.faulted=True;self.events.append(dict(event='clock_regression_injected',at=time.monotonic_ns()))
     if self.mode in ('owner-death','broker-death') and enter and self.reg['closing']:
      os.kill(pid if self.mode=='owner-death' else self.broker,signal.SIGKILL);self.faulted=True
      if self.mode=='owner-death':return
     if self.mode=='unknown-control-rights' and not enter and nr==47 and self.ctrl['state']==2 and ctypes.c_longlong(regs[10]).value>0:
      putword(pid,args[1]+40,4);self.faulted=True;self.events.append(dict(event='unknown_control_size_injected',at=time.monotonic_ns()))
     if self.mode=='lost-PROCEED' and enter and nr==46:
      msg=readmem(pid,args[1],56);iov=struct.unpack_from('<Q',msg,16)[0];address,length=struct.unpack('<QQ',readmem(pid,iov,16))
      if length==448 and struct.unpack_from('<I',readmem(pid,address+384,4))[0]==7:
       regs[14]=0x7fffffff;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;self.events.append(dict(event='PROCEED_transport_failure',at=time.monotonic_ns()))
    if self.mode=='interloper' and nr==288 and enter and not any(e['event']=='two_connected' for e in self.controller_events):self.accept_held=(pid,status);return
   if self.mode.startswith('peer-context-') and role=='client' and self.seq[pid]==2 and nr==44 and enter and not self.faulted:
    putbyte(pid,regs[13]+int(self.mode.rsplit('-',1)[1]),255);self.faulted=True
   if self.mode=='queued-B' and role=='job-stub' and self.seq[pid]==2 and nr==47 and enter and not self.queue_held:
    # The child's first recv is after its SCRUB packet; owner ATTACH stays permitted.
    self.queue_held=True;self.deferred[pid]='never';self.events.append(dict(event='queued_B_receive_held',pid=pid,at=time.monotonic_ns()));return
  super().stop(pid,status)
  # The base tracer's labels describe its old fixture; override only evidence provenance.
  if self.events and self.events[-1]['event']=='call':self.events[-1].update(registration_authority='native_single_writer',authority='fixture_oracle',schedule_authority='fixture_oracle',schedule_mode=self.mode)
WIRE_MODES={'wrong-context','wrong-generation','wrong-owner','wrong-root','wrong-authority','wrong-C2','wrong-control-id','wrong-family','wrong-version','wrong-kind','wrong-status','wrong-sequence','wrong-end','reserved','short','long','duplicate','silent','no-eof','disconnect','late-ack','rights-1','rights-16','rights-20','interloper','independent-holder','queued-independent-holder'}
def exercise(work,binaries,symbols,env):
 cases=['ordinary','closing-wins','register-wins','close-before-reserve','reserved-no-spawn','partial-prepare','bad-grant','queued-B','pause-before-close','pause-after-close','clock-fail-close','clock-regress-close','lost-PROCEED','retained-writer','wrong-request-b','collect-denied-a','owner-death','broker-death','unknown-control-rights','existing-socket-leaf','pause-after-reserve','control-close-uncertain','peak-rights-16','wrong-grant-scope','late-client-reply','late-terminal-A','peer-interruptions','spurious-poll','partial-reply',*['peer-context-'+str(n) for n in (16,48,80,112,144,176,208)],*sorted(WIRE_MODES)]
 if len(sys.argv)>3:
  selected=set(sys.argv[3].split(','));assert selected<=set(cases);cases=[c for c in cases if c in selected]
 previous=ctypes.c_int();assert LIB.prctl(37,ctypes.byref(previous),0,0,0)==0 and LIB.prctl(36,1,0,0,0)==0
 try:
  for case in cases:
   initial=set(os.listdir('/proc/self/fd'));d=work/case;d.mkdir();owned=[];tr=None;p=None;row=dict(name=case,runtime_qualified=False,registry_decisions='native_single_writer',authority='fixture_oracle',schedule_authority='fixture_oracle',schedule_mode=case);deadline=time.monotonic()+12
   try:
    roles={}
    for slot,role in ((3,'broker'),(4,'client')):
     fd=os.memfd_create('registration-'+role,os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10);owned.append(fd);body=binaries[role].read_bytes();assert os.write(fd,body)==len(body);os.fchmod(fd,0o700);fcntl.fcntl(fd,fcntl.F_ADD_SEALS,47);roles[slot]=fd
    if case=='existing-socket-leaf':(d/'registration.sock').write_bytes(b'occupied')
    p=launch(binaries['owner'],['mercury-pristine-owner'],roles,{},d)
    for fd in owned:os.close(fd)
    owned=[];tr=RegistrationTrace(p,case,symbols,d,env);check(case+'/initial-two',tr.initial==[3,4])
    while (tr.pids or tr.controller and tr.controller.poll() is None) and time.monotonic()<deadline:tr.pump();time.sleep(.00005)
    tr.pump();check(case+'/bounded-completion',not tr.pids and (tr.controller is not None and tr.controller.poll() is not None or case in ('existing-socket-leaf','pause-after-reserve')),p.returncode)
    o=tr.owner;r=tr.reg;c=tr.ctrl;ce=tr.controller_events;row.update(owner=o,registry=r,control=c,controller=ce,snapshots=tr.snapshots,rc=p.returncode,peaks=tr.peaks)
    check(case+'/native-records',r is not None and c is not None and (o is not None if case!='owner-death' else p.returncode==-9 and o is None))
    if case=='owner-death':check(case+'/no-recreated-owner',tr.faulted and not any(x['event']=='EX_acquired' for x in ce))
    if not o or not r or not c:continue
    check(case+'/no-invented-mutex',r['in_transition']==0 and all(x['nr']==228 for x in tr.events if x['event']=='transition_call'))
    check(case+'/finite-journal',r['count']==r['high_water']<=32 and [x['sequence'] for x in r['decisions']]==list(range(1,r['count']+1)))
    check(case+'/no-refund',r['consumed_mask']==sum(1<<i for i,j in enumerate(r['cells']) if j['consumed']) and all(not j['retired'] or j['consumed'] for j in r['cells']))
    check(case+'/bounded-owner',o['turns']<=1024 and o['no_action_turns']<=o['turns'] and o['peak_poll_roles']<=8,o)
    calls=[x for x in tr.events if x['event']=='call'];forks=[x for x in calls if x['nr']==57]
    check(case+'/single-pristine-owner-fork',sum(x['role']=='owner' for x in forks)==1)
    check(case+'/broker-fork-four',all(x['fds']==[0,1,3,4] for x in forks))
    check(case+'/only-two-native-jobs',sum(x['role']=='broker' for x in forks)<=2)
    check(case+'/native-entry-roles',all(x['fds']==([3,4] if x['role']=='broker' else [3,4,5,6]) for x in tr.events if x['event']=='exec'))
    check(case+'/descriptor-ceilings',all(n<={'owner':39,'broker':18,'startup-stub':6,'job-stub':18,'client':20}[role] for role,n in tr.peaks.items()),tr.peaks)
    check(case+'/no-owner-child-pid-lookup',not any(x['role']=='owner' and x['nr']==434 for x in calls))
    allowed={'owner':{0,1,3,5,13,41,44,46,47,48,49,50,53,57,61,62,72,73,138,217,228,231,257,271,288,293,319,424},'startup-stub':{3,72,228,231,292,322},'broker':{3,5,13,46,47,53,55,57,61,62,72,138,217,228,231,257,271,434},'job-stub':{3,5,17,46,47,55,72,228,231,271,292,322},'client':{3,5,17,44,47,48,55,72,138,217,228,231,257,271}}
    check(case+'/known-role-syscalls',all(x['nr'] in allowed[x['role']] for x in calls))
    check(case+'/explicit-role-provenance',bool(calls) and all(x.get('registration_authority')=='native_single_writer' and x.get('authority')=='fixture_oracle' and x.get('schedule_mode')==case for x in calls))
    check(case+'/at-most-one-accepted',sum(x['event']=='return' and x.get('role')=='owner' and x.get('nr')==288 and x['value']>=0 for x in tr.events)<=1)
    if case in ('ordinary','register-wins','closing-wins','partial-prepare','queued-B','independent-holder','queued-independent-holder'):
     check(case+'/closing-committed',r['closing']==1 and c['close_sequence']>0 and c['eof']==1 and c['bytes']==320,(r,c))
     check(case+'/actual-exclusive-acquisition',any(x['event']=='EX_acquired' and x['timely'] and (case=='ordinary' or x['owner_alive']) for x in ce),ce)
     check(case+'/C-probe-no-consumption',any(x['kind']==1 and x['attempt']==2 and x['result']==8 for x in r['decisions']))
     if case!='ordinary':check(case+'/EX-blocked-before-retirement',any(x['event']=='EX_refused' for x in ce),ce)
     check(case+'/keepers-retired-before-success',all(j['retired'] for j in r['cells']) and c['keeper_closed_mask']==3,(r,c))
     check(case+'/A-existing-validation-during-close',o['jobs'][0]['reply_bytes']==256 and o['jobs'][0]['reply_eof']==1 and any(x['kind']==4 and x['attempt']==0 and x['result']==0 and x['sequence']>c['close_sequence'] for x in r['decisions']) if case!='ordinary' else o['jobs'][0]['reply_eof']==1,o)
     if case in ('closing-wins','partial-prepare','queued-B','independent-holder','queued-independent-holder'):check(case+'/B-no-PROCEED',o['jobs'][1]['registered']==o['jobs'][1]['proceeded']==o['jobs'][1]['reply_bytes']==0,o)
     if case=='closing-wins':
      first=next((x['at'] for x in ce if x['event']=='EX_refused'),0);denied=next((x['now'] for x in r['decisions'] if x['kind']==2 and x['attempt']==1 and x['result']),0);check(case+'/EX-wait-while-B-registration-pending',first>0 and denied>first,(first,denied))
     if case=='register-wins':check(case+'/both-registered-before-close',all(j['registered'] and j['proceeded'] and j['reply_eof'] for j in o['jobs'][:2]) and all(x['sequence']<c['close_sequence'] for x in r['decisions'] if x['kind']==2 and x['result']==0),o)
     if case=='queued-B':check(case+'/real-queued-B-control',tr.queue_held and o['jobs'][1]['attached']==1 and o['jobs'][1]['terminal']==1 and o['jobs'][1]['lifetime_eof']==1,o)
    if case in ('close-before-reserve','reserved-no-spawn','bad-grant','wrong-grant-scope'):
     check(case+'/no-job-fork-or-resources',not any(x['role']=='broker' for x in forks) and not any(j['resources_attempted'] for j in o['jobs']))
     check(case+'/reserved-entitlement-exact',r['consumed_mask']==(1 if case=='reserved-no-spawn' else 0),r)
    if case in WIRE_MODES-{'independent-holder','queued-independent-holder'}:
     check(case+'/unavailable-controller-no-EX',any(x['event']=='unavailable' for x in ce) and not any(x['event'].startswith('EX_') for x in ce),ce)
     if case not in ('disconnect','late-ack'):check(case+'/no-close-effect',r['closing']==0,(r,c))
     if case in ('interloper','wrong-context','wrong-generation','wrong-owner','wrong-root','wrong-authority','wrong-C2','wrong-control-id','wrong-family','wrong-version','wrong-kind','wrong-status','wrong-sequence','wrong-end','reserved','short','long','duplicate'):
      check(case+'/existing-validation-unaffected',all(j['registered'] and j['reply_eof'] and j['wait_status']==0 for j in o['jobs'][:2]),o)
     if case=='interloper':check(case+'/queued-legitimate-unavailable',any(x['event']=='two_connected' for x in ce) and any(x['event']=='legitimate_unavailable' for x in ce) and c['accepted']==1,ce)
     if case=='late-ack':check(case+'/lost-late-ACK-keeps-closing',r['closing']==1 and c['close_sequence']>0,(r,c))
    if case in ('pause-before-close','pause-after-close','clock-fail-close','clock-regress-close','unknown-control-rights'):
     check(case+'/fault-reached',tr.faulted)
     check(case+'/controller-no-EX',not any(x['event'].startswith('EX_') for x in ce),ce)
     check(case+'/closing-state-truthful',r['closing']==(1 if case=='pause-after-close' else 0),(r,c))
     if case=='pause-after-close':check(case+'/performed-close-retained',c['close_sequence']>0 and any(x['kind']==3 and x['result']==0 for x in r['decisions']))
    if case=='lost-PROCEED':check(case+'/registration-survives-dispatch-failure',tr.faulted and r['cells'][0]['consumed']==r['cells'][0]['registered']==1 and not o['jobs'][0]['proceeded'] and o['jobs'][0]['terminal']==1,(r,o))
    if case=='retained-writer':check(case+'/EOF-EAGAIN-keeps-keeper-unretired',tr.faulted and o['jobs'][0]['cleanup']==4 and not r['cells'][0]['retired'] and not(c['keeper_closed_mask']&1) and not any(x['event']=='EX_acquired' and x['owner_alive'] for x in ce),(r,o,ce))
    if case=='wrong-request-b':check(case+'/registered-invalid-request-no-reply',tr.changed and r['cells'][1]['registered']==1 and o['jobs'][1]['reply_bytes']==0,(r,o))
    if case in ('collect-denied-a','broker-death'):
     check(case+'/unresolved-no-retirement-success',tr.changed or tr.faulted)
     check(case+'/cleanup-failure-recorded',o['poison']==1 or o['cleanup']!=0,o)
    if case=='queued-independent-holder':
     disposed=next((x['at'] for x in ce if x['event']=='independent_queue_disposed'),0);acquired=next((x['at'] for x in ce if x['event']=='EX_acquired'),0)
     check(case+'/queued-SH-alone-blocks-after-native-retirement',disposed>0 and acquired>disposed and any(x['event']=='EX_refused' and x['at']<disposed for x in ce) and any(all(j['retired'] for j in snap['registry']['cells']) and snap['at']<disposed for snap in tr.snapshots),(disposed,acquired))
    if case=='peak-rights-16':
     cuts=[x for x in tr.events if x['event']=='control_receive_cut'];rights=[x for x in tr.events if x['event']=='return' and x.get('role')=='owner' and x.get('nr')==47 and len(x.get('rights',[]))==16]
     check(case+'/simultaneous-preparation-and16-rights',bool(rights) and any(x['jobs'][1]['state']==3 and x['jobs'][1]['preparation_steps']==9 and len(x['fds'])>=32 for x in cuts),cuts)
     check(case+'/parsed-rights-disposal-and-poison',o['poison']==1 and not r['closing'] and c['outcome']==5,(o,c))
    if case.startswith('peer-context-'):check(case+'/exact-context-rejected',tr.faulted and r['cells'][1]['registered']==1 and o['jobs'][1]['reply_bytes']==0,o)
    if case=='late-client-reply':check(case+'/actual-native-client-timeout',tr.faulted and o['jobs'][0]['reply_eof']==1 and o['jobs'][0]['wait_status']==124*256 and o['overall']==2,o)
    if case=='late-terminal-A':check(case+'/late-observation-preserves-zero-status',tr.faulted and o['jobs'][0]['wait_status']==0 and o['overall']==2,o)
    if case=='peer-interruptions':check(case+'/bounded-peer-interruptions',tr.poll_faults==32 and o['jobs'][0]['action']==4,o)
    if case=='spurious-poll':check(case+'/separate-no-action-accounting',tr.poll_faults==4 and o['no_action_turns']>0,o)
    if case=='partial-reply':check(case+'/partial-send-completes',tr.faulted and o['jobs'][0]['reply_bytes']==256 and o['jobs'][0]['reply_eof']==1,o)
    if case=='existing-socket-leaf':check(case+'/no-rebind-or-repair',not r['consumed_mask'] and not c['accepted'] and c['outcome']==6 and (d/'registration.sock').read_bytes()==b'occupied',(r,c))
    if case=='pause-after-reserve':check(case+'/consumed-expired-no-SPAWN',tr.faulted and r['consumed_mask']==1 and not any(x['role']=='broker' for x in forks) and o['overall']==2,(r,o))
    if case=='control-close-uncertain':check(case+'/close-failure-keeps-performed-state',tr.faulted and r['closing']==1 and c['outcome']==7 and o['poison']==1,(r,c,o))
    for f in d.glob('*.lock'):check(case+'/final-lock-released',free_lock(f))
   except Exception as exc:
    import traceback
    check(case+'/completed',False,repr(exc));row.update(error=repr(exc),traceback=traceback.format_exc())
   finally:
    if tr:
     if tr.controller:
      if tr.controller.poll() is None:tr.controller.kill()
      tr.controller.wait(timeout=2);tr.controller.stdout.close();row['controller_stderr']=tr.controller.stderr.read().decode(errors='replace');tr.controller.stderr.close()
     for pid in list(tr.pids):
      try:os.kill(pid,signal.SIGKILL)
      except ProcessLookupError:pass
     tr.deferred.clear();tr.accept_held=None;until=time.monotonic()+2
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

names=['retention-registration-profile.h','retention-registration-profile.json','retention-registration-owner.c','retention-registration-controller.py']
missing=[n for n in names if not (F/n).is_file()];check('registration-native-sources-present',not missing,missing);td=None
check('registration-platform',platform.system()=='Linux' and platform.machine()=='x86_64')
if not missing and platform.system()=='Linux' and platform.machine()=='x86_64':
 with tempfile.TemporaryDirectory(prefix='mercury-registration-fixture-') as td:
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
    entry=N/'start-linux-x86_64.S' if role=='client' else F/'retention-startup-entry.S';source=F/('retention-launch-client.c' if role=='client' else 'retention-concurrency-broker.c' if role=='broker' else 'retention-registration-owner.c');binary=W/role
    row=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',W,entry,N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env);check(role+'/build',row['rc']==0,row)
    if row['rc']:break
    binaries[role]=binary;undefined=run(['/usr/bin/nm','-u',binary],env);elf=builder.inspect_elf(binary);check(role+'/closed-static-image',not undefined['stdout'] and undefined['rc']==0 and not elf['runtime_dependencies']);nm=run(['/usr/bin/nm','-g',binary],env)
    for key,name in ([('owner','concurrency_observation'),('registry','registration_registry'),('control','registration_control'),('request','registration_request'),('schedule','registration_schedule_oracle'),('grants','registration_grant_oracle')] if role=='owner' else [('broker','concurrency_broker_observation')] if role=='broker' else []):symbols[key]=int(next(x.split()[0] for x in nm['stdout'].splitlines() if x.split()[-1]==name),16)
    builds.append(dict(role=role,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),bytes=binary.stat().st_size,profile=elf))
   if E:
    (E/'normal-build.json').write_text(json.dumps(m,indent=2)+'\n');(E/'fixture-builds.json').write_text(json.dumps(builds,indent=2)+'\n')
    for n in ('startup-table.h','retention-launch-table.h','startup-owner-context.h'):
     if (W/n).exists():(E/n).write_bytes((W/n).read_bytes())
   if len(binaries)==3:codec(W,m,env);exercise(W,binaries,symbols,env)
result=dict(passed=passed,failed=failed,cases=len(observations),helpers=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=td,temporary_root_removed=td is None or not Path(td).exists(),runtime_qualified=False,registry_decisions='native_single_writer',authority='fixture_oracle',schedule_authority='fixture_oracle')
if E:
 for name,value in [('result',result),('helpers',helpers),('observations',observations)]:(E/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
