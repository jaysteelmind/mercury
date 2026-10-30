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
 env=dict(HOME=tmp,PATH='/usr/bin:/bin',LANG='C.UTF-8',TERM='xterm-256color',COLORTERM='truecolor',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_TELEMETRY_DISABLE='1',MERCURY_CLAUDE_BIN='/bin/true',MERCURY_JAIHARNESS_BIN='/bin/true')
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

 # 2026-09-30 — protocol_version: 1: a long notice (an import result with notes and recovery locations) is shown
 # in full, wrapped over the footer, at an ordinary 80x24 terminal; a short notice stays one line.
 def menu_screen(notice, rows=24, cols=80, keys=(b'\x1b',), frames=False, with_out=False):
  # Runs the real menu in a PTY; sends each key after the screen settles. frames=True returns the list of
  # complete frames drawn (each starts with the home/clear sequence), else the whole plain transcript.
  master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',rows,cols,0,0))
  def ctty(): os.setsid(); fcntl.ioctl(0,termios.TIOCSCTTY,0)
  p=subprocess.Popen(['perl',str(src/'bin/mercury-menu'),'select','0','1','Mercury'],env={**env,'MERCURY_MENU_NOTICE':notice},stdin=slave,stdout=subprocess.PIPE,stderr=slave,preexec_fn=ctty)
  os.close(slave);data=b'';end=time.monotonic()+20;pending=list(keys);ready=False
  try:
   while time.monotonic()<end and p.poll() is None:
    if select.select([master],[],[],.1)[0]:
     try:data+=os.read(master,65536)
     except OSError:break
     if b'Number [' in data or b'Esc' in data: ready=True
    elif ready and pending: os.write(master,pending.pop(0)); time.sleep(.3)
   p.wait(timeout=5)
  finally:
   if p.poll() is None:p.kill();p.wait()
   os.close(master)
  menu_screen.rc=p.returncode
  text=data.decode(errors='replace'); out=p.stdout.read().decode(errors='replace')
  if frames: res=[ansi.sub('',f) for f in text.split('\x1b[H')[1:]]
  else: res=ansi.sub('',text)
  return (res,out) if with_out else res
 long=('Replaced mounted-history with Example App from ice@alice-host. Enter opens it. Note: the previous Mercury history could not be fully deleted '
       '(deletion incomplete); what remains is at /tmp/mercury-example/bob/.mercury/.replace-mounted-history.AbCdEf and the repository folder is kept at /tmp/mercury-example/bob/work/.mercury-replaced-mounted-history-1234.')
 screen=menu_screen(long); flat=re.sub(r'\s+','',screen)
 check('a long result notice is visible in full at 80x24 (wrapped, nothing clipped)',re.sub(r'\s+','',long) in flat,screen[-1200:])
 screen=menu_screen('Project renamed.'); check('a short notice stays a single line','Project renamed.' in screen,screen[-400:])
 # N2: a very long notice in a short terminal is bounded (rows stay visible) and fully readable via M.
 huge=' '.join('step%02d: kept at /tmp/mercury-example/recovery/path-%02d;'%(i,i) for i in range(1,31))+' END-OF-MESSAGE'
 fr=menu_screen(huge,rows=12,cols=80,frames=True)
 first=fr[0] if fr else ''
 check('N2 a very long notice in a 12-row terminal leaves the project row visible and says how to read it all','\u203a' in first and 'M shows the full message' in first and len(first.split('\n'))<=12 and 'END-OF-MESSAGE' not in first,first)
 fr=menu_screen(huge,rows=12,cols=80,keys=(b'm',)+(b'\x1b[6~',)*6+(b'\x1b',b'\x1b'),frames=True)   # M, Page Down to the end, Esc, Esc
 whole=re.sub(r'\s+','',''.join(fr)); tail=fr[-3] if len(fr)>=3 else ''
 pages=''.join(f for f in fr if 'MESSAGE' in f and 'Esc or Enter back' in f)
 check('N2 M opens the full message and scrolling reaches its end',pages and all('step%02d'%i in pages for i in range(1,31)) and 'END-OF-MESSAGE' in pages,[f[:300] for f in fr[-4:]])
 check('N2 Esc returns from the message to the menu',any('\u203a' in f and 'Number [' in f for f in fr[-2:]),[f[:300] for f in fr[-2:]])
 fr=menu_screen(huge,rows=6,cols=60,frames=True)
 check('N2 under 7 rows the notice is not dropped: the screen says M shows it',fr and 'M shows' in fr[0],fr[:1])
 fr=menu_screen('Project renamed.',rows=6,cols=60,frames=True)
 check('N2 under 7 rows a short notice is shown itself',fr and 'Project renamed.' in fr[0],fr[:1])
 # N2-R1: a paste while the message view is open is discarded: it never changes the notice or the selection.
 fr,out=menu_screen(huge,rows=12,cols=80,keys=(b'm',b'\x1b[200~1\x1b[201~',b'\r',b'\r'),frames=True,with_out=True)
 check('N2-R1 a numeric paste in the message view changes neither the message nor the pending selection',out.strip()=='0' and not any('Paste a project number' in f for f in fr) and all('step01' in f for f in fr if 'Esc or Enter back' in f),(out,[f[:200] for f in fr[-3:]]))
 fr=menu_screen(huge,rows=12,cols=80,keys=(b'm',b'\x1b[200~clipboard text\x1b[201~',b'\x1b',b'\x1b'),frames=True)
 check('N2-R1 a text paste in the message view leaves the notice intact after returning',not any('Paste a project number' in f for f in fr) and any('M shows the full message' in f for f in fr[1:]),[f[:200] for f in fr[-3:]])
 fr,out=menu_screen('Project renamed.',rows=24,cols=80,keys=(b'\x1b[200~1\x1b[201~',b'\r'),frames=True,with_out=True)
 check('N2-R1 a numeric paste in the menu itself still selects by number',out.strip()=='1',out)
 fr=menu_screen(huge,rows=12,cols=80,keys=(b'm',b'\x1b[200~ab\x03'),frames=True)
 check('N2-R1 Ctrl+C inside a paste in the message view still interrupts the menu',menu_screen.rc==130,menu_screen.rc)
 # N2-R2: an oversized paste (beyond the 128-byte menu limit) is drained to its end marker, never spins.
 big=b'x'*300
 fr,out=menu_screen(huge,rows=12,cols=80,keys=(b'm',b'\x1b[200~'+big+b'\x1b[201~',b'\r',b'\r'),frames=True,with_out=True)
 check('N2-R2 an oversized paste in the message view is discarded and the menu still selects',out.strip()=='0' and menu_screen.rc==0,(menu_screen.rc,out))
 fr,out=menu_screen(huge,rows=12,cols=80,keys=(b'm',b'\x1b[200~'+big+b'\x1b[20',b'1~',b'\r',b'\r'),frames=True,with_out=True)
 check('N2-R2 an oversized paste with a split end marker is drained',out.strip()=='0' and menu_screen.rc==0,(menu_screen.rc,out))
 fr=menu_screen(huge,rows=12,cols=80,keys=(b'm',b'\x1b[200~'+big,b'\x03'),frames=True)
 check('N2-R2 Ctrl+C after an oversized, unfinished paste still interrupts the menu',menu_screen.rc==130,menu_screen.rc)
 fr,out=menu_screen('Project renamed.',rows=24,cols=80,keys=(b'\x1b[200~'+big+b'\x1b[201~',b'\r'),frames=True,with_out=True)
 check('N2-R2 an oversized paste in the menu shows the paste notice and the menu stays responsive',any('Paste a project number' in f for f in fr) and out.strip()=='0' and menu_screen.rc==0,(menu_screen.rc,out,[f[-200:] for f in fr[-2:]]))
print(f'{passed} passed, 0 failed')
