"""Disconnected fixed storage executor. All authority inputs are fixture oracles."""
from pathlib import Path
import array,ast,ctypes,fcntl,hashlib,json,os,random,signal,socket,struct,subprocess,sys,tempfile,time
R=Path(sys.argv[1]).resolve();N=R/'packaging/native';F=R/'tests/fixtures'
E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
passed=failed=0
NS=1000000000;MAXORD=(1<<53)-1

def check(name,ok,detail=''):
 global passed,failed
 if ok:passed+=1;print('PASS '+name,flush=True)
 else:failed+=1;print('FAIL '+name+' '+str(detail)[:1200],flush=True)
def run(args,env,data=None,timeout=60):
 p=subprocess.run(list(map(str,args)),input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env,timeout=timeout)
 return p

def u(p,o,n=8):return int.from_bytes(p[o:o+n],'little')
def put(p,o,v,n=8):p[o:o+n]=v.to_bytes(n,'little')
def header(magic,n,kind=1):
 p=bytearray(n);p[:8]=magic.encode();struct.pack_into('<IIIIQ',p,8,n,1,kind,0,1);return p

def query():
 p=header('MRXQ0001',512)
 for i in range(11):p[32+32*i:64+32*i]=bytes([17+i])*32
 p[432:464]=b'R'*32;p[464:496]=b'S'*32
 for o,v in [(384,11),(392,22),(400,10),(408,10+10*NS),(416,10+NS),(424,512)]:put(p,o,v)
 return p

def service(kind=1):
 p=header('MRXE0001',512,kind);p[32:256]=b'c'*224;p[280:344]=b'i'*64
 for o,v in [(256,10),(264,10+NS),(272,10+10*NS)]:put(p,o,v)
 if kind in (8,10):put(p,352,3);put(p,368,20)
 return p

def result(q=None):
 q=q or query();p=header('MRXR0001',128,0);put(p,20,127,4);put(p,24,0x01021994)
 p[32:64]=q[128:160];p[64:96]=q[256:288]
 for o,v in [(96,u(q,416)),(104,20),(112,512)]:put(p,o,v)
 return p

def job(kind=1):
 q=query();p=header('MRXJ0001',1024,kind)
 for a,b in [(32,32),(64,64),(96,96),(160,128),(192,160),(224,432),(256,256),(288,352),(320,464)]:p[a:a+32]=q[b:b+32]
 p[128:160]=b'X'*32;p[352:376]=q[400:424]
 if kind==1:p[512:]=q
 if kind==2:put(p,376,3)
 if kind==4:put(p,376,63);p[384:512]=result(q)
 return p

def valid_q(p,expected,now,dev,ino):
 if len(p)!=512 or p[:8]!=b'MRXQ0001' or u(p,8,4)!=512 or u(p,12,4)!=1 or u(p,16,4)!=1 or u(p,20,4) or not 1<=u(p,24)<=MAXORD:return False
 if any(not any(p[o:o+32]) for o in [*range(32,384,32),432,464]) or any(p[496:]):return False
 if not dev or not ino or u(p,384)!=dev or u(p,392)!=ino or u(p,424)!=512:return False
 s,h,e=[u(p,o) for o in (400,408,416)]
 if not s or s>(1<<64)-1-10*NS or not s<h<=s+10*NS or e!=min(s+NS,h) or not s<=now<e:return False
 return expected is None or p==expected

def valid_r(p,q,now):
 if len(p)!=128 or p[:8]!=b'MRXR0001' or u(p,8,4)!=128 or u(p,12,4)!=1:return False
 status,bits=u(p,16,4),u(p,20,4);fs=u(p,24);end,at,written=[u(p,o) for o in (96,104,112)];err=u(p,120,4)
 if status>10 or bits&~127 or u(p,124,4) or err and err<0xfffff001:return False
 if p[32:64]!=q[128:160] or p[64:96]!=q[256:288] or end!=u(q,416):return False
 if written>512 or written and not bits&2:return False
 for a,b in [(2,1),(4,2),(8,4),(16,8),(32,2),(64,32)]:
  if bits&a and not bits&b:return False
 if bits&4 and written!=512 or at<u(q,400) or now<at:return False
 if status==0 and (bits!=127 or written!=512 or fs not in (0xef53,0x01021994,0x858458f6) or err or at>=end or now>=end):return False
 return True

def oracle(f,p,expected,mask,now,dev,ino):
 try:
  if f==3:return 0 if valid_q(p,expected,now,dev,ino) else 65
  if f==4:return 0 if valid_r(p,expected,now) else 65
  size=512 if f==1 else 1024
  if len(p)!=size or p[:8]!=(b'MRXE0001' if f==1 else b'MRXJ0001') or u(p,8,4)!=size or u(p,12,4)!=1:return 65
  k,st=u(p,16,4),u(p,20,4)
  if not 1<=k<=(10 if f==1 else 4) or not mask&(1<<k) or st>10:return 65
  if f==1:
   if u(p,24)!=1 or st and k not in (8,10) or any(not any(p[o:o+32]) for o in [*range(32,256,32),280,312]) or any(p[376:]):return 65
   if p[24:344]!=expected[24:344]:return 65
   s,e,h=[u(p,o) for o in (256,264,272)]
   if not s or s>(1<<64)-1-NS or h<=s or e!=min(s+NS,h):return 65
   ordinal,bits,wait,at=[u(p,o) for o in (344,352,360,368)]
   if k in (8,10):
    if bits&~7 or not (at>=s or st==3 and at==0):return 65
    if k==8:
     if ordinal>MAXORD or wait or bits&2 and not bits&1 or st==0 and bits!=3:return 65
    else:
     if ordinal or wait>0xffffffff or bits&6 and not bits&1 or not bits&2 and wait or st==0 and (bits!=3 or wait):return 65
   elif ordinal or bits or wait or at:return 65
   return 1 if k==2 else 0
  if not 1<=u(p,24)<=MAXORD or st and k!=4 or any(not any(p[o:o+32]) for o in range(32,352,32)):return 65
  if p[24:376]!=expected[24:376]:return 65
  s,h,e=[u(p,o) for o in (352,360,368)]
  if not s or s>(1<<64)-1-10*NS or not s<h<=s+10*NS or e!=min(s+NS,h):return 65
  bits=u(p,376)
  if k!=4 and any(p[384:512]) or k!=1 and any(p[512:]):return 65
  if k==1:
   if bits or not valid_q(p[512:],None,now,u(p,896),u(p,904)):return 65
   q=p[512:]
   if p[24:32]!=q[24:32] or p[352:376]!=q[400:424]:return 65
   if any(p[a:a+32]!=q[b:b+32] for a,b in [(32,32),(64,64),(96,96),(160,128),(192,160),(224,432),(256,256),(288,352),(320,464)]):return 65
  elif k==2:
   if bits!=3:return 65
  elif k==3:
   if bits:return 65
  else:
   if bits&~63 or any(bits&a and not bits&b for a,b in [(2,1),(4,1),(8,4),(16,2)]) or bits&32 and (bits!=63 or st) or st==0 and bits!=63:return 65
   if st!=u(p,400,4) or not valid_r(p[384:512],expected[512:],now):return 65
  return 1 if k==1 else 0
 except (IndexError,ValueError):return 65

