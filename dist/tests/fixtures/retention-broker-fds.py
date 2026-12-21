"""Isolated real-syscall tests of the disconnected broker FD inventory."""
from pathlib import Path
import ctypes, fcntl, json, os, platform, signal, struct, subprocess, sys, tempfile, time
R=Path(sys.argv[1]).resolve(); N=R/'packaging/native'
E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
passed=failed=0; observations=[]; helpers=[]
def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' '+str(detail)[:800],flush=True)
def run(argv,env,data=None,pass_fds=()):
    p=subprocess.Popen([str(x) for x in argv],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=pass_fds,start_new_session=True)
    timed=False; start=time.monotonic()
    try:out,err=p.communicate(data,timeout=10)
    except subprocess.TimeoutExpired:
        timed=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
    return p.returncode,out,err,dict(argv=[str(x) for x in argv],pid=p.pid,collected=True,timed_out=timed,elapsed=time.monotonic()-start)
def trace_run(binary,env,config,fd,kind):
    """Mutate only an owned stopped fixture's syscall results; no host hooks."""
    lib=ctypes.CDLL(None,use_errno=True);lib.ptrace.restype=ctypes.c_long
    lib.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p]
    def pt(op,pid,addr=0,data=0):
        ctypes.set_errno(0);n=lib.ptrace(op,pid,ctypes.c_void_p(addr),ctypes.c_void_p(data))
        if n==-1 and ctypes.get_errno():raise OSError(ctypes.get_errno(),'ptrace')
        return n
    def write(pid,addr,data):
        for offset in range(0,len(data),8):
            chunk=data[offset:offset+8]
            if len(chunk)<8:
                old=(pt(2,pid,addr+offset)&((1<<64)-1)).to_bytes(8,'little');chunk+=old[len(chunk):]
            pt(5,pid,addr+offset,int.from_bytes(chunk,'little'))
    def record(name,typ=10):
        name=name.encode()+b'\0';length=(19+len(name)+7)&~7
        return struct.pack('<QqHB',1,0,length,typ)+name+b'P'*(length-19-len(name))
    ir,iw=os.pipe2(os.O_CLOEXEC);orr,ow=os.pipe2(os.O_CLOEXEC)
    os.write(iw,config);os.close(iw);pid=os.fork()
    if pid==0:
        try:
            os.dup2(ir,0);os.dup2(ow,1);os.set_inheritable(fd,True)
            for x in os.listdir('/proc/self/fd'):
                n=int(x)
                if n>2 and n!=fd:
                    try:os.close(n)
                    except OSError:pass
            pt(0,0);os.kill(os.getpid(),signal.SIGSTOP)
            os.execve(str(binary),[str(binary)],env)
        except BaseException:os._exit(99)
    os.close(ir);os.close(ow);collected=False;mutated=False;calls=[];seen_exec=False;read_seen=False;clock_count=0;end=time.monotonic()+5
    try:
        _,status=os.waitpid(pid,0);assert os.WIFSTOPPED(status)
        pt(0x4200,pid,0,1|0x10|0x100000);pt(24,pid)
        while time.monotonic()<end:
            got,status=os.waitpid(pid,os.WNOHANG)
            if not got:time.sleep(.0001);continue
            if os.WIFEXITED(status):collected=True;rc=os.WEXITSTATUS(status);break
            if os.WIFSIGNALED(status):collected=True;raise RuntimeError(('trace signalled',status))
            if status>>16==4:seen_exec=True
            elif os.WSTOPSIG(status)==signal.SIGTRAP|0x80 and seen_exec:
                info=(ctypes.c_ubyte*88)();pt(0x420e,pid,88,ctypes.addressof(info))
                regs=(ctypes.c_ulonglong*27)();pt(12,pid,0,ctypes.addressof(regs));nr=regs[15]
                if info[0]==1:calls.append(nr)
                if info[0]==2 and nr==228:clock_count+=1
                if not mutated and kind=='backward-clock' and info[0]==2 and nr==228 and clock_count==2:
                    write(pid,regs[13],b'\0'*16);mutated=True
                elif not mutated and kind=='deadline-before-open' and info[0]==1 and nr==257:
                    time.sleep(1.05);mutated=True
                elif not mutated and kind=='deadline-after-close' and info[0]==2 and nr==3 and read_seen:
                    time.sleep(1.05);mutated=True
                elif info[0]==2 and nr==217:
                    read_seen=True
                    if not mutated and kind=='deadline-after-eof' and regs[10]==0:
                        time.sleep(1.05);mutated=True
                    elif not mutated and regs[10]>0 and kind not in ('deadline-before-open','deadline-after-eof','deadline-after-close','backward-clock'):
                        scanner=regs[14];payload=record('.',4)
                        if kind=='short-record':payload=payload[:23]
                        elif kind=='zero-record':payload=payload[:16]+b'\0\0'+payload[18:]
                        elif kind=='unaligned-record':payload=payload[:16]+struct.pack('<H',25)+payload[18:]+b'X'
                        elif kind=='overlong-record':payload=payload[:16]+struct.pack('<H',1024)+payload[18:]
                        elif kind=='unterminated-name':payload=record('1');payload=payload[:20]+b'X'*(len(payload)-20)
                        elif kind=='leading-zero':payload=record('01')
                        elif kind=='fd-overflow':payload=record('2147483648')
                        elif kind=='unknown-type':payload=record('1',0)
                        elif kind=='duplicate-dot':payload*=2
                        elif kind=='duplicate-expected':payload=record('1')*2
                        elif kind=='missing-expected':payload+=record('..',4)+record(str(scanner))
                        elif kind=='missing-scanner':payload+=record('..',4)+record('1')+record(str(fd))
                        elif kind=='synthetic-unexpected':payload=record('100')
                        elif kind=='reordered-valid':payload=record(str(fd))+record('..',4)+record(str(scanner))+record('1')+payload
                        elif kind!='oversized-return':raise ValueError(kind)
                        write(pid,regs[13],payload);regs[10]=1025 if kind=='oversized-return' else len(payload)
                        pt(13,pid,0,ctypes.addressof(regs));mutated=True
            pt(24,pid)
        else:raise TimeoutError('trace watchdog')
        out=os.read(orr,4096)
        return rc,out,dict(collected=True,mutated=mutated,exec_seen=seen_exec,syscalls=calls)
    finally:
        if not collected:
            try:os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:pass
            try:os.waitpid(pid,0)
            except ChildProcessError:pass
        os.close(orr)

