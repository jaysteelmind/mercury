"""Owned external controller fixture. Public bytes and same uid are not authority."""
import array,errno,fcntl,json,os,select,socket,struct,sys,time
path,hex_frame,mode=sys.argv[1:4];request=bytes.fromhex(hex_frame);start,horizon,end=struct.unpack_from('<QQQ',request,256)
sockets=[];fds=[];attempts=0

def emit(event,**kw):print(json.dumps(dict(event=event,at=time.monotonic_ns(),authority='fixture_oracle',**kw)),flush=True)
def wait(s,write=False):
 now=time.monotonic_ns()
 if now>=end:raise TimeoutError('original RPC end')
 select.select([] if write else [s],[s] if write else [],[],min(.01,(end-now)/1e9))
def connect():
 s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM|socket.SOCK_CLOEXEC);s.setblocking(False);sockets.append(s)
 for _ in range(32):
  if time.monotonic_ns()>=end:raise TimeoutError('connect end')
  try:s.connect(path);emit('connected');return s
  except BlockingIOError:wait(s,True)
 raise OSError('connect calls exhausted')
def send(s,data,rights=0,shutdown=True):
 off=0
 for _ in range(32):
  if time.monotonic_ns()>=end:raise TimeoutError('send end')
  try:
   if rights and not off:
    fds.extend(os.open('/dev/null',os.O_RDONLY|os.O_CLOEXEC) for _ in range(rights));n=s.sendmsg([data],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',fds))]);emit('rights_sent',count=rights)
   else:n=s.send(data[off:])
   off+=n
   if off==len(data):break
  except BlockingIOError:wait(s,True)
 if off!=len(data):raise OSError('send calls exhausted')
 if shutdown:s.shutdown(socket.SHUT_WR)
 emit('request_sent',bytes=off,half_closed=shutdown)
def receive(s,expected):
 data=b''
 for _ in range(32):
  if time.monotonic_ns()>=end:raise TimeoutError('receive end')
  try:
   b=s.recv(321-len(data))
   if not b:
    if len(data)!=320:raise OSError('short reply')
    if data[:8]!=b'MRTD0001' or data[8:20]!=expected[8:20] or data[24:280]!=expected[24:280]:raise OSError('wrong reply context')
    status=struct.unpack_from('<I',data,20)[0];seq,registered,consumed,closing,reserved=struct.unpack_from('<5Q',data,280)
    if status not in (0,2,3) or registered&~3 or consumed&~3 or closing>1 or reserved:raise OSError('bad reply state')
    emit('ack',status=status,sequence=seq,registered=registered,consumed=consumed,closing=closing)
    return status
   data+=b
   if len(data)>320:raise OSError('extra reply')
  except BlockingIOError:wait(s)
 raise OSError('receive calls exhausted')
try:
 frame=bytearray(request)
 mutations={'wrong-context':32,'wrong-generation':64,'wrong-owner':96,'wrong-root':128,'wrong-authority':160,'wrong-C2':192,'wrong-control-id':224,'wrong-family':0,'wrong-version':12,'wrong-kind':16,'wrong-status':20,'wrong-sequence':24,'wrong-end':272,'reserved':312}
 if mode in mutations:frame[mutations[mode]]^=255
 s=connect()
 if mode=='interloper':
  bad=bytearray(request);bad[32]^=255;legitimate=connect();emit('two_connected');send(s,bad);send(legitimate,request)
  receive(s,bad)
  try:receive(legitimate,request)
  except (OSError,TimeoutError) as exc:emit('legitimate_unavailable',reason=str(exc))
  raise OSError('one-use opportunity consumed by interloper')
 if mode=='short':frame=frame[:-1]
 if mode=='long':frame+=b'x'
 if mode=='duplicate':frame=frame+bytes(frame)
 if mode=='silent':
  emit('silent');time.sleep(max(0,(end-time.monotonic_ns())/1e9)+.02);raise TimeoutError('no request')
 send(s,frame,rights=int(mode.split('-')[1]) if mode.startswith('rights-') else 0,shutdown=mode!='no-eof')
 if mode=='disconnect':s.close();emit('disconnected');raise OSError('no confirmation')
 if mode=='no-eof':
  time.sleep(max(0,(end-time.monotonic_ns())/1e9)+.02);raise TimeoutError('no EOF before original end')
 if mode=='late-ack':time.sleep(max(0,(end-time.monotonic_ns())/1e9)+.02)
 status=receive(s,frame)
 if status:raise OSError('close refused')
 lock=os.open(os.path.join(os.path.dirname(path),'team.lock'),os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW);fds.append(lock)
 held=None;queue=None;release_at=0
 if mode in ('independent-holder','queued-independent-holder'):
  held=os.open(os.path.join(os.path.dirname(path),'team.lock'),os.O_RDWR|os.O_CLOEXEC);fds.append(held);fcntl.flock(held,fcntl.LOCK_SH|fcntl.LOCK_NB);release_at=time.monotonic_ns()+300000000;emit('independent_SH')
  if mode=='queued-independent-holder':
   left,right=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET);sockets.extend([left,right]);left.sendmsg([b'q'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[held]))]);os.close(held);fds.remove(held);held=None;queue=(left,right);emit('independent_SH_queued_only')
 for attempts in range(1,1025):
  now=time.monotonic_ns()
  if now>=horizon:raise TimeoutError('original EX end')
  if held is not None and now>=release_at:os.close(held);fds.remove(held);held=None;emit('independent_SH_released')
  if queue is not None and now>=release_at:
   for endpoint in queue:endpoint.close()
   queue=None;emit('independent_queue_disposed')
  try:
   fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);at=time.monotonic_ns();emit('EX_acquired',attempt=attempts,timely=at<horizon);os.close(lock);fds.remove(lock)
   if at>=horizon:raise TimeoutError('late EX acquired and released')
   emit('complete',attempts=attempts);break
  except BlockingIOError:emit('EX_refused',attempt=attempts)
  now=time.monotonic_ns()
  if now<horizon:time.sleep(min(.01,(horizon-now)/1e9))
 else:raise OSError('EX calls exhausted')
except (OSError,TimeoutError,ValueError) as exc:emit('unavailable',reason=str(exc),EX_attempts=attempts)
finally:
 for s in sockets:s.close()
 for fd in fds:os.close(fd)