def codec(work,m,env):
 source=work/'codec.c';binary=work/'codec'
 source.write_text('''#include "retention-executor-profile.h"
int retention_entry(void) {
 unsigned char b[2088],answer;mr_size used;long n;unsigned rights,st;
 for(;;){used=0;while(used<sizeof b){n=lt_raw(0,0,(long)(b+used),sizeof b-used,0,0,0);if(!n)return used?64:0;if(n<0)return 64;used+=(mr_size)n;}
 rights=0;switch(lt_u32(b)) {
 case 1:st=xe_validate(b+40,lt_u32(b+4),b+1064,lt_u32(b+8),&rights);break;
 case 2:st=xj_validate(b+40,lt_u32(b+4),b+1064,lt_u32(b+8),&rights,lt_u64(b+16));break;
 case 3:st=xq_validate(b+40,lt_u32(b+4),b+1064,lt_u64(b+16),lt_u64(b+24),lt_u64(b+32));break;
 default:st=xr_validate(b+40,lt_u32(b+4),b+1064,lt_u64(b+16));break;}
 answer=st?65:(unsigned char)rights;if(lt_raw(1,1,(long)&answer,1,0,0,0)!=1)return 64;}
}
''')
 p=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',source,'-o',binary],env)
 check('codec/build',p.returncode==0,p.stderr.decode())
 if p.returncode:return
 cases=[];rng=random.Random(58319)
 def add(name,f,p,e,mask=2046,now=30,dev=11,ino=22):cases.append((name,struct.pack('<IIIIQQQ',f,len(p),mask,0,now,dev,ino)+bytes(p).ljust(1024,b'\0')[:1024]+bytes(e).ljust(1024,b'\0')[:1024],oracle(f,p,e,mask,now,dev,ino)))
 for f,values,e in [(1,[service(k) for k in range(1,11)],service()),(2,[job(k) for k in range(1,5)],job()),(3,[query()],query()),(4,[result()],query())]:
  for k,p in enumerate(values,1):
   name=f'{f}/{k}'
   add(name+'/ordinary',f,p,e)
   for phase in range(1,11):add(name+'/phase-'+str(phase),f,p,e,1<<phase)
   for n in [0,1,len(p)-1,len(p)+1]:add(name+'/length-'+str(n),f,(p+b'X')[:n],e)
   for off in range(len(p)):
    q=bytearray(p);q[off]^=255;add(name+'/byte-'+str(off),f,q,e)
   for st in range(12):
    q=bytearray(p);put(q,16 if f==4 else 20,st,4);add(name+'/status-'+str(st),f,q,e)
   for bits in range(256):
    q=bytearray(p);put(q,352 if f==1 else 376 if f==2 else 20,bits,4 if f>=3 else 8);add(name+'/effects-'+str(bits),f,q,e)
   for now in [0,9,10,20,10+NS-1,10+NS,10+10*NS]:add(name+'/clock-'+str(now),f,p,e,now=now)
  for j in range(1000):
   p=bytearray(rng.choice(values));expected=bytearray(e)
   for _ in range(rng.randrange(1,5)):
    dst=rng.choice([p,expected]);off=rng.randrange(len(dst));dst[off]=rng.randrange(256)
   add(f'{f}/random-{j}',f,p,expected)
 data=b''.join(c[1] for c in cases);p=run([binary],env,data,timeout=45)
 check('codec/batch-complete',p.returncode==0 and len(p.stdout)==len(cases),[p.returncode,len(p.stdout),len(cases),p.stderr.decode()])
 rows=[]
 for (name,_,expected),actual in zip(cases,p.stdout):check('codec/'+name,actual==expected,[actual,expected]);rows.append(dict(name=name,actual=actual,expected=expected))
 if E:(E/'codec.json').write_text(json.dumps(rows)+'\n')

# Reuse only the owned-process launch/ptrace utilities, never an old test runner.
utilities={"__name__":"executor_test_utilities"};tree=ast.parse((F/'retention-startup.py').read_text())
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,(ast.Import,ast.ImportFrom)) or isinstance(n,ast.FunctionDef) and n.name in {'pt','readmem','putbyte','fdset','launch'}],type_ignores=[]),str(F/'retention-startup.py'),'exec'),utilities)
LIB=ctypes.CDLL(None,use_errno=True);LIB.ptrace.restype=ctypes.c_long;LIB.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p];utilities['LIB']=LIB
pt,readmem,fdset,launch=[utilities[n] for n in ('pt','readmem','fdset','launch')]
XCH='phase armed ready stopped status boot_fd slot_fd claim_fd start startup_end service_end last ordinal accepted completed scan_count report_sent result_sent recv_calls send_calls close_calls clock_reads first_create_at final_commit_at r0 r1 r2 r3 r4 r5 r6 r7'.split()
XJH='ordinal status local storage filesystem written create_calls write_calls file_sync_calls dir_sync_calls claim_close_attempt claim_closed slot_close_attempt slot_closed scan_status input_valid proceeded committed completion raw_error start end recv_calls send_calls'.split()
def child_record(pid,address):
 w=struct.unpack('<104Q',readmem(pid,address,832));o=dict(zip(XCH,w[:32]));o['jobs']=[dict(zip(XJH,w[32+24*i:56+24*i])) for i in range(3)];return o

def putmem(pid,address,data):
 for off in range(0,len(data),8):
  part=data[off:off+8];old=readmem(pid,address+off,8);pt(5,pid,address+off,int.from_bytes(part+old[len(part):],'little'))

