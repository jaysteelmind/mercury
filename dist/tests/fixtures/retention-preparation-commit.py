"""Exclusive-record experiment. Issuer, slot custody and funding are test oracles."""
from pathlib import Path
import argparse, array, ctypes, fcntl, hashlib, importlib.util, json, os
import platform, signal, socket, stat, struct, subprocess, sys, tempfile, time

sys.dont_write_bytecode = True
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('root', type=Path)
parser.add_argument('evidence', type=Path, nargs='?')
parser.add_argument('--block-parent', type=Path)
parser.add_argument('--cases', help='comma-separated focused cases')
args = parser.parse_args()
R = args.root.resolve(); N = R/'packaging/native'; F = R/'tests/fixtures'
E = args.evidence
if E: E.mkdir(parents=True, exist_ok=False)
passed = failed = 0
checks = []; observations = []; commands = []; codecs = []
FIELDS = ['phase','status','effects','filesystem','written','create_calls','write_calls',
          'file_sync_calls','dir_sync_calls','close_calls','input_closed','dir_closed',
          'claim_closed','sent','send_calls','entered','end','last','clock_reads',
          'scan_status','claim_fd','transport_status','input_valid','incoming_flags']
RIGHTS_CASES = {'result-prequeued-rights':1, 'result-prequeued-rights-limit':16,
                'result-prequeued-rights-over-limit':17, 'result-prequeued-many-rights':32}
EXT = 0xef53; TMP = 0x01021994; RAM = 0x858458f6; NFS = 0x6969
LIB = ctypes.CDLL(None, use_errno=True)
LIB.ptrace.restype = ctypes.c_long
LIB.ptrace.argtypes = [ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p]

def check(name, value, detail=None):
    global passed, failed
    value = bool(value); checks.append(dict(name=name,passed=value,detail=detail if not value else None))
    if value: passed += 1; print('PASS '+name,flush=True)
    else: failed += 1; print('FAIL '+name+' '+str(detail)[:1200],flush=True)

