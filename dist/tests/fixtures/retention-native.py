"""Disconnected native build/codec tests. Fixture replies never prove custody."""
from pathlib import Path
import ctypes,hashlib,importlib.util,json,os,platform,shutil,signal,struct,subprocess,sys,tempfile,time

R=Path(sys.argv[1]).resolve();N=R/'packaging/native';passed=failed=0
def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' '+str(detail)[:900],flush=True)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(argv,*,data=None,env=None,timeout=20):
    p=subprocess.Popen([str(x) for x in argv],stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env or ENV,start_new_session=True)
    timed=False
    try:out,err=p.communicate(data,timeout=timeout)
    except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
    return dict(rc=p.returncode,out=out,err=err,collected=p.poll() is not None,timed=timed)
def trace_entry(binary):
    """Observe the native post-exec syscall domain of an owned fixture child."""
    lib=ctypes.CDLL(None,use_errno=True);lib.ptrace.restype=ctypes.c_long
    lib.ptrace.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_void_p,ctypes.c_void_p]
    def ptrace(op,pid,addr=0,data=0):
        answer=lib.ptrace(op,pid,ctypes.c_void_p(addr),ctypes.c_void_p(data))
        if answer==-1:raise OSError(ctypes.get_errno(),'ptrace')
    pid=os.fork()
    if pid==0:
        try:
            ptrace(0,0);os.kill(os.getpid(),signal.SIGSTOP)
            os.execve(str(binary),[str(binary),'--validate','--fixture'],ENV)
        except BaseException:os._exit(92)
    seen_exec=False;calls=[];end=time.monotonic()+3;collected=False
    try:
        _,status=os.waitpid(pid,0)
        if not os.WIFSTOPPED(status):
            collected=os.WIFEXITED(status) or os.WIFSIGNALED(status)
            raise RuntimeError('initial trace stop missing')
        ptrace(0x4200,pid,0,1|0x10|0x100000)
        ptrace(24,pid)
        while time.monotonic()<end:
            got,status=os.waitpid(pid,os.WNOHANG)
            if not got:time.sleep(.001);continue
            if os.WIFEXITED(status):collected=True;return dict(rc=os.WEXITSTATUS(status),exec_seen=seen_exec,syscalls=calls,collected=True)
            if os.WIFSIGNALED(status):collected=True;raise RuntimeError('traced child signalled')
            if status>>16==4:seen_exec=True
            elif os.WSTOPSIG(status)==signal.SIGTRAP|0x80 and seen_exec:
                regs=(ctypes.c_ulonglong*27)();ptrace(12,pid,0,ctypes.addressof(regs));calls.append(regs[15])
            elif os.WSTOPSIG(status) not in (signal.SIGTRAP,signal.SIGTRAP|0x80):raise RuntimeError('unexpected trace stop')
            ptrace(24,pid)
        raise TimeoutError('native trace deadline')
    finally:
        if not collected:
            try:os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:pass
            try:os.waitpid(pid,0)
            except ChildProcessError:pass

if platform.system()!='Linux' or platform.machine()!='x86_64':
    print('SKIP native development profile requires Linux x86-64; no qualified runtime claim')
    print('PASS 0 FAIL 0 SKIP 1');raise SystemExit(0)