class BodyTrace:
 def __init__(self,p,address,case):
  self.p=p;self.address=address;self.case=case;self.events=[];self.obs=None;self.faulted=False;self.inject=None;self.held=0;self.done=False;self.code=None;self.clock=None
  got,status=os.waitpid(p.pid,0);assert got==p.pid and os.WIFSTOPPED(status)
  self.initial=fdset(p.pid);pt(0x4200,p.pid,0,1|0x100000);pt(24,p.pid)
 def pump(self):
  if self.done:return
  if self.held:
   if time.monotonic()<self.held:return
   self.held=0;pt(24,self.p.pid)
  got,status=os.waitpid(self.p.pid,os.WNOHANG)
  if not got:return
  if os.WIFEXITED(status) or os.WIFSIGNALED(status):self.done=True;self.code=os.waitstatus_to_exitcode(status);return
  sig=os.WSTOPSIG(status)
  if sig!=signal.SIGTRAP|0x80:pt(24,self.p.pid,0,0 if sig==signal.SIGTRAP else sig);return
  info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,self.p.pid,88,ctypes.addressof(info));pt(12,self.p.pid,0,ctypes.addressof(regs));enter=info[0]==1;nr=regs[15];args=[regs[i] for i in (14,13,12,7,9,8)]
  self.obs=child_record(self.p.pid,self.address);o=self.obs;j=o['jobs'][max(0,o['accepted']-1)]
  row=dict(event='call' if enter else 'return',nr=nr,args=args,at=time.monotonic_ns(),phase=o['phase'],ordinal=o['ordinal'],fds=fdset(self.p.pid));self.events.append(row)
  if enter and nr==3:
   try:row['target']=os.readlink(f'/proc/{self.p.pid}/fd/{args[0]}')
   except FileNotFoundError:row['target']='absent'
  if enter and nr==257:row['path']=readmem(self.p.pid,args[1],16).split(b'\0')[0].decode(errors='replace')
  if enter and nr==46:
   msg=readmem(self.p.pid,args[1],56);iv=u(msg,16);adr,length=struct.unpack('<QQ',readmem(self.p.pid,iv,16));row['packet']=readmem(self.p.pid,adr,length).hex()
  if not enter and self.inject is not None:
   regs[10]=self.inject&((1<<64)-1);pt(13,self.p.pid,0,ctypes.addressof(regs));self.inject=None
   if self.clock:
    now=time.monotonic_ns();putmem(self.p.pid,self.clock,struct.pack('<qq',now//NS,now%NS));self.clock=None
  if enter:
   fault=None
   if self.case in ('send-EINTR','send-EAGAIN') and nr==46:fault=-4 if self.case=='send-EINTR' else -11
   if self.case in ('recv-EINTR','recv-EAGAIN') and nr==47 and o['phase']==3:fault=-4 if self.case=='recv-EINTR' else -11
   if self.case in ('write-EINTR','write-zero','write-ENOSPC','write-short') and nr==1:
    if self.case=='write-EINTR':fault=-4
    elif not self.faulted:
     if self.case=='write-short':regs[12]=17;pt(13,self.p.pid,0,ctypes.addressof(regs));self.faulted=True
     else:fault=0 if self.case=='write-zero' else -28
   if not self.faulted:
    if self.case=='short-send' and nr==46 and o['phase']==1:fault=511
    if self.case=='late-final-clock' and nr==228 and o['phase']==9:
     putmem(self.p.pid,args[1],struct.pack('<qq',j['end']//NS,j['end']%NS));fault=0
    if self.case in ('file-sync-EIO','dir-sync-EIO','sync-EINTR') and nr==74 and (o['phase']==7 if self.case!='dir-sync-EIO' else o['phase']==8):fault=-4 if self.case=='sync-EINTR' else -5
    if self.case in ('claim-close-uncertain','slot-close-uncertain') and nr==3 and o['phase']==9 and args[0]==o['claim_fd' if self.case.startswith('claim') else 'slot_fd']:fault=-4
    if self.case in ('clock-failure','clock-regression','clock-equality') and nr==228 and o['phase']==5:
     if self.case=='clock-failure':fault=-5
     else:
      at=0 if self.case=='clock-regression' else j['end'];putmem(self.p.pid,args[1],struct.pack('<qq',at//NS,at%NS));fault=0
    if self.case=='interjob-leak' and nr==228 and o['completed']==1 and o['phase']==3:
     self.clock=args[1];regs[15]=72;regs[14]=3;regs[13]=1030;regs[12]=100;pt(13,self.p.pid,0,ctypes.addressof(regs));self.inject=0;self.faulted=True;row['injected']='extra-fd-between-jobs'
    if self.case=='queued-rights' and nr==74 and o['phase']==7:
     self.held=time.monotonic()+.2;self.faulted=True;row['held']=True;return
    if self.case in ('late-file-sync','late-result') and ((nr==74 and o['phase']==7) if self.case=='late-file-sync' else nr==46 and o['phase']==10):
     self.held=time.monotonic()+max(.001,(j['end']+20000000-time.monotonic_ns())/NS);self.faulted=True;row['held']=True;return
    if self.case=='result-lost' and nr==46 and o['phase']==10:fault=1024
   if fault is not None:
    regs[15]=(1<<64)-1;pt(13,self.p.pid,0,ctypes.addressof(regs));self.inject=fault;self.faulted=True;row['injected']=fault
  pt(24,self.p.pid)

def live_query(ctx,slot,ordinal,start,horizon):
 q=header('MRXQ0001',512);put(q,24,ordinal);q[32:128]=ctx[32:128]
 for off,tag in [(128,b'G'),(160,b'H'),(256,b'Q'),(432,b'V'),(464,b'T')]:q[off:off+32]=tag*32;put(q,off,ordinal)
 put(q,160,1) # All three fixture grants name the selected H1 head.
 q[192:256]=ctx[160:224];q[288:320]=b'W'*32;q[320:352]=b'P'*32;q[352:384]=b'D'*32
 st=slot.stat()
 for off,v in [(384,st.st_dev),(392,st.st_ino),(400,start),(408,horizon),(416,min(start+NS,horizon)),(424,512)]:put(q,off,v)
 return q

def live_job(ctx,q):
 p=header('MRXJ0001',1024);put(p,24,u(q,24));p[128:160]=ctx[224:256];p[352:376]=q[400:424];p[512:]=q
 for a,b in [(32,32),(64,64),(96,96),(160,128),(192,160),(224,432),(256,256),(288,352),(320,464)]:p[a:a+32]=q[b:b+32]
 return p

def body_cases(work,binary,address,env):
 cases=['ordinary','gap','duplicate','same-slot','busy','stop-pending','interjob-leak','extra-0','extra-1','extra-2','extra-100','extra-100-limit','rights-0','rights-16','rights-17','rights-32','short','wrong-context','write-EINTR','write-zero','write-ENOSPC','write-short','file-sync-EIO','dir-sync-EIO','sync-EINTR','claim-close-uncertain','slot-close-uncertain','clock-failure','clock-regression','clock-equality','late-file-sync','late-result','result-lost','existing-empty','existing-partial','existing-full','existing-symlink','fresh-epoch-old-grant','ordinal-overflow','queued-rights','zero-ATTACH','oversized-ATTACH','send-EINTR','send-EAGAIN','recv-EINTR','recv-EAGAIN','short-send','late-final-clock','counterfeit-restart-1','counterfeit-restart-2']
 old_context=old_job=None;old_directory=None
 for case in cases:
  d=old_directory if case=='counterfeit-restart-2' else work/('body-'+case)
  if case!='counterfeit-restart-2':d.mkdir()
  slots=[]
  for i in range(3):
   slot=d/str(i)
   if case!='counterfeit-restart-2':slot.mkdir()
   slots.append(slot)
  if case=='counterfeit-restart-2':
   check('body/counterfeit-restart/old-record-before-loss',(slots[0]/'claim').read_bytes()==old_job[512:])
   (slots[0]/'claim').unlink() # Explicit fixture loss, never helper cleanup or a production repair.

  a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);a.setblocking(False);b.setblocking(False)
  retained=None;pipe_read=pipe_write=None;queued=[];queue_target=None;queue_checked=False
  if case.startswith('existing-'):
   retained=b'' if case=='existing-empty' else b'old-partial' if case=='existing-partial' else b'old-full'*64
   if case=='existing-symlink':(slots[0]/'claim').symlink_to('missing')
   else:(slots[0]/'claim').write_bytes(retained)
  if case.startswith('rights-') and case!='rights-0':pipe_read,pipe_write=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK);queue_target=os.readlink('/proc/self/fd/'+str(pipe_write))
  image=os.open(binary,os.O_RDONLY|os.O_CLOEXEC);roles={3:b.fileno(),4:image};extra=None
  if case.startswith('extra-'):extra=os.open('/dev/null',os.O_RDONLY);roles[int(case.split('-')[1])]=extra
  p=launch(binary,['executor-body-fixture'],roles,{},d,lower=case.endswith('-limit'));os.close(image);b.close()
  if extra is not None:os.close(extra)
  tr=BodyTrace(p,address,case);messages=[];ctx=service();start=time.monotonic_ns();put(ctx,256,start);put(ctx,264,start+NS);put(ctx,272,start+10*NS)
  if case=='counterfeit-restart-2':ctx=bytearray(old_context)
  a.send(ctx)
  deadline=time.monotonic()+5;armed=False;active=None;index=0;stop=False;result_count=0;sent=[]
  try:
   while not tr.done and time.monotonic()<deadline:
    tr.pump()
    if case=='queued-rights' and tr.held and not queue_checked:
     lock=d/'queue.lock';lock.write_bytes(b'');held=os.open(lock,os.O_RDWR|os.O_CLOEXEC);fcntl.flock(held,fcntl.LOCK_SH)
     pipe_read,pipe_write=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK);a.sendmsg([b'x'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[held,pipe_write]))]);os.close(held);os.close(pipe_write);pipe_write=None
     probe=os.open(lock,os.O_RDWR|os.O_CLOEXEC)
     try:fcntl.flock(probe,fcntl.LOCK_EX|fcntl.LOCK_NB);busy=False
     except BlockingIOError:busy=True
     os.close(probe)
     try:eof=os.read(pipe_read,1)==b''
     except BlockingIOError:eof=False
     check('body/queued-rights/queue-retains-real-SH-and-lifetime',busy and not eof)
     queue_checked=True
    try:data=a.recv(2048)
    except (BlockingIOError,ConnectionResetError):data=None
    if data:
     messages.append(data);k=u(data,16,4)
     if data[:8]==b'MRXE0001' and k==4:
      arm=bytearray(ctx);put(arm,16,5,4);a.send(arm);armed=True
     if data[:8]==b'MRXE0001' and k==6 or data[:8]==b'MRXJ0001' and k==4 and u(data,20,4)==0:
      if data[:8]==b'MRXJ0001':
       result_count+=1
       if case=='late-result':
        check('body/late-result/receiver-rejects-late-success',oracle(2,data,active,1<<4,time.monotonic_ns(),11,22)==65)
        continue
      limit=3 if case in ('ordinary','gap','write-short') else 2 if case in ('duplicate','same-slot','interjob-leak') else 1
      if index<limit:
       ordinal=1 if case=='duplicate' else 1+index*2 if case=='gap' else index+1;slot=slots[0] if case=='same-slot' else slots[index]
       q=live_query(ctx,slot,ordinal,time.monotonic_ns(),u(ctx,272))
       if case=='fresh-epoch-old-grant':q[64:96]=b'old-epoch'.ljust(32,b'!')
       if case=='ordinal-overflow':put(q,24,1<<53)
       active=live_job(ctx,q)
       if case=='counterfeit-restart-2':active=bytearray(old_job)
       sent.append(bytes(active));fd=os.open(slot,os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)
       payload=bytearray(active)
       if case=='wrong-context':payload[64]^=1
       if case=='short':payload=payload[:-1]
       if case=='zero-ATTACH':payload=bytearray()
       if case=='oversized-ATTACH':payload+=b'X'
       rights=int(case.split('-')[1]) if case.startswith('rights-') else 1
       anc=[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[pipe_write if pipe_write is not None else fd]*rights))] if rights else []
       a.sendmsg([payload],anc);os.close(fd);index+=1
       if pipe_write is not None:os.close(pipe_write);pipe_write=None
      else:
       if case!='queued-rights':
        msg=bytearray(ctx);put(msg,16,7,4);a.send(msg);stop=True
     if data[:8]==b'MRXJ0001' and k==2:
      check('body/'+case+'/no-create-before-PROCEED-'+str(index),case.startswith('existing-') or not any((slot/'claim').exists() for slot in slots[index-1:index]))
      msg=bytearray(active);put(msg,16,3,4);msg[384:]=bytes(640)
      if case=='stop-pending':msg=bytearray(ctx);put(msg,16,7,4);stop=True
      if case=='busy':msg=bytearray(active)
      a.send(msg)
    if tr.obs and tr.obs['completed'] and case=='result-lost' and not stop:
     msg=bytearray(ctx);put(msg,16,7,4);a.send(msg);stop=True
    time.sleep(.00005)
   check('body/'+case+'/terminated',tr.done,[tr.obs,len(messages)])
   o=tr.obs or {};jobs=o.get('jobs',[]);creates=[x for x in tr.events if x['event']=='call' and x['nr']==257 and x.get('path')=='claim'];claims=[(slot/'claim').read_bytes() if (slot/'claim').exists() else None for slot in slots]
   if case in ('ordinary','gap','write-short'):
    check('body/'+case+'/three-local-completions',tr.code==0 and o.get('completed')==3 and result_count==3,o)
    check('body/'+case+'/exact-claim-records',len(sent)==3 and all(claims[i]==sent[i][512:] for i in range(3)))
    check('body/'+case+'/persistent-process-three-audits',o.get('scan_count')==3 and all(j['committed']==1 and j['local']==63 and j['storage']==127 for j in jobs),o)
   elif case.startswith('counterfeit-restart-'):
    check('body/'+case+'/counterfeit-origin-can-recreate-absent-leaf',tr.code==0 and o.get('completed')==1 and claims[0]==sent[0][512:],o)
    if case=='counterfeit-restart-1':old_context=bytes(ctx);old_job=sent[0];old_directory=d
   elif case=='result-lost':check('body/'+case+'/lost-result-not-process-death',o.get('completed')==1 and result_count==0 and tr.code==0,o)
   else:check('body/'+case+'/refused',tr.code!=0,o)
   if case in ('interjob-leak','duplicate','same-slot'):
    check('body/'+case+'/first-claim-preserved',claims[0]==sent[0][512:])
    check('body/'+case+'/no-second-completion',o.get('completed')==1,o)
   if case=='interjob-leak':check('body/interjob-leak/audit-before-second-create',o['scan_count']==2 and len(creates)==1 and jobs[1]['scan_status']!=0,o)
   if pipe_read is not None:
    check('body/'+case+'/actual-lifetime-EOF',os.read(pipe_read,1)==b'')
    if queue_target:check('body/'+case+'/known-rights-closed-once',sum(z.get('target')==queue_target for z in tr.events if z['event']=='call' and z['nr']==3)==min(16,int(case.split('-')[1])))
   if case.startswith('existing-'):
    check('body/'+case+'/retained-leaf-preserved',(slots[0]/'claim').is_symlink() if case=='existing-symlink' else claims[0]==retained)
    check('body/'+case+'/one-exclusive-create-no-write',jobs[0]['create_calls']==1 and not jobs[0]['write_calls'] and jobs[0]['status']==9,jobs[0])
   if case=='queued-rights':check('body/queued-rights/conditional-local-completion-not-custody-proof',queue_checked and o.get('completed')==1 and o.get('status')!=0,o)
   if case in ('rights-17','rights-32'):check('body/'+case+'/truncation-unresolved',o.get('status')==10 and not creates,o)
   if case in ('file-sync-EIO','dir-sync-EIO','sync-EINTR'):check('body/'+case+'/first-sync-error-sticky',jobs[0]['status']==10 and jobs[0]['file_sync_calls']==1 and jobs[0]['dir_sync_calls']==(case=='dir-sync-EIO'),jobs[0])
   if case in ('send-EINTR','send-EAGAIN','recv-EINTR','recv-EAGAIN'):
    nr=46 if case.startswith('send') else 47
    check('body/'+case+'/phase-call-budget',all(sum(z['event']=='call' and z['nr']==nr and z['phase']==phase for z in tr.events)<=32 for phase in range(13)) and tr.faulted)
   if case=='short-send':check('body/short-send/no-positive-short-retry',sum(z['event']=='call' and z['nr']==46 and z['phase']==1 for z in tr.events)==1)
   if case=='late-final-clock':check('body/late-final-clock/no-local-completion',not o.get('completed') and jobs[0]['status']==2,jobs[0])
   if case=='write-EINTR':check('body/write-EINTR/bounded-32',jobs[0]['write_calls']==32 and jobs[0]['written']==0,jobs[0])
   if case=='late-result':check('body/late-result/committed-before-send-pause',o.get('completed')==1 and all(u(x,488)<=time.monotonic_ns() for x in messages if x[:8]==b'MRXJ0001' and u(x,16,4)==4),o)
   if case in ('claim-close-uncertain','slot-close-uncertain'):check('body/'+case+'/close-uncertainty-retained',jobs[0]['status']==7 and jobs[0]['slot_close_attempt']==1 and jobs[0]['claim_close_attempt']==1,jobs[0])
   check('body/'+case+'/bounded-storage-effects',all(j['create_calls']<=1 and j['write_calls']<=32 and j['file_sync_calls']<=1 and j['dir_sync_calls']<=1 for j in jobs))
   check('body/'+case+'/no-fork-exec-lock-repair',not any(x['nr'] in (56,57,58,59,73,82,84,87,263,264,316,322) for x in tr.events))
   if E:(E/('body-'+case+'.json')).write_text(json.dumps(dict(case=case,observation=o,code=tr.code,events=tr.events,messages=[x.hex() for x in messages]))+'\n')
  finally:
   for fd in (pipe_read,pipe_write):
    if fd is not None:os.close(fd)
   a.close()
   if not tr.done:
    os.kill(p.pid,signal.SIGKILL)
    while not tr.done:tr.pump();time.sleep(.001)