def run(command, env, data=None, cwd=None):
    p = subprocess.Popen([str(x) for x in command],env=env,cwd=cwd,
        stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    timed = False
    try: out,err = p.communicate(data,timeout=30)
    except subprocess.TimeoutExpired:
        timed=True; os.killpg(p.pid,signal.SIGKILL); out,err=p.communicate()
    commands.append(dict(argv=[str(x) for x in command],pid=p.pid,rc=p.returncode,
        timed_out=timed,collected=True,stdout=out.decode(errors='replace'),stderr=err.decode(errors='replace')))
    if timed or p.returncode: raise RuntimeError((command,p.returncode,err.decode(errors='replace')[:3000]))
    return out

def pt(op,pid,addr=0,data=0):
    ctypes.set_errno(0)
    answer=LIB.ptrace(op,pid,ctypes.c_void_p(addr),ctypes.c_void_p(data))
    if answer==-1 and ctypes.get_errno(): raise OSError(ctypes.get_errno(),'ptrace')
    return answer

def memory(pid,addr,n):
    return b''.join((pt(2,pid,addr+i)&((1<<64)-1)).to_bytes(8,'little') for i in range(0,n,8))[:n]

def poke(pid,addr,data):
    for offset in range(0,len(data),8):
        part=data[offset:offset+8]
        if len(part)<8: part+=memory(pid,addr+offset,8)[len(part):]
        pt(5,pid,addr+offset,int.from_bytes(part,'little'))

def fdset(pid): return sorted(int(x) for x in os.listdir(f'/proc/{pid}/fd'))

def filesystem(fd):
    buf=ctypes.create_string_buffer(120)
    if LIB.fstatfs(fd,buf): raise OSError(ctypes.get_errno(),'fstatfs')
    return struct.unpack_from('<Q',buf.raw)[0]

def mount_info(path):
    found=[]
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        left,right=line.split(' - ',1); fields=left.split(); dest=fields[4].replace('\\040',' ')
        if path==Path(dest) or Path(dest) in path.parents:
            v=right.split();found.append((len(dest),dict(mount=dest,filesystem=v[0],source=v[1])))
    return max(found,key=lambda x:x[0])[1]

def record(directory,start=None):
    start=time.monotonic_ns() if start is None else start
    info=directory.stat(); b=bytearray(512)
    b[:8]=b'MRPC0001';struct.pack_into('<IIIIQ',b,8,512,1,1,0,0)
    for i in range(11): b[32+i*32:64+i*32]=bytes([17+i])*32
    struct.pack_into('<6Q',b,384,info.st_dev,info.st_ino,start,start+10**10,start+10**9,512)
    b[432:464]=b'R'*32
    return bytes(b)

def reference_input(b,n,entered,now,dev,ino):
    if n!=512 or b[:8]!=b'MRPC0001': return 1
    if struct.unpack_from('<IIIIQ',b,8)!=(512,1,1,0,0): return 1
    if any(b[32+i*32:64+i*32]!=bytes([17+i])*32 for i in range(11)): return 1
    if b[432:464]!=b'R'*32 or any(b[464:]): return 1
    d,i,start,horizon,end,size=struct.unpack_from('<6Q',b,384)
    if (d,i)!=(dev,ino) or not d or not i or size!=512: return 1
    if not start or start>(1<<64)-1-10**10 or not start<horizon<=start+10**10 or end!=min(start+10**9,horizon): return 1
    if entered<start or now<entered: return 3
    return 2 if now>=end else 0

def reference_result(b,n,expected,now):
    if n!=128 or b[:8]!=b'MRPO0001' or struct.unpack_from('<II',b,8)!=(128,1): return 1
    status,bits=struct.unpack_from('<II',b,16);fs=struct.unpack_from('<Q',b,24)[0]
    end,at,written,error,pad=struct.unpack_from('<QQQiI',b,96)
    if status>10 or bits&~127 or pad or not -4095<=error<=0: return 1
    if b[32:64]!=expected[160:192] or b[64:96]!=expected[224:256] or end!=struct.unpack_from('<Q',expected,416)[0]: return 1
    if written>512 or written and not bits&2: return 1
    if bits&2 and not bits&1 or bits&4 and (not bits&2 or written!=512): return 1
    if bits&8 and not bits&4 or bits&16 and not bits&8: return 1
    if bits&32 and not bits&2 or bits&64 and not bits&32: return 1
    if at<struct.unpack_from('<Q',expected,400)[0] or now<at: return 1
    if status==0 and (bits!=127 or written!=512 or fs not in (EXT,TMP,RAM) or error or at>=end or now>=end): return 1
    return 0

class Trace:
    def __init__(self,binary,directory,frame,case,symbol,extra=False,unsealed=False):
        self.directory=directory;self.case=case;self.events=[];self.symbol=symbol
        self.changed=False;self.hold=0;self.pending=None;self.done=False;self.obs=None;self.rc=None
        self.input=frame;self.end=struct.unpack_from('<Q',frame.ljust(424,b'\0'),416)[0]
        fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)
        self.actual_fs=filesystem(fd);self.mount=mount_info(directory)
        inp=os.memfd_create('preparation-record',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING)
        os.write(inp,frame)
        if not unsealed: fcntl.fcntl(inp,fcntl.F_ADD_SEALS,15)
        self.peer,child=socket.socketpair(socket.AF_UNIX,socket.SOCK_STREAM if case=='wrong-result-role' else socket.SOCK_SEQPACKET)
        self.peer.setblocking(False);child.setblocking(False)
        roles={3:fd,4:inp,5:child.fileno()}
        if extra: roles[9]=fd
        if case=='wrong-directory-role':roles[3]=inp
        if case=='wrong-input-role':roles[4]=fd
        self.actual_fs=filesystem(roles[3])
        self.right_reader=None;self.rights_drained_before_result=None
        if case=='result-prequeued-data':self.peer.send(b'not-input')
        if case=='result-zero-record':self.peer.send(b'')
        if case in RIGHTS_CASES:
            self.right_reader,writer=os.pipe2(os.O_NONBLOCK|os.O_CLOEXEC)
            self.peer.sendmsg([b'X'],[(1,1,array.array('i',[writer]*RIGHTS_CASES[case]))])
            os.close(writer)
        pid=os.fork()
        if pid==0:
            try:
                os.setsid();os.chdir(directory)
                copies=[fcntl.fcntl(v,fcntl.F_DUPFD_CLOEXEC,128) for v in roles.values()]
                for v in fdset(os.getpid()):
                    if v not in copies:
                        try:os.close(v)
                        except OSError:pass
                for v,target in zip(copies,roles):os.dup2(v,target,inheritable=True)
                for v in copies:os.close(v)
                pt(0,0);os.execve(binary,['mercury-preparation-fixture'],{})
            finally:os._exit(99)
        self.pid=pid;os.close(fd);os.close(inp);child.close()
        self.peer_closed=case=='result-peer-closed'
        if self.peer_closed:self.peer.close()
        got,status=os.waitpid(pid,0);assert got==pid and os.WIFSTOPPED(status)
        self.initial=fdset(pid);self.messages=[]
        if case=='directory-after-replace':
            held=directory.with_name(directory.name+'-held');directory.rename(held);directory.mkdir();self.directory=held
        pt(0x4200,pid,0,1|0x100000);pt(24,pid)

    def snapshot(self): return dict(zip(FIELDS,struct.unpack('<24Q',memory(self.pid,self.symbol,192))))

    def pump(self):
        if self.done:return
        if self.hold and time.monotonic()<self.hold:return
        if self.hold: self.hold=0;pt(24,self.pid)
        got,status=os.waitpid(self.pid,os.WNOHANG)
        if not got:return
        if os.WIFEXITED(status) or os.WIFSIGNALED(status):
            self.done=True;self.rc=os.waitstatus_to_exitcode(status);self.events.append(dict(event='exit',status=status));return
        sig=os.WSTOPSIG(status)
        if sig!=signal.SIGTRAP|0x80:
            pt(24,self.pid,0,0 if sig==signal.SIGTRAP else sig);return
        info=(ctypes.c_ubyte*88)();regs=(ctypes.c_ulonglong*27)()
        pt(0x420e,self.pid,88,ctypes.addressof(info));pt(12,self.pid,0,ctypes.addressof(regs))
        if info[0]==1:
            nr=regs[15];a=[regs[i] for i in (14,13,12,7,9,8)]
            o=self.snapshot();row=dict(event='call',nr=nr,args=a,phase=o['phase'],at=time.monotonic_ns(),fds=fdset(self.pid))
            if nr==257:row['path']=memory(self.pid,a[1],16).split(b'\0')[0].decode()
            self.events.append(row);self.pending=dict(row)
            if nr==44 and self.right_reader is not None:
                try:self.rights_drained_before_result=os.read(self.right_reader,1)==b''
                except BlockingIOError:self.rights_drained_before_result=False
            if nr==231:self.obs=o
            target= ('create' if nr==257 and row.get('path')=='claim' else
                     'write' if nr==1 else 'file-sync' if nr==74 and a[0]!=3 else
                     'dir-sync' if nr==74 else 'send' if nr==44 else
                     'input-close' if nr==3 and a[0]==4 and o['phase']==1 else
                     'claim-close' if nr==3 and a[0]==o['claim_fd'] else
                     'directory-close' if nr==3 and a[0]==3 else None)
            self.pending['target']=target
            if not self.changed and self.case=='kill-before-create' and target=='create':
                self.changed=True;os.kill(self.pid,signal.SIGKILL);return
            if not self.changed and self.case=='pause-'+str(target):
                self.changed=True;self.hold=max(time.monotonic(),self.end/1e9)+.035
                self.events.append(dict(event='schedule-delay',target=target));return
            fault=None
            if not self.changed:
                if self.case==str(target)+'-eio':fault=-5
                if self.case=='create-full' and target=='create':fault=-28
                if self.case=='write-zero' and target=='write':fault=0
                if self.case=='lost-result' and target=='send':fault=-32
                if self.case=='clock-error' and nr==228:fault=-5
                if self.case in ('input-close-uncertain','claim-close-uncertain','directory-close-uncertain') and self.case==str(target)+'-uncertain':
                    self.pending['override']=-4;self.changed=True
            if self.case=='write-interrupted' and target=='write':fault=-4
            if self.case=='write-short' and target=='write':
                regs[12]=min(regs[12],32);pt(13,self.pid,0,ctypes.addressof(regs));row['shortened_to']=int(regs[12]);self.changed=True
            if fault is not None:
                self.changed=True;self.pending['override']=fault;regs[15]=(1<<64)-1
                pt(13,self.pid,0,ctypes.addressof(regs));row['injected_skip_return']=fault
        else:
            row=self.pending;nr=row['nr'];value=ctypes.c_longlong(regs[10]).value
            if 'override' in row:
                value=row['override'];regs[10]=value&((1<<64)-1);pt(13,self.pid,0,ctypes.addressof(regs))
            if not self.changed and nr==138 and row['args'][0]==3 and self.case in ('network-filesystem','unknown-filesystem','ram-filesystem'):
                value_type={'network-filesystem':NFS,'unknown-filesystem':0x12345678,'ram-filesystem':RAM}[self.case]
                poke(self.pid,row['args'][1],struct.pack('<Q',value_type));self.changed=True
                self.events.append(dict(event='injected-fstype',value=value_type))
            if not self.changed and nr==228 and self.case in ('clock-regression','clock-equality') and row['phase']==3:
                now=0 if self.case=='clock-regression' else self.end
                poke(self.pid,row['args'][1],struct.pack('<QQ',now//10**9,now%10**9));self.changed=True
                self.events.append(dict(event='injected-clock',value=now))
            event=dict(event='return',nr=nr,value=value,target=row.get('target'),at=time.monotonic_ns())
            self.events.append(event)
            if not self.changed and self.case=='kill-after-'+str(row.get('target')) and value>=0:
                self.changed=True;os.kill(self.pid,signal.SIGKILL);return
        pt(24,self.pid)

    def receive(self):
        if self.peer_closed:return
        while True:
            try:b,anc,flags,_=self.peer.recvmsg(129,socket.CMSG_SPACE(64),socket.MSG_DONTWAIT|socket.MSG_CMSG_CLOEXEC)
            except (BlockingIOError,ConnectionResetError):break
            rights=[]
            for level,kind,data in anc:
                if level==1 and kind==1:
                    v=array.array('i');v.frombytes(data[:len(data)//4*4]);rights.extend(v)
            for fd in rights:os.close(fd)
            if not b:break
            self.messages.append(dict(data=b.hex(),at=time.monotonic_ns(),rights=len(rights),flags=flags))

    def finish(self):
        whole=time.monotonic()+5
        while not self.done and time.monotonic()<whole:
            self.pump();self.receive();time.sleep(.0001)
        if not self.done:
            os.kill(self.pid,signal.SIGKILL);os.waitpid(self.pid,0);self.done=True
            raise RuntimeError('owned trace watchdog')
        self.receive();self.peer.close()
        if self.right_reader is not None:os.close(self.right_reader);self.right_reader=None
        return dict(case=self.case,pid=self.pid,rc=self.rc,initial_fds=self.initial,
            actual_fs=self.actual_fs,mount=self.mount,observation=self.obs,events=self.events,
            messages=self.messages,collected=True,changed=self.changed,
            rights_drained_before_result=self.rights_drained_before_result,
            barrier_evidence=('unknown' if not self.obs or not self.obs['filesystem'] else
                'no-device-barrier' if self.obs['filesystem'] in (TMP,RAM) else
                'observed-local-filesystem-calls-not-power-loss' if self.obs['filesystem']==EXT else 'refused-unqualified-filesystem'),
            issuer_oracle=True,slot_custody_oracle=True,funding_oracle=True,runtime_qualified=False)

def save_summary(temporary_roots):
    summary=dict(passed=passed,failed=failed,process_cases=len(observations),codec_cases=len(codecs),
        commands=len(commands),all_collected=all(x['collected'] for x in observations+commands),
        temporary_roots_removed=all(not Path(p).exists() for p in temporary_roots),runtime_qualified=False)
    if E:
        for name,value in [('checks',checks),('observations',observations),('commands',commands),('codec',codecs),('result',summary)]:
            (E/(name+'.json')).write_text(json.dumps(value,indent=2)+'\n')
    print(f'PASS {passed} FAIL {failed}',flush=True)
    return bool(failed)

required=[F/'retention-preparation-commit.c',F/'retention-preparation-commit.h']
for file in required:check('implementation/'+file.name,file.is_file())
if not all(file.is_file() for file in required):raise SystemExit(save_summary([]))

spec=importlib.util.spec_from_file_location('native_builder',N/'build-retention-client.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
roots=[]
with tempfile.TemporaryDirectory(prefix='mercury-preparation-') as tmp, tempfile.TemporaryDirectory(prefix='.mercury-preparation-block-',dir=args.block_parent or os.environ.get('MERCURY_TEST_BLOCK_PARENT',str(R.parent))) as disk:
    roots=[tmp,disk];W=Path(tmp);D=Path(disk);(W/'home').mkdir()
    env={'PATH':'/usr/bin:/bin','LANG':'C','LC_ALL':'C','HOME':str(W/'home'),'TMPDIR':str(W),'SOURCE_DATE_EPOCH':'0'}
    check('platform/linux-x86-64',platform.system()=='Linux' and platform.machine()=='x86_64')
    builds=[]
    for label in ('a','b'):
        out=W/label;out.mkdir()
        entry=out/'entry.S';entry.write_text('.global _start\n.text\n_start:\n mov %rsp,%rdi\n and $-16,%rsp\n call pc_entry\n mov %eax,%edi\n mov $231,%eax\n syscall\n.section .note.GNU-stack,"",@progbits\n')
        binary=out/'claim'
        run(['/usr/bin/gcc',*builder.FLAGS,'-I'+str(N),'-I'+str(F),entry,F/'retention-preparation-commit.c',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c','-o',binary],env)
        info=builder.inspect_elf(binary);nm=run(['/usr/bin/nm','-n',binary],env).decode()
        symbol=int(next(line.split()[0] for line in nm.splitlines() if line.endswith(' pc_observation')),16)
        builds.append(dict(binary=binary,sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),elf=info,symbol=symbol))
    check('build/reproducible',builds[0]['sha256']==builds[1]['sha256'])
    binary=builds[0]['binary'];symbol=builds[0]['symbol']
    if E:
        (E/'claim').write_bytes(binary.read_bytes())
        (E/'disassembly.txt').write_bytes(run(['/usr/bin/objdump','-d',binary],env))
        (E/'builds.json').write_text(json.dumps([{k:str(v) if isinstance(v,Path) else v for k,v in x.items()} for x in builds],indent=2)+'\n')

    driver=W/'codec.c'
    driver.write_text('''#include <stdio.h>
#include "retention-preparation-commit.h"
int main(void){unsigned char b[1064];while(fread(b,1,sizeof b,stdin)==sizeof b){
unsigned n=pc_u32(b+4),out=pc_u32(b)==0?pc_input(b+40,n,pc_u64(b+8),pc_u64(b+16),pc_u64(b+24),pc_u64(b+32)):pc_result(b+40,n,b+552,pc_u64(b+16));
if(fwrite(&out,4,1,stdout)!=1)return 2;}return ferror(stdin)?3:0;}
''')
    run(['/usr/bin/gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-I'+str(N),'-I'+str(F),driver,N/'retention-client-core.c','-o',W/'codec'],env)
    sample=record(D,10**12);sample_dev,sample_ino=struct.unpack_from('<QQ',sample,384)
    input_cases=[('ordinary',sample,512,10**12+1,10**12+2),('short',sample,511,10**12+1,10**12+2),('long',sample,513,10**12+1,10**12+2),('expired',sample,512,10**12+1,10**12+10**9),('future',sample,512,10**12-1,10**12+2),('regression',sample,512,10**12+2,10**12+1)]
    for offset in range(512):
        b=bytearray(sample);b[offset]^=128;input_cases.append(('byte-'+str(offset),bytes(b),512,10**12+1,10**12+2))
    batch=b''
    for name,b,n,entered,now in input_cases:
        want=reference_input(b,n,entered,now,sample_dev,sample_ino)
        batch+=struct.pack('<II4Q',0,n,entered,now,sample_dev,sample_ino)+b+bytes(512)
        codecs.append(dict(kind='input',name=name,want=want))
    output=run([W/'codec'],env,batch)
    check('codec/input-output-count',len(output)==4*len(input_cases))
    for row,got in zip(codecs,struct.unpack('<'+'I'*(len(output)//4),output)):
        check('codec/input/'+row['name'],got==row['want'],(got,row['want']))

    reply=bytearray(128);reply[:8]=b'MRPO0001';struct.pack_into('<IIIIQ',reply,8,128,1,0,127,EXT)
    reply[32:64]=sample[160:192];reply[64:96]=sample[224:256]
    struct.pack_into('<QQQiI',reply,96,10**12+10**9,10**12+100,512,0,0)
    result_cases=[('ordinary',bytes(reply),128,10**12+101),('late-receiver',bytes(reply),128,10**12+10**9),('short',bytes(reply),127,10**12+101)]
    for offset in range(128):
        b=bytearray(reply);b[offset]^=128;result_cases.append(('byte-'+str(offset),bytes(b),128,10**12+101))
    for status in range(12):
        for bits in (0,1,2,3,4,7,8,15,16,31,32,63,64,127,128):
            b=bytearray(reply);struct.pack_into('<II',b,16,status,bits)
            result_cases.append((f'status-{status}-bits-{bits}',bytes(b),128,10**12+101))
    batch=b'';start=len(codecs)
    for name,b,n,now in result_cases:
        batch+=struct.pack('<II4Q',1,n,0,now,0,0)+b+bytes(512-len(b))+sample
        codecs.append(dict(kind='result',name=name,want=reference_result(b,n,sample,now)))
    output=run([W/'codec'],env,batch);check('codec/result-output-count',len(output)==4*len(result_cases))
    for row,got in zip(codecs[start:],struct.unpack('<'+'I'*(len(output)//4),output)):
        check('codec/result/'+row['name'],got==row['want'],(got,row['want']))

    cases=['ordinary','repeat','empty','partial','live-symlink','dangling-symlink','hardlink','directory',
        'extra-fd','unsealed','bad-frame','expired','create-full','write-short','write-zero','write-eio','write-interrupted',
        'file-sync-eio','dir-sync-eio','input-close-uncertain','claim-close-uncertain','directory-close-uncertain',
        'network-filesystem','unknown-filesystem','ram-filesystem','clock-error','clock-regression','clock-equality',
        'pause-create','pause-write','pause-file-sync','pause-dir-sync','pause-send','lost-result',
        'kill-before-create','kill-after-create','kill-after-write','kill-after-file-sync','kill-after-dir-sync',
        'siblings-20','siblings-80','siblings-512','concurrent',
        'result-prequeued-data','result-prequeued-rights','result-peer-closed',
        'directory-before-replace','directory-after-replace','wrong-directory-role',
        'input-truncated','input-oversized','wrong-input-role','wrong-result-role',
        'result-zero-record','result-prequeued-many-rights',
        'result-prequeued-rights-limit','result-prequeued-rights-over-limit']
    selected=set(args.cases.split(',')) if args.cases else set(cases)
    assert selected<=set(cases)
    for base,label in ((W,'temporary'),(D,'block')):
        ordinary_paths=[]
        fd=os.open(base,os.O_RDONLY|os.O_DIRECTORY);ft=filesystem(fd);os.close(fd)
        if label=='block':check('filesystem/block-ext4',ft==EXT and mount_info(base)['filesystem']=='ext4',mount_info(base))
        for case in cases:
            if case not in selected:continue
            before=set(os.listdir('/proc/self/fd'));d=base/('slot-'+case);d.mkdir();claim=d/'claim';target=d/'target';traces=[]
            try:
                occupied=case in ('repeat','empty','partial','live-symlink','dangling-symlink','hardlink','directory')
                if case in ('repeat','partial'):claim.write_bytes(b'prior' if case=='repeat' else b'X')
                if case=='empty':claim.touch()
                if case in ('live-symlink','dangling-symlink'):
                    if case=='live-symlink':target.write_bytes(b'untouched')
                    claim.symlink_to('target')
                if case=='hardlink':target.write_bytes(b'untouched');os.link(target,claim)
                if case=='directory':claim.mkdir()
                if case.startswith('siblings-'):
                    for i in range(int(case.split('-')[1])):(base/f'terminal-{case}-{i}').mkdir()
                data=bytearray(record(d))
                if case=='bad-frame':data[0]=0
                if case=='expired':data=bytearray(record(d,time.monotonic_ns()-2*10**9))
                if case=='input-truncated':data=data[:-1]
                if case=='input-oversized':data+=b'X'
                if case=='directory-before-replace':d.rename(d.with_name(d.name+'-prior'));d.mkdir()
                count=2 if case=='concurrent' else 1
                for i in range(count):traces.append(Trace(binary,d,bytes(data),case,symbol,case=='extra-fd',case=='unsealed'))
                if case=='directory-after-replace':d=traces[0].directory;claim=d/'claim'
                if count==2:
                    end=time.monotonic()+5
                    while not all(t.done for t in traces) and time.monotonic()<end:
                        for t in traces:t.pump();t.receive()
                        time.sleep(.0001)
                rows=[t.finish() for t in traces]
                for index,row in enumerate(rows):
                    name=f'{label}/{case}/{index}';row['name']=name;observations.append(row)
                    o=row['observation'];calls=[x for x in row['events'] if x['event']=='call'];paths=[x['path'] for x in calls if 'path' in x]
                    check(name+'/collected',row['collected'])
                    check(name+'/initial-roles',row['initial_fds']==([3,4,5,9] if case=='extra-fd' else [3,4,5]))
                    check(name+'/closed-syscall-domain',set(x['nr'] for x in calls)<={1,3,5,17,44,47,55,72,74,138,217,228,231,257},calls)
                    check(name+'/only-fixed-paths',all(x in ('claim','/proc/self/fd') for x in paths),paths)
                    check(name+'/no-extra-results',len(row['messages'])<=1 and all(not x['rights'] and len(bytes.fromhex(x['data']))==128 for x in row['messages']))
                    if o:
                        check(name+'/fs-type-recorded',o['filesystem']==({'network-filesystem':NFS,'unknown-filesystem':0x12345678,'ram-filesystem':RAM,'clock-error':0}.get(case,row['actual_fs'])),o)
                        check(name+'/bounded-calls',o['create_calls']<=1 and o['write_calls']<=32 and o['file_sync_calls']<=1 and o['dir_sync_calls']<=1 and o['send_calls']<=1,o)
                        check(name+'/effect-consistency',not o['effects']&16 or o['effects']&8,o)
                        if occupied:check(name+'/existing-refuses',o['status']==9 and o['effects']==1 and o['write_calls']==0,o)
                        if case in ('ordinary','write-short','ram-filesystem','directory-after-replace') or case.startswith('siblings-'):
                            check(name+'/success',row['rc']==0 and o['status']==0 and o['effects']==127 and claim.read_bytes()==data,o)
                            check(name+'/sync-order',[x.get('target') for x in row['events'] if x['event']=='return' and x['nr']==74]==['file-sync','dir-sync'])
                        if case in ('extra-fd','unsealed','bad-frame','expired','network-filesystem','unknown-filesystem','clock-error','clock-regression','clock-equality','result-prequeued-data','result-prequeued-rights','result-prequeued-many-rights','result-zero-record','result-peer-closed','directory-before-replace','wrong-directory-role','wrong-input-role','wrong-result-role','input-truncated','input-oversized'):
                            check(name+'/no-create',o['create_calls']==0 and not claim.exists(),o)
                        if case.endswith('-sync-eio'):
                            check(name+'/sticky-sync-error',o['status']==10 and o['file_sync_calls']==1 and o['dir_sync_calls']==(case=='dir-sync-eio') and claim.exists(),o)
                        if case=='write-interrupted':check(name+'/write-budget',o['write_calls']==32 and o['status']!=0 and claim.stat().st_size==0,o)
                        if 'close-uncertain' in case:check(name+'/close-uncertain',o['status']==7 and row['rc']!=0,o)
                        if case.startswith('pause-'):check(name+'/late-refuses',row['rc']!=0 and o['last']>=o['end'],o)
                        if case=='lost-result':check(name+'/lost-result-retained',not row['messages'] and o['effects']==127 and claim.exists() and row['rc']!=0,o)
                        if case in RIGHTS_CASES:
                            check(name+'/queued-writers-disposed',row['rights_drained_before_result'] is True,row)
                            truncated=RIGHTS_CASES[case]>16
                            check(name+'/incoming-truncation-recorded',bool(o['incoming_flags']&socket.MSG_CTRUNC)==truncated,o)
                            check(name+'/incoming-status',o['status']==(10 if truncated else 8) and row['rc']!=0,o)
                            check(name+'/incoming-no-create',o['create_calls']==0 and not claim.exists(),o)
                            check(name+'/incoming-result-status',len(row['messages'])==1 and struct.unpack_from('<I',bytes.fromhex(row['messages'][0]['data']),16)[0]==(10 if truncated else 8),row['messages'])
                        if o['status']==0 and not o['transport_status']:
                            check(name+'/native-owned-fds-closed',next(x['fds'] for x in reversed(calls) if x['nr']==231)==[])
                    check(name+'/fd-ceiling',max(len(x['fds']) for x in calls)<=max(4,2+min(RIGHTS_CASES.get(case,0),16)))
                    if case.startswith('kill-'):check(name+'/killed',row['rc']==-9 and row['changed'])
                    for msg in row['messages']:
                        b=bytes.fromhex(msg['data']);check(name+'/result-fs-type',struct.unpack_from('<Q',b,24)[0]==o['filesystem'])
                        if case!='pause-send':check(name+'/result-codec',reference_result(b,128,bytes(data),msg['at'])==0,msg)
                        else:check(name+'/late-result-not-accepted',reference_result(b,128,bytes(data),msg['at'])!=0,msg)
                    if case=='ordinary':ordinary_paths=paths
                    if case.startswith('siblings-'):check(name+'/history-independent-paths',paths==ordinary_paths,paths)
                    if claim.is_file() and not claim.is_symlink():
                        meta=claim.stat();row['retained_file']=dict(bytes=meta.st_size,allocated_512byte_blocks=meta.st_blocks,io_block_size=meta.st_blksize,device=meta.st_dev,inode=meta.st_ino)
                        check(name+'/fixed-record-size',meta.st_size<=512)
                if count==2:
                    check(label+'/concurrent/one-winner',sorted(r['observation']['status'] for r in rows)==[0,9],rows)
                if case=='dangling-symlink':check(label+'/dangling-target-absent',not target.exists())
                if case=='directory-after-replace':check(label+'/held-directory-not-substitute',not (base/('slot-'+case)/'claim').exists())
                if case in ('live-symlink','hardlink'):check(label+'/'+case+'/target-preserved',target.read_bytes()==b'untouched')
                if claim.is_file() and not claim.is_symlink() and case not in ('repeat','partial','empty'):
                    preserved=claim.read_bytes();retry=Trace(binary,d,record(d),'retry-negative-renewed-clock-oracle',symbol);traces.append(retry);rr=retry.finish();rr['name']=label+'/'+case+'/retry';observations.append(rr)
                    check(rr['name']+'/occupied-no-replay',rr['observation']['status']==9 and rr['observation']['effects']==1 and claim.read_bytes()==preserved,rr['observation'])
                if case=='kill-before-create':
                    check(label+'/absent-leaf/no-prior-effect',not claim.exists())
                    retry=Trace(binary,d,record(d),'absent-generation-gate-weak-control',symbol);traces.append(retry);rr=retry.finish();rr['name']=label+'/absent-generation-gate';observations.append(rr)
                    check(rr['name']+'/bare-primitive-can-create',rr['rc']==0 and rr['observation']['status']==0)
            except Exception as error:check(label+'/'+case+'/completed',False,repr(error))
            finally:
                for t in traces:
                    if not t.done:
                        try:os.kill(t.pid,signal.SIGKILL);os.waitpid(t.pid,0)
                        except (ProcessLookupError,ChildProcessError):pass
                    t.peer.close()
                    if t.right_reader is not None:os.close(t.right_reader);t.right_reader=None
                check(label+'/'+case+'/parent-fds-restored',set(os.listdir('/proc/self/fd'))==before)

    # A deliberately broken exclusive-create replacement must fail the ordinary
    # no-overwrite predicate; this binary is built only in disposable storage.
    weak=W/'weak.c';body=(F/'retention-preparation-commit.c').read_text()
    needle='PC_CREATE_FLAGS';check('weak/exclusive-flag-anchor',body.count(needle)==1)
    weak.write_text(body.replace(needle,'(1|64|512|131072|524288)'))
    weakbin=W/'weak'
    run(['/usr/bin/gcc',*builder.FLAGS,'-I'+str(N),'-I'+str(F),W/'a/entry.S',weak,N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c','-o',weakbin],env)
    weaknm=run(['/usr/bin/nm','-n',weakbin],env).decode();weakaddr=int(next(x.split()[0] for x in weaknm.splitlines() if x.endswith(' pc_observation')),16)
    d=D/'weak-slot';d.mkdir();(d/'claim').write_bytes(b'retained-evidence')
    t=Trace(weakbin,d,record(d),'weak-overwrite',weakaddr);rr=t.finish();rr['name']='weak/overwrite';observations.append(rr)
    check('weak/no-overwrite-predicate-rejects',rr['observation']['status']!=9 and (d/'claim').read_bytes()!=b'retained-evidence',rr['observation'])

    # Explicit persistence reconstructions, not power-loss measurements. Keep
    # the source evidence intact and construct separate owned model directories.
    for state in ('absent','empty','torn-1','torn-511','full'):
        d=D/('persistence-model-'+state);d.mkdir();frame=record(d)
        length={'empty':0,'torn-1':1,'torn-511':511,'full':512}.get(state)
        if length is not None:(d/'claim').write_bytes(frame[:length])
        t=Trace(binary,d,frame,'persistence-model-'+state,symbol);rr=t.finish()
        rr['name']='persistence-model/'+state;rr['evidence_kind']='constructed-persistence-state-not-machine-crash';observations.append(rr)
        check(rr['name']+'/mechanical-outcome',rr['observation']['status']==(0 if state=='absent' else 9))
        check(rr['name']+'/no-rewrite',len((d/'claim').read_bytes())==(512 if state=='absent' else length))
        check(rr['name']+'/not-runtime-authority',not rr['runtime_qualified'] and rr['issuer_oracle'])

raise SystemExit(save_summary(roots))
