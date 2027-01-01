# 2026-09-21 — protocol_version: 1
"""Key-level PTY tests; stdout is the selected number, no agents are launched."""
from pathlib import Path
import errno,fcntl,os,pty,re,select,signal,struct,subprocess,sys,tempfile,termios,time
src=Path(sys.argv[1]);helper=src/'bin/mercury-menu';passed=0
ansi=re.compile(r'\x1b\[[?0-9;]*[A-Za-z]')
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-2000:]
 passed+=1;print('PASS '+name,flush=True)
check('navigation helper exists',helper.exists())
with tempfile.TemporaryDirectory(prefix='mercury-nav-') as tmp:
 env=dict(HOME=tmp,PATH='/usr/bin:/bin',LANG='C.UTF-8',TERM='xterm-256color',COLORTERM='truecolor')
 def exercise(keys,default=3,names=('tailcat','video','server-manage'),invalid=(),size=(24,80),extra=None,resize=None,terminate=False,terminate_signal=signal.SIGTERM,trigger=b'Number [',manage=False):
  m,s=pty.openpty();fcntl.ioctl(s,termios.TIOCSWINSZ,struct.pack('HHHH',*size,0,0));saved=termios.tcgetattr(s)
  rows=[v for n in names for v in (n,n,'/repo','hash')] if manage else names
  p=subprocess.Popen(['perl',str(helper),'manage' if manage else 'select',str(default),str(len(names)),*rows,*invalid],stdin=s,stderr=s,stdout=subprocess.PIPE,env={**env,**(extra or {})});data=b'';sent=False;end=time.monotonic()+8
  try:
   while time.monotonic()<end:
    if select.select([m],[],[],.05)[0]:
     try:data+=os.read(m,65536)
     except OSError as e:
      if e.errno==errno.EIO:break
      raise
    if trigger in data and not sent:
     if resize:fcntl.ioctl(s,termios.TIOCSWINSZ,struct.pack('HHHH',*resize,0,0));p.send_signal(signal.SIGWINCH);time.sleep(.05)
     if terminate:p.send_signal(terminate_signal)
     else:os.write(m,keys)
     sent=True
    if p.poll() is not None:break
   p.wait(timeout=2)
   while select.select([m],[],[],0)[0]:
    try:data+=os.read(m,65536)
    except OSError:break
   restored=termios.tcgetattr(s)==saved
   return p.returncode,p.stdout.read().decode(),data.decode(errors='replace').replace('\r\n','\n'),restored
  finally:
   if p.poll() is None:p.kill();p.wait()
   p.stdout.close();os.close(m);os.close(s)
 def choose(name,keys,want,**kw):
  rc,out,raw,restored=exercise(keys,**kw);check(name,rc==0 and out==str(want)+'\n',raw+out);check(name+' restores terminal',restored and '\x1b[?1049l' in raw,raw);return raw
 down,up=b'\x1b[B',b'\x1b[A'
 for n,pair in enumerate(('claude,codex','antigravity,codex','claude,antigravity','symi,codex','claude,symi','symi,antigravity'),2):
  raw=choose('inline '+pair,down*n+b'\r'+up*(n+1)+b'\r','agents\t4\t'+pair,manage=True,default=5)
  frames=ansi.sub('',raw.replace('\x1b[H\x1b[2J','\f')).split('\f')
  check('one screen with selected pair', 'YOUR PROJECTS' in frames[-1] and 'AGENTS' in frames[-1] and '[x]' in frames[-1] and 'AGENTS   /' not in raw,raw)
  raw=choose('space selects '+pair,down*n+b' '+up*(n+1)+b'\r','agents\t4\t'+pair,manage=True,default=5)
  check('space marks the chosen pair and shows the key', '[x] '+' + '.join(name.title() for name in pair.split(',')) in ansi.sub('',raw) and 'Space' in raw,raw)
 choose('space resets to saved pair',down*5+b' '+up*4+b' '+up+b'\r',5,manage=True,default=5)
 choose('space never opens a project',b' '+down+b'\r',4,manage=True,default=3)
 choose('space never submits a typed number',down*5+b'3 \x7f4\r',4,manage=True,default=5)
 choose('reset to saved pair',down*3+b'\r'+up*2+b'\r'+up+b'\r',5,manage=True,default=5)
 choose('inline registration',down*2+b'\r0\r','agents\t0\tclaude,codex',manage=True,default=5)
 choose('inline never overrides import',down*2+b'\r1\r3\r','agents\t3\tclaude,codex',manage=True,default=5)
 choose('short screen long list',down*4+b'\r'+up*4+b'\r','agents\t32\tclaude,antigravity',manage=True,default=32,names=tuple(map(str,range(30))),size=(10,48))
 choose('numeric overflow cannot select agent row',b'6\r\x7f3\r',3,manage=True)
 raw=choose('inline missing label',b'\r',3,manage=True,extra={'MERCURY_MENU_MISSING':'antigravity'})
 check('missing inline tool shown','Missing antigravity' in raw,raw)
 raw=choose('explicit launch stays fixed',b'\r',3,manage=True,extra={'MERCURY_MENU_FIXED':'left'})
 check('no conflicting agent controls','AGENTS' not in raw and 'A agents' not in raw,raw)
 for i,pair in enumerate(('claude,codex','antigravity,codex','claude,antigravity','symi,codex','claude,symi','symi,antigravity'),1):
  raw=choose('agent pair '+pair,b'0a'+str(i).encode()+b'\r','agents\t0\t'+pair)
  check('shows pair and permission notice','Antigravity' in raw and 'permission prompts off' in raw and 'Symi uses Host settings' in raw,raw)
 raw=choose('show unavailable tools',b'a1\r','agents\t3\tclaude,codex',extra={'MERCURY_MENU_MISSING':'claude codex'})
 check('missing pair labeled', 'Missing claude, codex' in raw,raw)
 choose('arrow agent selection',b'a\x1b[B\r','agents\t3\tantigravity,codex')
 choose('cancel agent choice returns to project',b'aq\r',3)
 raw=choose('Down and Enter',b'\x1b[B\r',4)
 check('highlight follows arrow','›  4. video' in ansi.sub('',raw),raw)
 choose('Up and Enter',b'\x1b[A\r',2)
 choose('application cursor keys',b'\x1bOB\r',4)
 choose('Enter uses default',b'\r',3)
 choose('numeric selection',b'5\r',5)
 choose('multi digit selection',b'12\r',12,names=tuple('project-'+str(i) for i in range(30)))
 choose('backspace edits number',b'52\x7f\r',5)
 choose('arrows clear numeric entry',b'99\x1b[B\r',4)
 choose('registration and import reachable',b'\x1b[H\x1b[B\r',1)
 choose('fresh Enter registers',b'\r',0,default=0,names=())
 raw=choose('invalid number stays open for correction',b'99\r\x7f\x7f2\r',2)
 check('range error visible','out of range' in raw,raw)
 raw=choose('large list scrolls to last option',b'\x1b[F\r',52,names=tuple('project-'+str(i) for i in range(50)),size=(16,60))
 check('selected item visible after scrolling','52. project-49' in ansi.sub('',raw),raw)
 choose('resize retains selection',b'\x1b[B\r',4,resize=(12,40))
 raw=choose('NO_COLOR retains navigation',b'\x1b[B\r',4,extra={'NO_COLOR':'1'})
 check('NO_COLOR removes SGR',not re.search(r'\x1b\[[0-9;]*m',raw),raw)
 choose('invalid records cannot be selected',b'\x1b[F\r',5,invalid=('broken: invalid record',))
 raw=choose('bracketed numeric paste requires Enter',b'\x1b[200~12\n\x1b[201~\r',12,names=tuple('project-'+str(i) for i in range(15)))
 # Signals may interrupt encoded rendering before the input prompt is complete.
 for signame in ['SIGINT','SIGTERM','SIGHUP','SIGQUIT']:
  for attempt in range(3):
   rc,out,raw,restored=exercise(b'',terminate=True,terminate_signal=getattr(signal,signame),trigger=b'YOUR PROJECTS',names=tuple('project-'+str(i) for i in range(300)),size=(320,80))
   check(signame+' during rendering '+str(attempt),rc==130 and out=='' and restored and '\x1b[?1049l' in raw,str((rc,out,restored))+raw)
 for name,keys,opts in [('Escape',b'\x1b',{}),('Ctrl+C',b'\x03',{}),('TERM',b'',{'terminate':True}),('Ctrl+C during paste',b'\x1b[200~12\x03',{})]:
  rc,out,raw,restored=exercise(keys,**opts);check(name+' cancels and restores terminal',rc==130 and out=='' and restored and '\x1b[?1049l' in raw,raw)
 check('hints describe arrow and numeric controls','Enter select' in raw and 'Number [' in raw,raw)
print(f'{passed} passed, 0 failed')
