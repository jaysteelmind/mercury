# 2026-09-21 — protocol_version: 1
"""Project actions against disposable records and the real terminal menu."""
import fcntl, hashlib, json, os, pty, select, struct, subprocess, sys, tempfile, termios, time
from pathlib import Path
src=Path(sys.argv[1]).resolve(); passed=0
def check(name,ok,detail=''):
 global passed
 assert ok,name+': '+str(detail)[-3000:]
 passed+=1;print('PASS '+name,flush=True)
with tempfile.TemporaryDirectory(prefix='mercury-actions-') as temp:
 h=Path(temp);home=h/'.mercury';repo=h/'repository';repo.mkdir();(repo/'precious').write_bytes(b'preserve\x00exactly')
 tools=h/'tools';tools.mkdir()
 for name,body in [('tmux','exit 1'),('claude','exit 0'),('codex','exit 0')]:
  p=tools/name;p.write_text('#!/bin/sh\n'+body+'\n');p.chmod(0o755)
 env=dict(HOME=temp,PATH=str(tools)+':/usr/bin:/bin',SHELL='/bin/bash',LANG='C.UTF-8',TERM='xterm-256color',MERCURY_DISABLE_LOCAL_PROFILE='1',MERCURY_NETWORK='0',MERCURY_TELEMETRY_DISABLE='1')
 def run(*args,extra=None,cwd=None):return subprocess.run(['bash',str(src/'bin/mercury'),*args],env={**env,**(extra or {})},capture_output=True,text=True,timeout=20,cwd=cwd)
 p=run('init',str(home));check('initialize disposable home',p.returncode==0,p.stderr)
 p=run('add-project','Example',str(repo));check('create project',p.returncode==0,p.stderr)
 c=home/'projects/example';record=c/'project.md';original=record.read_bytes();body=original.split(b'\n\n',1)[1]
 (c/'memory/facts').mkdir(parents=True,exist_ok=True);(c/'memory/facts/evidence.md').write_text('history')
 (c/'notes/external').symlink_to(repo,target_is_directory=True)
 record.chmod(0o640)
 p=run('project','rename','example','Café $(touch SHOULD_NOT_EXIST)')
 check('rename changes display name',p.returncode==0 and 'project_name: Café $(touch SHOULD_NOT_EXIST)' in record.read_text(),p.stderr)
 check('rename preserves identity, body, mode and repository',b'project_id: example\n' in record.read_bytes() and record.read_bytes().split(b'\n\n',1)[1]==body and record.stat().st_mode&0o777==0o640 and (repo/'precious').read_bytes()==b'preserve\x00exactly' and not (h/'SHOULD_NOT_EXIST').exists())
 before=record.read_bytes()
 forged='delete\texample\t'+hashlib.sha256(before).hexdigest()+'\tDELETE'
 p=run(extra={'MERCURY_PROJECT_SELECT':forged})
 check('scripted numeric selector cannot invoke menu deletion',p.returncode!=0 and record.read_bytes()==before,p.stderr)
 for args in [('rename','mercury','Changed'),('delete','mercury','--confirm'),('delete','../example','--confirm'),('delete','example'),('rename','example','bad\nname')]:
  p=run('project',*args);check('refuse invalid action '+repr(args),p.returncode!=0 and record.read_bytes()==before,p.stderr)
 p=run('project','delete','example','--confirm','--expect','0'*64)
 check('stale confirmation refuses deletion',p.returncode!=0 and record.read_bytes()==before,p.stderr)
 live=c/'state/live';live.mkdir(parents=True,exist_ok=True);(live/'mercury-live.pid').write_text(str(os.getpid())+'\n')
 p=run('project','delete','example','--confirm')
 check('live project cannot be deleted',p.returncode!=0 and (c/'memory/facts/evidence.md').exists(),p.stderr)
 (live/'mercury-live.pid').unlink()
 runtime_lock=(live/'launch.lock').open('a');fcntl.flock(runtime_lock,fcntl.LOCK_EX)
 try:
  p=run('project','delete','example','--confirm');check('admitted launch blocks deletion',p.returncode!=0 and record.exists(),p.stderr)
 finally:runtime_lock.close()
 # A session with a custom name remains live even if its coordinator has exited.
 (tools/'tmux').write_text('#!/bin/sh\ncase "$1" in list-sessions) echo custom-session;; show-environment) printf "MERCURY_COLLAB=%s\\n" "$TEST_COLLAB";; *) exit 1;; esac\n')
 p=run('project','delete','example','--confirm',extra={'TEST_COLLAB':str(c)})
 check('custom live session blocks deletion',p.returncode!=0 and record.exists(),p.stderr)
 (tools/'tmux').write_text('#!/bin/sh\nexit 1\n')
 linked=home/'projects/linked';linked.symlink_to(c,target_is_directory=True)
 p=run('project','delete','linked','--confirm');check('linked project cannot authorize recursive deletion',p.returncode!=0 and record.exists(),p.stderr);linked.unlink()
 outside=h/'outside-record';record.rename(outside);record.symlink_to(outside)
 p=run('project','delete','example','--confirm');check('linked record refused without touching its target',p.returncode!=0 and outside.read_bytes()==before,p.stderr)
 record.unlink();outside.rename(record)
 locked=c/'locked';locked.mkdir();(locked/'evidence').write_text('retain');locked.chmod(0o500)
 try:
  p=run('project','delete','example','--confirm');check('unwritable history refuses before removing record',p.returncode!=0 and record.exists() and (locked/'evidence').read_text()=='retain',p.stderr)
 finally:locked.chmod(0o700)
 lock=(home/'.mercury-home.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX)
 try:
  p=run('project','delete','example','--confirm');check('concurrent home operation refuses deletion',p.returncode!=0 and record.exists(),p.stderr)
 finally:lock.close()
 digest=hashlib.sha256(record.read_bytes()).hexdigest()
 unreadable=c/'unreadable-history';unreadable.write_bytes(b'old history');unreadable.chmod(0)
 p=run('project','delete','example','--confirm','--expect',digest,cwd=c)
 check('confirmed deletion removes all project history',p.returncode==0 and not c.exists(),p.stdout+p.stderr)
 check('delete preserves repository and external symlink target', (repo/'precious').read_bytes()==b'preserve\x00exactly')
 check('delete leaves no hidden project copy',not list((home/'projects').glob('.delete-*')))
 p=run('add-project','Example',str(repo));check('deleted repo can be registered again',p.returncode==0,p.stderr)
 record=c/'project.md'
 # Interact with the actual launcher; cancelling the refreshed menu must not start agents.
 class Menu:
  def __init__(self):
   self.m,self.s=pty.openpty();fcntl.ioctl(self.s,termios.TIOCSWINSZ,struct.pack('HHHH',28,110,0,0));self.saved=termios.tcgetattr(self.s)
   self.p=subprocess.Popen(['bash',str(src/'bin/mercury')],env=env,cwd=h,stdin=self.s,stdout=self.s,stderr=self.s)
  def until(self,needle):
   data=b'';end=time.monotonic()+10
   while time.monotonic()<end:
    if select.select([self.m],[],[],.05)[0]:data+=os.read(self.m,65536)
    if needle.encode() in data:return data.decode(errors='replace')
   raise AssertionError('missing '+needle+': '+data.decode(errors='replace')[-2500:])
  def send(self,keys):os.write(self.m,keys)
  def close(self):
   self.send(b'\x03');self.p.wait(timeout=5)
   check('menu cancellation restores terminal',termios.tcgetattr(self.s)==self.saved and self.p.returncode==130)
   os.close(self.m);os.close(self.s)
 menu=Menu()
 try:
  menu.until('Number [');menu.send(b'r');menu.until('RENAME PROJECT')
  menu.send(b'\x15'+ 'Renamed Café'.encode()+b'\r');menu.until('Project renamed')
  check('menu rename persisted', 'project_name: Renamed Café\n' in record.read_text())
  menu.send(b'r');menu.until('RENAME PROJECT');menu.send(b'\x15Cancelled\x1b');menu.until('Number [')
  check('rename Escape keeps saved name','project_name: Renamed Café\n' in record.read_text())
  # 2026-09-23 — protocol_version: 1: wait for the complete dialog, not its first heading.
  menu.send(b'd');screen=menu.until('Enter confirms · Esc cancels')
  check('delete confirmation identifies project and retained repo','Renamed Café' in screen and str(repo) in screen and 'DELETE' in screen)
  menu.send(b'\x1b');menu.until('Number [');check('Escape cancels deletion',record.exists())
  # Change the record after the menu snapshot: the old confirmation must refuse.
  menu.send(b'd');menu.until('Enter confirms · Esc cancels')
  record.write_text(record.read_text().replace('project_name: Renamed Café','project_name: Concurrent rename'))
  menu.send(b'DELETE\r');menu.until('project changed since the menu')
  check('stale menu cannot delete changed project',record.exists())
  menu.send(b'd');menu.until('Enter confirms · Esc cancels');menu.send(b'\r');menu.until('Type DELETE');check('Enter alone cannot delete',record.exists())
  menu.send(b'DELETE\r');menu.until('Project deleted')
  check('menu delete removes history and keeps repo',not c.exists() and (repo/'precious').exists())
  menu.send(b'\x1b[F'+b'd');menu.until('Mercury cannot be');check('self project protected in menu',(home/'projects/mercury/project.md').exists())
 finally:menu.close()
 # Keep focus on the same immutable project after changing a non-default row.
 for name in ['Beta','Zulu']:
  path=h/name;path.mkdir();p=run('add-project',name,str(path));check('create '+name,p.returncode==0,p.stderr)
 menu=Menu()
 try:
  menu.until('Number [');menu.send(b'4r');menu.until('RENAME PROJECT');menu.send(b'\x15New Zulu\r');menu.until('Project renamed')
  menu.send(b'd');screen=menu.until('Enter confirms · Esc cancels')
  check('rename refresh retains target focus','Project: New Zulu' in screen and 'Repository kept: '+str(h/'Zulu') in screen,screen)
  menu.send(b'\x1b');menu.until('Number [')
 finally:menu.close()
 print(f'{passed} passed, 0 failed')
