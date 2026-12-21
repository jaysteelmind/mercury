"""Disconnected native controller construction; origin/grants remain explicit fixture oracles."""
from pathlib import Path
import array,socket,ast,ctypes,fcntl,hashlib,importlib.util,json,os,platform,re,signal,struct,subprocess,sys,tempfile,time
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
OH="consumed spawn_sent offered closed scrubbed attached local_closed proceed_sent result_received collect_sent terminal_received wait_status terminal_bits bootstrap_fd rpc_fd team_dev team_ino start end horizon proceed_at rpc_margin outcome finished result_bits result_status attachment_sent borrowed_source reserved2 reserved3 reserved4 reserved5".split()
BH="consumed fork_attempted fork_created pid owner_closed child_closed offer_sent closed_sent steady_checked collect_received reaped wait_status forced wait_calls wait_start wait_last wait_elapsed outcome phase finished wait_horizon probe_calls collect_calls budget_exhausted reserved3 reserved4 reserved5 reserved6 reserved7 reserved8 reserved9 reserved10".split()
CH="phase start end horizon scrubbed attached proceeded request_sent reply_bytes reply_eof ack closing ex_attempts ex_refused ex_acquired ex_timely ex_closed first_ex_at acquired_at final_now result_sent outcome boot_fd rpc_fd team_fd proceed_at margin io_calls request_bytes reserved1 reserved2 reserved3".split()
EXTRA_CASES=['rights-swapped','short-ATTACH','zero-ATTACH','duplicate-ATTACH','early-RESULT','lost-RESULT','abnormal-exit','clock-failure','clock-regression','clock-equality','late-fork','late-SCRUB','late-send','repeat-EINTR','repeat-EAGAIN','extra-prescrub-FD','broker-child-close','broker-owner-close','owner-rpc-close','owner-team-close','child-ctl-close','child-image-close','child-owner-close','queued-controller-death','retained-bootstrap','peak-preparation-rights','early-controller-ECHILD','foreign-private-pair']
EXTRA_CASES+=['close-before-reserve','close-before-spawn','late-final-clock']
EXTRA_CASES+=['heavy-late-exit','collect-budget-exhausted']
def registry_record(pid,address):
 w=struct.unpack('<276Q',readmem(pid,address,2208));names='kind attempt sequence before after now end result'.split()
 return dict(closing=w[0],poison=w[1],count=w[2],in_transition=w[5],cells=[dict(zip('consumed registered retired denied start end'.split(),w[8+i*6:14+i*6])) for i in range(2)],decisions=[dict(zip(names,w[20+i*8:28+i*8])) for i in range(min(w[2],32))])