if platform.system()!='Linux' or platform.machine()!='x86_64':
    print('SKIP Linux x86-64 native fixture unavailable; runtime unqualified');print('PASS 0 FAIL 0 SKIP 1');raise SystemExit(0)
with tempfile.TemporaryDirectory(prefix='mercury-broker-fds-') as td:
    W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir()
    env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
    fixture=R/'tests/fixtures/retention-broker-fds.c'
    present=all(p.is_file() for p in (fixture,N/'retention-broker.h',N/'retention-broker-fds.c'))
    check('native-fd-inventory-sources-present',present)
    if present:
        rc,out,err,helper=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'build'],env)
        helpers.append(dict(helper,rc=rc,stdout=out.decode(),stderr=err.decode()))
        check('normal-client-build',rc==0 and not helper['timed_out'],err)
        if rc==0:
            manifest=json.loads((W/'build/manifest.json').read_text());binary=W/'fd-fixture'
            check('normal-client-still-unavailable',manifest['runtime_qualified'] is False and manifest['production_entry']=='unavailable')
            rc,out,err,helper=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',fixture,'-o',binary],env)
            helpers.append(dict(helper,rc=rc,stdout=out.decode(),stderr=err.decode()))
            check('fd-fixture-build',rc==0 and not helper['timed_out'],err)
            if E:(E/'normal-build-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
            if rc==0:
                cases=[
                    ('two',{}),('four',dict(count=4)),('expected-high',dict(high=True)),('role-zero',dict(mode=1)),
                    ('unexpected-low',dict(extra=True,want=3)),('unexpected-high',dict(extra=True,high=True,want=3)),
                    ('high-after-lowered-limit',dict(extra=True,high=True,flags=1,want=3)),
                    ('missing',dict(missing=True,want=4)),('duplicate',dict(duplicate=True,want=1)),
                    ('negative',dict(negative=True,want=1)),('count-zero',dict(count=0,want=1)),
                    ('count-one',dict(count=1,want=1)),('count-three',dict(count=3,want=1)),('count-five',dict(count=5,want=1)),
                    ('null-expected',dict(flags=4,want=1)),
                    ('expired',dict(adjust=-2000000000,want=5)),('future-start',dict(adjust=2000000000,want=6)),
                    ('original-earlier-end',dict(delta=500000000)),('cap-original-start',dict(adjust=-100000000,delta=10000000000)),
                    ('invalid-end',dict(delta=-1,want=1)),
                    ('open-denied',dict(fault=257,want=2)),('fs-denied',dict(fault=138,want=2)),
                    ('read-denied',dict(fault=217,want=2)),('clock-denied',dict(fault=228,want=6)),
                    ('fcntl-denied',dict(fault=72,want=2)),('close-denied',dict(fault=3,want=8,inspection=0)),
                    ('read-interrupted',dict(fault=217,error=4,want=9)),
                    ('false-fs-success',dict(fault=138,error=0,want=7)),('false-empty-view',dict(fault=217,error=0,want=7)),
                ]
                for name,opts in cases:
                    before=set(os.listdir('/proc/self/fd'));fds=[];record=dict(name=name,runtime_qualified=False)
                    try:
                        for i in range(3 if opts.get('count')==4 else 1):
                            fds.append(os.open(W/f'{name}-{i}',os.O_RDWR|os.O_CREAT|os.O_CLOEXEC,0o600))
                        if opts.get('extra'):fds.append(os.open(W/f'{name}-extra',os.O_RDWR|os.O_CREAT|os.O_CLOEXEC,0o600))
                        if opts.get('high'):
                            high=fcntl.fcntl(fds[-1],fcntl.F_DUPFD_CLOEXEC,100);os.close(fds[-1]);fds[-1]=high
                        expected=[1,*fds[:3 if opts.get('count')==4 else 1]]
                        probe=fds[-1]
                        if opts.get('missing'):expected[1]=77
                        if opts.get('duplicate'):expected[1]=1
                        if opts.get('negative'):expected[1]=-1
                        expected=(expected+[0]*4)[:4];count=opts.get('count',2)
                        config=struct.pack('<II4iiiIIqq',opts.get('mode',0),count,*expected,probe,opts.get('fault',-1),opts.get('error',1),opts.get('flags',0),opts.get('adjust',0),opts.get('delta',1000000000))
                        rc,out,err,process=run([binary],env,config,tuple(fds));record.update(process,rc=rc)
                        check(name+'/collected',not process['timed_out'] and rc==0 and err==b'',(rc,err))
                        check(name+'/result-shape',len(out)==96,len(out))
                        if len(out)==96:
                            values=struct.unpack('<IIIIiiIIQQQQQIIIIQ',out)
                            keys=('outcome','inspection','entries','seen','unexpected','scan','close_attempted','closed','end','clock_reads','read_calls','start','finished','probe_open','scan_open','returned','reserved','rlimit')
                            v=dict(zip(keys,values));record['result']=v
                            want=opts.get('want',0)
                            check(name+'/outcome',v['outcome']==v['returned']==want,v)
                            check(name+'/inspection',v['inspection']==opts.get('inspection',want),v)
                            check(name+'/bounded-syscall-counts',v['read_calls']<=8 and v['clock_reads']<=64,v)
                            if opts.get('fault')!=72:check(name+'/caller-fd-preserved',v['probe_open']==1,v)
                            check(name+'/owned-scanner-state',v['scan_open']==(1 if want==8 else 0) and v['close_attempted']==int(v['scan']>=0) and v['closed']==int(v['scan']>=0 and want!=8),v)
                            if want==0:
                                check(name+'/exact-listing',v['seen']==count and v['entries']==count+3 and v['unexpected']==-1,v)
                                check(name+'/original-deadline',v['end']==min(v['start']+1000000000,v['start']+opts.get('delta',1000000000)) and v['start']<=v['finished']<v['end'],v)
                            if want==1:check(name+'/invalid-input-no-syscalls',v['clock_reads']==v['read_calls']==0 and v['scan']==-1,v)
                            if want==3:check(name+'/unexpected-fd-recorded',v['unexpected']==probe,v)
                            if name=='high-after-lowered-limit':check(name+'/fd-exceeds-current-limit',probe>=100 and v['rlimit']==32,v)
                            if name=='read-interrupted':check(name+'/fixed-attempt-bound',v['read_calls']==8,v)
                            if name=='clock-denied':check(name+'/clock-failure-before-scan',v['scan']==-1 and v['clock_reads']==1,v)
                            if name=='cap-original-start':check(name+'/no-refreshed-deadline',v['end']-v['finished']<900000000,v)
                            if want==8:check(name+'/close-uncertainty-retained',v['inspection']==0 and v['closed']==0 and v['scan_open']==1,v)
                    except Exception as exc:
                        check(name+'/completed',False,repr(exc));record['error']=repr(exc)
                    finally:
                        for fd in reversed(fds):os.close(fd)
                        check(name+'/parent-fds-restored',set(os.listdir('/proc/self/fd'))==before)
                        observations.append(record)
                trace_cases=[('short-record',7),('zero-record',7),('unaligned-record',7),('overlong-record',7),('unterminated-name',7),('leading-zero',7),('fd-overflow',7),('unknown-type',7),('duplicate-dot',7),('duplicate-expected',7),('missing-expected',4),('missing-scanner',7),('synthetic-unexpected',3),('reordered-valid',0),('oversized-return',7),('backward-clock',6),('deadline-before-open',5),('deadline-after-eof',5),('deadline-after-close',5)]
                for name,want in trace_cases:
                    before=set(os.listdir('/proc/self/fd'));fd=os.open(W/('trace-'+name),os.O_RDWR|os.O_CREAT|os.O_CLOEXEC,0o600);row=dict(name='trace-'+name,runtime_qualified=False)
                    try:
                        config=struct.pack('<II4iiiIIqq',0,2,1,fd,0,0,fd,-1,1,0,0,1000000000)
                        rc,out,trace=trace_run(binary,env,config,fd,name);row.update(trace,rc=rc)
                        check('trace-'+name+'/owned-child-collected',trace['collected'] and trace['mutated'] and trace['exec_seen'] and rc==0,row)
                        check('trace-'+name+'/result-shape',len(out)==96,len(out))
                        if len(out)==96:
                            v=struct.unpack('<IIIIiiIIQQQQQIIIIQ',out);row['result']=list(v)
                            check('trace-'+name+'/outcome',v[0]==v[15]==want,v)
                            check('trace-'+name+'/scanner-cleanup',v[14]==0 and (v[5]==-1 or v[6]==v[7]==1),v)
                            check('trace-'+name+'/caller-fd-preserved',v[13]==1,v)
                            check('trace-'+name+'/bounded-work',v[10]<=8 and v[9]<=64,v)
                            if name.startswith('deadline-'):check('trace-'+name+'/original-end-passed',v[12]>=v[8] and v[8]==v[11]+1000000000,v)
                            if name in ('deadline-after-eof','deadline-after-close'):check('trace-'+name+'/late-completion-refused',v[1]==0 and v[0]==5,v)
                            if name=='synthetic-unexpected':check('trace-'+name+'/unexpected-value',v[4]==100,v)
                            check('trace-'+name+'/native-syscall-domain',set(trace['syscalls'])<={0,1,3,72,97,138,217,228,231,257},trace)
                    except Exception as exc:
                        check('trace-'+name+'/completed',False,repr(exc));row['error']=repr(exc)
                    finally:
                        os.close(fd);check('trace-'+name+'/parent-fds-restored',set(os.listdir('/proc/self/fd'))==before);observations.append(row)
    temp_root=td
result=dict(passed=passed,failed=failed,cases=len(observations),helpers=len(helpers),all_collected=all(x.get('collected') and not x.get('timed_out') for x in observations+helpers),temporary_root=temp_root,temporary_root_removed=not Path(temp_root).exists(),runtime_qualified=False)
if E:
    (E/'observations.json').write_text(json.dumps(observations,indent=2)+'\n');(E/'helpers.json').write_text(json.dumps(helpers,indent=2)+'\n');(E/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