def body_probe(work,m,env):
 source=work/'body.c';binary=work/'body'
 source.write_text('''#include "retention-executor-profile.h"
#include "retention-executor-body.h"
int retention_entry(void){unsigned char p[512];unsigned count=0;int fds[16],status;mr_u64 last;
 if(mr_monotonic_ns(&last))return 65;
 status=xe_receive(3,p,0,CB_KIND(1),fds,&count,&last,st_add(last,MR_CLIENT_NS));if(status)return 65;
 if(lt_raw(72,3,2,1,0,0,0) || lt_raw(72,4,2,1,0,0,0))return 65;
 xe_child(-1,4,-1,3,p);
}
''')
 p=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env)
 check('body/build',p.returncode==0,p.stderr.decode())
 if p.returncode:return
 nm=run(['/usr/bin/nm','-n',binary],env).stdout.decode();address=int(next(x.split()[0] for x in nm.splitlines() if x.split()[-1]=='executor_child_observation'),16)
 body_cases(work,binary,address,env)

# The existing generic process tracer supplies process accounting, not decisions.
trace_ns=dict(globals());tree=ast.parse((F/'retention-concurrency.py').read_text())
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in {'observation','putword','putbytes','Trace'} or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('H','J') for t in n.targets)],type_ignores=[]),str(F/'retention-concurrency.py'),'exec'),trace_ns)
tree=ast.parse((F/'retention-startup.py').read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='free_lock'],type_ignores=[]),str(F/'retention-startup.py'),'exec'),trace_ns)
BaseTrace=trace_ns['Trace'];observation=trace_ns['observation']
XOH='phase consumed completed failed boot_fd slot_fd spawn_sent offered closed scrubbed armed ready stop_sent report_received report_status report_bits collect_sent terminal_received terminal_status wait_status terminal_bits finished active call_count root_guard_calls last_root r0 r1 r2 r3 r4 r5'.split()
XOJ='consumed attach_sent local_closed attached proceed_sent result_received status committed guarded start end ordinal slot_fd root lifetime phase'.split()
CBH='consumed fork_attempted fork_created pid owner_closed child_closed offer_sent closed_sent steady_checked collect_received reaped wait_status forced wait_calls wait_start wait_last wait_elapsed outcome phase finished wait_horizon probe_calls collect_calls budget_exhausted r0 r1 r2 r3 r4 r5 r6 r7'.split()
COH='consumed spawn_sent offered closed scrubbed attached local_closed proceed_sent result_received collect_sent terminal_received wait_status terminal_bits bootstrap_fd rpc_fd team_dev team_ino start end horizon proceed_at rpc_margin outcome finished result_bits result_status r0 r1 r2 r3 r4 r5'.split()
CCH='phase start end horizon scrubbed attached proceeded request_sent reply_bytes reply_eof ack closing ex_attempts ex_refused ex_acquired ex_timely ex_closed first_ex_at acquired_at final_now result_sent outcome boot_fd rpc_fd team_fd proceed_at margin io_calls request_bytes r0 r1 r2'.split()
def xowner(pid,address):
 w=struct.unpack('<80Q',readmem(pid,address,640));return dict(zip(XOH,w[:32]))|{'jobs':[dict(zip(XOJ,w[32+i*16:48+i*16])) for i in range(3)]}
