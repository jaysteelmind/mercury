# 2026-09-21 — protocol_version: 1
"""Registration presentation and viewport checks on a real PTY, with no agent launches."""
from pathlib import Path
import errno,fcntl,os,pty,re,select,signal,struct,subprocess,sys,tempfile,termios,time,unicodedata
src=Path(sys.argv[1]);passed=0
ansi=re.compile(r'\x1b\[[?0-9;]*[A-Za-z]')
logo='╔╦╗╔═╗╦═╗╔═╗╦ ╦╦═╗╦ ╦'
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-2500:]
 passed+=1;print('PASS '+name,flush=True)
def cells(s):return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in ['W','F'] else 1 for c in s)
with tempfile.TemporaryDirectory(prefix='mercury-form-style-') as tmp:
 env=dict(HOME=tmp,PATH='/usr/bin:/bin',LANG='C.UTF-8',TERM='xterm-256color',COLORTERM='truecolor')
 class Form:
  def __init__(self,size=(24,80),extra=None):
   self.m,self.s=pty.openpty();self.size=size;fcntl.ioctl(self.s,termios.TIOCSWINSZ,struct.pack('HHHH',*size,0,0));self.saved=termios.tcgetattr(self.s)
   self.p=subprocess.Popen(['perl',str(src/'bin/mercury-register-form'),'form'],stdin=self.s,stderr=self.s,stdout=subprocess.PIPE,env={**env,**(extra or {})})
  def screen(self,keys=None,resize=None):
   if resize: self.size=resize;fcntl.ioctl(self.s,termios.TIOCSWINSZ,struct.pack('HHHH',*resize,0,0));self.p.send_signal(signal.SIGWINCH)
   if keys:os.write(self.m,keys)
   data=b'';deadline=time.monotonic()+3
   while time.monotonic()<deadline:
    if select.select([self.m],[],[],.1)[0]:data+=os.read(self.m,65536)
    elif b'\x1b[2J' in data:break
   raw=data.decode(errors='replace');frame=raw.split('\x1b[2J')[-1];plain=ansi.sub('',frame).replace('\r','')
   return raw,plain
  def close(self):
   os.write(self.m,b'\x1b');self.p.wait(timeout=3);restored=termios.tcgetattr(self.s)==self.saved
   out=self.p.stdout.read();self.p.stdout.close();os.close(self.m);os.close(self.s)
   check('cancel restores terminal without request',self.p.returncode==130 and restored and out==b'')
 f=Form();raw,plain=f.screen()
 check('matching Mercury wordmark and tagline',logo in plain and 'For real engineers that code without limits' in plain,plain)
 check('burnt orange matches main menu','\x1b[1;38;2;204;85;0m' in raw,raw)
 check('compact title without spacer rows','REGISTER A NEW PROJECT\n' in plain and '\n\n' not in plain,plain)
 check('all fields and roles fit a 24-row terminal',all(x in plain for x in ['Project name','Repository folder','First job','Investigation','Reference','Special instructions','Cybersecurity project: No','Lead:','Reviewer:','[ INJECT ]','[ CANCEL ]']) and len(plain.splitlines())<=24,plain)
 check('focused label has visible pointer','› Project name *' in plain,plain)
 raw,plain=f.screen(b'\t'*7+b'  ')
 check('competition remains visible','Competition: both roles unassigned' in plain,plain)
 raw,plain=f.screen(b'\t');check('inject has visible focus','› [ INJECT ]' in plain,plain)
 raw,plain=f.screen(b'\r');check('validation message remains visible','required' in plain and len(plain.splitlines())<=24,plain)
 f.close()
 for size in [(16,50),(12,28),(10,40)]:
  f=Form(size);raw,plain=f.screen()
  check('small screen keeps active field and buttons '+str(size),'Project name' in plain and '[ INJECT ]' in plain and '[ CANCEL ]' in plain and len(plain.splitlines())<=size[0] and max(map(cells,plain.splitlines()))<size[1],plain)
  raw,plain=f.screen(b'\t'*5)
  check('small screen scrolls to optional field '+str(size),'Special instructions' in plain and len(plain.splitlines())<=size[0],plain)
  f.close()
 f=Form((30,100));f.screen();raw,plain=f.screen(b'\t'*6+b' ')
 check('Yes reveals required company and intention fields', 'Cybersecurity project: Yes' in plain and 'Company / project name *' in plain and 'Project intention *' in plain, plain)
 raw,plain=f.screen(b'\t');check('company field receives focus after Yes', '› Company / project name *' in plain, plain)
 raw,plain=f.screen(b'\x1b[Z ');check('No hides cybersecurity details', 'Cybersecurity project: No' in plain and 'Company / project name' not in plain and 'Project intention' not in plain, plain)
 f.close()
 f=Form((12,28));f.screen();raw,plain=f.screen(('工程'*60).encode())
 check('wide input scrolls without wrapping',max(map(cells,plain.splitlines()))<28 and '工程' in plain,plain);f.close()
 f=Form();f.screen();raw,plain=f.screen(b'\t'*5,resize=(12,40))
 check('resize preserves field visibility','Special instructions' in plain and len(plain.splitlines())<=12,plain);f.close()
 f=Form(extra={'NO_COLOR':'1'});raw,plain=f.screen()
 check('NO_COLOR keeps branding and focus without colour SGR',logo in plain and '› Project name' in plain and not re.search(r'\x1b\[(?:[0-9;]*;)?(?:3[0-9]|38|4[0-9]|48)(?:;[0-9]+)*m',raw),raw);f.close()
 f=Form(extra={'COLORTERM':''});raw,plain=f.screen();check('256-colour orange fallback','\x1b[1;38;5;166m' in raw,raw);f.close()
 f=Form(extra={'TERM':'dumb','LANG':'C'});raw,plain=f.screen();check('plain terminal uses Mercury name','MERCURY' in plain and logo not in plain,plain);f.close()
print(f'{passed} passed, 0 failed')