def native_record(pid,address,keys):return dict(zip(keys,struct.unpack('<32Q',readmem(pid,address,256))))
class ControllerTrace(BaseTrace):
 def __init__(self,p,case,symbols,d):
  self.mode=case;self.controller_pid=None;self.co=self.bo=self.child=None;self.snapshots=[];self.normalized=0;self.controller_first=False;self.released=False;self.holder=None;self.reg=None;self.wire_calls={};self.extra_faults=0;self.external=None;self.external_release=None;self.external_started=None;self.attachment_rights=[];self.peak_ready=False
  self.traffic_burst=0;self.probe_interruptions=0;self.wait_interruptions=0;self.early_wakes=0
  super().__init__(p,'controller-'+case,symbols,d)
  self.gates=3 if case in ('closing-wins','independent-holder','queued-holder') else 1 if case in ('condition-timeout','peak-preparation-rights') else 2|32 if case=='controller-first' else 0
  if case=='peak-preparation-rights':self.gates=128|2
  if case in ('close-before-reserve','close-before-spawn'):self.gates=8 if case=='close-before-reserve' else 16
  # Initial native stop has already resumed; the first owner syscall applies gates.
 def pump(self):
  super().pump()
  if self.mode=='queued-controller-death' and not self.faulted and self.co and self.co['local_closed'] and self.controller_pid in self.held:
   self.events.append(dict(event='queued-attachment-kill',at=time.monotonic_ns(),owner=self.co,child=self.child));os.kill(self.controller_pid,signal.SIGKILL);self.faulted=True;self.held.pop(self.controller_pid,None)
  if self.external and self.child and self.child['ex_refused'] and self.reg and all(c['retired'] for c in self.reg['cells']):
   if self.external_started is None:self.external_started=time.monotonic()
   if time.monotonic()-self.external_started>.25:
    for item in self.external:
     if isinstance(item,int):os.close(item)
     else:item.close()
    self.external=None;self.external_release=time.monotonic_ns();self.events.append(dict(event='independent-holder-released',at=self.external_release))
  for x in self.events[self.normalized:]:
   if x['event']=='call':x.update(authority='fixture_oracle',registration_authority='native_single_writer',schedule_authority='fixture_oracle',schedule_mode=self.mode)
  self.normalized=len(self.events)
 def stop(self,pid,status):
  role=self.roles[pid];event=status>>16;sig=os.WSTOPSIG(status)
  if event==1 and role=='broker' and self.controller_pid is None:
   before=set(self.pids);super().stop(pid,status);child=next(iter(self.pids-before));self.controller_pid=child;self.roles[child]='controller';self.seq[child]=0;self.events[-1]['controller_child']=True;return
  if sig==signal.SIGSTOP and role=='controller':
   self.events.append(dict(event='controller-prescrub',pid=pid,fds=fdset(pid),at=time.monotonic_ns()))
   if self.mode=='broker-death-prescrub' and not self.faulted:
    os.kill(self.broker,signal.SIGKILL);self.faulted=True;self.hold(pid,'broker-dead-controller-prescrub',1.1);return
   pt(24,pid);return
  if not event and sig==signal.SIGTRAP|0x80:
   info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,pid,88,ctypes.addressof(info));pt(12,pid,0,ctypes.addressof(regs));nr=regs[15];enter=info[0]==1;args=[regs[i] for i in (14,13,12,7,9,8)];original_regs=list(regs)
   if role=='owner':
    self.co=native_record(pid,self.symbols['control_owner'],OH);self.reg=registry_record(pid,self.symbols['registry']);self.current=observation(readmem(pid,self.symbols['owner'],1088));putword(pid,self.symbols['schedule'],self.gates)
    putword(pid,self.symbols['controller_schedule'],2 if self.mode in ('close-before-reserve','close-before-spawn') else 1 if self.mode in ('closing-wins','independent-holder','queued-holder') else 0)
    if self.mode=='borrowed-SH' and 'construction' in self.symbols:putword(pid,self.symbols['construction'],1)
    if self.reg['in_transition'] and enter:self.events.append(dict(event='transition_call',nr=nr,pid=pid,at=time.monotonic_ns()))
    if self.mode=='peak-preparation-rights' and self.current['jobs'][1]['preparation_steps']==9:
     self.peak_ready=True
     if self.controller_pid in self.held:pt(24,self.controller_pid);del self.held[self.controller_pid]
   elif role=='broker':self.bo=native_record(pid,self.symbols['control_broker'],BH)
   elif role=='controller':
    self.child=native_record(pid,self.symbols['control_child'],CH)
    if self.mode in ('closing-wins','independent-holder','queued-holder') and self.child['ex_refused']:self.gates=0
    if self.mode=='controller-first' and nr==231 and enter:self.gates=0
    if self.mode=='slow-exit' and nr==231 and enter and not self.faulted:self.faulted=True;self.hold(pid,'natural-controller-exit',.25);return
    if self.mode in ('heavy-late-exit','collect-budget-exhausted') and nr==231 and enter and not self.faulted:
     self.faulted=True;self.hold(pid,'natural-exit-near-original-horizon',max(0,(self.child['horizon']-250000000-time.monotonic_ns())/1e9));return
    if self.mode=='controller-first' and nr==44 and enter and not self.faulted:putbyte(pid,args[1]+32,255);self.faulted=True
   kind=length=address=iov=None
   if enter and role=='controller' and nr==44 and self.mode=='foreign-private-pair':self.foreign_request=readmem(pid,args[1],args[2])
   if nr==46:
    msg=readmem(pid,args[1],56);iov=struct.unpack_from('<Q',msg,16)[0];address,length=struct.unpack('<QQ',readmem(pid,iov,16))
    if length==512:kind=struct.unpack_from('<I',readmem(pid,address+16,4))[0]
    if enter and role=='owner' and kind==5:
     control=struct.unpack_from('<Q',msg,32)[0];self.attachment_rights=list(struct.unpack('<ii',readmem(pid,control+16,8)))
     self.events.append(dict(event='attachment-cut',pid=pid,at=time.monotonic_ns(),owner=self.co,broker=self.bo,child=self.child,rights=self.attachment_rights))
    if enter and role=='controller' and kind==4:self.events.append(dict(event='scrub-send-cut',pid=pid,at=time.monotonic_ns(),fds=fdset(pid)))
    if enter and role=='broker' and kind==3:self.events.append(dict(event='closed-send-cut',pid=pid,at=time.monotonic_ns(),fds=fdset(pid)))
   self.wire_calls[pid]=(nr,kind,length,address,iov,enter)
   if self.mode=='heavy-late-exit' and role=='broker' and nr==47 and self.bo['closed_sent'] and not self.bo['collect_received']:
    if enter and self.traffic_burst<28:
     self.inject[pid]=-4;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.traffic_burst+=1;self.probe_interruptions+=1
    elif not enter and ctypes.c_longlong(regs[10]).value>=0:self.traffic_burst=0
   if role=='broker' and nr==271 and enter and args[1]==0 and self.bo and self.bo['collect_received']:
    if self.mode=='heavy-late-exit':
     putbytes(pid,args[2],struct.pack('<qq',0,9000000));self.early_wakes+=1
     self.events.append(dict(event='tracer-early-wakeup',pid=pid,at=time.monotonic_ns(),timeout_ns=9000000,authority='fixture_oracle'))
    if self.mode=='collect-budget-exhausted':
     self.inject[pid]=-4;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.wait_interruptions+=1
   if self.mode=='peak-preparation-rights' and role=='controller' and nr==47 and not enter and self.peak_ready and not self.faulted:
    regs[16]-=2;regs[10]=47;pt(13,pid,0,ctypes.addressof(regs))
   if self.mode=='peak-preparation-rights' and role=='owner' and nr==47 and not enter and self.co and self.co['attached'] and args[0]==self.co['rpc_fd'] and ctypes.c_longlong(regs[10]).value>0:
    self.events.append(dict(event='combined-rights-cut',pid=pid,at=time.monotonic_ns(),fds=fdset(pid),owner=self.current));self.gates=0
   if enter and self.mode in ('repeat-EINTR','repeat-EAGAIN') and role=='controller' and nr==44:
    self.inject[pid]=-4 if self.mode=='repeat-EINTR' else -11;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.extra_faults+=1;self.faulted=True
   if enter and self.mode=='queued-controller-death' and role=='controller' and nr==47 and self.child['phase']==2 and pid not in self.held and not self.faulted:
    self.hold(pid,'attachment-remains-queued',1.5);return
   if enter and self.mode=='peak-preparation-rights' and role=='controller' and nr==47 and self.child['phase']==3 and not self.peak_ready:
    self.hold(pid,'await-high-preparation',1.2);return
   if not self.faulted:
    if self.mode=='late-final-clock' and role=='controller' and nr==228 and self.child['phase']==6 and not enter:
     putbytes(pid,args[1],struct.pack('<qq',0,0));self.faulted=True
    if self.mode=='peak-preparation-rights' and enter and role=='controller' and nr==47 and self.peak_ready:
     # Send 16 actual references from the stopped child, while B retains its
     # preparation handles. The owner receives them on its private RPC endpoint.
     scratch=regs[19]-1024;control=scratch+128;iovp=scratch+64;data=scratch+256
     putbytes(pid,control,struct.pack('<Qii',80,1,1)+struct.pack('<16i',*([self.child['team_fd']]*16)))
     putbytes(pid,data,b'x');putbytes(pid,iovp,struct.pack('<QQ',data,1));putbytes(pid,scratch,struct.pack('<QIIQQQQII',0,0,0,iovp,1,control,80,0,0))
     regs[15]=46;regs[14]=self.child['rpc_fd'];regs[13]=scratch;regs[12]=64|16384;pt(13,pid,0,ctypes.addressof(regs));self.inject[pid]=-11;self.faulted=True
    if enter and self.mode=='early-controller-ECHILD' and role=='broker' and nr==61 and args[0]==self.controller_pid:
     self.inject[pid]=-10;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;self.events.append(dict(event='injected-controller-ECHILD',at=time.monotonic_ns(),pid=self.controller_pid))
    if enter and self.mode in ('broker-child-close','broker-owner-close','owner-rpc-close','owner-team-close','child-ctl-close','child-image-close','child-owner-close') and nr==3:
     cut={'broker-child-close':('broker',1),'broker-owner-close':('broker',0),'child-ctl-close':('controller',3),'child-image-close':('controller',4),'child-owner-close':('controller',0)}
     match=self.mode in cut and role==cut[self.mode][0] and args[0]==cut[self.mode][1] and (role=='controller' or self.bo and self.bo['fork_created'])
     if self.mode.startswith('owner-') and len(self.attachment_rights)==2:match=role=='owner' and args[0]==self.attachment_rights[0 if self.mode=='owner-rpc-close' else 1]
     if match:regs[14]=0x7fffffff;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
    if enter and self.mode in ('extra-prescrub-FD','retained-bootstrap') and nr==3 and ((role=='controller' and self.mode=='extra-prescrub-FD' and args[0]==3) or (role=='broker' and self.mode=='retained-bootstrap' and args[0]==0 and self.bo and self.bo['offer_sent'])):
     regs[15]=72;regs[13]=1030;regs[12]=10;pt(13,pid,0,ctypes.addressof(regs));self.inject[pid]=0;self.faulted=True
    if enter and self.mode in ('late-fork','late-SCRUB','late-send') and ((self.mode=='late-fork' and role=='broker' and nr==57) or (self.mode=='late-SCRUB' and role=='controller' and kind==4) or (self.mode=='late-send' and role=='controller' and nr==44)):
     self.faulted=True;self.hold(pid,self.mode,max(0,(self.co['end']+20000000-time.monotonic_ns())/1e9));return
    if self.mode in ('clock-failure','clock-regression','clock-equality') and role=='controller' and nr==228 and self.child['phase']==3:
     if self.mode=='clock-failure' and enter:self.inject[pid]=-5;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
     elif self.mode!='clock-failure' and not enter:
      value=0 if self.mode=='clock-regression' else self.child['end'];putbytes(pid,args[1],struct.pack('<qq',value//1000000000,value%1000000000));self.faulted=True
    if enter and role=='controller' and self.mode=='abnormal-exit' and nr==231:regs[14]=23;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
    if enter and self.mode in ('short-ATTACH','zero-ATTACH','early-RESULT','rights-swapped') and role=='owner' and kind==5:
     if self.mode in ('short-ATTACH','zero-ATTACH'):putword(pid,iov+8,511 if self.mode=='short-ATTACH' else 0)
     elif self.mode=='early-RESULT':putbyte(pid,address+16,8)
     else:control=struct.unpack_from('<Q',msg,32)[0];putbytes(pid,control+16,struct.pack('<ii',*reversed(self.attachment_rights)))
     self.faulted=True
    if self.mode=='duplicate-ATTACH' and role=='owner' and kind==5 and not enter and ctypes.c_longlong(regs[10]).value==512:regs[16]-=2;regs[10]=46;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
    if enter and self.mode=='lost-RESULT' and role=='controller' and kind==8:self.inject[pid]=512;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
    skip=(self.mode=='missing-CLOSED' and role=='broker' and kind==3) or (self.mode=='missing-SCRUB' and role=='controller' and kind==4)
    if enter and skip:
     self.inject[pid]=512;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;self.events.append(dict(event='injected-lost-send',pid=pid,kind=kind,at=time.monotonic_ns()))
    if enter and self.mode in ('wrong-ATTACH-context','wrong-ATTACHED-context','malformed-RESULT','malformed-TERMINAL') and kind=={'wrong-ATTACH-context':5,'wrong-ATTACHED-context':6,'malformed-RESULT':8,'malformed-TERMINAL':10}[self.mode]:
     putbyte(pid,address+32,255);self.faulted=True
    if enter and self.mode=='early-kind' and role=='owner' and kind==5:putbyte(pid,address+16,7);self.faulted=True
    if enter and self.mode in ('rights-short','rights-16','rights-20') and role=='owner' and kind==5:
     control=struct.unpack_from('<Q',readmem(pid,args[1],56),32)[0];right=struct.unpack('<i',readmem(pid,control+16,4))[0];count={'rights-short':1,'rights-16':16,'rights-20':20}[self.mode]
     scratch=regs[19]-512;data=struct.pack('<Qii',16+count*4,1,1)+struct.pack('<'+'i'*count,*([right]*count));putbytes(pid,scratch,data);putword(pid,args[1]+32,scratch);putword(pid,args[1]+40,len(data));self.faulted=True
    if enter and self.mode in ('late-ATTACH','late-PROCEED') and role=='owner' and kind==({'late-ATTACH':5,'late-PROCEED':7}[self.mode]):
     self.faulted=True;self.hold(pid,self.mode,max(0,(self.co['end']+20000000-time.monotonic_ns())/1e9));return
    if enter and role=='controller' and nr==44 and self.mode in ('wrong-RPC-context','short-RPC'):
     if self.mode=='wrong-RPC-context':putbyte(pid,args[1]+32,255)
     else:regs[12]=160;pt(13,pid,0,ctypes.addressof(regs));self.inject[pid]=320
     self.faulted=True
    if enter and role=='owner' and nr==44 and self.mode in ('partial-reply','wrong-reply-context') and args[2]==320:
     if self.mode=='partial-reply':regs[12]=160;pt(13,pid,0,ctypes.addressof(regs))
     else:putbyte(pid,args[1]+32,255)
     self.faulted=True
    if enter and role=='controller' and nr==47 and self.mode=='late-ACK' and self.child['phase']==4:
     self.faulted=True;self.hold(pid,'reply-after-original-RPC-end',max(0,(self.child['end']+20000000-time.monotonic_ns())/1e9));return
    if enter and role=='owner' and self.mode=='pause-after-close' and self.reg['closing']:
     self.faulted=True;self.hold(pid,'owner-after-CLOSE',max(0,(self.co['end']+20000000-time.monotonic_ns())/1e9));return
    if self.mode=='late-EX' and role=='controller' and nr==73 and not enter and ctypes.c_longlong(regs[10]).value==0:
     self.faulted=True;self.hold(pid,'after-EX-kernel-success',max(0,(self.child['horizon']+20000000-time.monotonic_ns())/1e9));return
    if enter and self.mode=='EX-close-uncertain' and role=='controller' and nr==3 and self.child['ex_acquired'] and args[0]==self.child['team_fd']:
     regs[14]=0x7fffffff;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
    if enter and self.mode=='controller-death-before-close' and role=='controller' and nr==44:
     os.kill(pid,signal.SIGKILL);self.faulted=True;return
    if enter and self.mode in ('controller-death-after-close','broker-death','owner-death') and role=='owner' and self.reg['closing']:
     victim=self.controller_pid if self.mode.startswith('controller') else self.broker if self.mode=='broker-death' else pid;os.kill(victim,signal.SIGKILL);self.faulted=True
     if victim==pid:return
    if enter and self.mode=='controller-wait-ECHILD' and role=='broker' and nr==61 and args[0]==self.controller_pid and self.child and self.child['ack']:
     self.inject[pid]=-10;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True;self.events.append(dict(event='injected-controller-ECHILD',at=time.monotonic_ns(),pid=self.controller_pid))
    if self.mode=='duplicate-RESULT' and role=='controller' and nr==46 and kind==8 and not enter and ctypes.c_longlong(regs[10]).value==512:
     regs[16]-=2;regs[10]=46;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
   key=(self.co or {}).get('proceed_sent'),(self.child or {}).get('ex_refused'),(self.child or {}).get('ex_acquired'),(self.bo or {}).get('reaped')
   if not self.snapshots or self.snapshots[-1]['key']!=key:self.snapshots.append(dict(key=key,at=time.monotonic_ns(),owner=self.co,controller=self.child,broker=self.bo))
   if list(regs)!=original_regs or pid in self.inject:
    self.events.append(dict(event='tracer-substitution',pid=pid,role=role,at=time.monotonic_ns(),enter=enter,original_nr=nr,selected_nr=regs[15],original_args=args,selected_args=[regs[i] for i in (14,13,12,7,9,8)],injected_return=self.inject.get(pid),authority='fixture_oracle',mode=self.mode))
  super().stop(pid,status)
  if self.events and self.events[-1].get('pid')==pid and self.events[-1]['event'] in ('call','return'):
   meta=self.wire_calls.get(pid)
   if meta and meta[1] is not None:self.events[-1].update(controller_kind=meta[1],controller_bytes=meta[2])
   if meta and self.events[-1].get('nr')==(1<<64)-1:self.events[-1]['injected_from']=meta[0]

def codec(work,manifest,env):
 source=work/'controller-codec.c';binary=work/'controller-codec'
 source.write_text(r'''#include "retention-controller-profile.h"
int retention_entry(void) {
 unsigned char b[1032];mr_size off=0;long n;unsigned rights=99;
 while(off<sizeof b) {n=lt_raw(0,0,(long)(b+off),sizeof b-off,0,0,0);if(n<=0)return 64;off+=(mr_size)n;}
 return cb_validate(b+8,lt_u32(b),b+520,lt_u32(b+4),&rights) ? 65 : (int)rights;
}
''')
 row=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',source,'-o',binary],env);check('controller-codec/build',row['rc']==0,row)
 if row['rc']:return
 p=bytearray(512);p[:8]=b'MRCB0001';struct.pack_into('<IIIIQ',p,8,512,1,1,0,1);p[32:256]=b'c'*224;struct.pack_into('<QQQ',p,256,10,10000000010,1000000010);p[280:344]=b'i'*64
 records=[]
 def case(name,q,expected,mask,answer):
  row=run([binary],env,data=struct.pack('<II',len(q),mask)+bytes(q).ljust(512,b'\0')[:512]+expected);check('controller-codec/'+name,row['rc']==answer,row);records.append(dict(name=name,actual=row['rc'],expected=answer))
 for kind in range(1,11):
  q=bytearray(p);struct.pack_into('<I',q,16,kind)
  if kind in (5,6,7,8):struct.pack_into('<QQ',q,344,1,2)
  if kind in (8,10):struct.pack_into('<QQQ',q,360,63 if kind==8 else 3,0,20)
  for allowed in range(1,11):case(str(kind)+'/phase-'+str(allowed),q,q,1<<allowed,(1 if kind==2 else 2 if kind==5 else 0) if kind==allowed else 65)
  for off in [0,7,8,12,20,24,32,64,96,128,160,192,224,256,264,272,280,312,384,511]:
   bad=bytearray(q);bad[off]^=255;case(str(kind)+'/field-'+str(off),bad,q,1<<kind,65)
  for length in (0,1,511,513):case(str(kind)+'/length-'+str(length),(q+b'x')[:length],q,1<<kind,65)
  for off in (344,352,360,368,376):
   bad=bytearray(q);bad[off]^=128
   # ATTACH introduces team identity; device values are opaque, inode nonzero.
   accepted=kind==5 and off in (344,352) or kind in (8,10) and off==376
   case(str(kind)+'/tail-'+str(off),bad,q,1<<kind,(2 if kind==5 else 0) if accepted else 65)
  for off in (32,64,96,128,160,192,224,280,312):
   bad=bytearray(q);bad[off:off+32]=b'\0'*32;case(str(kind)+'/zero-id-'+str(off),bad,bad,1<<kind,65)
  for off in (12,24,352):
   if off==352 and kind not in (5,6,7,8):continue
   bad=bytearray(q);bad[off:off+(4 if off==12 else 8)]=b'\0'*(4 if off==12 else 8);case(str(kind)+'/required-'+str(off),bad,bad,1<<kind,65)
  for outcome in range(1,12):
   bad=bytearray(q);struct.pack_into('<I',bad,20,outcome);case(str(kind)+'/status-'+str(outcome),bad,q,1<<kind,0 if kind in (8,10) and outcome<=10 else 65)
  if kind in (8,10):
   for bits in range(128 if kind==8 else 16):
    bad=bytearray(q);struct.pack_into('<I',bad,20,2);struct.pack_into('<Q',bad,360,bits)
    legal=bits in ({0,1,3,7,15,31,47,63} if kind==8 else {0,1,3,5,7})
    case(str(kind)+'/effects-'+str(bits),bad,q,1<<kind,0 if legal else 65)
 if E:(E/'codec.json').write_text(json.dumps(records,indent=2)+'\n')

def probe_budget_unit(work,manifest,env):
 source=work/'probe-budget.c';binary=work/'probe-budget'
 source.write_text(r'''#include "retention-controller-broker.c"
int retention_entry(void) {
 volatile struct cb_broker_observation *o=&controller_broker_observation;
 mr_u64 words[32];
 mr_u64 start,end;int pid,status=0,ok;unsigned i;char output[192];unsigned used=0;
 if(mr_monotonic_ns(&start))return 64;
 end=st_add(start,2*MR_CLIENT_NS);pid=(int)lt_raw(57,0,0,0,0,0,0);
 if(pid<0)return 64;
 if(!pid) {struct lt_time pause={0,500000000};lt_raw(271,0,0,(long)&pause,0,0,0);lt_exit(0);}
 cb_pid=pid;o->consumed=1;o->fork_created=1;o->pid=(unsigned)pid;
 for(i=0;i<1100;++i)cb_probe_child();
 status=cb_wait_child(end,0);
 memcpy(words,(const void *)o,sizeof words);
 ok=!status && o->reaped && !o->wait_status && !o->forced && words[21]==1024 && words[22]>0 && words[22]<=1024 && words[23]==1 && o->wait_calls==words[21]+words[22];
 for(i=0;i<6;++i) {
  mr_u64 value=i<3 ? words[21+i] : i==3 ? o->wait_calls : i==4 ? o->reaped : o->wait_status;
  char digits[24];unsigned n=0;do {digits[n++]=(char)('0'+value%10);value/=10;}while(value);
  while(n)output[used++]=digits[--n];
  output[used++]=i==5 ? '\n' : ' ';
 }
 lt_raw(1,1,(long)output,used,0,0,0);
 /* Test-owned fallback is separate from the native collection observation. */
 if(!o->reaped) {
  lt_raw(62,pid,9,0,0,0,0);
  for(i=0;i<64;++i) {struct lt_time pause={0,1000000};long n=lt_raw(61,pid,(long)&status,1,0,0,0);if(n==pid || n==-10)break;lt_raw(271,0,0,(long)&pause,0,0,0);}
  if(i==64)return 70;
 }
 return ok ? 0 : 65;
}
''')
 row=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env);check('probe-budget-unit/build',row['rc']==0,row)
 if row['rc']==0:
  row=run([binary],env);check('probe-budget-unit/exhaustion-preserves-collection',row['rc']==0,row)
 if E:(E/'probe-budget-source.c').write_bytes(source.read_bytes());(E/'probe-budget.json').write_text(json.dumps(row,indent=2)+'\n')

def exercise(work,binaries,symbols,env):
 cases=['ordinary','closing-wins','register-wins','condition-timeout','controller-first','worker-first','slow-exit','broker-death-prescrub','missing-CLOSED','missing-SCRUB','wrong-ATTACH-context','wrong-ATTACHED-context','early-kind','rights-short','rights-16','rights-20','late-ATTACH','late-PROCEED','wrong-RPC-context','short-RPC','partial-reply','wrong-reply-context','late-ACK','pause-after-close','controller-death-before-close','controller-death-after-close','broker-death','owner-death','independent-holder','queued-holder','late-EX','EX-close-uncertain','malformed-RESULT','duplicate-RESULT','malformed-TERMINAL','controller-wait-ECHILD','borrowed-SH']
 cases+=EXTRA_CASES
 if len(sys.argv)>3:
  chosen=set(sys.argv[3].split(','));assert chosen<=set(cases);cases=[x for x in cases if x in chosen]
 previous=ctypes.c_int();assert LIB.prctl(37,ctypes.byref(previous),0,0,0)==0 and LIB.prctl(36,1,0,0,0)==0
 try:
  for case in cases:
   initial=set(os.listdir('/proc/self/fd'));d=work/case;d.mkdir();(d/'team.lock').write_bytes(b'');owned=[];external=None;foreign=None;tr=None;p=None;row=dict(name=case,runtime_qualified=False,authority='fixture_oracle',schedule_authority='fixture_oracle');limit=time.monotonic()+13
   try:
    if case in ('independent-holder','queued-holder'):
     held=os.open(d/'team.lock',os.O_RDWR|os.O_CLOEXEC);fcntl.flock(held,fcntl.LOCK_SH)
     if case=='queued-holder':
      left,right=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);left.sendmsg([b'q'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[held]))]);os.close(held);external=[left,right]
     else:external=[held]
    roles={}
    for slot,role in ((3,'broker'),(4,'client')):
     fd=os.memfd_create('controller-'+role,os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10);owned.append(fd);data=binaries[role].read_bytes();assert os.write(fd,data)==len(data);os.fchmod(fd,0o700);fcntl.fcntl(fd,fcntl.F_ADD_SEALS,47);roles[slot]=fd
    p=launch(binaries['owner'],['mercury-pristine-owner'],roles,{},d)
    if case=='foreign-private-pair':
     foreign=socket.socketpair(socket.AF_UNIX,socket.SOCK_STREAM);foreign[1].setblocking(False)
    for fd in owned:os.close(fd)
    owned=[];tr=ControllerTrace(p,case,symbols,d);tr.external=external;check(case+'/initial-two',tr.initial==[3,4])
    while tr.pids and time.monotonic()<limit:tr.pump();time.sleep(.00003)
    check(case+'/bounded-completion',not tr.pids)
    o,b,k=tr.co,tr.bo,tr.child;row.update(owner=tr.owner,control_owner=o,control_broker=b,controller=k,rc=p.returncode,peaks=tr.peaks,snapshots=tr.snapshots,registry=tr.reg,external_release=tr.external_release,probe_interruptions=tr.probe_interruptions,wait_interruptions=tr.wait_interruptions,early_wakes=tr.early_wakes)
    check(case+'/native-controller-created',tr.controller_pid is not None)
    check(case+'/actual-native-records',o is not None and b is not None and k is not None)
    calls=[x for x in tr.events if x['event']=='call'];forks=[x for x in calls if x['nr']==57]
    check(case+'/owner-one-fork',sum(x['role']=='owner' for x in forks)==1)
    check(case+'/all-forks-four',all(x['fds']==[0,1,3,4] for x in forks))
    check(case+'/controller-no-fork-exec-connect',not any(x['role']=='controller' and x['nr'] in (41,42,49,50,57,58,59,288,322,435) for x in calls))
    check(case+'/owner-no-public-listener',not any(x['role']=='owner' and x['nr'] in (41,42,49,50,288) for x in calls))
    check(case+'/native-waits-pid-specific',all(0<x['args'][0]<2147483648 for x in calls if x['nr']==61))
    check(case+'/descriptor-ceilings',all(v<={'owner':42,'broker':18,'startup-stub':6,'controller':20,'job-stub':18,'client':20}[r] for r,v in tr.peaks.items()),tr.peaks)
    check(case+'/registry-transition-clock-only',all(x['nr']==228 for x in tr.events if x['event']=='transition_call'))
    check(case+'/scrub-one-closed-two',all(len(x['fds'])==(1 if x['event']=='scrub-send-cut' else 2) for x in tr.events if x['event'] in ('scrub-send-cut','closed-send-cut')))
    check(case+'/both-barriers-before-ATTACH',all(x['owner']['closed']==x['owner']['scrubbed']==1 for x in tr.events if x['event']=='attachment-cut'))
    if not o or not b or not k:continue
    check(case+'/single-consumed-controller',b['consumed']==o['consumed']==1 and b['fork_attempted']==1)
    check(case+'/original-RPC-end',o['end']==min(o['start']+1000000000,o['horizon']))
    check(case+'/finite-controller-calls',k['ex_attempts']<=1024 and b['wait_calls']==b['probe_calls']+b['collect_calls'] and b['wait_calls']<=2048 and b['probe_calls']<=1024 and b['collect_calls']<=1024 and tr.current['turns']<=1024 and tr.current['peak_poll_roles']<=9)
    if case=='heavy-late-exit':
     check(case+'/heavy-probes-preserve-natural-collection',p.returncode==0 and b['reaped'] and not b['forced'] and not b['wait_status'] and b['wait_calls']>1024 and b['probe_calls']>100 and b['collect_calls']>500 and not b['budget_exhausted'],b)
     check(case+'/separate-budgets-original-horizon',b['wait_calls']==b['probe_calls']+b['collect_calls'] and b['wait_horizon']==o['horizon'] and o['horizon']-500000000<b['wait_last']<o['horizon'] and tr.probe_interruptions>=140 and tr.early_wakes>500,b)
    if case=='collect-budget-exhausted':check(case+'/collection-budget-explicit',p.returncode!=0 and b['collect_calls']==1024 and b['budget_exhausted']==2 and b['outcome']==10 and not b['reaped'] and tr.wait_interruptions>500,b)
    if case in ('ordinary','register-wins','worker-first','slow-exit','partial-reply'):
     check(case+'/timely-natural-success',p.returncode==0 and k['ack']==k['ex_acquired']==k['ex_timely']==k['ex_closed']==1 and b['reaped']==1 and b['wait_status']==b['forced']==0,(o,b,k))
     check(case+'/positive-RPC-margin',0<o['rpc_margin']<1000000000 and o['proceed_at']<o['end'],o)
    if case=='closing-wins':
     check(case+'/EX-wait-native-controller',k['ex_refused']>0 and k['ex_acquired']==1)
     check(case+'/B-denied-A-validates',tr.owner['jobs'][1]['proceeded']==0 and tr.owner['jobs'][0]['reply_eof']==1,tr.owner)
     decisions=tr.reg['decisions'];denied=next(x for x in decisions if x['kind']==2 and x['attempt']==1 and x['result']);valid=next(x for x in decisions if x['kind']==4 and x['attempt']==0 and not x['result']);owner_exit=next(x['at'] for x in tr.events if x['event']=='exit' and x['pid']==p.pid)
     check(case+'/validation-during-real-EX-wait',k['first_ex_at']<denied['now'] and k['first_ex_at']<valid['now']<k['acquired_at']<owner_exit)
    if case=='condition-timeout':check(case+'/no-late-PROCEED-or-CLOSE',o['proceed_sent']==0 and k['request_sent']==0 and k['outcome']==2,(o,k))
    if case=='slow-exit':check(case+'/wait-first-exceeds-old32ms',tr.faulted and b['wait_elapsed']>=200000000 and not b['forced'],b)
    if case=='broker-death-prescrub':check(case+'/uncertain-broker-death-no-attachment',tr.faulted and o['attached']==0 and o['outcome']!=0,o)
    if case in ('controller-first','worker-first'):
     exits=[x for x in tr.events if x['event']=='exit'];ce=next(x['at'] for x in exits if x['pid']==tr.controller_pid);we=[x['at'] for x in exits if x['role']=='client']
     check(case+'/actual-exit-order',bool(we) and (ce<min(we) if case=='controller-first' else max(we)<ce),exits)
     check(case+'/no-worker-status-stolen',all(j['wait_status']==0 and j['terminal'] for j in tr.owner['jobs'][:2]),tr.owner)
    if case in ('independent-holder','queued-holder'):
     check(case+'/independent-hold-blocks-after-retirement',tr.external_release is not None and k['ex_acquired'] and k['acquired_at']>tr.external_release and k['ex_refused']>0 and all(c['retired'] for c in tr.reg['cells']),(k,tr.external_release))
     check(case+'/controller-collection-waits-for-real-EX',b['wait_elapsed']>=200000000 and b['reaped'] and not b['forced'],b)
    barrier={'missing-CLOSED','missing-SCRUB','wrong-ATTACH-context','wrong-ATTACHED-context','early-kind','rights-short','rights-16','rights-20','late-ATTACH','borrowed-SH'}
    if case in barrier:check(case+'/no-dispatch-after-bad-bootstrap',o['proceed_sent']==0 and k['request_sent']==0 and not tr.owner['jobs_started'],(o,k))
    if case=='borrowed-SH':check(case+'/same-inode-borrowed-source-refused',o['borrowed_source']==1 and o['attachment_sent']==0 and o['outcome']==5,o)
    if case in ('wrong-RPC-context','short-RPC','wrong-reply-context','late-ACK','pause-after-close','late-PROCEED'):
     check(case+'/no-EX-after-uncertain-RPC',not k['ack'] and not k['ex_acquired'],k)
    if case in ('late-ACK','pause-after-close'):check(case+'/performed-CLOSE-preserved',tr.reg['closing']==1,tr.reg)
    if case in ('wrong-RPC-context','short-RPC','late-PROCEED'):check(case+'/no-unperformed-CLOSE',tr.reg['closing']==0,tr.reg)
    if case=='late-EX':check(case+'/late-EX-effect-retained',k['ex_acquired']==1 and not k['ex_timely'] and k['ex_closed']==1 and k['outcome']==2,k)
    if case=='EX-close-uncertain':check(case+'/EX-close-uncertainty-preserved',k['ex_acquired']==1 and not k['ex_closed'] and k['outcome']==7 and o['outcome']==7,(o,k))
    if case in ('malformed-RESULT','duplicate-RESULT','malformed-TERMINAL'):check(case+'/bad-terminal-evidence-refused',p.returncode!=0 and o['outcome']!=0 and tr.reg['closing']==1,(o,k))
    if case in ('controller-wait-ECHILD','early-controller-ECHILD'):
     at=next(x['at'] for x in tr.events if x['event']=='injected-controller-ECHILD');check(case+'/no-signal-after-ECHILD',not any(x['event']=='call' and x.get('role')=='broker' and x.get('nr')==62 and x['args'][0]==tr.controller_pid and x['at']>at for x in tr.events) and not b['reaped'] and b['outcome']==10,b)
    if case=='early-controller-ECHILD':check(case+'/no-worker-fork-after-lost-custody',sum(x['role']=='broker' for x in forks)==1,forks)
    if case in ('short-ATTACH','zero-ATTACH','early-RESULT','rights-swapped','extra-prescrub-FD','retained-bootstrap','broker-child-close','broker-owner-close','owner-rpc-close','owner-team-close','child-ctl-close','child-image-close','child-owner-close','late-fork','late-SCRUB','queued-controller-death'):
     check(case+'/bootstrap-failure-stops-dispatch',not o['proceed_sent'] and not k['request_sent'] and p.returncode!=0,(o,k))
    if case in ('clock-failure','clock-regression','clock-equality','repeat-EINTR','repeat-EAGAIN','late-send','duplicate-ATTACH'):
     check(case+'/uncertain-controller-no-EX',not k['ack'] and not k['ex_acquired'] and p.returncode!=0,k)
    if case=='late-final-clock':check(case+'/unsent-result-never-observed-sent',not k['result_sent'] and k['outcome']==8 and o['outcome']!=0,k)
    if case.startswith('clock-'):check(case+'/clock-outcome',k['outcome']==(2 if case=='clock-equality' else 3),k)
    if case.startswith('repeat-'):check(case+'/bounded-repeated-interruptions',1<tr.extra_faults<=32,tr.extra_faults)
    if case in ('lost-RESULT','abnormal-exit'):check(case+'/missing-or-bad-completion-refused',o['outcome'] and p.returncode!=0 and tr.reg['closing'],(o,k))
    if case=='queued-controller-death':check(case+'/queue-before-install-observed',any(x['event']=='queued-attachment-kill' and not x['child']['attached'] and x['owner']['attachment_sent'] and x['owner']['local_closed'] for x in tr.events))
    if case=='peak-preparation-rights':check(case+'/combined-preparation-rights-observed',tr.peak_ready and tr.peaks['owner']==34 and not tr.reg['closing'] and any(x['event']=='combined-rights-cut' and len(x['fds'])==34 and x['owner']['jobs'][1]['state']==3 and x['owner']['jobs'][1]['preparation_steps']==9 for x in tr.events),tr.peaks)
    if case=='foreign-private-pair':
     request=tr.foreign_request;foreign[0].sendall(request);foreign[0].shutdown(socket.SHUT_WR)
     check(case+'/separate-pair-no-authority',len(request)==320 and request[:8]==b'MRTC0001' and p.returncode==0 and not any(x['nr'] in (41,42,49,50,288) for x in calls));foreign[1].recv(320)
     try:foreign[0].setblocking(False);foreign[0].recv(1);quiet=False
     except BlockingIOError:quiet=True
     check(case+'/separate-pair-no-native-reply',quiet)
    if case in ('close-before-reserve','close-before-spawn'):check(case+'/native-CLOSE-before-worker-fork',tr.reg['closing']==1 and k['ack'] and k['ex_acquired'] and sum(x['role']=='broker' for x in forks)==1,(o,k,tr.owner))
    if case=='broker-death-prescrub':
     held=next(x for x in tr.events if x['event']=='controller-prescrub');check(case+'/prescrub-still-has-broker-control',held['fds']==[0,1,3,4] and o['attached']==0,held)
    if case not in ('ordinary','closing-wins','register-wins','condition-timeout','worker-first','independent-holder','queued-holder','borrowed-SH','foreign-private-pair','close-before-reserve','close-before-spawn'):check(case+'/fault-exercised',tr.faulted)
    check(case+'/lock-released',free_lock(d/'team.lock'))
   except Exception as exc:
    import traceback
    check(case+'/completed',False,repr(exc));row.update(error=repr(exc),traceback=traceback.format_exc())
   finally:
    if foreign:
     for item in foreign:item.close()
    if tr:
     if tr.external:
      for item in tr.external:
       if isinstance(item,int):os.close(item)
       else:item.close()
      tr.external=None
     external=None
     for pid in list(tr.pids):
      try:os.kill(pid,signal.SIGKILL)
      except ProcessLookupError:pass
     tr.held.clear();tr.deferred.clear();until=time.monotonic()+2
     while tr.pids and time.monotonic()<until:tr.pump();time.sleep(.0001)
     tr.close();row['trace']=tr.events
    elif p:
     try:os.kill(p.pid,signal.SIGKILL);_,status=os.waitpid(p.pid,0);p.returncode=os.waitstatus_to_exitcode(status)
     except (ProcessLookupError,ChildProcessError):pass
    if external:
     for item in external:
      if isinstance(item,int):os.close(item)
      else:item.close()
    for fd in owned:os.close(fd)
    clean=False
    for _ in range(1000):
     try:pid,status=os.waitpid(-1,os.WNOHANG)
     except ChildProcessError:clean=True;break
     if not pid:time.sleep(.001)
    check(case+'/owned-collected',p is not None and p.returncode is not None and clean);check(case+'/parent-FDs-restored',set(os.listdir('/proc/self/fd'))==initial)
    row.update(collected=p is not None and p.returncode is not None,children_collected=clean);observations.append(row)
 finally:assert LIB.prctl(36,previous.value,0,0,0)==0

