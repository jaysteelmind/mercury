"""A Mercury waiting at its project menu is discoverable, without any agent session."""
from pathlib import Path
import errno,fcntl,json,os,pty,select,socket,subprocess,sys,tempfile,termios,time
app=Path(sys.argv[1]).resolve();passed=0
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-1800:]
 passed+=1;print('PASS '+name,flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-menu-presence-') as tmp:
 root=Path(tmp);a=root/'source';b=root/'destination';a.mkdir();b.mkdir();tools=root/'tools';tools.mkdir();menus=[]
 (tools/'tmux').write_text('#!/bin/sh\nexit 1\n');(tools/'tmux').chmod(0o755)
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=str(s.getsockname()[1])
 def env(home,enabled='1'):return dict(HOME=str(home),PATH=str(tools)+':/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_NETWORK=enabled,MERCURY_DISCOVERY_INTERFACE='127.0.0.1',MERCURY_DISCOVERY_PORT=port,MERCURY_FORENSICS='0',MERCURY_TELEMETRY_DISABLE='1',MERCURY_CLAUDE_BIN='/bin/false',MERCURY_CODEX_BIN='/bin/false')
 def run(home,*args):return subprocess.run([str(app/'bin/mercury'),*args],env=env(home),capture_output=True,text=True,timeout=8)
 def menu(home,enabled='1'):
  master,slave=pty.openpty()
  def child():os.setsid();fcntl.ioctl(slave,termios.TIOCSCTTY,0)
  proc=subprocess.Popen([str(app/'bin/mercury')],env=env(home,enabled),stdin=slave,stdout=slave,stderr=slave,preexec_fn=child);os.close(slave);menus.append((proc,master))
  data=b'';end=time.monotonic()+5
  while time.monotonic()<end and b'Number [' not in data:
   if select.select([master],[],[],.1)[0]:
    try:data+=os.read(master,65536)
    except OSError:break
  check('main menu opens without agents',b'Number [' in data,data);return proc,master
 def close(item):
  proc,fd=item;proc.terminate();proc.wait(timeout=3);os.close(fd);menus.remove(item)
 def discovered(want,seconds=5):
  end=time.monotonic()+seconds
  while time.monotonic()<end:
   p=run(b,'transfer','discover','--seconds','.4')
   if p.returncode==0 and len(json.loads(p.stdout))==want:return True
  return False
 try:
  for h in (a,b):p=run(h,'init');assert p.returncode==0,p.stderr
  first=menu(a)
  check('source menu advertises without a tmux or agent session',discovered(1))
  second=menu(a)
  check('two menus advertise one Mercury instance',discovered(1))
  close(first)
  check('remaining menu takes over advertisement',discovered(1))
  close(second)
  check('last menu exit removes discovery presence',discovered(0))
  disabled=menu(a,'0');check('network opt-out prevents menu advertising',discovered(0));close(disabled)
  check('menu discovery never allocates a project',sorted(p.name for p in (a/'.mercury/projects').iterdir() if not p.name.startswith('.'))==['mercury'])
 finally:
  for item in list(menus):close(item)
print(f'TRANSFER PRESENCE PASS {passed} checks')
