# 2026-09-21 — protocol_version: 1
"""Exercise real menu output on a PTY without launching agents or a tmux server."""
import errno, fcntl, os, pty, re, select, struct, subprocess, sys, tempfile, termios, time
from pathlib import Path
src=Path(sys.argv[1]).resolve();passed=0
ansi=re.compile(r'\x1b\[[0-9;]*m')
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-2500:]
 passed+=1;print('PASS '+name,flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-menu-') as tmp:
 h=Path(tmp);repo=h/'repo';repo.mkdir()
 env=dict(HOME=tmp,PATH='/usr/bin:/bin',LANG='C.UTF-8',TERM='xterm-256color',COLORTERM='truecolor',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_NETWORK='0',MERCURY_TELEMETRY_DISABLE='1',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_CODEX_BIN='/bin/true')
 def run(*args):return subprocess.run([str(src/'bin/mercury'),*args],env=env,capture_output=True,text=True)
 p=subprocess.run([str(src/'bin/mercury-init'),str(h/'.mercury')],env=env,capture_output=True,text=True);assert p.returncode==0,p.stderr
 def terminal(args=('--dry-run',),extra=None,width=80,reply=None):
  master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',30,width,0,0))
  p=subprocess.Popen([str(src/'bin/mercury'),*args],env={**env,**(extra or {}),'COLUMNS':str(width)},stdin=slave,stderr=slave,stdout=subprocess.PIPE)
  os.close(slave);data=b'';sent=False;stage=0;stage_start=0;end=time.monotonic()+20
  try:
   while time.monotonic()<end:
    if select.select([master],[],[],.1)[0]:
     try:chunk=os.read(master,65536)
     except OSError as e:
      if e.errno==errno.EIO:break
      raise
     if not chunk:break
     data+=chunk
     if isinstance(reply,list) and stage<len(reply) and reply[stage][0] in data[stage_start:]:
      os.write(master,reply[stage][1]);stage+=1;stage_start=len(data)
     if isinstance(reply,bytes) and not sent and (b'Number [' in data or b'Choose a number' in data or b'Select [' in data):os.write(master,reply);sent=True
    if p.poll() is not None:break
   if p.poll() is None:p.wait(timeout=5)
   return p.returncode,data.decode(errors='replace').replace('\r\n','\n'),p.stdout.read().decode()
  finally:
   if p.poll() is None:p.kill();p.wait()
   p.stdout.close();os.close(master)
 rc,raw,out=terminal();plain=ansi.sub('',raw)
 check('three-line wordmark and exact tagline',rc==0 and '╔╦╗╔═╗╦═╗╔═╗╦ ╦╦═╗╦ ╦' in plain and 'For real engineers that code without limits' in plain,plain)
 check('burnt orange truecolor logo', '\x1b[1;38;2;204;85;0m' in raw,raw)
 check('headings directly precede choices',re.search(r'START SOMETHING\n[^\n]*0\. Register',plain) and re.search(r'YOUR PROJECTS\n[^\n]*2\. Mercury',plain),plain)
 check('compact fresh welcome', 'Your next project starts here. Choose 0 to get started.' in plain and plain.count('\n')<=16,plain)
 check('empty default stays registration','first_contact=1\n' in out and '›  0. Register a new project' in plain,out)
 p=run('add-project','tailcat',str(repo));assert p.returncode==0,p.stderr
 rc,raw,out=terminal();plain=ansi.sub('',raw)
 check('project default highlighted and unchanged','›  3. tailcat' in plain and 'project_id=tailcat\n' in out,plain+out)
 check('default hint names project','Enter opens tailcat' in plain,plain)
 rc,raw,out=terminal(extra={'COLORTERM':''});check('256 color burnt orange fallback','\x1b[1;38;5;166m' in raw,raw)
 rc,raw,out=terminal(extra={'NO_COLOR':'1'});check('NO_COLOR removes escape sequences','\x1b' not in raw and '╔╦╗' in raw,raw)
 rc,raw,out=terminal(extra={'TERM':'dumb','LANG':'C'});check('plain terminal fallback','\x1b' not in raw and 'MERCURY' in raw and '╔' not in raw,raw)
 rc,raw,out=terminal(width=24);check('narrow terminal uses compact name','MERCURY' in ansi.sub('',raw) and '╔' not in raw,raw)
 rc,raw,out=terminal(args=(),reply=b'99\r\x03');check('prompt and numeric validation','Number [0-3]' in ansi.sub('',raw) and rc!=0 and 'out of range' in raw,raw)
 before=set((h/'.mercury/projects').iterdir())
 rc,raw,out=terminal(args=(),reply=[(b'Number [',b'\x1b[A\x1b[A\x1b[A\r'),(b'Tab / Shift-Tab',b'\x1b'),(b'Number [',b'\x1b')])
 check('arrows open registration and cancel returns to picker',rc==130 and 'Register a new project' in raw and 'Tab / Shift-Tab' in raw and raw.count('Number [')>=2 and set((h/'.mercury/projects').iterdir())==before,raw)
 rc,raw,out=terminal(args=('--dry-run','--select','2'));check('explicit selector stays menu-free','╔' not in raw and 'START SOMETHING' not in raw and 'binding=self' in out,raw+out)
 p=run('--dry-run');check('redirected output remains plain','\x1b' not in p.stderr and 'Mercury projects:' in p.stderr and p.returncode==0,p.stderr)
 # An invalid record remains visible but unnumbered, including in the new terminal presentation.
 bad=h/'.mercury/projects/broken';bad.mkdir();(bad/'project.md').write_text('protocol_version: 999\n')
 rc,raw,out=terminal();plain=ansi.sub('',raw);check('invalid record still visible and unselectable','broken' in plain.lower() and not re.search(r'4\.[^\n]*broken',plain,re.I),plain)
print(f'{passed} passed, 0 failed')