names=['retention-controller-profile.h','retention-controller-profile.json','retention-controller-body.h','retention-controller-owner.c','retention-controller-broker.c']
missing=[n for n in names if not (F/n).is_file()];check('controller-native-sources-present',not missing,missing);td=None
check('controller-platform',platform.system()=='Linux' and platform.machine()=='x86_64')
if not missing and platform.system()=='Linux' and platform.machine()=='x86_64':
 waits=[]
 for name in ('retention-controller-broker.c','retention-startup-body.h','retention-job-body.h','retention-job-launch.h'):
  waits+=re.findall(r'(?:lt_raw|st_raw)\(61,([^,]+),',(F/name).read_text())
 check('native-waits-statically-exact-child',bool(waits) and set(waits)<={'cb_pid','pid','o->child_pid'},waits)
 with tempfile.TemporaryDirectory(prefix='mercury-controller-fixture-') as td:
  W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir();env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
  row=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'normal'],env);check('normal-build',row['rc']==0,row)
  if row['rc']==0:
   m=json.loads((W/'normal/manifest.json').read_text());check('normal-unavailable-unchanged',m['production_entry']=='unavailable' and m['builds'][0]['bytes']==9280 and m['builds'][0]['sha256']=='3df966ae7aee2e7a4bd941b7e54029c6d24cf34f3ba14b7902bcfc5756eca628')
   ordinary=run([W/'normal/retention-client'],env);check('normal-direct-entry-unavailable',ordinary['rc']==2 and not ordinary['stdout'] and not ordinary['stderr'],ordinary)
   s=json.loads((F/'retention-startup-profile.json').read_text());rules=s['kinds'][2]['stage_rules'];(W/'startup-table.h').write_text('static const unsigned st_stage_masks[6]={0,'+','.join(str(x['effect_mask']) for x in rules)+'};\nstatic const unsigned st_stage_required[6]={0,'+','.join(str(x['required_effects']) for x in rules)+'};\n')
   l=json.loads((F/'retention-launch-profile.json').read_text());(W/'retention-launch-table.h').write_text('static const unsigned lt_rights[11]={0,'+','.join(str(x['rights']) for x in l['kinds'])+'};\nstatic const unsigned lt_masks[11]={0,'+','.join(str(x['allowed_effect_mask']) for x in l['kinds'])+'};\nstatic const int lt_exact[11]={0,'+','.join(str(x['exact_effects'] if x['exact_effects'] is not None else -1) for x in l['kinds'])+'};\n')
   binaries={};symbols={};builds=[];spec=importlib.util.spec_from_file_location('native_builder',N/'build-retention-client.py');builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
   for role in ('client','broker','owner'):
    if role=='owner':
     identity=b'G'*32+b'O'*32+hashlib.sha256(binaries['broker'].read_bytes()).digest()+hashlib.sha256(binaries['client'].read_bytes()).digest();(W/'startup-owner-context.h').write_text('static const unsigned char startup_identity[128]={'+','.join(str(b) for b in identity)+'};\n')
    entry=N/'start-linux-x86_64.S' if role=='client' else F/'retention-startup-entry.S';source=F/('retention-launch-client.c' if role=='client' else 'retention-controller-broker.c' if role=='broker' else 'retention-controller-owner.c');binary=W/role
    row=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',W,entry,N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env);check(role+'/build',row['rc']==0,row)
    if row['rc']:break
    binaries[role]=binary;undefined=run(['/usr/bin/nm','-u',binary],env);elf=builder.inspect_elf(binary);check(role+'/closed-static-image',not undefined['stdout'] and undefined['rc']==0 and not elf['runtime_dependencies']);nm=run(['/usr/bin/nm','-g',binary],env)
    for key,name in ([('owner','concurrency_observation'),('registry','registration_registry'),('control_owner','controller_owner_observation'),('schedule','registration_schedule_oracle'),('controller_schedule','controller_schedule_oracle')] if role=='owner' else [('broker','concurrency_broker_observation'),('control_broker','controller_broker_observation'),('control_child','controller_child_observation')] if role=='broker' else []):symbols[key]=int(next(x.split()[0] for x in nm['stdout'].splitlines() if x.split()[-1]==name),16)
    if role=='owner':
     hits=[x.split()[0] for x in nm['stdout'].splitlines() if x.split()[-1]=='controller_construction_oracle']
     if hits:symbols['construction']=int(hits[0],16)
    builds.append(dict(role=role,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),bytes=binary.stat().st_size,profile=elf))
   if E:
    (E/'normal-build.json').write_text(json.dumps(m,indent=2)+'\n');(E/'fixture-builds.json').write_text(json.dumps(builds,indent=2)+'\n')
    for n in ('startup-table.h','retention-launch-table.h','startup-owner-context.h'):
     if (W/n).exists():(E/n).write_bytes((W/n).read_bytes())
   if len(binaries)==3:codec(W,m,env);probe_budget_unit(W,m,env);exercise(W,binaries,symbols,env)
result=dict(passed=passed,failed=failed,cases=len(observations),helpers=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=td,temporary_root_removed=td is None or not Path(td).exists(),runtime_qualified=False,registry_decisions='native_single_writer',authority='fixture_oracle',schedule_authority='fixture_oracle')
if E:
 for name,value in [('result',result),('helpers',helpers),('observations',observations)]:(E/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
