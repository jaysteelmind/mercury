"""Import through the real menu without installed agent launchers; no live sessions."""
from pathlib import Path
import errno,fcntl,os,pty,select,socket,subprocess,sys,tempfile,termios,time

app=Path(sys.argv[1]).resolve();passed=0
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-3000:]
 passed+=1;print('PASS '+name,flush=True)

with tempfile.TemporaryDirectory(prefix='mercury-import-launch-') as tmp:
 root=Path(tmp);tools=root/'tools';tools.mkdir();calls=root/'tmux-calls'
 with socket.socket() as sock:sock.bind(('127.0.0.1',0));discovery_port=str(sock.getsockname()[1])
 (tools/'tmux').write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$TEST_TMUX_CALLS"\nexit 1\n')
 (tools/'tmux').chmod(0o755)
 def env(home,**extra):return dict(HOME=str(home),PATH=str(tools)+':/usr/bin:/bin',LANG='C.UTF-8',TERM='xterm-256color',SHELL='/bin/bash',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_NETWORK='0',MERCURY_DISCOVERY_INTERFACE='127.0.0.1',MERCURY_DISCOVERY_PORT=discovery_port,MERCURY_FORENSICS='0',MERCURY_TELEMETRY_DISABLE='1',MERCURY_ATTACH='0',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='mercury-test-missing-codex',TEST_TMUX_CALLS=str(calls),**extra)
 def run(home,*args,extra=None):return subprocess.run([str(app/'bin/mercury'),*map(str,args)],env={**env(home),**(extra or {})},capture_output=True,text=True,timeout=15)
 source=root/'source';source.mkdir();p=run(source,'init');check('source initialized',p.returncode==0,p.stderr)
 repo=source/'research';repo.mkdir();(repo/'notes.txt').write_text('retained project work\n')
 p=run(source,'add-project','Research',repo);check('source registered',p.returncode==0,p.stderr)
 archive=root/'research.mercury';p=run(source,'export','research','--output',archive);check('source exported',p.returncode==0,p.stderr)
 calls.unlink(missing_ok=True)

 def launch(home,extra,steps,args=()):
  master,slave=pty.openpty()
  def child():os.setsid();fcntl.ioctl(slave,termios.TIOCSCTTY,0)
  proc=subprocess.Popen([str(app/'bin/mercury'),*args],env={**env(home),**extra},stdin=slave,stdout=slave,stderr=slave,preexec_fn=child)
  os.close(slave);transcript=b'';pending=b''
  def read():
   nonlocal transcript,pending
   if select.select([master],[],[],.05)[0]:
    try:data=os.read(master,65536)
    except OSError as e:
     if e.errno==errno.EIO:return False
     raise
    transcript+=data;pending+=data
   return True
  try:
   for prompt,answer in steps:
    end=time.monotonic()+10
    while prompt.encode() not in pending and time.monotonic()<end:
     if not read() or proc.poll() is not None:break
    check('menu reaches '+prompt,prompt.encode() in pending,transcript)
    pending=b'';os.write(master,(answer+'\n').encode())
   end=time.monotonic()+15
   while proc.poll() is None and time.monotonic()<end:
    if not read():break
   proc.wait(timeout=2)
   while select.select([master],[],[],0)[0]:
    if not read():break
   return proc.returncode,transcript.decode(errors='replace')
  finally:
   if proc.poll() is None:proc.kill();proc.wait()
   os.close(master)

 for missing,extra in [('codex',{}),('claude',{'MERCURY_CLAUDE_BIN':'mercury-test-missing-claude','MERCURY_CODEX_BIN':'/bin/true'}),('both',{'MERCURY_CLAUDE_BIN':'mercury-test-missing-claude'})]:
  home=root/missing;home.mkdir();p=run(home,'init');assert p.returncode==0,p.stderr
  before={p.name for p in (home/'.mercury/projects').iterdir()}
  rc,out=launch(home,extra,[('Number [','1'),('Choose an action:','q')])
  check(missing+' absent: import cancellation is clean',rc==130 and {p.name for p in (home/'.mercury/projects').iterdir()}==before and not calls.exists(),out)
  steps=[('Number [','1'),('Choose an action:','f'),('Project archive:',str(archive)),('Import project?','y')]
  rc,out=launch(home,extra,steps)
  collab=home/'.mercury/projects/research'
  check(missing+' absent: transfer succeeds',rc==0 and (home/'projects/research/notes.txt').read_text()=='retained project work\n' and (collab/'project.md').is_file(),out)
  check(missing+' absent: explains saved import and deferred launch','import completed' in out and 'session not started' in out and 'mercury' in out,out)
  check(missing+' absent: no session or conversation allocated',not calls.exists() and not (collab/'state/live/session').exists() and not (collab/'state/conversations.tsv').exists(),out)
  p=run(home,'--select','3',extra=extra)
  check(missing+' absent: ordinary launch still refuses',p.returncode!=0 and 'launcher unavailable' in p.stderr and not calls.exists(),p.stderr)

 home=root/'guard';home.mkdir();p=run(home,'init');assert p.returncode==0,p.stderr
 before={p.name for p in (home/'.mercury/projects').iterdir()}
 p=run(home,'--select','1',extra={'MERCURY_CLAUDE_FLAGS':'--continue'})
 check('native conversation guard runs before transfer',p.returncode!=0 and 'refusing' in p.stderr and 'launcher unavailable' not in p.stderr and 'IMPORT A MERCURY PROJECT' not in p.stderr and {p.name for p in (home/'.mercury/projects').iterdir()}==before and not calls.exists(),p.stderr)
print(f'TRANSFER LAUNCH PASS {passed} checks')