with tempfile.TemporaryDirectory(prefix='mercury-native-test-') as td:
    W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir()
    ENV=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
    builder=N/'build-retention-client.py'
    check('native-build-tool-present',builder.is_file())
    if builder.is_file():
        built=run(['/usr/bin/python3','-B',builder,'--output',W/'build'],timeout=45)
        check('reproducible-native-build',built['rc']==0 and built['collected'] and not built['timed'],built['err'].decode())
        if built['rc']==0:
            B=W/'build';binary=B/'retention-client';manifest=json.loads((B/'manifest.json').read_text())
            check('two-independent-identical-images',manifest['reproducible'] and manifest['builds'][0]['sha256']==manifest['builds'][1]['sha256']==digest(binary))
            check('independent-frozen-source-copies',all((B/label/row['path']).is_file() and digest(B/label/row['path'])==row['sha256'] for label in ('build-a','build-b') for row in manifest['sources']))
            check('actual-native-format',manifest['elf']['machine']==62 and manifest['elf']['type']==2 and not manifest['undefined_symbols'] and manifest['elf']['runtime_dependencies']==[])
            check('no-libc-recipe',all(flag in manifest['flags'] for flag in ('-nostdlib','-nostartfiles','-nodefaultlibs','-fno-builtin','-fno-stack-protector','-fno-tree-loop-distribute-patterns')))
            check('source-and-toolchain-recorded',len(manifest['sources'])==5 and all(len(x['sha256'])==64 for x in manifest['sources']) and all(len(x['sha256'])==64 and x['version'] for x in manifest['toolchain']))
            check('artifact-never-grants-authority',manifest['runtime_qualified'] is False and manifest['production_entry']=='unavailable')
            normal_env=dict(ENV,LD_PRELOAD='/nonexistent/fixture.so',PERL5OPT='-MNonexistent',MERCURY_NATIVE_TEST='1',MERCURY_TEAM_LIFETIME_FD='99')
            for i,args in enumerate(([],['--help'],['--validate'],['--fixture','--authorized'],['/bin/true'])):
                result=run([binary,*args],data=b'x'*4096,env=normal_env,timeout=3)
                check('entry-terminal-unavailable-'+str(i),result['rc']==2 and not result['out'] and not result['err'] and result['collected'] and not result['timed'])
            try:
                observed=trace_entry(binary)
                check('native-entry-only-exits',observed['exec_seen'] and observed['rc']==2 and observed['collected'] and 231 in observed['syscalls'] and set(observed['syscalls'])<={59,231},observed)
            except Exception as e:check('native-entry-only-exits',False,repr(e))
            spec=importlib.util.spec_from_file_location('native_build',builder);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            original=binary.read_bytes();eh=struct.unpack_from('<16sHHIQQQIHHHHHH',original);phoff,phsize,phnum=eh[5],eh[9],eh[10]
            def mutate(name,change):
                data=bytearray(original);change(data);path=W/('mutant-'+name);path.write_bytes(data)
                try:module.inspect_elf(path);refused=False
                except (ValueError,OSError):refused=True
                check('elf-refuses-'+name,refused)
            mutate('dynamic-type',lambda b:struct.pack_into('<H',b,16,3))
            mutate('wrong-machine',lambda b:struct.pack_into('<H',b,18,183))
            mutate('missing-program-headers',lambda b:struct.pack_into('<H',b,56,0))
            mutate('program-table-outside-file',lambda b:struct.pack_into('<Q',b,32,len(b)+1))
            mutate('interpreter',lambda b:struct.pack_into('<I',b,phoff,3))
            mutate('dynamic-section',lambda b:struct.pack_into('<I',b,phoff,2))
            mutate('tls',lambda b:struct.pack_into('<I',b,phoff,7))
            stack=next(phoff+i*phsize for i in range(phnum) if struct.unpack_from('<I',original,phoff+i*phsize)[0]==0x6474e551)
            mutate('executable-stack',lambda b:struct.pack_into('<I',b,stack+4,7))
            load=next(phoff+i*phsize for i in range(phnum) if struct.unpack_from('<I',original,phoff+i*phsize)[0]==1)
            mutate('writable-executable-segment',lambda b:struct.pack_into('<I',b,load+4,7))
            mutate('unmapped-entry',lambda b:struct.pack_into('<Q',b,24,0))
            mutate('oversize',lambda b:b.extend(b'x'*65536))
            existing=W/'existing';existing.mkdir();(existing/'sentinel').write_bytes(b'keep')
            result=run(['/usr/bin/python3','-B',builder,'--output',existing]);check('build-refuses-existing-output',result['rc']!=0 and list(existing.iterdir())==[existing/'sentinel'] and (existing/'sentinel').read_bytes()==b'keep')
            fixture=W/'source';shutil.copytree(N,fixture/'packaging/native')
            result=run(['/usr/bin/python3','-B',fixture/'packaging/native/build-retention-client.py','--output',fixture/'packaging/native/generated'])
            check('build-output-cannot-enter-source-ship-tree',result['rc']!=0 and not (fixture/'packaging/native/generated').exists())
            result=run(['/usr/bin/python3','-B',builder,'--cc','/does/not/exist','--output',W/'missing-tool'])
            check('missing-tool-never-installs-or-publishes',result['rc']!=0 and not (W/'missing-tool/retention-client').exists())
            driver=W/'driver'
            command=['/usr/bin/gcc',*manifest['flags'],'-I',N,N/'start-linux-x86_64.S',N/'retention-client-core.c',R/'tests/fixtures/retention-native-driver.c','-o',driver]
            result=run(command);check('native-unit-driver-build',result['rc']==0 and not result['timed'],result['err'].decode())
            if result['rc']==0:
                module.inspect_elf(driver)
                base=bytearray(256);base[:8]=b'MRCV0001';struct.pack_into('<II',base,8,256,1)
                for i in range(7):base[16+32*i:48+32*i]=bytes([i+1])*32
                struct.pack_into('<QQ',base,240,9000000000,8000000000)
                reply=bytearray(base);reply[:8]=b'MRCR0001';struct.pack_into('<I',reply,12,0)
                def exercise(name,request=base,response=reply,*,length=256,reply_length=256,entered=1000000000,now=1100000000,reply_now=1200000000,decode=0,reply_code=0,status=0,end=2000000000):
                    data=bytearray(554);struct.pack_into('<IIIIQQQ',data,0,2,length,reply_length,0,entered,now,reply_now)
                    data[40:40+min(len(request),257)]=request[:257];data[297:297+min(len(response),257)]=response[:257]
                    got=run([driver],data=bytes(data),timeout=3)
                    ok=got['rc']==0 and len(got['out'])==32 and not got['err'] and not got['timed']
                    fields=struct.unpack('<IIIIQII',got['out']) if ok else None
                    expected=(decode,reply_code if decode==0 else 65535,status if decode==0 and reply_code==0 else 0xffffffff,0 if decode==0 else 1,end if decode==0 else 0,15,0)
                    check(name,ok and fields==expected,dict(got=fields,expected=expected,err=got['err'].decode()))
                exercise('bounded-request-and-matching-reply')
                for n in (0,1,255,257,0xffffffff):exercise('request-length-'+str(n),length=n,decode=1)
                for n in (0,1,255,257,0xffffffff):exercise('reply-length-'+str(n),reply_length=n,reply_code=5)
                for i in range(8):
                    b=bytearray(base);b[i]^=1;exercise('request-magic-'+str(i),b,decode=1)
                    b=bytearray(reply);b[i]^=1;exercise('reply-magic-'+str(i),response=b,reply_code=5)
                for n in (0,255,257):
                    b=bytearray(base);struct.pack_into('<I',b,8,n);exercise('request-declared-size-'+str(n),b,decode=1)
                    b=bytearray(reply);struct.pack_into('<I',b,8,n);exercise('reply-declared-size-'+str(n),response=b,reply_code=5)
                for n in (0,2,3,0xffffffff):
                    b=bytearray(base);struct.pack_into('<I',b,12,n);exercise('unsupported-request-version-'+str(n),b,decode=1)
                for i in range(7):
                    b=bytearray(base);b[16+32*i:48+32*i]=b'\0'*32;exercise('empty-context-'+str(i),b,decode=2)
                    b=bytearray(reply);b[16+32*i]^=1;exercise('reply-context-substitution-'+str(i),response=b,reply_code=2)
                for status in (0,2,3):
                    b=bytearray(reply);struct.pack_into('<I',b,12,status);exercise('parsed-status-grants-no-authority-'+str(status),response=b,status=status)
                for status in (1,4,0xffffffff):
                    b=bytearray(reply);struct.pack_into('<I',b,12,status);exercise('unknown-reply-status-'+str(status),response=b,reply_code=5)
                exercise('clock-before-entry',now=999999999,decode=4)
                exercise('client-cap-expiry',now=2000000000,decode=3)
                exercise('reply-at-expiry',reply_now=2000000000,reply_code=3)
                exercise('reply-before-entry',reply_now=999999999,reply_code=4)
                exercise('reply-clock-regression',reply_now=1050000000,reply_code=4)
                for offset in (240,248):
                    b=bytearray(reply);b[offset]^=1;exercise('reply-end-substitution-'+str(offset),response=b,reply_code=2)
                    b=bytearray(base);struct.pack_into('<Q',b,offset,1100000000);exercise('original-or-requested-end-expired-'+str(offset),b,decode=3)
                    b=bytearray(base);struct.pack_into('<Q',b,offset,1500000000);q=bytearray(b);q[:8]=b'MRCR0001';struct.pack_into('<I',q,12,0);exercise('earlier-end-preserved-'+str(offset),b,q,end=1500000000)
                b=bytearray(base);limit=(1<<64)-1;struct.pack_into('<QQ',b,240,limit,limit);q=bytearray(b);q[:8]=b'MRCR0001';struct.pack_into('<I',q,12,0)
                exercise('deadline-addition-saturates',b,q,entered=limit-10,now=limit-9,reply_now=limit-1,end=limit)
                exercise('saturated-deadline-still-expires',b,q,entered=limit-10,now=limit,decode=3)
print(f'PASS {passed} FAIL {failed}')
raise SystemExit(bool(failed))