def record32(pid,address,keys):return dict(zip(keys,struct.unpack('<32Q',readmem(pid,address,256))))
class ExecutorTrace(BaseTrace):
 def __init__(self,p,case,symbols,d):
  self.mode=case;self.service_children=[];self.xo=self.xs=self.xb=self.co=self.cb=self.cc=None;self.delayed=False;self.stale=False;self.storage_pid=None;self.controller_pid=None;self.reg=None;self.last_poll=None;self.pending_wire={};self.wait_faults=0
  super().__init__(p,'executor-'+case,symbols,d)
 def stop(self,pid,status):
  role=self.roles[pid];event=status>>16;sig=os.WSTOPSIG(status)
  if event==1 and role=='broker' and len(self.service_children)<2:
   before=set(self.pids);super().stop(pid,status);child=next(iter(self.pids-before));newrole='controller' if not self.service_children else 'storage';self.service_children.append(child);self.roles[child]=newrole;self.seq[child]=0
   if newrole=='storage':self.storage_pid=child
   else:self.controller_pid=child
   self.events[-1]['service']=newrole;return
  if sig==signal.SIGSTOP and role in ('controller','storage'):
   self.events.append(dict(event='service-prescrub',role=role,pid=pid,at=time.monotonic_ns(),fds=fdset(pid)));pt(24,pid);return
  if not event and sig==signal.SIGTRAP|0x80:
   info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,pid,88,ctypes.addressof(info));pt(12,pid,0,ctypes.addressof(regs));enter=info[0]==1;nr=regs[15];args=[regs[i] for i in (14,13,12,7,9,8)]
   if role=='owner':
    self.xo=xowner(pid,self.symbols['xowner']);self.co=record32(pid,self.symbols['control_owner'],COH)
    self.reg=list(struct.unpack('<276Q',readmem(pid,self.symbols['registry'],2208)))
    if self.mode.startswith('blocked-'):
     trace_ns['putword'](pid,self.symbols['schedule'],0 if self.delayed else 2)
     trace_ns['putword'](pid,self.symbols['xschedule'],1 if self.delayed else 0)
    if self.mode in ('stale-before-ATTACH','stale-before-PROCEED') and not self.faulted and self.xo['active']==1 and self.xo['jobs'][0]['phase']==(1 if self.mode=='stale-before-ATTACH' else 3):self.stale=self.faulted=True
    if self.stale:trace_ns['putword'](pid,self.symbols['xroot'],2)
   if role=='broker':self.xb=record32(pid,self.symbols['xbroker'],CBH);self.cb=record32(pid,self.symbols['control_broker'],CBH)
   if role=='controller':self.cc=record32(pid,self.symbols['control_child'],CCH)
   if role=='storage':self.xs=child_record(pid,self.symbols['xchild'])
   if enter and not self.faulted:
    fault=None
    if self.mode in ('broker-child-close','broker-owner-close') and role=='broker' and nr==3 and self.xb and self.xb['fork_created'] and not self.xb['closed_sent']:
     match=args[0]==(1 if self.mode=='broker-child-close' else 0) and (self.mode=='broker-child-close' or self.xb['offer_sent'])
     if match:fault=-4
    if self.mode in ('storage-ctl-close','storage-owner-close','storage-image-close') and role=='storage' and nr==3 and self.xs['phase']==1 and args[0]=={'storage-ctl-close':3,'storage-owner-close':0,'storage-image-close':4}[self.mode]:fault=-4
    if self.mode=='owner-slot-close' and role=='owner' and nr==3 and self.xo['active'] and args[0]==self.xo['slot_fd'] and self.xo['jobs'][self.xo['active']-1]['attach_sent']:fault=-4
    if self.mode=='storage-ECHILD' and role=='broker' and nr==61 and args[0]==self.storage_pid:fault=-10
    if fault is not None:
     self.events.append(dict(event='fixture-substitution',role=role,pid=pid,nr=nr,args=args,result=fault,at=time.monotonic_ns()))
     self.inject[pid]=fault;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
   if enter and role=='storage' and not self.faulted:
    phase=self.xs['phase'];ordinal=self.xs['ordinal']
    if self.mode=='slow-storage-exit' and nr==231:
     self.faulted=True;self.hold(pid,'storage-natural-exit',.25);return
    if self.mode=='controller-expired' and ordinal==1 and nr==74 and phase==7:
     self.faulted=True;self.hold(pid,'original-controller-end-expires',max(0,(self.co['end']+20000000-time.monotonic_ns())/NS));return
    if self.mode in ('blocked-create','blocked-write','blocked-file-sync','blocked-dir-sync') and ordinal==2 and (nr,phase)=={'blocked-create':(257,5),'blocked-write':(1,6),'blocked-file-sync':(74,7),'blocked-dir-sync':(74,8)}[self.mode]:
     self.events.append(dict(event='held-native-storage-call',pid=pid,nr=nr,args=args,phase=phase,ordinal=ordinal,at=time.monotonic_ns()))
     self.delayed=self.faulted=True;self.hold(pid,'B-storage-blocked',1.1);return
    if self.mode=='late-result' and nr==46 and phase==10 and ordinal==1:
     self.faulted=True;self.hold(pid,'committed-result-late',max(0,(self.xs['jobs'][0]['end']+20000000-time.monotonic_ns())/NS));return
    if self.mode=='stale-root' and nr==46 and phase==10 and ordinal==1:self.stale=self.faulted=True
    if self.mode=='storage-death' and nr==47 and phase==4:os.kill(pid,signal.SIGKILL);self.faulted=True;return
    if self.mode=='sync-error' and nr==74 and phase==7:
     self.inject[pid]=-5;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
   wire=None
   if not enter and self.pending_wire.get(pid) and not self.faulted:
    pkt=bytes.fromhex(self.pending_wire[pid]);family=pkt[:8];kind=u(pkt,16,4)
    duplicate=self.mode=='duplicate-ATTACH' and role=='owner' and family==b'MRXJ0001' and kind==1 or self.mode=='duplicate-RESULT' and role=='storage' and family==b'MRXJ0001' and kind==4
    if duplicate and ctypes.c_longlong(regs[10]).value==len(pkt):
     regs[16]-=2;regs[10]=46;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
     self.events.append(dict(event='fixture-duplicate-send',pid=pid,role=role,family=family.decode(),kind=kind,at=time.monotonic_ns()))
   if enter and nr==46:
    msg=readmem(pid,args[1],56);adr,length=struct.unpack('<QQ',readmem(pid,u(msg,16),16))
    if length in (512,1024):
     packet=readmem(pid,adr,length);wire=packet.hex();family=packet[:8];kind=u(packet,16,4)
     if not self.faulted:
      drop=self.mode=='missing-CLOSED' and role=='broker' and family==b'MRXE0001' and kind==3 or self.mode=='missing-SCRUB' and role=='storage' and family==b'MRXE0001' and kind==4
      if drop:
       self.inject[pid]=length;regs[15]=(1<<64)-1;pt(13,pid,0,ctypes.addressof(regs));self.faulted=True
       self.events.append(dict(event='fixture-lost-send',pid=pid,role=role,family=family.decode(),kind=kind,at=time.monotonic_ns()))
      wrong=self.mode=='wrong-ARM' and role=='owner' and family==b'MRXE0001' and kind==5 or self.mode=='wrong-RESULT' and role=='storage' and family==b'MRXJ0001' and kind==4
      if wrong:putmem(pid,adr+64,b'bad-root');self.faulted=True
   if enter:self.pending_wire[pid]=wire
   before=len(self.events);super().stop(pid,status)
   if len(self.events)>before and self.events[-1].get('event')=='call':
    row=self.events[-1]
    if wire:row['wire']=wire
    if role=='owner':row['serializer_active']=bool(self.reg[5])
    if role=='owner' and nr==271:
     row['poll']=[dict(zip(('fd','events','revents'),struct.unpack('<ihh',readmem(pid,args[0]+i*8,8)))) for i in range(min(args[1],10))]
     row['storage_phase']=self.xo['jobs'][self.xo['active']-1]['phase'] if self.xo['active'] else 0;row['storage_fd']=self.xo['boot_fd'];row['storage_active']=self.xo['active'];row['storage_owner_phase']=self.xo['phase']
    if role=='storage':row['storage_phase']=self.xs['phase'];row['ordinal']=self.xs['ordinal']
   return
  super().stop(pid,status)

