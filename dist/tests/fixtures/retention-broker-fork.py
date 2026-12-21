"""Native descriptor-mechanism fixtures, never live broker/custody qualification."""
from pathlib import Path
import array,ctypes,fcntl,hashlib,json,os,platform,select,signal,socket,struct,subprocess,sys,tempfile,time
R=Path(sys.argv[1]).resolve();N=R/'packaging/native';E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
passed=failed=0;observations=[];helpers=[]
def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' '+str(detail)[:1000],flush=True)
def run(argv,env,timeout=45):
    p=subprocess.Popen([str(x) for x in argv],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    timed=False
    try:out,err=p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
    row=dict(argv=[str(x) for x in argv],rc=p.returncode,collected=True,timed_out=timed,stdout=out.decode(),stderr=err.decode());helpers.append(row);return row
def receive(s):
    data,anc,flags,_=s.recvmsg(32,socket.CMSG_SPACE(16*4),socket.MSG_CMSG_CLOEXEC)
    fds=[]
    try:
        for level,kind,body in anc:
            assert level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS
            a=array.array('i');a.frombytes(body[:len(body)//4*4]);fds.extend(a)
        while data and len(data)<32:data+=s.recv(32-len(data))
        assert len(data)==32 and not flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC),(len(data),flags)
        values=struct.unpack('<IIIIQQ',data)
        return dict(zip(('kind','pid','a','b','mask','extra'),values)),fds
    except BaseException:
        for fd in fds:os.close(fd)
        raise
def event(s,kind):
    row,fds=receive(s)
    if row['kind']!=kind:
        for fd in fds:os.close(fd)
        raise AssertionError((kind,row))
    return row,fds
def mask(fds):return sum(1<<fd for fd in fds)
def fdset(pid):return {int(x) for x in os.listdir(f'/proc/{pid}/fd')}
def wait_fdset(pid,expected):
    end=time.monotonic()+.5
    while True:
        seen=fdset(pid)
        if seen==expected or time.monotonic()>=end:return seen
        time.sleep(.001)
def eof(fd):
    try:return os.read(fd,1)==b''
    except BlockingIOError:return False
def free_lock(path):
    fd=os.open(path,os.O_RDWR|os.O_CLOEXEC)
    try:
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);return True
        except BlockingIOError:return False
    finally:os.close(fd)
def released(reader,path,want):
    end=time.monotonic()+.5
    while True:
        seen=(eof(reader),free_lock(path))
        if seen==(want,want) or time.monotonic()>=end:return seen
        time.sleep(.001)
def send_rights(s,byte,fds):
    assert s.sendmsg([byte],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',fds))])==1
def orphan_cleanup():
    # This isolated test process is a temporary subreaper; no unrelated children.
    end=time.monotonic()+1;collected=0
    while time.monotonic()<end:
        try:pid,_=os.waitpid(-1,os.WNOHANG)
        except ChildProcessError:return collected,True
        if pid:collected+=1
        else:time.sleep(.001)
    return collected,False
if platform.system()!='Linux' or platform.machine()!='x86_64':
    print('SKIP Linux x86-64 native fixture unavailable; runtime unqualified');print('PASS 0 FAIL 0 SKIP 1');raise SystemExit(0)
with tempfile.TemporaryDirectory(prefix='mercury-native-broker-') as td:
    W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir()
    env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
    fixture=R/'tests/fixtures/retention-broker-fork.c'
    check('native-broker-fixture-present',fixture.is_file())
    if fixture.is_file():
        built=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'build'],env)
        check('unchanged-unavailable-image-build',built['rc']==0 and not built['timed_out'],built)
        if built['rc']==0:
            manifest=json.loads((W/'build/manifest.json').read_text());image=(W/'build/retention-client').read_bytes()
            check('normal-image-unqualified',manifest['runtime_qualified'] is False and manifest['production_entry']=='unavailable')
            check('normal-image-reproducible',manifest['reproducible'] and manifest['builds'][0]['sha256']==manifest['builds'][1]['sha256'])
            binary=W/'broker-fixture'
            compiled=run(['/usr/bin/gcc',*manifest['flags'],'-I',N,N/'start-linux-x86_64.S',N/'retention-client-core.c',N/'retention-client-io.c',N/'retention-broker-fds.c',fixture,'-o',binary],env)
            check('freestanding-fixture-build',compiled['rc']==0 and not compiled['timed_out'],compiled)
            if E:(E/'build-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
            if compiled['rc']==0:
                lib=ctypes.CDLL(None,use_errno=True);previous=ctypes.c_int()
                assert lib.prctl(37,ctypes.byref(previous),0,0,0)==0 and lib.prctl(36,1,0,0,0)==0
                try:
                    cases=['queued-a-revised','queued-a-weak','guard-retained-a','ordinary-a-receive','control-rights-drained','control-rights-truncated','control-rights-in-stopped-stub','image-exec-offset','startup-extra-fd','startup-high-fd','a-prescrub-set']
                    for name in cases:
                        before=len(os.listdir('/proc/self/fd'));resources=[];sockets=[];child_handles={};p=None;row=dict(name=name);start=time.monotonic()
                        def keep(fd):resources.append(fd);return fd
                        def closefd(fd):
                            os.close(fd);resources.remove(fd)
                        def child_handle(pid):
                            handle=keep(os.pidfd_open(pid));child_handles[pid]=handle;return handle
                        def send_signal(pid,sig):signal.pidfd_send_signal(child_handles[pid],sig)
                        try:
                            owner,broker=socket.socketpair();owner.settimeout(2);sockets.extend((owner,broker))
                            imagefd=keep(os.memfd_create('native-fixture-image',os.MFD_CLOEXEC|os.MFD_ALLOW_SEALING|0x10))
                            assert os.write(imagefd,image)==len(image);os.fchmod(imagefd,0o700);fcntl.fcntl(imagefd,fcntl.F_ADD_SEALS,0x2f);os.lseek(imagefd,17,os.SEEK_SET)
                            check(name+'/sealed-image',fcntl.fcntl(imagefd,fcntl.F_GET_SEALS)&0x2f==0x2f)
                            ctl=broker.fileno();mode=1 if name=='queued-a-weak' else 2 if name=='guard-retained-a' else 3 if name=='a-prescrub-set' else 0
                            inherited=[ctl,imagefd]
                            if name=='startup-extra-fd':inherited.append(keep(os.open(W/'extra',os.O_RDWR|os.O_CREAT|os.O_CLOEXEC,0o600)))
                            if name=='startup-high-fd':
                                extra=keep(os.open(W/'extra-high',os.O_RDWR|os.O_CREAT|os.O_CLOEXEC,0o600))
                                inherited.append(keep(fcntl.fcntl(extra,fcntl.F_DUPFD_CLOEXEC,100)));closefd(extra)
                            assert max(ctl,imagefd)<64
                            p=subprocess.Popen([str(binary)],env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,pass_fds=tuple(inherited),start_new_session=True)
                            p.stdin.write(struct.pack('<IIII',ctl,imagefd,mode,0));p.stdin.close();p.stdin=None;broker.close()
                            if name in ('startup-extra-fd','startup-high-fd'):
                                refused,got=event(owner,10);assert not got
                                check(name+'/refused-before-child',refused['pid']==0 and refused['a']==1 and (refused['extra']==inherited[-1] if name=='startup-high-fd' else refused['mask']==mask(inherited)),refused)
                                p.wait(timeout=2);check(name+'/terminal-refusal',p.returncode==2)
                                row.update(refusal=refused)
                            else:
                                offer,got=event(owner,1);assert len(got)==1
                                oa=socket.socket(fileno=got[0]);oa.settimeout(2);sockets.append(oa);pid_a=offer['pid'];child_handle(pid_a)
                                closed,got=event(owner,3);assert not got
                                if mode==3:
                                    before_scrub=fdset(pid_a);row['a_prescrub_fds']=sorted(before_scrub)
                                    check(name+'/independent-a-prescrub-set',before_scrub=={ctl,imagefd,offer['a'],offer['b']},before_scrub)
                                    send_signal(pid_a,signal.SIGCONT)
                                ack,got=event(oa,2);assert not got
                                check(name+'/a-fork-set',offer['mask']==mask([ctl,imagefd,offer['a'],offer['b']]),offer)
                                check(name+'/a-scrub-set',fdset(pid_a)=={imagefd,offer['b']})
                                expected_a={ctl,imagefd,offer['b']} if mode in (1,2) else {ctl,imagefd}
                                check(name+'/broker-after-a',closed['mask']==mask(expected_a) and fdset(p.pid)==expected_a,closed)
                                reader,writer=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK);keep(reader);keep(writer)
                                lockpath=W/(name+'.lock');held=keep(os.open(lockpath,os.O_RDWR|os.O_CREAT|os.O_CLOEXEC,0o600));fcntl.flock(held,fcntl.LOCK_SH)
                                if name.startswith('queued-a') or name in ('guard-retained-a','ordinary-a-receive','a-prescrub-set'):
                                    send_rights(oa,b'A',[writer,held]);closefd(writer);closefd(held)
                                    check(name+'/queued-resources-live',released(reader,lockpath,False)==(False,False))
                                if name=='ordinary-a-receive':
                                    send_signal(pid_a,signal.SIGCONT);received,got=event(oa,8);assert not got
                                    owner.sendall(b'a');done,got=event(owner,7);assert not got
                                    check(name+'/all-rights-cloexec-and-closed',received['a']==2 and received['extra']==1 and received['mask']==mask([imagefd,offer['b']]),received)
                                    check(name+'/ordinary-child-collected',done['a']==0)
                                    check(name+'/ordinary-release',released(reader,lockpath,True)==(True,True))
                                    row.update(received=received,a_done=done)
                                else:
                                    owner.sendall(b'b')
                                    if name=='guard-retained-a':
                                        refused,got=event(owner,10);assert not got
                                        check(name+'/extra-receiver-refused-before-b',refused['pid']==0 and refused['a']==2 and bool(refused['mask']&(1<<offer['b'])),refused)
                                        send_signal(pid_a,signal.SIGKILL);owner.sendall(b'a');done,got=event(owner,7);assert not got
                                        check(name+'/known-broker-copy-still-accounted',released(reader,lockpath,False)==(False,False))
                                        row.update(refusal=refused,a_done=done)
                                    else:
                                        b_offer,got=event(owner,4);assert len(got)==1
                                        ob=socket.socket(fileno=got[0]);ob.settimeout(2);sockets.append(ob);pid_b=b_offer['pid'];child_handle(pid_b)
                                        b_closed,got=event(owner,5);assert not got
                                        expected_b={ctl,imagefd,b_offer['a'],b_offer['b']}|({offer['b']} if mode==1 else set())
                                        b_live_fds=fdset(pid_b);row['b_live_fds']=sorted(b_live_fds)
                                        check(name+'/stopped-b-exact-set',b_offer['mask']==mask(expected_b) and b_live_fds==expected_b,b_offer)
                                        check(name+'/broker-copies-closed',b_closed['mask']==mask([ctl,imagefd]) and fdset(p.pid)=={ctl,imagefd},b_closed)
                                        send_signal(pid_a,signal.SIGKILL);owner.sendall(b'a');a_done,got=event(owner,7);assert not got
                                        check(name+'/a-collected',a_done['a']==signal.SIGKILL)
                                        if name.startswith('queued-a') or name=='a-prescrub-set':
                                            observed=released(reader,lockpath,name!='queued-a-weak')
                                            check(name+'/effect-while-b-stopped',observed==((True,True) if name!='queued-a-weak' else (False,False)),observed)
                                            row['while_b_stopped']=observed
                                            if name=='queued-a-weak':
                                                info=Path(f'/proc/{pid_b}/fdinfo/{offer["b"]}').read_text()
                                                flags=int(next(line.split()[1] for line in info.splitlines() if line.startswith('flags:')),8)
                                                check(name+'/cloexec-does-not-prevent-fork-hold',bool(flags&os.O_CLOEXEC),flags)
                                        elif name.startswith('control-rights'):
                                            if name=='control-rights-in-stopped-stub':
                                                owner.sendall(b'c');ready,got=event(owner,11);assert not got
                                                waited,status=os.waitpid(p.pid,os.WUNTRACED);assert waited==p.pid and os.WIFSTOPPED(status)
                                                send_rights(owner,b'!', [writer,held]);closefd(writer);closefd(held)
                                                os.kill(p.pid,signal.SIGCONT)
                                                after_close=wait_fdset(p.pid,{imagefd})
                                                check(name+'/broker-control-copy-actually-closed',after_close=={imagefd},after_close)
                                                check(name+'/stub-still-holds-control',fdset(pid_b)==expected_b)
                                                observed=released(reader,lockpath,False)
                                                check(name+'/queued-control-rights-held-by-stub',observed==(False,False))
                                                row.update(broker_after_close=sorted(after_close),control_held_while_b_stopped=list(observed))
                                            else:
                                                rights=[writer,held]* (16 if name=='control-rights-truncated' else 1)
                                                send_rights(owner,b'!',rights);closefd(writer);closefd(held)
                                                drained,got=event(owner,6);assert not got
                                                check(name+'/control-refused-after-disposal',drained['a']==(16 if name=='control-rights-truncated' else 2) and drained['extra']==1,drained)
                                                check(name+'/no-installed-fd-leak',drained['mask']==mask([ctl,imagefd]) and fdset(p.pid)=={ctl,imagefd})
                                                check(name+'/drain-releases-with-stub-alive',released(reader,lockpath,True)==(True,True))
                                                check(name+'/truncation-observed',bool(drained['b']&socket.MSG_CTRUNC)==(name=='control-rights-truncated'))
                                                row['drained']=drained
                                        if name=='image-exec-offset':send_signal(pid_b,signal.SIGCONT)
                                        else:send_signal(pid_b,signal.SIGKILL)
                                        if name!='control-rights-in-stopped-stub':
                                            owner.sendall(b'k');b_done,got=event(owner,9);assert not got
                                            check(name+'/b-collected',b_done['a']==(2<<8 if name=='image-exec-offset' else signal.SIGKILL),b_done)
                                            row['b_done']=b_done
                                        row.update(b_offer=b_offer,a_done=a_done)
                                        if name!='image-exec-offset':check(name+'/resources-released-after-b',released(reader,lockpath,True)==(True,True))
                                if name!='control-rights-in-stopped-stub':owner.sendall(b'q')
                                p.wait(timeout=2);check(name+'/broker-collected',p.returncode==0,p.returncode)
                                if name=='guard-retained-a':check(name+'/cleanup-releases-retained-copy',released(reader,lockpath,True)==(True,True))
                                check(name+'/shared-image-offset-unchanged',os.lseek(imagefd,0,os.SEEK_CUR)==17)
                                separate=keep(os.open(f'/proc/self/fd/{imagefd}',os.O_RDONLY|os.O_CLOEXEC))
                                try:fcntl.flock(separate,fcntl.LOCK_EX|fcntl.LOCK_NB);no_image_lock=True
                                except BlockingIOError:no_image_lock=False
                                closefd(separate);check(name+'/image-has-no-lock-carrier',no_image_lock)
                                row.update(a_offer=offer,broker_after_a=closed)
                        except Exception as exc:
                            check(name+'/fixture-completed',False,repr(exc));row['error']=repr(exc)
                        finally:
                            for handle in child_handles.values():
                                try:signal.pidfd_send_signal(handle,signal.SIGKILL)
                                except ProcessLookupError:pass
                            if p is not None and p.poll() is None:
                                try:owner.sendall(b'q');p.wait(timeout=.5)
                                except (OSError,subprocess.TimeoutExpired):
                                    try:os.killpg(p.pid,signal.SIGKILL)
                                    except ProcessLookupError:pass
                                    p.wait(timeout=2)
                            for s in sockets:s.close()
                            for fd in reversed(resources):os.close(fd)
                            reaped,clean=orphan_cleanup()
                            check(name+'/all-owned-children-collected',clean)
                            check(name+'/parent-fds-restored',len(os.listdir('/proc/self/fd'))==before)
                            row.update(collected=p is not None and p.returncode is not None,orphan_reaps=reaped,children_collected=clean,elapsed=time.monotonic()-start,runtime_qualified=False)
                            observations.append(row)
                finally:assert lib.prctl(36,previous.value,0,0,0)==0
    temp_root=td
result=dict(passed=passed,failed=failed,observations=len(observations),helpers=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=temp_root,temporary_root_removed=not Path(temp_root).exists(),runtime_qualified=False)
if E:
    (E/'observations.json').write_text(json.dumps(observations,indent=2)+'\n');(E/'helpers.json').write_text(json.dumps(helpers,indent=2)+'\n');(E/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
