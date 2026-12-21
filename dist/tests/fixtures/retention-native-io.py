"""Real one-shot fixture channels; none supplies production owner/custody proof."""
from pathlib import Path
import array,ast,ctypes,hashlib,json,os,platform,signal,socket,struct,subprocess,sys,tempfile,threading,time
R=Path(sys.argv[1]).resolve();N=R/'packaging/native';passed=failed=0;observations=[];helpers=[]
E=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
if E:E.mkdir()
def check(name,ok,detail=''):
    global passed,failed
    if ok:passed+=1;print('PASS '+name,flush=True)
    else:failed+=1;print('FAIL '+name+' '+str(detail)[:1000],flush=True)
def run(argv,env,timeout=20):
    p=subprocess.Popen([str(x) for x in argv],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    timed=False
    try:out,err=p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
    row=dict(argv=[str(x) for x in argv],rc=p.returncode,pid=p.pid,collected=True,timed_out=timed,stdout=out.decode(),stderr=err.decode());helpers.append(row);return row
if platform.system()!='Linux' or platform.machine()!='x86_64':
    print('SKIP native I/O development profile requires Linux x86-64; unqualified')
    print('PASS 0 FAIL 0 SKIP 1');raise SystemExit(0)
with tempfile.TemporaryDirectory(prefix='mercury-native-io-') as td:
    W=Path(td);(W/'home').mkdir();(W/'tmp').mkdir();(W/'rights-marker').write_bytes(b'fixture')
    env=dict(HOME=str(W/'home'),TMPDIR=str(W/'tmp'),PATH='/usr/bin:/bin',LANG='C',LC_ALL='C',PYTHONDONTWRITEBYTECODE='1')
    check('native-io-source-present',(N/'retention-client-io.c').is_file())
    if (N/'retention-client-io.c').is_file():
        built=run(['/usr/bin/python3','-B',N/'build-retention-client.py','--output',W/'build'],env,45)
        check('native-io-static-build',built['rc']==0 and not built['timed_out'],built['stderr'])
        if built['rc']==0:
            manifest=json.loads((W/'build/manifest.json').read_text())
            check('normal-entry-still-disconnected',manifest['production_entry']=='unavailable' and manifest['runtime_qualified'] is False)
            check('io-build-reproducible',manifest['reproducible'] and manifest['builds'][0]['sha256']==manifest['builds'][1]['sha256'])
            if E:(E/'build-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
            common=['/usr/bin/gcc',*manifest['flags'],'-I',str(N),str(N/'start-linux-x86_64.S'),str(N/'retention-client-core.c'),str(N/'retention-client-io.c'),str(R/'tests/fixtures/retention-native-io-driver.c')]
            binaries={}
            for name,flags in [('exchange',[]),('clock',['-DCLOCK_PROBE_ONLY']),('clock-denied',['-DCLOCK_PROBE_ONLY','-DDENY_CLOCK'])]:
                path=W/name;result=run([*common,*flags,'-o',path],env);check('fixture-build-'+name,result['rc']==0 and not result['timed_out'],result['stderr']);binaries[name]=path
            if all(p.exists() for p in binaries.values()):
                for name in ('clock','clock-denied'):
                    result=run([binaries[name]],env,3);check(name+'-actual-kernel-result',result['rc']==0 and not result['timed_out'] and not result['stdout'] and not result['stderr'],result)
                # Reuse only the owned-child tracer definition, not the other suite's execution.
                tree=ast.parse((R/'tests/fixtures/retention-native.py').read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='trace_entry')
                namespace=dict(ctypes=ctypes,os=os,signal=signal,time=time,ENV=env)
                exec(compile(ast.Module(body=[node],type_ignores=[]),'<owned-fixture-tracer>','exec'),namespace)
                try:
                    trace=namespace['trace_entry'](binaries['clock'])
                    check('clock-is-raw-syscall228',trace['rc']==0 and trace['collected'] and trace['exec_seen'] and trace['syscalls'].count(228)>=2 and set(trace['syscalls'])<={59,228,231},trace)
                    if E:(E/'clock-trace.json').write_text(json.dumps(trace,indent=2)+'\n')
                except Exception as exc:check('clock-is-raw-syscall228',False,repr(exc))
                interruptions={'send-eintr':2,'receive-eintr':3,'poll-eintr':4,'shutdown-eintr':5}
                cases=['ordinary','refused-reply','unavailable-reply','fragmented-reply','trickle-timeout','missing-eof','late-eof','oversized-reply','short-reply','wrong-magic','wrong-context','unknown-status','peer-closed','peer-closes-after-request','wrong-request-length','expired-request','earlier-requested-end','one-second-cap','send-backpressure','backpressure-timeout','blocking-channel','missing-cloexec','datagram-channel','inet-channel','regular-file','closed-fd','ancillary-rights',*interruptions]
                invalid={'blocking-channel','missing-cloexec','datagram-channel','inet-channel','regular-file','closed-fd'}
                timeout_cases={'trickle-timeout','missing-eof','late-eof','earlier-requested-end','one-second-cap','backpressure-timeout',*interruptions}
                protocol_cases={'oversized-reply','short-reply','wrong-magic','wrong-context','unknown-status','peer-closes-after-request','ancillary-rights'}
                for name in cases:
                    parent_before=len(os.listdir('/proc/self/fd'));stop=threading.Event();peer_state=dict(bytes=0,request_eof=False,thread_done=False);thread=None;server=None;client=None;raw_fd=None;prefill=0
                    if name=='regular-file':
                        raw_fd=os.open(W/'rights-marker',os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC);fd=raw_fd
                    elif name=='closed-fd':fd=127
                    elif name=='inet-channel':client=socket.socket(socket.AF_INET,socket.SOCK_STREAM);client.setblocking(False);fd=client.fileno()
                    else:
                        client,server=socket.socketpair(socket.AF_UNIX,socket.SOCK_DGRAM if name=='datagram-channel' else socket.SOCK_STREAM);client.setblocking(name=='blocking-channel');fd=client.fileno()
                        if name in ('send-backpressure','backpressure-timeout'):
                            while prefill<1048576:
                                try:prefill+=client.send(b'P'*1024,socket.MSG_NOSIGNAL)
                                except BlockingIOError:break
                            assert prefill<1048576
                        if name=='peer-closed':server.close();server=None
                    now=time.monotonic_ns();original=now+3_000_000_000;requested=now+600_000_000
                    if name in timeout_cases and name!='one-second-cap':requested=now+150_000_000
                    if name=='one-second-cap':requested=original
                    if name=='expired-request':original=now-1
                    request=bytearray(256);request[:8]=b'MRCV0001';struct.pack_into('<II',request,8,256,1)
                    for i in range(7):request[16+32*i:48+32*i]=bytes([i+1])*32
                    struct.pack_into('<QQ',request,240,original,requested)
                    expected_reply=bytearray(request);expected_reply[:8]=b'MRCR0001';struct.pack_into('<I',expected_reply,12,2 if name=='refused-reply' else 3 if name=='unavailable-reply' else 1 if name=='unknown-status' else 0)
                    if name=='wrong-magic':expected_reply[0]^=1
                    if name=='wrong-context':expected_reply[16]^=1
                    payload=bytes(expected_reply)+(b'X' if name=='oversized-reply' else b'')
                    if name=='short-reply':payload=payload[:128]
                    def peer():
                        try:
                            server.settimeout(.05)
                            if name in invalid:stop.wait(2);return
                            if name=='backpressure-timeout':stop.wait(2);return
                            if prefill:
                                stop.wait(.04);remaining=prefill
                                while remaining and not stop.is_set():
                                    try:chunk=server.recv(min(4096,remaining))
                                    except socket.timeout:continue
                                    if not chunk:return
                                    remaining-=len(chunk)
                                peer_state['prefill_drained']=prefill-remaining
                            chunks=[]
                            while not stop.is_set():
                                try:chunk=server.recv(257)
                                except socket.timeout:continue
                                if not chunk:peer_state['request_eof']=True;break
                                chunks.append(chunk);peer_state['bytes']+=len(chunk)
                            peer_state['request_matches']=b''.join(chunks)==request
                            if not peer_state['bytes'] or stop.is_set() or name=='peer-closes-after-request':return
                            if name in ('earlier-requested-end','one-second-cap','poll-eintr'):stop.wait(2);return
                            if name=='ancillary-rights':
                                extra=os.open(W/'rights-marker',os.O_RDONLY|os.O_CLOEXEC)
                                try:server.sendmsg([payload],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[extra]))])
                                finally:os.close(extra)
                            elif name in ('fragmented-reply','trickle-timeout'):
                                step=8 if name=='fragmented-reply' else 1;delay=.002 if name=='fragmented-reply' else .04
                                for i in range(0,len(payload),step):
                                    if stop.is_set():break
                                    server.sendall(payload[i:i+step]);stop.wait(delay)
                            else:server.sendall(payload)
                            if name in ('missing-eof','late-eof'):stop.wait(2 if name=='missing-eof' else .35)
                            if not stop.is_set():server.shutdown(socket.SHUT_WR)
                        except (BrokenPipeError,ConnectionResetError,OSError) as exc:peer_state['end_error']=type(exc).__name__
                        finally:server.close();peer_state['thread_done']=True
                    if server is not None:thread=threading.Thread(target=peer);thread.start()
                    config=bytearray(280);struct.pack_into('<IIIIQ',config,0,fd,interruptions.get(name,1 if name=='missing-cloexec' else 0),255 if name=='wrong-request-length' else 256,0,0);config[24:]=request
                    start=time.monotonic();p=None;timed=False;out=b'';err=b''
                    try:
                        p=subprocess.Popen([str(binaries['exchange'])],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=() if name=='closed-fd' else (fd,),start_new_session=True)
                        if client is not None:client.close();client=None
                        if raw_fd is not None:os.close(raw_fd);raw_fd=None
                        try:out,err=p.communicate(bytes(config),timeout=3)
                        except subprocess.TimeoutExpired:timed=True;os.killpg(p.pid,signal.SIGKILL);out,err=p.communicate()
                    finally:
                        stop.set()
                        if thread is not None:thread.join(1)
                        if client is not None:client.close()
                        if raw_fd is not None:os.close(raw_fd)
                        if server is not None and (thread is None or not thread.is_alive()):server.close()
                    elapsed=time.monotonic()-start
                    check(name+'/fixture-collected',p is not None and p.returncode==0 and not timed and len(out)==128 and not err,dict(rc=None if p is None else p.returncode,stderr=err.decode(),bytes=len(out)))
                    check(name+'/peer-collected',thread is None or not thread.is_alive())
                    check(name+'/parent-fds-restored',len(os.listdir('/proc/self/fd'))==parent_before)
                    if len(out)!=128:continue
                    values=struct.unpack_from('<IIIIQQQQQQQQQIII',out)
                    keys=['outcome','attempted','frame_result','reply_status','sent','received','end','clock_reads','waits','send_calls','receive_calls','entered','finished','fds_before','fds_after','return_code']
                    row=dict(zip(keys,values));row.update(name=name,elapsed=elapsed,peer=peer_state,prefill=prefill,collected=True,timed_out=timed,request_original_end=original,request_requested_end=requested,admission_word=struct.unpack_from('<I',out,124)[0]);observations.append(row)
                    expected=2 if name in invalid else 4 if name in timeout_cases or name=='expired-request' else 6 if name in protocol_cases else 5 if name=='peer-closed' else 1 if name=='wrong-request-length' else 0
                    check(name+'/outcome',row['outcome']==row['return_code']==expected,row)
                    check(name+'/no-admission',row['admission_word']==0)
                    check(name+'/native-fds-restored',row['fds_before']==row['fds_after'],row)
                    early=name in invalid or name in ('expired-request','wrong-request-length')
                    check(name+'/attempted-issuance',row['attempted']==(0 if early else 1),row)
                    check(name+'/sent-byte-accounting',row['sent']==(0 if early or name in ('peer-closed','backpressure-timeout','send-eintr') else 256),row)
                    check(name+'/receive-bound',row['received']<=257)
                    check(name+'/finite-original-budget',elapsed<1.5 if name=='one-second-cap' else elapsed<.9,row)
                    if not early:
                        check(name+'/selected-end',row['end']==min(original,requested,row['entered']+1_000_000_000),row)
                    if expected==0:
                        check(name+'/complete-framing',row['received']==256 and row['peer']['request_matches'] and row['peer']['request_eof'])
                        check(name+'/parsed-status-only',row['reply_status']==(2 if name=='refused-reply' else 3 if name=='unavailable-reply' else 0))
                        check(name+'/completion-before-end',row['finished']<row['end'])
                    else:check(name+'/no-partial-reply-status',row['reply_status']==0xffffffff)
                    if name=='fragmented-reply':check(name+'/actual-partial-receives',row['receive_calls']>2 and row['waits']>0,row)
                    if name=='trickle-timeout':check(name+'/bytes-retained-on-expiry',0<row['received']<256,row)
                    if name in ('missing-eof','late-eof'):check(name+'/full-frame-is-not-eof',row['received']==256 and row['outcome']==4,row)
                    if name=='oversized-reply':check(name+'/extra-byte-observed',row['received']==257)
                    if name=='short-reply':check(name+'/short-eof-observed',row['received']==128)
                    if name in ('send-backpressure','backpressure-timeout'):check(name+'/actual-send-backpressure',row['send_calls']>=1 and row['waits']>=1 and prefill>0,row)
                    if name=='ancillary-rights':check(name+'/ancillary-refused-without-fd-leak',row['outcome']==6 and row['fds_before']==row['fds_after'])
                    if name in interruptions:
                        counter={'send-eintr':'send_calls','receive-eintr':'receive_calls','poll-eintr':'waits'}.get(name)
                        check(name+'/interrupted-until-original-end',row['outcome']==4 and row['finished']>=row['end'] and (counter is None or row[counter]>1),row)
    temp_root=td
result=dict(passed=passed,failed=failed,observations=len(observations),helper_handles=len(helpers),all_helpers_collected=all(x['collected'] and not x['timed_out'] for x in helpers),temporary_root=temp_root,temporary_root_removed=not Path(temp_root).exists(),runtime_qualified=False)
if E:
    (E/'observations.json').write_text(json.dumps(observations,indent=2)+'\n');(E/'helpers.json').write_text(json.dumps(helpers,indent=2)+'\n');(E/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print(f'PASS {passed} FAIL {failed}');raise SystemExit(bool(failed))