def integrated_cases(work,binaries,symbols,env,cases_override=None,weak=False):
 emit=lambda name,ok,detail="":check(("weak/" if weak else "")+name,ok,detail)
 cases=['ordinary','blocked-create','blocked-write','blocked-file-sync','blocked-dir-sync','late-result','stale-root','storage-death','sync-error','broker-child-close','broker-owner-close','storage-ctl-close','storage-owner-close','storage-image-close','owner-slot-close','missing-CLOSED','missing-SCRUB','wrong-ARM','duplicate-ATTACH','wrong-RESULT','duplicate-RESULT','storage-ECHILD','slow-storage-exit','controller-expired','stale-before-ATTACH','stale-before-PROCEED']
 if cases_override is not None:cases=cases_override
 elif len(sys.argv)>3:cases=[x for x in cases if x in sys.argv[3].split(',')]
 for case in cases:
  d=work/('integrated-'+case);d.mkdir();(d/'team.lock').write_bytes(b'')
  for i in range(1,4):(d/('slot-'+str(i))).mkdir()
  roles={};owned=[]
  for fd,role in ((3,'broker'),(4,'client')):
   image=os.memfd_create('executor-'+role,os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10);owned.append(image);data=binaries[role].read_bytes();assert os.write(image,data)==len(data);os.fchmod(image,0o700);fcntl.fcntl(image,fcntl.F_ADD_SEALS,47);roles[fd]=image
  p=launch(binaries['owner'],['mercury-pristine-owner'],roles,{},d)
  for fd in owned:os.close(fd)
  tr=ExecutorTrace(p,case,symbols,d);limit=time.monotonic()+13
  try:
   while tr.pids and time.monotonic()<limit:tr.pump();time.sleep(.00003)
   emit('integrated/'+case+'/terminated',not tr.pids)
   o,x,s,b,c=tr.owner,tr.xo,tr.xs,tr.xb,tr.co
   emit('integrated/'+case+'/native-records',all(z is not None for z in (o,x,s,b,c)))
   if not all(z is not None for z in (o,x,s,b,c)):continue
   calls=[z for z in tr.events if z['event']=='call'];forks=[z for z in calls if z['nr']==57]
   emit('integrated/'+case+'/forks-four',all(z['fds']==[0,1,3,4] for z in forks),forks)
   emit('integrated/'+case+'/single-executor',len(tr.service_children)==2 and b['fork_created']==1)
   construction_failure=case in ('broker-child-close','broker-owner-close','storage-ctl-close','storage-owner-close','storage-image-close','storage-ECHILD')
   emit('integrated/'+case+'/fault-exercised',case=='ordinary' or tr.faulted)
   if case=='storage-ECHILD':emit('integrated/storage-ECHILD/unresolved-no-signal',b['outcome']==10 and not any(z['event']=='call' and z['role']=='broker' and z['nr']==62 and z['args'][0]==tr.storage_pid for z in tr.events),b)
   else:emit('integrated/'+case+'/actual-service-reaping',b['reaped']==1 and tr.cb['reaped']==1,[b,tr.cb])
   emit('integrated/'+case+'/no-inactive-storage-poll',all(not any(q['fd']==z['storage_fd'] for q in z['poll']) for z in calls if z['role']=='owner' and z['nr']==271 and 'storage_active' in z and not z['storage_active'] and z['storage_owner_phase']==2))
   emit('integrated/'+case+'/serializer-clock-only',all(z['nr']==228 for z in calls if z['role']=='owner' and z.get('serializer_active')),[(z['nr'],z['at']) for z in calls if z['role']=='owner' and z.get('serializer_active')])
   emit('integrated/'+case+'/bounded-owner',o['turns']<1024 and o['peak_poll_roles']<=10,o)
   emit('integrated/'+case+'/service-wait-bounds',all(q['probe_calls']<=1024 and q['collect_calls']<=1024 for q in (b,tr.cb)),[b,tr.cb])
   wires=[(z,bytes.fromhex(z['wire'])) for z in calls if z.get('wire')]
   emit('integrated/'+case+'/broker-steady-two-after-storage-transfer',all(z['fds']==[3,4] for z,pkt in wires if z['role']=='broker' and pkt[:8]==b'MRXE0001' and u(pkt,16,4)==3))
   emit('integrated/'+case+'/storage-SCRUB-one-known-role',all(len(z['fds'])==1 for z,pkt in wires if z['role']=='storage' and pkt[:8]==b'MRXE0001' and u(pkt,16,4)==4))
   emit('integrated/'+case+'/storage-ATTACHED-two-roles',all(len(z['fds'])==2 for z,pkt in wires if z['role']=='storage' and pkt[:8]==b'MRXJ0001' and u(pkt,16,4)==2))
   service_collects=[pkt[:8] for z,pkt in wires if z['role']=='owner' and u(pkt,16,4)==9]
   emit('integrated/'+case+'/controller-before-storage-collection',service_collects==[b'MRCB0001',b'MRXE0001'] if not construction_failure else service_collects in ([],[b'MRCB0001'],[b'MRCB0001',b'MRXE0001']),service_collects)
   allowed={1,3,5,46,47,55,72,74,138,217,228,231,257,271,(1<<64)-1}
   emit('integrated/'+case+'/storage-syscall-domain',all(z['nr'] in allowed for z in calls if z['role']=='storage'))
   if case in ('ordinary','slow-storage-exit'):
    emit('integrated/ordinary/three-storage-two-workers',p.returncode==0 and x['completed']==3 and s['completed']==3 and o['consumed_records']==2,[p.returncode,o,x,s])
    if case=='ordinary':emit('integrated/ordinary/positive-clock-and-storage-calls',{1,3,5,46,47,55,72,74,138,217,228,231,257}<={z['nr'] for z in calls if z['role']=='storage'})
    emit('integrated/ordinary/controller-original-deadline',c['proceed_sent']==1 and c['rpc_margin']>0 and c['end']==c['start']+NS,c)
    emit('integrated/ordinary/guard-before-preparation',all(x['jobs'][i]['guarded']>1 and o['jobs'][i]['registered']==1 for i in (0,1)),[o,x])
   else:emit('integrated/'+case+'/refused',p.returncode!=0,[p.returncode,o,x])
   if case.startswith('blocked-'):
    emit('integrated/'+case+'/A-validates-and-controller-closes',o['jobs'][0]['reply_bytes']==256 and tr.reg[0]==1 and tr.cc['ex_acquired']==1,[o,tr.cc,tr.reg[:20]])
    emit('integrated/'+case+'/B-never-spawns',o['consumed_records']==1 and o['jobs'][1]['preparation_steps']==0,[o,x])
   if case not in ('ordinary','slow-storage-exit') and not case.startswith('blocked-'):
    emit('integrated/'+case+'/no-worker-preparation',o['consumed_records']==(1 if case in ('duplicate-RESULT','storage-ECHILD') else 0) and (o['jobs'][1]['preparation_steps']==0 if case=='duplicate-RESULT' else o['jobs'][0]['preparation_steps']==0),[o,x])
   if case in ('stale-before-ATTACH','stale-before-PROCEED'):emit('integrated/'+case+('/counterexample-claim-after-root-fence' if weak else '/no-claim-after-known-root-fence'),(d/'slot-1/claim').exists() if weak else not (d/'slot-1/claim').exists(),s)
   if case=='controller-expired':emit('integrated/controller-expired/no-PROCEED-no-CLOSE',not c['proceed_sent'] and not tr.reg[0],c)
   if E:(E/(('weak-' if weak else '')+'integrated-'+case+'.json')).write_text(json.dumps(dict(case=case,rc=p.returncode,owner=o,storage_owner=x,storage=s,storage_broker=b,controller_owner=c,controller=tr.cc,controller_broker=tr.cb,peaks=tr.peaks,events=tr.events))+'\n')
  finally:
   for pid in list(tr.pids):
    try:os.kill(pid,signal.SIGKILL)
    except ProcessLookupError:pass
   while tr.pids:tr.pump();time.sleep(.001)
   for fd in tr.pidfds.values():os.close(fd)

def integration_probe(work,m,env):
 binaries={};symbols={}
 for role in ('client','broker','owner'):
  if role=='owner':
   identity=b'G'*32+b'O'*32+hashlib.sha256(binaries['broker'].read_bytes()).digest()+hashlib.sha256(binaries['client'].read_bytes()).digest()
   (work/'startup-owner-context.h').write_text('static const unsigned char startup_identity[128]={'+','.join(str(b) for b in identity)+'};\n')
  entry=N/'start-linux-x86_64.S' if role=='client' else F/'retention-startup-entry.S';source=F/('retention-launch-client.c' if role=='client' else 'retention-executor-'+role+'.c');binary=work/role
  p=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,entry,N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env)
  check('integrated/'+role+'/build',p.returncode==0,p.stderr.decode())
  if p.returncode:return
  again=work/(role+'-rebuild')
  rebuilt=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,entry,N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',again],env)
  check('integrated/'+role+'/reproducible',rebuilt.returncode==0 and binary.read_bytes()==again.read_bytes(),rebuilt.stderr.decode())
  if E:
   (E/(role+'.bin')).write_bytes(binary.read_bytes())
   (E/(role+'-build.json')).write_text(json.dumps(dict(bytes=binary.stat().st_size,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),rebuild_sha256=hashlib.sha256(again.read_bytes()).hexdigest(),flags=m['flags']))+'\n')
  binaries[role]=binary
  names={'owner':{'owner':'concurrency_observation','schedule':'registration_schedule_oracle','registry':'registration_registry','control_owner':'controller_owner_observation','xowner':'executor_owner_observation','xschedule':'executor_schedule_oracle','xroot':'executor_root_oracle'},'broker':{'broker':'concurrency_broker_observation','control_broker':'controller_broker_observation','control_child':'controller_child_observation','xbroker':'executor_broker_observation','xchild':'executor_child_observation'},'client':{}}[role]
  nm=run(['/usr/bin/nm','-n',binary],env).stdout.decode()
  for key,name in names.items():symbols[key]=int(next(x.split()[0] for x in nm.splitlines() if x.split()[-1]==name),16)
 integrated_cases(work,binaries,symbols,env)
 weak_source=work/'weak-root-owner.c';text=(F/'retention-executor-owner.c').read_text();guard='status=xo_guard(i,1);if(status) {xo_fail(status);return 1;}'
 assert text.count(guard)==1
 weak_source.write_text(text.replace(guard,'status=0; /* Deliberately broken pre-send root guard. */'))
 weak_binary=work/'weak-root-owner';p=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,F/'retention-startup-entry.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',weak_source,'-o',weak_binary],env)
 check('weak/root-send-fence/build',p.returncode==0,p.stderr.decode())
 if not p.returncode:
  weak_symbols=dict(symbols);nm=run(['/usr/bin/nm','-n',weak_binary],env).stdout.decode()
  for key,name in names.items():weak_symbols[key]=int(next(x.split()[0] for x in nm.splitlines() if x.split()[-1]==name),16)
  weak_work=work/'weak-root';weak_work.mkdir();integrated_cases(weak_work,binaries|{'owner':weak_binary},weak_symbols,env,['stale-before-PROCEED'],True)
  if E:(E/'weak-root-owner.c').write_text(weak_source.read_text())

def force_deadline_unit(work,m,env):
 for name,header,prefix,record in [('reference-controller','retention-controller-broker.c','cb','controller_broker_observation'),('executor-controller','retention-executor-broker.c','cb','controller_broker_observation'),('storage','retention-executor-broker.c','xb','executor_broker_observation')]:
  source=work/('force-'+name+'.c');binary=work/('force-'+name)
  source.write_text('#include "'+header+'"\n'+'''volatile mr_u64 force_phase,force_end,force_before,force_outcome;
int retention_entry(void) {
 mr_u64 start;int pid,status=0,result,got=0;unsigned i;
 if(mr_monotonic_ns(&start))return 64;
 force_end=st_add(start,200000000UL);pid=(int)lt_raw(57,0,0,0,0,0,0);if(pid<0)return 64;
 if(!pid) {struct lt_time pause={0,600000000};lt_raw(271,0,0,(long)&pause,0,0,0);lt_exit(0);}
 PREFIX_pid=pid;RECORD.fork_created=1;RECORD.pid=(unsigned)pid;force_phase=1;
 result=PREFIX_wait_child(force_end,1);force_before=RECORD.wait_start;force_outcome=(unsigned)result;force_phase=2;
 /* Independent test fallback collects the still-owned child; it does not alter
  * the helper's unresolved record or infer collection from a kill request. */
 for(i=0;i<1024;++i) {
  struct lt_time pause={0,1000000};long n=lt_raw(61,pid,(long)&status,1,0,0,0);
  if(n==pid) {got=1;break;}if(n<0 && n!=-4)break;lt_raw(271,0,0,(long)&pause,0,0,0);
 }
 force_phase=3;
 return got && !status && result==10 && !RECORD.forced && !RECORD.reaped && force_before<force_end ? 0 : 65;
}
'''.replace('PREFIX',prefix).replace('RECORD',record))
  built=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env)
  check('force-deadline/'+name+'/build',built.returncode==0,built.stderr.decode())
  if built.returncode:continue
  nm=run(['/usr/bin/nm','-n',binary],env).stdout.decode();symbols={key:int(next(x.split()[0] for x in nm.splitlines() if x.split()[-1]=='force_'+key),16) for key in ['phase','end','before','outcome']}
  p=launch(binary,['force-deadline-unit'],{}, {},work);got,st=os.waitpid(p.pid,0);assert got==p.pid and os.WIFSTOPPED(st);pt(0x4200,p.pid,0,1|2|0x100000);pt(24,p.pid)
  pids={p.pid};held=0;delayed=False;events=[];rc=None;before=end=outcome=0;limit=time.monotonic()+5
  try:
   while pids and time.monotonic()<limit:
    if held and time.monotonic()>=held:held=0;pt(24,p.pid)
    for pid in list(pids):
     got,st=os.waitpid(pid,os.WNOHANG|0x40000000)
     if not got:continue
     if os.WIFEXITED(st) or os.WIFSIGNALED(st):
      events.append(dict(event='exit',pid=pid,status=st,at=time.monotonic_ns()));pids.remove(pid)
      if pid==p.pid:rc=os.waitstatus_to_exitcode(st)
      continue
     event=st>>16;sig=os.WSTOPSIG(st)
     if event==1:
      child=ctypes.c_ulonglong();pt(0x4201,pid,0,ctypes.addressof(child));pids.add(child.value);events.append(dict(event='fork',parent=pid,child=child.value,at=time.monotonic_ns()));pt(24,pid);continue
     if sig==signal.SIGTRAP|0x80:
      info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)();pt(0x420e,pid,88,ctypes.addressof(info));pt(12,pid,0,ctypes.addressof(regs));nr=regs[15];enter=info[0]==1
      if pid==p.pid:
       phase=u(readmem(pid,symbols['phase'],8),0);end=u(readmem(pid,symbols['end'],8),0);before=u(readmem(pid,symbols['before'],8),0);outcome=u(readmem(pid,symbols['outcome'],8),0)
       if enter:events.append(dict(event='call',pid=pid,nr=nr,phase=phase,at=time.monotonic_ns(),arg0=regs[14]))
       if enter and nr==61 and phase==1 and not delayed:
        delayed=True;held=time.monotonic()+max(.001,(end+20000000-time.monotonic_ns())/NS);continue
     pt(24,pid,0,0 if sig in (signal.SIGTRAP,signal.SIGTRAP|0x80,signal.SIGSTOP) else sig)
    time.sleep(.00003)
   calls=[x for x in events if x['event']=='call'];kills=[x for x in calls if x['nr']==62 and x['phase']==1]
   check('force-deadline/'+name+'/pause-exercised',delayed and before<end and bool(before),[before,end])
   check('force-deadline/'+name+'/no-kill-after-expired-wait',not kills and rc==0 and outcome==10,[rc,outcome,kills])
   check('force-deadline/'+name+'/actual-test-child-collected',not pids)
   if E:(E/('force-'+name+'.c')).write_text(source.read_text());(E/('force-'+name+'.json')).write_text(json.dumps(dict(rc=rc,before=before,end=end,outcome=outcome,delayed=delayed,events=events))+'\n')
  finally:
   for pid in list(pids):
    try:os.kill(pid,signal.SIGKILL)
    except ProcessLookupError:pass
   until=time.monotonic()+2
   while pids and time.monotonic()<until:
    for pid in list(pids):
     try:
      got,st=os.waitpid(pid,os.WNOHANG|0x40000000)
      if got and (os.WIFEXITED(st) or os.WIFSIGNALED(st)):pids.remove(pid)
      elif got:pt(24,pid)
     except ChildProcessError:pids.remove(pid)
    time.sleep(.001)

def completion_unit(work,m,env):
 source=work/'completion-unit.c';binary=work/'completion-unit'
 source.write_text('''#include "retention-executor-profile.h"
#include "retention-executor-body.h"
int retention_entry(void) {
 int invalid=2147483647;volatile struct xe_job_observation *j=executor_child_observation.jobs;
 (void)xe_child;xs_current=j;j->committed=1;j->local=63;j->storage=127;j->status=0;
 if(xs_close(&invalid,0))return 64;
 return j->status==0 && j->committed==1 && j->local==63 && j->storage==127 ? 0 : 65;
}
''')
 p=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env)
 check('completion-unit/build',p.returncode==0,p.stderr.decode())
 if p.returncode:return
 p=run([binary],env);check('completion-unit/later-service-close-does-not-rewrite-job',p.returncode==0,p.returncode)
 if E:(E/'completion-unit.c').write_text(source.read_text());(E/'completion-unit.json').write_text(json.dumps(dict(rc=p.returncode))+'\n')

def budget_probe(work,m,env):
 tree=ast.parse((F/'retention-controller.py').read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='probe_budget_unit')
 literal=next(n.args[0].value for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='write_text' and isinstance(n.args[0],ast.Constant))
 literal=literal.replace('retention-controller-broker.c','retention-executor-broker.c').replace('controller_broker_observation','executor_broker_observation').replace('cb_pid','xb_pid').replace('cb_probe_child','xb_probe_child').replace('cb_wait_child','xb_wait_child')
 source=work/'executor-budget.c';source.write_text(literal);binary=work/'executor-budget'
 p=run(['/usr/bin/gcc',*m['flags'],'-I',N,'-I',F,'-I',work,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',source,'-o',binary],env)
 check('executor-budget/build',p.returncode==0,p.stderr.decode())
 if p.returncode:return
 p=run([binary],env);check('executor-budget/exhausted-probe-still-collects',p.returncode==0,[p.returncode,p.stdout.decode(),p.stderr.decode()])
 if E:(E/'executor-budget.c').write_text(literal);(E/'executor-budget.json').write_text(json.dumps(dict(rc=p.returncode,stdout=p.stdout.decode(),stderr=p.stderr.decode()))+'\n')

def main():
 with tempfile.TemporaryDirectory(prefix='mercury-executor-fixture-') as td:
  w=Path(td);(w/'home').mkdir();(w/'tmp').mkdir();env={'PATH':'/usr/bin:/bin','HOME':str(w/'home'),'TMPDIR':str(w/'tmp'),'LC_ALL':'C','PYTHONDONTWRITEBYTECODE':'1'}
  p=run(['/usr/bin/python3',N/'build-retention-client.py','--output',w/'normal'],env)
  check('normal/build',p.returncode==0,p.stderr.decode())
  if p.returncode:return
  m=json.loads((w/'normal/manifest.json').read_text());p=run([w/'normal/retention-client'],env)
  check('normal/unchanged-unavailable',m['builds'][0]['bytes']==9280 and m['builds'][0]['sha256']=='3df966ae7aee2e7a4bd941b7e54029c6d24cf34f3ba14b7902bcfc5756eca628' and p.returncode==2 and not p.stdout and not p.stderr)
  rules=json.loads((F/'retention-startup-profile.json').read_text())['kinds'][2]['stage_rules']
  (w/'startup-table.h').write_text('static const unsigned st_stage_masks[6]={0,'+','.join(str(x['effect_mask']) for x in rules)+'};\nstatic const unsigned st_stage_required[6]={0,'+','.join(str(x['required_effects']) for x in rules)+'};\n')
  kinds=json.loads((F/'retention-launch-profile.json').read_text())['kinds']
  (w/'retention-launch-table.h').write_text('static const unsigned lt_rights[11]={0,'+','.join(str(x['rights']) for x in kinds)+'};\nstatic const unsigned lt_masks[11]={0,'+','.join(str(x['allowed_effect_mask']) for x in kinds)+'};\nstatic const int lt_exact[11]={0,'+','.join(str(x['exact_effects'] if x['exact_effects'] is not None else -1) for x in kinds)+'};\n')
  force_deadline_unit(w,m,env)
  if len(sys.argv)>3 and sys.argv[3]=='force-unit-only':return
  completion_unit(w,m,env)
  codec(w,m,env)
  body_probe(w,m,env)
  integration_probe(w,m,env)
  budget_probe(w,m,env)
main()
if E:(E/'summary.json').write_text(json.dumps(dict(passed=passed,failed=failed))+'\n')
print(f'{passed} passed, {failed} failed',flush=True)
sys.exit(bool(failed))
